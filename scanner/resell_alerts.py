"""Moduł szybkich alertów dla topowych perełek resell.

Oddzielony, deterministyczny mechanizm wyboru i formatowania najlepszych ofert:
- filtruje po progach: minimalny Zysk Netto (PLN), minimalny ROI %, pewność dopasowania,
  Composite Resell Score, płynność rozmiaru (domyślnie blokuje BRICK i UNKNOWN),
  oraz pełny brak krytycznych/wysokich pułapek Anti-Trap (GS, fake, używane, zły Lens);
- deduplikuje wysłane alerty po stabilnym kluczu (SKU albo ID oferty) z ponownym
  wyzwoleniem, jeśli cena tej samej perełki spadnie o min. `price_drop_retrigger_pct`;
- formatuje zwięzłe, natychmiastowo czytelne powiadomienia pod Telegram / Discord / CLI
  bez wpisywania żadnych tokenów ani sekretów do kodu.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable

from . import resell_engine

DEFAULT_ALERT_STATE_REL = Path("data") / "runtime7" / "resell_alerts_state.json"


@dataclass(frozen=True)
class AlertPolicy:
    min_net_profit_pln: float = 60.0
    min_roi_pct: float = 35.0
    min_confidence_score: int = 60
    min_resell_score: int = 68
    allowed_size_tiers: tuple[str, ...] = ("HOT", "MID")
    require_hot_size: bool = False
    allow_high_risk: bool = False
    allow_local: bool = False
    max_alerts_per_run: int = 10
    dedup_ttl_seconds: int = 7 * 86400
    price_drop_retrigger_pct: float = 10.0


def _ensure_evaluated(deal: dict[str, Any], sku_cache: Any = None, now: int | None = None) -> dict[str, Any]:
    if "resell_score" in deal and "net_profit_pln" in deal and "size_tier" in deal:
        return deal
    enriched = dict(deal)
    resell_engine.enrich_deal(enriched, sku_cache=sku_cache, now=now)
    return enriched


def alert_key(deal: dict[str, Any]) -> str:
    """Stabilny klucz deduplikacji: marka+SKU+domena albo ID oferty."""
    brand = str(deal.get("brand") or "").strip().lower()
    sku = str(deal.get("sku") or "").strip().upper()
    dom = str(deal.get("domain") or "").strip().lower()
    if brand and sku:
        return f"sku:{brand}:{sku}:{dom}"
    return f"id:{deal.get('id') or deal.get('url') or deal.get('title')}"


def passes_policy(deal: dict[str, Any], policy: AlertPolicy) -> tuple[bool, str]:
    """Sprawdza, czy oferta kwalifikuje się do szybkiego alertu perełki. Zwraca (ok, powód)."""
    if not policy.allow_local and deal.get("source_type") == "local":
        return False, "local_disabled"
    if not policy.allow_high_risk and (deal.get("is_risky") or deal.get("risk_level") in ("critical", "high")):
        return False, f"risk:{deal.get('risk_level')}"
    if deal.get("condition_grade") in ("USED", "B_GRADE"):
        return False, f"condition:{deal.get('condition_grade')}"

    size_tier = str(deal.get("size_tier") or "UNKNOWN")
    if policy.require_hot_size and size_tier != "HOT":
        return False, f"size_not_hot:{size_tier}"
    if size_tier not in policy.allowed_size_tiers:
        return False, f"size_blocked:{size_tier}"

    net_profit = float(deal.get("net_profit_pln") or 0.0)
    if net_profit < policy.min_net_profit_pln:
        return False, f"profit_low:{net_profit:.1f}"

    roi_pct = float(deal.get("roi_pct") or 0.0)
    if roi_pct < policy.min_roi_pct:
        return False, f"roi_low:{roi_pct:.1f}"

    conf = int(deal.get("confidence_score") or 0)
    if conf < policy.min_confidence_score:
        return False, f"confidence_low:{conf}"

    score = int(deal.get("resell_score") or 0)
    if score < policy.min_resell_score:
        return False, f"score_low:{score}"

    return True, "ok"


def select_top_alerts(
    deals: list[dict[str, Any]],
    *,
    policy: AlertPolicy | None = None,
    seen_state: dict[str, dict[str, Any]] | None = None,
    now: int | None = None,
    sku_cache: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Wybiera najlepsze, jeszcze niewysłane perełki spełniające progi zysku netto, ROI, rozmiaru i pewności."""
    pol = policy or AlertPolicy()
    now_ts = int(now or time.time())
    state: dict[str, dict[str, Any]] = {
        k: dict(v)
        for k, v in (seen_state or {}).items()
        if isinstance(v, dict) and 0 <= now_ts - int(v.get("at") or 0) <= pol.dedup_ttl_seconds
    }

    candidates: list[dict[str, Any]] = []
    for raw in deals:
        d = _ensure_evaluated(raw, sku_cache=sku_cache, now=now_ts)
        ok, _ = passes_policy(d, pol)
        if not ok:
            continue
        k = alert_key(d)
        price = float(d.get("total_buy_cost_pln") or d.get("price") or 0.0)
        prev = state.get(k)
        if prev:
            prev_price = float(prev.get("price") or 0.0)
            drop_limit = prev_price * (1.0 - pol.price_drop_retrigger_pct / 100.0)
            if prev_price > 0 and price > drop_limit:
                continue
        candidates.append(d)

    candidates.sort(
        key=lambda d: (
            -int(d.get("resell_score") or 0),
            -float(d.get("net_profit_pln") or 0.0),
            -float(d.get("roi_pct") or 0.0),
            0 if d.get("size_tier") == "HOT" else 1,
        )
    )

    selected = candidates[: max(0, pol.max_alerts_per_run)]
    for d in selected:
        k = alert_key(d)
        state[k] = {
            "at": now_ts,
            "price": round(float(d.get("total_buy_cost_pln") or d.get("price") or 0.0), 2),
            "score": int(d.get("resell_score") or 0),
            "net_profit_pln": round(float(d.get("net_profit_pln") or 0.0), 2),
        }
    return selected, state


def format_alert_message(deal: dict[str, Any]) -> str:
    """Czytelna, konkretna wiadomość alertu dla topowej perełki (Telegram / Discord / CLI)."""
    d = _ensure_evaluated(deal)
    score = int(d.get("resell_score") or 0)
    brand = d.get("brand") or ""
    title = d.get("title") or ""
    sku = d.get("sku") or ""
    store = d.get("merchant") or d.get("domain") or d.get("store") or "sklep"
    cond = d.get("condition_grade") or "DS"
    size_tier = d.get("size_tier") or "UNKNOWN"
    hot = d.get("hot_sizes") or []
    mid = d.get("mid_sizes") or []

    lines = [
        f"🔥 PEREŁKA RESELL [{score}/100] · {brand}",
        f"{title}" + (f" ({sku})" if sku and sku.lower() not in title.lower() else ""),
        f"Sklep: {store} | Stan: {cond}",
        d.get("resell_label") or "",
    ]

    if hot:
        lines.append(f"Rozmiary HOT: {', '.join(hot[:6])}" + (f" | MID: {', '.join(mid[:4])}" if mid else ""))
    elif mid:
        lines.append(f"Rozmiary MID: {', '.join(mid[:6])}")

    plats = d.get("platform_profits") or {}
    if plats:
        parts = []
        labels = {"vinted": "Vinted", "allegro_lokalnie": "Allegro Lok.", "allegro": "Allegro", "stockx": "StockX"}
        for k in ("vinted", "allegro_lokalnie", "allegro", "stockx"):
            if k in plats and plats[k].get("eligible", True):
                np = round(float(plats[k]["net_profit_pln"]))
                rp = round(float(plats[k]["roi_pct"]))
                parts.append(f"{labels[k]}: {'+' if np > 0 else ''}{np} zł ({rp}%)")
        if parts:
            lines.append("Platformy netto: " + " | ".join(parts))

    if d.get("promo"):
        lines.append(f"Kod rabatowy: {d['promo']}")

    if d.get("url"):
        lines.append(f"Kup: {d['url']}")
    if d.get("vinted"):
        lines.append(f"Vinted: {d['vinted']}")
    return "\n".join(line for line in lines if line)


class AlertStateStore:
    """Lekki zapis stanu wysłanych alertów w JSON (atomowy zapis)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def save(self, state: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=self.path.parent) as tmp:
            json.dump(state, tmp, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            tmp_name = tmp.name
        os.replace(tmp_name, self.path)


def dispatch_alerts(
    deals: list[dict[str, Any]],
    *,
    policy: AlertPolicy | None = None,
    state_store: AlertStateStore | None = None,
    sender: Callable[[str], tuple[bool, str]] | None = None,
    dry_run: bool = False,
    now: int | None = None,
    sku_cache: Any = None,
) -> dict[str, Any]:
    """Wybiera top perełki, wysyła je przez podany kanał (domyślnie Telegram jeśli włączony) i zapisuje deduplikację."""
    now_ts = int(now or time.time())
    prev_state = state_store.load() if state_store else {}
    selected, next_state = select_top_alerts(
        deals,
        policy=policy,
        seen_state=prev_state,
        now=now_ts,
        sku_cache=sku_cache,
    )
    messages = [format_alert_message(d) for d in selected]

    if dry_run or not selected:
        return {"selected": len(selected), "sent": 0, "failed": 0, "dry_run": dry_run, "messages": messages, "deals": selected}

    send_fn = sender
    if send_fn is None:
        from .notifiers import telegram
        if not telegram.enabled():
            return {"selected": len(selected), "sent": 0, "failed": 0, "skipped": "telegram_disabled", "messages": messages, "deals": selected}
        send_fn = telegram.send_text

    sent = 0
    failed = 0
    errors: list[str] = []
    confirmed_state = dict(prev_state)
    for deal, msg in zip(selected, messages):
        ok, err = send_fn(msg)
        if ok:
            sent += 1
            k = alert_key(deal)
            confirmed_state[k] = next_state[k]
        else:
            failed += 1
            errors.append(err)

    if state_store and sent > 0:
        state_store.save(confirmed_state)

    return {
        "selected": len(selected),
        "sent": sent,
        "failed": failed,
        "errors": errors,
        "messages": messages,
        "deals": selected,
    }

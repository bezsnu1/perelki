"""Baza wiedzy / historyczny cache realnych cen per SKU (style code).

Problem obecnego systemu:
  `data/lens_live.json` jest indeksowany po ID pojedynczego ogłoszenia (hash URL)
  i kasuje dane po 3 dniach. Gdy ten sam kod producenta (np. DD1391-100, KD7707)
  pojawi się tydzień później w innym sklepie, skaner zaczyna od zera.

Rozwiązanie:
  Lekka, trwała pamięć rynkowa w `data/sku_price_cache.json` indeksowana po
  `(brand, normalized_sku)` z automatycznym wyliczaniem statystyk ważonych czasem:
  - p25 / mediana / min / max cen sklepowych (retail PL) i odsprzedaży (Vinted / sprzedane),
  - szacowana cena odsprzedaży `est_resale_pln`,
  - trend cenowy % (czy model rośnie czy spada w ostatnich obserwacjach),
  - bezpieczny fallback na sam rdzeń stylu (style_code bez koloru) oznaczony jako `style_fallback`
    z niższą pewnością, aby nie mylić kolorystyk jako twardego dowodu.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import statistics
import tempfile
import time
from typing import Any

from . import match7, valuation7

CACHE_VERSION = 1
DEFAULT_TTL_DAYS = 45
MAX_OBS_PER_SKU = 24
MAX_SKUS = 5000
DEDUP_WINDOW_SECONDS = 12 * 3600

SOURCE_WEIGHTS: dict[str, float] = {
    "sold_real": 1.50,      # własna zrealizowana sprzedaż resellera (najwyższa wiarygodność)
    "vinted_new": 1.15,     # potwierdzony P25 nowych ofert na Vinted po SKU
    "exact_store": 1.00,    # potwierdzony polski sklep z tym samym kodem SKU (live)
    "exact_seen": 0.85,     # polski sklep z tym samym kodem z Google (nieodczytany live)
    "peer_store": 0.85,     # inny polski sklep z tego samego skanu z tym samym SKU
    "lens_sku": 0.65,       # ostrożna wycena Google Lens przy znanym SKU bez konfliktu
}


def format_display_sku(brand: str, sku: str) -> str:
    s = match7.norm_code(sku)
    if not s:
        return ""
    style, color = match7.split_code(brand, s)
    return f"{style}-{color}" if color else style


def _sku_key(brand: str, sku: str) -> str:
    b = str(brand or "").strip()
    n = match7.norm_code(sku)
    return f"{b}|{n}" if b and n else ""


def _weighted_quantile(values_weights: list[tuple[float, float]], q: float) -> float:
    if not values_weights:
        return 0.0
    ordered = sorted(values_weights, key=lambda x: x[0])
    total_w = sum(w for _, w in ordered)
    if total_w <= 0:
        return ordered[0][0]
    target = total_w * q
    acc = 0.0
    for val, w in ordered:
        acc += w
        if acc >= target:
            return round(val, 2)
    return round(ordered[-1][0], 2)


def _time_decay(age_seconds: int) -> float:
    days = max(0.0, age_seconds / 86400.0)
    if days <= 7.0:
        return 1.0
    if days <= 21.0:
        return 0.75
    return 0.45


def _recompute_stats(observations: list[dict[str, Any]], now: int) -> dict[str, Any]:
    if not observations:
        return {}
    retail_vw: list[tuple[float, float]] = []
    resale_vw: list[tuple[float, float]] = []
    all_prices: list[float] = []
    by_time: list[tuple[int, float]] = []
    distinct_stores: set[str] = set()

    for obs in observations:
        price = float(obs.get("price") or 0.0)
        ts = int(obs.get("ts") or now)
        if price <= 0:
            continue
        base_w = float(obs.get("weight") or SOURCE_WEIGHTS.get(str(obs.get("source") or ""), 0.7))
        w = base_w * _time_decay(max(0, now - ts))
        all_prices.append(price)
        by_time.append((ts, price))
        if obs.get("store"):
            distinct_stores.add(str(obs["store"]))
        if obs.get("kind") == "resale_pl":
            resale_vw.append((price, w))
        else:
            retail_vw.append((price, w))

    if not all_prices:
        return {}

    retail_low = round(min(p for p, _ in retail_vw), 2) if retail_vw else 0.0
    retail_p25 = _weighted_quantile(retail_vw, 0.25) if retail_vw else 0.0
    retail_med = _weighted_quantile(retail_vw, 0.50) if retail_vw else 0.0

    resale_p25 = _weighted_quantile(resale_vw, 0.25) if resale_vw else 0.0
    resale_med = _weighted_quantile(resale_vw, 0.50) if resale_vw else 0.0

    # Szacowana cena odsprzedaży (brutto):
    # - jeśli mamy obserwacje sprzedaży/Vinted oraz sklepów: bierzemy konserwatywnie min(resale_p25, retail_low * 0.82)
    # - jeśli mamy tylko sklepy PL: min(retail_p25 * 0.80, retail_med * 0.74) — spójnie z valuation7
    # - jeśli mamy tylko obserwacje resale/Vinted: resale_p25
    candidates: list[float] = []
    if resale_p25 > 0:
        candidates.append(resale_p25)
    if retail_p25 > 0:
        est_from_retail = min(retail_p25 * valuation7.SHOP_CUT, (retail_med or retail_p25) * valuation7.TYPICAL_CUT)
        candidates.append(round(est_from_retail, 2))
    est_resale = round(min(candidates), 2) if candidates else 0.0

    # Trend cenowy %: porównanie nowszej połowy obserwacji ze starszą (tylko gdy >= 4 obserwacje).
    trend_pct = 0.0
    by_time.sort(key=lambda x: x[0])
    if len(by_time) >= 4:
        mid = len(by_time) // 2
        older_med = statistics.median(p for _, p in by_time[:mid])
        newer_med = statistics.median(p for _, p in by_time[mid:])
        if older_med > 0:
            trend_pct = round(100.0 * (newer_med - older_med) / older_med, 1)

    last_seen = max(ts for ts, _ in by_time)
    fresh_days = round(max(0, now - last_seen) / 86400.0, 1)
    strong_obs = sum(1 for o in observations if o.get("source") in ("sold_real", "vinted_new", "exact_store", "peer_store"))

    if strong_obs >= 3 or (strong_obs >= 2 and len(distinct_stores) >= 2 and fresh_days <= 14):
        confidence = "high"
    elif strong_obs >= 1 or len(observations) >= 2:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "count": len(observations),
        "stores_count": len(distinct_stores),
        "retail_low": retail_low,
        "retail_p25": retail_p25,
        "retail_median": retail_med,
        "resale_p25": resale_p25,
        "resale_median": resale_med,
        "est_resale_pln": est_resale,
        "min_price": round(min(all_prices), 2),
        "max_price": round(max(all_prices), 2),
        "trend_pct": trend_pct,
        "confidence": confidence,
        "last_seen": last_seen,
        "freshness_days": fresh_days,
    }


class SkuPriceCache:
    """Lekka, samoucząca się baza historycznych cen per SKU (style code)."""

    def __init__(self, path: str | Path | None = None, ttl_days: int = DEFAULT_TTL_DAYS):
        self.path = Path(path) if path else None
        self.ttl_seconds = max(86400, int(ttl_days) * 86400)
        self.skus: dict[str, dict[str, Any]] = {}
        self.dirty = False
        if self.path and self.path.exists():
            self.load()

    def load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.skus = {}
            return
        if isinstance(raw, dict) and isinstance(raw.get("skus"), dict):
            self.skus = {str(k): v for k, v in raw["skus"].items() if isinstance(v, dict)}
        self.dirty = False

    def save(self, now: int | None = None) -> None:
        if not self.path:
            return
        now_ts = int(now or time.time())
        self.prune(now_ts)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": CACHE_VERSION,
            "updated_at": now_ts,
            "count": len(self.skus),
            "skus": self.skus,
        }
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=self.path.parent) as tmp:
            json.dump(payload, tmp, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            tmp_name = tmp.name
        os.replace(tmp_name, self.path)
        self.dirty = False

    def prune(self, now: int | None = None) -> int:
        """Usuwa obserwacje starsze niż TTL oraz przycina rozmiar bazy do MAX_SKUS."""
        now_ts = int(now or time.time())
        removed = 0
        for key in list(self.skus):
            entry = self.skus[key]
            obs = [
                o for o in (entry.get("observations") or [])
                if isinstance(o, dict) and 0 <= now_ts - int(o.get("ts") or 0) <= self.ttl_seconds and float(o.get("price") or 0) > 0
            ]
            obs.sort(key=lambda o: int(o.get("ts") or 0))
            obs = obs[-MAX_OBS_PER_SKU:]
            if not obs:
                del self.skus[key]
                removed += 1
            else:
                entry["observations"] = obs
                entry["stats"] = _recompute_stats(obs, now_ts)
        if len(self.skus) > MAX_SKUS:
            ordered = sorted(
                self.skus.items(),
                key=lambda kv: int((kv[1].get("stats") or {}).get("last_seen") or 0),
                reverse=True,
            )[:MAX_SKUS]
            removed += len(self.skus) - len(ordered)
            self.skus = dict(ordered)
        if removed:
            self.dirty = True
        return removed

    def record_observation(
        self,
        brand: str,
        sku: str,
        price_pln: float,
        *,
        source: str = "exact_store",
        store: str = "",
        kind: str = "retail_pl",
        title: str = "",
        garment: str = "",
        category: str = "",
        ts: int | None = None,
    ) -> bool:
        """Zapisuje nową obserwację cenową dla SKU (z deduplikacją per sklep w oknie 12h)."""
        key = _sku_key(brand, sku)
        price = round(float(price_pln or 0.0), 2)
        if not key or not (15.0 <= price <= 6000.0):
            return False
        now_ts = int(ts or time.time())
        norm_sku = match7.norm_code(sku)
        style, color = match7.split_code(brand, norm_sku)
        store_clean = valuation7.seller(store) if store else ""
        weight = SOURCE_WEIGHTS.get(source, 0.7)

        entry = self.skus.get(key)
        if not entry:
            entry = {
                "brand": brand,
                "sku": norm_sku,
                "display_sku": format_display_sku(brand, norm_sku),
                "style_code": style,
                "color_code": color,
                "category": category or ("footwear" if garment == "shoe" else "apparel"),
                "garment": garment or "",
                "title_sample": title[:90],
                "observations": [],
                "stats": {},
            }
            self.skus[key] = entry
        else:
            if title and not entry.get("title_sample"):
                entry["title_sample"] = title[:90]
            if garment and not entry.get("garment"):
                entry["garment"] = garment

        obs_list: list[dict[str, Any]] = list(entry.get("observations") or [])
        updated = False
        for obs in obs_list:
            if (
                obs.get("source") == source
                and obs.get("store") == store_clean
                and abs(now_ts - int(obs.get("ts") or 0)) <= DEDUP_WINDOW_SECONDS
            ):
                obs["price"] = price
                obs["ts"] = max(int(obs.get("ts") or 0), now_ts)
                obs["weight"] = weight
                updated = True
                break
        if not updated:
            obs_list.append({
                "ts": now_ts,
                "price": price,
                "source": source,
                "store": store_clean,
                "kind": kind,
                "weight": weight,
            })

        obs_list = [o for o in obs_list if 0 <= now_ts - int(o.get("ts") or 0) <= self.ttl_seconds]
        obs_list.sort(key=lambda o: int(o.get("ts") or 0))
        entry["observations"] = obs_list[-MAX_OBS_PER_SKU:]
        entry["stats"] = _recompute_stats(entry["observations"], now_ts)
        self.dirty = True
        return True

    def lookup(self, brand: str, sku: str, now: int | None = None, allow_style_fallback: bool = True) -> dict[str, Any] | None:
        """Zwraca historyczną wycenę rynkową dla dokładnie tego SKU (albo ostrożny fallback po rdzeniu stylu)."""
        key = _sku_key(brand, sku)
        if not key:
            return None
        now_ts = int(now or time.time())

        entry = self.skus.get(key)
        if entry:
            fresh_obs = [
                o for o in (entry.get("observations") or [])
                if 0 <= now_ts - int(o.get("ts") or 0) <= self.ttl_seconds
            ]
            if fresh_obs:
                stats = _recompute_stats(fresh_obs, now_ts)
                if stats.get("est_resale_pln", 0) > 0:
                    return {
                        "match_type": "exact_sku",
                        "sku": entry["display_sku"],
                        "obs_count": stats["count"],
                        "stores_count": stats["stores_count"],
                        "retail_low": stats["retail_low"],
                        "retail_p25": stats["retail_p25"],
                        "retail_median": stats["retail_median"],
                        "resale_p25": stats["resale_p25"],
                        "est_resale_pln": stats["est_resale_pln"],
                        "min_price": stats["min_price"],
                        "max_price": stats["max_price"],
                        "trend_pct": stats["trend_pct"],
                        "confidence": stats["confidence"],
                        "freshness_days": stats["freshness_days"],
                        "last_seen": stats["last_seen"],
                    }

        if not allow_style_fallback:
            return None

        # Ostrożny fallback na ten sam rdzeń stylu (inna kolorystyka) — nigdy nie dostaje wysokiej pewności!
        style, color = match7.split_code(brand, sku)
        if not style or not color:
            return None
        sibling_resales: list[float] = []
        sibling_retails: list[float] = []
        sibling_skus: list[str] = []
        total_obs = 0
        latest = 0
        for other in self.skus.values():
            if other.get("brand") != brand or other.get("style_code") != style:
                continue
            fresh_obs = [
                o for o in (other.get("observations") or [])
                if 0 <= now_ts - int(o.get("ts") or 0) <= self.ttl_seconds
            ]
            if not fresh_obs:
                continue
            st = _recompute_stats(fresh_obs, now_ts)
            if st.get("est_resale_pln", 0) > 0:
                sibling_resales.append(st["est_resale_pln"])
                if st.get("retail_low", 0) > 0:
                    sibling_retails.append(st["retail_low"])
                sibling_skus.append(other.get("display_sku") or other.get("sku", ""))
                total_obs += st["count"]
                latest = max(latest, st["last_seen"])

        if not sibling_resales:
            return None
        # Bierzemy konserwatywnie minimum/dolny kwartyl innych kolorystyk (z 10% rabatem bezpieczeństwa).
        conservative_resale = round(min(sibling_resales) * 0.90, 2)
        return {
            "match_type": "style_fallback",
            "sku": format_display_sku(brand, sku),
            "sibling_skus": sibling_skus[:4],
            "obs_count": total_obs,
            "stores_count": len(sibling_skus),
            "retail_low": round(min(sibling_retails), 2) if sibling_retails else 0.0,
            "retail_p25": round(min(sibling_retails), 2) if sibling_retails else 0.0,
            "retail_median": round(statistics.median(sibling_retails), 2) if sibling_retails else 0.0,
            "resale_p25": 0.0,
            "est_resale_pln": conservative_resale,
            "min_price": round(min(sibling_resales), 2),
            "max_price": round(max(sibling_resales), 2),
            "trend_pct": 0.0,
            "confidence": "low",
            "freshness_days": round(max(0, now_ts - latest) / 86400.0, 1),
            "last_seen": latest,
        }

    def ingest_deals(self, deals: list[dict[str, Any]], now: int | None = None) -> int:
        """Uczy się rynku z listy przetworzonych ofert (potwierdzone sklepy, peery, Vinted P25, czyste Lens)."""
        now_ts = int(now or time.time())
        added = 0
        for d in deals:
            brand = str(d.get("brand") or "")
            sku = str(d.get("sku") or "")
            if not (brand and sku):
                continue
            title = str(d.get("title") or "")
            garment = str(d.get("garment") or ("shoe" if d.get("shoe") else ""))
            cat = "footwear" if d.get("shoe") else "apparel"
            stamp = int(d.get("stamp") or now_ts)

            # 1. Potwierdzone sklepy exact z tego samego kodu w Polsce.
            orig_price = float(d.get("original") or 0.0)
            is_limited = bool(
                any(k in title.lower() for k in ("retro high og", "travis", "off-white", "off white", "sb dunk", "jordan 4", "yeezy", "nuptse"))
            )
            exact_n = int(d.get("exact_n") or 0)
            seen_n = int(d.get("seen_n") or 0)
            for s in d.get("shops") or []:
                if not isinstance(s, dict):
                    continue
                if s.get("kind") == "exact" and not s.get("note") and valuation7.sells_in_poland(str(s.get("url") or "")):
                    is_live = bool(s.get("live"))
                    if not is_live and exact_n == 0 and seen_n < 2:
                        continue  # pojedynczy nieodczytany snippet Google nie buduje pamięci cen
                    sp_val = float(s.get("price") or 0)
                    if orig_price > 0 and not is_limited and sp_val > orig_price * 1.35:
                        continue  # anomalia snippetu (np. cena kompletu albo innego modelu wyższa niż RRP)
                    src = "exact_store" if is_live else "exact_seen"
                    if self.record_observation(
                        brand, sku, sp_val,
                        source=src, store=str(s.get("store") or s.get("url") or ""),
                        kind="retail_pl", title=title, garment=garment, category=cat,
                        ts=int(s.get("at") or stamp),
                    ):
                        added += 1

            # 2. Peery z naszego skanu (inny polski sklep z tym samym kodem).
            for p in d.get("peers") or []:
                if not isinstance(p, dict) or p.get("note"):
                    continue
                if valuation7.sells_in_poland(str(p.get("url") or "")):
                    if self.record_observation(
                        brand, sku, float(p.get("price") or 0),
                        source="peer_store", store=str(p.get("store") or p.get("url") or ""),
                        kind="retail_pl", title=title, garment=garment, category=cat, ts=stamp,
                    ):
                        added += 1

            # 3. Potwierdzone cytowanie Vinted (Nowe P25 po dokładnym SKU).
            if d.get("ref") and float(d["ref"]) > 0:
                if self.record_observation(
                    brand, sku, float(d["ref"]),
                    source="vinted_new", store="vinted.pl",
                    kind="resale_pl", title=title, garment=garment, category=cat,
                    ts=int(d.get("quote_at") or stamp),
                ):
                    added += 1

            # 4. Czyste dopasowanie Lens wysokiej pewności (tylko gdy brak clash i brak pułapek Lens!).
            if (
                d.get("proof") == "lens"
                and d.get("lens_confidence") == "high"
                and not d.get("clash")
                and float(d.get("lens_anchor") or 0) > 0
                and not any(t.get("category") == "lens_mismatch" for t in (d.get("traps") or []))
            ):
                rec = d.get("lens_live") or {}
                if self.record_observation(
                    brand, sku, float(d["lens_anchor"]),
                    source="lens_sku", store="google_lens",
                    kind="retail_pl", title=title, garment=garment, category=cat,
                    ts=int(rec.get("stamp") or stamp),
                ):
                    added += 1

        return added

    def ingest_flip_portfolio(self, portfolio_data: dict[str, Any] | list[dict[str, Any]], now: int | None = None) -> int:
        """Zasila cache SKU realnymi sprzedażami z Flip Portfolio (source='sold_real', waga 1.50)."""
        items = portfolio_data if isinstance(portfolio_data, list) else (portfolio_data.get("items") or [])
        now_ts = int(now or time.time())
        added = 0
        for it in items:
            if not isinstance(it, dict) or it.get("status") != "sold":
                continue
            brand = str(it.get("brand") or "").strip()
            sku = str(it.get("sku") or "").strip()
            sell_price = float(it.get("sellPricePLN") or 0.0)
            if not brand or not sku or sell_price <= 0:
                continue
            title = f"{brand} {it.get('model') or ''}".strip()
            plat = str(it.get("platform") or "sold_real")
            if self.record_observation(
                brand, sku, sell_price,
                source="sold_real", store=plat, kind="resale_pl",
                title=title, garment="shoe", category="footwear",
                ts=now_ts,
            ):
                added += 1
        return added

    def summary(self) -> dict[str, Any]:
        total = len(self.skus)
        high = sum(1 for e in self.skus.values() if (e.get("stats") or {}).get("confidence") == "high")
        med = sum(1 for e in self.skus.values() if (e.get("stats") or {}).get("confidence") == "medium")
        obs = sum(len(e.get("observations") or []) for e in self.skus.values())
        return {"skus_total": total, "high_confidence": high, "medium_confidence": med, "observations_total": obs}


def default_cache_path(root: str | Path | None = None) -> Path:
    base = Path(root) if root else Path(__file__).resolve().parents[1]
    return base / "data" / "sku_price_cache.json"


def refresh_cache_from_repo(root: str | Path | None = None, now: int | None = None) -> dict[str, Any]:
    """Buduje lub aktualizuje `data/sku_price_cache.json` na podstawie aktualnych feedów i dowodów cenowych."""
    from . import engine7, sources7

    base = Path(root) if root else Path(__file__).resolve().parents[1]
    now_ts = int(now or time.time())
    feeds_dir = base / "data" / "feeds7"
    feeds = []
    if feeds_dir.exists():
        for p in sorted(feeds_dir.glob("*.json")):
            try:
                f = json.loads(p.read_bytes())
                if f.get("format") == 7 and isinstance(f.get("items"), list):
                    feeds.append(f)
            except (OSError, ValueError):
                continue
    cfg, _ = sources7.config(base, "cloud")
    # Używamy najnowszego timestampu feedów, jeśli odświeżamy offline na zapisanych danych.
    effective_now = now_ts
    if feeds:
        latest_feed = max(int(f.get("stamp") or 0) for f in feeds)
        if effective_now - latest_feed > 21600:
            effective_now = latest_feed + 60
    cache = SkuPriceCache(default_cache_path(base))
    items = engine7.combine(feeds, effective_now, cfg["buffer"], sku_cache=cache)
    added = cache.ingest_deals(items, now=effective_now)
    cache.save(now=effective_now)
    return {"added_observations": added, **cache.summary()}

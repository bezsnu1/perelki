"""Pomocnik Pure Google Lens v15 (SKU-first + Foto fallback):
wybiera oferty Nike/Jordan/adidas do weryfikacji cen w polskich sklepach,
raportuje pokrycie i pewność (--status) oraz scala wyniki do data/lens_live.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import engine7, value7

_HERO_BRANDS = {"Nike", "Jordan", "adidas"}
_PRIORITY_BRANDS = {
    "Carhartt WIP", "The North Face", "Dickies", "Patagonia", "Ralph Lauren",
    "Levi's", "New Balance", "Salomon", "Champion",
}
_CDN_BLOCKED_DOMAINS = {"50style.pl", "sklep.sizeer.com", "jdsports.pl", "butysportowe.pl"}


def _clean_sku(sku: str, brand: str = "") -> str:
    s = str(sku or "").strip().upper()
    if not s or re.fullmatch(r"\d{8,}", s):
        return ""
    if brand and brand in value7.CODES:
        hits = value7.codes(brand, s)
        return s if hits else ""
    return s


def _fmt_sku_query(brand: str, sku: str) -> str:
    s = re.sub(r"[-_ ]+", "", str(sku or "").strip().upper())
    if brand in ("Nike", "Jordan", "Under Armour") and len(s) == 9:
        s = s[:-3] + "-" + s[-3:]
    elif brand == "Puma" and len(s) == 8 and s.isdigit():
        s = s[:-2] + "-" + s[-2:]
    return (brand + " " + s).strip()


def _load_lens(path: Path, now: int) -> dict:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        k: v for k, v in raw.items()
        if isinstance(v, dict) and -300 <= now - int(v.get("stamp") or 0) <= 259200
    }


def _load_combined_items(now: int) -> list[dict]:
    feeds_dir = ROOT / "data" / "runtime7" / "feeds7"
    if not feeds_dir.exists() or not list(feeds_dir.glob("*.json")):
        feeds_dir = ROOT / "data" / "feeds7"
    feeds = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(feeds_dir.glob("*.json"))]
    return engine7.combine(feeds, now)


def _is_worth_candidate(it: dict) -> bool:
    if it.get("lens_trap") or it.get("shoe"):
        return False
    if it.get("buy_grade") == "A":
        return True
    if it.get("source_type") in ("rss", "local") and (it.get("est_mid") or 0) >= 30:
        return True
    return (
        it.get("buy_grade") == "B"
        and (it.get("est_mid") or 0) >= (35 if it.get("brand") in _HERO_BRANDS else 45)
        and (it.get("liquidity") or 0) >= (50 if it.get("brand") in _HERO_BRANDS else 56)
    )


def _needs_upgrade(rec: dict | None, now: int, max_age_s: int, allow_upgrade: bool = False, need_live_stores: bool = False) -> bool:
    if not rec:
        return True
    if now - int(rec.get("stamp") or 0) >= max_age_s:
        return True
    if (rec.get("low") or 0) <= 0 and (rec.get("median") or 0) <= 0 and not rec.get("cheapest_live"):
        return True
    if need_live_stores and not rec.get("live_stores") and not rec.get("cheapest_live"):
        return True
    if allow_upgrade:
        if not rec.get("confidence"):
            low = float(rec.get("low") or 0)
            med = float(rec.get("median") or 0)
            if low > 0 and med / low > 2.2:
                return True
    return False


def coverage_status(max_age_s: int = 86400) -> dict:
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    items = _load_combined_items(now)
    worth = [it for it in items if _is_worth_candidate(it)]
    na_retail = [it for it in worth if it.get("brand") in _HERO_BRANDS and it.get("source_type") != "local"]
    other_retail = [it for it in worth if it.get("brand") not in _HERO_BRANDS and it.get("source_type") != "local"]
    local_worth = [it for it in worth if it.get("source_type") == "local"]
    verified = 0
    na_verified = 0
    other_verified = 0
    local_verified = 0
    live_store_n = 0
    traps = sum(1 for it in items if it.get("lens_trap"))
    pending = []
    for it in worth:
        rec = existing.get(it["id"])
        is_ok = bool(rec and now - int(rec.get("stamp") or 0) < max_age_s and ((rec.get("low") or 0) > 0 or rec.get("cheapest_live")))
        if is_ok:
            verified += 1
            if rec.get("cheapest_live") or rec.get("live_stores"):
                live_store_n += 1
            if it.get("source_type") == "local":
                local_verified += 1
            elif it.get("brand") in _HERO_BRANDS:
                na_verified += 1
            else:
                other_verified += 1
        else:
            pending.append(dict(
                id=it["id"], brand=it.get("brand"), domain=it.get("domain"),
                price=it.get("price"), source_type=it.get("source_type", "store"),
                title=it.get("title", "")[:50],
            ))
    pending.sort(key=lambda x: (
        0 if (x.get("brand") in _HERO_BRANDS and x.get("source_type") != "local") else (1 if x.get("source_type") != "local" else 2),
    ))
    return dict(
        nike_adidas_retail_total=len(na_retail),
        nike_adidas_retail_verified=na_verified,
        other_retail_total=len(other_retail),
        other_retail_verified=other_verified,
        local_total=len(local_worth),
        local_verified=local_verified,
        worth_total=len(worth),
        worth_verified=verified,
        worth_pending=len(pending),
        worth_with_live_stores=live_store_n,
        coverage_pct=round(100 * verified / len(worth), 1) if worth else 100.0,
        lens_db_total=len(existing),
        v15_confident=sum(1 for v in existing.values() if v.get("confidence") in ("high", "medium")),
        db_with_live_stores=sum(1 for v in existing.values() if v.get("cheapest_live") or v.get("live_stores")),
        traps_caught=traps,
        pending_sample=pending[:15],
    )


def pick_candidates(top_n: int = 24, max_age_s: int = 86400, upgrade_noisy: bool = False, need_live_stores: bool = False) -> list[dict]:
    """Wybiera w pierwszej kolejnosci 100% ofert wartych uwagi:
    1. Nike/Jordan/adidas ze sklepow, 2. Inne topowe marki ze sklepow, 3. Lokalne (Allegro Lokalnie/OLX).
    Tryb v16 (Lens -> strony sklepow):
      - Gdy mamy obrazek nieblokowany przez CDN -> 'lens' (daje ZAROWNO ceny Lens, JAK I bezposrednie linki do sklepow PL!)
      - Dodatkowo przekazuje sku_query (gdy oferta ma SKU), a dla domen z blokada CDN uzywa 'web_sku' / 'shopping_sku'."""
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    items = _load_combined_items(now)
    items.sort(key=lambda it: (
        0 if _is_worth_candidate(it) else 1,
        0 if (it.get("brand") in _HERO_BRANDS and it.get("source_type") != "local") else (1 if it.get("source_type") != "local" else 2),
        0 if it.get("buy_grade") == "A" else 1,
        0 if it.get("brand") in _PRIORITY_BRANDS else 1,
        -(it.get("liquidity") or 0),
        -(it.get("score") or 0),
    ))
    cands = []
    seen_key = set()
    for it in items:
        if it.get("buy_grade") not in ("A", "B") or it.get("lens_trap"):
            continue
        rec = existing.get(it["id"])
        if not _needs_upgrade(rec, now, max_age_s, allow_upgrade=upgrade_noisy, need_live_stores=need_live_stores):
            continue
        img = (it.get("image") or "").strip()
        dom = (it.get("domain") or "").lower()
        brand = it.get("brand", "")
        sku = _clean_sku(it.get("sku") or "", brand)
        garment = it.get("garment") or value7.garment_of(it.get("title", ""), "", "footwear" if it.get("shoe") else "apparel")
        sku_q = _fmt_sku_query(brand, sku) if sku else ""
        can_lens = img.startswith("https://") and dom not in _CDN_BLOCKED_DOMAINS
        if can_lens:
            mode = "lens"
            query = sku_q or (it.get("query") or it.get("title", "")[:55])
        elif sku_q:
            mode = "shopping_sku"
            query = sku_q
        else:
            continue
        dedupe_tok = (mode + "|" + (img if can_lens else sku_q))
        if dedupe_tok in seen_key:
            continue
        seen_key.add(dedupe_tok)
        cands.append(dict(
            key=it["id"],
            mode=mode,
            brand=brand,
            garment=garment,
            domain=dom,
            sku=sku,
            sku_query=sku_q,
            query=query,
            price=it.get("price"),
            img=img if can_lens else "",
            worth=_is_worth_candidate(it),
            source_type=it.get("source_type", "store"),
            title=it.get("title", "")[:60],
        ))
        if len(cands) >= top_n:
            break
    return cands


def merge_results(payload_json: str, check_stores: bool = True) -> int:
    now = int(time.time())
    lens_path = ROOT / "data" / "lens_live.json"
    existing = _load_lens(lens_path, now)
    incoming = json.loads(payload_json)
    if check_stores and any(isinstance(v, dict) and v.get("matched_urls") for v in incoming.values()):
        from scripts import lens_store_checker
        incoming = lens_store_checker.enrich_payload(incoming)
    added = 0
    for k, v in incoming.items():
        if not isinstance(v, dict):
            continue
        if v.get("sku"):
            v["sku"] = _clean_sku(v["sku"], v.get("brand", ""))
        if (v.get("low") or 0) > 0 or (v.get("median") or 0) > 0 or v.get("cheapest_live") or v.get("sku"):
            v["stamp"] = now
            existing[k] = v
            added += 1
    engine7.write_json(lens_path, existing)
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", type=int, default=0)
    ap.add_argument("--upgrade-noisy", action="store_true")
    ap.add_argument("--need-live-stores", action="store_true")
    ap.add_argument("--no-store-check", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--merge", type=str, default="")
    ap.add_argument("--merge-file", type=str, default="")
    args = ap.parse_args()
    if args.status:
        print(json.dumps(coverage_status(), ensure_ascii=False, indent=2))
    elif args.pick:
        print(json.dumps(pick_candidates(args.pick, upgrade_noisy=args.upgrade_noisy, need_live_stores=args.need_live_stores), ensure_ascii=False, indent=2))
    elif args.merge_file:
        raw = Path(args.merge_file).read_text(encoding="utf-8")
        print(json.dumps({"merged": merge_results(raw, check_stores=not args.no_store_check)}))
    elif args.merge:
        print(json.dumps({"merged": merge_results(args.merge, check_stores=not args.no_store_check)}))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

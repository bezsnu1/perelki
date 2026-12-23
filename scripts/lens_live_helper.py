"""Pomocnik Google Lens-first: wybiera 100% ofert z 'Warte kupna' do weryfikacji,
raportuje pokrycie (--status) i bezpiecznie scala wyniki do data/lens_live.json."""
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
# Sklepy, ktorych CDN czesto blokuje bezpośrednie pobieranie obrazka przez Googlebot (uploadbyurl)
_CDN_BLOCKED_DOMAINS = {"50style.pl", "sklep.sizeer.com", "jdsports.pl", "butysportowe.pl"}


def _clean_sku(sku: str, brand: str = "") -> str:
    s = str(sku or "").strip().upper()
    if not s or re.fullmatch(r"\d{8,}", s):
        return ""
    if brand and brand in value7.CODES:
        hits = value7.codes(brand, s)
        return s if hits else ""
    return s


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
    return it.get("buy_grade") == "B" and (it.get("est_mid") or 0) >= (35 if it.get("brand") in _HERO_BRANDS else 45) and (it.get("liquidity") or 0) >= (50 if it.get("brand") in _HERO_BRANDS else 56)


def coverage_status(max_age_s: int = 86400) -> dict:
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    items = _load_combined_items(now)
    worth = [it for it in items if _is_worth_candidate(it)]
    na_worth = [it for it in worth if it.get("brand") in _HERO_BRANDS]
    verified = 0
    na_verified = 0
    traps = sum(1 for it in items if it.get("lens_trap"))
    pending = []
    for it in worth:
        rec = existing.get(it["id"])
        is_ok = bool(rec and now - int(rec.get("stamp") or 0) < max_age_s and (rec.get("low") or 0) > 0)
        if is_ok:
            verified += 1
            if it.get("brand") in _HERO_BRANDS:
                na_verified += 1
        else:
            pending.append(dict(id=it["id"], brand=it.get("brand"), domain=it.get("domain"), price=it.get("price"), title=it.get("title", "")[:50]))
    pending.sort(key=lambda x: (0 if x.get("brand") in _HERO_BRANDS else 1))
    return dict(
        nike_adidas_total=len(na_worth),
        nike_adidas_verified=na_verified,
        nike_adidas_pending=len(na_worth) - na_verified,
        worth_total=len(worth),
        worth_verified=verified,
        worth_pending=len(pending),
        coverage_pct=round(100 * verified / len(worth), 1) if worth else 100.0,
        lens_db_total=len(existing),
        traps_caught=traps,
        pending_sample=pending[:15],
    )


def pick_candidates(top_n: int = 20, max_age_s: int = 86400) -> list[dict]:
    """Wybiera w pierwszej kolejnosci 100% ofert Nike/Jordan/adidas z 'Warte kupna',
    potem pozostale 'Warte kupna' i najlepsze klasy A/B."""
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    items = _load_combined_items(now)
    items.sort(key=lambda it: (
        0 if (it.get("brand") in _HERO_BRANDS and it.get("source_type") != "local") else (1 if it.get("brand") in _HERO_BRANDS else 2),
        0 if _is_worth_candidate(it) else 1,
        0 if it.get("buy_grade") == "A" else 1,
        0 if it.get("brand") in _PRIORITY_BRANDS else 1,
        -(it.get("liquidity") or 0),
        -(it.get("score") or 0),
    ))
    cands = []
    seen_img = set()
    for it in items:
        if it.get("buy_grade") not in ("A", "B") or it.get("lens_trap"):
            continue
        rec = existing.get(it["id"])
        if rec and now - int(rec.get("stamp") or 0) < max_age_s and (rec.get("low") or 0) > 0:
            continue
        img = (it.get("image") or "").strip()
        dom = (it.get("domain") or "").lower()
        sku = (it.get("sku") or "").strip()
        mode = "lens"
        if dom in _CDN_BLOCKED_DOMAINS or not img.startswith("https://"):
            if sku:
                mode = "shopping_sku"
            elif not img.startswith("https://"):
                continue
        if img and img in seen_img and mode == "lens":
            continue
        if img:
            seen_img.add(img)
        cands.append(dict(
            key=it["id"],
            mode=mode,
            brand=it.get("brand", ""),
            domain=dom,
            sku=sku,
            query=(it.get("brand", "") + " " + sku).strip() if sku else (it.get("query") or it.get("title", "")[:55]),
            price=it.get("price"),
            img=img,
            worth=_is_worth_candidate(it),
            title=it.get("title", "")[:60],
        ))
        if len(cands) >= top_n:
            break
    return cands


def merge_results(payload_json: str) -> int:
    now = int(time.time())
    lens_path = ROOT / "data" / "lens_live.json"
    existing = _load_lens(lens_path, now)
    incoming = json.loads(payload_json)
    added = 0
    for k, v in incoming.items():
        if not isinstance(v, dict):
            continue
        if v.get("sku"):
            v["sku"] = _clean_sku(v["sku"], v.get("brand", ""))
        if (v.get("low") or 0) > 0 or v.get("sku"):
            v["stamp"] = now
            existing[k] = v
            added += 1
    engine7.write_json(lens_path, existing)
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", type=int, default=0)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--merge", type=str, default="")
    ap.add_argument("--merge-file", type=str, default="")
    args = ap.parse_args()
    if args.status:
        print(json.dumps(coverage_status(), ensure_ascii=False, indent=2))
    elif args.pick:
        print(json.dumps(pick_candidates(args.pick), ensure_ascii=False, indent=2))
    elif args.merge_file:
        raw = Path(args.merge_file).read_text(encoding="utf-8")
        print(json.dumps({"merged": merge_results(raw)}))
    elif args.merge:
        print(json.dumps({"merged": merge_results(args.merge)}))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

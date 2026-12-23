"""Pomocnik do wybierania TOP ofert ze zdjeciem do weryfikacji w Google Lens oraz zapisu data/lens_live.json."""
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
        if isinstance(v, dict) and now - int(v.get("stamp") or 0) <= 259200
    }


_PRIORITY_BRANDS = {
    "Nike", "Jordan", "adidas", "Carhartt WIP", "The North Face",
    "Dickies", "Patagonia", "Ralph Lauren", "Levi's", "New Balance", "Salomon",
}


def pick_candidates(top_n: int = 18, max_age_s: int = 43200) -> list[dict]:
    now = int(time.time())
    lens_path = ROOT / "data" / "lens_live.json"
    existing = _load_lens(lens_path, now)
    feeds_dir = ROOT / "data" / "runtime7" / "feeds7"
    feeds = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(feeds_dir.glob("*.json"))]
    items = engine7.combine(feeds, now)
    items.sort(key=lambda it: (
        0 if it.get("buy_grade") == "A" else 1,
        0 if it.get("brand") in _PRIORITY_BRANDS else 1,
        -(it.get("liquidity") or 0),
        -(it.get("score") or 0),
    ))
    cands = []
    seen_img = set()
    per_brand_dom: dict[tuple[str, str], int] = {}
    for it in items:
        if it.get("buy_grade") not in ("A", "B"):
            continue
        img = (it.get("image") or "").strip()
        if not img.startswith("https://") or img in seen_img:
            continue
        prev = existing.get(it["id"])
        if prev and now - int(prev.get("stamp") or 0) < max_age_s and (prev.get("low") or 0) > 0:
            continue
        bd = (it.get("brand", ""), it.get("domain", ""))
        if per_brand_dom.get(bd, 0) >= 2:
            continue
        per_brand_dom[bd] = per_brand_dom.get(bd, 0) + 1
        seen_img.add(img)
        cands.append(dict(
            key=it["id"],
            brand=it.get("brand", ""),
            domain=it.get("domain", ""),
            price=it.get("price"),
            img=img,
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
    ap.add_argument("--merge", type=str, default="")
    ap.add_argument("--merge-file", type=str, default="")
    args = ap.parse_args()
    if args.pick:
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

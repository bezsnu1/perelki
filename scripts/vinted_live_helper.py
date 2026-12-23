"""Pomocnik do wybierania TOP kandydatow do weryfikacji na Vinted.pl oraz bezpiecznego zapisu data/vinted_live.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import engine7


def _load_live(path: Path, now: int) -> dict:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        k: v for k, v in raw.items()
        if isinstance(v, dict) and now - int(v.get("stamp") or 0) <= 172800
    }


def pick_candidates(top_n: int = 15, max_age_s: int = 21600) -> list[dict]:
    now = int(time.time())
    live_path = ROOT / "data" / "vinted_live.json"
    live = _load_live(live_path, now)
    feeds_dir = ROOT / "data" / "runtime7" / "feeds7"
    feeds = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(feeds_dir.glob("*.json"))]
    items = engine7.combine(feeds, now)
    cands = []
    seen_q = set()
    for it in items:
        if it.get("buy_grade") not in ("A", "B"):
            continue
        if it.get("id") in live and now - int(live[it["id"]].get("stamp") or 0) < max_age_s:
            continue
        q = (it.get("query") or it.get("broader") or "").strip()
        if not q or q.lower() in seen_q:
            continue
        seen_q.add(q.lower())
        cands.append(dict(
            key=it["id"],
            brand=(it.get("brand") or "").lower().split()[0],
            q=q,
            price=it.get("price"),
            domain=it.get("domain"),
            grade=it.get("buy_grade"),
            title=it.get("title", "")[:60],
        ))
        if len(cands) >= top_n:
            break
    return cands


def merge_results(payload_json: str) -> int:
    now = int(time.time())
    live_path = ROOT / "data" / "vinted_live.json"
    live = _load_live(live_path, now)
    incoming = json.loads(payload_json)
    added = 0
    for k, v in incoming.items():
        if not isinstance(v, dict):
            continue
        if (v.get("low") or 0) > 0:
            v["stamp"] = now
            live[k] = v
            added += 1
    engine7.write_json(live_path, live)
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", type=int, default=0, help="Wypisz TOP N kandydatow jako JSON")
    ap.add_argument("--merge", type=str, default="", help="Scal JSON wynikow z przegladarki do data/vinted_live.json")
    ap.add_argument("--merge-file", type=str, default="", help="Scal plik JSON wynikow do data/vinted_live.json")
    args = ap.parse_args()
    if args.pick:
        print(json.dumps(pick_candidates(args.pick), ensure_ascii=False, indent=2))
    elif args.merge_file:
        raw = Path(args.merge_file).read_text(encoding="utf-8")
        n = merge_results(raw)
        print(json.dumps({"merged": n}))
    elif args.merge:
        n = merge_results(args.merge)
        print(json.dumps({"merged": n}))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

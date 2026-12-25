"""Narzędzie operacyjne Resell Engine:
  python -B scripts/resell_ops.py --refresh-cache          buduje/odświeża data/sku_price_cache.json
  python -B scripts/resell_ops.py --alerts --dry-run       podgląd topowych perełek spełniających progi alertów
  python -B scripts/resell_ops.py --alerts --hot-only      wysyłka szybkich alertów (wymaga TELEGRAM_BOT_TOKEN/CHAT_ID)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scanner import engine7, resell_alerts, sku_cache, sources7


def _load_latest_deals(root: Path, now: int) -> list[dict]:
    feeds_dir = root / "data" / "feeds7"
    feeds = []
    if feeds_dir.exists():
        for p in sorted(feeds_dir.glob("*.json")):
            try:
                f = json.loads(p.read_bytes())
                if f.get("format") == 7 and isinstance(f.get("items"), list):
                    feeds.append(f)
            except (OSError, ValueError):
                continue
    if not feeds:
        return []
    latest_feed = max(int(f.get("stamp") or 0) for f in feeds)
    effective_now = latest_feed + 60 if now - latest_feed > 21600 else now
    cfg, _ = sources7.config(root, "cloud")
    cache = sku_cache.SkuPriceCache(sku_cache.default_cache_path(root))
    return engine7.combine(feeds, effective_now, cfg["buffer"], sku_cache=cache)


def main() -> int:
    ap = argparse.ArgumentParser(description="Perełki Resell Engine CLI (SKU Cache + Fast Alerts)")
    ap.add_argument("--refresh-cache", action="store_true", help="odśwież bazę historycznych cen SKU")
    ap.add_argument("--alerts", action="store_true", help="wybierz (i wyślij) szybkie alerty dla topowych perełek")
    ap.add_argument("--dry-run", action="store_true", help="nie wysyłaj wiadomości ani nie zapisuj stanu deduplikacji")
    ap.add_argument("--min-profit", type=float, default=60.0, help="minimalny zysk netto (PLN)")
    ap.add_argument("--min-roi", type=float, default=35.0, help="minimalny ROI (%)")
    ap.add_argument("--min-score", type=int, default=68, help="minimalny Composite Resell Score (0-100)")
    ap.add_argument("--min-conf", type=int, default=60, help="minimalna pewność dopasowania (0-100)")
    ap.add_argument("--hot-only", action="store_true", help="tylko rozmiary HOT")
    ap.add_argument("--max-alerts", type=int, default=10, help="limit alertów na przebieg")
    args = ap.parse_args()

    now = int(time.time())
    out: dict = {}

    if args.refresh_cache:
        out["sku_cache"] = sku_cache.refresh_cache_from_repo(ROOT, now=now)

    if args.alerts:
        deals = _load_latest_deals(ROOT, now)
        policy = resell_alerts.AlertPolicy(
            min_net_profit_pln=args.min_profit,
            min_roi_pct=args.min_roi,
            min_resell_score=args.min_score,
            min_confidence_score=args.min_conf,
            require_hot_size=args.hot_only,
            max_alerts_per_run=args.max_alerts,
        )
        store = resell_alerts.AlertStateStore(ROOT / resell_alerts.DEFAULT_ALERT_STATE_REL)
        res = resell_alerts.dispatch_alerts(deals, policy=policy, state_store=store, dry_run=args.dry_run, now=now)
        out["alerts"] = {k: v for k, v in res.items() if k != "deals"}

    if not out:
        ap.print_help()
        return 0

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

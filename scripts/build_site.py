"""Szybkie budowanie strony GitHub Pages z istniejących wyników data/feeds7/*.json (ok. 1 s)."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import page7, sources7


def main() -> int:
    site_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build7'
    feeds_dir = ROOT / 'data' / 'feeds7'
    cfg, _ = sources7.config(ROOT, 'cloud')
    feeds = []
    if feeds_dir.exists():
        for p in sorted(feeds_dir.glob('*.json')):
            try:
                f = json.loads(p.read_bytes())
                if f.get('format') == 7 and isinstance(f.get('items'), list):
                    feeds.append(f)
            except Exception:
                continue
    page7.render(feeds, cfg, site_dir, int(time.time()))
    # page7.render publishes the same offline app as the local dashboard.
    if (site_dir / 'quick_flip.html').read_bytes() != (ROOT / 'scanner' / 'quick_flip.html').read_bytes():
        raise RuntimeError('Quick-Flip build is out of sync')
    print(f'Built {site_dir}/index.html from {len(feeds)} feeds')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

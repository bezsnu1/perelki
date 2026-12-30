"""Raport po dziennym skanie: gotowy tekst po polsku z najlepszymi ofertami. Nic nie wysyla i niczego nie zgaduje.

  python -B scripts/daily_report.py            pelny raport
  python -B scripts/daily_report.py --top 5    krotszy"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import valuation7
from scripts import lens_live_helper, price_bridge

SITE = "https://bezsnu1.github.io/perelki/"


def zl(value) -> str:
    return f"{float(value):.2f}".replace(".", ",").removesuffix(",00") + " zł"


def name(d: dict) -> str:
    return " ".join(str(d.get("title") or "").replace("[", "(").replace("]", ")").split())[:80]


def line(d: dict) -> str:
    """Jedna oferta: ile kosztuje z dostawa, ile w innym sklepie (z linkiem) i rozmiary."""
    out = f"- [{name(d)}]({d['url']}), {d['domain']}: **{zl(d['price'])}** ({zl(d.get('cost') or d['price'])} z dostawą)"
    shops = [s for s in d.get("shops") or [] if s.get("price") and str(s.get("url") or "").startswith("https://")
             and not s.get("unavailable") and not s.get("mismatch")]
    if shops:
        low = min(shops, key=lambda s: (s.get("kind") != "exact", not s.get("live"), s["price"]))
        what = "ten sam kod" if low.get("kind") == "exact" else "podobna rzecz, porównaj zdjęcie"
        out += f", w innym sklepie [{zl(low['price'])}]({low['url']}) ({low.get('store')}, {what})"
    elif d.get("lens_anchor"):
        out += f", w innych sklepach ok. {zl(d['lens_anchor'])}"
    if d.get("tier") in ("verified", "thin") and d.get("lens_profit") is not None:
        out += f", szacowany zysk ok. **{zl(round(d['lens_profit']))}**"
    return out + ", rozmiary: " + (", ".join(map(str, d.get("sizes") or [])) or "sprawdź w sklepie")


def pick(items: list[dict], top: int) -> tuple[list[dict], list[dict]]:
    clean = [d for d in items if not d.get("is_risky") and not d.get("kit") and d.get("source_type") != "local"]
    sure = [d for d in clean if d.get("tier") in ("verified", "thin") and d.get("sure") is True and not d.get("clash")
            and d.get("proof") in ("code", "lens") and (d.get("lens_profit") or 0) >= valuation7.THIN_FROM]
    sure.sort(key=lambda d: -d["lens_profit"])
    maybe = [d for d in clean if d.get("tier") == "guess" and not d.get("shoe") and d.get("sizes")
             and (d.get("discount") or 0) >= 65 and (d.get("est_mid") or 0) >= 30]
    maybe.sort(key=lambda d: (d.get("brand") not in lens_live_helper._HERO_BRANDS | lens_live_helper._STRONG_BRANDS, -d["est_mid"]))
    return sure[:top], maybe[:top]


def report(items: list[dict], last: dict, status: dict, top: int = 8, now: int | None = None, blocked: int = 0) -> str:
    now = now or int(time.time())
    sure, maybe = pick(items, top)
    fresh = last.get("ok") and now - int(last.get("at") or 0) < 6 * 3600
    if fresh:
        scan = f"**Skan z komputera:** gotowy w {max(1, round((last.get('seconds') or 0) / 60))} min" + ("" if last.get("pushed") else ", ale wyniki nie trafiły na stronę")
    else:
        scan = "**Skan z komputera:** nie udał się dziś" + (f" ({last['stage']})" if last.get("stage") else "")
    out = [scan + f". W zestawieniu {len(items)} ofert.",
           f"**Ceny w innych sklepach:** sprawdzone {status.get('worth_checked', 0)} z {status.get('worth_total', 0)} ofert wartych sprawdzenia."]
    if blocked:
        out.append("Google poprosił o potwierdzenie, więc sprawdzanie cen ma przerwę do " + time.strftime("%H:%M", time.localtime(blocked)) + ".")
    out += ["", "**Sprawdzone okazje**"] + ([line(d) for d in sure] or ["- Dziś żadna oferta nie ma jeszcze potwierdzonej ceny i zysku."])
    if maybe:
        out += ["", "**Duże przeceny do sprawdzenia** (bez potwierdzonej ceny)"] + [line(d) for d in maybe]
    return "\n".join(out + ["", f"[Wszystkie oferty na stronie]({SITE})"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=8)
    args = ap.parse_args()
    now = int(time.time())
    try:
        last = json.loads((ROOT / "data" / "runtime7" / "pc_scan_last.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    print(report(lens_live_helper._load_combined_items(now), last, lens_live_helper.coverage_status(), args.top, now, price_bridge.captcha_until()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

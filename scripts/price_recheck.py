"""Odswieza ceny na stronach sklepow, ktore Google juz wskazal. Bez AI i bez przegladarki, dziala na GitHubie.

Bierze adresy z data/lens_live.json dla ofert, ktore nadal sa w skanie, wchodzi na strone i zapisuje w
data/store_prices.json: aktualna cene, dostepnosc i to, czy jest tam ten sam kod producenta.
engine7.combine() naklada te wyniki na oferty: wyprzedane znika, zmieniona cena sie aktualizuje."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import engine7, match7
from scripts import lens_live_helper, lens_store_checker

STORE = ROOT / "data" / "store_prices.json"
KEEP = 4 * 86400
FIELDS = ("price", "currency", "name", "code", "in_stock", "why")


def load(path: Path = STORE) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def targets(lens: dict, items: list[dict], known: dict, now: int, min_age: int) -> list[tuple[str, dict]]:
    """(adres, dane oferty) od najwazniejszych: najpierw oferty pokazywane jako pewne, potem najdawniej sprawdzane."""
    out = {}
    for it in items:
        rec = it.get("lens_live") or lens.get(it["id"]) or {}
        for x in rec.get("live_stores") or []:
            if x.get("auto"):  # Unattended Google results use the restricted merchant reader.
                continue
            url = str(x.get("url") or "")
            host = match7.urlsplit(url).hostname or ""
            if not url.startswith("https://") or match7.second_hand(host):
                continue
            last = max(int((known.get(url) or {}).get("at") or 0), int(x.get("at") or 0) if x.get("live") else 0)
            if now - last < min_age:
                continue
            rank = ({"verified": 0, "thin": 1, "trap": 2}.get(it.get("tier"), 3), x.get("match") != "exact", last)
            if url not in out or rank < out[url][0]:
                out[url] = (rank, it)
    return [(url, it) for url, (_, it) in sorted(out.items(), key=lambda kv: kv[1][0])]


def update_quote(old, result, item_id, now):
    """Previous distinct asking price for an unchanged variant, in PLN."""
    old = old or {}
    code = match7.norm_code(result.get("code") or "")
    same = old.get("ok") and code and code == match7.norm_code(old.get("code") or "")
    mappings = dict(old.get("m") or {}) if same else {}
    mappings[item_id] = result["match"]
    record = dict({k: result.get(k) for k in FIELDS}, at=now, ok=True, m=mappings)
    if same and old.get("currency") == result.get("currency") == "PLN" and old.get("at", 0) < now:
        if old.get("price") and not (float(old["price"]).is_integer() and round(result["price"]) == old["price"]):
            record.update(previous_price=old["price"], previous_at=old["at"])
        elif old.get("previous_price") and old.get("previous_at"):
            record.update(previous_price=old["previous_price"], previous_at=old["previous_at"])
    return record


def visit(url: str, it: dict, fx: dict, pacer, old: dict, deadline: float) -> dict | None:
    if time.monotonic() > deadline:
        return None
    try:
        status, body = pacer.get(url, fresh_ttl=0)
    except Exception:
        return None
    if status != 200 or not body:
        # 404/410 to pewna informacja, ze towaru nie ma. Blokada (403/429) nic nie mowi, wiec zostaje stary zapis.
        return dict(at=int(time.time()), ok=False, reason="gone_page", m={it["id"]: ""}) if status in (404, 410) else None
    own = lens_live_helper.own_facts([it["id"]], [it])[it["id"]]
    res = lens_store_checker.parse_store_page(body, url, brand=own["brand"], fx=fx, sku=own["sku"],
                                              title=own["title"], garment=own["garment"], gender=own["gender"])
    now = int(time.time())
    if res.get("ok"):
        return update_quote(old, res, it["id"], now)
    if str(res.get("reason") or "").startswith(match7.SOFT_FAIL):
        return None
    return dict(at=now, ok=False, reason=res.get("reason"), m={it["id"]: ""})


def run(budget: float = 50, min_age: int = 10800, limit: int = 400) -> dict:
    now, start = int(time.time()), time.monotonic()
    known = {u: r for u, r in load().items() if isinstance(r, dict) and now - int(r.get("at") or 0) <= KEEP}
    items = lens_live_helper._load_combined_items(now)
    lens = engine7._load_lens_live()
    todo = targets(lens, items, known, now, min_age)[:limit]
    fx = lens_store_checker.rates()
    pacer, deadline = lens_store_checker.Pacer(), start + budget
    # Jedna kolejka na sklep: wolny sklep nie zajmuje miejsca pozostalym.
    shops: dict[str, list] = {}
    for url, it in todo:
        shops.setdefault(lens_store_checker.shop_key(url), []).append((url, it))

    def one_shop(jobs):
        return [(url, visit(url, it, fx, pacer, known.get(url) or {}, deadline)) for url, it in jobs]

    done = gone = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        for rows in pool.map(one_shop, shops.values()):
            for url, res in rows:
                if res:
                    known[url] = res
                    done += 1
                    gone += not res["ok"]
    engine7.write_json(STORE, known)
    return dict(queued=len(todo), checked=done, not_for_sale=gone, shops=len(shops), saved=len(known), seconds=round(time.monotonic() - start))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=50, help="ile sekund wolno odwiedzac sklepy")
    ap.add_argument("--min-age", type=int, default=10800, help="nie sprawdzaj czesciej niz co tyle sekund")
    args = ap.parse_args()
    print(json.dumps(run(args.budget, args.min_age), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

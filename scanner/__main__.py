"""CLI: python -m scanner --mode cloud|local [--dry-run] [--offline] [--batch N --batches M]"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["cloud", "local"], default="cloud")
    ap.add_argument("--dry-run", action="store_true", help="nie zapisuj dedup, nie wysylaj Telegrama")
    ap.add_argument("--offline", action="store_true", help="bez sieci; uzywa data/demo_deals.json")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--batches", type=int, default=1)
    ap.add_argument("--max-stores", type=int, default=None)
    ap.add_argument("--fast", action="store_true", help="szybki skan bledow cenowych (wybrane działy, pierwsza strona)")
    ap.add_argument("--out", default="data")
    ap.add_argument("--site", default="site")
    ap.add_argument("--test-telegram", action="store_true", help="wyslij tylko wiadomosc testowa")
    ap.add_argument("--discover", nargs="+", metavar="DOMENA", help="przetestuj nowe domeny PL/UE pod katem wyprzedazy")
    ap.add_argument("--save-discovered", action="store_true", help="dopisz zweryfikowane domeny z --discover do config/stores.yaml")
    args = ap.parse_args()
    if args.test_telegram:
        return test_telegram()
    if args.discover:
        from .core.discovery import discover_domains
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        found = discover_domains(args.discover, base, save=args.save_discovered)
        print(json.dumps({'discovered': len(found), 'saved': bool(args.save_discovered and found), 'stores': found}, indent=2, ensure_ascii=False))
        return 0
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if args.offline:
        from .sitegen import render
        with open(os.path.join(base, "data", "demo_deals.json"), encoding="utf-8") as f:
            deals = json.load(f)
        render(deals, args.site, "demo/offline", demo=True)
        print(f"OFFLINE demo: wygenerowano strone z {len(deals)} przykladowych ofert -> {args.site}/index.html")
        return 0
    if args.batches==1 and not args.batch:
        from .engine7 import run as run7
        node='cloud' if args.mode=='cloud' else ('laptop' if os.name=='nt' else 'server')
        result=run7(base,args.out,args.site,node,fast=args.fast,dry=args.dry_run,limit=args.max_stores)
        print(json.dumps(result,indent=2,ensure_ascii=False))
        return 0 if result['stores_ok'] else 2
    from .pipeline import run
    res = run(base, mode=args.mode, batch=args.batch, batches=args.batches,
              offline=False, dry_run=args.dry_run, out_dir=args.out,
              site_dir=args.site, max_stores=args.max_stores, fast_only=args.fast)
    print(json.dumps(res["summary"], indent=2, ensure_ascii=False))
    if not args.dry_run:
        return notify(res["deals"], os.path.join(args.out, f"state_{args.mode}.db"))
    return 0


def notify(deals: list, state_db_path: str) -> int:
    """Wysyla alerty na Telegram. Zwraca 0, albo 3 gdy cos nie doszlo
    (workflow oznacza wtedy przebieg na czerwono - nie udajemy, ze dziala).
    Alert, ktory nie doszedl, jest zdejmowany z dedup -> kolejna proba za godzine."""
    import time
    from .notifiers import telegram
    from .storage.db import Store
    if not telegram.enabled():
        print("Telegram wylaczony: brak TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID w zmiennych srodowiskowych.")
        return 0
    ok, failed = 0, []
    for i, d in enumerate(deals):
        if i:
            time.sleep(1.5)  # limit Telegrama dla grup: ok. 20 wiadomosci / min
        sent, err = telegram.send(d)
        if sent:
            ok += 1
        else:
            failed.append((d, err))
    print(f"Telegram: wyslano {ok} z {len(deals)} alertow")
    if not failed:
        return 0
    db = Store(state_db_path)
    for d, err in failed:
        db.unmark_sent(Store.key(d["store_id"], d["title"], d["price_pln"]))
        print(f"::error::Telegram nie wyslal alertu ({err}): {d['title'][:60]}")
    db.close()
    return 3


def test_telegram() -> int:
    from .notifiers import telegram
    if not telegram.enabled():
        print("::error::Brak TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")
        return 1
    sent, err = telegram.send_text(
        "Perelki v3: test polaczenia. Alerty ze skanera beda przychodzic tutaj "
        "(chmura: bledy cenowe >=80% i mega okazje >=60%; lokalnie: oferty "
        "zweryfikowane na Vinted, zysk min. 50 zl).")
    if sent:
        print("Telegram: wiadomosc testowa wyslana.")
        return 0
    print(f"::error::Telegram: test nieudany ({err})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

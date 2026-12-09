"""Pipeline v3: partie sklepów, cooldowny, watchlista, weryfikacja, dedup.

Kolejnosc:
1. Wczytaj sklepy (partia --batch/--batches, zeby setki sklepow nie ladowaly
   sie w jednym przebiegu - GitHub ma max 6h, a sklepy daja 429 przy pospiechu).
2. Dla kazdego sklepu: Shopify / HTML, tylko marki z whitelisty.
3. Watchlista: oferty pasujace do popularnych modeli dostaja priorytet.
4. Mediana rynkowa (ten sam produkt w innych sklepach).
5. Vinted TYLKO w trybie local (chmura w ogole nie pyta Vinted; lokalnie
   przy pierwszej blokadzie wylaczenie na przebieg). Bez Vinted skan nie pada.
6. Klasyfikacja filtrami (filters.classify), cap butow 30%, dedup 7 dni.
7. Wynik: deals.json + wygenerowana strona + (opcjonalnie) Telegram.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import yaml

from .connectors import html as html_conn
from .connectors import shopify as shopify_conn
from .core import filters as F
from .core.valuation import market_median
from .core.vinted import VintedChecker
from .models import Deal
from .storage.db import Store as StateDB


def load_yaml(path: str):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_rules(base: str) -> dict:
    return load_yaml(os.path.join(base, "config", "rules.yaml"))


def load_stores(base: str, mode: str) -> list[dict]:
    """Chmura: config/stores.yaml. Lokalnie: TE SAME sklepy co chmura
    + sklepy tylko z polskiego IP (stores_local.yaml). Dzieki temu kandydaci
    z europejskich sklepow trafiaja do weryfikacji Vinted, ktora dziala
    tylko lokalnie. Wczesniej lokalnie szlo 6 sklepow i Vinted nie mial
    czego sprawdzac."""
    cloud = [s for s in load_yaml(os.path.join(base, "config", "stores.yaml"))["stores"]
             if s.get("enabled")]
    if mode != "local":
        return cloud
    local = [s for s in load_yaml(os.path.join(base, "config", "stores_local.yaml"))["stores"]
             if s.get("enabled")]
    seen = {s["id"] for s in local}
    return local + [s for s in cloud if s["id"] not in seen]


# Statusy, po ktorych sklep dostaje cooldown (blokada antybotowa).
BLOCK_STATUSES = {"401", "403", "429"}


def load_models(base: str) -> list[dict]:
    data = load_yaml(os.path.join(base, "config", "models.yaml"))
    out = []
    for cat, items in data.items():
        for it in items:
            out.append({"category": "footwear" if cat == "footwear" else "apparel",
                        "brand": it["brand"], "model": it["model"],
                        "keywords": [k.lower() for k in it["keywords"]]})
    return out


def match_watchlist(title: str, brand: str, watchlist: list[dict]) -> str:
    low = title.lower()
    for w in watchlist:
        if w["brand"].lower() != brand.lower():
            continue
        if any(k in low for k in w["keywords"]):
            return f"{w['brand']} {w['model']}"
    return ""


def fetch_rates() -> dict:
    """Kursy NBP (darmowe API), fallback do rules.yaml przy braku sieci."""
    import urllib.request
    rates = {}
    # NBP tabela A publikuje wszystkie ponizsze procz TWD (tylko fallback).
    for code in ("EUR", "GBP", "USD", "DKK", "SEK", "NOK", "CHF", "CZK",
                 "CAD", "AUD", "HKD", "MYR", "PHP", "SGD"):
        try:
            with urllib.request.urlopen(
                    f"https://api.nbp.pl/api/exchangerates/rates/a/{code.lower()}/?format=json",
                    timeout=10) as r:
                rates[code] = json.loads(r.read())["rates"][0]["mid"]
        except Exception:
            pass
    return rates


def run(base: str, mode: str = "cloud", batch: int = 0, batches: int = 1,
        offline: bool = False, dry_run: bool = False,
        out_dir: str = "data", site_dir: str = "site",
        max_stores: int | None = None) -> dict:
    rules = load_rules(base)
    fx = dict(rules.get("fallback_rates", {}))
    fx.update(fetch_rates() if not offline else {})
    fx["PLN"] = 1.0
    stores = load_stores(base, mode)
    if max_stores:
        stores = stores[:max_stores]
    if batches > 1:
        stores = [s for i, s in enumerate(stores) if i % batches == batch]
    watchlist = load_models(base)

    os.makedirs(out_dir, exist_ok=True)
    db = StateDB(os.path.join(out_dir, f"state_{mode}.db"))
    vinted = None
    # Vinted TYLKO lokalnie (zasada wlasciciela). Pierwsza wersja z paczki
    # probowala Vinted tez w chmurze; test 9.12.2026 w Actions: 20 zapytan,
    # 1 alert "VERIFIED" z chmury. Teraz chmura w ogole nie pyta Vinted.
    if not offline and mode == "local":
        q = rules["vinted"]["max_queries_per_run_local" if mode == "local" else "max_queries_per_run_cloud"]
        vinted = VintedChecker(os.path.join(out_dir, f"state_{mode}.db"),
                               mode=mode, max_queries=q,
                               cache_ttl_hours=rules["vinted"]["cache_ttl_hours"],
                               min_interval=rules["vinted"]["min_interval_seconds"])

    # Uczciwy licznik: "ok" = sklep dal min. 1 oferte. Sklep, ktory odpowiedzial,
    # ale nic z niego nie odczytano, to "empty" (zmiana strony / brak marek),
    # wysypany connector albo HTTP != 200 to "error", 401/403/429 to "blocked".
    summary = {"mode": mode, "stores_total": len(stores), "stores_ok": 0,
               "stores_empty": 0, "stores_error": 0,
               "stores_blocked": 0, "stores_cooldown": 0,
               "offers": 0, "candidates": 0,
               "vinted_enriched": 0, "deals": 0, "alerts_skipped_unverified": 0}
    store_report: list[dict] = []
    all_offers = []
    for store in stores:
        if db.in_cooldown(store["id"]):
            summary["stores_cooldown"] += 1
            store_report.append({"id": store["id"], "status": "cooldown", "offers": 0})
            continue
        if offline:
            continue
        fn = shopify_conn.fetch_store if store["connector"] == "shopify" else html_conn.fetch_store
        try:
            offers, problem = fn(store, fx, max_pages=store.get("max_pages", 2))
        except Exception as e:
            offers, problem = [], f"wyjatek: {type(e).__name__}: {e}"[:200]
        if problem in BLOCK_STATUSES:
            db.set_cooldown(store["id"], rules["cooldown_hours_after_403_429"])
            summary["stores_blocked"] += 1
            status = "blocked"
        elif offers:
            # Oferty z pierwszych stron licza sie nawet, gdy dalsza strona padla.
            summary["stores_ok"] += 1
            status = "ok"
        elif problem:
            summary["stores_error"] += 1
            status = "error"
        else:
            summary["stores_empty"] += 1
            status = "empty"
        store_report.append({"id": store["id"], "status": status, "offers": len(offers),
                             **({"detail": problem} if problem else {})})
        if status != "blocked":
            all_offers.extend(offers)
        time.sleep(rules["min_interval_seconds"])
    summary["offers"] = len(all_offers)
    # Dedup: ten sam produkt/wariant z tego samego sklepu i w tej samej cenie
    # liczy sie raz (Shopify zwraca osobna oferte na kazdy wariant/rozmiar).
    seen: set[tuple] = set()
    deduped = []
    for o in all_offers:
        k = (o.store_id, o.title.lower().strip(), o.price_pln)
        if k in seen:
            continue
        seen.add(k)
        deduped.append(o)
    all_offers = deduped
    summary["offers"] = len(all_offers)

    # Kandydaci: tylko przecenione (>=20%) i w limitach ceny.
    blacklist = [b.lower() for b in rules.get("blacklist_substrings", [])]
    cands = []
    for o in all_offers:
        if any(b in o.title.lower() for b in blacklist):
            continue
        if o.discount_pct < 20 and o.original_price_pln is None:
            continue
        if not F.passes_price_caps(o, rules):
            continue
        wl = match_watchlist(o.title, o.brand, watchlist)
        med, nstores = market_median(all_offers, o)
        deal = Deal(offer=o, market_median_pln=med, market_stores=nstores, watchlist_match=wl)
        cands.append(deal)
    # Watchlista pierwsza, potem najwieksza znizka.
    cands.sort(key=lambda d: (0 if d.watchlist_match else 1, -d.offer.discount_pct))
    summary["candidates"] = len(cands)

    if vinted is not None:
        summary["vinted_enriched"] = vinted.enrich(cands)
        summary["vinted"] = dict(vinted.stats)
        vinted.close()

    deals: list[Deal] = []
    for d in cands:
        tier, profit, mult, verified, note = F.classify(
            d.offer, d.vinted_median_pln, d.vinted_offers,
            d.market_median_pln, d.market_stores, d.watchlist_match, rules, mode)
        if not tier:
            if "brak weryfikacji" in note or "brak popytu" in note:
                summary["alerts_skipped_unverified"] += 1
            continue
        d.tier, d.estimated_profit_pln, d.multiplier, d.verified, d.note = tier, profit, mult, verified, note
        deals.append(d)

    # Cap butow 30% (poza PRICE_ERROR), sort: zweryfikowane i zysk pierwsze.
    rank = {"VERIFIED": 0, "PRICE_ERROR": 1, "MEGA_DEAL": 2, "MARKET": 3}
    deals.sort(key=lambda d: (rank.get(d.tier, 9), -d.estimated_profit_pln, -d.offer.discount_pct))
    per_store: dict[str, int] = {}
    footwear_total = sum(1 for d in deals if d.offer.category == "footwear")
    apparel_n = sum(1 for d in deals if d.offer.category != "footwear")
    cap = F.footwear_cap(len(deals), apparel_n, rules["max_footwear_alert_share"])
    footwear_sent = 0
    final: list[Deal] = []
    seen_product: set[tuple] = set()
    for d in deals:
        pk = (d.offer.title.lower().strip(), d.offer.price_pln)
        if pk in seen_product:
            continue
        seen_product.add(pk)
        if per_store.get(d.offer.store_id, 0) >= rules["max_alerts_per_store_per_run"]:
            continue
        if d.offer.category == "footwear" and d.tier != "PRICE_ERROR" and cap is not None and footwear_sent >= cap:
            continue
        key = StateDB.key(d.offer.store_id, d.offer.title, d.offer.price_pln)
        if db.already_sent(key, rules["dedup_days"]):
            continue
        if not dry_run:
            db.mark_sent(key)
        if d.offer.category == "footwear":
            footwear_sent += 1
        per_store[d.offer.store_id] = per_store.get(d.offer.store_id, 0) + 1
        final.append(d)
    db.close()

    summary["deals"] = len(final)
    summary["generated_at"] = datetime.now(timezone.utc).isoformat()
    result = {"summary": summary, "deals": [d.to_dict() for d in final],
              "stores": store_report}
    with open(os.path.join(out_dir, f"deals_{mode}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    # Strona (minimalna, generowana z tych samych danych).
    from .sitegen import render
    render(result["deals"], site_dir, summary["generated_at"], demo=False)
    return result

"""Pipeline v3/v4 (Darmowy Tandem): sklepy, smieci, podstrony HTML, cennik Vinted 24/7,
klasyfikacja (1 sztuka + paczki 2 szt. UE + prawie okazje), wykrywacz swiezych spadkow,
wspolna deduplikacja alertow PC + Chmura oraz Kokpit Resellera.
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import yaml

from .connectors import html as html_conn
from .connectors import shopify as shopify_conn
from .core import filters as F
from .core import matching as M
from .core.valuation import MarketIndex
from .core.vinted import VintedChecker, build_query
from .models import Deal
from .storage.db import Store as StateDB

BLOCK_STATUSES = {"401", "403", "429"}
TIER_RANK = {"VERIFIED": 0, "PRICE_ERROR": 1, "MEGA_DEAL": 2, "MARKET": 3, "BUNDLE_2X": 4, "NEAR_MISS": 5}
SITE_MAX_DEALS = 200
NBP_TABLE_URL = "https://api.nbp.pl/api/exchangerates/tables/a/?format=json"


def load_yaml(path: str):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_rules(base: str) -> dict:
    return load_yaml(os.path.join(base, "config", "rules.yaml"))


def load_stores(base: str, mode: str) -> list[dict]:
    cloud = [s for s in load_yaml(os.path.join(base, "config", "stores.yaml"))["stores"]
             if s.get("enabled")]
    if mode != "local":
        return cloud
    local = [s for s in load_yaml(os.path.join(base, "config", "stores_local.yaml"))["stores"]
             if s.get("enabled")]
    seen = {s["id"] for s in local}
    return local + [s for s in cloud if s["id"] not in seen]


def load_models(base: str) -> list[dict]:
    data = load_yaml(os.path.join(base, "config", "models.yaml")) or {}
    out = []
    for cat, items in data.items():
        for it in items or []:
            out.append({"category": "footwear" if cat == "footwear" else "apparel",
                        "brand": it["brand"], "model": str(it["model"]),
                        "keywords": [str(k) for k in it.get("keywords") or []]})
    return out


def fetch_rates() -> dict:
    import urllib.request
    try:
        req = urllib.request.Request(NBP_TABLE_URL, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
        return {x["code"].upper(): float(x["mid"]) for x in data[0]["rates"]
                if x.get("code") and float(x.get("mid") or 0) > 0}
    except Exception:
        return {}


# --- pobieranie sklepow --------------------------------------------------------
def _fetch_store(store: dict, fx: dict) -> tuple[list, str | None]:
    fn = shopify_conn.fetch_store if store.get("connector") == "shopify" else html_conn.fetch_store
    try:
        offers, problem = fn(store, fx, max_pages=store.get("max_pages", 2))
    except Exception as e:
        offers, problem = [], f"wyjatek: {type(e).__name__}: {e}"[:200]
    return list(offers or []), problem


def _fetch_all(stores: list[dict], fx: dict, interval: float, workers: int) -> list[tuple]:
    groups: dict[str, list[int]] = {}
    for i, s in enumerate(stores):
        groups.setdefault(M.domain_of(s.get("url", "")) or s["id"], []).append(i)
    results: list = [None] * len(stores)

    def work(idxs: list[int]):
        for n, i in enumerate(idxs):
            if n:
                time.sleep(interval)
            t0 = time.time()
            offers, problem = _fetch_store(stores[i], fx)
            results[i] = (offers, problem, round(time.time() - t0, 1))

    if workers <= 1 or len(groups) <= 1:
        for idxs in groups.values():
            work(idxs)
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(groups))) as ex:
            list(ex.map(work, groups.values()))
    return results


def _enrich_html_candidates(cands: list[Deal], limit: int, interval: float = 0.8) -> int:
    """Dociaga podstrony produktow dla top kandydatow ze sklepow HTML bez rozmiarow/SKU."""
    if limit <= 0 or not cands:
        return 0
    targets = [d for d in cands if (not d.offer.sizes or not d.offer.sku) and d.offer.url.startswith("http")]
    targets = targets[:limit]
    if not targets:
        return 0
    by_dom: dict[str, list[Deal]] = defaultdict(list)
    for d in targets:
        by_dom[M.domain_of(d.offer.url) or d.offer.store_id].append(d)

    enriched = 0

    def work(group: list[Deal]) -> int:
        cnt = 0
        for i, d in enumerate(group):
            if i:
                time.sleep(interval)
            try:
                if html_conn.enrich_product_page(d.offer):
                    cnt += 1
            except Exception:
                pass
        return cnt

    with ThreadPoolExecutor(max_workers=min(6, len(by_dom))) as ex:
        enriched = sum(ex.map(work, by_dom.values()))
    return enriched


# --- wybor alertow ---------------------------------------------------------------
def _select_alerts(deals: list[Deal], db: StateDB, rules: dict) -> list[Deal]:
    """Nowe alerty (bez wyslanych w ostatnich dedup_days dniach), max N na
    sklep, buty (poza bledami cenowymi) max 30% alertow. Pomija oferty ze
    skrajnymi rozmiarami (extreme) z wysylki na Telegram (poza bledami cenowymi)."""
    per_store_cap = rules["max_alerts_per_store_per_run"]
    sent = [db.already_sent(StateDB.key(d.offer.store_id, d.offer.title, d.offer.price_pln),
                            rules["dedup_days"]) for d in deals]
    per_store: Counter = Counter()
    chosen: set[int] = set()
    footwear_idx: list[int] = []
    for i, d in enumerate(deals):
        if sent[i]:
            continue
        if d.size_status == "extreme" and d.tier != "PRICE_ERROR":
            continue
        if d.offer.category == "footwear" and d.tier != "PRICE_ERROR":
            footwear_idx.append(i)
            continue
        if per_store[d.offer.store_id] >= per_store_cap:
            continue
        per_store[d.offer.store_id] += 1
        chosen.add(i)
    apparel_n = sum(1 for i, d in enumerate(deals)
                    if d.offer.category != "footwear" and (i in chosen or sent[i]))
    cap = F.footwear_cap(apparel_n, rules["max_footwear_alert_share"])
    taken = 0
    for i in footwear_idx:
        if cap is not None and taken >= cap:
            break
        d = deals[i]
        if per_store[d.offer.store_id] >= per_store_cap:
            continue
        per_store[d.offer.store_id] += 1
        chosen.add(i)
        taken += 1
    return [d for i, d in enumerate(deals) if i in chosen]


_SIZE_RANK = {"good": 0, "unknown": 1, "single": 2, "extreme": 3}


def _rank_key(d: Deal):
    return (
        TIER_RANK.get(d.tier, 9),
        0 if d.fresh_drop else 1,
        _SIZE_RANK.get(d.size_status, 1),
        -d.estimated_profit_pln,
        -d.offer.discount_pct,
    )


def _rank_key_dict(d: dict):
    return (
        TIER_RANK.get(d.get("tier"), 9),
        0 if d.get("fresh_drop") else 1,
        _SIZE_RANK.get(d.get("size_status") or "unknown", 1),
        -(d.get("profit_pln") or 0),
        -(d.get("discount_pct") or 0),
    )


def _is_extended_candidate(o, wl_label: str, rules: dict) -> bool:
    """Czy oferta spoza sztywnego limitu 1 szt. ma szanse jako paczka 2 szt. UE
    albo hit z Watchlisty w zakladce 'Prawie okazje'."""
    caps = rules["max_price_pln"]
    cap = caps["footwear"] if o.category == "footwear" else caps["apparel"]
    min_ship = float(rules.get("bundle_min_shipping_pln", 25.0))
    if o.shipping_pln >= min_ship:
        allow_price = cap + (30.0 if wl_label else 0.0)
        if o.price_pln <= allow_price and o.bundle_2x_cost_pln <= rules["max_total_cost_pln"]:
            return True
    wl_max = float(rules.get("near_miss_watchlist_max_price_pln", 360.0))
    if wl_label and o.discount_pct >= 45.0 and o.price_pln <= wl_max:
        return True
    return False


def _resolve_shared_path(out_dir: str, base: str, filename: str) -> str:
    p_out = os.path.join(out_dir, filename)
    if os.path.exists(p_out):
        return p_out
    p_base = os.path.join(base, "data", filename)
    if os.path.exists(p_base):
        return p_base
    return p_out


def run(base: str, mode: str = "cloud", batch: int = 0, batches: int = 1,
        offline: bool = False, dry_run: bool = False,
        out_dir: str = "data", site_dir: str = "site",
        max_stores: int | None = None) -> dict:
    t_start = time.time()
    rules = load_rules(base)
    fx = dict(rules.get("fallback_rates", {}))
    live_fx = fetch_rates() if not offline else {}
    fx.update(live_fx)
    fx["PLN"] = 1.0
    stores = load_stores(base, mode)
    if max_stores:
        stores = stores[:max_stores]
    if batches > 1:
        stores = [s for i, s in enumerate(stores) if i % batches == batch]
    watchlist = M.compile_watchlist(load_models(base))
    blacklist = M.compile_blacklist(rules.get("blacklist_substrings", []),
                                    rules.get("blacklist_words", []),
                                    rules.get("blacklist_exceptions", []))

    os.makedirs(out_dir, exist_ok=True)
    db_path = os.path.join(out_dir, f"state_{mode}.db")
    shared_sent_read = _resolve_shared_path(out_dir, base, "sent_alerts.json")
    shared_sent_write = os.path.join(out_dir, "sent_alerts.json")
    price_book_read = _resolve_shared_path(out_dir, base, "vinted_prices.json")
    price_book_write = os.path.join(out_dir, "vinted_prices.json")
    db = StateDB(db_path)
    db.load_shared_sent(shared_sent_read, rules["dedup_days"])
    vinted = None
    price_book_meta = {"count": 0, "updated_at": ""}
    try:
        summary = {"mode": mode, "batch": f"{batch + 1}/{batches}" if batches > 1 else "1/1",
                   "fx": "NBP" if live_fx else "zapasowe (rules.yaml)",
                   "stores_total": len(stores), "stores_ok": 0,
                   "stores_empty": 0, "stores_error": 0,
                   "stores_blocked": 0, "stores_cooldown": 0,
                   "offers": 0, "junk_filtered": 0, "discounted": 0, "candidates": 0,
                   "html_enriched": 0, "vinted_enriched": 0, "deals": 0,
                   "bundles": 0, "near_miss": 0,
                   "alerts_skipped_unverified": 0, "active": 0}

        # 1-2. Sklepy.
        to_fetch = []
        cooldown_ids = set()
        for store in stores:
            if db.in_cooldown(store["id"]):
                cooldown_ids.add(store["id"])
            elif not offline:
                to_fetch.append(store)
        fetched = _fetch_all(to_fetch, fx, rules["min_interval_seconds"],
                             int(rules.get("fetch_workers", 8))) if to_fetch else []
        by_id = {s["id"]: r for s, r in zip(to_fetch, fetched)}

        store_report: list[dict] = []
        all_offers = []
        for store in stores:
            sid = store["id"]
            if sid in cooldown_ids:
                summary["stores_cooldown"] += 1
                store_report.append({"id": sid, "status": "cooldown", "offers": 0})
                continue
            if sid not in by_id:
                continue
            offers, problem, secs = by_id[sid]
            if problem is not None and str(problem) in BLOCK_STATUSES:
                db.set_cooldown(sid, rules["cooldown_hours_after_403_429"])
                summary["stores_blocked"] += 1
                status = "blocked"
            elif offers:
                summary["stores_ok"] += 1
                status = "ok"
            elif problem:
                summary["stores_error"] += 1
                status = "error"
            else:
                summary["stores_empty"] += 1
                status = "empty"
            entry = {"id": sid, "status": status, "offers": len(offers), "seconds": secs}
            if problem:
                entry["detail"] = str(problem)
            store_report.append(entry)
            if status != "blocked":
                all_offers.extend(offers)

        seen: set[tuple] = set()
        offers_u = []
        for o in all_offers:
            k = (o.store_id, o.title.lower().strip(), round(o.price_pln, 2))
            if k not in seen:
                seen.add(k)
                offers_u.append(o)
        summary["offers"] = len(offers_u)

        # 3. Smieci.
        clean = []
        junk_by_store: Counter = Counter()
        for o in offers_u:
            if M.junk_reason(o.title, o.ptype, blacklist) or M.only_kids_sizes(o.sizes):
                junk_by_store[o.store_id] += 1
                continue
            clean.append(o)
        summary["junk_filtered"] = sum(junk_by_store.values())

        # 4. Watchlista.
        wl_of: dict[int, str] = {}
        for o in clean:
            label, wcat = M.match_watchlist(o.title, o.brand, watchlist, o.category)
            if wcat == "footwear":
                o.category = "footwear"
            wl_of[id(o)] = label

        # 5-6. Kandydaci (standardowi + rozszerzeni dla paczek 2x UE i hitow Watchlisty).
        index = MarketIndex(clean)
        min_disc = float(rules.get("min_candidate_discount_pct", 20.0))
        disc_by_store: Counter = Counter()
        cands: list[Deal] = []
        for o in clean:
            if o.discount_pct < min_disc:
                continue
            disc_by_store[o.store_id] += 1
            wl = wl_of.get(id(o), "")
            if not (F.passes_price_caps(o, rules) or _is_extended_candidate(o, wl, rules)):
                continue
            med, nstores = index.lookup(o)
            cands.append(Deal(offer=o, market_median_pln=med, market_stores=nstores,
                              watchlist_match=wl,
                              vinted_query=build_query(o.brand, o.title),
                              return_risk=M.return_risk_for_store(o.store_name, o.url, o.currency)))
        summary["discounted"] = sum(disc_by_store.values())
        cands.sort(key=lambda d: (0 if d.watchlist_match else 1,
                                  0 if F.passes_price_caps(d.offer, rules) else 1,
                                  -d.offer.discount_pct))
        summary["candidates"] = len(cands)
        for entry in store_report:
            if entry["status"] in ("ok", "empty", "error"):
                entry["discounted"] = disc_by_store.get(entry["id"], 0)
                if junk_by_store.get(entry["id"]):
                    entry["junk"] = junk_by_store[entry["id"]]

        # 6.5. Dociaganie podstron produktow HTML (rozmiary + SKU + Omnibus) dla top kandydatow.
        if not offline and cands:
            html_limit = int(rules.get("html_enrich_limit", 20))
            summary["html_enriched"] = _enrich_html_candidates(cands, html_limit)
            # Jesli podstrona ujawnila same rozmiary dzieciece -> odrzucamy.
            cands = [d for d in cands if not M.only_kids_sizes(d.offer.sizes)]

        # 7. Vinted: lokalnie live + zapis vinted_prices.json; w chmurze 0 zapytan sieciowych,
        # ale korzysta ze wspolnego cennika vinted_prices.json (Darmowy Tandem 24/7!).
        v = rules["vinted"]
        if not offline and cands:
            if mode == "local":
                vinted = VintedChecker(
                    db_path, mode="local",
                    max_queries=int(v.get("max_queries_per_run_local", 80)),
                    cache_ttl_hours=int(v.get("cache_ttl_hours", 24)),
                    min_interval=float(v.get("min_interval_seconds", 2.0)),
                    min_offers=int(rules.get("min_vinted_offers", 3)),
                    new_only=bool(v.get("new_only", True)),
                    price_quantile=float(v.get("price_quantile", 0.25)),
                    price_book_path=price_book_write,
                    price_book_ttl_days=float(v.get("price_book_ttl_days", 7.0)),
                    persist_price_book=not dry_run,
                )
                # Jesli mamy wczesniejszy cennik w base/data, wczytaj go jako baze przed zapisem do out_dir
                if price_book_read != price_book_write and os.path.exists(price_book_read):
                    vinted.price_book_path = price_book_read
                    vinted._load_price_book()
                    vinted.price_book_path = price_book_write
            else:
                # Chmura: ZERO sieci do Vinted (max_queries=0), tylko odczyt cennika z repo!
                vinted = VintedChecker(
                    db_path, mode="cloud", max_queries=0,
                    cache_ttl_hours=int(v.get("cache_ttl_hours", 24)),
                    min_offers=int(rules.get("min_vinted_offers", 3)),
                    new_only=bool(v.get("new_only", True)),
                    price_quantile=float(v.get("price_quantile", 0.25)),
                    price_book_path=price_book_read if os.path.exists(price_book_read) else None,
                    price_book_ttl_days=float(v.get("price_book_ttl_days", 7.0)),
                    persist_price_book=False,
                )
            summary["vinted_enriched"] = vinted.enrich(
                cands, min_profit=rules["min_profit_pln"],
                min_mult=rules["min_resale_multiplier"])
            summary["vinted"] = dict(vinted.stats)
            price_book_meta = {"count": len(vinted.price_book),
                               "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds") if mode == "local" else ""}
            if mode != "local" and os.path.exists(price_book_read):
                try:
                    with open(price_book_read, encoding="utf-8") as pbf:
                        price_book_meta["updated_at"] = json.load(pbf).get("updated_at", "")
                except Exception:
                    pass

        # 8. Klasyfikacja + plynnosc rozmiarow + wykrywacz spadkow cen + paczki 2x + prawie okazje.
        deals: list[Deal] = []
        bundle_cands: list[Deal] = []
        near_miss: list[Deal] = []
        for d in cands:
            o = d.offer
            d.size_status = M.size_liquidity(o.sizes, o.category)
            fresh, prev = db.record_price(o.store_id, o.title, o.price_pln, persist=not dry_run)
            d.fresh_drop = fresh
            d.prev_price_pln = prev
            # Zawsze wylicz potencjal paczki 2 szt., jesli wysylka > 25 zl i mamy cene ref
            ref_for_bundle = d.vinted_median_pln or (d.market_median_pln if d.market_stores >= 2 else None)
            if o.shipping_pln >= float(rules.get("bundle_min_shipping_pln", 25.0)) and ref_for_bundle:
                bp, bm = F.bundle_metrics(o, ref_for_bundle)
                d.bundle_cost_pln = o.bundle_2x_cost_pln
                d.bundle_profit_pln = bp
                d.bundle_multiplier = bm

            tier, profit, mult, verified, note = F.classify(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, d.watchlist_match, rules, mode)
            if tier:
                d.tier, d.estimated_profit_pln, d.multiplier, d.verified, d.note = tier, profit, mult, verified, note
                deals.append(d)
                continue

            if "brak weryfikacji" in note or "brak popytu" in note:
                summary["alerts_skipped_unverified"] += 1

            # Paczka 2 sztuk z tego samego sklepu UE (wysylka na pol)
            bp, bm, bver, bnote = F.classify_bundle_2x(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, d.watchlist_match, rules)
            if bnote:
                d.tier = "BUNDLE_2X"
                d.bundle_cost_pln = o.bundle_2x_cost_pln
                d.bundle_profit_pln = bp
                d.bundle_multiplier = bm
                d.estimated_profit_pln = bp
                d.multiplier = bm
                d.verified = bver
                d.note = bnote
                bundle_cands.append(d)
                continue

            # Prawie okazje (pod kod -10% albo drozszy hit Watchlisty) - tylko na strone!
            np, nm, nver, nnote = F.classify_near_miss(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, d.watchlist_match, rules)
            if nnote:
                d.tier = "NEAR_MISS"
                d.estimated_profit_pln = np
                d.multiplier = nm
                d.verified = nver
                d.note = nnote
                near_miss.append(d)

        if not dry_run:
            db.commit()

        # Deduplikacja standardowych deali
        deals.sort(key=_rank_key)
        unique: list[Deal] = []
        seen_product: set[tuple] = set()
        for d in deals:
            pk = (d.offer.title.lower().strip(), round(d.offer.price_pln, 2))
            if pk not in seen_product:
                seen_product.add(pk)
                unique.append(d)

        # Paczki 2 szt.: zachowujemy tylko sklepy, w ktorych sa min. 2 oplacalne oferty
        # (z standardowych albo bundle_cands), zeby faktycznie dalo sie zlozyc koszyk 2 szt.!
        store_good_counts = Counter(d.offer.store_id for d in unique)
        for d in bundle_cands:
            store_good_counts[d.offer.store_id] += 1
        bundles = [d for d in bundle_cands if store_good_counts[d.offer.store_id] >= 2]
        bundles.sort(key=_rank_key)
        near_miss.sort(key=_rank_key)
        near_miss = near_miss[:60]

        final = _select_alerts(unique, db, rules)
        if not dry_run:
            for d in final:
                db.mark_sent(StateDB.key(d.offer.store_id, d.offer.title, d.offer.price_pln))
            db.save_shared_sent(shared_sent_write, rules["dedup_days"])

        # 9. Lista aktywnych ofert na strone.
        scanned = {e["id"] for e in store_report if e["status"] in ("ok", "empty")}
        current = {StateDB.key(d.offer.store_id, d.offer.title, d.offer.price_pln):
                   (d.offer.store_id, d.to_dict()) for d in unique}
        active = db.refresh_active(current, scanned,
                                   max_age_hours=float(rules.get("active_max_age_hours", 48)),
                                   persist=not dry_run)
        active.sort(key=_rank_key_dict)
        active = active[:SITE_MAX_DEALS]
    finally:
        if vinted is not None:
            vinted.close()
        db.close()

    summary["deals"] = len(final)
    summary["active"] = len(active)
    summary["bundles"] = len(bundles)
    summary["near_miss"] = len(near_miss)
    summary["seconds"] = round(time.time() - t_start, 1)
    summary["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    bundles_dicts = [d.to_dict() for d in bundles]
    near_dicts = [d.to_dict() for d in near_miss]
    result = {
        "summary": summary,
        "deals": [d.to_dict() for d in final],
        "active": active,
        "bundles": bundles_dicts,
        "near_miss": near_dicts,
        "price_book": price_book_meta,
        "stores": store_report,
    }
    with open(os.path.join(out_dir, f"deals_{mode}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    from .sitegen import render
    render(active, site_dir, summary["generated_at"], demo=False,
           bundles=bundles_dicts, near_miss=near_dicts, price_book=price_book_meta)
    return result

"""Pipeline v3/v5 (Darmowy Tandem + Samouczacy sie Mozg Skanera):
- rownolegle pobieranie 200+ zrodel z kolejkowaniem Longest-Job-First per domena,
- auto-naprawa pustych lub zmienionych adresow wyprzedazy (Shopify + HTML),
- uczenie skutecznosci sklepow, dynamiczna glebokosc skanu i odkrywanie hitow Vinted,
- cennik Vinted 24/7, klasyfikacja (1 szt. + paczki 2 szt. UE per domena + prawie okazje),
- wspolna synchronizacja PC + Chmura (vinted_prices.json, sent_alerts.json, scanner_brain.json).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import yaml

from . import http as http_mod
from .connectors import html as html_conn
from .connectors import shopify as shopify_conn
from .core import filters as F
from .core import matching as M
from .core.learning import ScannerBrain
from .core.valuation import MarketIndex
from .core.vinted import VintedChecker, build_query
from .models import Deal
from .storage.db import Store as StateDB

BLOCK_STATUSES = {"401", "403", "429"}
TIER_RANK = {"VERIFIED": 0, "PRICE_ERROR": 1, "MEGA_DEAL": 2, "MARKET": 3, "CODE_DEAL": 4, "BUNDLE_2X": 5, "NEAR_MISS": 6}
SITE_MAX_DEALS = 200
NEAR_MISS_MAX = 80
MAX_AUTO_HEALS_PER_RUN = 6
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
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read())
        return {x["code"].upper(): float(x["mid"]) for x in data[0]["rates"]
                if x.get("code") and float(x.get("mid") or 0) > 0}
    except Exception:
        return {}


# --- pobieranie sklepow --------------------------------------------------------
def _fetch_store(store: dict, fx: dict) -> tuple[list, str | None]:
    from .connectors import outlets, deals_rss
    conn = store.get("connector")
    if conn == "deals_rss":
        fn = deals_rss.fetch_store
    elif conn in outlets.PARSERS:
        fn = outlets.fetch_store
    elif conn == "shopify":
        fn = shopify_conn.fetch_store
    else:
        fn = html_conn.fetch_store
    default_pages = 2 if conn == "shopify" else 1
    try:
        offers, problem = fn(store, fx, max_pages=int(store.get("max_pages", default_pages)))
    except Exception as e:
        offers, problem = [], f"wyjatek: {type(e).__name__}: {e}"[:200]
    return list(offers or []), problem


def _fetch_all(
    stores: list[dict],
    fx: dict,
    interval: float,
    workers: int,
    domain_concurrency: int = 2,
    est_seconds: dict[str, float] | None = None,
) -> list[tuple]:
    groups: dict[str, list[int]] = {}
    for i, s in enumerate(stores):
        groups.setdefault(M.domain_of(s.get("url", "")) or s["id"], []).append(i)

    est = est_seconds or {}
    # Dzielimy duze domeny (>=4 dzialy, np. 50style, Sizeer, SportSpar, JD) na max 2 rownolegle
    # podgrupy z lekkim rozsunieciem startu i wspolnym bezpiecznikiem blokady (401/403/429).
    tasks: list[tuple[float, list[int], threading.Event, float]] = []
    for dom, idxs in groups.items():
        dom_est = sum(max(1.5, float(est.get(stores[i]["id"], 2.0))) for i in idxs)
        block_ev = threading.Event()
        if workers > 1 and domain_concurrency >= 2 and len(idxs) >= 4:
            part_a = idxs[0::2]
            part_b = idxs[1::2]
            tasks.append((dom_est / 2.0, part_a, block_ev, 0.0))
            tasks.append((dom_est / 2.0, part_b, block_ev, 0.35))
        else:
            tasks.append((dom_est, idxs, block_ev, 0.0))

    # Longest-Job-First wg szacowanego czasu z Mozgu Skanera (najwolniejsze domeny startuja o t=0).
    tasks.sort(key=lambda t: (-t[0], -len(t[1])))
    results: list = [None] * len(stores)

    def work(task: tuple[float, list[int], threading.Event, float]):
        _score, idxs, block_ev, stagger = task
        if stagger > 0:
            time.sleep(stagger)
        prev_elapsed = 0.0
        for n, i in enumerate(idxs):
            if block_ev.is_set():
                results[i] = ([], "429", 0.0)
                continue
            if n:
                wait = max(0.15, interval - prev_elapsed)
                time.sleep(wait)
            t0 = time.monotonic()
            offers, problem = _fetch_store(stores[i], fx)
            prev_elapsed = time.monotonic() - t0
            if problem is not None and str(problem) in BLOCK_STATUSES:
                block_ev.set()
            results[i] = (offers, problem, round(prev_elapsed, 1))

    if workers <= 1 or len(tasks) <= 1:
        for task in tasks:
            work(task)
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(tasks))) as ex:
            list(ex.map(work, tasks))
    return results


def _enrich_html_candidates(cands: list[Deal], limit: int, interval: float = 0.55) -> int:
    """Dociaga podstrony produktow dla top kandydatow ze sklepow HTML bez rozmiarow/SKU."""
    if limit <= 0 or not cands:
        return 0
    targets = [d for d in cands if (not d.offer.sizes or not d.offer.sku or not d.offer.image) and d.offer.url.startswith("http")]
    targets = targets[:limit]
    if not targets:
        return 0
    by_dom: dict[str, list[Deal]] = defaultdict(list)
    for d in targets:
        by_dom[M.domain_of(d.offer.url) or d.offer.store_id].append(d)

    def work(group: list[Deal]) -> int:
        cnt = 0
        prev_elapsed = 0.0
        for i, d in enumerate(group):
            if i and prev_elapsed > 0.05:
                wait = max(0.12, interval - prev_elapsed)
                time.sleep(wait)
            t0 = time.monotonic()
            try:
                if html_conn.enrich_product_page(d.offer):
                    cnt += 1
            except Exception:
                pass
            prev_elapsed = time.monotonic() - t0
        return cnt

    with ThreadPoolExecutor(max_workers=min(12, len(by_dom))) as ex:
        return sum(ex.map(work, sorted(by_dom.values(), key=lambda g: -len(g))))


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
    albo hit z Watchlisty / wyuczonych trendow w zakladce 'Prawie okazje'."""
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


def _offer_dedup_key(o) -> tuple[str, str, float]:
    dom = M.domain_of(o.url) or o.store_id
    clean_u = o.url.split("?")[0].rstrip("/").lower() if o.url.startswith("http") else ""
    ident = clean_u if (clean_u and "/" in clean_u[8:]) else o.title.lower().strip()
    return (dom, ident, round(o.price_pln, 2))


def _resolve_shared_path(out_dir: str, base: str, filename: str) -> str:
    p_out = os.path.join(out_dir, filename)
    if os.path.exists(p_out):
        return p_out
    p_base = os.path.join(base, "data", filename)
    if os.path.exists(p_base):
        return p_base
    return p_out



def _load_fresh_local_picks(path: str, blocked_or_missing_ids: set[str], max_age_hours: float = 12.0) -> dict[str, list[dict]]:
    """W trybie chmury (GitHub Actions) podciaga swieze okazje z lokalnego skanu PC
    (polskie IP) dla sklepow blokujacych serwery chmurowe (np. Sizeer, 50style, 8a, JD, BS)."""
    empty = {"active": [], "code_deals": [], "bundles": [], "near_miss": []}
    if not path or not os.path.exists(path) or not blocked_or_missing_ids:
        return empty
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        gen = str(data.get("generated_at") or "")
        if not gen:
            return empty
        dt = datetime.fromisoformat(gen.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        if age_h > max_age_hours or age_h < -1.0:
            return empty
        out = {}
        for sec in ("active", "code_deals", "bundles", "near_miss"):
            items = data.get(sec) or []
            out[sec] = [
                d for d in items
                if isinstance(d, dict) and str(d.get("store_id") or "") in blocked_or_missing_ids
            ]
        return out
    except Exception:
        return empty


def run(base: str, mode: str = "cloud", batch: int = 0, batches: int = 1,
        offline: bool = False, dry_run: bool = False,
        out_dir: str = "data", site_dir: str = "site",
        max_stores: int | None = None, fast_only: bool = False) -> dict:
    t_start = time.time()
    stage_timings: dict[str, float] = {}
    rules = load_rules(base)
    fx = dict(rules.get("fallback_rates", {}))
    t_fx = time.perf_counter()
    live_fx = fetch_rates() if not offline else {}
    stage_timings["fx_s"] = round(time.perf_counter() - t_fx, 2)
    fx.update(live_fx)
    fx["PLN"] = 1.0
    stores = load_stores(base, mode)
    if fast_only:
        stores = [dict(s, max_pages=1) for s in stores if s.get("connector") == "shopify"]
    if max_stores:
        stores = stores[:max_stores]
    if batches > 1:
        stores = [s for i, s in enumerate(stores) if i % batches == batch]
    watchlist = M.compile_watchlist(load_models(base))
    blacklist = M.compile_blacklist(rules.get("blacklist_substrings", []),
                                    rules.get("blacklist_words", []),
                                    rules.get("blacklist_exceptions", []))

    os.makedirs(out_dir, exist_ok=True)
    http_mod.reset_cache_stats()
    if not offline:
        http_mod.configure_cache(os.path.join(out_dir, "http_cache.db"))
    db_path = os.path.join(out_dir, f"state_{mode}.db")
    shared_sent_read = _resolve_shared_path(out_dir, base, "sent_alerts.json")
    shared_sent_write = os.path.join(out_dir, "sent_alerts.json")
    price_book_read = _resolve_shared_path(out_dir, base, "vinted_prices.json")
    price_book_write = os.path.join(out_dir, "vinted_prices.json")
    brain_read = _resolve_shared_path(out_dir, base, "scanner_brain.json")
    brain_write = os.path.join(out_dir, "scanner_brain.json")
    local_picks_read = _resolve_shared_path(out_dir, base, "local_picks.json")
    local_picks_write = os.path.join(out_dir, "local_picks.json")

    db = StateDB(db_path)
    db.load_shared_sent(shared_sent_read, rules["dedup_days"])
    brain = ScannerBrain(brain_read, persist=not dry_run)
    brain.path = brain_write
    vinted = None
    price_book_meta = {"count": 0, "updated_at": ""}
    try:
        summary = {"mode": mode, "batch": f"{batch + 1}/{batches}" if batches > 1 else "1/1",
                   "fx": "NBP" if live_fx else "zapasowe (rules.yaml)",
                   "stores_total": len(stores), "stores_ok": 0,
                   "stores_empty": 0, "stores_error": 0,
                   "stores_blocked": 0, "stores_cooldown": 0,
                   "stores_throttled": 0, "stores_healed": 0,
                   "offers": 0, "junk_filtered": 0, "discounted": 0, "candidates": 0,
                   "html_enriched": 0, "vinted_enriched": 0, "deals": 0,
                   "code_deals": 0, "bundles": 0, "near_miss": 0,
                   "alerts_skipped_unverified": 0, "active": 0}

        # 1-2. Sklepy (z dynamiczna glebokoscia i kadencja z Mozgu Skanera).
        to_fetch = []
        orig_by_id: dict[str, dict] = {}
        cooldown_ids = set()
        throttled_ids = set()
        for store in stores:
            sid = store["id"]
            orig_by_id[sid] = store
            if db.in_cooldown(sid):
                cooldown_ids.add(sid)
            elif not brain.should_scan(store, mode):
                throttled_ids.add(sid)
            elif not offline:
                to_fetch.append(brain.prepare_store(store, mode))

        est_secs = {
            sid: float(st.get("avg_seconds") or 2.0)
            for sid, st in (brain.stores or {}).items()
            if isinstance(st, dict)
        }
        t_fetch = time.perf_counter()
        fetched = _fetch_all(
            to_fetch, fx, rules["min_interval_seconds"],
            int(rules.get("fetch_workers", 32)),
            domain_concurrency=int(rules.get("domain_concurrency", 2)),
            est_seconds=est_secs,
        ) if to_fetch else []
        stage_timings["fetch_stores_s"] = round(time.perf_counter() - t_fetch, 2)
        t_heal_stage = time.perf_counter()
        by_id = {s["id"]: (s, r) for s, r in zip(to_fetch, fetched)}

        store_report: list[dict] = []
        healed_urls: dict[str, str] = {}
        heals_used = 0
        all_offers = []
        for store in stores:
            sid = store["id"]
            if sid in cooldown_ids:
                summary["stores_cooldown"] += 1
                store_report.append({"id": sid, "status": "cooldown", "offers": 0})
                continue
            if sid in throttled_ids:
                summary["stores_throttled"] += 1
                store_report.append({"id": sid, "status": "throttled", "offers": 0})
                continue
            if sid not in by_id:
                continue
            prep_cfg, (offers, problem, secs) = by_id[sid]

            # Auto-naprawa pustych lub zmienionych adresow wyprzedazy (404 / 0 ofert)
            can_heal = (
                not offline
                and not dry_run
                and heals_used < MAX_AUTO_HEALS_PER_RUN
                and not offers
                and (problem is None or "404" in str(problem))
                and "." in M.domain_of(store.get("url", ""))
                and brain.can_attempt_heal(sid)
            )
            if can_heal:
                heals_used += 1
                t_h = time.time()
                if store.get("connector") == "shopify":
                    rescued, h_url = brain.auto_heal_shopify(store, fx, shopify_conn)
                else:
                    rescued, h_url = brain.auto_heal_html(store, fx, html_conn)
                secs = round(secs + (time.time() - t_h), 1)
                if rescued and h_url:
                    offers, problem = rescued, None
                    healed_urls[sid] = h_url
                    summary["stores_healed"] += 1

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
            if sid in healed_urls or prep_cfg.get("_healed"):
                entry["healed_url"] = healed_urls.get(sid) or prep_cfg.get("url", "")
            store_report.append(entry)
            if status != "blocked":
                all_offers.extend(offers)

        stage_timings["auto_heal_s"] = round(time.perf_counter() - t_heal_stage, 2)
        t_filter = time.perf_counter()
        # Deduplikacja na poziomie domeny (wiele dzialow jednego sklepu = 1 unikalna oferta)
        seen: set[tuple] = set()
        offers_u = []
        for o in all_offers:
            k = _offer_dedup_key(o)
            if k not in seen:
                seen.add(k)
                offers_u.append(o)
        summary["offers"] = len(offers_u)

        # 3. Smieci.
        clean = []
        junk_by_store: Counter = Counter()
        for o in offers_u:
            if M.junk_reason(o.title, o.ptype, blacklist, o.url) or M.only_kids_sizes(o.sizes, o.category):
                junk_by_store[o.store_id] += 1
                continue
            clean.append(o)
        summary["junk_filtered"] = sum(junk_by_store.values())

        # 4. Watchlista + wyuczone chodliwe modele z Mozgu Skanera.
        wl_of: dict[int, str] = {}
        rising_of: dict[int, str] = {}
        for o in clean:
            label, wcat = M.match_watchlist(o.title, o.brand, watchlist, o.category)
            if wcat == "footwear":
                o.category = "footwear"
            wl_of[id(o)] = label
            if not label:
                rising_of[id(o)] = brain.match_rising_model(o.title, o.brand, o.category)

        # 5-6. Kandydaci (standardowi + rozszerzeni dla paczek 2x UE i hitow Watchlisty/Trendow).
        index = MarketIndex(clean)
        min_disc = float(rules.get("min_candidate_discount_pct", 20.0))
        disc_by_store: Counter = Counter()
        cands_by_store: Counter = Counter()
        cands: list[Deal] = []
        for o in clean:
            has_reg_disc = o.discount_pct >= min_disc
            has_code_disc = o.promo_discount_pct >= min_disc
            wl = wl_of.get(id(o), "")
            rising = rising_of.get(id(o), "")
            demand_lbl = wl or rising
            if has_reg_disc or has_code_disc:
                disc_by_store[o.store_id] += 1
                if not (F.passes_price_caps(o, rules)
                        or F.is_high_ticket_price_error(o, rules)
                        or F.passes_code_candidate(o, demand_lbl, rules)
                        or _is_extended_candidate(o, demand_lbl, rules)):
                    continue
                med, nstores = index.lookup(o)
            else:
                med, nstores = index.lookup(o)
                if not F.is_silent_price_anomaly_candidate(o, med, nstores, demand_lbl, rules):
                    continue
            cands_by_store[o.store_id] += 1
            cands.append(Deal(offer=o, market_median_pln=med, market_stores=nstores,
                              watchlist_match=wl, rising_match=rising,
                              vinted_query=build_query(o.brand, o.title),
                              return_risk=M.return_risk_for_store(o.store_name, o.url, o.currency)))
        summary["discounted"] = sum(disc_by_store.values())
        cands.sort(key=lambda d: (0 if (d.watchlist_match or d.rising_match) else 1,
                                  0 if F.passes_price_caps(d.offer, rules) else 1,
                                  -d.offer.discount_pct))
        summary["candidates"] = len(cands)
        for entry in store_report:
            if entry["status"] in ("ok", "empty", "error"):
                entry["discounted"] = disc_by_store.get(entry["id"], 0)
                if junk_by_store.get(entry["id"]):
                    entry["junk"] = junk_by_store[entry["id"]]

        stage_timings["filter_match_s"] = round(time.perf_counter() - t_filter, 2)
        # 6.5. Dociaganie podstron produktow HTML (rozmiary + SKU + Omnibus) dla top kandydatow.
        t_html = time.perf_counter()
        if not offline and cands and not fast_only:
            html_limit = int(rules.get("html_enrich_limit", 28))
            summary["html_enriched"] = _enrich_html_candidates(cands, html_limit)
            cands = [d for d in cands if not d.offer.out_of_stock and not M.only_kids_sizes(d.offer.sizes, d.offer.category)]
        stage_timings["html_enrich_s"] = round(time.perf_counter() - t_html, 2)

        # 7. Vinted: lokalnie live + zapis vinted_prices.json; w chmurze 0 zapytan sieciowych,
        t_vinted = time.perf_counter()
        # ale korzysta ze wspolnego cennika vinted_prices.json i wyuczonych aliasow.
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
                    brain=brain,
                )
                if price_book_read != price_book_write and os.path.exists(price_book_read):
                    vinted.price_book_path = price_book_read
                    vinted._load_price_book()
                    vinted.price_book_path = price_book_write
            else:
                vinted = VintedChecker(
                    db_path, mode="cloud", max_queries=0,
                    cache_ttl_hours=int(v.get("cache_ttl_hours", 24)),
                    min_offers=int(rules.get("min_vinted_offers", 3)),
                    new_only=bool(v.get("new_only", True)),
                    price_quantile=float(v.get("price_quantile", 0.25)),
                    price_book_path=price_book_read if os.path.exists(price_book_read) else None,
                    price_book_ttl_days=float(v.get("price_book_ttl_days", 7.0)),
                    persist_price_book=False,
                    brain=brain,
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

        stage_timings["vinted_s"] = round(time.perf_counter() - t_vinted, 2)
        t_classify = time.perf_counter()
        # 8. Klasyfikacja + plynnosc rozmiarow + wykrywacz spadkow cen + paczki 2x + prawie okazje.
        deals: list[Deal] = []
        code_cands: list[Deal] = []
        bundle_cands: list[Deal] = []
        near_miss: list[Deal] = []
        for d in cands:
            o = d.offer
            demand_lbl = d.watchlist_match or d.rising_match
            d.size_status = M.size_liquidity(o.sizes, o.category, title=f"{o.title} {o.url}")
            fresh, prev = db.record_price(o.store_id, o.title, o.price_pln, persist=not dry_run)
            d.fresh_drop = fresh
            d.prev_price_pln = prev
            ref_for_bundle = d.vinted_median_pln or (d.market_median_pln if d.market_stores >= 2 else None)
            if o.shipping_pln >= float(rules.get("bundle_min_shipping_pln", 25.0)) and ref_for_bundle:
                bp, bm = F.bundle_metrics(o, ref_for_bundle)
                d.bundle_cost_pln = o.bundle_2x_cost_pln
                d.bundle_profit_pln = bp
                d.bundle_multiplier = bm

            tier, profit, mult, verified, note = ("", 0.0, 0.0, False, "")
            if o.discount_pct >= min_disc:
                tier, profit, mult, verified, note = F.classify(
                    o, d.vinted_median_pln, d.vinted_offers,
                    d.market_median_pln, d.market_stores, demand_lbl, rules, mode)
            else:
                tier, profit, mult, verified, note = F.classify_silent_anomaly(
                    o, d.vinted_median_pln, d.vinted_offers,
                    d.market_median_pln, d.market_stores, demand_lbl, rules, mode)
            if tier:
                d.tier, d.estimated_profit_pln, d.multiplier, d.verified, d.note = tier, profit, mult, verified, note
                deals.append(d)
                continue

            if "brak weryfikacji" in note or "brak popytu" in note:
                summary["alerts_skipped_unverified"] += 1

            # Automatyczny "Strzal z kodem" (gdy sklep ma aktywny kod / rabat koszykowy na zywo)
            cp, cm, cver, cnote = F.classify_code_deal(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, demand_lbl, rules)
            if cnote:
                d.tier = "CODE_DEAL"
                d.code_cost_pln = o.effective_promo_cost_pln
                d.code_profit_pln = cp
                d.code_multiplier = cm
                d.estimated_profit_pln = cp
                d.multiplier = cm
                d.verified = cver
                d.note = cnote
                code_cands.append(d)
                continue

            # Paczka 2 sztuk z tego samego sklepu UE (wysylka na pol)
            bp, bm, bver, bnote = F.classify_bundle_2x(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, demand_lbl, rules)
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

            # Prawie okazje (pod kod -10% albo drozszy hit Watchlisty/Trendow) - tylko na strone!
            np, nm, nver, nnote = F.classify_near_miss(
                o, d.vinted_median_pln, d.vinted_offers,
                d.market_median_pln, d.market_stores, demand_lbl, rules)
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

        # Drugi szybki przebieg HTML tylko dla finalistow bez rozmiarow (np. Eastend/Sportano,
        # ktorzy nie zmiescili sie w limicie 28 kandydatow przed klasyfikacja).
        if not offline and unique:
            missing_sizes = [d for d in unique if not d.offer.sizes]
            if missing_sizes:
                extra_enriched = _enrich_html_candidates(missing_sizes, limit=min(20, len(missing_sizes)))
                summary["html_enriched"] += extra_enriched
                filtered_unique: list[Deal] = []
                for d in unique:
                    if d.offer.out_of_stock or M.only_kids_sizes(d.offer.sizes, d.offer.category):
                        continue
                    if d.offer.sizes:
                        d.size_status = M.size_liquidity(
                            d.offer.sizes, d.offer.category, title=f"{d.offer.title} {d.offer.url}"
                        )
                    filtered_unique.append(d)
                unique = filtered_unique
                unique.sort(key=_rank_key)

        # Deduplikacja okazji pod automatyczny "Strzal z kodem"
        code_cands.sort(key=_rank_key)
        code_deals: list[Deal] = []
        seen_code: set[tuple] = set()
        for d in code_cands:
            dom = M.domain_of(d.offer.url) or d.offer.store_id
            ck = (dom, d.offer.title.lower().strip(), round(d.offer.promo_price_pln or d.offer.price_pln, 2))
            pk = (d.offer.title.lower().strip(), round(d.offer.price_pln, 2))
            if ck not in seen_code and pk not in seen_product:
                seen_code.add(ck)
                code_deals.append(d)
        code_deals = code_deals[:NEAR_MISS_MAX]

        # Deduplikacja kandydatow paczek 2 szt. oraz grupowanie koszyka po DOMENIE sklepu
        # (2 rozne dzialy tego samego sklepu UE, np. Asphaltgold Nike + Asphaltgold Apparel = 1 koszyk!).
        bundle_cands.sort(key=_rank_key)
        bundle_unique: list[Deal] = []
        seen_bundle: set[tuple] = set(seen_product)
        for d in bundle_cands:
            dom = M.domain_of(d.offer.url) or d.offer.store_id
            bk = (dom, d.offer.title.lower().strip(), round(d.offer.price_pln, 2))
            pk = (d.offer.title.lower().strip(), round(d.offer.price_pln, 2))
            if bk not in seen_bundle and pk not in seen_product:
                seen_bundle.add(bk)
                bundle_unique.append(d)

        dom_good_counts = Counter(M.domain_of(d.offer.url) or d.offer.store_id for d in unique)
        for d in bundle_unique:
            dom_good_counts[M.domain_of(d.offer.url) or d.offer.store_id] += 1
        bundles = [
            d for d in bundle_unique
            if dom_good_counts[M.domain_of(d.offer.url) or d.offer.store_id] >= 2
        ]

        near_miss.sort(key=_rank_key)
        near_unique: list[Deal] = []
        seen_near: set[tuple] = set()
        for d in near_miss:
            dom = M.domain_of(d.offer.url) or d.offer.store_id
            nk = (dom, d.offer.title.lower().strip(), round(d.offer.price_pln, 2))
            if nk not in seen_near:
                seen_near.add(nk)
                near_unique.append(d)
        near_miss = near_unique[:NEAR_MISS_MAX]

        # 8.5. Zapis wiedzy z przebiegu do Mozgu Skanera (skutecznosc i czas kazdego zrodla).
        deals_by_store = Counter(d.offer.store_id for d in unique)
        bundles_by_store = Counter(d.offer.store_id for d in bundles) + Counter(d.offer.store_id for d in code_deals)
        near_by_store = Counter(d.offer.store_id for d in near_miss)
        for entry in store_report:
            sid = entry["id"]
            st_code = entry["status"]
            if st_code in ("cooldown", "throttled"):
                continue
            orig_s = orig_by_id.get(sid) or {}
            brain.record_store_run(
                sid,
                status=st_code,
                offers=int(entry.get("offers") or 0),
                discounted=int(disc_by_store.get(sid, 0)),
                candidates=int(cands_by_store.get(sid, 0)),
                deals=int(deals_by_store.get(sid, 0)),
                bundles=int(bundles_by_store.get(sid, 0)),
                near_miss=int(near_by_store.get(sid, 0)),
                seconds=float(entry.get("seconds") or 0.0),
                healed_url=healed_urls.get(sid, ""),
                original_url=str(orig_s.get("url") or ""),
            )
        if not dry_run:
            brain.save()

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
        stage_timings["classify_db_s"] = round(time.perf_counter() - t_classify, 2)
    finally:
        if vinted is not None:
            vinted.close()
        if not dry_run:
            brain.save()
        db.close()
        http_mod.configure_cache(None)

    code_dicts = [d.to_dict() for d in code_deals]
    bundles_dicts = [d.to_dict() for d in bundles]
    near_dicts = [d.to_dict() for d in near_miss]
    gen_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if mode == "local" and not dry_run and not offline:
        try:
            with open(local_picks_write, "w", encoding="utf-8") as lpf:
                json.dump({
                    "generated_at": gen_iso,
                    "active": active[:60],
                    "code_deals": code_dicts[:60],
                    "bundles": bundles_dicts[:40],
                    "near_miss": near_dicts[:40],
                }, lpf, ensure_ascii=False, indent=2)
        except Exception:
            pass
    elif mode == "cloud" and not offline:
        ok_cloud_ids = {e["id"] for e in store_report if e["status"] in ("ok", "empty")}
        all_known_ids = {s["id"] for s in load_stores(base, "local")}
        missing_in_cloud = all_known_ids - ok_cloud_ids
        lp = _load_fresh_local_picks(local_picks_read, missing_in_cloud, max_age_hours=12.0)
        def _merge_dicts(primary: list[dict], extra: list[dict], lim: int) -> list[dict]:
            if not extra:
                return primary
            seen_k = {(str(x.get("title", "")).lower().strip(), round(float(x.get("price_pln") or 0), 1)) for x in primary}
            merged = list(primary)
            for x in extra:
                k = (str(x.get("title", "")).lower().strip(), round(float(x.get("price_pln") or 0), 1))
                if k not in seen_k:
                    seen_k.add(k)
                    merged.append(x)
            merged.sort(key=_rank_key_dict)
            return merged[:lim]
        active = _merge_dicts(active, lp["active"], SITE_MAX_DEALS)
        code_dicts = _merge_dicts(code_dicts, lp["code_deals"], NEAR_MISS_MAX)
        bundles_dicts = _merge_dicts(bundles_dicts, lp["bundles"], NEAR_MISS_MAX)
        near_dicts = _merge_dicts(near_dicts, lp["near_miss"], NEAR_MISS_MAX)

    brain_meta = brain.summary()
    summary["deals"] = len(final)
    summary["active"] = len(active)
    summary["code_deals"] = len(code_dicts)
    summary["bundles"] = len(bundles_dicts)
    summary["near_miss"] = len(near_dicts)
    summary["brain"] = {
        "gold_stores": brain_meta["gold_stores"],
        "healed_stores": brain_meta["healed_stores"],
        "rising_models": brain_meta["rising_models"],
        "learned_aliases": brain_meta["learned_aliases"],
    }
    summary["http_cache"] = http_mod.cache_stats()
    summary["generated_at"] = gen_iso
    t_site = time.perf_counter()
    from .sitegen import render
    render(active, site_dir, summary["generated_at"], demo=False,
           bundles=bundles_dicts, near_miss=near_dicts, price_book=price_book_meta,
           brain_summary=brain_meta, store_scores=brain.stores, code_deals=code_dicts)
    stage_timings["sitegen_s"] = round(time.perf_counter() - t_site, 2)
    summary["timings"] = stage_timings
    summary["seconds"] = round(time.time() - t_start, 1)
    result = {
        "summary": summary,
        "deals": [d.to_dict() for d in final],
        "active": active,
        "code_deals": code_dicts,
        "bundles": bundles_dicts,
        "near_miss": near_dicts,
        "price_book": price_book_meta,
        "brain": brain_meta,
        "stores": store_report,
    }
    with open(os.path.join(out_dir, f"deals_{mode}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result

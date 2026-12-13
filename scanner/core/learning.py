"""Samouczacy sie mozg skanera (v5): pamiec skutecznosci sklepow, auto-naprawa
zmienionych adresow wyprzedazy (Shopify + HTML), priorytetyzacja glebokosci skanu,
pamiec martwych/skutecznych zapytan Vinted oraz automatyczne odkrywanie chodliwych
modeli spoza recznej Watchlisty (data/scanner_brain.json - 0 zl, synchronizowany PC + Chmura).
"""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urljoin, urlparse

from ..http import fetch
from . import matching as M

BRAIN_VERSION = 1
_BRAND_TOKS = {t for aliases in M.BRAND_ALIASES.values() for a in aliases for t in M.norm(a).split()}
_KIDS_GUARD_TOKS = {
    "bp", "bt", "bg", "gg", "gs", "ps", "td", "yth", "jr", "jnr",
    "kids", "kid", "junior", "juniors", "preschool", "toddler", "infant", "crib",
}
_WEAK_MODEL_TOKS = {
    "ox", "hi", "lo", "low", "mid", "high", "og", "se", "sp", "prm", "pro", "plus",
    "air", "max", "run", "club", "sport", "classic", "classics", "essential", "essentials",
    "originals", "original", "retro", "vintage", "sunset", "kapturem", "przez", "glowe",
    "white", "black", "red", "blue", "green", "grey", "gray", "pink", "beige", "brown",
    "cream", "navy", "olive", "orange", "yellow", "purple", "silver", "gold", "metallic",
    "pant", "pants", "short", "shorts", "shirt", "tshirt", "tee", "hoodie", "jacket",
    "bluza", "kurtka", "spodnie", "szorty", "koszulka", "trampki", "buty", "sneaker",
    "sneakers", "shoes", "shoe", "longsleeve", "polar", "fleece", "knit",
}


def _distinctive_tokens(text: str) -> list[str]:
    clean = re.sub(r"\s*\[[^\]]+\]\s*$", "", text or "")
    toks = [w for w in M.norm(clean).split() if w not in _BRAND_TOKS]
    return [w for w in toks if w not in _WEAK_MODEL_TOKS and (len(w) >= 3 or any(c.isdigit() for c in w))]


def _is_valid_rising_key(key: str, category: str = "") -> bool:
    toks = [w for w in M.norm(key).split() if w not in _BRAND_TOKS]
    if not toks or any(w in _KIDS_GUARD_TOKS for w in toks):
        return False
    dist = _distinctive_tokens(key)
    if not dist:
        return False
    if category == "apparel" and len(toks) == 1 and not any(c.isdigit() for c in toks[0]):
        return False
    return True


def _is_valid_alias(signature: str, winning_query: str) -> bool:
    if not signature or not winning_query:
        return False
    sig_clean = re.sub(r"\s*\[[^\]]+\]\s*$", "", signature)
    sig_toks = set(M.norm(sig_clean).split())
    if sig_toks & _KIDS_GUARD_TOKS:
        return False
    win_dist = set(_distinctive_tokens(winning_query))
    if not win_dist:
        return False
    sig_dist = set(_distinctive_tokens(sig_clean))
    # Alias musi zachowywac co najmniej jedno konkretne slowo modelu z oryginalnej sygnatury
    # (np. Converse Weapon OX nie moze mapowac sie na Converse A/S Ox po samym 'ox').
    return bool(win_dist & sig_dist)
MAX_DEAD_QUERIES = 600
DEAD_QUERY_TTL_DAYS = 5.0
MAX_QUERY_ALIASES = 500
MAX_RISING_MODELS = 150

_SALE_COLL_EXACT_RE = re.compile(
    r"^(?:sale|outlet|wyprzedaz|wyprzedaze|promocje|promocoes|rebajas|saldi|soldes|"
    r"angebote|clearance|markdowns|archive-sale|archive|sale-1|udsalg|tilbud|rea|ale|sleva|"
    r"end-of-season-sale(?:-1)?|super-sale|final-sale)$",
    re.I,
)
_SALE_COLL_PART_RE = re.compile(
    r"sale|outlet|wyprzeda|promoc|rebaj|saldi|soldes|angeb|clear|mark|udsalg|tilbud|"
    r"rea\b|ale\b|sleva|archiv|redu|last-chance|special-price|off\b",
    re.I,
)
_KIDS_COLL_RE = re.compile(r"kids|junior|kinder|dziec|baby|enfant|bambin|youth|girls|boys", re.I)

_HTML_SALE_HREF_RE = re.compile(
    r'href=["\']([^"\']*(?:wyprzeda|outlet|promocj|przecen|sale|clearance|okazj|sdiscount|spromo|promotions)[^"\']*)["\']',
    re.I,
)
_HTML_FALLBACK_PATHS = (
    "/Przecena-sdiscount-pol.html",
    "/Promocja-spromo-pol.html",
    "/wyprzedaz",
    "/outlet",
    "/promocje",
    "/sale",
    "/wyprzedaze.html",
    "/pl/promotions",
)


def _root_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else ""


class ScannerBrain:
    """Trwala pamiec uczenia skanera zapisywana w lekkim pliku JSON (data/scanner_brain.json)."""

    def __init__(self, path: str | None = None, persist: bool = True):
        self.path = path
        self.persist = persist
        self.dirty = False
        self.stores: dict[str, dict] = {}
        self.dead_queries: dict[str, float] = {}
        self.query_aliases: dict[str, dict] = {}
        self.rising_models: dict[str, dict] = {}
        self._rising_compiled: list[tuple[str, str, list[str]]] | None = None
        if path and os.path.exists(path):
            self._load()

    def _load(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            self.stores = dict(data.get("stores") or {})
            now = time.time()
            ttl = DEAD_QUERY_TTL_DAYS * 86400
            self.dead_queries = {
                str(k): float(ts)
                for k, ts in (data.get("dead_queries") or {}).items()
                if isinstance(ts, (int, float)) and now - float(ts) <= ttl
            }
            raw_aliases = dict(data.get("query_aliases") or {})
            self.query_aliases = {
                k: v for k, v in raw_aliases.items()
                if isinstance(v, dict) and _is_valid_alias(str(k), str(v.get("query") or ""))
            }
            raw_rising = dict(data.get("rising_models") or {})
            self.rising_models = {
                k: v for k, v in raw_rising.items()
                if isinstance(v, dict) and _is_valid_rising_key(str(k), str(v.get("category") or ""))
            }
        except Exception:
            self.stores = {}
            self.dead_queries = {}
            self.query_aliases = {}
            self.rising_models = {}

    def save(self):
        if not (self.path and self.persist and self.dirty):
            return
        now = time.time()
        ttl = DEAD_QUERY_TTL_DAYS * 86400
        dead_fresh = {k: round(ts, 1) for k, ts in self.dead_queries.items() if now - ts <= ttl}
        if len(dead_fresh) > MAX_DEAD_QUERIES:
            dead_fresh = dict(sorted(dead_fresh.items(), key=lambda kv: -kv[1])[:MAX_DEAD_QUERIES])
        if len(self.query_aliases) > MAX_QUERY_ALIASES:
            self.query_aliases = dict(
                sorted(self.query_aliases.items(), key=lambda kv: -float(kv[1].get("ts") or 0))[:MAX_QUERY_ALIASES]
            )
        if len(self.rising_models) > MAX_RISING_MODELS:
            self.rising_models = dict(
                sorted(
                    self.rising_models.items(),
                    key=lambda kv: (-int(kv[1].get("hits") or 0), -int(kv[1].get("offers") or 0)),
                )[:MAX_RISING_MODELS]
            )
        payload = {
            "version": BRAIN_VERSION,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "summary": self.summary(),
            "stores": self.stores,
            "rising_models": self.rising_models,
            "query_aliases": self.query_aliases,
            "dead_queries": dead_fresh,
        }
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        self.dirty = False

    # --- inteligencja sklepow --------------------------------------------------
    def store_entry(self, store_id: str) -> dict:
        return self.stores.get(store_id) or {}

    def prepare_store(self, store: dict, mode: str = "cloud") -> dict:
        """Zwraca kopie konfiguracji sklepu wzbogacona o wyuczone parametry:
        - auto-naprawiony adres URL (healed_url),
        - wyuczona glebokosc stronicowania (gold -> glebiej, cold -> 1 strona)."""
        cfg = dict(store)
        st = self.stores.get(store["id"])
        if not st:
            return cfg
        healed = st.get("healed_url")
        if healed and isinstance(healed, str) and healed.startswith("http"):
            # Uzyj auto-naprawionego URL tylko gdy bazowy URL z configu sie nie zmienil
            if st.get("healed_from") in (None, "", store.get("url")):
                cfg["url"] = healed
                cfg["_healed"] = True
        base_pages = int(store.get("max_pages", 2 if store.get("connector") == "shopify" else 1))
        tier = st.get("tier", "active")
        if tier == "gold":
            cap = 4 if store.get("connector") == "shopify" else 3
            cfg["max_pages"] = min(cap, max(base_pages, base_pages + 1))
        elif tier in ("cold", "flaky"):
            cfg["max_pages"] = 1
        return cfg

    def should_scan(self, store: dict, mode: str = "cloud", now: float | None = None) -> bool:
        """W chmurze (co 1 h) sklepy trwale puste ('cold', seria >= 6 pustych przebiegow
        mimo proby auto-naprawy) albo awaryjne ('flaky', seria >= 4 bledow) sa odpytywane
        co 6 godzin zamiast co godzine. Lokalny skan sprawdza wszystkie."""
        if mode == "local":
            return True
        st = self.stores.get(store["id"])
        if not st:
            return True
        now = time.time() if now is None else now
        last_ts = float(st.get("last_checked_ts") or 0)
        if st.get("tier") == "cold" and int(st.get("empty_streak") or 0) >= 6 and st.get("heal_tried_ts"):
            return (now - last_ts) >= 6 * 3600
        if st.get("tier") == "flaky" and int(st.get("fail_streak") or 0) >= 4:
            return (now - last_ts) >= 6 * 3600
        return True

    def record_store_run(
        self,
        store_id: str,
        *,
        status: str,
        offers: int,
        discounted: int,
        candidates: int,
        deals: int,
        bundles: int,
        near_miss: int,
        seconds: float,
        healed_url: str = "",
        original_url: str = "",
        now: float | None = None,
    ):
        now = time.time() if now is None else now
        st = dict(self.stores.get(store_id) or {})
        runs = int(st.get("runs") or 0) + 1
        ok_runs = int(st.get("ok_runs") or 0) + (1 if status == "ok" else 0)
        empty_runs = int(st.get("empty_runs") or 0) + (1 if status == "empty" else 0)
        err_runs = int(st.get("error_runs") or 0) + (1 if status in ("error", "blocked") else 0)

        empty_streak = (int(st.get("empty_streak") or 0) + 1) if status == "empty" else (0 if status == "ok" else int(st.get("empty_streak") or 0))
        fail_streak = (int(st.get("fail_streak") or 0) + 1) if status in ("error", "blocked") else 0

        prev_sec = float(st.get("avg_seconds") or seconds or 0.0)
        avg_sec = round(0.7 * prev_sec + 0.3 * float(seconds or 0.0), 2) if runs > 1 else round(float(seconds or 0.0), 2)

        prev_off = float(st.get("offers_ema") or offers)
        offers_ema = round(0.7 * prev_off + 0.3 * float(offers), 1) if runs > 1 else round(float(offers), 1)

        tot_cands = int(st.get("candidates_total") or 0) + int(candidates)
        tot_deals = int(st.get("deals_total") or 0) + int(deals) + int(bundles)
        tot_near = int(st.get("near_miss_total") or 0) + int(near_miss)

        # Wyliczanie oceny skutecznosci zrodla (0..100)
        rel = ok_runs / max(1, runs)
        run_signal = (
            min(40.0, deals * 25.0 + bundles * 15.0 + near_miss * 6.0)
            + min(25.0, candidates * 2.5)
            + min(15.0, discounted * 0.4)
            + (20.0 * rel)
        )
        if avg_sec > 8.0:
            run_signal = max(0.0, run_signal - 5.0)
        prev_score = float(st.get("yield_score") or run_signal)
        score = round(0.65 * prev_score + 0.35 * run_signal, 1) if runs > 1 else round(run_signal, 1)
        if tot_deals > 0:
            score = max(score, 65.0)

        if fail_streak >= 3:
            tier = "flaky"
        elif empty_streak >= 4 and tot_deals == 0:
            tier = "cold"
        elif tot_deals >= 1 or score >= 60.0:
            tier = "gold"
        else:
            tier = "active"

        st.update({
            "runs": runs,
            "ok_runs": ok_runs,
            "empty_runs": empty_runs,
            "error_runs": err_runs,
            "empty_streak": empty_streak,
            "fail_streak": fail_streak,
            "avg_seconds": avg_sec,
            "offers_ema": offers_ema,
            "candidates_total": tot_cands,
            "deals_total": tot_deals,
            "near_miss_total": tot_near,
            "yield_score": score,
            "tier": tier,
            "last_status": status,
            "last_checked_ts": round(now, 1),
        })
        if deals + bundles > 0:
            st["last_deal_ts"] = round(now, 1)
        if healed_url:
            st["healed_url"] = healed_url
            if original_url:
                st["healed_from"] = original_url
            st["healed_ts"] = round(now, 1)
        self.stores[store_id] = st
        self.dirty = True

    def store_priority_bonus(self, store_id: str) -> float:
        """Bonus priorytetu w kolejce Vinted dla ofert ze sprawdzonych zrodel."""
        st = self.stores.get(store_id)
        if not st:
            return 0.0
        if st.get("tier") == "gold":
            return 12.0
        return min(8.0, float(st.get("yield_score") or 0.0) * 0.1)

    # --- auto-naprawa pustych lub zmienionych adresow wyprzedazy ---------------
    def can_attempt_heal(self, store_id: str, cooldown_hours: float = 24.0, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        st = self.stores.get(store_id) or {}
        last = float(st.get("heal_tried_ts") or 0)
        return (now - last) >= cooldown_hours * 3600

    def mark_heal_tried(self, store_id: str, now: float | None = None):
        now = time.time() if now is None else now
        st = dict(self.stores.get(store_id) or {})
        st["heal_tried_ts"] = round(now, 1)
        self.stores[store_id] = st
        self.dirty = True

    def auto_heal_shopify(self, store: dict, fx: dict, shopify_conn) -> tuple[list, str]:
        """Gdy sklep Shopify zwraca 0 przecenionych ofert (np. zmienil /collections/sale
        na /collections/end-of-season-sale-1 albo w configu byl sam korzen domeny),
        przeszukuje /collections.json i znajduje aktywna kolekcje wyprzedazy."""
        root = _root_of(store.get("url", ""))
        if not root:
            return [], ""
        self.mark_heal_tried(store["id"])
        st, body = fetch(f"{root}/collections.json?limit=250", accept_json=True, timeout=8.0, retries=0)
        cands: list[str] = []
        if st == 200 and body:
            try:
                scored = []
                for c in json.loads(body).get("collections", []) or []:
                    h = str(c.get("handle") or "").strip()
                    t = str(c.get("title") or "").strip()
                    cnt = int(c.get("products_count") or 0)
                    if not h or _KIDS_COLL_RE.search(f"{h} {t}"):
                        continue
                    if _SALE_COLL_EXACT_RE.match(h):
                        scored.append((0, -cnt, h))
                    elif _SALE_COLL_PART_RE.search(f"{h} {t}"):
                        scored.append((1, -cnt, h))
                scored.sort()
                cands = [f"{root}/collections/{h}" for _, _, h in scored[:4]]
            except Exception:
                pass
        for fallback in (f"{root}/collections/sale", f"{root}/collections/outlet", f"{root}/collections/wyprzedaz"):
            if fallback not in cands:
                cands.append(fallback)

        cur_url = (store.get("url") or "").rstrip("/")
        best_offs: list = []
        best_url = ""
        for u in cands[:4]:
            if u.rstrip("/") == cur_url:
                continue
            qst, qbody = fetch(f"{u}/products.json?limit=250&page=1", accept_json=True, timeout=9.0, retries=0)
            if qst != 200 or not qbody:
                continue
            try:
                prods = json.loads(qbody).get("products", [])
            except Exception:
                continue
            if not prods:
                continue
            probe_cfg = dict(store, url=u)
            offs = shopify_conn.parse_products(prods, probe_cfg, fx, root)
            if len(offs) > len(best_offs):
                best_offs = offs
                best_url = u
            if len(best_offs) >= 15:
                break
        return best_offs, best_url

    def auto_heal_html(self, store: dict, fx: dict, html_conn) -> tuple[list, str]:
        """Gdy sklep HTML zwraca 0 ofert pod dotychczasowym URL-em, sprawdza strone
        glowna w poszukiwaniu aktualnego linku wyprzedazy / outletu."""
        root = _root_of(store.get("url", ""))
        if not root:
            return [], ""
        self.mark_heal_tried(store["id"])
        cur_url = (store.get("url") or "").rstrip("/")
        cands: list[str] = []
        st, home = fetch(root + "/", timeout=8.0, retries=0)
        if st == 200 and home:
            dom = M.domain_of(root)
            for m in _HTML_SALE_HREF_RE.finditer(home):
                href = m.group(1).strip().replace("&amp;", "&")
                low = href.lower()
                if any(b in low for b in ("javascript:", "#", ".css", ".js", ".jpg", ".png", "dziec", "kids", "junior", "salewa")):
                    continue
                full = urljoin(root + "/", href)
                if M.domain_of(full) == dom and full.rstrip("/") != cur_url and full not in cands:
                    cands.append(full)
            cands.sort(key=lambda u: len(urlparse(u).path))
        for p in _HTML_FALLBACK_PATHS:
            gu = root + p
            if gu.rstrip("/") != cur_url and gu not in cands:
                cands.append(gu)

        best_offs: list = []
        best_url = ""
        for u in cands[:3]:
            ust, ubody = fetch(u, timeout=9.0, retries=0)
            if ust != 200 or not ubody:
                continue
            probe_cfg = dict(store, url=u)
            offs = html_conn.parse_page(ubody, probe_cfg, fx, page_url=u)
            disc = [o for o in offs if o.original_price_pln and o.original_price_pln > o.price_pln]
            if len(disc) > len([x for x in best_offs if x.original_price_pln and x.original_price_pln > x.price_pln]):
                best_offs = offs
                best_url = u
            if len(disc) >= 10:
                break
        return best_offs, best_url

    # --- uczenie zapytan Vinted i odkrywanie chodliwych modeli -----------------
    def is_dead_query(self, key: str, now: float | None = None) -> bool:
        ts = self.dead_queries.get(key)
        if ts is None:
            return False
        now = time.time() if now is None else now
        if now - ts > DEAD_QUERY_TTL_DAYS * 86400:
            return False
        return True

    def remember_dead_query(self, key: str, now: float | None = None):
        now = time.time() if now is None else now
        self.dead_queries[key] = round(now, 1)
        self.dirty = True

    def clear_dead_query(self, key: str):
        if key in self.dead_queries:
            del self.dead_queries[key]
            self.dirty = True

    def learned_alias(self, signature: str) -> str:
        entry = self.query_aliases.get(signature)
        if not entry:
            return ""
        q = str(entry.get("query") or "")
        return q if _is_valid_alias(signature, q) else ""

    def remember_query_alias(self, signature: str, winning_query: str, offers: int, now: float | None = None):
        if not signature or not winning_query or signature == winning_query or offers < 3:
            return
        if not _is_valid_alias(signature, winning_query):
            return
        now = time.time() if now is None else now
        self.query_aliases[signature] = {
            "query": winning_query,
            "offers": int(offers),
            "ts": round(now, 1),
        }
        self.dirty = True

    def learn_rising_model(
        self,
        *,
        brand: str,
        query: str,
        category: str,
        median_pln: float,
        offers: int,
         already_on_watchlist: bool = False,
        now: float | None = None,
    ):
        """Automatycznie dopisuje do wyuczonych hitow modele spoza recznej Watchlisty,
        ktore maja wysoki realny popyt na polskim Vinted (>=12 nowych ofert i P25 >= 180 zl)."""
        if already_on_watchlist or not brand or not query:
            return
        if offers < 12 or median_pln < 180.0:
            return
        clean_q = re.sub(r"\s*\[[^\]]+\]\s*$", "", query).strip()
        if len(clean_q.split()) < 2:
            return
        key = M.norm(clean_q).strip()
        if not key or not _is_valid_rising_key(key, category):
            return
        now = time.time() if now is None else now
        prev = self.rising_models.get(key) or {}
        hits = int(prev.get("hits") or 0) + 1
        self.rising_models[key] = {
            "label": clean_q,
            "brand": brand,
            "category": category,
            "price_p25": round(float(median_pln), 2),
            "offers": max(int(offers), int(prev.get("offers") or 0)),
            "hits": hits,
            "ts": round(now, 1),
        }
        self._rising_compiled = None
        self.dirty = True

    def match_rising_model(self, title: str, brand: str, category: str = "") -> str:
        """Sprawdza, czy oferta pasuje do modelu odkrytego automatycznie przez skaner."""
        if not brand or not self.rising_models:
            return ""
        if self._rising_compiled is None:
            comp = []
            for key, info in self.rising_models.items():
                b_fam = M.brand_family(str(info.get("brand") or ""))
                cat = str(info.get("category") or "")
                if not _is_valid_rising_key(key, cat):
                    continue
                toks = [w for w in key.split() if w not in _BRAND_TOKS]
                if toks:
                    comp.append((str(info.get("label") or key), b_fam, cat, toks))
            self._rising_compiled = comp
        fam = M.brand_family(brand)
        t_norm = M.norm(title)
        for label, b_fam, cat, toks in self._rising_compiled:
            if b_fam and b_fam != fam:
                continue
            if cat and category and cat != category:
                continue
            if all(f" {tok} " in t_norm for tok in toks):
                return label
        return ""

    def summary(self) -> dict:
        tiers = {"gold": 0, "active": 0, "cold": 0, "flaky": 0}
        healed = 0
        for st in self.stores.values():
            t = str(st.get("tier") or "active")
            tiers[t] = tiers.get(t, 0) + 1
            if st.get("healed_url"):
                healed += 1
        top_stores = sorted(
            (
                {"id": sid, "score": float(st.get("yield_score") or 0), "deals": int(st.get("deals_total") or 0)}
                for sid, st in self.stores.items()
            ),
            key=lambda x: (-x["deals"], -x["score"]),
        )[:10]
        return {
            "tracked_stores": len(self.stores),
            "gold_stores": tiers.get("gold", 0),
            "healed_stores": healed,
            "cold_throttled": tiers.get("cold", 0),
            "rising_models": len(self.rising_models),
            "learned_aliases": len(self.query_aliases),
            "dead_queries_cached": len(self.dead_queries),
            "top_stores": top_stores,
        }

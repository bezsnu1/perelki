#!/usr/bin/env python3
"""Perełki: skaner okazji ubraniowych pod resell na Vinted.

Co robi (wszystko za darmo):
  1. Pobiera /products.json ze sklepów Shopify (shops.json + automatycznie odkryte z candidates.txt).
  2. Wyłapuje markowe produkty z dużym rabatem lub nagłym spadkiem ceny (błąd cenowy).
  3. Sprawdza ceny podobnych ofert na Vinted i liczy szacowany zysk.
  4. Czyta RSS portali z okazjami (błędy cenowe).
  5. Wysyła alerty na Telegram.
"""
import argparse
import html
import json
import os
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
NOISE = {"men", "mens", "men's", "women", "womens", "women's", "unisex", "the", "and", "with", "new",
         "ss23", "ss24", "ss25", "aw23", "aw24", "aw25", "fw23", "fw24", "fw25", "sale", "-", "–", "|"}


# ----------------------------------------------------------------------------- HTTP
def http_get(url, params=None, headers=None, timeout=20, retries=2):
    h = {"User-Agent": UA, "Accept": "application/json,text/html,*/*;q=0.8"}
    if headers:
        h.update(headers)
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code in (429, 503) and attempt < retries:
                time.sleep(2 + attempt * 3)
                continue
            return r
        except requests.RequestException:
            if attempt < retries:
                time.sleep(1 + attempt)
    return None


def now_ts():
    return int(time.time())


# ----------------------------------------------------------------------------- stan
def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_state(path):
    st = load_json(path, {})
    old_prices = st.pop("prices", None)                      # migracja: dotychczasowe ostatnie ceny = start historii
    if old_prices and "maxp" not in st:
        t0 = now_ts()
        st["maxp"] = {k: [v, t0] for k, v in old_prices.items()}
    for k, v in (("maxp", {}), ("alerts", {}), ("shops", {}), ("extra_shops", []), ("tested", []),
                 ("vinted", {}), ("vstats", {"ok": 0, "err": 0, "last": None}), ("last_funnel", {}), ("near", []), ("seen_links", {}), ("daily", {}), ("last_summary", "")):
        st.setdefault(k, v)
    return st


def save_state(path, st):
    Path(path).write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ----------------------------------------------------------------------------- kursy
def get_rates(cfg):
    rates = dict(cfg["rates_to_pln"])
    r = http_get("https://api.frankfurter.app/latest", params={"from": "PLN"}, timeout=10, retries=0)
    try:
        if r is not None and r.status_code == 200:
            for cur, per_pln in r.json().get("rates", {}).items():
                if per_pln:
                    rates[cur] = 1.0 / per_pln
    except (ValueError, ZeroDivisionError):
        pass
    return rates


# ----------------------------------------------------------------------------- Shopify
def fetch_shop_products(shop, cfg):
    base = "https://" + shop["domain"]
    path = shop.get("path", "/products.json")
    products = []
    for page in range(1, shop.get("max_pages", cfg["max_pages"]) + 1):
        r = http_get(f"{base}{path}", params={"limit": 250, "page": page})
        if r is None or r.status_code != 200:
            if page == 1:
                return None
            break
        try:
            items = r.json().get("products", [])
        except ValueError:
            return None if page == 1 else products
        if not items:
            break
        products += items
        if len(items) < 250:
            break
        time.sleep(0.3)
    return products


CANON = {}


def brand_pattern(brands):
    CANON.clear()
    CANON.update({b.lower(): b for b in brands})
    parts = sorted((re.escape(b.lower()) for b in brands), key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(" + "|".join(parts) + r")(?![a-z0-9])")


SIZE_OPTION_NAMES = ("size", "rozmiar", "größe", "grosse", "taille", "talla", "taglia", "maat")
LETTER_SIZES = {"xxs", "xs", "s", "m", "l", "xl", "xxl", "xxxl", "2xl", "3xl"}


def size_index(product):
    """Który z option1/2/3 to rozmiar (a nie kolor)."""
    for opt in product.get("options", []) or []:
        if any(n in str(opt.get("name", "")).lower() for n in SIZE_OPTION_NAMES):
            return int(opt.get("position", 1))
    return 1


def size_ok(size, cfg):
    """True, jeśli rozmiar pasuje do filtra (albo filtr wyłączony / rozmiar nieznany)."""
    sz = cfg.get("sizes") or {}
    if not sz.get("enabled") or not size:
        return True
    low = str(size).lower().strip()
    if low in ("one size", "os", "onesize", "one-size", "uni", "default title"):
        return bool(sz.get("allow_one_size", True))
    letters = {x.lower() for x in sz.get("letters", [])}
    for tok in re.findall(r"[a-z0-9]+", low):
        if tok in LETTER_SIZES:
            return tok in letters
    m = re.search(r"\d+(?:[.,]\d+)?", low)
    if m:
        n = float(m.group(0).replace(",", "."))
        return any(lo <= n <= hi for lo, hi in sz.get("ranges", []))
    return True


KIDS_RE = re.compile(r"(?<![a-z])(kids?|junior|jr|youth|kinder|toddler|infant|baby|boys?|girls?|gs|ps|td|"
                     r"dzieci\w*|dziec\w*|ch[łl]opi\w*|dziewcz\w*|maluch\w*|niemowl\w*)(?![a-z])")


def is_kids(product):
    tags = product.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    blob = " ".join([str(product.get("title", "")), str(product.get("product_type", "")), " ".join(map(str, tags))]).lower()
    return bool(KIDS_RE.search(blob))


SHOE_RE = re.compile(r"(?<![a-z])(sneakers?|shoes?|trainers?|boots?(?!\s*cut)|buty|obuwie|trampki|klapki|sanda\w*|slides?|"
                     r"clogs?|loafers?|cleats?|kicks|footwear)(?![a-z])")


def is_shoe(product):
    tags = product.get("tags") or []
    if isinstance(tags, str):
        tags = tags.split(",")
    blob = " ".join([str(product.get("title", "")), str(product.get("product_type", "")), " ".join(map(str, tags))]).lower()
    return bool(SHOE_RE.search(blob))


def is_popular_shoe(title, brand, cfg):
    """Czy tytuł zawiera popularny model buta tej marki (lista w config.json → shoes.popular_models)."""
    models = cfg.get("shoes", {}).get("popular_models", {}).get(brand.lower(), [])
    t = re.sub(r"[\u2019']", "", str(title).lower())
    for m in models:
        pat = r"(?<![a-z0-9])" + r"[\s-]*".join(re.escape(w) for w in m.lower().split()) + r"(?![a-z0-9])"
        if re.search(pat, t):
            return True
    return False


def parse_offer(product, shop, cfg, rates, bre):
    hay = f"{product.get('vendor', '')} {product.get('title', '')}".lower()
    m = bre.search(hay)
    if not m:
        return None
    ptype = (product.get("product_type") or "").lower()
    if any(re.search(r"(?<![a-z])" + re.escape(k), hay) or re.search(r"(?<![a-z])" + re.escape(k), ptype)
           for k in cfg["exclude_keywords"]):
        return None
    kids = is_kids(product)
    shoe = is_shoe(product)
    brand_name = CANON.get(m.group(1), m.group(1))
    popular = shoe and is_popular_shoe(product.get("title", ""), brand_name, cfg)
    kcfg = cfg.get("kids", {})
    if kids and not kcfg.get("enabled", True):
        return None
    best = None
    sizes = []
    sidx = size_index(product)
    for v in product.get("variants", []):
        if not v.get("available"):
            continue
        size_raw = v.get(f"option{sidx}") or v.get("title")
        if not kids and not size_ok(size_raw, cfg):       # dzieci: wszystkie rozmiary (92, 128, 6-7 lat, 30 EU…)
            continue
        try:
            price = float(v["price"])
            cmp_ = float(v["compare_at_price"]) if v.get("compare_at_price") else 0.0
        except (TypeError, ValueError, KeyError):
            continue
        if price <= 0:
            continue
        if size_raw and size_raw != "Default Title":
            sizes.append(str(size_raw))
        if best is None or price < best[0]:
            best = (price, cmp_)
    if best is None:
        return None
    price, cmp_ = best
    cur = shop.get("currency", "EUR")
    rate = rates.get(cur, 1.0)
    if cur == "PLN":                                   # sklep polski: paczkomat/kurier krajowy
        region, ship, factor = "PL", cfg["pl_ship_pln"], 1.0
    elif cur in cfg["non_eu_currencies"]:              # spoza UE: VAT importowy (+ ewentualne cło)
        region, ship, factor = "NON_EU", cfg["non_eu_ship_pln"], cfg["non_eu_import_factor"]
    else:                                              # UE: kurier do domu / punkt odbioru
        region, ship, factor = "EU", cfg["default_ship_pln"], 1.0
    ship = shop.get("ship_pln", ship)
    img = None
    if product.get("images"):
        img = product["images"][0].get("src")
    elif product.get("image"):
        img = product["image"].get("src")
    return {
        "key": f"{shop['domain']}:{product.get('id')}",
        "shop": shop["domain"], "title": product.get("title", ""), "vendor": product.get("vendor", ""),
        "brand": CANON.get(m.group(1), m.group(1)), "url": f"https://{shop['domain']}/products/{product.get('handle')}",
        "image": img, "price": price, "compare_at": cmp_, "currency": cur,
        "price_pln": price * rate, "compare_pln": cmp_ * rate,
        "landed_pln": price * rate * factor, "region": region,
        "discount": (1 - price / cmp_) if cmp_ > price else 0.0,
        "sizes": sorted(set(sizes))[:10], "type": product.get("product_type", ""),
        "ship_pln": ship,
        "keys": style_keys(product, CANON.get(m.group(1), m.group(1))),
        "kids": kids,
        "category": "shoes" if shoe else "clothes",
        "popular": popular,
    }


# ----------------------------------------------------------------------------- weryfikacja ceny w innych sklepach
_NB = r"(?<![A-Z0-9])"
_NA = r"(?![A-Z0-9])"
STYLE_RES = [re.compile(_NB + p + _NA) for p in (
    r"[A-Z]{2}\d{4}-\d{3}",      # Nike: DD1391-100
    r"\d{6,7}-\d{3}",            # Under Armour / starsze Nike: 1326799-390, 315122-111
    r"\d{6}[-_]\d{2}",           # Puma: 384857-01
    r"[A-Z]{2}\d{4}",             # Adidas: IG1234
    r"[A-Z]\d{5}",                # Adidas starsze: B75806
)]
BAD_CODE = re.compile(r"^(SS|AW|FW|HW|CW|SP|FA)\d{4}$")


def style_keys(product, brand):
    """Kody modelu (z SKU/tytułu/linku), po których można znaleźć ten sam produkt w innych sklepach."""
    texts = [product.get("title", ""), product.get("handle", "")]
    texts += [v.get("sku") or "" for v in product.get("variants", [])]
    keys = set()
    for t in texts:
        up = str(t).upper()
        for rx in STYLE_RES:
            for m in rx.findall(up):
                if BAD_CODE.match(m):
                    continue
                code = re.sub(r"[^A-Z0-9]", "", m)
                if len(code) >= 6 and any(c.isdigit() for c in code):
                    keys.add(f"{brand.lower()}|{code}")
    return keys


def region_of(cur, cfg):
    if cur == "PLN":
        return "PL"
    return "NON_EU" if cur in cfg["non_eu_currencies"] else "EU"


def build_ref(product, shop, cfg, rates, bre):
    """(keys, cena_pln, cena_regularna_pln, region) – najtańszy dostępny wariant, dowolny rozmiar."""
    hay = f"{product.get('vendor', '')} {product.get('title', '')}".lower()
    m = bre.search(hay)
    if not m:
        return None
    keys = style_keys(product, CANON.get(m.group(1), m.group(1)))
    if not keys:
        return None
    best = None
    for v in product.get("variants", []):
        if not v.get("available"):
            continue
        try:
            price = float(v["price"])
            cmp_ = float(v["compare_at_price"]) if v.get("compare_at_price") else 0.0
        except (TypeError, ValueError, KeyError):
            continue
        if price > 0 and (best is None or price < best[0]):
            best = (price, cmp_)
    if best is None:
        return None
    cur = shop.get("currency", "EUR")
    rate = rates.get(cur, 1.0)
    price, cmp_ = best
    regular = cmp_ if cmp_ > price else price
    return keys, price * rate, regular * rate, region_of(cur, cfg)


def verify_price(offer, index, cfg):
    """Porównanie z tym samym modelem w innych sklepach (UE/PL; sklepy spoza UE pomijam).

    status: none (brak modelu gdzie indziej) | confirmed (cena katalogowa się zgadza) | inflated (zawyżona).
    """
    others = {}
    for k in offer.get("keys", ()):
        for shop, price, regular, region in index.get(k, ()):
            if shop == offer["shop"] or region == "NON_EU":
                continue
            cur = others.get(shop)
            others[shop] = (min(price, cur[0]), max(regular, cur[1])) if cur else (price, regular)
    if not others:
        return {"status": "none", "discount_eff": offer["discount"]}
    regs = sorted(v[1] for v in others.values())
    prices = sorted(v[0] for v in others.values())
    med_reg = statistics.median(regs)
    market_disc = max(0.0, 1 - offer["price_pln"] / med_reg) if med_reg else 0.0
    res = {"n": len(others), "median_regular": med_reg, "best_other": prices[0], "market_discount": market_disc}
    if offer["compare_pln"] > 0 and offer["compare_pln"] > cfg["inflated_ratio"] * med_reg:
        res.update(status="inflated", discount_eff=market_disc)         # „było" zawyżone względem rynku
    else:
        res.update(status="confirmed", discount_eff=max(offer["discount"], market_disc))
    return res


# ----------------------------------------------------------------------------- Vinted
class Vinted:
    def __init__(self, cfg, state):
        self.cfg, self.state = cfg, state
        self.domain = cfg["vinted_domain"]
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"})
        self.ready = None
        self.calls = 0
        self.stats = state.setdefault("vstats", {"ok": 0, "err": 0, "last": None})

    def _init(self, force=False):
        if self.ready is None or force:
            try:
                r = self.s.get(f"https://{self.domain}/", timeout=20)
                self.ready = r.status_code == 200
                if not self.ready:
                    self.stats["last"] = r.status_code
            except requests.RequestException:
                self.ready = False
                self.stats["last"] = "conn"
        return self.ready

    @staticmethod
    def build_query(offer):
        words = re.sub(r"[^\w\s'.-]", " ", offer["title"].lower()).split()
        brand_words = set(offer["brand"].lower().split())
        words = [w for w in words if w not in NOISE and w not in brand_words and not re.fullmatch(r"\d{2,}", w)]
        return " ".join([offer["brand"]] + words[:4])

    def queries(self, offer):
        """Od najdokładniejszego do najszerszego zapytania."""
        full = self.build_query(offer).split()
        brand_n = len(offer["brand"].split())
        out = [" ".join(full)]
        if len(full) > brand_n + 2:
            out.append(" ".join(full[:brand_n + 2]))
        if len(full) > brand_n + 1:
            out.append(" ".join(full[:brand_n + 1]))
        ptype = re.sub(r"[^\w\s]", " ", (offer.get("type") or "").lower()).strip()
        if ptype and ptype.split()[0] not in " ".join(out).lower():
            out.append(f"{offer['brand']} {ptype.split()[0]}")
        seen, uniq = set(), []
        for q in out:
            if q.lower() not in seen:
                seen.add(q.lower())
                uniq.append(q)
        return uniq[:4]

    def search_url(self, query):
        return f"https://{self.domain}/catalog?search_text={requests.utils.quote(query)}"

    def _fetch(self, query, brand):
        """Lista cen z Vinted dla zapytania (z cache) albo None przy błędzie."""
        cache = self.state["vinted"].get(query.lower())
        if cache and now_ts() - cache["ts"] < self.cfg["vinted_cache_days"] * 86400:
            return cache["prices"]
        if self.calls >= self.cfg["vinted_max_lookups_per_run"] or not self._init():
            return None
        self.calls += 1
        time.sleep(random.uniform(0.8, 1.6))
        items = None
        for attempt in range(2):
            try:
                r = self.s.get(f"https://{self.domain}/api/v2/catalog/items",
                               params={"search_text": query, "order": "relevance", "per_page": 40},
                               headers={"Accept": "application/json"}, timeout=20)
            except requests.RequestException:
                self.stats["err"] += 1
                self.stats["last"] = "conn"
                return None
            if r.status_code in (401, 403) and attempt == 0:
                self.stats["last"] = r.status_code
                self._init(force=True)          # odśwież ciasteczka sesji i spróbuj raz jeszcze
                continue
            if r.status_code != 200:
                self.stats["err"] += 1
                self.stats["last"] = r.status_code
                self.stats["body"] = re.sub(r"\s+", " ", (r.text or ""))[:160]
                return None
            try:
                items = r.json().get("items", [])
            except ValueError:
                self.stats["err"] += 1
                self.stats["last"] = "json"
                return None
            break
        if items is None:
            self.stats["err"] += 1
            return None
        self.stats["ok"] += 1
        prices = []
        key = brand.lower().split()[0]
        for it in items:
            blob = f"{it.get('brand_title', '')} {it.get('title', '')}".lower()
            if key not in blob:
                continue
            p = it.get("price")
            try:
                p = float(p["amount"] if isinstance(p, dict) else p)
            except (TypeError, ValueError, KeyError):
                continue
            if p > 0:
                prices.append(p)
        self.state["vinted"][query.lower()] = {"ts": now_ts(), "prices": prices}
        return prices

    def comps(self, offer):
        """(est_sale_pln, n_comps, median, poziom) albo None. poziom 0 = dokładne, 1 = przybliżone."""
        for level, q in enumerate(self.queries(offer)):
            prices = self._fetch(q, offer["brand"])
            if prices is None:
                return None
            est = self._estimate(prices)
            if est:
                return est + (0 if level == 0 else 1, q)
        return None

    def _estimate(self, prices):
        if len(prices) < self.cfg["vinted_min_comps"]:
            return None
        s = sorted(prices)
        p40 = s[int(len(s) * 0.4)]
        return p40 * self.cfg["vinted_haircut"], len(s), statistics.median(s)


# ----------------------------------------------------------------------------- ocena
def evaluate(offer, vinted, cfg, state, funnel=None):
    """Zwraca dict z alertem albo None."""
    prev = offer.get("hist_max")                              # najwyższa cena, jaką skaner sam widział w ostatnich 45 dniach
    price_drop = bool(prev and offer["price"] <= prev * (1 - cfg["price_drop_alert"]))
    f = funnel if funnel is not None else {}
    bump = lambda k: f.__setitem__(k, f.get(k, 0) + 1)
    ver = offer.get("verify") or {"status": "none"}
    deff = offer.get("discount_eff", offer["discount"])
    if offer["price_pln"] < cfg["min_price_pln"]:
        bump("za_tanie")
        return None
    if offer.get("category") == "shoes":
        if offer["price_pln"] > cfg["shoes_max_price_pln"]:
            bump("buty_za_drogie")
            return None
        if not offer.get("popular") and not (deff >= cfg["shoes"]["other_min_discount"] or price_drop):
            bump("buty_niszowe_bez_ogromnej_zniżki")          # nie-popularny model: tylko błędy cenowe / ogromne zniżki
            return None
    elif offer["price_pln"] > cfg["clothes_max_price_pln"]:
        bump("ubranie_za_drogie")                              # lepiej schodzą tanie, oryginalne ciuchy
        return None
    if ver["status"] == "inflated":
        bump("cena_katalogowa_zawyzona")
        if not price_drop:
            return None
    if not (deff >= cfg["min_discount"] or price_drop):
        bump("maly_rabat")
        return None
    bump("rabat_ok")
    bump("potwierdzone" if ver["status"] == "confirmed" else "niepotwierdzone")
    est = vinted.comps(offer) if vinted else None
    offer = dict(offer, price_drop=price_drop, prev_price=prev, vinted_query=Vinted.build_query(offer))
    if est:
        sale, n, median, level, used_q = est
        cost = offer["landed_pln"] + offer["ship_pln"]
        profit = sale - cost
        roi = profit / cost if cost else 0
        bump("wycena_ok")
        if profit < cfg["min_profit_pln"] or roi < cfg["min_roi"]:
            bump("zysk_za_maly")
            f.setdefault("_near", []).append((round(profit), offer["title"][:50], offer["shop"], round(offer["discount"] * 100)))
            return None
        offer.update(sale=sale, comps=n, median=median, profit=profit, roi=roi, level=level, used_query=used_q,
                     error=bool(offer["landed_pln"] <= cfg["error_price_ratio"] * median
                                or offer["discount"] >= cfg["error_discount"] or price_drop))
    else:
        bump("bez_wyceny")
        need = cfg["min_discount"] if ver["status"] == "confirmed" else cfg["unverified_min_discount"]
        if deff < need and not price_drop:
            bump("bez_wyceny_odrzucone")
            return None
        offer.update(sale=None, comps=0, median=None, profit=None, roi=None, level=None, used_query=None,
                     error=bool(deff >= cfg["error_discount"] or price_drop))
    return offer


def dedupe(offer, state):
    old = state["alerts"].get(offer["key"])
    if old and offer["price"] >= old["price"] * 0.9:
        return False
    return True


# ----------------------------------------------------------------------------- Telegram
def tg_call(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=20)
    except requests.RequestException:
        return None


def notify(text, photo=None, buttons=None, dry=False, silent=False):
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if dry or not os.environ.get("TELEGRAM_BOT_TOKEN") or not chat:
        print("\n[ALERT" + ("-CICHY" if silent else "-GŁOŚNY") + "]" + ("[foto " + photo + "]" if photo else ""), re.sub(r"<[^>]+>", "", text), buttons or "")
        return True
    markup = {"inline_keyboard": [[{"text": t, "url": u} for t, u in row] for row in buttons]} if buttons else None
    if photo:
        r = tg_call("sendPhoto", {"chat_id": chat, "photo": photo, "caption": text[:1000],
                                  "parse_mode": "HTML", "disable_notification": silent, **({"reply_markup": markup} if markup else {})})
        if r is not None and r.status_code == 200:
            return True
    r = tg_call("sendMessage", {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                "disable_web_page_preview": False, "disable_notification": silent, **({"reply_markup": markup} if markup else {})})
    return bool(r is not None and r.status_code == 200)


def is_loud(o, cfg):
    """Głośny alert: możliwy błąd cenowy albo wysoki zysk potwierdzony dokładnymi danymi z Vinted."""
    confirmed = (o.get("verify") or {}).get("status") == "confirmed" and o.get("discount_eff", 0) >= 0.75
    return bool(o["error"] or confirmed or (o["profit"] is not None and o.get("level") == 0
                                            and o["profit"] >= cfg.get("loud_profit_pln", 100)))


def format_offer(o, vinted, cfg=None):
    e = html.escape
    if o["error"]:
        head = "🚨 <b>BŁĄD CENOWY?</b>"
    elif cfg and is_loud(o, cfg):
        head = "🔥 <b>Mocna perełka</b>"
    else:
        head = "💎 <b>Perełka</b>"
    if o.get("kids"):
        head = "👶 " + head
    lines = [f"{head} · {e(o['brand'])}", f"<b>{e(o['title'][:90])}</b>", f"🏪 {e(o['shop'])}"]
    price = f"{o['price']:.2f} {o['currency']} (~{o['price_pln']:.0f} zł)"
    if o["compare_at"] > o["price"]:
        tag = "potwierdzone" if (o.get("verify") or {}).get("status") == "confirmed" else "wg sklepu – NIEPOTWIERDZONE"
        price += f" ← sklep podaje {o['compare_at']:.0f} {o['currency']} (−{o['discount'] * 100:.0f}%, {tag})"
    lines.append("💰 " + price)
    region = {"PL": "sklep w Polsce", "EU": "UE, kurier/punkt odbioru",
              "NON_EU": "spoza UE: doliczam VAT 23%, możliwe też cło"}[o["region"]]
    lines.append(f"🚚 Do PL: ok. {o['ship_pln']:.0f} zł ({region}) – sprawdź w koszyku, czy sklep dowozi do Polski")
    if o.get("category") == "shoes":
        lines.append("👟 Popularny model" if o.get("popular") else "👟 Model niszowy – ale ogromna zniżka")
    ver = o.get("verify") or {}
    if ver.get("status") == "confirmed":
        lines.append(f"✅ Cena katalogowa potwierdzona: w {ver['n']} innych sklepach zwykle ok. {ver['median_regular']:.0f} zł "
                     f"(teraz najtaniej {ver['best_other']:.0f} zł)")
    elif ver.get("status") == "none":
        lines.append("ℹ️ Nie znalazłem tego modelu w innych sklepach – cena katalogowa niepotwierdzona")
    if o.get("price_drop") and o.get("prev_price"):
        lines.append(f"📉 Widziałem ją wcześniej za {o['prev_price']:.2f} {o['currency']} (−{(1 - o['price'] / o['prev_price']) * 100:.0f}%)")
    if o["sizes"]:
        lines.append("📏 Rozmiary: " + e(", ".join(o["sizes"])))
    if o["profit"] is not None:
        approx = " (przybliżone – podobne produkty)" if o.get("level") else ""
        lines.append(f"📈 Realna wartość na Vinted: ok. <b>{o['sale']:.0f} zł</b>{approx}")
        lines.append(f"   {o['comps']} ofert, mediana {o['median']:.0f} zł")
        lines.append(f"✅ Szac. zysk: <b>{o['profit']:.0f} zł</b> (ROI {o['roi'] * 100:.0f}%, w tym wysyłka ~{o['ship_pln']:.0f} zł)")
    else:
        lines.append("⚠️ Brak wyceny z Vinted – sprawdź ręcznie, po ile chodzą używane")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- RSS
def parse_rss(xml_text):
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        out.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                    "desc": re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))})
    return out


def scan_feeds(cfg, state, bre, dry):
    sent, ok, fail = 0, 0, []
    kw = [k.lower() for k in cfg["error_keywords"]]
    for feed in cfg["feeds"]:
        items = []
        for url in feed.get("urls") or [feed["url"]]:
            r = http_get(url, headers={"Accept": "application/rss+xml,application/xml,text/xml"}, retries=1)
            if r is not None and r.status_code == 200:
                items = parse_rss(r.text)
                if items:
                    break
        if not items:
            fail.append(feed["name"])
            continue
        ok += 1
        for it in items:
            if not it["link"] or it["link"] in state["seen_links"]:
                continue
            blob = f"{it['title']} {it['desc'][:600]}".lower()
            brand = bre.search(blob)
            is_err = any(k in blob for k in kw)
            pct = [int(x) for x in re.findall(r"-\s?(\d{2})\s?%", blob)]
            big = bool(pct) and max(pct) >= cfg["rss_min_percent"]
            if brand and (is_err or big):
                state["seen_links"][it["link"]] = now_ts()
                tag = "🚨 <b>Możliwy błąd cenowy</b>" if is_err else "🔥 <b>Duża przecena</b>"
                notify(f"{tag} · {html.escape(feed['name'])}\n<b>{html.escape(it['title'][:140])}</b>",
                       buttons=[[("🔗 Otwórz", it["link"])]], dry=dry, silent=not is_err)
                sent += 1
    return sent, ok, fail


# ----------------------------------------------------------------------------- odkrywanie sklepów
UK_COM_SHOPS = ("sportsdirect.com", "mandmdirect.com", "sportpursuit.com", "flannels.com", "coggles.com",
                "endclothing.com", "theoutnet.com")


def guess_currency(domain):
    """Waluta wg domeny, gdy sklep nie poda jej sam."""
    d = domain.lower()
    if d.removeprefix("www.") in UK_COM_SHOPS:
        return "GBP"
    if d.endswith(".pl"):
        return "PLN"
    if d.endswith((".co.uk", ".uk")):
        return "GBP"
    if d.endswith(".cz"):
        return "CZK"
    if d.endswith(".se"):
        return "SEK"
    if d.endswith(".dk"):
        return "DKK"
    if d.endswith(".ch"):
        return "CHF"
    return "EUR"


US_ONLY_RE = re.compile(r"(ship(s|ping)? (only )?(to )?(the )?(usa|u\.s\.|united states|us only|within the (us|usa|united states))|"
                        r"us (shipping )?only|domestic (us )?shipping only|continental us only|we (currently )?only ship)")


def ships_to_poland(domain):
    """True / False / None (nie wiem). Szuka Polski w selektorze krajów sklepu albo komunikatu „tylko USA"."""
    r = http_get(f"https://{domain}/", retries=0, timeout=15, headers={"Accept": "text/html"})
    if r is None or r.status_code != 200:
        return None
    page = (r.text or "").lower()
    has_selector = 'name="country_code"' in page or "localization-form" in page or "country-selector" in page
    if has_selector:
        return bool(re.search(r'value="pl"|data-value="pl"|>\s*poland\s*<|>\s*polska\s*<', page))
    if US_ONLY_RE.search(page):
        return False
    return None


def fix_currency(shop, cfg):
    """Waluta sklepu: domena .pl i wpisy z config.json mają pierwszeństwo przed tym, co zgłosił sklep."""
    d = shop["domain"].lower().removeprefix("www.")
    forced = cfg.get("currency_overrides", {}).get(d) or cfg.get("currency_overrides", {}).get("www." + d)
    if forced:
        shop["currency"] = forced
    elif d.endswith(".pl"):
        shop["currency"] = "PLN"
    elif d in UK_COM_SHOPS:
        shop["currency"] = "GBP"
    return shop


def discover_shops(cfg, state):
    path = ROOT / "candidates.txt"
    if not path.exists():
        return 0
    known = {s["domain"] for s in load_json(ROOT / "shops.json", [])} | {s["domain"] for s in state["extra_shops"]}
    todo = []
    for line in path.read_text(encoding="utf-8").splitlines():
        d = line.strip()
        if d and not d.startswith("#") and d not in known and d not in state["tested"]:
            todo.append(d)
    added = 0
    for d in todo[:cfg["discover_per_run"]]:
        state["tested"].append(d)
        r = http_get(f"https://{d}/products.json", params={"limit": 1}, retries=0, timeout=15)
        try:
            ok = bool(r is not None and r.status_code == 200 and r.json().get("products"))
        except ValueError:
            ok = False
        if not ok:
            continue
        cur = guess_currency(d)
        m = http_get(f"https://{d}/meta.json", retries=0, timeout=15)
        try:
            if m is not None and m.status_code == 200:
                cur = m.json().get("currency") or cur
        except ValueError:
            pass
        state["extra_shops"].append({"domain": d, "currency": cur})
        state.setdefault("new_today", []).append(f"{d} ({cur})")
        added += 1
    return added


# ----------------------------------------------------------------------------- główny przebieg
def run(args):
    cfg = load_json(ROOT / "config.json", {})
    state = load_state(args.state)
    shops = []
    bre = brand_pattern(cfg["brands"])
    rates = get_rates(cfg)
    vinted = Vinted(cfg, state)
    ts = now_ts()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    discovered = discover_shops(cfg, state)
    shops = [fix_currency(dict(x), cfg) for x in load_json(ROOT / "shops.json", []) + state["extra_shops"]]
    for x in state["extra_shops"]:
        fix_currency(x, cfg)

    # dostawa do Polski: wykluczone waluty (np. sklepy z USA) i sklepy, które nie wysyłają do PL
    shipmap = state.setdefault("ship_pl", {})
    unchecked = [x["domain"] for x in shops if x["domain"] not in shipmap][:cfg.get("ship_checks_per_run", 20)]
    for dom in unchecked:
        shipmap[dom] = ships_to_poland(dom)
    skipped = [x["domain"] for x in shops if x.get("currency") in cfg.get("excluded_currencies", [])
               or shipmap.get(x["domain"]) is False]
    shops = [x for x in shops if x["domain"] not in skipped]
    # które sklepy skanować (zepsute sprawdzamy rzadziej)
    active = []
    for s in shops:
        info = state["shops"].get(s["domain"], {})
        if info.get("fails", 0) >= 12 and ts - info.get("last_try", 0) < 86400:
            continue
        active.append(s)

    def work(shop):
        return shop, fetch_shop_products(shop, cfg)

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(work, active))

    offers, scanned, failed = [], 0, []
    index = {}
    for shop, products in results:
        info = state["shops"].setdefault(shop["domain"], {"fails": 0, "last_try": 0})
        info["last_try"] = ts
        if products is None:
            info["fails"] = info.get("fails", 0) + 1
            failed.append(shop["domain"])
            continue
        info["fails"] = 0
        info["count"] = len(products)
        scanned += len(products)
        for p in products:
            ref = build_ref(p, shop, cfg, rates, bre)
            if ref:
                for k in ref[0]:
                    index.setdefault(k, []).append((shop["domain"], ref[1], ref[2], ref[3]))
            o = parse_offer(p, shop, cfg, rates, bre)
            if o:
                offers.append(o)
    for o in offers:
        o["verify"] = verify_price(o, index, cfg)
        o["discount_eff"] = o["verify"]["discount_eff"]
        h = state["maxp"].get(o["key"])
        o["hist_max"] = h[0] if h else None

    # wycena i alerty
    alerts = []
    funnel = {"sklepow_ok": len(active) - len(failed), "produktow": scanned, "markowe_dostepne": len(offers),
              "rabat>=30%": sum(1 for o in offers if o["discount"] >= 0.30),
              "rabat>=50%": sum(1 for o in offers if o["discount"] >= 0.50),
              "rabat>=60%": sum(1 for o in offers if o["discount"] >= 0.60)}
    cand = sorted(offers, key=lambda o: -o["discount"])
    for o in cand:
        if not dedupe(o, state):
            funnel["juz_wyslane"] = funnel.get("juz_wyslane", 0) + 1
            continue
        res = evaluate(o, vinted, cfg, state, funnel)
        if res:
            alerts.append(res)
    near = sorted(funnel.pop("_near", []), reverse=True)[:5]
    state["last_funnel"] = funnel
    state["near"] = near
    print("Lejek:", ", ".join(f"{k}={v}" for k, v in funnel.items()))
    if not state.get("funnel_intro"):                 # jednorazowa diagnostyka po wdrożeniu lejka
        state["funnel_intro"] = True
        lines = ["🔬 <b>Diagnostyka skanu</b>",
                 f"Sklepów: {funnel['sklepow_ok']}, produktów: {funnel['produktow']}, markowych dostępnych: {funnel['markowe_dostepne']}",
                 f"Z rabatem ≥30%: {funnel['rabat>=30%']}, ≥50%: {funnel['rabat>=50%']}, ≥60%: {funnel['rabat>=60%']}",
                 f"Odpadło: już wysłane {funnel.get('juz_wyslane', 0)}, za mały rabat {funnel.get('maly_rabat', 0)}, "
                 f"zysk za mały {funnel.get('zysk_za_maly', 0)}, bez wyceny {funnel.get('bez_wyceny', 0)} "
                 f"(w tym odrzucone {funnel.get('bez_wyceny_odrzucone', 0)})"]
        for n in near[:5]:
            lines.append(f"🔎 {html.escape(n[1])} ({n[2]}, -{n[3]}%, szac. zysk {n[0]} zł)")
        notify("\n".join(lines), dry=args.dry_run, silent=True)
    if near:
        print("Prawie (zysk, produkt, sklep, rabat%):", near)
    alerts.sort(key=lambda a: (not a["error"], -(a["profit"] if a["profit"] is not None else -1)))

    sent = 0
    for a in alerts[:cfg["max_alerts_per_run"]]:
        buttons = [[("🛒 Kup", a["url"])], [("🔎 Vinted", vinted.search_url(a.get("used_query") or a["vinted_query"]))]]
        if notify(format_offer(a, vinted, cfg), photo=a["image"], buttons=buttons, dry=args.dry_run,
                  silent=not is_loud(a, cfg)):
            state["alerts"][a["key"]] = {"price": a["price"], "ts": ts}
            sent += 1
    if len(alerts) > cfg["max_alerts_per_run"]:
        notify(f"ℹ️ Jeszcze {len(alerts) - cfg['max_alerts_per_run']} okazji czeka – pokażę w kolejnym skanie.", dry=args.dry_run, silent=True)

    # zapamiętaj ceny produktów markowych (do wykrywania spadków)
    for o in offers:
        h = state["maxp"].get(o["key"])
        if h is None or o["price"] >= h[0] or ts - h[1] > 45 * 86400:
            state["maxp"][o["key"]] = [round(o["price"], 2), ts]

    vs = vinted.stats
    print(f"Vinted API: ok={vs['ok']} błędy={vs['err']} ostatni_kod={vs['last']} treść={vs.get('body', '')!r}")
    if vs["err"] > 0 and vs["ok"] == 0 and state.get("vinted_warn") != today and not args.no_summary:
        state["vinted_warn"] = today
        notify(f"⚠️ <b>Vinted odrzuca zapytania</b> (kod: {vs['last']}, odpowiedź: {html.escape(vs.get('body', '')[:100])}). Wyceny z Vinted są niedostępne, "
               f"więc alerty pokazują tylko orientacyjny szacunek z ceny katalogowej – traktuj go ostrożnie.",
               dry=args.dry_run, silent=True)

    rss_sent, feeds_ok, feeds_fail = scan_feeds(cfg, state, bre, args.dry_run) if not args.no_rss else (0, 0, [])

    # sprzątanie
    state["alerts"] = {k: v for k, v in state["alerts"].items() if ts - v["ts"] < 14 * 86400}
    state["maxp"] = {k: v for k, v in state["maxp"].items() if ts - v[1] < 90 * 86400}
    state["seen_links"] = {k: v for k, v in state["seen_links"].items() if ts - v < 14 * 86400}
    state["vinted"] = {k: v for k, v in state["vinted"].items() if ts - v["ts"] < 14 * 86400}
    d = state["daily"]
    d["alerts"] = d.get("alerts", 0) + sent + rss_sent
    d["scans"] = d.get("scans", 0) + 1

    # dzienne podsumowanie
    if state["last_summary"] != today and datetime.now(timezone.utc).hour >= 6 and not args.no_summary:
        broken = [dom for dom, i in state["shops"].items() if i.get("fails", 0) >= 3]
        text = (f"📊 <b>Perełki – raport dzienny</b>\n"
                f"Skanów: {d['scans']}, alertów: {d['alerts']}\n"
                f"Sklepów aktywnych: {len(shops) - len(broken)}/{len(shops)} (pominięte, bo nie dowożą do PL: {len(skipped)})\n"
                f"Kandydaci sprawdzeni: {len(state['tested'])}, z czego działa: {len(state['extra_shops'])}\n"
                + (f"➕ Nowe sklepy: {', '.join(state.get('new_today', [])[:15])}\n" if state.get("new_today") else "") +
                f"Ostatni skan – produktów: {state['last_funnel'].get('produktow')}, markowych dostępnych: {state['last_funnel'].get('markowe_dostepne')}\n"
                f"Z rabatem ≥30%: {state['last_funnel'].get('rabat>=30%')}, ≥50%: {state['last_funnel'].get('rabat>=50%')}, "
                f"≥60%: {state['last_funnel'].get('rabat>=60%')}\n"
                f"Cena katalogowa: potwierdzona {state['last_funnel'].get('potwierdzone', 0)}, zawyżona (odrzucone) "
                f"{state['last_funnel'].get('cena_katalogowa_zawyzona', 0)}, niepotwierdzona {state['last_funnel'].get('niepotwierdzone', 0)}\n"
                f"Odfiltrowane: ubrania >{cfg['clothes_max_price_pln']} zł {state['last_funnel'].get('ubranie_za_drogie', 0)}, "
                f"buty >{cfg['shoes_max_price_pln']} zł {state['last_funnel'].get('buty_za_drogie', 0)}, "
                f"buty niszowe bez ogromnej zniżki {state['last_funnel'].get('buty_niszowe_bez_ogromnej_zniżki', 0)}\n"
                f"Odpadło: już wysłane {state['last_funnel'].get('juz_wyslane', 0)}, zysk za mały {state['last_funnel'].get('zysk_za_maly', 0)}, "
                f"bez wyceny {state['last_funnel'].get('bez_wyceny', 0)}\n"
                + ("🔎 Prawie: " + "; ".join(f"{n[1]} ({n[2]}, -{n[3]}%, zysk {n[0]} zł)" for n in state["near"][:3]) + "\n" if state.get("near") else "") +
                f"Vinted API: ok {vinted.stats['ok']}, błędy {vinted.stats['err']}"
                f" (ostatni kod: {vinted.stats['last']})\n"
                f"Źródła RSS ok: {feeds_ok}/{len(cfg['feeds'])}" +
                (f"\n⚠️ Nie działają: {', '.join(broken[:8])}" if broken else "") +
                (f"\n⚠️ RSS: {', '.join(feeds_fail)}" if feeds_fail else ""))
        notify(text, dry=args.dry_run, silent=True)
        state["last_summary"] = today
        state["daily"] = {}
        state["vstats"] = {"ok": 0, "err": 0, "last": None}
        state["new_today"] = []

    if skipped:
        print(f"Pominięte (nie wysyłają do PL / waluta wykluczona): {len(skipped)}")
    print(f"Sklepów: {len(active)} (błędy: {len(failed)}), produktów: {scanned}, markowych: {len(offers)}, "
          f"alertów: {sent}+{rss_sent} RSS, odkryto: {discovered}")
    if failed:
        print("Nie działają:", ", ".join(failed))
    if not args.no_save:
        save_state(args.state, state)
    return {"alerts": alerts, "sent": sent, "state": state}


def git_out(*cmd):
    import subprocess
    try:
        return subprocess.run(["git", *cmd], cwd=ROOT, capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def push_state(path):
    """Zapisz state.json na gałęzi `state` jednym commitem (bez zmiany katalogu roboczego)."""
    import subprocess
    env = dict(os.environ, GIT_AUTHOR_NAME="perelki-bot", GIT_AUTHOR_EMAIL="perelki-bot@users.noreply.github.com",
               GIT_COMMITTER_NAME="perelki-bot", GIT_COMMITTER_EMAIL="perelki-bot@users.noreply.github.com")
    try:
        blob = subprocess.run(["git", "hash-object", "-w", path], cwd=ROOT, capture_output=True, text=True, env=env).stdout.strip()
        tree = subprocess.run(["git", "mktree"], cwd=ROOT, input=f"100644 blob {blob}\tstate.json\n",
                              capture_output=True, text=True, env=env).stdout.strip()
        commit = subprocess.run(["git", "commit-tree", tree, "-m", f"stan {datetime.now(timezone.utc):%FT%TZ}"],
                                cwd=ROOT, capture_output=True, text=True, env=env).stdout.strip()
        r = subprocess.run(["git", "push", "-q", "-f", "origin", f"{commit}:refs/heads/state"], cwd=ROOT,
                           capture_output=True, text=True, env=env, timeout=120)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def code_changed(head):
    """Czy na main pojawił się nowy commit (wtedy kończymy pętlę, żeby wystartował z nowym kodem)."""
    remote = git_out("ls-remote", "origin", "refs/heads/main").split()
    return bool(head and remote and remote[0] != head)


def loop(args):
    start = time.time()
    max_s, interval = args.max_minutes * 60, args.interval * 60
    head = git_out("rev-parse", "HEAD")
    n = 0
    last_err = {}
    while True:
        t0 = time.time()
        n += 1
        try:
            run(args)
        except Exception as exc:                       # jeden zły skan nie zatrzymuje pętli
            import traceback
            traceback.print_exc()
            print("Błąd skanu:", repr(exc))
            sig = repr(exc)[:120]
            if last_err.get(sig, 0) < time.time() - 3600:
                last_err[sig] = time.time()
                notify(f"⚠️ <b>Błąd skanera</b>: {html.escape(sig)}", dry=args.dry_run, silent=True)
        print(f"Iteracja {n} trwała {time.time() - t0:.0f} s")
        if os.environ.get("GITHUB_ACTIONS") and not args.no_save:
            print("stan zapisany" if push_state(args.state) else "UWAGA: nie udało się zapisać stanu")
        if time.time() - start + interval + 180 > max_s:
            print(f"Koniec pętli po {n} skanach (limit czasu).")
            return n
        if code_changed(head):
            print(f"Nowy kod na main – kończę pętlę po {n} skanach.")
            return n
        time.sleep(max(60, interval - (time.time() - t0)))


def get_chat_id():
    r = tg_call("getUpdates", {})
    if r is None or r.status_code != 200:
        print("Nie udało się pobrać wiadomości. Sprawdź TELEGRAM_BOT_TOKEN.")
        return
    for u in r.json().get("result", []):
        m = u.get("message") or {}
        if m.get("chat"):
            print("chat_id:", m["chat"]["id"], "| od:", m["chat"].get("first_name", ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=str(ROOT / "state.json"))
    ap.add_argument("--dry-run", action="store_true", help="nie wysyłaj na Telegram, tylko wypisz")
    ap.add_argument("--no-rss", action="store_true")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--loop", action="store_true", help="skanuj w pętli (GitHub Actions)")
    ap.add_argument("--interval", type=float, default=15, help="minuty między skanami w pętli")
    ap.add_argument("--max-minutes", type=float, default=335, help="maks. czas pętli w minutach")
    ap.add_argument("--get-chat-id", action="store_true", help="wypisz chat_id po napisaniu do bota")
    ap.add_argument("--test-telegram", action="store_true")
    args = ap.parse_args()
    if args.get_chat_id:
        return get_chat_id()
    if args.test_telegram:
        ok = notify("✅ Perełki: połączenie z Telegramem działa.")
        sys.exit(0 if ok else 1)
    if args.loop:
        loop(args)
    else:
        run(args)


if __name__ == "__main__":
    main()

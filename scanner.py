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
import hashlib
import html
import json
import math
import os
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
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
def http_get(url, params=None, headers=None, timeout=20, retries=2, deadline=45, max_bytes=40_000_000):
    """GET z limitem łącznego czasu pobierania (deadline) i rozmiaru – wolny serwer nie zawiesi skanu."""
    h = {"User-Agent": UA, "Accept": "application/json,text/html,*/*;q=0.8"}
    if headers:
        h.update(headers)
    for attempt in range(retries + 1):
        r = None
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout, stream=True)
            if r.status_code in (429, 503) and attempt < retries:
                r.close()
                time.sleep(2 + attempt * 3)
                continue
            chunks, size, t0 = [], 0, time.monotonic()
            for chunk in r.iter_content(65536):
                chunks.append(chunk)
                size += len(chunk)
                if size > max_bytes or time.monotonic() - t0 > deadline:
                    r.close()
                    return None
            r._content = b"".join(chunks)
            r._content_consumed = True
            return r
        except requests.RequestException:
            if r is not None:
                r.close()
            if attempt < retries:
                time.sleep(1 + attempt)
    return None


def parallel_map(fn, items, workers=6, total_timeout=420):
    """fn(element) równolegle. Wynik None dla elementów, które zgłosiły wyjątek albo nie zdążyły w limicie czasu."""
    results = [None] * len(items)
    if not items:
        return results
    ex = ThreadPoolExecutor(max_workers=workers)
    futs = [ex.submit(fn, it) for it in items]
    end = time.monotonic() + total_timeout
    for i, f in enumerate(futs):
        try:
            results[i] = f.result(timeout=max(0.1, end - time.monotonic()))
        except FutureTimeout:
            f.cancel()
        except Exception:
            results[i] = None
    ex.shutdown(wait=False, cancel_futures=True)
    return results


def canon(domain):
    return str(domain).lower().removeprefix("www.")


def dedupe_shops(shops):
    """Ten sam sklep pod `x.pl` i `www.x.pl` liczymy raz."""
    seen, out = set(), []
    for x in shops:
        c = canon(x["domain"])
        if c not in seen:
            seen.add(c)
            out.append(x)
    return out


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
    for k, v in (("vcache", {}), ("shop_yield", {}), ("currency_fix", {}), ("currency_suspect", {}), ("woo_tested", []),
                 ("maxp", {}), ("alerts", {}), ("shops", {}), ("extra_shops", []), ("tested", []),
                 ("vinted", {}), ("vstats", {"ok": 0, "err": 0, "last": None}), ("last_funnel", {}), ("near", []), ("seen_links", {}), ("daily", {}), ("last_summary", "")):
        st.setdefault(k, v)
    return st


def save_state(path, st):
    Path(path).write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ----------------------------------------------------------------------------- kursy
def get_rates(cfg, state=None):
    cached = (state or {}).get("rates")
    if cached and now_ts() - cached["ts"] < 6 * 3600:
        return dict(cached["r"])
    rates = dict(cfg["rates_to_pln"])
    r = http_get("https://api.frankfurter.app/latest", params={"from": "PLN"}, timeout=10, retries=0)
    try:
        if r is not None and r.status_code == 200:
            for cur, per_pln in r.json().get("rates", {}).items():
                if per_pln:
                    rates[cur] = 1.0 / per_pln
            if state is not None:
                state["rates"] = {"ts": now_ts(), "r": rates}
    except (ValueError, ZeroDivisionError, AttributeError):
        pass
    return rates


# ----------------------------------------------------------------------------- Shopify
def fetch_shop_products(shop, cfg, max_pages=None, budget=150):
    """Lista produktów sklepu w formacie Shopify albo None, gdy sklep nie odpowiada. budget = sekundy na cały sklep."""
    if shop.get("type") == "woo":
        return fetch_woo_products(shop, cfg, max_pages, budget)
    if shop.get("type") == "html":
        return fetch_html_products(shop, cfg, max_pages, budget)
    if max_pages and shop.get("sale_path"):                  # lekki skan: tylko dział wyprzedaży (tam zmieniają się ceny)
        got = fetch_sale_collection(shop, dict(cfg, sale_max_pages=max_pages), budget)
        if got:
            return got
    base = "https://" + shop["domain"]
    path = shop.get("path", "/products.json")
    products = []
    t0 = time.monotonic()
    truncated = False
    for page in range(1, (max_pages or shop.get("max_pages", cfg["max_pages"])) + 1):
        if page > 1 and time.monotonic() - t0 > budget:
            break
        r = http_get(f"{base}{path}", params={"limit": 250, "page": page})
        if r is None or r.status_code != 200:
            if page == 1:
                return None
            break
        try:
            items = r.json().get("products", [])
        except (ValueError, AttributeError):
            return None if page == 1 else products
        if not items:
            break
        products += items
        if len(items) < 250:
            break
        time.sleep(0.3)
    else:
        truncated = True
    if max_pages is None and (truncated or time.monotonic() - t0 > budget):   # tylko pełny skan
        products = _merge(products, fetch_sale_collection(shop, cfg, min(budget, 90)))
    return products


SALE_HANDLES = ("sale", "outlet", "archive-sale", "wyprzedaz", "promocje", "sale-1", "all-sale", "mens-sale",
                "sale-men", "reduziert", "soldes", "rebajas", "saldi", "uitverkoop", "rea")


def _merge(products, extra):
    seen = {p.get("id") for p in products}
    return products + [p for p in extra or () if p.get("id") not in seen]


def fetch_sale_collection(shop, cfg, budget=150):
    """Duży sklep (obcięty limitem stron): dociąga kolekcję wyprzedaży, żeby nie przegapić przecen.
    Znaleziona ścieżka trafia do shop["sale_path"] (run() zapamiętuje ją w stanie)."""
    base = "https://" + shop["domain"]
    if shop.get("sale_path") == "":                       # już sprawdzone: sklep nie ma kolekcji wyprzedaży
        return []
    handles = [shop["sale_path"]] if shop.get("sale_path") else [f"/collections/{h}/products.json" for h in SALE_HANDLES]
    t0 = time.monotonic()
    for path in handles:
        if time.monotonic() - t0 > budget:
            break
        out = []
        for page in range(1, cfg.get("sale_max_pages", 20) + 1):
            r = http_get(f"{base}{path}", params={"limit": 250, "page": page}, retries=0)
            if r is None or r.status_code != 200:
                break
            try:
                items = r.json().get("products", [])
            except (ValueError, AttributeError):
                break
            out += items
            if len(items) < 250 or time.monotonic() - t0 > budget:
                break
            time.sleep(0.3)
        if out:
            shop["sale_path"] = path
            return out
    shop["sale_path"] = shop.get("sale_path") or ""
    return []


def woo_to_product(it):
    """Produkt ze Store API WooCommerce -> format zbliżony do Shopify (reszta skanera go rozumie)."""
    pr = it.get("prices") or {}
    try:
        minor = int(pr.get("currency_minor_unit", 2))
    except (TypeError, ValueError):
        minor = 2

    def money(v):
        try:
            return int(v) / (10 ** minor)
        except (TypeError, ValueError):
            return 0.0

    rng = pr.get("price_range") or {}
    price = money(rng.get("min_amount")) if rng.get("min_amount") else money(pr.get("price"))
    regular = money(pr.get("regular_price"))
    cats = [str(c.get("name", "")) for c in (it.get("categories") or []) if isinstance(c, dict)]
    brands = [str(b.get("name", "")) for b in (it.get("brands") or []) if isinstance(b, dict)]
    tags = cats + [str(t.get("name", "")) for t in (it.get("tags") or []) if isinstance(t, dict)]
    sizes = []
    for a in it.get("attributes") or []:
        if isinstance(a, dict) and any(n in str(a.get("name", "")).lower() for n in SIZE_OPTION_NAMES):
            sizes = [str(t.get("name")) for t in (a.get("terms") or []) if isinstance(t, dict) and t.get("name")]
    in_stock = bool(it.get("is_in_stock", True))
    cmp_ = f"{regular:.2f}" if regular > price else None
    sku = it.get("sku") or ""
    variants = [{"price": f"{price:.2f}", "compare_at_price": cmp_, "available": in_stock,
                 "option1": sz, "title": sz, "sku": sku} for sz in sizes]
    if not variants:
        variants = [{"price": f"{price:.2f}", "compare_at_price": cmp_, "available": in_stock,
                     "option1": None, "title": "Default Title", "sku": sku}]
    return {"id": f"w{it.get('id')}", "title": html.unescape(str(it.get("name") or "")),
            "vendor": html.unescape(brands[0]) if brands else "", "handle": it.get("slug") or "",
            "product_type": cats[0] if cats else "", "tags": tags,
            "images": [{"src": i["src"]} for i in (it.get("images") or []) if isinstance(i, dict) and i.get("src")],
            "variants": variants, "options": [{"name": "Size", "position": 1}] if sizes else [],
            "_url": it.get("permalink")}


# ---------- sklepy na innych platformach (Shopware, Magento, własne): mapa strony + dane produktu ze strony ----------
HTML_CURSOR = {}          # domena -> pozycja w liście adresów (zapisywana w state["html_cursor"])
_SITEMAP_CACHE = {}       # domena -> (czas, lista adresów); proces w trybie --loop pamięta listę kilka godzin
LD_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
MONEY_RE = re.compile(r"(\d{1,3}(?:[ . ]\d{3})*(?:[.,]\d{2})|\d+(?:[.,]\d{2})?)\s*(?:€|zł|eur|pln|£|\$)|(?:€|£|\$)\s*(\d+(?:[.,]\d{2})?)", re.I)
WAS_RE = re.compile(r"(zamiast|statt|uvp|vorher|instead of|was|rrp|regular price|cena regularna|przed obni[żz]k|"
                    r"prix barr|precio anterior|prezzo di listino)", re.I)
STRIKE_RE = re.compile(r"<(del|s|strike)\b[^>]*>(.*?)</\1>|class=[\"'][^\"']*(old|strike|was|regular|list|uvp|crossed)[^\"']*[\"'][^>]*>(.*?)<", re.S | re.I)


def _num(s):
    s = str(s).replace(" ", " ").strip()
    if re.fullmatch(r"\d{1,3}(?:[ .]\d{3})+(?:,\d{2})?", s):
        s = s.replace(" ", "").replace(".", "")
    s = s.replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _ld_products(doc):
    """Wszystkie obiekty schema.org Product z bloków JSON-LD strony."""
    out = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            t = x.get("@type")
            if t == "Product" or (isinstance(t, list) and "Product" in t):
                out.append(x)
            for k in ("@graph", "mainEntity", "hasVariant"):
                if k in x:
                    walk(x[k])
    for block in LD_RE.findall(doc):
        try:
            walk(json.loads(block.strip()))
        except ValueError:
            continue
    return out


def _page_regular(doc, price):
    """Cena „było” z HTML: przekreślona albo przy słowie „zamiast/statt/UVP”. 0, gdy brak."""
    cands = []
    for m in STRIKE_RE.finditer(doc):
        for g in MONEY_RE.finditer(re.sub(r"<[^>]+>", " ", (m.group(2) or "") + " " + (m.group(4) or ""))):
            cands.append(_num(g.group(1) or g.group(2)))
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", doc))
    for m in WAS_RE.finditer(text):
        g = MONEY_RE.search(text, m.end(), m.end() + 40)
        if g:
            cands.append(_num(g.group(1) or g.group(2)))
    ok = [c for c in cands if price * 1.05 < c < price * 20]
    return max(ok) if ok else 0.0


def page_to_product(doc, url, currency=None):
    """Strona produktu -> format Shopify. None, gdy brak danych produktu albo inna waluta."""
    prods = _ld_products(doc)
    if not prods:
        return None
    p = prods[0]
    offers = p.get("offers") or {}
    offers = offers if isinstance(offers, list) else [offers]
    offers = [o for o in offers if isinstance(o, dict)]
    price, regular, cur, avail, sizes = 0.0, 0.0, None, False, []
    for o in offers:
        v = _num(o.get("price") or o.get("lowPrice") or 0)
        if v and (not price or v < price):
            price = v
        cur = cur or o.get("priceCurrency")
        a = str(o.get("availability", "InStock"))
        if "InStock" in a or "LimitedAvailability" in a or "PreOrder" in a:
            avail = True
            if o.get("name") and len(str(o["name"])) <= 10:
                sizes.append(str(o["name"]))
        specs = o.get("priceSpecification") or []
        for s in specs if isinstance(specs, list) else [specs]:
            if isinstance(s, dict) and re.search(r"Strikethrough|ListPrice|SRP|MSRP", str(s.get("priceType", ""))):
                regular = max(regular, _num(s.get("price") or 0))
    if not price or (currency and cur and str(cur).upper() != str(currency).upper()):
        return None
    if regular <= price:
        regular = _page_regular(doc, price)
    brand = p.get("brand")
    brand = brand.get("name", "") if isinstance(brand, dict) else (brand[0].get("name", "") if isinstance(brand, list) and brand and isinstance(brand[0], dict) else str(brand or ""))
    img = p.get("image")
    img = img[0] if isinstance(img, list) and img else img
    img = img.get("url") if isinstance(img, dict) else img
    cmp_ = f"{regular:.2f}" if regular > price else None
    sku = str(p.get("sku") or p.get("mpn") or "")
    variants = [{"price": f"{price:.2f}", "compare_at_price": cmp_, "available": avail, "option1": sz, "title": sz, "sku": sku}
                for sz in sizes] or [{"price": f"{price:.2f}", "compare_at_price": cmp_, "available": avail,
                                      "option1": None, "title": "Default Title", "sku": sku}]
    return {"id": "h" + hashlib.md5(url.encode()).hexdigest()[:12], "title": html.unescape(str(p.get("name") or "")),
            "vendor": html.unescape(brand), "handle": url.rstrip("/").rsplit("/", 1)[-1],
            "product_type": str(p.get("category") or ""), "tags": [], "images": [{"src": img}] if img else [],
            "variants": variants, "options": [{"name": "Size", "position": 1}] if sizes else [], "_url": url}


def _sitemap_urls(domain, cfg, max_files=40):
    """Adresy z map strony (robots.txt -> sitemap -> indeks), z pamięcią na kilka godzin."""
    hit = _SITEMAP_CACHE.get(domain)
    if hit and time.time() - hit[0] < cfg.get("html", {}).get("sitemap_ttl_h", 6) * 3600:
        return hit[1]
    queue, seen, urls = [], set(), []
    r = http_get(f"https://{domain}/robots.txt", retries=0, timeout=15)
    if r is not None and r.status_code == 200:
        queue = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r.text)
    queue = queue or [f"https://{domain}/sitemap.xml"]
    while queue and len(seen) < max_files:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        r = http_get(sm, retries=0, timeout=30)
        if r is None or r.status_code != 200:
            continue
        body = r.content
        if body[:2] == b"\x1f\x8b":
            import gzip
            try:
                body = gzip.decompress(body)
            except OSError:
                continue
        locs = re.findall(rb"<loc>\s*(.*?)\s*</loc>", body)
        if b"<sitemapindex" in body[:2000]:
            queue += [html.unescape(x.decode("utf-8", "ignore")) for x in locs]
        else:
            urls += [html.unescape(x.decode("utf-8", "ignore")) for x in locs]
    _SITEMAP_CACHE[domain] = (time.time(), urls)
    return urls


def html_candidate_urls(shop, cfg, urls):
    """Tylko adresy produktów marek z listy (np. „…-adidas-…”) i pasujące do filtra sklepu (np. „/pl/”)."""
    flt = re.compile(shop["url_filter"]) if shop.get("url_filter") else None
    slugs = [re.sub(r"[^a-z0-9]+", "-", b.lower()).strip("-") for b in cfg.get("brands", [])]
    pat = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(s) for s in slugs if len(s) >= 3) + r")(?![a-z0-9])")
    hits = [u for u in urls if pat.search(u.lower())]
    return [u for u in hits if flt.search(u)] or hits if flt else hits


def fetch_html_products(shop, cfg, max_pages=None, budget=150):
    """Kolejna porcja stron produktów z mapy strony (kursor przechodzi przez cały sklep w kolejnych skanach)."""
    hc = cfg.get("html", {})
    urls = html_candidate_urls(shop, cfg, _sitemap_urls(shop["domain"], cfg))
    if not urls:
        return None
    n = int(shop.get("pages_per_run", hc.get("pages_per_run", 150)))
    if max_pages:                                     # lekki skan: mniejsza porcja
        n = max(10, n // 3)
    start = HTML_CURSOR.get(shop["domain"], 0) % len(urls)
    batch = (urls[start:] + urls[:start])[:n]
    t0 = time.monotonic()

    def one(u):
        if time.monotonic() - t0 > budget:
            return None
        r = http_get(u, retries=0, timeout=20, max_bytes=3_000_000)
        if r is None or r.status_code != 200:
            return None
        return page_to_product(r.text, u, shop.get("currency")) or {}
    got = parallel_map(one, batch, workers=hc.get("workers", 4), total_timeout=budget + 30)
    HTML_CURSOR[shop["domain"]] = start + len(batch)
    if all(g is None for g in got):                   # żadna strona nie odpowiedziała – sklep niedostępny
        return None
    return [g for g in got if g]


def fetch_woo_products(shop, cfg, max_pages=None, budget=150):
    """Sklepy WooCommerce: publiczne Store API, tylko produkty przecenione (on_sale)."""
    base = "https://" + shop["domain"]
    out = []
    t0 = time.monotonic()
    for page in range(1, (max_pages or shop.get("max_pages", cfg["max_pages"])) + 1):
        if page > 1 and time.monotonic() - t0 > budget:
            break
        r = http_get(f"{base}/wp-json/wc/store/v1/products", params={"per_page": 100, "page": page, "on_sale": "true"})
        if r is None or r.status_code != 200:
            if page == 1:
                return None
            break
        try:
            items = r.json()
        except ValueError:
            return None if page == 1 else out
        if not isinstance(items, list):
            return None if page == 1 else out
        if not items:
            break
        out += [woo_to_product(it) for it in items if isinstance(it, dict)]
        try:
            if page >= int(r.headers.get("X-WP-TotalPages", 0)) > 0:
                break
        except (TypeError, ValueError):
            pass
        if len(items) < 100:
            break
        time.sleep(0.3)
    return out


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
    title = str(product.get("title") or "")
    vendor = str(product.get("vendor") or "")
    hay = f"{vendor} {title}".lower()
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
    popular = shoe and is_popular_shoe(title, brand_name, cfg)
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
            best = (price, cmp_, str(size_raw or ""))
    if best is None:
        return None
    price, cmp_, best_size = best
    others = []                                        # ceny pozostałych dostępnych wariantów (wszystkie rozmiary)
    for v in product.get("variants", []):
        try:
            vp = float(v["price"])
        except (TypeError, ValueError, KeyError):
            continue
        if v.get("available") and vp > 0:
            others.append(vp)
    if others:
        others.remove(price) if price in others else None
    var_median = statistics.median(others) if len(others) >= 2 else None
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
        "shop": shop["domain"], "title": title, "vendor": vendor,
        "brand": CANON.get(m.group(1), m.group(1)),
        "url": product.get("_url") or f"https://{shop['domain']}/products/{product.get('handle')}",
        "image": img, "price": price, "compare_at": cmp_, "currency": cur,
        "price_pln": price * rate, "compare_pln": cmp_ * rate,
        "landed_pln": price * rate * factor, "region": region,
        "discount": (1 - price / cmp_) if cmp_ > price else 0.0,
        "sizes": sorted(set(sizes))[:10], "type": str(product.get("product_type") or ""),
        "ship_pln": ship,
        "keys": style_keys(product, CANON.get(m.group(1), m.group(1))),
        "kids": kids,
        "category": "shoes" if shoe else "clothes",
        "popular": popular,
        "updated_at": product.get("updated_at"),
        "var_median": var_median, "var_n": len(others), "best_size": best_size,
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
    hay = f"{product.get('vendor') or ''} {product.get('title') or ''}".lower()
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


def _verdict(offer, n, med_reg, best_other, cfg, med_price=None):
    market_disc = max(0.0, 1 - offer["price_pln"] / med_reg) if med_reg else 0.0
    res = {"n": n, "median_regular": med_reg, "best_other": best_other, "market_discount": market_disc,
           "median_price": med_price}
    if offer["compare_pln"] > 0 and offer["compare_pln"] > cfg["inflated_ratio"] * med_reg:
        res.update(status="inflated", discount_eff=market_disc)         # „było" zawyżone względem rynku
    else:
        res.update(status="confirmed", discount_eff=max(offer["discount"], market_disc))
    return res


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
    others = drop_outlier_shops(offer, others, cfg)
    if not others:
        return {"status": "none", "discount_eff": offer["discount"]}
    regs = sorted(v[1] for v in others.values())
    prices = sorted(v[0] for v in others.values())
    res = _verdict(offer, len(others), statistics.median(regs), prices[0], cfg, statistics.median(prices))
    res["mean_regular"] = statistics.fmean(regs)                # do alertu: średnia ze wszystkich sklepów z tym modelem
    return res


def drop_outlier_shops(offer, others, cfg):
    """Odrzuca sklepy z cenami „z innej planety" (zwykle źle rozpoznana waluta, np. korony liczone jako euro).
    ≥2 sklepy: wypada sklep, którego cena regularna różni się > outlier_ratio× od mediany pozostałych.
    1 sklep: zostaje tylko, gdy jego cena regularna jest w granicach outlier_ratio× ceny regularnej tego sklepu."""
    k = cfg.get("errors", {}).get("outlier_ratio", 2.5)
    own = offer.get("compare_pln") if offer.get("compare_pln", 0) > offer["price_pln"] else offer["price_pln"]
    if len(others) >= 2:                                  # mediana z innych sklepów + własnej ceny (≥3 głosy)
        m = statistics.median([v[1] for v in others.values() if v[1] > 0] + ([own] if own > 0 else []))
        return {d: (p, r) for d, (p, r) in others.items() if r > 0 and m > 0 and 1 / k <= r / m <= k}
    return {d: (p, r) for d, (p, r) in others.items() if own > 0 and r > 0 and 1 / k <= r / own <= k}


def cached_verify(offer, state, cfg, ts):
    """Lekki skan nie ma pełnego indeksu sklepów – korzysta z werdyktu z ostatniego pełnego skanu (do 12 h)."""
    c = state.get("vcache", {}).get(offer["key"])
    if not c or ts - c["ts"] > 12 * 3600:
        return {"status": "none", "discount_eff": offer["discount"]}
    res = _verdict(offer, c["n"], c["m"], c["b"], cfg, c.get("p"))
    res["mean_regular"] = c.get("a")
    return res


def currency_issues(index, shop_cur, rates, cfg):
    """Wykrywa sklepy z błędnie ustawioną walutą, porównując ceny regularne tych samych modeli parami sklepów.

    Sklep jest oskarżany tylko wtedy, gdy ≥2 inne sklepy (każdy po ≥N wspólnych modeli) pokazują wobec niego
    spójnie skrajny stosunek cen (≥2,5× lub ≤0,4×) i żaden nie zgadza się z nim. Zwraca
    {domena: (obecna_waluta, sugerowana_waluta|None, liczba_partnerów, stosunek)}.
    """
    pair = {}
    for entries in index.values():
        valid = {}
        for d, _p, reg, region in entries:
            if region != "NON_EU" and reg > 0:
                valid[d] = reg
        ds = sorted(valid)
        for a in ds:
            for b in ds:
                if a != b:
                    pair.setdefault((a, b), []).append(valid[a] / valid[b])
    minn = cfg.get("currency_min_samples", 6)
    per = {}
    for (a, _b), rs in pair.items():
        if len(rs) >= minn:
            per.setdefault(a, []).append(statistics.median(rs))
    out = {}
    for a, meds in per.items():
        extreme = [m for m in meds if m >= 2.5 or m <= 0.4]
        normal = [m for m in meds if 0.6 <= m <= 1.6]
        if len(extreme) < 2 or len(extreme) <= len(normal) or max(extreme) / min(extreme) > 1.6:
            continue
        cur = shop_cur.get(a)
        if not cur:
            continue
        mr = statistics.median(extreme)
        true_rate = rates.get(cur, 1.0) / mr
        best, err = None, 0.15
        for c, rt in rates.items():
            if rt > 0:
                e = abs(math.log(rt / true_rate))
                if e < err:
                    best, err = c, e
        out[a] = (cur, best if best != cur else None, len(extreme), mr)
    return out


# ----------------------------------------------------------------------------- Vinted
class Vinted:
    """Wycena „po ile chodzą używane": Vinted (API) → Vinted (HTML) → OLX. Każde źródło może zawieść – skan idzie dalej."""
    SOURCES = ("vinted", "vinted_html", "olx")

    def __init__(self, cfg, state):
        self.cfg, self.state = cfg, state
        self.domain = cfg["vinted_domain"]
        self.olx_domain = cfg.get("olx_domain", "www.olx.pl")
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"})
        self.ready = None
        self.calls = 0
        self.stats = state.setdefault("vstats", {"ok": 0, "err": 0, "last": None})
        self.extra = state.setdefault("vstats_extra", {})
        for k in ("vinted_html", "olx"):
            self.extra.setdefault(k, {"ok": 0, "err": 0, "last": None})
        self.streak = {k: 0 for k in self.SOURCES}

    def _stat(self, src):
        return self.stats if src == "vinted" else self.extra[src]

    def _ok(self, src):
        self._stat(src)["ok"] += 1
        self.streak[src] = 0

    def _fail(self, src, code, body=None):
        st = self._stat(src)
        st["err"] += 1
        st["last"] = code
        if body is not None:
            st["body"] = re.sub(r"\s+", " ", body)[:160]
        self.streak[src] += 1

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

    # --- cache
    def _cache_key(self, src, query):
        return ("olx:" if src == "olx" else "") + query.lower()

    def _cached(self, src, query):
        c = self.state["vinted"].get(self._cache_key(src, query))
        if c and now_ts() - c["ts"] < self.cfg["vinted_cache_days"] * 86400:
            return c["prices"]
        return None

    def _store(self, src, query, prices):
        self.state["vinted"][self._cache_key(src, query)] = {"ts": now_ts(), "prices": prices}

    def _budget(self):
        if self.calls >= self.cfg["vinted_max_lookups_per_run"]:
            return False
        self.calls += 1
        return True

    @staticmethod
    def _brand_ok(brand, blob):
        return brand.lower().split()[0] in blob.lower()

    # --- źródła
    def _fetch_vinted(self, query, brand):
        if not self._init():
            self.streak["vinted"] += 1
            return None
        time.sleep(random.uniform(0.8, 1.6))
        items = None
        for attempt in range(2):
            try:
                r = self.s.get(f"https://{self.domain}/api/v2/catalog/items",
                               params={"search_text": query, "order": "relevance", "per_page": 40},
                               headers={"Accept": "application/json"}, timeout=20)
            except requests.RequestException:
                self._fail("vinted", "conn")
                return None
            if r.status_code in (401, 403) and attempt == 0:
                self.stats["last"] = r.status_code
                self._init(force=True)          # odśwież ciasteczka sesji i spróbuj raz jeszcze
                continue
            if r.status_code != 200:
                self._fail("vinted", r.status_code, r.text or "")
                return None
            try:
                items = r.json().get("items", [])
            except (ValueError, AttributeError):
                self._fail("vinted", "json")
                return None
            break
        if items is None:
            self._fail("vinted", "auth")
            return None
        prices = []
        for it in items:
            if not isinstance(it, dict) or not self._brand_ok(brand, f"{it.get('brand_title', '')} {it.get('title', '')}"):
                continue
            p = it.get("price")
            try:
                p = float(p["amount"] if isinstance(p, dict) else p)
            except (TypeError, ValueError, KeyError):
                continue
            if p > 0:
                prices.append(p)
        self._ok("vinted")
        return prices

    def _fetch_vinted_html(self, query, brand):
        """Zapasowo: ceny z wyników wyszukiwania na stronie (bez filtra marki – zapytanie zaczyna się od marki)."""
        if not self._init():
            self.streak["vinted_html"] += 1
            return None
        time.sleep(random.uniform(0.8, 1.6))
        try:
            r = self.s.get(f"https://{self.domain}/catalog", params={"search_text": query, "order": "relevance"},
                           headers={"Accept": "text/html"}, timeout=20)
        except requests.RequestException:
            self._fail("vinted_html", "conn")
            return None
        if r.status_code != 200:
            self._fail("vinted_html", r.status_code)
            return None
        found = re.findall(r'price\\?"\s*:\s*\{\s*\\?"amount\\?"\s*:\s*\\?"?([0-9]+(?:\.[0-9]+)?)', r.text or "")
        prices = [float(x) for x in found if float(x) > 0]
        if len(prices) < 3:
            self._fail("vinted_html", "no-data")
            return None
        self._ok("vinted_html")
        return prices

    def _fetch_olx(self, query, brand):
        try:
            r = self.s.get(f"https://{self.olx_domain}/api/v1/offers/",
                           params={"offset": 0, "limit": 40, "query": query, "sort_by": "relevance:desc"},
                           headers={"Accept": "application/json"}, timeout=20)
        except requests.RequestException:
            self._fail("olx", "conn")
            return None
        if r.status_code != 200:
            self._fail("olx", r.status_code, r.text or "")
            return None
        try:
            data = r.json().get("data", [])
        except (ValueError, AttributeError):
            self._fail("olx", "json")
            return None
        prices = []
        for it in data:
            if not isinstance(it, dict) or not self._brand_ok(brand, str(it.get("title", ""))):
                continue
            for p in it.get("params") or []:
                if isinstance(p, dict) and p.get("key") == "price":
                    try:
                        v = float((p.get("value") or {}).get("value"))
                    except (TypeError, ValueError):
                        continue
                    if v > 0:
                        prices.append(v)
        self._ok("olx")
        return prices

    def _prices(self, query, brand):
        """(lista cen, nazwa źródła) z pierwszego działającego źródła albo (None, None)."""
        for src in self.SOURCES:
            if self.streak[src] >= 3:                   # źródło padło 3× w tym skanie – nie męczymy go dalej
                continue
            got = self._cached(src if src != "vinted_html" else "vinted", query)
            if got is None:
                if not self._budget():
                    return None, None
                got = getattr(self, "_fetch_" + src)(query, brand)
                if got is not None:
                    self._store("olx" if src == "olx" else "vinted", query, got)
            if got is not None:
                return got, ("OLX" if src == "olx" else "Vinted")
        return None, None

    def comps(self, offer):
        """(est_sale_pln, n_comps, median, poziom, zapytanie, źródło) albo None. poziom 0 = dokładne, 1 = przybliżone."""
        for level, q in enumerate(self.queries(offer)):
            prices, src = self._prices(q, offer["brand"])
            if prices is None:
                return None
            est = self._estimate(prices)
            if est:
                return est + (0 if level == 0 else 1, q, src)
        return None

    def _estimate(self, prices):
        if len(prices) < self.cfg["vinted_min_comps"]:
            return None
        s = sorted(prices)
        p40 = s[int(len(s) * 0.4)]
        return p40 * self.cfg["vinted_haircut"], len(s), statistics.median(s)

    def status_text(self):
        def part(name, st):
            return f"{name} ok {st['ok']}/błędy {st['err']}" + (f" (kod {st['last']})" if st["err"] and st["last"] else "")
        return "; ".join([part("Vinted API", self.stats), part("Vinted HTML", self.extra["vinted_html"]),
                          part("OLX", self.extra["olx"])])


# ----------------------------------------------------------------------------- ocena
def resale_factor(offer, cfg):
    """Jaką część ceny katalogowej da się zwykle odzyskać na Vinted (marka, hitowe modele, buty, dzieci)."""
    rc = cfg.get("resale", {})
    blob = f"{offer.get('brand', '')} {offer.get('title', '')}".lower()
    f = rc.get("brands", {}).get(str(offer.get("brand", "")).lower(), rc.get("default", 0.4))
    for kw, v in rc.get("keywords", {}).items():
        if re.search(r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])", blob):
            f = max(f, v)
    if offer.get("popular"):
        f += rc.get("popular_shoe_bonus", 0.05)
    if offer.get("kids"):
        f *= rc.get("kids_factor", 0.8)
    return min(f, rc.get("max", 0.7))


def shop_trust(domain, cfg, curated=()):
    """(poziom, powód): „wysokie" – znany sklep z listy; „niskie" – sygnały oszustwa; „średnie" – reszta."""
    tc = cfg.get("trust", {})
    d = canon(domain)
    if d in {canon(x) for x in tc.get("trusted_shops", [])} or d in {canon(x) for x in curated}:
        return "wysokie", "znany sklep"
    official = {canon(x) for x in tc.get("official_brand_domains", [])}
    if d in official:
        return "wysokie", "oficjalny sklep marki"
    tld = d.rsplit(".", 1)[-1]
    if tld in tc.get("suspicious_tlds", []):
        return "niskie", f"podejrzana końcówka domeny .{tld}"
    host = d.split(".")[0] if d.count(".") <= 1 else ".".join(d.split(".")[:-1])
    for b in cfg.get("brands", []):
        slug = re.sub(r"[^a-z0-9]", "", b.lower())
        if len(slug) >= 4 and slug in re.sub(r"[^a-z0-9]", "", host) and d not in official:
            if re.search(r"outlet|sale|cheap|tanio|promo|store|shop|official|discount|deal", host):
                return "niskie", f"domena podszywa się pod markę {b}"
    if re.search(r"\d{3,}", host):
        return "niskie", "nietypowa domena z ciągiem cyfr"
    return "średnie", "sklep spoza listy znanych"


def suspicious_cheap(offer, cfg):
    """Drogie marki za grosze w sklepie spoza listy znanych to częściej podróbka/oszustwo niż okazja."""
    pc = cfg.get("trust", {}).get("premium", {})
    if offer.get("trust") == "wysokie":
        return False
    return (str(offer.get("brand", "")).lower() in {b.lower() for b in pc.get("brands", [])}
            and offer["price_pln"] < pc.get("min_pln", 150))


def _fmt_x(x):
    return f"{x:.1f}".replace(".", ",")


def price_error_signals(offer, cfg, rates, ts=None):
    """Sygnały możliwego błędu cenowego: [{"code", "text", "strong"}]. Mocny sygnał = alert 🚨 nawet bez ceny „było"."""
    ec = cfg.get("errors", {})
    out = []
    price = offer["price_pln"]
    if price <= 0:
        return out
    ver = offer.get("verify") or {}
    med_p, n = ver.get("median_price"), ver.get("n", 0)
    if med_p and price <= ec.get("cross_ratio", 0.35) * med_p:
        strong = n >= ec.get("cross_min_shops", 2)
        out.append({"code": "cross", "strong": strong,
                    "text": f"{_fmt_x(med_p / price)}× taniej niż mediana z {n} {'sklepów' if n != 1 else 'innego sklepu'}"})
    vm = offer.get("var_median")
    if vm and offer.get("var_n", 0) >= ec.get("variant_min_others", 2) and offer["price"] <= ec.get("variant_ratio", 0.5) * vm:
        size = offer.get("best_size") or "jeden wariant"
        real_cut = max(offer.get("discount", 0), ver.get("market_discount", 0)) >= ec.get("variant_min_discount", 0.3)
        out.append({"code": "variant", "strong": real_cut,                 # bez realnej obniżki: reszta rozmiarów może być zawyżona
                    "text": f"rozmiar {size} {_fmt_x(vm / offer['price'])}× taniej niż pozostałe warianty"})
    ref = med_p or ver.get("median_regular")
    if ref and n >= ec.get("cross_min_shops", 2):
        ratio = ref / price
        if 8 <= ratio <= 12.5:
            out.append({"code": "decimal", "strong": True, "text": f"~{ratio:.0f}× poniżej rynku – przesunięty przecinek?"})
        cur = offer.get("currency", "EUR")
        rc = rates.get(cur, 1.0)
        for c, r in sorted(rates.items()):
            if c not in ec.get("currency_candidates", ["EUR", "USD", "GBP", "PLN"]):
                continue
            exp = r / rc if rc else 0
            if c != cur and exp >= 2 and abs(ratio / exp - 1) < ec.get("currency_tolerance", 0.12):
                out.append({"code": "currency", "strong": True, "text": f"cena wygląda na wpisaną w {c} zamiast {cur}"})
                break
    prev = offer.get("prev_seen")
    if prev and prev[0] > 0 and offer["price"] <= prev[0] * (1 - cfg["price_drop_alert"]):
        mins = max(1, ((ts or now_ts()) - prev[1]) // 60)
        fast = mins <= ec.get("fast_drop_hours", 6) * 60
        out.append({"code": "fast_drop", "strong": fast,
                    "text": f"cena spadła o {(1 - offer['price'] / prev[0]) * 100:.0f}% od poprzedniego skanu ({mins} min temu)"})
    if offer.get("discount", 0) >= cfg.get("error_discount", 0.85):
        out.append({"code": "huge_discount", "strong": False,
                    "text": f"rabat −{offer['discount'] * 100:.0f}% według sklepu (sprawdź, czy nie podwójny)"})
    hm = offer.get("hist_max")
    if hm and offer["price"] <= hm * (1 - cfg["price_drop_alert"]) and not any(x["code"] == "fast_drop" for x in out):
        out.append({"code": "slow_drop", "strong": False,
                    "text": f"{(1 - offer['price'] / hm) * 100:.0f}% poniżej najwyższej ceny z 45 dni"})
    return out


def multi_units(deff, urgent, cfg):
    """Ile sztuk zakładamy w jednej paczce: przy mega okazji/błędzie cenowym użytkownik zamawia kilka (wysyłka dzieli się)."""
    mc = cfg.get("multi", {})
    if mc.get("enabled", True) and (urgent or deff >= mc.get("min_discount", 0.7)):
        return max(1, int(mc.get("units", 3)))
    return 1


def min_profit(offer, cfg):
    """Minimalny szacowany zysk: buty mają osobny, wyższy próg (shoes.min_profit_pln)."""
    if offer.get("category") == "shoes":
        return cfg.get("shoes", {}).get("min_profit_pln", cfg["min_profit_pln"])
    return cfg["min_profit_pln"]


def net_sale(sale, cfg):
    """Ile realnie zostaje ze sprzedaży na Vinted: minus ryzyko zwrotu/reklamacji, prowizja sprzedającego, pakowanie."""
    c = cfg.get("costs", {})
    return sale * (1 - c.get("return_risk_pct", 0.05) - c.get("vinted_seller_fee_pct", 0.0)) - c.get("packaging_pln", 3)


def deal_score(o, cfg):
    """(wynik 0–100, pewność wysoka/średnia/niska, uzasadnienie). Łączy zysk, ROI, pewność ceny, sklep, płynność, pilność."""
    sc = cfg.get("score", {})
    clamp = lambda x: max(0.0, min(1.0, x))
    sig = o.get("signals") or []
    strong = any(x["strong"] for x in sig)
    ver = o.get("verify") or {}
    why = []
    if o.get("profit") is not None:
        p = clamp(o["profit"] / sc.get("profit_full_pln", 200)) * 30
        r = clamp(o.get("roi", 0) / sc.get("roi_full", 1.5)) * 15
    else:
        p, r = (8, 5) if o.get("error") else (0, 0)
    if o.get("level") in (0, 1) and o.get("comps"):
        c = 20 if o["level"] == 0 else 15
        why.append(f"wycena z {o.get('source') or 'Vinted'} ({o['comps']} ofert)")
    elif any(x["code"] == "cross" and x["strong"] for x in sig):
        c = 20
        why.append(f"porównanie z {ver.get('n')} sklepami")
    elif ver.get("status") == "confirmed":
        c = 18 if ver.get("n", 0) >= 2 else 12
        why.append(f"cena katalogowa potwierdzona w {ver.get('n')} {'sklepach' if ver.get('n', 0) != 1 else 'sklepie'}")
    elif ver.get("status") == "inflated":
        c = 3
        why.append("cena „było” zawyżona względem rynku")
    elif o.get("ref_src") == "znany_sklep":
        c = 12
        why.append("cena „było” ze znanego sklepu")
    else:
        c = 8 if strong else 5
        why.append("cena „było” tylko według sklepu" if not strong else "sygnał błędu bez porównania z rynkiem")
    t = {"wysokie": 15, "średnie": 8}.get(o.get("trust"), 0)
    why.append(o.get("trust_why") or "sklep nieoceniony")
    if o.get("popular"):
        liq = 10
    else:
        liq = clamp((resale_factor(o, cfg) - 0.3) / 0.3) * 10 if cfg.get("resale") else 5
    u = 10 if strong else (5 if o.get("price_drop") else 0)
    score = round(p + r + c + t + liq + u)
    conf = "wysoka" if c >= 15 and t >= 8 else ("niska" if c <= 5 or t == 0 else "średnia")
    return min(score, 100), conf, ", ".join(why)


def group_same_model(alerts):
    """Ten sam model (wspólny kod producenta) w kilku sklepach = jeden alert (najlepszy) z listą pozostałych sklepów."""
    out, seen = [], []
    for a in alerts:                                     # alerty są już posortowane od najlepszego
        keys = set(a.get("keys") or ())
        host = next((b for b, ks in seen if keys and keys & ks), None)
        if host is None:
            a = dict(a, also=[])
            out.append(a)
            seen.append((a, keys))
        else:
            host["also"].append({"shop": a["shop"], "price_pln": a["landed_pln"], "url": a["url"], "key": a["key"],
                                 "price": a["price"]})
    return out


def evaluate(offer, vinted, cfg, state, funnel=None):
    """Zwraca dict z alertem albo None."""
    prev = offer.get("hist_max")                              # najwyższa cena, jaką skaner sam widział w ostatnich 45 dniach
    price_drop = bool(prev and offer["price"] <= prev * (1 - cfg["price_drop_alert"]))
    f = funnel if funnel is not None else {}
    bump = lambda k: f.__setitem__(k, f.get(k, 0) + 1)
    ver = offer.get("verify") or {"status": "none"}
    deff = offer.get("discount_eff", offer["discount"])
    strong = any(x["strong"] for x in offer.get("signals", ()))
    urgent = price_drop or strong                             # błąd cenowy: omija progi rabatu i „niszowych" butów
    if offer["price_pln"] < cfg["min_price_pln"]:
        bump("za_tanie")
        return None
    if offer.get("trust") == "niskie":
        bump("sklep_niezaufany")
        return None
    if suspicious_cheap(offer, cfg):
        bump("podejrzanie_tanio")
        return None
    if strong and offer["price_pln"] > cfg.get("errors", {}).get("max_price_pln", 800):
        bump("blad_za_drogi")
        return None
    if offer.get("category") == "shoes":
        if offer["price_pln"] > cfg["shoes_max_price_pln"] and not strong:
            bump("buty_za_drogie")
            return None
        if not offer.get("popular") and (cfg["shoes"].get("only_popular") or
                                         not (deff >= cfg["shoes"]["other_min_discount"] or urgent)):
            bump("buty_niszowe_bez_ogromnej_zniżki")          # nie-popularny model: tylko błędy cenowe / ogromne zniżki
            return None
    elif offer["price_pln"] > cfg["clothes_max_price_pln"] and not strong:
        bump("ubranie_za_drogie")                              # lepiej schodzą tanie, oryginalne ciuchy
        return None
    if ver["status"] == "inflated":
        bump("cena_katalogowa_zawyzona")
        if not urgent:
            return None
    need_disc = cfg["shoes"].get("min_discount", cfg["min_discount"]) if offer.get("category") == "shoes" else cfg["min_discount"]
    if not (deff >= need_disc or urgent):
        bump("maly_rabat")
        return None
    bump("rabat_ok")
    bump("potwierdzone" if ver["status"] == "confirmed" else "niepotwierdzone")
    est = vinted.comps(offer) if vinted else None
    offer = dict(offer, price_drop=price_drop, prev_price=prev, vinted_query=Vinted.build_query(offer))
    units = multi_units(deff, urgent, cfg)
    offer.update(units=units, ship_unit=offer["ship_pln"] / units)
    if strong:
        bump("sygnal_bledu")
    if est:
        sale, n, median, level, used_q, src = est
        cost = offer["landed_pln"] + offer["ship_unit"]
        profit = net_sale(sale, cfg) - cost
        roi = profit / cost if cost else 0
        bump("wycena_ok")
        if profit < min_profit(offer, cfg) or roi < cfg["min_roi"]:
            bump("zysk_za_maly")
            f.setdefault("_near", []).append((round(profit), offer["title"][:50], offer["shop"], round(deff * 100), offer.get("url")))
            return None
        offer.update(sale=sale, comps=n, median=median, profit=profit, roi=roi, level=level, used_query=used_q, source=src,
                     error=bool(offer["landed_pln"] <= cfg["error_price_ratio"] * median
                                or offer["discount"] >= cfg["error_discount"] or urgent))
    else:
        # Vinted/OLX niedostępne: szacunek z ceny katalogowej × współczynnik „jak schodzi" danej marki/modelu
        trusted = ver["status"] == "confirmed" and bool(ver.get("median_regular"))
        own_cmp = offer["compare_pln"] if offer.get("compare_pln", 0) > offer["price_pln"] else None
        # znany/oficjalny sklep nie zawyża ceny „było" – traktujemy ją jak potwierdzoną
        shop_ok = not trusted and own_cmp and offer.get("trust") == "wysokie" and cfg.get("trust", {}).get("trust_shop_compare", True)
        ref = ver["median_regular"] if trusted else own_cmp
        need = cfg["min_discount"] if (trusted or shop_ok) else cfg["unverified_min_discount"]
        if shop_ok:
            offer["ref_src"] = "znany_sklep"
        if deff < need and not urgent:
            bump("bez_wyceny")
            bump("bez_wyceny_odrzucone")
            return None
        if ref and cfg.get("resale"):
            factor = resale_factor(offer, cfg) * (1.0 if (trusted or shop_ok) else cfg["resale"].get("unverified_haircut", 0.8))
            sale = ref * factor
            cost = offer["landed_pln"] + offer["ship_unit"]
            profit = net_sale(sale, cfg) - cost
            roi = profit / cost if cost else 0
            bump("wycena_szacunkowa")
            if not urgent and (profit < min_profit(offer, cfg) or roi < cfg["min_roi"]):
                bump("zysk_za_maly")
                f.setdefault("_near", []).append((round(profit), offer["title"][:50], offer["shop"], round(deff * 100), offer.get("url")))
                return None
            offer.update(sale=sale, comps=ver.get("n", 0), median=ref, profit=profit, roi=roi, level=2, factor=factor,
                         used_query=None, source="szacunek", error=bool(deff >= cfg["error_discount"] or urgent))
        else:
            bump("bez_wyceny")
            offer.update(sale=None, comps=0, median=None, profit=None, roi=None, level=None, used_query=None, source=None,
                         error=bool(deff >= cfg["error_discount"] or urgent))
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


def _tg_send(method, payload):
    r = tg_call(method, payload)
    if r is not None and r.status_code == 429:                   # limit Telegrama: odczekaj tyle, ile każe
        try:
            wait = min(30, int(r.json().get("parameters", {}).get("retry_after", 5)))
        except (ValueError, AttributeError, TypeError):
            wait = 5
        time.sleep(wait + 1)
        r = tg_call(method, payload)
    return r is not None and r.status_code == 200


def _button(text, target):
    """Przycisk z linkiem albo – gdy cel zaczyna się od „cb:" – przycisk zwrotny (np. ocena 👍/👎)."""
    if str(target).startswith("cb:"):
        return {"text": text, "callback_data": str(target)[3:][:64]}
    return {"text": text, "url": target}


def notify(text, photo=None, buttons=None, dry=False, silent=False):
    """Wysyła alert. Kolejno: zdjęcie+HTML → tekst HTML → zwykły tekst z przyciskami → zwykły tekst bez przycisków."""
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if dry or not os.environ.get("TELEGRAM_BOT_TOKEN") or not chat:
        print("\n[ALERT" + ("-CICHY" if silent else "-GŁOŚNY") + "]" + ("[foto " + photo + "]" if photo else ""),
              re.sub(r"<[^>]+>", "", text), buttons or "")
        return True
    markup = {"inline_keyboard": [[_button(t, u) for t, u in row] for row in buttons]} if buttons else None
    extra = {"reply_markup": markup} if markup else {}
    base = {"chat_id": chat, "disable_notification": silent}
    plain = re.sub(r"<[^>]+>", "", html.unescape(text))[:4000]
    attempts = []
    if photo:
        attempts.append(("sendPhoto", {**base, "photo": photo, "caption": text[:1000], "parse_mode": "HTML", **extra}))
    attempts.append(("sendMessage", {**base, "text": text[:4000], "parse_mode": "HTML", **extra}))
    attempts.append(("sendMessage", {**base, "text": plain, **extra}))
    attempts.append(("sendMessage", {**base, "text": plain}))
    for method, payload in attempts:
        if _tg_send(method, payload):
            time.sleep(1.0)                                      # Telegram: ~1 wiadomość/s do jednego czatu
            return True
    return False


def is_loud(o, cfg):
    """Głośny alert: możliwy błąd cenowy albo wysoki zysk potwierdzony dokładnymi danymi z Vinted."""
    confirmed = (o.get("verify") or {}).get("status") == "confirmed" and o.get("discount_eff", 0) >= 0.75
    return bool(o["error"] or confirmed or (o["profit"] is not None and o.get("level") == 0
                                            and o["profit"] >= cfg.get("loud_profit_pln", 100)))


def _money(o, value, cur_value=None):
    """„599 zł" dla sklepów w PLN, „160 EUR (~712 zł)" dla pozostałych."""
    if o["currency"] == "PLN":
        return f"{value:.0f} zł"
    return f"{cur_value:.0f} {o['currency']} (~{value:.0f} zł)" if cur_value is not None else f"~{value:.0f} zł"


def format_offer(o, vinted, cfg=None):
    """Krótki alert: co, gdzie, za ile, ile to warte i ile zostaje."""
    e = html.escape
    if o["error"]:
        head = "🚨 <b>MOŻLIWY BŁĄD CENOWY</b>"
    elif cfg and is_loud(o, cfg):
        head = "🔥 <b>Mocna perełka</b>"
    else:
        head = "💎 <b>Perełka</b>"
    if o.get("kids"):
        head = "👶 " + head
    shop = f"🏪 {e(o['shop'])}"
    if o.get("score") is not None:
        shop += f" · 💡 {o['score']}/100, pewność {o.get('confidence')}"
    lines = [f"{head} · {e(o['brand'])}", f"<b>{e(o['title'][:90])}</b>", shop]
    price = f"💰 <b>{_money(o, o['price_pln'], o['price'])}</b>"
    if o["compare_at"] > o["price"]:
        tag = "" if (o.get("verify") or {}).get("status") == "confirmed" else (
            ", wg znanego sklepu" if o.get("ref_src") == "znany_sklep" else ", NIEPOTWIERDZONE")
        price += f" · było {_money(o, o['compare_pln'], o['compare_at'])} (−{o['discount'] * 100:.0f}%{tag})"
    lines.append(price)
    ver = o.get("verify") or {}
    if ver.get("status") in ("confirmed", "inflated"):
        avg = ver.get("mean_regular") or ver["median_regular"]
        shops = f"{ver['n']} {'sklepie' if ver['n'] == 1 else 'sklepach'}"
        real = f" → realnie −{ver['market_discount'] * 100:.0f}%" if ver.get("market_discount", 0) > 0 else ""
        lines.append(f"🏷 Cena rynkowa: średnio {avg:.0f} zł w {shops}{real}")
    sig = [x for x in (o.get("signals") or []) if x["code"] != "huge_discount"]
    if sig:
        lines.append("❗ " + e("; ".join(x["text"] for x in sig)))
    if o["profit"] is not None:
        how = {2: "szacunek"}.get(o.get("level"), f"{o['comps']} ofert" + (", podobne" if o.get("level") == 1 else ""))
        per = "/szt." if o.get("units", 1) > 1 else ""
        lines.append(f"📈 Vinted ~{o['sale']:.0f} zł ({how}) · zysk <b>{o['profit']:.0f} zł{per}</b> (ROI {o['roi'] * 100:.0f}%)")
        if o.get("units", 1) > 1:
            lines.append(f"📦 Przy {o['units']} szt. w paczce: wysyłka ~{o['ship_unit']:.0f} zł/szt., zysk razem "
                         f"~{o['profit'] * o['units']:.0f} zł (jeśli sklep ma tyle sztuk)")
    else:
        lines.append("⚠️ Brak wyceny – sprawdź na Vinted")
    extra = []
    if o["sizes"]:
        extra.append("📏 " + e(", ".join(o["sizes"][:6])) + ("…" if len(o["sizes"]) > 6 else ""))
    extra.append(f"🚚 ~{o['ship_pln']:.0f} zł" + (" + VAT/cło" if o["region"] == "NON_EU" else ""))
    lines.append(" · ".join(extra))
    if o.get("also"):
        lines.append("🔁 Też w: " + e(", ".join(f"{x['shop']} (~{x['price_pln']:.0f} zł)" for x in o["also"][:3])))
    return "\n".join(lines)


# ----------------------------------------------------------------------------- pomiar: dziennik alertów i oceny 👍/👎
def alert_id(key):
    return hashlib.sha1(str(key).encode()).hexdigest()[:10]


def _iso_ts(v):
    try:
        return int(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def record_alert(state, a, ts, src="sklep"):
    """Zapis alertu do stanu (state["alog"]) – na tej podstawie liczona jest trafność i opóźnienie alertów."""
    upd = _iso_ts(a.get("updated_at"))
    ver = a.get("verify") or {}
    rec = {"ts": ts, "shop": a.get("shop"), "title": str(a.get("title", ""))[:80], "url": a.get("url"),
           "price_pln": round(a.get("landed_pln") or a.get("price_pln") or 0, 2),
           "regular_pln": round(ver.get("median_regular") or a.get("compare_pln") or 0, 2),
           "disc": round(a.get("discount_eff", a.get("discount", 0)) or 0, 3),
           "sale": round(a["sale"], 2) if a.get("sale") else None,
           "profit": round(a["profit"], 2) if a.get("profit") is not None else None,
           "score": a.get("score"), "conf": a.get("confidence"), "signals": a.get("signals", []),
           "error": bool(a.get("error")), "src": src, "val": a.get("source"),
           "lat": (ts - upd) if upd and upd <= ts else None, "fb": None}
    aid = alert_id(a.get("key") or a.get("url"))
    state.setdefault("alog", {})[aid] = rec
    return aid


def feedback_buttons(aid):
    return [("👍 trafione/kupiłem", f"cb:fb:+:{aid}"), ("👎 śmieć", f"cb:fb:-:{aid}")]


def apply_feedback(state, updates):
    """Zapisuje oceny z przycisków. Zwraca listę (callback_id, tekst) do potwierdzenia w Telegramie."""
    acks = []
    for u in updates:
        if not isinstance(u, dict):
            continue
        state["tg_offset"] = max(state.get("tg_offset", 0), int(u.get("update_id", 0)) + 1)
        cq = u.get("callback_query") or {}
        m = re.fullmatch(r"fb:([+-]):([0-9a-f]{10})", str(cq.get("data", "")))
        if not m:
            continue
        rec = state.get("alog", {}).get(m.group(2))
        if rec is None:
            acks.append((cq.get("id"), "Ten alert jest już za stary"))
            continue
        rec["fb"], rec["fb_ts"] = m.group(1), now_ts()
        acks.append((cq.get("id"), "Zapisane 👍" if m.group(1) == "+" else "Zapisane 👎"))
    return acks


def poll_feedback(state):
    r = tg_call("getUpdates", {"offset": state.get("tg_offset", 0), "timeout": 0})
    if r is None or r.status_code != 200:
        return 0
    try:
        updates = r.json().get("result", [])
    except ValueError:
        return 0
    acks = apply_feedback(state, updates)
    for cid, text in acks:
        if cid:
            tg_call("answerCallbackQuery", {"callback_query_id": cid, "text": text})
    return len(acks)


def near_report(near):
    """„Prawie okazje": 5 ofert najbliżej progu zysku, z linkami – widać, co ucieka przy obecnych progach."""
    if not near:
        return ""
    rows = []
    for n in near[:5]:
        name = html.escape(str(n[1]))
        if len(n) > 4 and n[4]:
            name = f'<a href="{html.escape(str(n[4]), quote=True)}">{name}</a>'
        rows.append(f"• {name} – {html.escape(str(n[2]))}, −{n[3]}%, zysk ~{n[0]} zł")
    return "🔎 Prawie okazje (poniżej progu zysku):\n" + "\n".join(rows) + "\n"


def accuracy_report(state, ts, days=1):
    """Tekst do raportu dziennego: liczba alertów, oceny, trafność, najlepsze sklepy, opóźnienie."""
    recs = [r for r in state.get("alog", {}).values() if ts - r["ts"] < days * 86400]
    allr = list(state.get("alog", {}).values())
    up, down = sum(r.get("fb") == "+" for r in allr), sum(r.get("fb") == "-" for r in allr)
    lines = [f"🎯 Alerty (24 h): {len(recs)}, w tym błędy cenowe: {sum(r['error'] for r in recs)}"]
    if up + down:
        lines.append(f"Oceny (30 dni): 👍 {up} / 👎 {down} – trafność {up / (up + down) * 100:.0f}%")
    else:
        lines.append("Oceny (30 dni): brak – klikaj 👍/👎 pod alertami, to pozwoli stroić progi")
    shops = {}
    for r in allr:
        if r.get("fb") == "+":
            shops[r["shop"]] = shops.get(r["shop"], 0) + 1
    if shops:
        lines.append("Najlepsze sklepy: " + ", ".join(f"{d} ({n}👍)" for d, n in sorted(shops.items(), key=lambda t: -t[1])[:5]))
    lats = sorted(r["lat"] for r in recs if r.get("lat") is not None)
    if lats:
        lines.append(f"Opóźnienie (zmiana produktu → alert): mediana {lats[len(lats) // 2] // 60} min")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- RSS
def parse_rss(xml_text):
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        attrs = {}
        for ch in it:                                    # np. <pepper:merchant name="..." price="..."/>
            for k, v in ch.attrib.items():
                attrs.setdefault(k.split("}")[-1].lower(), v)
        out.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                    "desc": re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or "")), "attrs": attrs})
    return out


PRICE_RE = re.compile(r"(?:(\d{1,5}(?:[.,]\d{1,2})?)\s?(zł|pln|€|eur|£|gbp)|(€|£)\s?(\d{1,5}(?:[.,]\d{1,2})?))", re.I)
CODE_RE = re.compile(r"(?:kod(?:em)?|code|gutschein(?:code)?|coupon|rabattcode|código|codice)\s*[:\-]?\s*[„\"']?([A-Z0-9]{4,20})\b")
TEMP_RE = re.compile(r"(-?\d{1,4})\s?°")


def rss_details(it, rates):
    """(cena_pln|None, temperatura|None, kod|None) z wpisu RSS – z atrybutów, tytułu albo opisu."""
    blob = f"{it['title']} {it['desc'][:800]}"
    price = None
    raw = it.get("attrs", {}).get("price")
    cands = ([raw] if raw else []) + [blob]
    for txt in cands:
        m = PRICE_RE.search(str(txt))
        if m:
            num = (m.group(1) or m.group(4)).replace(",", ".")
            sym = (m.group(2) or m.group(3)).lower()
            cur = {"zł": "PLN", "pln": "PLN", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}[sym]
            try:
                price = float(num) * rates.get(cur, 1.0)
            except ValueError:
                price = None
            break
    t = it.get("attrs", {}).get("temperature") or (TEMP_RE.search(blob).group(1) if TEMP_RE.search(blob) else None)
    try:
        temp = int(float(t)) if t is not None else None
    except ValueError:
        temp = None
    code = CODE_RE.search(blob)
    return price, temp, code.group(1) if code else None


def _kw_re(words):
    return re.compile(r"(?<![a-zà-ž])(" + "|".join(re.escape(w.lower()) for w in words) + r")", re.I)


def rss_is_apparel(title, blob, brand, cfg):
    """Wpis RSS o ubraniu lub (rzadziej) bucie z popularnego modelu – a nie o grze, elektronice itp."""
    rc = cfg.get("rss_filter", {})
    if _kw_re(rc.get("exclude", ["steam"])).search(blob):
        return False
    title_l = title.lower()
    if _kw_re(rc.get("apparel", ["hoodie"])).search(title_l):
        return True
    if _kw_re(rc.get("shoes", ["sneaker"])).search(title_l) or is_popular_shoe(title, brand, cfg):
        return is_popular_shoe(title, brand, cfg)          # buty: tylko popularne modele
    return False


def scan_feeds(cfg, state, bre, dry, rates=None):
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
            if brand and not rss_is_apparel(it["title"], blob, CANON.get(brand.group(1), brand.group(1)), cfg):
                continue                                  # np. „Champion Edition" gry albo elektronika – nie ciuchy
            is_err = any(k in blob for k in kw)
            pct = [int(x) for x in re.findall(r"-\s?(\d{2})\s?%", blob)]
            big = bool(pct) and max(pct) >= cfg["rss_min_percent"]
            price, temp, code = rss_details(it, rates or cfg["rates_to_pln"])
            hot = (temp is not None and temp >= cfg.get("rss_hot_temp", 300) and bool(pct)
                   and max(pct) >= cfg.get("rss_hot_min_percent", 60))
            if brand and (is_err or big or hot):
                state["seen_links"][it["link"]] = now_ts()
                tag = ("🚨 <b>MOŻLIWY BŁĄD CENOWY</b>" if is_err else
                       "🔥 <b>Gorąca okazja</b>" if hot and not big else "🔥 <b>Duża przecena</b>")
                info = [x for x in (f"~{price:.0f} zł" if price else None, f"{temp}°" if temp is not None else None,
                                    f"−{max(pct)}%" if pct else None, f"kod: <code>{html.escape(code)}</code>" if code else None) if x]
                text = f"{tag} · {html.escape(feed['name'])}\n<b>{html.escape(it['title'][:140])}</b>"
                if info:
                    text += "\n" + " · ".join(info)
                if is_err:
                    text += "\n⚡ Kup szybko – sklep może anulować zamówienie."
                aid = record_alert(state, {"key": it["link"], "shop": feed["name"], "title": it["title"], "url": it["link"],
                                           "price_pln": price or 0, "error": is_err,
                                           "signals": [{"code": "rss", "strong": is_err, "text": f"{temp}°" if temp else "RSS"}]},
                                   now_ts(), src="rss")
                notify(text, buttons=[[("🔗 Otwórz", it["link"])], feedback_buttons(aid)], dry=dry, silent=not is_err)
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


def fix_currency(shop, cfg, fixes=None):
    """Waluta sklepu. Pierwszeństwo: wpis w config.json > domena .pl > sklepy UK z .com > automatyczna korekta > to, co zgłosił sklep."""
    d = canon(shop["domain"])
    ov = cfg.get("currency_overrides", {})
    forced = ov.get(d) or ov.get("www." + d)
    if forced:
        shop["currency"] = forced
    elif d.endswith(".pl"):
        shop["currency"] = "PLN"
    elif d in UK_COM_SHOPS:
        shop["currency"] = "GBP"
    elif fixes and fixes.get(shop["domain"]):
        shop["currency"] = fixes[shop["domain"]]
    return shop


def probe_shopify(d):
    """(sklep|None, rozstrzygające). rozstrzygające=False, gdy serwer w ogóle nie odpowiedział (można spróbować później)."""
    r = http_get(f"https://{d}/products.json", params={"limit": 1}, retries=0, timeout=15)
    if r is None:
        return None, False
    try:
        ok = r.status_code == 200 and bool(r.json().get("products"))
    except (ValueError, AttributeError):
        ok = False
    if not ok:
        return None, True
    cur = guess_currency(d)
    m = http_get(f"https://{d}/meta.json", retries=0, timeout=15)
    try:
        if m is not None and m.status_code == 200:
            cur = m.json().get("currency") or cur
    except (ValueError, AttributeError):
        pass
    return {"domain": d, "currency": cur}, True


def probe_woo(d):
    r = http_get(f"https://{d}/wp-json/wc/store/v1/products", params={"per_page": 1}, retries=0, timeout=15)
    if r is None:
        return None, False
    try:
        data = r.json() if r.status_code == 200 else None
    except ValueError:
        data = None
    if not (isinstance(data, list) and data and isinstance(data[0], dict) and "prices" in data[0]):
        return None, True
    cur = (data[0].get("prices") or {}).get("currency_code") or guess_currency(d)
    return {"domain": d, "currency": cur, "type": "woo"}, True


def discover_shops(cfg, state):
    """Sprawdza kolejnych kandydatów z candidates.txt (Shopify, a potem WooCommerce) i dodaje działające."""
    path = ROOT / "candidates.txt"
    if not path.exists():
        return 0
    known = {canon(x["domain"]) for x in load_json(ROOT / "shops.json", [])} | {canon(x["domain"]) for x in state["extra_shops"]}
    tested, woo_done = set(state["tested"]), set(state.setdefault("woo_tested", []))
    jobs, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        d = line.strip()
        if not d or d.startswith("#") or canon(d) in known or d in seen:
            continue
        seen.add(d)
        if d in tested and d in woo_done:
            continue
        jobs.append(d)
    fails = state.setdefault("probe_fails", {})
    # nowi przed tymi, którzy nie odpowiadali; polskie (.pl, wysyłka ~15 zł) przed zagranicznymi
    jobs.sort(key=lambda d: (fails.get(d, 0), not canon(d).endswith(".pl")))
    jobs = jobs[:cfg["discover_per_run"]]

    def probe(d):
        res, conclusive = None, True
        if d not in tested:
            res, c1 = probe_shopify(d)
            conclusive = conclusive and c1
        if res is None and d not in woo_done:
            res, c2 = probe_woo(d)
            conclusive = conclusive and c2
        return res, conclusive

    added = 0
    for d, out in zip(jobs, parallel_map(probe, jobs, workers=10, total_timeout=240)):
        res, conclusive = out if out else (None, False)
        if not conclusive:                               # brak odpowiedzi: po `probe_max_tries` próbach kandydat odpada
            fails[d] = fails.get(d, 0) + 1
            conclusive = fails[d] >= cfg.get("probe_max_tries", 3)
        if conclusive:                                   # nie zapamiętujemy kandydata, jeśli serwer po prostu nie odpowiedział
            if d not in tested:
                state["tested"].append(d)
            if d not in woo_done:
                state["woo_tested"].append(d)
        if res and canon(d) not in known:
            state["extra_shops"].append(res)
            known.add(canon(d))
            nt = state.setdefault("new_today", [])
            if not any(canon(x.split()[0]) == canon(d) for x in nt):      # www.x i x to ten sam sklep
                nt.append(f"{d} ({res['currency']}{', Woo' if res.get('type') == 'woo' else ''})")
            added += 1
    return added


def pick_hot(shops, state, cfg):
    """Sklepy do lekkiego skanu: małe (szybkie do pobrania) i te, z których już były alerty."""
    scored = []
    for x in shops:
        info = state["shops"].get(x["domain"], {})
        count = info.get("count")
        if count is None or info.get("fails", 0) >= 3:
            continue
        y = state["shop_yield"].get(x["domain"], 0)
        if count <= cfg.get("light_max_products", 3000) or y > 0 or x.get("sale_path"):
            scored.append((-y, 0 if x.get("sale_path") else 1, count, x["domain"], x))
    scored.sort(key=lambda t: t[:4])
    return [t[4] for t in scored[:cfg.get("light_max_shops", 20)]]


def split_cold(shops, state, cfg, ts):
    """Pełny skan: sklepy bez żadnej okazji od `cold_days` dni skanujemy tylko co `cold_every`-ty pełny skan.
    Zwraca (do_skanu, pominięte_zimne)."""
    days, every = cfg.get("cold_days", 14), max(1, cfg.get("cold_every", 4))
    if state.get("full_n", 0) % every == 0:
        return shops, []
    hot, cold = [], []
    for x in shops:
        info = state["shops"].get(x["domain"], {})
        first = info.get("first") or ts
        last_hit = state.get("shop_hit", {}).get(x["domain"], first)
        (cold if ts - first > days * 86400 and ts - last_hit > days * 86400 else hot).append(x)
    return hot, cold


# ----------------------------------------------------------------------------- główny przebieg
def run(args, full=True):
    """Jeden przebieg. full=True: pełny skan (wszystkie sklepy, odkrywanie, raport dzienny).
    full=False: lekki skan – tylko małe i „gorące" sklepy, szybki, do łapania błędów cenowych między pełnymi skanami."""
    cfg = load_json(ROOT / "config.json", {})
    state = load_state(args.state)
    HTML_CURSOR.update(state.get("html_cursor", {}))
    bre = brand_pattern(cfg["brands"])
    rates = get_rates(cfg, state)
    ts = now_ts()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dry = args.dry_run
    vinted = Vinted(cfg if full else dict(cfg, vinted_max_lookups_per_run=cfg.get("light_vinted_lookups", 10)), state)
    if not dry:
        poll_feedback(state)                                 # oceny 👍/👎 kliknięte od ostatniego skanu

    discovered = discover_shops(cfg, state) if full else 0
    fixes = state["currency_fix"]
    for x in state["extra_shops"]:
        fix_currency(x, cfg, fixes)
    shops = dedupe_shops([fix_currency(dict(x), cfg, fixes) for x in load_json(ROOT / "shops.json", []) + state["extra_shops"]])

    # dostawa do Polski: wykluczone waluty (np. sklepy z USA) i sklepy, które nie wysyłają do PL
    shipmap = state.setdefault("ship_pl", {})
    if full:
        unchecked = [x["domain"] for x in shops if x["domain"] not in shipmap][:cfg.get("ship_checks_per_run", 20)]
        for dom, res in zip(unchecked, parallel_map(ships_to_poland, unchecked, workers=6, total_timeout=120)):
            shipmap[dom] = res
    suspects = {d: t for d, t in state["currency_suspect"].items() if ts - t < 86400}
    state["currency_suspect"] = suspects
    skipped = [x["domain"] for x in shops if x.get("currency") in cfg.get("excluded_currencies", [])
               or shipmap.get(x["domain"]) is False]
    shops = [x for x in shops if x["domain"] not in skipped and x["domain"] not in suspects]

    # które sklepy skanować (zepsute sprawdzamy rzadziej)
    active = []
    for x in shops:
        info = state["shops"].get(x["domain"], {})
        if info.get("fails", 0) >= 12 and ts - info.get("last_try", 0) < 86400:
            continue
        active.append(x)
    sale_paths = state.setdefault("sale_paths", {})
    for x in active:
        if x["domain"] in sale_paths:
            x["sale_path"] = sale_paths[x["domain"]]
    cold = []
    if full:
        state["full_n"] = state.get("full_n", 0) + 1
        active, cold = split_cold(active, state, cfg, ts)
    else:
        active = pick_hot(active, state, cfg)
    max_pages = None if full else cfg.get("light_max_pages", 8)
    results = parallel_map(lambda x: fetch_shop_products(x, cfg, max_pages), active, workers=cfg.get("scan_workers", 12),
                           total_timeout=cfg.get("scan_deadline_s", 420))

    for x in active:
        if "sale_path" in x:
            sale_paths[x["domain"]] = x["sale_path"]
    offers, scanned, failed, index = [], 0, [], {}
    for shop, products in zip(active, results):
        info = state["shops"].setdefault(shop["domain"], {"fails": 0, "last_try": 0})
        if products is None:
            if full:                                     # „błędy z rzędu" liczymy tylko w pełnych skanach
                info["last_try"] = ts
                info["fails"] = info.get("fails", 0) + 1
            failed.append(shop["domain"])
            continue
        if full:
            info["last_try"] = ts
            info["fails"] = 0
            info["count"] = len(products)
            info.setdefault("first", ts)
        scanned += len(products)
        for p in products:
            ref = build_ref(p, shop, cfg, rates, bre)
            if ref:
                for k in ref[0]:
                    index.setdefault(k, []).append((shop["domain"], ref[1], ref[2], ref[3]))
            o = parse_offer(p, shop, cfg, rates, bre)
            if o:
                offers.append(o)

    # automatyczne wykrywanie błędnej waluty sklepu (tylko pełny skan – potrzebny pełny indeks modeli)
    if full and index:
        ov = cfg.get("currency_overrides", {})
        bad = set()
        for dom, (cur, sug, n, ratio) in currency_issues(index, {x["domain"]: x["currency"] for x in active}, rates, cfg).items():
            if canon(dom) in ov or "www." + canon(dom) in ov or canon(dom).endswith(".pl"):
                continue
            bad.add(dom)
            if sug:
                state["currency_fix"][dom] = sug
                msg = (f"🛠 Poprawiłem walutę sklepu <b>{html.escape(dom)}</b>: {cur} → {sug} "
                       f"(ceny tych samych modeli różnią się ~{ratio:.1f}× od {n} innych sklepów). Liczę w {sug} od następnego skanu.")
            else:
                state["currency_suspect"][dom] = ts
                msg = (f"⚠️ Sklep <b>{html.escape(dom)}</b> ma ceny ~{ratio:.1f}× inne niż {n} innych sklepów i nie pasują do żadnej "
                       f"znanej waluty. Pomijam go na dobę. Jeśli znasz walutę, wpisz ją w config.json → currency_overrides.")
            notify(msg, dry=dry, silent=True)
        if bad:
            offers = [o for o in offers if o["shop"] not in bad]
            for k in list(index):
                index[k] = [e for e in index[k] if e[0] not in bad]

    curated = [x["domain"] for x in load_json(ROOT / "shops.json", [])]
    trust_map = {}
    for o in offers:
        o["verify"] = verify_price(o, index, cfg) if full else cached_verify(o, state, cfg, ts)
        o["discount_eff"] = o["verify"]["discount_eff"]
        h = state["maxp"].get(o["key"])
        o["hist_max"] = h[0] if h else None
        o["prev_seen"] = state.setdefault("lastp", {}).get(o["key"])
        o["signals"] = price_error_signals(o, cfg, rates, ts)
        o["trust"], o["trust_why"] = trust_map.setdefault(o["shop"], shop_trust(o["shop"], cfg, curated))
        v = o["verify"]
        if full and v["status"] != "none" and (o["discount"] >= 0.3 or v.get("market_discount", 0) >= 0.3):
            state["vcache"][o["key"]] = {"ts": ts, "n": v["n"], "m": round(v["median_regular"], 2), "b": round(v["best_other"], 2),
                                         "p": round(v["median_price"], 2) if v.get("median_price") else None,
                                         "a": round(v["mean_regular"], 2) if v.get("mean_regular") else None}

    # wycena i alerty
    alerts = []
    funnel = {"sklepow_ok": len(active) - len(failed), "produktow": scanned, "markowe_dostepne": len(offers),
              "rabat>=30%": sum(1 for o in offers if o["discount"] >= 0.30),
              "rabat>=50%": sum(1 for o in offers if o["discount"] >= 0.50),
              "rabat>=60%": sum(1 for o in offers if o["discount"] >= 0.60)}
    hits = state.setdefault("shop_hit", {})
    for o in offers:                                      # „trafienie" sklepu: realna okazja albo sygnał błędu
        if o.get("discount_eff", 0) >= cfg["min_discount"] or any(x["strong"] for x in o.get("signals", ())):
            hits[o["shop"]] = ts
    for o in sorted(offers, key=lambda o: -o["discount"]):
        if not dedupe(o, state):
            funnel["juz_wyslane"] = funnel.get("juz_wyslane", 0) + 1
            continue
        res = evaluate(o, vinted, cfg, state, funnel)
        if res:
            res["score"], res["confidence"], res["conf_why"] = deal_score(res, cfg)
            if res["score"] < cfg.get("score", {}).get("min", 40) and not res["error"]:
                funnel["niski_wynik"] = funnel.get("niski_wynik", 0) + 1
                f_near = funnel.setdefault("_near", [])
                f_near.append((round(res["profit"] or 0), res["title"][:50], res["shop"], round(res["discount"] * 100), res.get("url")))
                continue
            alerts.append(res)
    near = sorted(funnel.pop("_near", []), reverse=True)[:5]
    print(f"[{'pełny' if full else 'lekki'}] Lejek:", ", ".join(f"{k}={v}" for k, v in funnel.items()))
    if near:
        print("Prawie (zysk, produkt, sklep, rabat%):", near)
    if full:
        state["last_funnel"] = funnel
        state["near"] = near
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
            notify("\n".join(lines), dry=dry, silent=True)
    alerts.sort(key=lambda a: (not a["error"], -a.get("score", 0), -(a["profit"] if a["profit"] is not None else -1)))
    alerts = group_same_model(alerts)

    sent = 0
    for a in alerts[:cfg["max_alerts_per_run"]]:
        aid = alert_id(a["key"])
        buttons = [[("🛒 Kup", a["url"])]] + [[(f"🛒 {x['shop']} (~{x['price_pln']:.0f} zł)", x["url"])] for x in a["also"][:2]] \
            + [[("🔎 Vinted", vinted.search_url(a.get("used_query") or a["vinted_query"]))], feedback_buttons(aid)]
        if notify(format_offer(a, vinted, cfg), photo=a["image"], buttons=buttons, dry=dry, silent=not is_loud(a, cfg)):
            record_alert(state, a, ts)
            state["alerts"][a["key"]] = {"price": a["price"], "ts": ts}
            for x in a["also"]:
                state["alerts"][x["key"]] = {"price": x["price"], "ts": ts}
            state["shop_yield"][a["shop"]] = state["shop_yield"].get(a["shop"], 0) + 1
            sent += 1
    if len(alerts) > cfg["max_alerts_per_run"]:
        notify(f"ℹ️ Jeszcze {len(alerts) - cfg['max_alerts_per_run']} okazji czeka – pokażę w kolejnym skanie.", dry=dry, silent=True)

    # historia cen (najwyższa widziana cena + ostatnia cena) – do wykrywania realnych i nagłych spadków
    for o in offers:
        state["lastp"][o["key"]] = [round(o["price"], 2), ts]
        h = state["maxp"].get(o["key"])
        if h is None or o["price"] >= h[0] or ts - h[1] > 45 * 86400:
            state["maxp"][o["key"]] = [round(o["price"], 2), ts]

    print("Wycena używanych:", vinted.status_text(), f"| treść ostatniego błędu Vinted: {vinted.stats.get('body', '')!r}")
    all_failed = all(st["ok"] == 0 for st in (vinted.stats, vinted.extra["vinted_html"], vinted.extra["olx"]))
    if full and all_failed and vinted.stats["err"] > 0 and state.get("vinted_warn") != today and not args.no_summary:
        state["vinted_warn"] = today
        notify(f"⚠️ <b>Wycena używanych niedostępna</b> – {html.escape(vinted.status_text())}. "
               f"Ostatnia odpowiedź Vinted: {html.escape(vinted.stats.get('body', '')[:100])}. "
               f"Alerty opierają się wtedy na weryfikacji cen w sklepach i historii cen.", dry=dry, silent=True)

    rss_sent, feeds_ok, feeds_fail = scan_feeds(cfg, state, bre, dry, rates) if not args.no_rss else (0, 0, [])

    # sprzątanie
    state["alerts"] = {k: v for k, v in state["alerts"].items() if ts - v["ts"] < 14 * 86400}
    state["maxp"] = {k: v for k, v in state["maxp"].items() if ts - v[1] < 90 * 86400}
    state["lastp"] = {k: v for k, v in state.get("lastp", {}).items() if ts - v[1] < 7 * 86400}
    state["html_cursor"] = dict(HTML_CURSOR)
    state["seen_links"] = {k: v for k, v in state["seen_links"].items() if ts - v < 14 * 86400}
    state["vinted"] = {k: v for k, v in state["vinted"].items() if ts - v["ts"] < 14 * 86400}
    state["vcache"] = {k: v for k, v in state["vcache"].items() if ts - v["ts"] < 48 * 3600}
    state["alog"] = {k: v for k, v in state.get("alog", {}).items() if ts - v["ts"] < 30 * 86400}
    d = state["daily"]
    d["alerts"] = d.get("alerts", 0) + sent + rss_sent
    d["scans"] = d.get("scans", 0) + 1

    # dzienne podsumowanie
    if full and state["last_summary"] != today and datetime.now(timezone.utc).hour >= 6 and not args.no_summary:
        lf = state["last_funnel"]
        broken = [dom for dom, i in state["shops"].items() if i.get("fails", 0) >= 3]
        woo = sum(1 for x in state["extra_shops"] if x.get("type") == "woo")
        text = (f"📊 <b>Perełki – raport dzienny</b>\n"
                f"Skanów: {d['scans']}, alertów: {d['alerts']}\n"
                f"Sklepów aktywnych: {len(shops) - len(broken)}/{len(shops)} (w tym WooCommerce: {woo}; pominięte, bo nie dowożą do PL: {len(skipped)})\n"
                f"Kandydaci sprawdzeni: {len(state['tested'])}, z czego działa: {len(state['extra_shops'])}\n"
                + (f"➕ Nowe sklepy: {', '.join(state.get('new_today', [])[:15])}\n" if state.get("new_today") else "") +
                f"Ostatni pełny skan – produktów: {lf.get('produktow')}, markowych dostępnych: {lf.get('markowe_dostepne')}\n"
                f"Z rabatem ≥30%: {lf.get('rabat>=30%')}, ≥50%: {lf.get('rabat>=50%')}, ≥60%: {lf.get('rabat>=60%')}\n"
                f"Cena katalogowa: potwierdzona {lf.get('potwierdzone', 0)}, zawyżona (odrzucone) "
                f"{lf.get('cena_katalogowa_zawyzona', 0)}, niepotwierdzona {lf.get('niepotwierdzone', 0)}\n"
                f"Odfiltrowane: ubrania >{cfg['clothes_max_price_pln']} zł {lf.get('ubranie_za_drogie', 0)}, "
                f"buty >{cfg['shoes_max_price_pln']} zł {lf.get('buty_za_drogie', 0)}, "
                f"buty niszowe bez ogromnej zniżki {lf.get('buty_niszowe_bez_ogromnej_zniżki', 0)}\n"
                f"Odpadło: już wysłane {lf.get('juz_wyslane', 0)}, zysk za mały {lf.get('zysk_za_maly', 0)}, "
                f"bez wyceny {lf.get('bez_wyceny', 0)}\n"
                + near_report(state.get("near")) +
                f"Wycena używanych: {vinted.status_text()}\n"
                + accuracy_report(state, ts) + "\n"
                f"Źródła RSS ok: {feeds_ok}/{len(cfg['feeds'])}" +
                (f"\n⚠️ Nie działają: {', '.join(broken[:8])}" if broken else "") +
                (f"\n⚠️ RSS: {', '.join(feeds_fail)}" if feeds_fail else "") +
                (f"\n🛠 Poprawione waluty: {', '.join(f'{k}→{v}' for k, v in state['currency_fix'].items())}" if state["currency_fix"] else ""))
        notify(text, dry=dry, silent=True)
        state["last_summary"] = today
        state["daily"] = {}
        state["vstats"] = {"ok": 0, "err": 0, "last": None}
        state["vstats_extra"] = {}
        state["new_today"] = []

    if skipped and full:
        print(f"Pominięte (nie wysyłają do PL / waluta wykluczona): {len(skipped)}")
    if cold:
        print(f"Zimne sklepy (bez okazji od {cfg.get('cold_days', 14)} dni) pominięte w tym pełnym skanie: {len(cold)}")
    print(f"[{'pełny' if full else 'lekki'}] Sklepów: {len(active)} (błędy: {len(failed)}), produktów: {scanned}, markowych: {len(offers)}, "
          f"alertów: {sent}+{rss_sent} RSS, odkryto: {discovered}")
    if failed:
        print("Nie działają:", ", ".join(failed))
    if not args.no_save:
        save_state(args.state, state)
    return {"alerts": alerts, "sent": sent + rss_sent, "state": state, "full": full}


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
    """Pętla: co `interval` minut skan; co `full_every`-ty jest pełny, pozostałe lekkie (szybkie, gorące sklepy)."""
    start = time.time()
    max_s, interval = args.max_minutes * 60, args.interval * 60
    every = max(1, int(getattr(args, "full_every", 3)))
    head = git_out("rev-parse", "HEAD")
    n = 0
    last_err = {}
    while True:
        t0 = time.time()
        n += 1
        full = (n - 1) % every == 0
        res = None
        try:
            res = run(args, full=full)
        except Exception as exc:                       # jeden zły skan nie zatrzymuje pętli
            import traceback
            traceback.print_exc()
            print("Błąd skanu:", repr(exc))
            sig = repr(exc)[:120]
            if last_err.get(sig, 0) < time.time() - 3600:
                last_err[sig] = time.time()
                notify(f"⚠️ <b>Błąd skanera</b>: {html.escape(sig)}", dry=args.dry_run, silent=True)
        print(f"Iteracja {n} ({'pełna' if full else 'lekka'}) trwała {time.time() - t0:.0f} s")
        if os.environ.get("GITHUB_ACTIONS") and not args.no_save and (full or (res and res.get("sent"))):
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
    ap.add_argument("--interval", type=float, default=5, help="minuty między skanami w pętli")
    ap.add_argument("--full-every", type=int, default=3, help="co który skan w pętli jest pełny (reszta lekkie)")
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

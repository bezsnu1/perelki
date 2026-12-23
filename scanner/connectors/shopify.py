"""Uniwersalny connector Shopify: /products.json - ten sam format w setkach
sklepow, bez selektorow HTML. Tylko produkty na przecenie (compare_at_price
> price), marki z whitelisty, kategoria po tytule / typie produktu.

Poprawki v5 (12.2026):
- Auto-ochrona przed bledna waluta Shopify Markets (IP PL vs IP Chmura):
  Sklepy z Shopify Markets (np. Urbanstar, Dope Factory, Eraldo) zwracaja w
  /products.json ceny w PLN dla polskiego IP, ale w EUR/USD dla IP serwerowni
  GitHub Actions. Connector sprawdza lekki endpoint /cart.js raz na domene w
  przebiegu i dobiera faktyczna walute zwrocona przez serwer (z bezpiecznikiem
  dla sklepow w CZK, gdzie /products.json trzyma bazowe korony).
- Wysylka zawsze przeliczana ze zdefiniowanej waluty bazowej sklepu (shipping_to_pl),
  niezaleznie od dynamicznej waluty prezentacji cen produktow.
"""
from __future__ import annotations

import json
import threading
import time
from urllib.parse import urlsplit

from ..core.matching import brand_of, category_of
from ..core.vinted import extract_style_code
from ..http import fetch, is_blocked
from ..models import Offer

PAGE_SIZE = 250
_CART_CURRENCY_CACHE: dict[str, tuple[float, str]] = {}
_CART_LOCK = threading.Lock()
_CART_TTL = 43200.0  # 12 h w pamieci procesu
# Wszystkie sklepy Shopify wspoldziela globalny limit IP (~20 zapytan/min na CDN Shopify):
# 1 watek + odstep 2.6 s + bezpiecznik po 2 kolejnych 429 chroni przed masowym banem 100 sklepow.
_SHOPIFY_SEM = threading.Semaphore(1)
_SHOPIFY_PACE_LOCK = threading.Lock()
_SHOPIFY_LAST_REQ = 0.0
_SHOPIFY_MIN_GAP = 2.6
_SHOPIFY_429_STREAK = 0
_SHOPIFY_TRIPPED_UNTIL = 0.0


def reset_shopify_circuit() -> None:
    global _SHOPIFY_429_STREAK, _SHOPIFY_TRIPPED_UNTIL
    with _SHOPIFY_PACE_LOCK:
        _SHOPIFY_429_STREAK = 0
        _SHOPIFY_TRIPPED_UNTIL = 0.0


def _shopify_fetch(url: str, *, timeout: float = 12.0, accept_json: bool = True, retries: int = 0, fresh_ttl: float = 0.0):
    global _SHOPIFY_LAST_REQ, _SHOPIFY_429_STREAK, _SHOPIFY_TRIPPED_UNTIL
    with _SHOPIFY_SEM:
        with _SHOPIFY_PACE_LOCK:
            now_m = time.monotonic()
            if now_m < _SHOPIFY_TRIPPED_UNTIL:
                return "shopify_budget", ""
            wait = _SHOPIFY_MIN_GAP - (now_m - _SHOPIFY_LAST_REQ)
            if wait > 0:
                time.sleep(wait)
            _SHOPIFY_LAST_REQ = time.monotonic()
        st, body = fetch(url, timeout=timeout, accept_json=accept_json, retries=retries, fresh_ttl=fresh_ttl)
        with _SHOPIFY_PACE_LOCK:
            if st == 429:
                _SHOPIFY_429_STREAK += 1
                if _SHOPIFY_429_STREAK >= 2:
                    _SHOPIFY_TRIPPED_UNTIL = time.monotonic() + 180.0
            elif st == 200:
                _SHOPIFY_429_STREAK = 0
        return st, body


def _root(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def _image(p: dict) -> str:
    imgs = p.get("images") or []
    src = (imgs[0] or {}).get("src", "") if imgs else ""
    if src and "cdn.shopify.com" in src and "width=" not in src:
        src += ("&" if "?" in src else "?") + "width=300"
    return src


def _size_label(v: dict) -> str:
    t = str(v.get("title") or "").strip()
    if not t or t.lower() == "default title":
        return ""
    return t


def detect_active_currency(root: str, configured_cur: str, fx: dict) -> str:
    """Sprawdza aktywna walute koszyka (/cart.js) dla danej domeny Shopify,
    chroniac przed rozjazdem walut miedzy polskim IP a chmura GitHub Actions.
    Dla sklepow w CZK (np. Popname) /products.json trzyma stala walute bazowa CZK."""
    cfg = (configured_cur or "PLN").upper()
    if cfg == "CZK" or not root.startswith("http"):
        return cfg
    now = time.time()
    with _CART_LOCK:
        cached = _CART_CURRENCY_CACHE.get(root)
        if cached and now - cached[0] < _CART_TTL:
            return cached[1] or cfg
    live_cur = ""
    st, body = _shopify_fetch(f"{root}/cart.js", timeout=6.0, accept_json=True, retries=0, fresh_ttl=43200.0)
    if st == 200 and body and '"currency"' in body:
        try:
            cand = str(json.loads(body).get("currency") or "").upper()
            if cand in fx:
                live_cur = cand
        except Exception:
            live_cur = ""
    with _CART_LOCK:
        _CART_CURRENCY_CACHE[root] = (now, live_cur)
    return live_cur or cfg


def parse_products(
    products: list[dict],
    store: dict,
    fx: dict,
    root: str,
    *,
    price_currency: str | None = None,
) -> list[Offer]:
    cfg_cur = (store.get("currency") or "PLN").upper()
    p_cur = (price_currency or cfg_cur).upper()
    price_rate = fx.get(p_cur, fx.get(cfg_cur, 1.0))
    ship_cur = (store.get("shipping_currency") or cfg_cur).upper()
    ship_rate = fx.get(ship_cur, 1.0)
    ship = round(float(store.get("shipping_to_pl") or 0.0) * ship_rate, 2)
    offers: list[Offer] = []
    for p in products:
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        ptype = str(p.get("product_type") or "")
        brand = brand_of(title, str(p.get("vendor") or ""))
        if not brand:
            continue
        groups: dict[tuple[float, float], dict] = {}
        for v in p.get("variants") or []:
            if v.get("available") is False:
                continue  # wyprzedany rozmiar
            try:
                price = float(v.get("price") or 0)
                compare = float(v.get("compare_at_price") or 0)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            orig_cmp = compare if compare > price else 0.0
            g = groups.setdefault((price, orig_cmp), {"sizes": [], "sku": str(v.get("sku") or "")})
            label = _size_label(v)
            if label and label not in g["sizes"]:
                g["sizes"].append(label)
        if not groups:
            continue
        category = category_of(title, ptype)
        url = f"{root}/products/{p.get('handle', '')}"
        img = _image(p)
        for (price, compare), g in groups.items():
            offers.append(
                Offer(
                    store_id=store["id"],
                    store_name=store["name"],
                    title=title,
                    brand=brand,
                    url=url,
                    price_pln=round(price * price_rate, 2),
                    original_price_pln=round(compare * price_rate, 2) if compare > price else None,
                    currency=cfg_cur,
                    raw_price=price,
                    shipping_pln=ship,
                    image=img,
                    sizes=g["sizes"],
                    category=category,
                    sku=extract_style_code(g["sku"], title, url) or g["sku"],
                    ptype=ptype,
                )
            )
    return offers


def fetch_store(store: dict, fx: dict, max_pages: int = 1) -> tuple[list[Offer], str | None]:
    """Zwraca (oferty, problem). problem: None = OK, '401'/'403'/'429' = blokada,
    inny tekst = blad (HTTP != 200, zly JSON). Pipeline liczy to uczciwie."""
    offers: list[Offer] = []
    listing = store["url"].split("?")[0].rstrip("/")
    root = _root(listing) + store.get("locale_path", "")
    cfg_cur = (store.get("currency") or "PLN").upper()
    # Pomijamy /cart.js dla standardowych sklepow EUR/PLN, aby nie podwajac zapytan do CDN Shopify.
    need_cart = store.get("check_cart_currency") is True and cfg_cur not in ("EUR", "PLN", "CZK") and "example" not in root
    active_cur = detect_active_currency(root, cfg_cur, fx) if need_cart else cfg_cur
    note = None
    page = 1
    while page <= max(1, max_pages):
        url = f"{listing}/products.json?limit={PAGE_SIZE}&page={page}"
        t_req = time.monotonic()
        status, body = _shopify_fetch(url, accept_json=True, fresh_ttl=1800.0)
        elapsed = time.monotonic() - t_req
        if status == "shopify_budget":
            return offers, "shopify_budget"
        if is_blocked(status):
            return offers, str(status)
        if status == 404 and page == 1 and listing != root and "/collections/" in listing:
            note = f"kolekcja {listing[len(root):]} nie istnieje (404), czytam caly sklep"
            listing = root
            continue
        if status != 200 or not body:
            return offers, f"HTTP {status} (strona {page})"
        try:
            data = json.loads(body)
        except ValueError:
            return offers, f"zly JSON (strona {page})"
        products = data.get("products", []) if isinstance(data, dict) else []
        offers.extend(parse_products(products, store, fx, root, price_currency=active_cur))
        if len(products) < PAGE_SIZE:
            break
        page += 1
        if page <= max_pages:
            time.sleep(max(0.12, 0.65 - elapsed))
    return offers, note

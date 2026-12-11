"""Uniwersalny connector Shopify: /products.json - ten sam format w setkach
sklepow, bez selektorow HTML. Tylko produkty na przecenie (compare_at_price
> price), marki z whitelisty, kategoria po tytule / typie produktu.

Adres sklepu moze wskazywac kolekcje wyprzedazy (np. .../collections/sale):
wtedy czytamy {kolekcja}/products.json. Wczesniej czytane byly najnowsze
produkty calego sklepu (strona 1-2 z /products.json), czyli glownie nowosci
w pelnej cenie - stad wiele sklepow z 0 ofert.

Poprawki 12.2026:
- wysylka przeliczana z waluty sklepu na PLN (110 DKK liczylo sie jak 110 zl,
  15 EUR jak 15 zl - zysk byl zawyzony o 40-50 zl na kazdej ofercie z UE);
- tylko dostepne warianty, jedna oferta na (cena, cena przed obnizka) z lista
  rozmiarow zamiast osobnej oferty na kazdy rozmiar;
- marka i kategoria ze wspolnego modulu core/matching.py (granice slow,
  aliasy, typ produktu).
"""
from __future__ import annotations

import json
import time
from urllib.parse import urlsplit

from ..core.matching import brand_of, category_of
from ..core.vinted import extract_style_code
from ..http import fetch, is_blocked
from ..models import Offer

PAGE_SIZE = 250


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


def parse_products(products: list[dict], store: dict, fx: dict, root: str) -> list[Offer]:
    cur = store.get("currency", "PLN")
    rate = fx.get(cur, 1.0)
    ship = round(float(store.get("shipping_to_pl") or 0.0) * rate, 2)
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
            if price <= 0 or compare <= price:
                continue  # tylko przecenione
            g = groups.setdefault((price, compare), {"sizes": [], "sku": str(v.get("sku") or "")})
            label = _size_label(v)
            if label and label not in g["sizes"]:
                g["sizes"].append(label)
        if not groups:
            continue
        category = category_of(title, ptype)
        url = f"{root}/products/{p.get('handle', '')}"
        img = _image(p)
        for (price, compare), g in groups.items():
            offers.append(Offer(
                store_id=store["id"], store_name=store["name"], title=title,
                brand=brand, url=url,
                price_pln=round(price * rate, 2), original_price_pln=round(compare * rate, 2),
                currency=cur, raw_price=price, shipping_pln=ship,
                image=img, sizes=g["sizes"], category=category, sku=extract_style_code(g["sku"], title, url) or g["sku"], ptype=ptype,
            ))
    return offers


def fetch_store(store: dict, fx: dict, max_pages: int = 2) -> tuple[list[Offer], str | None]:
    """Zwraca (oferty, problem). problem: None = OK, '401'/'403'/'429' = blokada,
    inny tekst = blad (HTTP != 200, zly JSON). Pipeline liczy to uczciwie."""
    offers: list[Offer] = []
    listing = store["url"].split("?")[0].rstrip("/")
    root = _root(listing)
    note = None
    page = 1
    while page <= max(1, max_pages):
        url = f"{listing}/products.json?limit={PAGE_SIZE}&page={page}"
        status, body = fetch(url, accept_json=True)
        if is_blocked(status):
            return offers, str(status)
        if status == 404 and page == 1 and listing != root and "/collections/" in listing:
            # Kolekcja zniknela (zmiana nazwy) - czytamy caly sklep, ale glosno.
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
        offers.extend(parse_products(products, store, fx, root))
        if len(products) < PAGE_SIZE:
            break
        page += 1
        if page <= max_pages:
            time.sleep(1.0)
    return offers, note

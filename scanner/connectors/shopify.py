"""Uniwersalny connector Shopify: /products.json - ten sam format w setkach
sklepow, bez selektorow HTML. Tylko produkty na przecenie (compare_at_price
> price), marki z whitelisty, kategoria po tytule / typie produktu."""
from __future__ import annotations

import json

from ..http import fetch, is_blocked
from ..models import BRANDS, Offer

FOOTWEAR_WORDS = ["shoe", "sneaker", "boot", "trainer", "buty", "sneakersy",
                  "obuwie", "schuhe", "chaussure", "scarpe"]


def _brand_of(title: str, vendor: str) -> str:
    text = f"{vendor} {title}".lower()
    for b in BRANDS:
        if b.lower() in text:
            return b
    return ""


def _category(title: str, ptype: str) -> str:
    t = f"{title} {ptype}".lower()
    return "footwear" if any(w in t for w in FOOTWEAR_WORDS) else "apparel"


def fetch_store(store: dict, fx: dict, max_pages: int = 2) -> tuple[list[Offer], str | None]:
    """Zwraca (oferty, problem). problem: None = OK, '401'/'403'/'429' = blokada,
    inny tekst = blad (HTTP != 200, zly JSON). Pipeline liczy to uczciwie."""
    offers: list[Offer] = []
    base = store["url"].rstrip("/")
    for page in range(1, max_pages + 1):
        url = f"{base}/products.json?limit=250&page={page}"
        status, body = fetch(url, accept_json=True)
        if is_blocked(status):
            return offers, str(status)
        if status != 200 or not body:
            return offers, f"HTTP {status} (strona {page})"
        try:
            data = json.loads(body)
        except ValueError:
            return offers, f"zly JSON (strona {page})"
        products = data.get("products", [])
        if not products:
            break
        for p in products:
            title = p.get("title", "")
            vendor = p.get("vendor", "")
            brand = _brand_of(title, vendor)
            if not brand:
                continue
            for v in p.get("variants", []):
                try:
                    price = float(v.get("price") or 0)
                    compare = float(v.get("compare_at_price") or 0)
                except (TypeError, ValueError):
                    continue
                if price <= 0 or compare <= price:
                    continue  # tylko przecenione
                cur = store.get("currency", "PLN")
                rate = fx.get(cur, 1.0)
                price_pln = round(price * rate, 2)
                orig_pln = round(compare * rate, 2)
                img = (p.get("images") or [{}])[0].get("src", "")
                offers.append(Offer(
                    store_id=store["id"], store_name=store["name"], title=title,
                    brand=brand, url=f"{base}/products/{p.get('handle', '')}",
                    price_pln=price_pln, original_price_pln=orig_pln,
                    currency=cur, raw_price=price,
                    shipping_pln=store.get("shipping_to_pl") or 0.0,
                    image=img, sizes=[str(v.get("title", ""))],
                    category=_category(title, p.get("product_type", "")),
                    sku=str(v.get("sku", "")),
                ))
    return offers, None

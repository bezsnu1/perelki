"""Generyczny connector HTML - bez selektorow per sklep.

Dwa tryby, w tej kolejnosci:
1. JSON-LD Product (sklepy, ktore go maja) - najpewniejszy.
2. Bloki produktowe Shopware (PickSport / SportSpar / Outlet46 i podobne):
   kotwica z klasa product-name / product--title, a w jej sasiedztwie cena
   i przekreslona stara cena. Bez selektorow per sklep - wzorce klas sa
   wspolne dla Shopware.
Zadnych zgadywanych cen: jesli nie ma ceny w bloku, oferta nie powstaje.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import time
from urllib.parse import urljoin

from ..http import fetch, is_blocked
from ..models import BRANDS, Offer

JSONLD_RE = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
# Kotwica produktu: klasa product-name (Shopware 6) albo product--title (Shopware 5).
ANCHOR_A_RE = re.compile(
    r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*(?:product-name|product--title)[^"]*"[^>]*>\s*([^<]{3,150})',
    re.I)
ANCHOR_B_RE = re.compile(
    r'<a[^>]*class="[^"]*(?:product-name|product--title)[^"]*"[^>]*href="([^"]+)"[^>]*>\s*([^<]{3,150})',
    re.I)
PRICE_RE = re.compile(r"(\d{1,3}(?:[\.\s]\d{3})*[.,]\d{2}|\d+)\s*(€|EUR|zł|PLN|£|GBP)", re.I)
# Liczba dziesietna bez wymaganej waluty obok: w Shopware cena wyglada jak
# "39. 99 * statt 1 130,00 €" - waluta jest dopiero przy starej cenie.
PRICE_NUM_RE = re.compile(r"\d{1,3}(?:\.\d{3})*[.,]\d{2}")
BRAND_SPAN_RE = re.compile(
    r'product-manufacturer-text[^>]*>\s*([^<]{2,40})<', re.I)
FOOTWEAR_WORDS = ["buty", "sneakers", "shoe", "sneaker", "obuwie", "schuhe", "botki",
                  "schuh", "chaussure"]
CUR_RATE_HINT = {"€": "EUR", "EUR": "EUR", "zł": "PLN", "PLN": "PLN", "£": "GBP", "GBP": "GBP"}


def _brand_of(text: str) -> str:
    low = text.lower()
    for b in BRANDS:
        if b.lower() in low:
            return b
    return ""


def _num(raw: str) -> float:
    # "1.130,00" (DE) -> 1130.00 ; "39.99" (kropka dziesietna) -> 39.99 ; "14,99" -> 14.99
    raw = raw.replace("\u00a0", "").replace(" ", "")
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _parse_jsonld(body: str, store: dict, fx: dict) -> list[Offer]:
    offers: list[Offer] = []
    for m in JSONLD_RE.finditer(body or ""):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if not isinstance(it, dict) or it.get("@type") != "Product":
                continue
            name = htmlmod.unescape(str(it.get("name", "")))
            brand = _brand_of(name)
            if not brand:
                continue
            off = it.get("offers") or {}
            if isinstance(off, list):
                off = off[0] if off else {}
            try:
                price = float(off.get("price") or 0)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            cur = str(off.get("priceCurrency") or store.get("currency", "PLN")).upper()
            rate = fx.get(cur, 1.0)
            url = str(off.get("url") or it.get("url") or store["url"])
            if url.startswith("/"):
                url = store["url"].rstrip("/") + url
            offers.append(Offer(
                store_id=store["id"], store_name=store["name"], title=name, brand=brand,
                url=url, price_pln=round(price * rate, 2), currency=cur, raw_price=price,
                shipping_pln=store.get("shipping_to_pl") or 0.0,
                category="footwear" if any(w in name.lower() for w in FOOTWEAR_WORDS) else "apparel",
            ))
    return offers


def _parse_blocks(body: str, store: dict, fx: dict) -> list[Offer]:
    # Kotwice w obu kolejnosciach atrybutow (href przed class i odwrotnie).
    raw_matches = []
    for rx in (ANCHOR_A_RE, ANCHOR_B_RE):
        for m in rx.finditer(body):
            raw_matches.append((m.start(), m.group(1), m.group(2)))
    raw_matches.sort(key=lambda t: t[0])
    # Odduplikuj po URL.
    seen_urls: set[str] = set()
    matches = []
    for start, href, title in raw_matches:
        if href in seen_urls:
            continue
        seen_urls.add(href)
        matches.append((start, href, title))
    offers: list[Offer] = []
    for i, (start, href, title_raw) in enumerate(matches):
        title = htmlmod.unescape(re.sub(r"\s+", " ", title_raw).strip())
        if len(title) < 4:
            continue
        end = matches[i + 1][0] if i + 1 < len(matches) else start + 3000
        chunk = body[start:min(end, start + 3000)]
        # Producent jest w bloku (Shopware) - najpewniejsza marka.
        bm = BRAND_SPAN_RE.search(chunk)
        brand = _brand_of(bm.group(1)) if bm else _brand_of(title)
        if not brand:
            continue
        # Ceny sa rozbite tagami (14,<span>99</span>) - najpierw wyczysc tagi.
        clean = htmlmod.unescape(re.sub(r"<[^>]+>", " ", chunk))
        clean = re.sub(r"\s+", " ", clean)
        # Ceny rozbite tagami: "39. 99" albo "14, 99" -> "39.99" / "14,99".
        clean = re.sub(r"([.,])\s+(\d{2})(?!\d)", r"\1\2", clean)
        # Pierwsza liczba dziesietna w bloku to cena, kolejna wieksza to stara cena.
        nums = PRICE_NUM_RE.findall(clean)
        if not nums:
            continue
        price = _num(nums[0])
        cur = store.get("currency", "PLN")
        m_cur = re.search(r"(€|EUR|zł|PLN|£|GBP)", clean)
        if m_cur:
            cur = CUR_RATE_HINT.get(m_cur.group(1), cur)
        orig = None
        for raw in nums[1:]:
            v = _num(raw)
            if v > price:
                orig = v
                break
        if price <= 0:
            continue
        url = href if href.startswith("http") else store["url"].rstrip("/") + href
        offers.append(Offer(
            store_id=store["id"], store_name=store["name"], title=title, brand=brand,
            url=url, price_pln=round(price * fx.get(cur, 1.0), 2),
            original_price_pln=round(orig * fx.get(cur, 1.0), 2) if orig else None,
            currency=cur, raw_price=price,
            shipping_pln=store.get("shipping_to_pl") or 0.0,
            category="footwear" if any(w in title.lower() for w in FOOTWEAR_WORDS) else "apparel",
        ))
    return offers


MAGENTO_ITEM_RE = re.compile(r'class="item product product-item')
MAGENTO_LINK_RE = re.compile(
    r'<a[^>]*class="product-item-link"[^>]*href="([^"]+)"[^>]*>\s*([^<]{3,200})', re.I)
MAGENTO_FINAL_RE = re.compile(r'data-price-amount="([\d.]+)"[^>]*data-price-type="finalPrice"')
MAGENTO_OLD_RE = re.compile(r'data-price-amount="([\d.]+)"[^>]*data-price-type="oldPrice"')


def _parse_magento(body: str, store: dict, fx: dict) -> list[Offer]:
    """Magento 2 (np. 8a.pl): blok li.product-item, cena koncowa i cena
    rekomendowana w data-price-amount. Stara cena tylko jesli jest w bloku."""
    starts = [m.start() for m in MAGENTO_ITEM_RE.finditer(body)]
    offers: list[Offer] = []
    for i, s in enumerate(starts):
        chunk = body[s:starts[i + 1] if i + 1 < len(starts) else s + 8000]
        lm = MAGENTO_LINK_RE.search(chunk)
        pm = MAGENTO_FINAL_RE.search(chunk)
        if not lm or not pm:
            continue
        title = htmlmod.unescape(re.sub(r"\s+", " ", lm.group(2)).strip())
        brand = _brand_of(title)
        if not brand:
            continue
        price = float(pm.group(1))
        if price <= 0:
            continue
        om = MAGENTO_OLD_RE.search(chunk)
        orig = float(om.group(1)) if om and float(om.group(1)) > price else None
        cur = store.get("currency", "PLN")
        rate = fx.get(cur, 1.0)
        offers.append(Offer(
            store_id=store["id"], store_name=store["name"], title=title, brand=brand,
            url=lm.group(1), price_pln=round(price * rate, 2),
            original_price_pln=round(orig * rate, 2) if orig else None,
            currency=cur, raw_price=price,
            shipping_pln=store.get("shipping_to_pl") or 0.0,
            category="footwear" if any(w in title.lower() for w in FOOTWEAR_WORDS) else "apparel",
        ))
    return offers


def parse_page(body: str, store: dict, fx: dict) -> list[Offer]:
    """Kolejno: JSON-LD, bloki Shopware, Magento. Pierwszy, ktory cos da, wygrywa."""
    for parser in (_parse_jsonld, _parse_blocks, _parse_magento):
        offers = parser(body, store, fx)
        if offers:
            return offers
    return []


NEXT_RE_A = re.compile(r'<link[^>]*rel="next"[^>]*href="([^"]+)"', re.I)
NEXT_RE_B = re.compile(r'<link[^>]*href="([^"]+)"[^>]*rel="next"', re.I)
NEXT_RE_C = re.compile(r'<a[^>]*rel="next"[^>]*href="([^"]+)"', re.I)
NEXT_RE_D = re.compile(r'<a[^>]*href="([^"]+)"[^>]*rel="next"', re.I)
# Przycisk "Nastepna" z klasa next (Magento: class="action next", Shopware: pagination-next).
NEXT_RE_E = re.compile(r'<a[^>]*class="[^"]*\b(?:action next|pagination-next|next-page|page-next)\b[^"]*"[^>]*href="([^"]+)"', re.I)
NEXT_RE_F = re.compile(r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*\b(?:action next|pagination-next|next-page|page-next)\b[^"]*"', re.I)


def next_page_url(body: str, current: str) -> str | None:
    """Adres nastepnej strony: rel="next" (standard SEO), potem przycisk
    "Nastepna" z klasa next. Bez zgadywania parametrow typu ?page=2."""
    for rx in (NEXT_RE_A, NEXT_RE_B, NEXT_RE_C, NEXT_RE_D, NEXT_RE_E, NEXT_RE_F):
        m = rx.search(body or "")
        if not m:
            continue
        href = htmlmod.unescape(m.group(1)).strip()
        if not href or href.startswith(("#", "javascript:")):
            continue
        nxt = urljoin(current, href)
        if nxt != current:
            return nxt
    return None


def fetch_store(store: dict, fx: dict, max_pages: int = 1) -> tuple[list[Offer], str | None]:
    """Zwraca (oferty, problem). problem: None = OK, '401'/'403'/'429' = blokada,
    inny tekst = blad. Czyta do max_pages stron po rel="next"."""
    url = store["url"]
    offers: list[Offer] = []
    seen: set[str] = set()
    for page in range(1, max(1, max_pages) + 1):
        if not url or url in seen:
            break
        seen.add(url)
        status, body = fetch(url)
        if is_blocked(status):
            return offers, str(status)
        if status != 200 or not body:
            return offers, f"HTTP {status} (strona {page})"
        page_offers = parse_page(body, store, fx)
        if not page_offers:
            break
        offers.extend(page_offers)
        url = next_page_url(body, url)
        if url:
            time.sleep(1.0)
    return offers, None

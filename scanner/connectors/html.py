"""Generyczny connector HTML - bez selektorow per sklep.

Kolejnosc:
1. Parsery kart platform (connectors/cards.py): IdoSell, Magento 2, Shoper,
   PrestaShop, plentymarkets, Sportano, basketzone, selectshop, r-gol.
   Platforme rozpoznajemy po klasach w HTML, nie po nazwie sklepu.
   Wygrywa parser, ktory dal najwiecej ofert z cena przed obnizka.
2. Gdy zaden nie zadzialal: JSON-LD (Product, takze w @graph / ItemList)
   albo bloki produktowe Shopware (product-name / product--title).
Zadnych zgadywanych cen: jesli nie ma ceny w karcie, oferta nie powstaje.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import time
from urllib.parse import unquote, urljoin, urlsplit

from ..http import fetch, is_blocked
from ..models import Offer
from . import cards
from .cards import make_offer, num as _num, omnibus_from_text

JSONLD_RE = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
# Kotwica produktu: klasa product-name (Shopware 6) albo product--title (Shopware 5).
ANCHOR_A_RE = re.compile(
    r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*(?:product-name|product--title)[^"]*"[^>]*>\s*([^<]{3,150})',
    re.I)
ANCHOR_B_RE = re.compile(
    r'<a[^>]*class="[^"]*(?:product-name|product--title)[^"]*"[^>]*href="([^"]+)"[^>]*>\s*([^<]{3,150})',
    re.I)
# Liczba dziesietna bez wymaganej waluty obok: w Shopware cena wyglada jak
# "39. 99 * statt 1 130,00 €" - waluta jest dopiero przy starej cenie.
PRICE_NUM_RE = re.compile(r"\d{1,3}(?:\.\d{3})*[.,]\d{2}")
BRAND_SPAN_RE = re.compile(r'product-manufacturer-text[^>]*>\s*([^<]{2,40})<', re.I)
CUR_RATE_HINT = {"€": "EUR", "EUR": "EUR", "zł": "PLN", "PLN": "PLN", "£": "GBP", "GBP": "GBP",
                 "kr": None, "DKK": "DKK", "SEK": "SEK", "NOK": "NOK"}
OUT_OF_STOCK = ("OutOfStock", "SoldOut", "Discontinued")


def _jsonld_products(data) -> list[dict]:
    """Obiekty Product z JSON-LD: pojedyncze, w liscie, w @graph i w ItemList."""
    out: list[dict] = []

    def walk(it, depth=0):
        if depth > 6:
            return
        if isinstance(it, list):
            for x in it:
                walk(x, depth + 1)
            return
        if not isinstance(it, dict):
            return
        types = it.get("@type")
        types = types if isinstance(types, list) else [types]
        if "Product" in types:
            out.append(it)
            return
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            if it.get(key):
                walk(it[key], depth + 1)

    walk(data)
    return out


def _parse_jsonld(body: str, store: dict, fx: dict, base_url: str | None = None) -> list[Offer]:
    base_url = base_url or store.get("url") or ""
    offers: list[Offer] = []
    for m in JSONLD_RE.finditer(body or ""):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        for it in _jsonld_products(data):
            off = it.get("offers") or {}
            if isinstance(off, list):
                off = off[0] if off else {}
            if not isinstance(off, dict):
                continue
            if any(s in str(off.get("availability") or "") for s in OUT_OF_STOCK):
                continue
            price = _num(off.get("price") if off.get("price") not in (None, "") else off.get("lowPrice"))
            orig = 0.0
            specs = off.get("priceSpecification")
            for sp in specs if isinstance(specs, list) else [specs]:
                if isinstance(sp, dict) and re.search(r"Strikethrough|ListPrice|SRP",
                                                      str(sp.get("priceType") or "")):
                    orig = _num(sp.get("price"))
            b = it.get("brand")
            vendor = b.get("name", "") if isinstance(b, dict) else (b if isinstance(b, str) else "")
            img = it.get("image") or ""
            if isinstance(img, list):
                img = img[0] if img else ""
            if isinstance(img, dict):
                img = img.get("url") or img.get("contentUrl") or ""
            o = make_offer(store, fx, base_url, title=htmlmod.unescape(str(it.get("name") or "")),
                           href=str(off.get("url") or it.get("url") or ""), price=price, orig=orig,
                           vendor=str(vendor or ""), image=str(img or ""),
                           currency=str(off.get("priceCurrency") or store.get("currency") or "PLN"))
            if o:
                offers.append(o)
    return offers


def _parse_blocks(body: str, store: dict, fx: dict, base_url: str | None = None) -> list[Offer]:
    base_url = base_url or store.get("url") or ""
    # Kotwice w obu kolejnosciach atrybutow (href przed class i odwrotnie).
    raw_matches = []
    for rx in (ANCHOR_A_RE, ANCHOR_B_RE):
        for m in rx.finditer(body or ""):
            raw_matches.append((m.start(), m.group(1), m.group(2)))
    raw_matches.sort(key=lambda t: t[0])
    seen_urls: set[str] = set()
    matches = []
    for start, href, title in raw_matches:
        if href in seen_urls:
            continue
        seen_urls.add(href)
        matches.append((start, href, title))
    offers: list[Offer] = []
    for i, (start, href, title_raw) in enumerate(matches):
        end = matches[i + 1][0] if i + 1 < len(matches) else start + 3000
        chunk = body[start:min(end, start + 3000)]
        bm = BRAND_SPAN_RE.search(chunk)
        # Ceny sa rozbite tagami (14,<span>99</span>) - najpierw wyczysc tagi.
        clean = htmlmod.unescape(re.sub(r"<[^>]+>", " ", chunk))
        clean = re.sub(r"\s+", " ", clean)
        clean = re.sub(r"([.,])\s+(\d{2})(?!\d)", r"\1\2", clean)
        nums = PRICE_NUM_RE.findall(clean)
        if not nums:
            continue
        price = _num(nums[0])
        cur = store.get("currency", "PLN")
        m_cur = re.search(r"(€|EUR|zł|PLN|£|GBP|DKK|SEK|NOK)", clean)
        if m_cur and CUR_RATE_HINT.get(m_cur.group(1)):
            cur = CUR_RATE_HINT[m_cur.group(1)]
        orig = None
        for raw in nums[1:]:
            v = _num(raw)
            if v > price:
                orig = v
                break
        o = make_offer(store, fx, base_url, title=title_raw, href=href, price=price, orig=orig,
                       omnibus=omnibus_from_text(chunk), vendor=bm.group(1) if bm else "", currency=cur)
        if o:
            offers.append(o)
    return offers


def _parse_magento(body: str, store: dict, fx: dict, base_url: str | None = None) -> list[Offer]:
    """Zgodnosc wsteczna - Magento jest teraz w cards.parse_magento."""
    return cards.parse_magento(body, store, fx, base_url or store.get("url") or "")


def _score(offers: list[Offer]) -> tuple[int, int]:
    return sum(1 for o in offers if o.original_price_pln), len(offers)


_SW_PHOTO_LINK_RE = re.compile(r'<a\b[^>]*\bclass="[^"]*\bproduct-image-link\b[^"]*"[^>]*>\s*<img\b[^>]*>', re.I)


def _shopware_photos(body, host):
    """Zdjęcie z tego samego linku, który prowadzi do produktu (Shopware 6, np. PickSport)."""
    from urllib.parse import urlsplit
    result = {}
    for m in _SW_PHOTO_LINK_RE.finditer(body or ''):
        link, _, img = m.group(0).partition('<img')
        href = re.search(r'\bhref="([^"]+)"', link, re.I)
        small = re.search(r'(https://[^\s",]+)\s+400w', img)
        full = re.search(r'\bdata-src="(https://[^"]+)"', img) or re.search(r'\ssrc="(https://[^"]+)"', img)
        photo = small or full
        if not href or not photo:
            continue
        photo_url = htmlmod.unescape(photo.group(1))
        if urlsplit(photo_url).hostname != host:
            continue
        result.setdefault(urlsplit(htmlmod.unescape(href.group(1))).path, photo_url)
    return result


def listing_photos(body,host):
    """Łącz zdjęcie z dokładnym adresem karty. Nie korzystaj z kolejności kafelków."""
    from urllib.parse import unquote
    if host not in ('sklep.sizeer.com','jdsports.pl'):
        return _shopware_photos(body,host)
    decoded=unquote(body)
    result={}
    for m in re.finditer(r'\{"id":(\d+),"name":"[^{}]{0,520}?"product_parent_id":\d+,[^{}]{0,370}?"link":"(/[^"]+)","gallery":\["([^"]+)"',decoded):
        ident,link,img=m.groups()
        if host=='sklep.sizeer.com' and re.fullmatch(r'images/[\w/-]+\.(?:jpg|jpeg|png|webp)',img):
            result[link]=f'https://{host}/api/images/offer-{ident}/seo/gallery_455_455/thumbnails/{img}'
        elif host=='jdsports.pl' and img.startswith('https://i1.adis.ws/i/jpl/'):
            result[link]=img
    return result


def parse_page(body: str, store: dict, fx: dict, page_url: str | None = None) -> list[Offer]:
    """Najpierw parsery platform; wygrywa ten z najwieksza liczba ofert
    z cena przed obnizka (potem z najwieksza liczba ofert). Gdy zaden nic
    nie dal - JSON-LD, potem bloki Shopware."""
    body = body or ""
    base = page_url or store.get("url") or ""
    if store.get("id") in ("v7_queens", "v7_shinzo", "v7_einhalb43"):
        return cards.parse_eu_sale(body, store, fx, base)
    best: list[Offer] = []
    for parser, detect in cards.PARSERS:
        if not detect.search(body):
            continue
        offers = parser(body, store, fx, base)
        if _score(offers) > _score(best):
            best = offers
    if best:
        return best
    for parser in (_parse_jsonld, _parse_blocks):
        offers = parser(body, store, fx, base)
        if _score(offers) > _score(best):
            best = offers
    return best


NEXT_RE_A = re.compile(r'<link[^>]*rel="next"[^>]*href="([^"]+)"', re.I)
NEXT_RE_B = re.compile(r'<link[^>]*href="([^"]+)"[^>]*rel="next"', re.I)
NEXT_RE_C = re.compile(r'<a[^>]*rel="next"[^>]*href="([^"]+)"', re.I)
NEXT_RE_D = re.compile(r'<a[^>]*href="([^"]+)"[^>]*rel="next"', re.I)
# Przycisk "Nastepna" z klasa next (Magento: class="action next", Shopware: pagination-next).
NEXT_RE_E = re.compile(r'<a[^>]*class="[^"]*\b(?:action next|pagination-next|next-page|page-next)\b[^"]*"[^>]*href="([^"]+)"', re.I)
NEXT_RE_F = re.compile(r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*\b(?:action next|pagination-next|next-page|page-next)\b[^"]*"', re.I)
NEXT_RE_G = re.compile(r'<li[^>]*Pagination_arrow[^>]*>\s*<a[^>]*href="([^"]+)"', re.I)


def next_page_url(body: str, current: str) -> str | None:
    """Adres nastepnej strony: rel="next" (standard SEO), potem przycisk
    "Nastepna" z klasa next. Bez zgadywania parametrow typu ?page=2."""
    for rx in (NEXT_RE_A, NEXT_RE_B, NEXT_RE_C, NEXT_RE_D, NEXT_RE_E, NEXT_RE_F, NEXT_RE_G):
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
        t_req = time.monotonic()
        status, body = fetch(url)
        elapsed = time.monotonic() - t_req
        if is_blocked(status):
            return offers, str(status)
        if status != 200 or not body:
            if page > 1 and offers:
                break  # pierwsze strony sa - dalsza strona to nie awaria sklepu
            return offers, f"HTTP {status} (strona {page})"
        page_offers = parse_page(body, store, fx, page_url=url)
        if page_offers:
            from urllib.parse import urlsplit
            photos=listing_photos(body,urlsplit(url).hostname)
            for product in page_offers:
                if not product.image and photos:
                    product.image=photos.get(urlsplit(product.url).path,'')
        if not page_offers:
            break
        offers.extend(page_offers)
        url = next_page_url(body, url)
        if url:
            wait = max(0.12, 0.55 - elapsed)
            time.sleep(wait)
    return offers, None


_SELECT_RE = re.compile(r'<select\b([^>]*)>(.*?)</select>', re.I | re.S)
_NON_SIZE_SELECT_RE = re.compile(
    r'quantity|menge|anzahl|ilosc|\b(?:qty|count|sort|order|currency|country|lang|language|page|limit|per_page|shipping|delivery)\b',
    re.I,
)
_OPT_RE = re.compile(r'<option\b([^>]*)>(.*?)</option>', re.I | re.S)
_RADIO_INPUT_RE = re.compile(r'<input\b[^>]*\btype=["\']radio["\'][^>]*>', re.I)
_RADIO_SIZE_ATTR_RE = re.compile(
    r'\b(?:title|data-size|data-variant-size|data-user-value|aria-label)=["\']([^"\']{1,32})["\']',
    re.I,
)
_DATA_SIZE_RE = re.compile(
    r'data-(?:size|variant-size|option-value)=["\']([^"\']{1,24})["\']', re.I
)
_CLASS_SIZE_TAG_RE = re.compile(
    r'<(?:button|label|span|div|li|a)\b([^>]*\bclass="[^"]*(?:sizeoption|__size|\bsize(?:s|[-_][a-z]+)?)[^"]*"[^>]*)>\s*([^<]{1,18}?)\s*</',
    re.I,
)
_MAGENTO_SIZE_OPT_RE = re.compile(
    r'\{"id":"[^"]+","label":"([^"]{1,16})","products":\[[^\]]*\][^}]*"isInStock":(true|false)\}',
    re.I,
)
_UNAVAIL_RE = re.compile(
    r'disabled|niedost|brak|wyprzed|ausverkauft|vergriffen|sold\s*out|out\s*of\s*stock|outofstock|unavailable|inactive|is--empty'
    r'|\bnicht\s+(?:mehr\s+)?(?:verf|lieferbar|vorr|auf\s+lager)|\bnot\s+available|\buitverkocht|\bniet\s+(?:beschikbaar|leverbaar|op\s+voorraad)'
    r'|\b(?:indisponible|non\s+disponibile|esaurit[oa]|agotad[oa]|udsolgt|utsolgt|slutsåld|vyprodáno|nedostupn)',
    re.I,
)
_PLACEHOLDER_SIZE_RE = re.compile(
    r'wybierz|select|choose|bitte|rozmiar|size|gr[oö][sß]e|opcj', re.I
)
_VALID_SIZE_RE = re.compile(
    r'^(?:(?:EU|UK|US)\s*)?(?:3[4-9]|4\d|50)(?:[.,]5|\s*[12]/3)?$'
    r'|^(?:(?:UK|US)\s*)(?:[3-9]|1[0-4])(?:[.,]5)?$'
    r'|^(?:3?X{0,3}[SML]|2XS|2XL|3XL|XXS/XS|XS/S|S/M|M/L|L/XL|XL/XXL)$'
    r'|^W?(?:2[4-9]|3[0-9]|4[0-8])(?:/L?(?:2[8-9]|3[0-6]))?$',
    re.I,
)
_JSON_SKU_RE = re.compile(r'"(?:sku|mpn)"\s*:\s*"([^"]{4,30})"', re.I)
_OOS_JSONLD_RE = re.compile(r'"availability"\s*:\s*"[^"]*(?:OutOfStock|SoldOut)"', re.I)
_INSTOCK_JSONLD_RE = re.compile(r'"availability"\s*:\s*"[^"]*(?:InStock|LimitedAvailability|OnlineOnly|PreOrder)"', re.I)


def _is_quantity_sequence(vals: list[str]) -> bool:
    """Wykrywa listy ilosci sztuk (np. 1..15, 1..50) w <select>, ale NIE odrzuca pasow jeansow (26..36)."""
    if not vals:
        return False
    if all(v.isdigit() and int(v) <= 20 for v in vals):
        return True
    nums = [int(v) for v in vals if v.isdigit()]
    if len(nums) >= 5 and len(nums) == len(vals):
        # Ciagi ilosci zaczynaja sie od niskich liczb (<=10); rozmiary spodni zaczynaja sie od 24+.
        if min(nums) <= 10 and (max(nums) - min(nums) + 1) <= len(set(nums)) + 2:
            return True
    return False


def _accept_size_token(tok: str, category: str = "") -> bool:
    if not _VALID_SIZE_RE.match(tok):
        return False
    if category == "footwear" and tok.isdigit() and int(tok) < 34:
        return False
    return True


def _extract_radio_sizes(body: str, category: str = "") -> tuple[list[str], int]:
    """Wyciaga dostepne rozmiary z wariantow <input type="radio"> (np. Shopware 5 / SportSpar).
    Zwraca (lista_dostepnych_rozmiarow, liczba_wszystkich_opcji_rozmiarowych)."""
    all_toks: list[str] = []
    avail_toks: list[str] = []
    for tag in _RADIO_INPUT_RE.findall(body or ""):
        m = _RADIO_SIZE_ATTR_RE.search(tag)
        if not m:
            continue
        txt = re.sub(r"\s+", " ", htmlmod.unescape(m.group(1))).strip()
        if not txt or len(txt) > 32 or _PLACEHOLDER_SIZE_RE.search(txt):
            continue
        tok = txt.split("(", 1)[0].split(" - ", 1)[0].strip()
        if not _accept_size_token(tok, category):
            continue
        all_toks.append(tok)
        if not (_UNAVAIL_RE.search(tag) or _UNAVAIL_RE.search(txt)):
            avail_toks.append(tok)
    if not all_toks or _is_quantity_sequence(all_toks):
        return [], 0
    return list(dict.fromkeys(avail_toks)), len(all_toks)


_MIG_VARIANT_RE = re.compile(r'"label":"([^"]{1,16})","offer":(?=\{)')
_SIZE_ITEM_RE = re.compile(r'class="size-item([^"]*)"\s*>\s*<span[^>]*?data-size-name="([^"]*)"', re.I)
_EG_SIZE_RE = re.compile(r'<li\b[^>]*\bdata-eg-attrname="([^"]+)"[^>]*\bdata-eg-issalable="(true|false)"', re.I)


def _json_after(body: str, pattern: str):
    m = re.search(pattern, body)
    if not m:
        return None
    try:
        return json.JSONDecoder().raw_decode(body, m.end())[0]
    except ValueError:
        return None


def _stock_rows(body: str, url: str) -> list[tuple[str, bool]]:
    """Pary (rozmiar, czy jest w magazynie) z danych, ktore sklep podaje wprost dla tego produktu."""
    if urlsplit(url).hostname in ("skstore.eu", "warsawsneakerstore.com"):
        group = re.search(r'<ul class="size__list">(.*?)</ul>', body, re.S)
        if group:
            inputs = [t for t in re.findall(r'<input\b[^>]+>', group[1]) if cards.attr(t, "name") == "size"]
            if inputs and all(cards.attr(t, "data-disabled") or cards.attr(t, "data-availability") for t in inputs):
                return [(cards.attr(t, "value"), cards.attr(t, "data-disabled") != "true"
                         and _num(cards.attr(t, "data-availability")) > 0) for t in inputs]
    # Eastend (PrestaShop): kombinacje z inStock, nazwy rozmiarow w <select>
    if "eastendProductPage" in body:
        data = _json_after(body, r"eastendProductPage\s*=\s*(?=\{)") or {}
        kinds = [k for k, v in (data.get("groupKinds") or {}).items() if v == "size"]
        rows = []
        for kind in kinds:
            sel = re.search(r'<select\b[^>]*data-product-attribute="' + re.escape(kind) + r'"[^>]*>(.*?)</select>', body, re.S)
            names = {}
            for attrs, inner in _OPT_RE.findall(sel.group(1) if sel else ""):
                val = re.search(r'value="(\d+)"', attrs)
                if val:
                    names[int(val.group(1))] = " ".join(htmlmod.unescape(inner).split())
            for combo in data.get("combinations") or []:
                name = names.get((combo.get("attributes") or {}).get(kind))
                if name:
                    rows.append((name, combo.get("inStock") is True))
        return rows
    # Sizeer, JD Sports (MIG): warianty z add_to_cart; strona wymienia tez inne kolory, wiec liczy sie tylko adres tego produktu
    if "add_to_cart" in body:
        slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        text = unquote(body)
        rows = []
        for m in _MIG_VARIANT_RE.finditer(text):
            try:
                offer, _ = json.JSONDecoder().raw_decode(text, m.end())
            except ValueError:
                continue
            if slug and str(offer.get("link") or "").rstrip("/").rsplit("/", 1)[-1] == slug:
                rows.append((m.group(1), offer.get("add_to_cart") is True))
        if rows:
            return rows
    # 50style, ButySportowe: kafelki, wyprzedane maja klase size-unavailable
    if "data-size-name" in body:
        start = max(body.find("is-euSizes"), 0)
        end = body.find("size-tab is-", start + 12) if start else -1
        rows = [(htmlmod.unescape(name).strip(), "unavailable" not in cls.lower())
                for cls, name in _SIZE_ITEM_RE.findall(body[start:end if end > 0 else len(body)])]
        if rows:
            return rows
    # R-GOL: warianty z liczba sztuk
    if "data.variants" in body:
        rows = []
        for var in _json_after(body, r"data\.variants\s*=\s*(?=\[)") or []:
            left = var.get("remaining_amount", var.get("stock"))
            attrs = var.get("attributes")
            if left is None or not isinstance(attrs, dict):
                continue
            for a in attrs.values():
                if a.get("attribute_name") == "Rozmiar" or a.get("attribute_behaviour") == "Rozmiar":
                    rows.append((str(a.get("value") or "").strip(), float(left) > 0 and not var.get("deleted")))
        return rows
    # Outlet46: lista rozmiarow tego produktu; "availsize" na tej stronie opisuje polecane rzeczy
    return [(htmlmod.unescape(name).strip(), state.lower() == "true") for name, state in _EG_SIZE_RE.findall(body)]


def page_stock(body: str, url: str = "", category: str = "") -> list[str] | None:
    """Rozmiary, ktore naprawde sa w magazynie. None = strona nie podaje stanu, [] = wyprzedane."""
    try:
        rows = _stock_rows(body or "", url)
    except (AttributeError, TypeError, ValueError):
        return None
    known = [(name.split("(", 1)[0].strip(), ok) for name, ok in rows]
    known = [(name, ok) for name, ok in known if name]
    if not any(_accept_size_token(name, category) for name, _ in known):
        return None
    there = list(dict.fromkeys(name for name, ok in known if ok))
    sizes = [name for name in there if _accept_size_token(name, category)]
    return sizes if sizes or not there else None


def is_out_of_stock(body: str, category: str = "", url: str = "") -> bool:
    """Czy podstrona produktu wyraznie informuje o braku wszystkich rozmiarow (wyprzedane)."""
    body = body or ""
    stock = page_stock(body, url, category)
    if stock is not None:
        return not stock
    if _OOS_JSONLD_RE.search(body) and not _INSTOCK_JSONLD_RE.search(body):
        return True
    for sel_attrs, sel_inner in _SELECT_RE.findall(body):
        if _NON_SIZE_SELECT_RE.search(sel_attrs):
            continue
        raw_opts = _OPT_RE.findall(sel_inner)
        total_size_opts, avail_size_opts = 0, 0
        raw_toks: list[str] = []
        for attrs, inner in raw_opts:
            txt = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
            if not txt or len(txt) > 32 or _PLACEHOLDER_SIZE_RE.search(txt):
                continue
            tok = txt.split("(", 1)[0].split(" - ", 1)[0].strip()
            if not _accept_size_token(tok, category):
                continue
            raw_toks.append(tok)
            total_size_opts += 1
            if not (_UNAVAIL_RE.search(attrs) or _UNAVAIL_RE.search(txt)):
                avail_size_opts += 1
        if total_size_opts >= 2 and avail_size_opts == 0 and not _is_quantity_sequence(raw_toks):
            return True
    radio_avail, radio_total = _extract_radio_sizes(body, category)
    if radio_total >= 2 and not radio_avail:
        return True
    mag_opts = _MAGENTO_SIZE_OPT_RE.findall(body)
    if len(mag_opts) >= 2 and not any(st.lower() == "true" for _, st in mag_opts):
        return True
    return False


def _extract_embedded_platform_sizes(body: str, category: str = "") -> list[str]:
    """Wyciaga dostepne rozmiary dla Magento 2 (Sportano/Martes/8a), MIG/Nuxt (Sizeer/JD Sports)
    oraz kafelkow rozmiarow z klasa size (50style/Pepegi/Limango)."""
    # A. Magento 2 (Sportano): jawna flaga isInStock per rozmiar
    mag_opts = _MAGENTO_SIZE_OPT_RE.findall(body or "")
    if mag_opts:
        avail = []
        for lbl, st in mag_opts:
            if st.lower() != "true":
                continue
            tok = lbl.split("(", 1)[0].strip()
            if _accept_size_token(tok, category):
                avail.append(tok)
        if avail and not _is_quantity_sequence(avail):
            return list(dict.fromkeys(avail))
    # A2. Standardowe Magento 2 jsonConfig (SklepMartes, 8a): options z niepusta lista products
    m_jc = re.search(r'"code"\s*:\s*"(?:size|rozmiar|size_clothes|size_shoes)"[^\{\[]{0,180}"options"\s*:\s*\[', body or "", re.I)
    if m_jc:
        try:
            arr, _ = json.JSONDecoder().raw_decode((body or "")[m_jc.end() - 1 :])
        except ValueError:
            arr = []
        avail = []
        for opt in arr if isinstance(arr, list) else []:
            if not isinstance(opt, dict) or not opt.get("products"):
                continue
            tok = str(opt.get("label") or "").split("(", 1)[0].strip()
            if _accept_size_token(tok, category):
                avail.append(tok)
        if avail and not _is_quantity_sequence(avail):
            return list(dict.fromkeys(avail))
    # B. MIG/Nuxt URL-encoded JSON bez stanu wariantow: size_eu -> values (stringi lub obiekty z name).
    #    Gdy strona ma add_to_cart, pierwszy blok size_eu opisuje tylko jeden wariant, wiec go nie czytamy.
    idx = -1 if "add_to_cart" in (body or "") else (body or "").find("size_eu%22")
    if idx != -1:
        frag = unquote(body[idx : idx + 12000])
        m_vals = re.search(r'"values"\s*:\s*\[', frag)
        if m_vals:
            try:
                arr, _ = json.JSONDecoder().raw_decode(frag[m_vals.end() - 1 :])
            except ValueError:
                arr = []
            vals = []
            for entry in arr if isinstance(arr, list) else []:
                if isinstance(entry, str):
                    tok = entry.strip()
                elif isinstance(entry, dict):
                    if entry.get("is_available") is False or entry.get("available") is False or entry.get("quantity") == 0:
                        continue
                    tok = str(entry.get("name") or "").strip()
                else:
                    continue
                if _accept_size_token(tok, category):
                    vals.append(tok)
            if vals and not _is_quantity_sequence(vals):
                return list(dict.fromkeys(vals))
    # C. Kafelki rozmiarow z klasa size (50style, Pepegi, Limango)
    cls_vals = []
    for attrs, inner in _CLASS_SIZE_TAG_RE.findall(body or ""):
        if _UNAVAIL_RE.search(attrs):
            continue
        tok = re.sub(r"\s+", " ", htmlmod.unescape(inner)).strip()
        if _accept_size_token(tok, category):
            cls_vals.append(tok)
    if cls_vals and not _is_quantity_sequence(cls_vals):
        return list(dict.fromkeys(cls_vals))
    return []


def parse_product_page_details(body: str, title: str = "", url: str = "", category: str = "") -> tuple[list[str], str, float | None]:
    """Wyciaga z podstrony produktu HTML: (dostepne_rozmiary, kod_sku, cena_omnibus)."""
    from ..core.vinted import extract_style_code
    body = body or ""
    sizes: list[str] = []
    # 0. Sklep podaje stan kazdego rozmiaru: to jedyna pewna odpowiedz, takze gdy wszystko wyprzedane.
    stock = page_stock(body, url, category)
    # 1. <select>/<option> (np. PickSport, Shopware, IdoSell) - pomijamy listy ilosci (qty/menge 1..50) i niedostepne.
    selects = _SELECT_RE.findall(body) if stock is None else []
    if stock is not None:
        sizes = stock
    elif selects:
        for sel_attrs, sel_inner in selects:
            if _NON_SIZE_SELECT_RE.search(sel_attrs):
                continue
            opt_vals: list[str] = []
            for attrs, inner in _OPT_RE.findall(sel_inner):
                txt = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
                if not txt or len(txt) > 32 or _PLACEHOLDER_SIZE_RE.search(txt):
                    continue
                if _UNAVAIL_RE.search(attrs) or _UNAVAIL_RE.search(txt):
                    continue
                tok = txt.split("(", 1)[0].split(" - ", 1)[0].strip()
                if _accept_size_token(tok, category):
                    opt_vals.append(tok)
            if opt_vals and not _is_quantity_sequence(opt_vals):
                sizes = list(dict.fromkeys(opt_vals))
                break
    else:
        opt_vals = []
        for attrs, inner in _OPT_RE.findall(body):
            txt = re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
            if not txt or len(txt) > 32 or _PLACEHOLDER_SIZE_RE.search(txt):
                continue
            if _UNAVAIL_RE.search(attrs) or _UNAVAIL_RE.search(txt):
                continue
            tok = txt.split("(", 1)[0].split(" - ", 1)[0].strip()
            if _accept_size_token(tok, category):
                opt_vals.append(tok)
        if opt_vals and not _is_quantity_sequence(opt_vals):
            sizes = list(dict.fromkeys(opt_vals))

    # 2. Warianty <input type="radio"> (np. SportSpar / Shopware 5: option--input + is--disabled)
    if not sizes and stock is None:
        radio_vals, _ = _extract_radio_sizes(body, category)
        if radio_vals:
            sizes = radio_vals

    # 2b. Platformy Magento 2 (Sportano), MIG/Nuxt (Sizeer/JD) i kafelki klasowe (50style/Pepegi/Limango)
    if not sizes and stock is None:
        sizes = _extract_embedded_platform_sizes(body, category)

    # 3. Atrybuty data-size (np. polskie sklepy z kafelkami rozmiarow)
    if not sizes and stock is None:
        btn_vals = []
        for val in _DATA_SIZE_RE.findall(body):
            tok = val.strip()
            if _accept_size_token(tok, category):
                btn_vals.append(tok)
        if btn_vals and not _is_quantity_sequence(btn_vals):
            sizes = list(dict.fromkeys(btn_vals))

    # 3. Kod producenta (SKU/MPN) z JSON-LD / kodu strony / URL / tytulu
    sku = ""
    for m in _JSON_SKU_RE.finditer(body):
        cand = extract_style_code(m.group(1))
        if cand:
            sku = cand
            break
    if not sku:
        sku = extract_style_code("", title, url)

    omni = omnibus_from_text(body)
    return sizes[:20], sku, omni


_CODE_SPOT_RE = re.compile(
    r'<title[^>]*>(.{4,400}?)</title>'
    r'|<h1[^>]*>(.{4,600}?)</h1>'
    r'|"productID"\s*:\s*"(?:mpn:|sku:)?([^"]{4,40})"'
    r'|itemprop=["\'](?:sku|mpn|productID)["\'][^>]{0,40}content=["\']([^"\']{4,40})["\']',
    re.I | re.S,
)


def page_code(body: str, brand: str) -> str:
    """Kod producenta z miejsc, które opisują tylko ten produkt: tytuł strony, nagłówek i dane sklepu.

    Kody z reszty strony (polecane rzeczy, zdjęcia innych kolorów) się nie liczą. Gdy sklep podaje sam model
    Nike bez koloru, bierzemy pełny kod tylko wtedy, gdy na stronie jest dokładnie jeden taki.
    """
    from ..value7 import codes
    if brand in ('Carhartt WIP', 'Dickies'):
        variants = set()
        for raw in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', body or '', re.I | re.S):
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if not (isinstance(obj, dict) and obj.get('@type') == 'Product'):
                continue
            nm_low = str(obj.get('name') or '').lower()
            sku = str(obj.get('sku') or '').strip().upper()
            if brand == 'Carhartt WIP' and 'carhartt' in nm_low and re.fullmatch(r'I0\d{5}-[A-Z0-9]{4}', sku):
                variants.add(sku.replace('-', ''))
            elif brand == 'Dickies' and 'dickies' in nm_low:
                if re.fullmatch(r'DK0A[A-Z0-9]{4,8}', sku):
                    variants.add(sku)
                elif re.fullmatch(r'K0A[A-Z0-9]{4,8}', sku):
                    variants.add('D' + sku)
        if variants:
            return next(iter(variants)) if len(variants) == 1 else ''
    spots = []
    for m in _CODE_SPOT_RE.finditer(body or ""):
        spots.append(re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", next(g for g in m.groups() if g)))))
    text = " | ".join(spots[:12])
    found = codes(brand, text)
    if len(found) == 1:
        return next(iter(found))
    if not found and brand in ("Nike", "Jordan"):
        styles = set(re.findall(r"\(([A-Z]{2}\d{4}|\d{6})\)", text))
        if len(styles) == 1:
            full = set(re.findall(r"(?<![A-Za-z0-9])" + next(iter(styles)) + r"-\d{3}(?![A-Za-z0-9])", body))
            if len(full) == 1:
                return full.pop()
    return ""


def shop_code(body: str, brand: str, host: str) -> str:
    """Kod producenta ukryty w wewnętrznym numerze sklepu. Zwraca go tylko wtedy, gdy strona wskazuje dokładnie jeden."""
    from ..value7 import codes
    raw = set(re.findall(r'"sku"\s*:\s*"([^"]{5,60})"', body or ''))
    found = set()
    if host.endswith('otrium.pl'):          # 2005-AJW4751-1-L: numer dostawcy, litera A, kod, kolor, rozmiar
        cut = {m[1] for x in raw if (m := re.fullmatch(r'[A-Z0-9]{2,6}-A(.{5,16})-\d{1,3}-[^-]{1,8}', x.strip(), re.I))}
        for x in cut:
            found |= codes(brand, x)
    elif host.endswith('eastend.pl'):       # CW-24947-8902 to u producenta I024947-8902
        if brand == 'Carhartt WIP':
            found = {'I'+m[1].zfill(6)+m[2] for x in raw if (m := re.fullmatch(r'CW-(\d{4,6})-([A-Z0-9]{4})', x.strip()))}
        elif brand == 'Dickies':
            found = {'D'+x.strip() for x in raw if re.fullmatch(r'K0A[A-Z0-9]{4,8}', x.strip())}
    elif host.endswith('xwearfactory.pl'):  # „684719 30” zapisane ze spacją zamiast kreski
        for x in raw:
            if not re.fullmatch(r'\d{12,14}', x.strip()):
                found |= codes(brand, re.sub(r'\s+', '-', x.strip()))
    return found.pop() if len(found) == 1 else ''


def detail_price(body: str, offer: Offer) -> str:
    """Check a single product's own price. Never infer it from recommendations or a range."""
    products = []
    for raw in JSONLD_RE.findall(body):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == "Product":
            products.append(obj)
    prices = []
    if len(products) == 1:
        row = products[0].get("offers")
        if isinstance(row, list) and len(row) == 1:
            row = row[0]
        if isinstance(row, dict) and row.get("@type", "Offer") == "Offer":
            if str(row.get("availability")).endswith(OUT_OF_STOCK):
                return "sold"
            if row.get("priceCurrency") == offer.currency:
                prices.append(_num(row.get("price")))
    meta = {cards.attr(m, "property"):cards.attr(m, "content") for m in re.findall(r'<meta [^>]+>',body,re.I)}
    if meta.get("product:price:currency") == offer.currency:
        prices.append(_num(meta.get("product:price:amount")))
    prices = [p for p in prices if p and p > 0]
    expected = offer.price_pln if offer.currency == "PLN" else offer.raw_price
    if not expected or not prices:
        return "unknown"
    return "matched" if all(round(p,2) == round(expected,2) for p in prices) else "changed"


def enrich_product_page(offer: Offer, timeout: float = 12.0, *, recheck_price: bool = False) -> bool:
    """Dociaga rozmiary, kod SKU i Omnibus z podstrony produktu HTML (tylko dla finalistow)."""
    if not offer.url:
        return False
    status, body = fetch(offer.url, timeout=timeout, fresh_ttl=0 if recheck_price else 1800.0)
    offer.detail_status = str(status) if status in (401, 403, 429) else "unknown"
    if status != 200 or not body:
        return False
    if recheck_price or urlsplit(offer.url).hostname in ("eastend.pl","www.eastend.pl"):
        price_status = detail_price(body, offer)
        if price_status in ("changed","sold") or (recheck_price and price_status != "matched"):
            offer.detail_status = price_status
            offer.out_of_stock = price_status == "sold"
            return False
    sizes, sku, omni = parse_product_page_details(body, offer.title, offer.url, category=offer.category)
    changed = False
    stock = page_stock(body, offer.url, offer.category)
    if stock or sizes:
        offer.detail_status = "confirmed"
    if urlsplit(offer.url).hostname in ("skstore.eu", "warsawsneakerstore.com"):
        offer.detail_status = "unknown"
        for raw in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', body, re.S):
            try:
                product = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(product, dict) or product.get("@type") != "Product":
                continue
            price = product.get("offers") or {}
            if not isinstance(price, dict) or price.get("priceCurrency") != "PLN":
                continue
            if str(price.get("availability")).endswith("/OutOfStock"):
                offer.out_of_stock = True
            elif product.get("mpn") != offer.sku or _num(price.get("price")) != offer.price_pln:
                offer.detail_status = "changed"
            elif stock and str(price.get("availability")).endswith("/InStock"):
                offer.detail_status = "confirmed"
            break
    if stock is not None:      # strona produktu jest dokladniejsza niz lista sklepu
        changed = stock != offer.sizes
        offer.sizes, offer.out_of_stock = stock, not stock
    elif sizes:
        offer.sizes = sizes
        changed = True
    elif not sizes and not offer.sizes and is_out_of_stock(body, category=offer.category):
        offer.out_of_stock = True
        changed = True
    variant = page_code(body, offer.brand) or shop_code(body, offer.brand, (urlsplit(offer.url).hostname or '').lower())
    sku = variant or sku
    if sku and (not offer.sku or (variant and offer.brand in ('Puma', 'Carhartt WIP'))):
        if variant and offer.brand == 'Puma' and len(sku) == 8 and sku.isdigit():
            sku = sku[:6] + '-' + sku[6:]
        offer.sku = sku
        changed = True
    if omni and not offer.omnibus_pln:
        offer.omnibus_pln = omni
        changed = True
    if not offer.image:
        og = (
            re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', body, re.I)
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', body, re.I)
        )
        if og:
            img_u = og.group(1).strip()
            if img_u.startswith("//"):
                img_u = "https:" + img_u
            if img_u.startswith("http"):
                offer.image = img_u
                changed = True
    return changed

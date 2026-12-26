"""Karty produktow z listingow popularnych platform sklepowych.

Kazdy parser rozpoznaje szablon platformy po klasach w HTML (nie po nazwie
sklepu), wiec dziala dla wszystkich sklepow na tej platformie:
- IdoSell (miniramp, runcolors, bludshop, adrenaline, tuttu, sportgrand ...)
- Magento 2 (8a, skalnik, sklepmartes, desportivo ...)
- Shoper (ataf ...), PrestaShop (riccardo ...), plentymarkets (outlet46)
- szablony wlasne: Sportano, basketzone, selectshop, r-gol.
Zadnych zgadywanych cen: brak ceny w karcie = brak oferty. Cena "z kodem"
(Sportano, Shoper) jest pomijana - liczy sie cena bez kodu.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
from urllib.parse import urljoin

from ..core.matching import BRAND_ALIASES, brand_of, category_of, norm
from ..models import Offer

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
NUM_RE = re.compile(r"\d[\d\s.,']*")
# "Najnizsza cena z 30 dni przed obnizka: 258,00 zl" (tekst bez tagow).
OMNIBUS_TEXT_RE = re.compile(
    r"Najni(?:ż|z)sza cena.{0,110}?(\d{1,3}(?:[\s.]\d{3})*,\d{2})", re.I | re.S)


def text(raw: str) -> str:
    """HTML -> zwykly tekst w jednej linii."""
    return WS_RE.sub(" ", htmlmod.unescape(TAG_RE.sub(" ", raw or ""))).strip()


def num(raw) -> float:
    """'1 259,90 zl' -> 1259.9 ; '70.99' -> 70.99 ; '1.130,00 EUR' -> 1130.0 ;
    '3 329,99' -> 3329.99 ; '1,299.00' -> 1299.0. Brak liczby -> 0.0."""
    m = NUM_RE.search(htmlmod.unescape(str(raw or "")))
    if not m:
        return 0.0
    s = re.sub(r"[\s']", "", m.group(0)).rstrip(".,")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = head.replace(",", "") + ("." + tail if len(tail) != 3 else tail)
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3):
        s = s.replace(".", "")  # 1.130 = tysiac sto trzydziesci
    try:
        return float(s)
    except ValueError:
        return 0.0


def attr(tag: str, name: str) -> str:
    m = re.search(r'\s%s\s*=\s*"([^"]*)"' % re.escape(name), tag or "", re.I) or \
        re.search(r"\s%s\s*=\s*'([^']*)'" % re.escape(name), tag or "", re.I)
    return htmlmod.unescape(m.group(1)).strip() if m else ""


def cls(token: str) -> str:
    """Fragment regexu: atrybut class zawierajacy dany token klasy."""
    return r'class\s*=\s*"[^"]*(?<![\w-])%s(?![\w-])[^"]*"' % re.escape(token)


def _first(rx: re.Pattern, chunk: str, group: int = 1) -> str:
    m = rx.search(chunk)
    return m.group(group) if m else ""


def omnibus_from_text(chunk: str) -> float:
    m = OMNIBUS_TEXT_RE.search(text(chunk))
    return num(m.group(1)) if m else 0.0


def _rate(fx: dict, cur: str) -> float | None:
    if cur == "PLN":
        return fx.get("PLN", 1.0) or 1.0
    return fx.get(cur) or None


def _brand_in_title(brand: str, title: str) -> bool:
    t = norm(title)
    return any(f" {norm(a).strip()} " in t for a in BRAND_ALIASES.get(brand, [brand]))


def make_offer(store: dict, fx: dict, base_url: str, *, title: str, href: str, price: float,
               orig: float | None = None, omnibus: float | None = None, vendor: str = "",
               ptype: str = "", sizes: list[str] | None = None, image: str = "",
               currency: str | None = None, sku: str = "",
               promo_code: str = "", promo_price: float | None = None,
               promo_min_cart: float = 0.0) -> Offer | None:
    """Wspolne skladanie oferty dla wszystkich parserow HTML. Zwraca None,
    gdy brakuje ceny/linku, marka jest spoza whitelisty albo nie ma kursu."""
    title = text(title)
    vendor = text(vendor)
    if not title or not href or not price or price <= 0:
        return None
    brand = brand_of(title, vendor)
    if not brand:
        return None
    if vendor and not _brand_in_title(brand, title):
        title = f"{vendor} {title}"  # np. skalnik: marka tylko w polu producenta
    cur = (currency or store.get("currency") or "PLN").upper()
    rate = _rate(fx, cur)
    store_rate = _rate(fx, (store.get("currency") or "PLN").upper())
    if not rate or not store_rate:
        return None
    if not orig or orig <= price * 1.001:
        orig = None
    # Omnibus rowny cenie = sklep pokazuje biezaca cene zamiast ceny sprzed
    # obnizki (czesty blad wdrozenia) - wtedy nic nie mowi.
    if not omnibus or omnibus <= 0 or abs(omnibus - price) <= max(0.5, price * 0.01):
        omnibus = None
    ship = float(store.get("shipping_to_pl") or 0.0) * store_rate
    clean_sizes = []
    for s in sizes or []:
        s = text(s)
        s = re.sub(r"^(?:EU|EUR)\s*[:\s]\s*", "", s, flags=re.I)
        if s and s not in clean_sizes and len(s) <= 12:
            clean_sizes.append(s)
    p_code = text(promo_code)[:40] if promo_code else ""
    p_price_pln = None
    p_min_pln = 0.0
    if p_code and promo_price and 0 < promo_price < price * 0.995:
        p_price_pln = round(promo_price * rate, 2)
        p_min_pln = round(max(0.0, float(promo_min_cart or 0.0)) * rate, 2)
    else:
        p_code = ""
    return Offer(
        store_id=store["id"], store_name=store["name"], title=title, brand=brand,
        url=urljoin(base_url, htmlmod.unescape(href.strip())),
        price_pln=round(price * rate, 2),
        original_price_pln=round(orig * rate, 2) if orig else None,
        currency=cur, raw_price=round(price, 2), shipping_pln=round(ship, 2),
        image=urljoin(base_url, htmlmod.unescape(image.strip())) if image else "",
        sizes=clean_sizes[:30], category=category_of(title, ptype),
        sku=text(sku)[:60],
        omnibus_pln=round(omnibus * rate, 2) if omnibus else None,
        ptype=text(ptype)[:120],
        promo_code=p_code,
        promo_price_pln=p_price_pln,
        promo_min_cart_pln=p_min_pln,
    )


def split_cards(body: str, start_rx: re.Pattern, must_rx: re.Pattern, max_len: int = 20000) -> list[str]:
    """Tnie strone na karty od znacznika poczatku karty do nastepnego.
    Kawalek bez nazwy produktu (drugi znacznik w tej samej karcie) jest
    doklejany do poprzedniej karty."""
    starts = [m.start() for m in start_rx.finditer(body or "")]
    cards: list[str] = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else min(len(body), s + max_len)
        chunk = body[s:e]
        if must_rx.search(chunk):
            cards.append(chunk[:max_len])
        elif cards:
            cards[-1] = (cards[-1] + chunk)[:max_len]
    return cards


_CONDITIONAL_PRICE = re.compile(
    r'\b(?:rat[ayę]|ratach|miesięcznie|z kodem|po kodzie|z kuponem|po kuponie|z kartą|dla klubowiczów)\b'
    r'|/\s*(?:mies|msc|month)|(?:installment|instalment|coupon|promo-code|price--code|omnibus)', re.I)


def _unit_price(pattern, body):
    """Only unconditional prices. A coupon or a monthly instalment is not the price of one item."""
    for match in pattern.finditer(body):
        fragment = match.group(0)
        if _CONDITIONAL_PRICE.search(fragment) or _CONDITIONAL_PRICE.search(text(fragment)):
            continue
        value = num(text(match.group(1)))
        if value > 0:
            return value
    return 0.0


# --- IdoSell -----------------------------------------------------------------
IDO_START = re.compile(r'<(?:div|li|article)\b[^>]*\sdata-product_id="\d+"', re.I)
IDO_NAME = re.compile(r'(<a\b[^>]*%s[^>]*>)(.*?)</a>' % cls("product__name"), re.I | re.S)
IDO_PRICE = re.compile(
    r'<strong\b[^>]*class="price(?![^"]*--(?:points|convert))(?:\s[^"]*)?"[^>]*>(.*?)</strong>', re.I | re.S)
IDO_OLD = re.compile(r'<del\b(?![^>]*omnibus)[^>]*>(.*?)</del>', re.I | re.S)
IDO_OMNI = re.compile(r'<(?:del|span)\b[^>]*%s[^>]*>(.*?)</(?:del|span)>' % cls("omnibus_price__value"), re.I | re.S)
IDO_OMNI_RC = re.compile(r'rc-pline--omnibus.{0,400}?%s[^>]*>(.*?)</' % cls("rc-pline__value"), re.I | re.S)
IDO_BRAND = re.compile(r'%s[^>]*>(.*?)</(?:a|p|div|span)>' % r'class="[^"]*(?<![\w-])(?:firm_name|product__firm)(?![\w-])[^"]*"',
                       re.I | re.S)
IDO_SIZE = re.compile(r'<span\b[^>]*class="product__size"[^>]*>([^<]+)</span>', re.I)
IDO_IMG = re.compile(r'(?:data-src|src)="([^"]*/hpeciai/[^"]+)"', re.I)


def parse_idosell(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, IDO_START, IDO_NAME):
        nm = IDO_NAME.search(card)
        tag, inner = nm.group(1), nm.group(2)
        title = text(inner) or attr(tag, "title")
        rest = card[nm.end():]
        price = _unit_price(IDO_PRICE, rest)
        old = num(text(_first(IDO_OLD, rest)))
        omni = num(text(_first(IDO_OMNI, rest) or _first(IDO_OMNI_RC, rest))) or omnibus_from_text(rest)
        if not old and omni > price:
            old = omni  # sklep pokazuje tylko najnizsza cene z 30 dni (np. adrenaline)
        bm = IDO_BRAND.search(card)
        vendor = text(bm.group(1)) if bm else ""
        o = make_offer(store, fx, base_url, title=title, href=attr(tag, "href"), price=price,
                       orig=old, omnibus=omni, vendor=vendor, sizes=IDO_SIZE.findall(rest),
                       image=_first(IDO_IMG, card))
        if o:
            offers.append(o)
    return offers


# --- Sportano ----------------------------------------------------------------
SPT_START = re.compile(r'<div\b[^>]*\sdata-product="(?:&#x7B;|&#123;|\{)', re.I)
SPT_NAME = re.compile(r'(<a\b[^>]*%s[^>]*>)(.*?)</a>' % cls("product-card__name"), re.I | re.S)
SPT_IMG = re.compile(r'<img\b[^>]*%s[^>]*>' % cls("product-card__image"), re.I)
SPT_CUR = re.compile(r'class="c-price__current"[^>]*>([^<]+)<', re.I)
SPT_PROMO_VAL = re.compile(r'c-price__current--has-discount[^>]*>([^<]+)<', re.I)
SPT_PROMO_CODE = re.compile(r'(?:Dodatkowe\s*-(\d{1,2})%\s*)?z\s+kodem\s+([A-Z0-9_-]{3,24})', re.I)
SPT_OMNI = re.compile(r'%s[^>]*>([^<]+)<' % cls("c-price__omnibus"), re.I)


def parse_sportano(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, SPT_START, SPT_NAME):
        try:
            data = json.loads(attr(card[:card.find(">", card.find("data-product=")) + 1], "data-product"))
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict) or data.get("stockStatus") is False:
            continue
        a = data.get("attributes") or {}
        nm = SPT_NAME.search(card)
        final = num(_first(SPT_CUR, card)) or num(data.get("finalPrice"))
        orig = num(data.get("price"))
        promo_p = num(_first(SPT_PROMO_VAL, card))
        cm = SPT_PROMO_CODE.search(card)
        p_code = cm.group(2).upper() if cm else ""
        if (not promo_p or promo_p >= final) and cm and cm.group(1) and final > 0:
            promo_p = round(final * (1.0 - int(cm.group(1)) / 100.0), 2)
        if 0 < promo_p < final and not p_code:
            p_code = "KOD SPORTANO"
        cats = data.get("categories") or {}
        ptype = " / ".join(str(x) for x in (a.get("kat_1"), a.get("kat_2"), a.get("kat_3"),
                                            cats.get("default") if isinstance(cats, dict) else "") if x)
        o = make_offer(store, fx, base_url, title=a.get("name") or text(nm.group(2)),
                       href=attr(nm.group(1), "href"), price=final, orig=orig,
                       omnibus=num(_first(SPT_OMNI, card)), vendor=str(a.get("brand") or ""),
                       ptype=ptype, image=attr(_first(SPT_IMG, card, 0), "src"),
                       promo_code=p_code, promo_price=promo_p if (0 < promo_p < final) else None)
        if o:
            offers.append(o)
    return offers


# --- plentymarkets / Outlet46 --------------------------------------------------
O46_START = re.compile(r'<div\b[^>]*%s[^>]*\sdata-eg-item="' % cls("cat-item"), re.I)
O46_NAME = re.compile(r'(<a\b[^>]*%s[^>]*>)(.*?)</a>' % cls("cat-item-name"), re.I | re.S)
O46_LOGO = re.compile(r'<img\b[^>]*%s[^>]*>' % cls("cat-logo"), re.I)
O46_RRP = re.compile(r'%s[^>]*>([^<]+)<' % cls("cat-rrp-price"), re.I)
O46_PRICE = re.compile(r'<span\b[^>]*%s[^>]*>([^<]*\d[^<]*)</span>' % cls("outlet-green"), re.I)
O46_SIZE = re.compile(r'<span\b[^>]*class="availsize"[^>]*>([^<]+)</span>', re.I)
O46_IMG = re.compile(r'data-src="(https://cdn\d*\.outlet46\.de/[^"]+)"', re.I)


def parse_outlet46(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, O46_START, O46_NAME):
        nm = O46_NAME.search(card)
        price_raw = _first(O46_PRICE, card[nm.end():])
        cur = "EUR" if ("€" in price_raw or "EUR" in price_raw) else None
        o = make_offer(store, fx, base_url, title=text(nm.group(2)) or attr(nm.group(1), "title"),
                       href=attr(nm.group(1), "href"), price=num(price_raw),
                       orig=num(_first(O46_RRP, card)), vendor=attr(_first(O46_LOGO, card, 0), "title"),
                       sizes=O46_SIZE.findall(card), image=_first(O46_IMG, card), currency=cur)
        if o:
            offers.append(o)
    return offers


# --- Shoper ---------------------------------------------------------------------
SHOPER_START = re.compile(r'<div\b[^>]*\sdata-product-id="\d+"[^>]*\sdata-producer=', re.I)
SHOPER_NAME = re.compile(r'(<a\b[^>]*%s[^>]*>)(.*?)</a>' % cls("prodname"), re.I | re.S)
SHOPER_PRICE = re.compile(r'<div\b[^>]*class="price\b[^"]*"[^>]*>(.*?)</div>', re.I | re.S)
SHOPER_EM = re.compile(r'<em>([^<]*\d[^<]*)</em>', re.I)
SHOPER_DEL = re.compile(r'<del\b[^>]*>(.*?)</del>', re.I | re.S)
SHOPER_IMG = re.compile(r'<img\b[^>]*\sdata-src="([^"]+)"', re.I)


def parse_shoper(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, SHOPER_START, SHOPER_NAME):
        start_tag = card[:card.find(">") + 1]
        nm = SHOPER_NAME.search(card)
        pm = SHOPER_PRICE.search(card, nm.end())
        if not pm:
            continue
        price = num(text(_first(SHOPER_EM, pm.group(1))))
        o = make_offer(store, fx, base_url, title=text(nm.group(2)) or attr(nm.group(1), "title"),
                       href=attr(nm.group(1), "href"), price=price,
                       orig=num(text(_first(SHOPER_DEL, pm.group(1)))),
                       omnibus=omnibus_from_text(card[nm.end():]),
                       vendor=attr(start_tag, "data-producer"), ptype=attr(start_tag, "data-category"),
                       image=_first(SHOPER_IMG, card))
        if o:
            offers.append(o)
    return offers


# --- basketzone ------------------------------------------------------------------
BZ_START = re.compile(r'<div\b[^>]*class="product size-on-product"', re.I)
BZ_LINK = re.compile(r'<a\b[^>]*%s[^>]*>' % cls("link"), re.I)
BZ_NAME = re.compile(r'<div class="name">\s*<span>([^<]+)</span>', re.I)
BZ_KAT = re.compile(r'<div class="kat">\s*<span>([^<]+)</span>', re.I)
BZ_PRICES = re.compile(r'<div\b[^>]*class="prices\b[^"]*"[^>]*>(.*?)</div>', re.I | re.S)
BZ_EUR = re.compile(r'data-id="eur"\s+class="sizes-tab[^"]*"[^>]*>(.*?)</ul>', re.I | re.S)
BZ_A = re.compile(r'<a\b[^>]*>([^<]+)</a>', re.I)
IMG_SRC = re.compile(r'<img\b[^>]*\ssrc\s*=\s*"([^"]+)"', re.I)


def parse_basketzone(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, BZ_START, BZ_NAME):
        lm = BZ_LINK.search(card)
        pm = BZ_PRICES.search(card)
        if not lm or not pm:
            continue
        old = num(text(_first(SHOPER_DEL, pm.group(1))))
        price = num(text(SHOPER_DEL.sub(" ", pm.group(1))))
        sizes = BZ_A.findall(_first(BZ_EUR, card))
        o = make_offer(store, fx, base_url, title=_first(BZ_NAME, card), href=attr(lm.group(0), "href"),
                       price=price, orig=old, ptype=_first(BZ_KAT, card), sizes=sizes,
                       image=_first(IMG_SRC, card))
        if o:
            offers.append(o)
    return offers


# --- selectshop ---------------------------------------------------------------------
SEL_START = re.compile(r'<li\b[^>]*class="product"', re.I)
SEL_NAME = re.compile(r'<h2\b[^>]*>\s*(<a\b[^>]*>)(.*?)</a>', re.I | re.S)
SEL_PROMO = re.compile(r'<span class="price promotion">([^<]+)<', re.I)
SEL_PRICE = re.compile(r'<span class="price">([^<]+)<', re.I)
SEL_OLD = re.compile(r'<span class="price old">([^<]+)<', re.I)
SEL_SIZES = re.compile(r'<div class="product-sizes">([^<]*)</div>', re.I)


def parse_selectshop(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, SEL_START, SEL_NAME):
        nm = SEL_NAME.search(card)
        price = num(_first(SEL_PROMO, card) or _first(SEL_PRICE, card))
        o = make_offer(store, fx, base_url, title=text(nm.group(2)), href=attr(nm.group(1), "href"),
                       price=price, orig=num(_first(SEL_OLD, card)),
                       sizes=text(_first(SEL_SIZES, card)).split(), image=_first(IMG_SRC, card))
        if o:
            offers.append(o)
    return offers


# --- PrestaShop (klasyczny oraz BEM: Eastend, Sportsale, Sportpoint) --------------
PS_START = re.compile(r'<article\b[^>]*%s' % cls("product-miniature"), re.I)
PS_NAME = re.compile(
    r'<(h[1-6]|div|p|a)\b[^>]*class="[^"]*(?<![\w-])(?:product-title|product-miniature__title|product-name)(?![\w-])[^"]*"[^>]*>(.*?)</\1>',
    re.I | re.S,
)
PS_PRICE_CONTENT = re.compile(r'<span\b[^>]*class="price"[^>]*\scontent="([\d.]+)"[^>]*>[^<]*', re.I)
PS_PRICE = re.compile(
    r'<(?:span|div)\b[^>]*class="[^"]*(?<![\w-])(?:price|product-miniature__price)(?![\w-])[^"]*"[^>]*>([^<]*\d[^<]*)<',
    re.I,
)
PS_OLD = re.compile(
    r'<(?:span|div)\b[^>]*class="[^"]*(?<![\w-])(?:regular-price|product-miniature__regular-price)(?![\w-])[^"]*"[^>]*>([^<]*\d[^<]*)<',
    re.I,
)
PS_DISC_AMT = re.compile(r'discount-amount[^>]*>\s*-\s*([\d\s,.]+)\s*(?:zł|PLN)', re.I)
A_HREF = re.compile(r'<a\b[^>]*\shref\s*=\s*"([^"]+)"', re.I)
IMG_TAG = re.compile(r'<img\b[^>]*>', re.I)


def parse_prestashop(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, PS_START, PS_NAME):
        nm = PS_NAME.search(card)
        title = text(nm.group(2))
        img = _first(IMG_TAG, card, 0)
        alt = attr(img, "alt")
        if title.endswith(("...", "…")) and alt.startswith(title.rstrip(".… ")):
            title = alt  # PrestaShop skraca dlugie nazwy na listingu
        price = _unit_price(PS_PRICE_CONTENT, card) or _unit_price(PS_PRICE, card)
        old = num(_first(PS_OLD, card))
        if not old and price > 0:
            damt = num(_first(PS_DISC_AMT, card))
            if damt > 0:
                old = round(price + damt, 2)
        href = attr(nm.group(0), "href") or _first(A_HREF, nm.group(0)) or _first(A_HREF, card)
        o = make_offer(store, fx, base_url, title=title, href=href,
                       price=price, orig=old, omnibus=omnibus_from_text(card),
                       image=attr(img, "data-full-size-image-url") or attr(img, "src") or attr(img, "data-src"))
        if o:
            offers.append(o)
    return offers


# --- r-gol --------------------------------------------------------------------------
RGOL_START = re.compile(r'<a\b[^>]*%s' % cls("category-grid__item"), re.I)
RGOL_NAME = re.compile(r'%s[^>]*>([^<]+)<' % cls("product-item__product-name"), re.I)
RGOL_PRICE = re.compile(r'%s.*?%s[^>]*>([^<]+)<' % (cls("current-price"), cls("price-number")), re.I | re.S)
RGOL_OLD = re.compile(r'%s[^>]*>([^<]+)<' % cls("catalog-price__number"), re.I)


def parse_rgol(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, RGOL_START, RGOL_NAME):
        o = make_offer(store, fx, base_url, title=_first(RGOL_NAME, card),
                       href=attr(card[:card.find(">") + 1], "href"),
                       price=num(_first(RGOL_PRICE, card)), orig=num(_first(RGOL_OLD, card)),
                       omnibus=omnibus_from_text(card), image=_first(IMG_SRC, card))
        if o:
            offers.append(o)
    return offers


# --- Magento 2 (Luma / Hyva) ----------------------------------------------------------
MAG_START = re.compile(r'<(?:li|div|form|article)\b[^>]*class="\s*item product product-item', re.I)
MAG_LINK = re.compile(r'(<a\b[^>]*%s[^>]*>)(.*?)</a>' % cls("product-item-link"), re.I | re.S)
MAG_NAME = re.compile(r'<(strong|h[1-6]|div)\b[^>]*%s[^>]*>(.*?)</\1>' % cls("product-item-name"), re.I | re.S)
MAG_PRICE_TAG = re.compile(r'<[a-z]+\b[^>]*\sdata-price-amount="([\d.]+)"[^>]*>', re.I)
MAG_BRAND = re.compile(
    r'class="[^"]*(?<![\w-])(?:product-detail-manufacturer|product-manufacturer|product-brand)(?![\w-])[^"]*"[^>]*>(.*?)</(?:div|span|a|p)>',
    re.I | re.S)
MAG_OMNI_CROSSED = re.compile(r'omnibus-price final-price"[^>]*>\s*<span[^>]*>([^<]+)<', re.I)
MAG_SIZE = re.compile(r'<span\b[^>]*%s[^>]*>([^<]+)</span>' % cls("attribute-size"), re.I)
MAG_IMG = re.compile(r'<img\b[^>]*%s[^>]*>' % cls("product-image-photo"), re.I)


def parse_magento(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, MAG_START, re.compile(r"product-item-link|product-item-name", re.I)):
        lm = MAG_LINK.search(card)
        if lm and text(lm.group(2)):
            href, title, after = attr(lm.group(1), "href"), text(lm.group(2)), lm.end()
        else:
            nm = MAG_NAME.search(card)
            if not nm:
                continue
            href, title, after = _first(A_HREF, nm.group(0)), text(nm.group(2)), nm.end()
        price = orig = omni = 0.0
        for pm in MAG_PRICE_TAG.finditer(card):
            kind = attr(pm.group(0), "data-price-type")
            val = float(pm.group(1))
            if kind == "finalPrice" and not price:
                price = val
            elif kind == "oldPrice" and not orig:
                orig = val
            elif (kind == "omnibusPrice" or attr(pm.group(0), "id").startswith("omnibus-price")) and not omni:
                omni = val
        if not omni:
            omni = num(_first(MAG_OMNI_CROSSED, card)) or omnibus_from_text(card[after:])
        bm = MAG_BRAND.search(card)
        img = _first(MAG_IMG, card, 0)
        o = make_offer(store, fx, base_url, title=title, href=href, price=price, orig=orig, omnibus=omni,
                       vendor=text(bm.group(1)) if bm else "", sizes=MAG_SIZE.findall(card),
                       image=attr(img, "src") or attr(img, "data-src"))
        if o:
            offers.append(o)
    return offers




# --- Sizeer (Spark Vue SSR) ---------------------------------------------------
SIZ_TITLE = re.compile(r'(<a\b[^>]*class="title ui-link"[^>]*>)(.*?)</a>', re.I | re.S)
SIZ_GENDER = re.compile(r'<span\b[^>]*class="gender-category"[^>]*>.*?</span>', re.I | re.S)
SIZ_MAIN = re.compile(r'class="main-price\b[^"]*"[^>]*>(?:<span[^>]*>)?([^<]+)', re.I)
SIZ_OMNI_BLOCK = re.compile(r'<span\b[^>]*class="omnibus-price"[^>]*>(.*?)</span>\s*</span>', re.I | re.S)
SIZ_OLD = re.compile(r'class="old-price\b[^"]*"[^>]*>([^<]+)', re.I)
SIZ_ORIG_IMG = re.compile(r'data-original="([^"]+)"', re.I)


def parse_sizeer(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    matches = list(SIZ_TITLE.finditer(body or ""))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else min(len(body), m.end() + 2500)
        chunk = body[m.end():min(end, m.end() + 2500)]
        prev = body[max(0, m.start() - 1600):m.start()]
        tag, inner = m.group(1), SIZ_GENDER.sub(" ", m.group(2))
        href = attr(tag, "href")
        price = num(_first(SIZ_MAIN, chunk))
        omni_blk = _first(SIZ_OMNI_BLOCK, chunk, 0)
        omni = num(_first(SIZ_OLD, omni_blk)) if omni_blk else 0.0
        clean_chunk = SIZ_OMNI_BLOCK.sub(" ", chunk)
        old = num(_first(SIZ_OLD, clean_chunk))
        if not old and omni > price:
            old = omni
        ptype = "buty" if "-buty-" in href else (
            "odziez" if any(k in href for k in ("-bluzy-", "-kurtki-", "-spodnie-", "-koszulki-", "-t-shirt")) else ""
        )
        o = make_offer(store, fx, base_url, title=text(inner), href=href, price=price,
                       orig=old, omnibus=omni, ptype=ptype, image=_first(SIZ_ORIG_IMG, prev))
        if o:
            offers.append(o)
    return offers


# --- MIG Classic (50style) ----------------------------------------------------
MIG_START = re.compile(r'<a\b[^>]*class="item-photo-link"', re.I)
MIG_NAME = re.compile(r'(<a\b[^>]*class="item-name"[^>]*>)(.*?)</a>', re.I | re.S)
MIG_MAIN = re.compile(r'item-main-price"[^>]*>([^<]+)', re.I)
MIG_OLD = re.compile(r'item-price-old"[^>]*>([^<]+)', re.I)
MIG_OMNI = re.compile(r'item-price-omnibus"[^>]*>\s*<span>([^<]+)</span>', re.I)
MIG_IMG = re.compile(r'data-(?:src|org)="([^"]+)"', re.I)


def parse_mig(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, MIG_START, MIG_NAME):
        nm = MIG_NAME.search(card)
        href = attr(nm.group(1), "href")
        title = text(nm.group(2)) or attr(nm.group(1), "title")
        price = num(_first(MIG_MAIN, card))
        old = num(_first(MIG_OLD, card))
        omni = num(_first(MIG_OMNI, card))
        if not old and omni > price:
            old = omni
        ptype = "buty" if "-buty-" in href else ""
        o = make_offer(store, fx, base_url, title=title, href=href, price=price,
                       orig=old, omnibus=omni, ptype=ptype, image=_first(MIG_IMG, card))
        if o:
            offers.append(o)
    return offers


# --- Worldbox (CCC Angular SSR) -----------------------------------------------
WB_START = re.compile(r'<o-product-box\b', re.I)
WB_A = re.compile(r'<a\b[^>]*\shref="(/p/[^"]+)"', re.I)
WB_ALT = re.compile(r'<img\b[^>]*\salt="([^"]+)"', re.I)
WB_BRAND = re.compile(r'id="trademark-\d+"[^>]*>(.*?)</strong>', re.I | re.S)
WB_MODEL = re.compile(r'id="model-\d+"[^>]*>(.*?)</span>', re.I | re.S)
WB_DISC = re.compile(r'data-testid="product-discounted-price"[^>]*>([^<]+)<', re.I)
WB_ORIGS = re.compile(r'data-testid="product-original-price"[^>]*>([^<]+)<', re.I)
WB_IMG = re.compile(r'src="(https://necom-cdn\.ccc\.eu/[^"]+)"', re.I)


def parse_worldbox(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, WB_START, WB_A):
        href = _first(WB_A, card)
        brand = text(_first(WB_BRAND, card))
        alt = _first(WB_ALT, card)
        model = text(_first(WB_MODEL, card))
        title = alt if (alt and not alt.lower().startswith("model prezentuj")) else f"{brand} {model}".strip()
        price = num(_first(WB_DISC, card))
        origs = [num(x) for x in WB_ORIGS.findall(card) if num(x) > 0]
        omni = origs[0] if len(origs) >= 1 else 0.0
        old = origs[-1] if len(origs) >= 2 else omni
        o = make_offer(store, fx, base_url, title=title, href=href, price=price,
                       orig=old, omnibus=omni, vendor=brand, image=_first(WB_IMG, card))
        if o:
            offers.append(o)
    return offers


# --- Shooos (Next.js SSR) -----------------------------------------------------
SHO_START = re.compile(r'<div\b[^>]*class="Card_card__[^"]*"', re.I)
SHO_LINK = re.compile(r'<a\b[^>]*class="[^"]*Card_link__[^"]*"[^>]*>', re.I)
SHO_H5 = re.compile(r'<h5[^>]*>([^<]+)</h5>', re.I)
SHO_PRICE = re.compile(r'CardPrice_finalPrice__[^"]*"[^>]*>([^<]+)<', re.I)
SHO_OLD = re.compile(r'line-through[^"]*"[^>]*>([^<]+)<', re.I)
SHO_SIZE = re.compile(r'aria-label="(?:Rozmiar|Size)\s+([^"]+)"', re.I)


def parse_shooos(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, SHO_START, SHO_LINK):
        lm = SHO_LINK.search(card)
        href = attr(lm.group(0), "href")
        title = attr(lm.group(0), "title") or _first(SHO_H5, card)
        price_raw = _first(SHO_PRICE, card)
        cur = "EUR" if ("€" in price_raw or "EUR" in price_raw) else (
            "PLN" if ("PLN" in price_raw or "zł" in price_raw) else None
        )
        price = num(price_raw)
        old = num(_first(SHO_OLD, card))
        sizes = [s.split("-(")[0].strip() for s in SHO_SIZE.findall(card)]
        o = make_offer(store, fx, base_url, title=title, href=href, price=price,
                       orig=old, sizes=sizes, image=_first(IMG_SRC, card), currency=cur)
        if o:
            offers.append(o)
    return offers


# Parser -> wzorzec, po ktorym go uruchamiamy (szybki test, czy to ta platforma).


# --- Next.js data-qa (StreetStyle24) ------------------------------------------
QA_START = re.compile(r'<div\b[^>]*\sdata-qa-product_id="\d+"', re.I)
QA_NAME = re.compile(r'data-qa-product_name="([^"]+)"', re.I)
QA_PRICE = re.compile(r'data-qa-product_price="([\d.]+)"', re.I)
QA_OLD = re.compile(r'data-qa-product_base_gross_price="([\d.]+)"', re.I)


def parse_data_qa(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, QA_START, QA_NAME):
        title = _first(QA_NAME, card)
        href = _first(A_HREF, card)
        price = num(_first(QA_PRICE, card))
        old = num(_first(QA_OLD, card))
        imgs = [u for u in re.findall(r'\ssrc="([^"]+)"', card) if not u.startswith("data:")]
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=old, omnibus=omnibus_from_text(card), image=imgs[0] if imgs else "",
        )
        if o:
            offers.append(o)
    return offers


# --- Shoper Storefront WebComponents (<product-tile>, np. Royal-Shop) ---------
STILE_START = re.compile(r'<product-tile\b', re.I)
STILE_TAG = re.compile(r'^<product-tile\b[^>]*>', re.I)
STILE_SPEC = re.compile(r'price__value_special[^>]*>([^<]*\d[^<]*)<', re.I)
STILE_INACT = re.compile(r'price__value_inactive[^>]*>([^<]*\d[^<]*)<', re.I)


def parse_shoper_tile(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers = []
    for card in split_cards(body, STILE_START, re.compile(r'product-tile__price', re.I)):
        tm = STILE_TAG.search(card)
        if not tm:
            continue
        open_tag = tm.group(0)
        title = attr(open_tag, "name")
        vendor = attr(open_tag, "producer")
        ptype = attr(open_tag, "category")
        cur = attr(open_tag, "currency") or store.get("currency", "PLN")
        price = num(_first(STILE_SPEC, card)) or num(attr(open_tag, "price"))
        old = num(_first(STILE_INACT, card))
        href = _first(A_HREF, card)
        img = _first(IMG_SRC, card)
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price, orig=old,
            omnibus=omnibus_from_text(card), vendor=vendor, ptype=ptype,
            image=img, currency=cur,
        )
        if o:
            offers.append(o)
    return offers



# --- Nike Official Next.js SSR (__NEXT_DATA__ Wall.productGroupings) ----------
NIKE_NEXT_RE = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.I | re.S)
NIKE_BANNER_PROMO_RE = re.compile(
    r'(?:-?\s*(\d{1,2})%\s*[^<".]{0,45}?(?:kod(?:em|u)?|code)\s*[:"]?\s*([A-Z0-9]{4,18})'
    r'|(?:kod(?:em|u)?|code)\s*[:"]?\s*([A-Z0-9]{4,18})[^<".]{0,45}?-\s*(\d{1,2})%)',
    re.I,
)


def parse_nike_next(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    m = NIKE_NEXT_RE.search(body or "")
    if not m:
        return []
    try:
        nd = json.loads(m.group(1))
    except (ValueError, TypeError):
        return []
    init = ((nd.get("props") or {}).get("pageProps") or {}).get("initialState") or {}
    groups = (init.get("Wall") or {}).get("productGroupings") or []
    if not groups:
        return []
    banner_blob = json.dumps(init.get("banner") or {}, ensure_ascii=False)
    bm = NIKE_BANNER_PROMO_RE.search(banner_blob)
    p_pct = 0
    p_code = ""
    if bm:
        if bm.group(1) and bm.group(2):
            p_pct, p_code = int(bm.group(1)), bm.group(2).upper()
        elif bm.group(3) and bm.group(4):
            p_code, p_pct = bm.group(3).upper(), int(bm.group(4))
        if not (5 <= p_pct <= 50):
            p_pct, p_code = 0, ""

    offers: list[Offer] = []
    for g in groups:
        for p in (g or {}).get("products") or []:
            if not isinstance(p, dict):
                continue
            copy = p.get("copy") or {}
            t_main = str(copy.get("title") or "").strip()
            t_sub = str(copy.get("subTitle") or "").strip()
            title = f"{t_main} - {t_sub}" if (t_main and t_sub and t_sub.lower() not in t_main.lower()) else (t_main or t_sub)
            prices = p.get("prices") or {}
            price = float(prices.get("currentPrice") or 0.0)
            orig = float(prices.get("initialPrice") or 0.0)
            cur = str(prices.get("currency") or store.get("currency") or "PLN").upper()
            href = str((p.get("pdpUrl") or {}).get("url") or "")
            img = str((p.get("colorwayImages") or {}).get("squarishURL") or "")
            sku = str(p.get("productCode") or "")
            pt_raw = str(p.get("productType") or "").upper()
            ptype = "buty" if pt_raw == "FOOTWEAR" else ("odziez " + t_sub if pt_raw == "APPAREL" else t_sub)
            vendor = "Jordan" if "jordan" in title.lower() else "Nike"
            promo_p = round(price * (1.0 - p_pct / 100.0), 2) if (p_code and p_pct and price > 0) else None
            o = make_offer(
                store, fx, base_url, title=title, href=href, price=price,
                orig=orig if orig > price else None, vendor=vendor, ptype=ptype,
                image=img, currency=cur, sku=sku,
                promo_code=p_code, promo_price=promo_p,
            )
            if o:
                offers.append(o)
    return offers


# --- JD Sports (Spark Vue SSR z data-mpn i kodem koszykowym) ------------------
JD_START = re.compile(r'<div\b[^>]*\sdata-offer-id="\d+"[^>]*\sdata-mpn="[^"]*"[^>]*>', re.I)
JD_TAG = re.compile(r'^<(?:div|li|article)\b[^>]*>', re.I)
JD_LINK = re.compile(r'<a\b[^>]*\shref="([^"]+)"[^>]*\sclass="[^"]*\btitle\s+spark-link\b[^"]*"', re.I)
JD_OLD = re.compile(r'class="old-price-span"[^>]*>([^<]+)<', re.I)
JD_OMNI = re.compile(r'class="omnibus-price[^"]*"[^>]*>\s*<span[^>]*>([^<]+)<', re.I)
JD_PROMO_BANNER = re.compile(
    r'Extra\s*-(\d{1,2})%\s*(?:od\s*(\d+)\s*z(?:ł|l))?\s*\|\s*kod:\s*([A-Z0-9_-]{3,20})',
    re.I,
)


def parse_jdsports(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    bm = JD_PROMO_BANNER.search(body or "")
    p_pct = int(bm.group(1)) if bm else 0
    p_min = float(bm.group(2)) if (bm and bm.group(2)) else 0.0
    p_code = bm.group(3).upper() if bm else ""
    if not (5 <= p_pct <= 50):
        p_pct, p_code, p_min = 0, "", 0.0

    offers: list[Offer] = []
    for card in split_cards(body, JD_START, re.compile(r'spark-link', re.I), max_len=90000):
        cbm = JD_PROMO_BANNER.search(card)
        c_pct = int(cbm.group(1)) if (cbm and 5 <= int(cbm.group(1)) <= 50) else p_pct
        c_min = float(cbm.group(2)) if (cbm and cbm.group(2)) else (0.0 if cbm else p_min)
        c_code = cbm.group(3).upper() if (cbm and 5 <= int(cbm.group(1)) <= 50) else p_code
        tm = JD_TAG.search(card)
        if not tm:
            continue
        open_tag = tm.group(0)
        title = attr(open_tag, "data-name")
        vendor = attr(open_tag, "data-brand")
        sku = attr(open_tag, "data-mpn")
        ptype = f"{attr(open_tag, 'data-category')} {attr(open_tag, 'data-gender')}".strip()
        href = _first(JD_LINK, card) or _first(A_HREF, card)
        price = num(_first(SIZ_MAIN, card)) or num(attr(open_tag, "data-price"))
        old = num(_first(JD_OLD, card))
        omni = num(_first(JD_OMNI, card))
        if not old and omni > price:
            old = omni
        imgs = [u for u in SIZ_ORIG_IMG.findall(card) if u and not u.startswith("data:")]
        promo_p = round(price * (1.0 - c_pct / 100.0), 2) if (c_code and c_pct and price > 0) else None
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=old, omnibus=omni, vendor=vendor, ptype=ptype,
            image=imgs[0] if imgs else "", sku=sku,
            promo_code=c_code, promo_price=promo_p, promo_min_cart=c_min,
        )
        if o:
            offers.append(o)
    return offers


# --- ButySportowe.pl (MIG b-itemList z data-offer-oldprice i rabatem koszyka) -
BS_START = re.compile(r'<(?:div|li|article)\b[^>]*\sdata-ga-erp-id="\d+"[^>]*>', re.I)
BS_PHOTO = re.compile(r'(<a\b[^>]*class="[^"]*\bb-itemList_photoLink\b[^"]*"[^>]*>)', re.I)
BS_OLD = re.compile(r'data-offer-oldprice="([^"]+)"', re.I)
BS_OMNI = re.compile(r'data-offer-omnibusprice="([^"]+)"', re.I)
BS_IMG = re.compile(r'data-org="([^"]+)"', re.I)
BS_EMBLEM_PROMO = re.compile(
    r'sizeer-emblem-productList[^>]*>\s*<p>\s*-(\d{1,2})%\s*(?:za\s*min\.\s*(\d+)\s*z(?:ł|l))?\s*</p>',
    re.I,
)
BS_URL_SKU = re.compile(r'-([a-z]{2}\d{4}(?:-\d{3})?|\d{6}-\d{2})$', re.I)


def parse_butysportowe(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers: list[Offer] = []
    for card in split_cards(body, BS_START, BS_PHOTO, max_len=65000):
        tm = JD_TAG.search(card)
        pm = BS_PHOTO.search(card)
        if not tm or not pm:
            continue
        open_tag = tm.group(0)
        href = attr(pm.group(1), "href")
        title = attr(open_tag, "data-name") or attr(pm.group(1), "title")
        vendor = attr(open_tag, "data-brand")
        ptype = attr(open_tag, "data-category")
        cur = attr(open_tag, "data-currency") or store.get("currency", "PLN")
        price = num(attr(open_tag, "data-price"))
        old = num(_first(BS_OLD, card))
        omni = num(_first(BS_OMNI, card))
        if not old and omni > price:
            old = omni
        sm = BS_URL_SKU.search(href.split("?")[0].rstrip("/"))
        sku = sm.group(1).upper() if sm else ""
        em = BS_EMBLEM_PROMO.search(card)
        p_code, promo_p, p_min = "", None, 0.0
        if em and price > 0:
            pct = int(em.group(1))
            if 5 <= pct <= 50:
                p_min = float(em.group(2) or 0.0)
                p_code = f"KOSZYK -{pct}%" + (f" (od {int(p_min)} zł)" if p_min else "")
                promo_p = round(price * (1.0 - pct / 100.0), 2)
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=old, omnibus=omni, vendor=vendor, ptype=ptype,
            image=_first(BS_IMG, card), currency=cur, sku=sku,
            promo_code=p_code, promo_price=promo_p, promo_min_cart=p_min,
        )
        if o:
            offers.append(o)
    return offers



# --- Shopware 6 (np. StrefaTenisa.com.pl: Lacoste, Nike, adidas) --------------
SW6_START = re.compile(r'<div\b[^>]*class="[^"]*\bproduct-box\b[^"]*"', re.I)
SW6_NAME = re.compile(r'(<a\b[^>]*class="[^"]*\bproduct-name\b[^"]*"[^>]*>)(.*?)</a>', re.I | re.S)
SW6_TYPE = re.compile(r'<div\b[^>]*class="[^"]*\bproduct-type\b[^"]*"[^>]*>(.*?)</div>', re.I | re.S)
SW6_PRICE = re.compile(r'<span\b[^>]*class="[^"]*\bproduct-price\b[^"]*"[^>]*>([^<]*\d[^<]*)<', re.I)
SW6_OLD = re.compile(r'<span\b[^>]*class="[^"]*\blist-price-price\b[^"]*"[^>]*>([^<]*\d[^<]*)<', re.I)


def parse_shopware6(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers: list[Offer] = []
    for card in split_cards(body, SW6_START, SW6_NAME, max_len=45000):
        nm = SW6_NAME.search(card)
        if not nm:
            continue
        href = attr(nm.group(1), "href")
        title = attr(nm.group(1), "title") or text(nm.group(2))
        ptype = text(_first(SW6_TYPE, card))
        price = num(_first(SW6_PRICE, card))
        old = num(_first(SW6_OLD, card))
        img = _first(IMG_TAG, card, 0)
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=old, omnibus=omnibus_from_text(card), ptype=ptype,
            image=attr(img, "data-src") or attr(img, "src"),
        )
        if o:
            offers.append(o)
    return offers

FL_LINK_RE = re.compile(r'<a\b[^>]*href="(/en/product/[^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
FL_TITLE_RE = re.compile(r'font-body-medium[^>]*>(.*?)</span>', re.I | re.S)
FL_SUB_RE = re.compile(r'font-label-xs[^>]*>(.*?)</span>', re.I | re.S)
FL_SALE_SR_RE = re.compile(r'Price dropped from\s*([^<]+?)\s+to\s+([^<]+?)<', re.I)
FL_REG_PRICE_RE = re.compile(r'data-testid="ProductPrice"[^>]*>.*?<span[^>]*font-medium[^>]*>([^<]+)<', re.I | re.S)
FL_SKU_RE = re.compile(r'/(\d{8,14})\.html')


def parse_footlocker(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    """Karty produktow Foot Locker PL (zarowno przecenione, jak i regularne 0% znizki)."""
    offers: list[Offer] = []
    seen_hrefs: set[str] = set()
    for m in FL_LINK_RE.finditer(body or ""):
        href = m.group(1).strip()
        if href in seen_hrefs:
            continue
        inner = m.group(2)
        if 'data-testid="ProductPrice"' not in inner:
            continue
        seen_hrefs.add(href)
        title = text(_first(FL_TITLE_RE, inner))
        sub = text(_first(FL_SUB_RE, inner))
        if not title:
            continue
        full_title = f"{title} {sub}".strip() if sub and sub.lower() not in title.lower() else title
        price = 0.0
        orig = 0.0
        sm = FL_SALE_SR_RE.search(inner)
        if sm:
            orig = num(sm.group(1))
            price = num(sm.group(2))
        else:
            price = num(_first(FL_REG_PRICE_RE, inner))
        if price <= 0:
            continue
        sku = _first(FL_SKU_RE, href)
        img = f"https://images.footlocker.com/is/image/FLEU/{sku}?wid=250&hei=250" if sku else ""
        o = make_offer(
            store, fx, base_url,
            title=full_title, href=href, price=price,
            orig=orig if orig > price else None,
            ptype=sub, image=img, sku=sku,
        )
        if o:
            offers.append(o)
    return offers


# --- Intersport PL (czysty JSON w data-row='...', pelne SKU i rozmiary) -------
INTER_ROW_RE = re.compile(r"data-row='(\{.*?\})'", re.S)


def parse_intersport(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers: list[Offer] = []
    seen: set[str] = set()
    for m in INTER_ROW_RE.finditer(body or ""):
        try:
            row = json.loads(htmlmod.unescape(m.group(1)))
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        href = str(row.get("url_path") or "").strip()
        title = str(row.get("name") or "").strip()
        if not href or not title:
            continue
        if not href.startswith(("/", "http")):
            href = "/" + href
        if href in seen:
            continue
        seen.add(href)
        reg = num(row.get("price"))
        promo = num(row.get("price_promo"))
        if promo > 0 and (reg <= 0 or promo < reg):
            price, orig = promo, (reg if reg > promo else None)
        else:
            price, orig = reg, None
        if price <= 0:
            continue
        raw_sz = re.sub(r"\b(\d{2})\s+1/2\b", r"\1.5", str(row.get("sizes_str") or ""))
        sz = [s.strip() for s in raw_sz.split() if s.strip() and s.strip().lower() != "uni"]
        img = str(row.get("obrazekURLOrig") or "")
        if not img and row.get("picture"):
            img = "https://www.intersport.pl/media/catalog/product/" + str(row["picture"]).lstrip("/")
        vendor = str(row.get("manufacturer_name") or "").strip()
        sku = str(row.get("sku") or row.get("relation_code") or "").strip()
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=orig, vendor=vendor, sizes=sz, image=img, sku=sku,
        )
        if o:
            offers.append(o)
    return offers


# --- Modivo.pl (SSR Nuxt <li data-product-card="...">) ------------------------
MODIVO_CARD_RE = re.compile(r'<li\b[^>]*data-product-card="\d+"[^>]*>(.*?)</li>', re.I | re.S)
MODIVO_HREF_RE = re.compile(r'<a\b[^>]*href="(/p/[^"]+)"', re.I)
MODIVO_ALT_RE = re.compile(r'<img\b[^>]*alt="([^"]{4,180})"', re.I)
MODIVO_IMG_RE = re.compile(r'(?:src|srcset)="(https://img\.modivo\.cloud/[^"\s]+)"', re.I)
MODIVO_PRICE_RE = re.compile(r'(\d[\d\s\xa0]*,\d{2})\s*(?:<[^>]+>\s*)*zł', re.I)


def parse_modivo(body: str, store: dict, fx: dict, base_url: str) -> list[Offer]:
    offers: list[Offer] = []
    seen: set[str] = set()
    for m in MODIVO_CARD_RE.finditer(body or ""):
        card = m.group(1)
        href = _first(MODIVO_HREF_RE, card)
        if not href or href in seen:
            continue
        seen.add(href)
        title = text(_first(MODIVO_ALT_RE, card))
        if not title:
            continue
        # Modivo potrafi podwoic marke w alt ("Nike Nike Bluza ...")
        title = re.sub(r'^([A-Za-z0-9&\']+)\s+\1\b', r'\1', title, flags=re.I)
        p_idx = card.find("product-price")
        p_chunk = card[p_idx:] if p_idx >= 0 else card
        vals = [num(x) for x in MODIVO_PRICE_RE.findall(p_chunk)]
        vals = [v for v in vals if 5 <= v < 5000]
        if not vals:
            continue
        price = min(vals)
        orig = max(vals) if len(vals) >= 2 and max(vals) > price * 1.01 else None
        o = make_offer(
            store, fx, base_url, title=title, href=href, price=price,
            orig=orig, image=_first(MODIVO_IMG_RE, card),
        )
        if o:
            offers.append(o)
    return offers


def parse_sx(body, store, fx, base_url):
    """WSS and SK Store. Cross-check the visible unit price against the PLN event."""
    offers = []
    for raw in body.split('<li class="product-listing__item">')[1:]:
        card = raw[:24000]
        anchor = re.search(r'<a\b[^>]*class="listing-product__link"[^>]*>', card)
        if not anchor:
            continue
        tag = anchor[0]
        try:
            row = json.loads(attr(tag, 'data-ga'))
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get('currency') != 'PLN':
            continue
        price = num(_first(re.compile(r'class="listing-product__price(?: [^"]*)?">([^<]+)'), card))
        if not price or price != num(row.get('price')):
            continue
        old = num(_first(re.compile(r'Cena (?:pierwsza|regularna):\s*([\d ,.]+)\s*zł'), text(card)))
        sizes = [text(s) for s in re.findall(r'class="listing-product__size">(.*?)</li>', card, re.S)]
        if not sizes:
            group = _first(re.compile(r'class="listing-product__sizes">(.*?)</div>', re.S), card)
            sizes = text(group).split('·') if group else []
        image = _first(re.compile(r'data-src="(https://blob\.sxv\.pl/shops/media/[^"]+)"'), card)
        offer = make_offer(store, fx, base_url, title=str(row.get('item_name') or ''),
                           vendor=str(row.get('item_brand') or ''), ptype=str(row.get('item_category2') or ''),
                           href=attr(tag, 'href'), price=price, orig=old, sku=str(row.get('item_id') or ''),
                           sizes=[re.sub(r'\.0$', '', s.strip()) for s in sizes], image=image)
        if offer:
            # An equal 30-day low is also relevant to the advertised discount.
            offer.omnibus_pln = omnibus_from_text(card) or None
            offers.append(offer)
    return offers


def parse_eu_sale(body, store, fx, base_url):
    from urllib.parse import urlsplit
    host = urlsplit(base_url).hostname
    if host == "www.43einhalb.com":
        from scrapers.adapters.extra_stores import FourtyThreeEinhalbAdapter
        adapter = FourtyThreeEinhalbAdapter(store, fx_rates=fx)
        offers = []
        for x in adapter.parse(body, base_url):
            if x.currency != "EUR" or not x.rawPrice:
                continue
            o = make_offer(store, fx, base_url, title=x.title, vendor=x.brand, href=x.url, price=x.rawPrice,
                           orig=x.originalPricePLN / fx["EUR"] if x.originalPricePLN else None,
                           sizes=x.sizesEU, image=x.imageUrl, sku=x.sku)
            if o:
                offers.append(o)
        return offers
    offers = []
    if host == "www.queens.global":
        for chunk in body.split('itemProp="itemListElement"')[1:]:
            meta = dict(re.findall(r'<meta itemProp="(\w+)" content="([^"]*)"', chunk[:9000]))
            if meta.get("priceCurrency") != "EUR" or 'href="https://schema.org/InStock"' not in chunk:
                continue
            old = _first(re.compile(r'ProductPrice_oldPrice_[^"]+">€([^<]+)'), chunk)
            o = make_offer(store, fx, base_url, title=meta.get("name"), vendor=meta.get("brand"),
                           price=num(meta.get("price")), orig=num(old), href=meta.get("url"),
                           sku=meta.get("sku"), image=meta.get("image"))
            if o:
                offers.append(o)
    elif host == "www.shinzo.paris":
        for chunk in body.split('class="eo_test product-item ')[1:]:
            if '>In Stock<' not in chunk or 'data-price-ttc=' not in chunk:
                continue
            prices = re.findall(r'data-price-ttc="([\d,. ]+) €"', chunk[:4800])
            if not prices:
                continue
            o = make_offer(store, fx, base_url, title=attr(chunk, 'title'), href=attr(chunk, 'href'),
                           price=num(prices[0]), orig=num(prices[1]) if len(prices) > 1 else None,
                           image=attr(chunk, 'src'))
            if o:
                offers.append(o)
    return offers


PARSERS = [
    (parse_sx, re.compile(r'class="product-listing__item"')),
    (parse_intersport, re.compile(r"data-row='\{\"product_id\":", re.I)),
    (parse_modivo, re.compile(r'data-product-card="0"', re.I)),
    (parse_footlocker, re.compile(r'data-testid="ProductPrice"', re.I)),
    (parse_shopware6, re.compile(r'class="[^"]*\bproduct-box\b', re.I)),
    (parse_nike_next, re.compile(r'"productGroupings"', re.I)),
    (parse_jdsports, re.compile(r'data-offer-id="\d+"[^>]*\sdata-mpn=', re.I)),
    (parse_butysportowe, re.compile(r'b-itemList_photoLink', re.I)),
    (parse_data_qa, re.compile(r'data-qa-product_id="\d+"', re.I)),
    (parse_shoper_tile, re.compile(r'<product-tile\b', re.I)),
    (parse_idosell, re.compile(r'data-product_id="\d+"', re.I)),
    (parse_sportano, re.compile(r'product-card__name', re.I)),
    (parse_outlet46, re.compile(r'data-eg-item="', re.I)),
    (parse_shoper, re.compile(r'class="[^"]*\bprodname\b', re.I)),
    (parse_basketzone, re.compile(r'class="product size-on-product"', re.I)),
    (parse_selectshop, re.compile(r'<li\b[^>]*class="product"', re.I)),
    (parse_prestashop, re.compile(r'product-miniature', re.I)),
    (parse_rgol, re.compile(r'category-grid__item', re.I)),
    (parse_sizeer, re.compile(r'class="title ui-link"', re.I)),
    (parse_mig, re.compile(r'class="item-name"', re.I)),
    (parse_worldbox, re.compile(r'<o-product-box\b', re.I)),
    (parse_shooos, re.compile(r'class="Card_card__', re.I)),
    (parse_magento, re.compile(r'product-item', re.I)),
]

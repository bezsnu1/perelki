"""Czy strona sklepu pokazuje DOKŁADNIE ten sam towar co oferta.

Jedyny dowód to własny kod producenta oferty (np. JW4751, CZ8336-010) w tytule, adresie,
nagłówku, głównym produkcie albo w polu "kod produktu" na stronie sklepu.
Wszystko inne to najwyżej podobny model: wolno go pokazać, nie wolno nim wyceniać."""
from __future__ import annotations

from html import unescape
import json
import re
from urllib.parse import unquote, urlsplit

from . import value7
from .core import matching as M

JSONLD_RE = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.S | re.I)
H1_RE = re.compile(r'<h1[^>]*>(.*?)</h1>', re.S | re.I)
CANONICAL_RE = re.compile(r'<link\b(?=[^>]*rel=["\']canonical["\'])[^>]*?href=["\']([^"\']+)["\']', re.I)
OG_TITLE_RE = re.compile(
    r'<meta\b(?=[^>]*(?:property|name)=["\']og:title["\'])[^>]*?content=(?:"([^"]*)"|\'([^\']*)\')', re.I)
LABEL = (r'(?:kod(?:\s+(?:produktu|producenta|towaru|modelu))?|symbol|model|sku|mpn|indeks|artyku[lł]\w*|'
         r'numer\s+(?:katalogowy|produktu|artyku[lł]u|modelu)|art(?:ikel)?\.?\s*-?\s*(?:nr|nummer|no|number)|'
         r'style(?:\s*(?:code|color|colour))?|product\s*(?:code|number)|manufacturer\s*(?:code|number)|'
         r'reference|ref|producentvarenummer|varenummer|supplier\s*sku)')
KIDS_RE = re.compile(
    r'\b(?:dzieci\w*|dziecko|junior\w*|kids?|chlopie\w*|dziewcz\w*|mlodziez\w*|niemowl\w*|infant\w*|toddler\w*|'
    r'youth|yth|boys?|girls?|kinder\w*|jugend\w*|baby|bobas\w*|gs|ps|td|bg|bp|bt|jr|jnr|'
    r'grade ?school|pre ?school|big ?kids?|little ?kids?|older ?kids?|younger ?kids?)\b')
# Ogłoszenia i rzeczy używane nie są ceną nowego towaru w sklepie.
SECOND_HAND_RE = re.compile(
    r'(?:^|\.)(?:wallapop|vinted|olx|allegrolokalnie|sprzedajemy|gumtree|retromarche|footy|ebay|depop|grailed|'
    r'vestiairecollective|poshmark|kleinanzeigen|marktplaats|leboncoin|subito|willhaben|stockx|pinterest|lens\.google|'
    r'merkandi|zentrada|stocklots|b2b-trade)\.')
# Te powody nic nie mówią o towarze (blokada, sieć), więc nie kasują wcześniejszej ceny.
SOFT_FAIL = ('http_', 'net_err', 'blocked_page')
# Strona działa, tylko ceny nie da się odczytać programem. Cena z Google zostaje, ale jako niepotwierdzona.
UNREAD = ('no_price', 'currency_unknown')
USED_RE = re.compile(
    r'\b(?:uzywan\w*|pre ?owned|second ?hand|vintage|refurbished|b ?grade|b ?ware|ii ?gatun\w*|'
    r'defekt\w*|powystawow\w*|bez pudelk\w*|no ?box)\b')


def norm_code(sku: str) -> str:
    return re.sub(r'[-_ /.]', '', str(sku or '').upper())


def split_code(brand: str, sku: str) -> tuple[str, str]:
    """(styl, kolor). adidas nie ma osobnego członu koloru."""
    s = norm_code(sku)
    if brand in ('Nike', 'Jordan') and len(s) == 9:
        return s[:6], s[6:]
    if brand == 'Under Armour' and len(s) == 10:
        return s[:7], s[7:]
    if brand == 'Puma' and len(s) == 8 and s.isdigit():
        return s[:6], s[6:]
    if brand == 'Champion' and len(s) == 11:
        return s[:6], s[6:]
    return s, ''


def own_code_rx(brand: str, sku: str) -> re.Pattern | None:
    """Wzorzec własnego kodu z dowolnym separatorem przed kolorem. JW4751XL też się liczy."""
    style, colour = split_code(brand, sku)
    if len(style) < 5 or not re.search(r'\d{3}', style):
        return None
    body = re.escape(style) + (r'[-_ /.]{0,2}' + re.escape(colour) if colour else '')
    tail = r'(?:(?![A-Z0-9])|(?=(?:2XS|XXS|XS|S|M|L|XL|XXL|2XL|3XL)(?![A-Z0-9])))'
    return re.compile(r'(?<![A-Z0-9])' + body + tail, re.I)


def has_code(brand: str, sku: str, text: str) -> bool:
    rx = own_code_rx(brand, sku)
    return bool(rx and text and rx.search(text))


def url_text(url: str) -> str:
    u = urlsplit(url or '')
    return unquote(u.path + ' ' + u.query)


def second_hand(host: str) -> bool:
    return bool(SECOND_HAND_RE.search(str(host or '').lower()))


def conflicting_url_code(brand: str, sku: str, url: str) -> bool:
    """True, gdy ścieżka URL nie ma naszego kodu, ale zawiera inny kod producenta tej marki."""
    if not brand or not sku or not url:
        return False
    path = url_text(str(url).split('?', 1)[0].split('#', 1)[0])
    if has_code(brand, sku, path):
        return False
    want = norm_code(sku)
    found = {norm_code(c) for c in value7.codes(brand, path) if re.search(r'[A-Z]', c) or len(norm_code(c)) >= 8}
    return bool(found) and want not in found


def severe_garment_clash(name: str, url: str, garment: str) -> bool:
    """Odrzuca rażący konflikt kategorii (np. buty vs szorty, jeansy vs koszulka), zostawia bliskie pary (bluza/kurtka, bluza/top)."""
    if not garment or garment == 'other':
        return False
    probe = (str(name or '') + ' ' + url_text(str(url or ''))).strip()
    if not probe:
        return False
    theirs = value7.garment_of(probe, '', M.category_of(probe))
    if theirs in ('other', garment):
        return False
    if {theirs, garment} in ({'hoodie', 'jacket'}, {'hoodie', 'tee'}):
        return False
    return True


def _text(raw: str) -> str:
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', raw or '')).split())


def _types(node: dict) -> set[str]:
    t = node.get('@type')
    return {str(x).rsplit('/', 1)[-1] for x in (t if isinstance(t, list) else [t]) if x}


def walk_products(obj, depth: int = 0) -> list[dict]:
    """Węzły Product/ProductGroup, bez schodzenia do sekcji "podobne" i "polecane"."""
    if depth > 6:
        return []
    out: list[dict] = []
    if isinstance(obj, list):
        for x in obj:
            out.extend(walk_products(x, depth + 1))
    elif isinstance(obj, dict):
        if _types(obj) & {'Product', 'ProductGroup', 'IndividualProduct', 'ProductModel'}:
            return [obj]
        for k in ('@graph', 'mainEntity', 'mainEntityOfPage', 'item'):
            if isinstance(obj.get(k), (dict, list)):
                out.extend(walk_products(obj[k], depth + 1))
    return out


def product_text(p: dict) -> str:
    parts = [p.get(k) for k in ('name', 'sku', 'mpn', 'model', 'productID', 'productGroupID', 'url', '@id')]
    return ' '.join(str(x.get('name') if isinstance(x, dict) else x) for x in parts if x)


def _path(url: str) -> str:
    return unquote(urlsplit(str(url or '')).path).rstrip('/').lower()


def _names_agree(name: str, page: str) -> bool:
    """Czy nazwa towaru zgadza się z tytułem strony (co najmniej połowa słów)."""
    words = {w for w in M.norm(name).split() if len(w) > 2}
    return not words or len(words & set(M.norm(page).split())) * 2 >= len(words)


def main_product(body: str, url: str, brand: str = '', sku: str = '', page: str = '') -> dict | None:
    """Główny produkt strony: najpierw po kodzie, potem po adresie, na końcu pierwszy zgodny z tytułem strony.
    Gdy towar zniknął, sklep często oddaje listę innych rzeczy pod tym samym adresem. Jej ceny nie wolno brać."""
    found: list[dict] = []
    for m in JSONLD_RE.finditer(body or ''):
        try:
            found.extend(walk_products(json.loads(m.group(1).strip(), strict=False)))
        except ValueError:
            continue
    if not found:
        return None
    if sku:
        for p in found:
            if has_code(brand, sku, product_text(p)):
                return p
    here = _path(url)
    for p in found:
        for u in (p.get('url'), p.get('@id')):
            if here and u and _path(u) == here:
                return p
    if len({str(p.get('name')) for p in found}) > 1 and page:
        return next((p for p in found if _names_agree(_text(str(p.get('name') or '')), page)), None)
    return found[0]


def page_facts(body: str, url: str, brand: str = '', sku: str = '') -> dict:
    """Nazwa i "mocne" miejsca strony, w których sklep podaje kod produktu."""
    body = body or ''
    mt, mh, mc, mo = (rx.search(body) for rx in (TITLE_RE, H1_RE, CANONICAL_RE, OG_TITLE_RE))
    title = _text(mt.group(1)) if mt else ''
    h1 = _text(mh.group(1)) if mh else ''
    og = _text(mo.group(1) or mo.group(2)) if mo else ''
    prod = main_product(body, url, brand, sku, ' '.join((title, h1, og)))
    pname = _text(str((prod or {}).get('name') or ''))
    strong = ' | '.join(x for x in (
        title, h1, og, url_text(url), url_text(mc.group(1)) if mc else '',
        product_text(prod) if prod else '') if x)
    shown = ' | '.join(x for x in (title, h1, og, product_text(prod) if prod else '') if x)
    return dict(title=title, name=pname or h1 or og or title, strong=strong, shown=shown, product=prod)


def match_kind(facts: dict, body: str, brand: str, sku: str) -> tuple[str, str]:
    """('exact', kod) | ('colour', styl) | ('other', cudzy kod) | ('unknown', '')."""
    strong = facts['strong']
    others = {c for c in value7.codes(brand, strong) if re.search(r'[A-Z]', c)}
    if not sku:
        return 'unknown', (next(iter(others)) if len(others) == 1 else '')
    want = norm_code(sku)
    if has_code(brand, want, strong):
        return 'exact', want
    style, colour = split_code(brand, want)
    if colour and re.search(r'(?<![A-Z0-9])' + re.escape(style) + r'(?!\d{4})', strong, re.I):
        return 'colour', style
    if others:
        return 'other', sorted(others)[0]
    rx = own_code_rx(brand, want)
    if rx and re.search(LABEL + r'\W{0,6}(?:<[^>]{0,200}>\s*|&nbsp;|\s|:){0,10}' + rx.pattern, body or '', re.I):
        return 'exact', want
    return 'unknown', ''


GENDER_M = re.compile(r'\b(?:mesk\w*|mezczyzn\w*|herren|men|mens|homme|uomo|hombre)\b')
GENDER_W = re.compile(r'\b(?:damsk\w*|kobiet\w*|damen|women|womens|femme|donna|mujer|dames)\b')


def gender_of_text(text: str) -> str:
    t = M.norm(text)
    m, w = bool(GENDER_M.search(t)), bool(GENDER_W.search(t))
    return 'm' if m and not w else ('w' if w and not m else '')


# Rozpinana bluza bywa opisana jako kurtka i odwrotnie (Tiro, Z.N.E., Firebird, polar).
ZIP_TOP_RE = re.compile(r'\b(?:polar\w*|fleece|zip\w*|track|tiro|z n e|zne|firebird|sst|rozpinan\w*|suwak\w*)\b')


SET_RE = re.compile(
    r'\b(?:komplet(?:u|y)?|zestaw(?:u|y)?|sets?|bundle|ensemble|(?:trainings|sport|jogging)anzug|'
    r'(?:[2-9]|\d\d) ?(?:er)? ?(?:pack|pak|szt\w*)|track ?suits?(?! (?:bottoms?|tops?|pants?|jackets?|trousers?))|'
    r'dres(?! (?:spodn|bluz|kurt)))\b')
ONE_PIECE_RE = re.compile(r'\b(?:spodn\w*|bluz\w*|kurt\w*)\b')


def is_set(name: str) -> bool:
    """Komplet albo wielopak: jedna cena za kilka rzeczy."""
    label = M.norm(name)
    hit = SET_RE.search(label)
    return bool(hit) and not (hit[0] == 'dres' and ONE_PIECE_RE.search(label))


def dearer_set(name: str, title: str) -> bool:
    """Sklep podaje cenę kompletu, a oferta to jedna sztuka. Nawet ten sam kod nie czyni z tego tej samej ceny."""
    return is_set(name) and not is_set(title)


def misfit(name: str, url: str, title: str, garment: str, gender: str = '') -> str:
    """Powód, dla którego strona bez kodu na pewno nie jest nawet podobnym modelem."""
    from .radar7 import BAD, is_kit
    label = M.norm(name + ' ' + url_text(url))
    mine = M.norm(title)
    if KIDS_RE.search(label) and not KIDS_RE.search(mine):
        return 'kids'
    if USED_RE.search(label):
        return 'used'
    if BAD.search(M.norm(name)) and not BAD.search(mine):
        return 'bad_type'
    if garment and garment != 'other':
        theirs = value7.garment_of(name or url_text(url), '', M.category_of(name or ''))
        twins = {theirs, garment} == {'hoodie', 'jacket'} and ZIP_TOP_RE.search(label) and ZIP_TOP_RE.search(mine)
        if theirs not in ('other', garment) and not twins:
            return 'garment'
    g_page, g_mine = gender_of_text(name + ' ' + url_text(url)), gender if gender in ('m', 'w') else gender_of_text(title)
    if g_page and g_mine and g_page != g_mine:
        return 'gender'
    if is_kit(label) != is_kit(mine):
        return 'kit'
    if is_set(name) != is_set(title):
        return 'set'
    return ''

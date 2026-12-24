"""Konektor publicznych kanałów RSS z okazjami społeczności (Pepper.pl, MyDealz.de, Dealabs.com).
Wyciąga markę, cenę, sklep docelowy, kod rabatowy z opisu, rozmiary i temperaturę okazji."""
from __future__ import annotations

from html import unescape
import re
from urllib.parse import urlsplit

from ..core import matching as M
from ..http import fetch
from ..models import Offer

_ITEM_RE = re.compile(r"<item>(.*?)</item>", re.S | re.I)
_TAG_CACHE: dict[str, re.Pattern[str]] = {}
_MERCHANT_RE = re.compile(r'<pepper:merchant\b([^/>]+)/?>', re.I)
_ATTR_RE = re.compile(r'([a-zA-Z_:]+)="([^"]*)"')
_MEDIA_RE = re.compile(r'<media:(?:content|thumbnail)\b[^>]*url="([^"]+)"', re.I)
_IMG_RE = re.compile(r'<img\b[^>]*src="(https?://[^"]+)"', re.I)
_TEMP_RE = re.compile(r'^(-?\d+)\s*°\s*[-–]\s*')
_PRICE_TOKEN_RE = re.compile(r'(\d{1,4}(?:[.,]\d{1,2})?)\s*(zł|pln|€|eur|£|gbp)', re.I)
_ORIG_PRICE_RE = re.compile(
    r'(?:zamiast|było|cena\s+kat\w*|cena\s+reg\w*|uvp|pvg|statt|avant|was|rrp)\s*[:.]?\s*(\d{1,4}(?:[.,]\d{1,2})?)\s*(zł|pln|€|eur|£|gbp)?',
    re.I,
)
_PROMO_RE = re.compile(
    r'(?:\bkod(?:em)?(?:\s+rabatow\w*|\s+promocyjn\w*)?|\bcode|\bgutschein(?:code)?|\bpromo\s*code|\bcoupon)\s*[:#]?\s*["\']?([A-Z0-9][A-Z0-9_-]{2,20})["\']?',
    re.I,
)
_PROMO_STOP = {
    'RABAT', 'RABATOWY', 'RABATOWYM', 'PROMO', 'PROMOCJA', 'PROMOCYJNY', 'GRATIS',
    'SKLEP', 'SKLEPIE', 'APLIKACJA', 'APLIKACJI', 'KOSZYK', 'KOSZYKU', 'ONLINE',
    'DARMOWA', 'DOSTAWA', 'BRAK', 'NEWSLETTER', 'KLUB', 'VIP', 'PLUS', 'PRIME',
    'ZAMIAST', 'TANIEJ', 'CENA', 'CENY', 'ROZMIAR', 'ROZMIARY', 'KOLOR', 'KOLORY',
    'PRODUKTU', 'PRODUCENTA', 'MODELU', 'ARTYKULU', 'NUTZEN', 'EINGEBEN', 'ANWENDEN',
    'KOPIEREN', 'WPROWADZ', 'WPISZ', 'PODAJ', 'KLIKNIJ', 'LINKU', 'STRONIE',
    'RABATEM', 'ZNIZKA', 'ZNIZKI', 'KUPON', 'KUPONEM', 'VOUCHER', 'GUTSCHEIN',
}
_SIZE_RANGE_ORDER = ['XXS', 'XS', 'S', 'M', 'L', 'XL', 'XXL', '2XL', '3XL']
_SIZE_RANGE_RE = re.compile(r'\b(XXS|XS|S|M|L|XL|XXL|2XL)\s*[-–]\s*(XS|S|M|L|XL|XXL|2XL|3XL)\b', re.I)
_SIZE_LIST_RE = re.compile(
    r'(?:rozm(?:iar(?:y)?)?|gr[oö][sß]e(?:n)?|size(?:s)?|tailles?)\s*[:.]?\s*([^\n<]{2,90})',
    re.I,
)
_SIZE_TOK_RE = re.compile(r'\b(XXS|XS|S|M|L|XL|XXL|2XL|3XL|3[5-9](?:[.,]5)?|4[0-7](?:[.,]5)?)\b', re.I)


_FOOT_RANGE_RE = re.compile(
    r'(?<![\d.,])(3[4-9]|4\d|50)(?:[.,](5)|\s*[12]/3)?\s*(?:-|–|do|bis|à|au|to)\s*(3[4-9]|4\d|50)(?:[.,](5)|\s*[12]/3)?(?![\d])', re.I)
# Cena z tytulu dziala tylko z niemieckim programem dla pracownikow, legitymacja studencka albo tansza karta podarunkowa.
_CONDITIONAL_RE = re.compile(
    r'\bCB\b|corporate\s*benefits?|unidays|\bstudent(?:en|s)?\b|studentenrabatt|\bstudent[oó]w\b|geschenkgutschein|gift\s?card'
    r'|kart[ayę]\s+podarunkow|mitarbeiter(?:rabatt|angebot)', re.I)
_EXPIRED_RE = re.compile(r'(?:"|&quot;)isExpired(?:"|&quot;)\s*:\s*(true|false)')


def conditional(title: str | None) -> bool:
    return bool(_CONDITIONAL_RE.search(title or ""))


def verify(offer: Offer) -> str:
    """Strona promocji mowi, czy okazja jeszcze dziala. Rozmiarow nie podaje, wiec nigdy nie zwracamy 'confirmed'."""
    status, body = fetch(offer.url, timeout=10, fresh_ttl=1800.0)
    if status != 200:
        return str(status)
    states = _EXPIRED_RE.findall(body or "")
    return "sold" if states and states[0] == "true" else "unknown"


def _tag(xml: str, name: str) -> str:
    rx = _TAG_CACHE.get(name)
    if rx is None:
        rx = re.compile(rf"<{name}\b[^>]*>(.*?)</{name}>", re.S | re.I)
        _TAG_CACHE[name] = rx
    m = rx.search(xml)
    if not m:
        return ""
    val = m.group(1).strip()
    if val.startswith("<![CDATA[") and val.endswith("]]>"):
        val = val[9:-3]
    return unescape(val).strip()


def _clean_text(html_s: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html_s or "")).split())


def _parse_money(raw: str, default_cur: str) -> tuple[float | None, str]:
    if not raw:
        return None, default_cur
    s = raw.replace("\xa0", " ").strip()
    m = _PRICE_TOKEN_RE.search(s)
    if m:
        val = float(m.group(1).replace(",", "."))
        cur_tok = m.group(2).lower()
        cur = "PLN" if cur_tok in ("zł", "pln") else ("EUR" if cur_tok in ("€", "eur") else "GBP")
        return val, cur
    m2 = re.search(r"(\d{1,4}(?:[.,]\d{1,2})?)", s)
    if m2:
        return float(m2.group(1).replace(",", ".")), default_cur
    return None, default_cur


_SIZE_MONEY_RE = re.compile(r'\d+(?:[.,]\d+)?\s*(?:€|eur|zł|pln|£|gbp|%)', re.I)


def _extract_sizes(title: str, desc_text: str, category: str = "") -> list[str]:
    blob = title + " " + desc_text[:400]
    found: list[str] = []
    m_rng = _SIZE_RANGE_RE.search(blob)
    if m_rng:
        a, b = m_rng.group(1).upper(), m_rng.group(2).upper()
        if a in _SIZE_RANGE_ORDER and b in _SIZE_RANGE_ORDER:
            ia, ib = _SIZE_RANGE_ORDER.index(a), _SIZE_RANGE_ORDER.index(b)
            if ia <= ib:
                found.extend(_SIZE_RANGE_ORDER[ia : ib + 1])
    if category == "footwear":      # "36-47" to caly zakres, a nie dwa rozmiary
        m_foot = _FOOT_RANGE_RE.search(_SIZE_MONEY_RE.sub(" ", blob))
        if m_foot:
            low, high = int(m_foot.group(1)), int(m_foot.group(3))
            if low < high:
                first = f"{low}.5" if m_foot.group(2) else str(low)
                last = [f"{high}.5"] if m_foot.group(4) else []
                return [first, *(str(n) for n in range(low + 1, high + 1)), *last]
    for seg in _SIZE_LIST_RE.findall(blob):
        seg_clean = _SIZE_MONEY_RE.sub(" ", seg)
        for tok in _SIZE_TOK_RE.findall(seg_clean):
            t = tok.upper().replace(",", ".")
            if t[0].isdigit() and category != "footwear":
                continue
            if t not in found:
                found.append(t)
    return found[:12]


def _extract_promo(title: str, desc_text: str) -> str:
    for blob in (title, desc_text[:500]):
        for m in _PROMO_RE.finditer(blob):
            raw = m.group(1).strip("-_")
            code = raw.upper()
            if len(code) < 3 or code in _PROMO_STOP or code.isdigit():
                continue
            # Wymagaj wielkich liter w oryginale albo cyfry w kodzie (eliminuje zwykle slowa z opisu).
            if raw == code or any(ch.isdigit() for ch in raw):
                return code
    return ""


def parse_rss(body: str, store: dict, fx: dict) -> list[Offer]:
    """Parsuje kanał RSS Pepper/MyDealz/Dealabs na ustandaryzowane obiekty Offer."""
    default_cur = store.get("currency", "PLN")
    offers: list[Offer] = []
    seen: set[str] = set()
    for block in _ITEM_RE.findall(body or ""):
        raw_title = _tag(block, "title")
        link = _tag(block, "link")
        if not raw_title or not link or link in seen or not link.startswith("https://") or conditional(raw_title):
            continue
        temp = None
        m_t = _TEMP_RE.match(raw_title)
        if m_t:
            temp = int(m_t.group(1))
            raw_title = raw_title[m_t.end():].strip()
        if temp is not None and temp < 30:
            continue
        merchant = ""
        price_raw = ""
        m_m = _MERCHANT_RE.search(block)
        if m_m:
            attrs = dict(_ATTR_RE.findall(m_m.group(1)))
            merchant = unescape(attrs.get("name", "")).strip()
            price_raw = unescape(attrs.get("price", "")).strip()
        desc_html = _tag(block, "description")
        desc_text = _clean_text(desc_html)
        brand = M.brand_of(raw_title, merchant)
        if not brand:
            continue
        val, cur = _parse_money(price_raw, default_cur)
        if not val:
            val, cur = _parse_money(raw_title, default_cur)
        if not val or val <= 0:
            continue
        rate = float(fx.get(cur) or fx.get(default_cur) or 1.0)
        price_pln = round(val * rate, 2)
        if not 5 <= price_pln < 2000:
            continue
        orig_pln = None
        m_orig = _ORIG_PRICE_RE.search(raw_title + " " + desc_text[:350])
        if m_orig:
            ov = float(m_orig.group(1).replace(",", "."))
            oc = m_orig.group(2)
            o_cur = cur
            if oc:
                oc_l = oc.lower()
                o_cur = "PLN" if oc_l in ("zł", "pln") else ("EUR" if oc_l in ("€", "eur") else "GBP")
            cand_orig = round(ov * float(fx.get(o_cur) or rate), 2)
            if cand_orig > price_pln * 1.1:
                orig_pln = cand_orig
        img = ""
        m_img = _MEDIA_RE.search(block) or _IMG_RE.search(desc_html)
        if m_img:
            img = unescape(m_img.group(1)).strip()
        promo = _extract_promo(raw_title, desc_text)
        cat = M.category_of(raw_title, _tag(block, "category"))
        sizes = _extract_sizes(raw_title, desc_text, cat)
        title_clean = raw_title[:160]
        seen.add(link)
        offer = Offer(
            store_id=store["id"],
            store_name=store["name"],
            title=title_clean,
            brand=brand,
            url=link,
            price_pln=price_pln,
            original_price_pln=orig_pln,
            currency=cur,
            raw_price=val,
            shipping_pln=0.0,
            image=img,
            sizes=sizes,
            category=cat,
            sku="",
            ptype=_tag(block, "category"),
            promo_code=promo or None,
        )
        offer.source_type = "rss"
        offer.merchant = merchant or urlsplit(store["url"]).netloc.removeprefix("www.")
        offer.hot_temp = temp
        offers.append(offer)
    return offers


def fetch_store(store: dict, fx: dict, max_pages: int = 1) -> tuple[list[Offer], str | None]:
    status, body = fetch(store["url"], timeout=12, fresh_ttl=600.0)
    if status != 200 or not body:
        return [], str(status)
    return parse_rss(body, store, fx), None

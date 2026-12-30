"""Jedna wspólna wycena oferty na podstawie cen w innych sklepach (Google Lens + strony sklepów + własny skan).

Zasady:
1. Najmocniejszy dowód to TEN SAM kod producenta, dostępny dziś w innym sklepie z wysyłką w Polsce.
2. Ceny z podglądu Google Lens są drugim źródłem. To mieszanka tego samego i podobnych modeli, dlatego zysk
   liczymy ostrożnie (blisko najniższej ceny), a ofertę skreślamy dopiero, gdy nie broni jej nawet cena typowa.
3. Podobny model wolno pokazać, ale nigdy nim nie wyceniamy, nie potwierdzamy i nie skreślamy oferty.
4. Bez sprawdzonej ceny oferta jest tylko przypuszczeniem (tier 'guess'), najwyżej klasa B."""
from __future__ import annotations

import re
import statistics

from . import match7
from .core import matching as M

HERO = frozenset({'Nike', 'Jordan', 'adidas'})
MAX_AGE = 259200            # trzy dni
AGREE = 1.6                 # dwie wyceny są zgodne, gdy różnią się najwyżej tyle razy
NEAR_LOW = 1.35             # podgląd Lens: nie liczymy drożej niż tyle razy najniższa znaleziona cena
SHOP_CUT, TYPICAL_CUT = 0.80, 0.74
TRAP_BELOW = 25
SURE_FROM = {True: 35, False: 40}      # od jakiego zysku oferta jest pewna: Nike/Jordan/adidas, inne marki
THIN_FROM = 20
FORUM_SHIPPING = 15         # promocja z forum nie podaje dostawy, więc wymagamy większego zapasu
FORUMS_ABROAD = frozenset({'mydealz.de', 'dealabs.com'})
SHIPS_HERE = re.compile(r'picksport|11\s?teamsports|amazon|sportspar|otrium|outlet46|mandm', re.I)
POLISH_COM = frozenset({'warsawsneakerstore.com', 'answear.com', 'r-gol.com', 'boozt.com', 'booztlet.com', 'sizeer.com', 'sklep.sizeer.com', 'futbolemotion.com'})
COMPARE_RE = re.compile(r'^(?:ceneo|skapiec|shopsy|allani|domodi|modago|glami|sklep\.antyradio)\.pl$')     # porównywarki powtarzają cudze ceny
# Ta sama firma pod dwoma szyldami. Jej druga cena nie jest niezależnym porównaniem.
SAME_SELLER = {'skstore.eu': 'warsawsneakerstore.com', 'queens.pl': 'footshop.pl', 'sportrabat.pl': 'sportspar.de', 'booztlet.com': 'boozt.com', '50style.pl': 'sizeer.com', 'sklep.sizeer.com': 'sizeer.com', 'otrium.com': 'otrium.pl', 'otrium.de': 'otrium.pl', 'mandmdirect.com': 'mandm.com', 'sportano.de': 'sportano.pl', 'modivo.de': 'modivo.pl', 'zalando.de': 'zalando.pl'}


def _num(raw) -> float:
    try:
        return max(0.0, float(raw or 0))
    except (TypeError, ValueError):
        return 0.0


def seller(url_or_host: str) -> str:
    raw = str(url_or_host or '').lower()
    dom = M.domain_of(raw if '://' in raw else 'https://' + raw + '/')
    return SAME_SELLER.get(dom, dom)


def agree(a: float, b: float) -> bool:
    return a > 0 and b > 0 and max(a, b) / min(a, b) <= AGREE


def _same_code(d: dict, entry: dict) -> bool:
    """Wpis ze sklepu jest dowodem, gdy sprawdzacz potwierdził kod. Starsze wpisy: tylko z kodem oferty w adresie."""
    sku = d.get('sku') or ''
    if not sku:
        return False
    brand = d.get('brand', '')
    url = str(entry.get('url') or '')
    name = str(entry.get('name') or '')
    if entry.get('code') and match7.norm_code(entry['code']) != match7.norm_code(sku):
        return False
    if not entry.get('live') and match7.conflicting_url_code(brand, sku, url):
        return False
    if match7.severe_garment_clash(name, url, d.get('garment', '')):
        return False
    if entry.get('match'):
        return entry['match'] == 'exact'
    # A tracking parameter may refer to a different colour than the product page.
    path = url.split('?', 1)[0].split('#', 1)[0]
    return match7.has_code(brand, sku, match7.url_text(path))


def shop_links(d: dict, rec: dict | None, now: int) -> list[dict]:
    """Strony innych sklepów z podziałem na ten sam towar ('exact') i podobny model ('similar')."""
    rec = rec or {}
    own = seller(d.get('url') or d.get('domain') or '')
    entries = [x for x in rec.get('live_stores') or [] if isinstance(x, dict)]
    if isinstance(rec.get('cheapest_live'), dict):
        entries.append(rec['cheapest_live'])
    out: dict[str, dict] = {}
    for e in entries:
        price, url = _num(e.get('price')), str(e.get('url') or '')
        host = seller(url) if url else seller(e.get('store', ''))
        at = int(e.get('at') or rec.get('checked_at') or rec.get('stamp') or 0)
        if price <= 0 or not url.startswith('https://') or not host or host == own or match7.second_hand(host):
            continue
        if e.get('in_stock') is False or not -300 <= now - at <= MAX_AGE:
            continue
        name = str(e.get('name') or '')
        if match7.dearer_set(name, d.get('title', '')):
            continue
        label_norm = M.norm(name + ' ' + match7.url_text(url))
        if match7.USED_RE.search(label_norm) or (match7.KIDS_RE.search(label_norm) and not match7.KIDS_RE.search(M.norm(d.get('title', '')))):
            continue
        if match7.severe_garment_clash(name, url, d.get('garment', '')):
            continue
        if not e.get('live') and d.get('sku') and match7.conflicting_url_code(d.get('brand', ''), d['sku'], url):
            continue
        kind = 'exact' if _same_code(d, e) else 'similar'
        if kind == 'similar' and match7.misfit(name, url, d.get('title', ''), d.get('garment', ''), d.get('gender', '')):
            continue
        row = dict(store=str(e.get('store') or host), price=round(price, 2), url=url, kind=kind, live=bool(e.get('live')), at=at)
        if e.get('why') in ('colour', 'other') and kind != 'exact':
            row['mismatch'] = e['why']
        if 'in_stock' in e and e['in_stock'] is None and e.get('why'):
            row['unavailable'] = True
        if e.get('via') == 'lens':
            row['via_lens'] = True
        previous, previous_at = _num(e.get('previous_price')), _num(e.get('previous_at'))
        if 0 < previous <= 2500 and previous != row['price'] and 0 < previous_at < at:
            row.update(previous_price=previous, previous_at=int(previous_at))
        if kind == 'exact' and not sells_in_poland(url):
            row['note'] = 'zagranica'
        rank = (kind != 'exact', not row['live'], row['price'])
        if host not in out or rank < out[host]['_r']:
            out[host] = dict(row, _r=rank)
    rows = sorted(out.values(), key=lambda x: x['_r'])
    return [{k: v for k, v in x.items() if k != '_r'} for x in rows]


def sells_in_poland(url: str) -> bool:
    """Cena z zagranicy nie mówi, za ile ten towar kupi klient w Polsce."""
    raw = str(url or '').lower()
    host = M.domain_of(raw if '://' in raw else 'https://' + raw + '/')
    path = raw.split('?')[0].split(host, 1)[-1]
    return host.endswith('.pl') or host in POLISH_COM or bool(re.search(r'/pl(?:[-_/]|$)', path))


def exact_prices(d: dict, links: list[dict]) -> dict[str, float]:
    """Najniższa potwierdzona cena tego samego kodu na każdego sprzedawcę w Polsce, bez sklepu z ofertą."""
    own = seller(d.get('url') or d.get('domain') or '')
    out: dict[str, float] = {}
    for x in links:
        if x['kind'] == 'exact' and x['live'] and sells_in_poland(x['url']):
            out[seller(x['url'])] = float(x['price'])
    if d.get('sku'):
        for p in d.get('peers') or []:
            host, price = seller(p.get('url', '')), _num(p.get('price'))
            if host != own and price > 0 and sells_in_poland(p.get('url', '')):
                out[host] = min(price, out.get(host, price))
    return out


def seen_prices(d: dict, links: list[dict]) -> dict[str, float]:
    """Cena przy tym samym kodzie widoczna w Google, ale strona sklepu nie dała się odczytać."""
    return {seller(x['url']): float(x['price']) for x in links
            if x['kind'] == 'exact' and not x['live'] and not x.get('unavailable') and sells_in_poland(x['url']) and not COMPARE_RE.search(seller(x['url']))}


def compare_low(links: list[dict]) -> float:
    """Porównywarka nie jest osobnym sklepem, ale jej niższa cena przy tym kodzie znaczy, że gdzieś jest taniej."""
    return min((float(x['price']) for x in links if x['kind'] == 'exact' and COMPARE_RE.search(seller(x['url']))), default=0.0)


def similar_low(links: list[dict]) -> float:
    """Najtańszy podobny nowy towar na odczytanej stronie sklepu w Polsce."""
    return min((float(x['price']) for x in links if x['kind'] == 'similar' and not x.get('mismatch') and x['live'] and sells_in_poland(x['url'])), default=0.0)


def same_low(rec: dict | None) -> float:
    """Najniższa cena tej samej rzeczy ze zdjęcia w znanym sklepie. Kupujący też ją znajdzie, więc ogranicza ostrożny zysk."""
    return min((_num(x.get('price')) for x in (rec or {}).get('stores') or []
                if x.get('same') and x.get('trusted') and _num(x.get('price')) > 0), default=0.0)


def lens_stats(rec: dict | None) -> tuple[float, float, str]:
    """(dolna cena, typowa cena, pewność) z podglądu Google Lens."""
    rec = rec or {}
    if rec.get('source') == 'code':
        return 0.0, 0.0, 'low'      # szukanie po kodzie: liczą się tylko sklepy z kodem, patrz exact_prices i seen_prices
    trusted = int(_num(rec.get('trusted_count')))
    plain = _num(rec.get('p25')) or _num(rec.get('low')) or _num(rec.get('median'))
    good = _num(rec.get('trusted_p25')) if trusted >= 2 else 0.0
    anchor = good or plain
    if not anchor:
        return 0.0, 0.0, 'low'
    med = (_num(rec.get('trusted_med')) if good else 0.0) or _num(rec.get('median')) or anchor
    med = max(med, anchor)
    conf = rec.get('confidence')
    if conf not in ('high', 'medium', 'low'):
        conf = 'medium' if _num(rec.get('count')) >= 3 and med / anchor <= 2.2 else 'low'
    if good and plain and not agree(good, plain):
        conf = 'low'
    if rec.get('source') == 'shopping_sku' and _num(rec.get('low')):
        anchor = min(anchor, _num(rec['low']))      # szukanie po kodzie: najniższa cena dotyczy tego modelu
    return anchor, med, conf


def other_code(d: dict, rec: dict | None) -> str:
    """Kod innego modelu, który Google najczęściej podaje przy tym zdjęciu. Pusty, gdy kody się zgadzają albo nie ma czego porównać."""
    rec = rec or {}
    votes = rec.get('sku_votes')
    if rec.get('source') != 'lens' or not d.get('sku') or not rec.get('sku') or (votes is not None and _num(votes) < 2):
        return ''
    brand = d.get('brand', '')
    style, colour = match7.split_code(brand, d['sku'])
    other, shade = match7.split_code(brand, rec['sku'])
    if style == other and not (colour and shade and colour != shade):
        return ''
    return str(rec['sku'])


def _strong_lens(rec: dict, anchor: float, med: float) -> bool:
    if _num(rec.get('same_count')) >= 3 and med / anchor <= AGREE:
        return True      # trzy sklepy z tą samą nazwą modelu przy tym samym zdjęciu
    return _num(rec.get('trusted_count')) >= 2 and _num(rec.get('count')) >= 4 and med / anchor <= AGREE


def value(d: dict, rec: dict | None, now: int, reserve: float = 0.1) -> dict:
    """Pola wyceny do dopisania do oferty. d musi mieć już basket_cost, est_mid, liquidity i est_grade."""
    rec = rec if isinstance(rec, dict) else None
    links = shop_links(d, rec, now)
    exact = exact_prices(d, links)
    seen = seen_prices(d, links)
    same = {**seen, **exact}
    lens_a, lens_m, lens_c = lens_stats(rec)
    conflict = other_code(d, rec)
    # A different variant cannot corroborate an otherwise weak SKU quote.
    stale_visual = bool(rec and rec.get('source') == 'lens' and rec.get('stamp')
                        and now - int(rec['stamp']) >= 86400)
    # A mixed visual aggregate cannot establish a resale price for this variant.
    if conflict or any(x.get('mismatch') for x in links):
        lens_c = 'low'
    if lens_c == 'low' and (exact or seen):
        lens_a, lens_m, lens_c = 0.0, 0.0, 'low'
    original = _num(d.get('original'))
    if lens_a and original > _num(d.get('price')) * 1.05 and lens_a > original * 1.25:
        lens_c = 'low'      # Lens pokazał droższy model: rynek nie może być wyraźnie droższy od ceny katalogowej
    elif lens_a and original > _num(d.get('price')) * 1.05:
        lens_a, lens_m = min(lens_a, original), min(lens_m, original)      # nowa rzecz nie jest warta więcej niż w katalogu
    lens_ok = lens_c in ('high', 'medium') and not stale_visual
    anchor = med = floor = 0.0
    conf = proof = ''
    if exact or len(seen) >= 2 or (seen and not lens_ok):
        low, typical = min(same.values()), statistics.median(same.values())
        low = min(low, compare_low(links) or low)
        together = lens_ok and agree(low, lens_a)
        anchor = min(low, lens_a) if together else low
        med = max(anchor, lens_m if together and len(same) < 2 else typical)
        conf = 'high' if exact and (len(same) >= 2 or together) else ('medium' if exact or len(seen) >= 2 else 'low')
        floor, proof = anchor, 'code'
    elif lens_a:
        anchor, med, conf, proof = lens_a, lens_m, lens_c, 'lens'
        floor = min(anchor, NEAR_LOW * (_num((rec or {}).get('low')) or anchor), same_low(rec) or anchor)
        if not d.get('sku') and not d.get('hype_line'):      # "Champion Bluza" bez kodu i modelu: kupujący wybierze najtańszą podobną
            floor = min(floor, similar_low(links) or floor)
    out = dict(shops=links[:12], exact_n=len(exact), seen_n=len(set(seen) - set(exact)), proof=proof, lens_confidence=conf,
               lens_anchor=round(anchor), lens_med=round(med), lens_resale=None, lens_resale_max=None, lens_profit=None, lens_profit_max=None, sure=False,
               clash=conflict if proof == 'lens' else '')
    hero = d.get('brand') in HERO
    cost = _num(d.get('basket_cost')) or _num(d.get('cost')) or _num(d.get('price'))
    rss = d.get('source_type') == 'rss'
    forum = FORUM_SHIPPING if rss else 0
    # Sklepy z niemieckiego i francuskiego forum zwykle nie wysyłają do Polski (np. adidas.de), więc to nie pewniak.
    abroad = rss and d.get('domain') in FORUMS_ABROAD and not SHIPS_HERE.search(d.get('merchant') or '')
    tier = 'guess'
    if anchor and cost:
        tier = 'thin'
        if conf in ('high', 'medium'):
            resale, top = (round(min(base * SHOP_CUT, med * TYPICAL_CUT)) for base in (floor, anchor))
            profit, best = (round(x * (1 - reserve) - cost, 2) for x in (resale, top))
            # Ogloszenie prywatne bez kodu: zdjecie nie powie, czy rzecz jest oryginalna i czy to na pewno ten model.
            # Inny kod w Google: to cena podobnej rzeczy, wiec oferta czeka na sprawdzenie po kodzie.
            sure = proof == 'code' or (not out['clash'] and d.get('source_type') != 'local' and (bool(d.get('sku')) or _strong_lens(rec or {}, anchor, med)))
            sure = sure and not abroad and not (proof == "lens" and stale_visual)
            out.update(lens_resale=resale, lens_resale_max=top, lens_profit=profit, lens_profit_max=best, sure=sure)
            if best < TRAP_BELOW:
                tier = 'thin' if out['clash'] or (proof == 'lens' and stale_visual) else 'trap'      # cena innego modelu nie skresla oferty
            elif profit >= SURE_FROM[hero] + forum and sure:
                tier = 'verified'
    out['tier'] = tier
    out['buy_grade'] = grade(d, tier, hero, out['lens_profit'])
    if out['clash']:
        out['buy_grade'] = 'C'
    if tier == 'trap':
        out['verdict'] = 'tight'
    elif tier == 'verified':
        out['verdict'] = 'hit50' if out['lens_profit'] >= 50 else 'basket'
    for flag, on in (('lens_verified', tier == 'verified'), ('lens_trap', tier == 'trap'),
                     ('lens_low_conf', bool(anchor) and conf == 'low')):
        if on:
            out[flag] = True
    checked = [x for x in links if x['kind'] == 'exact' and x['live'] and sells_in_poland(x['url'])]
    if checked:
        out['cheapest_live'] = dict(checked[0], in_stock=True)
    return out


def grade(d: dict, tier: str, hero: bool, profit: float | None = None) -> str:
    """A tylko dla ceny sprawdzonej w sklepach. Reszta najwyżej B."""
    est, liquid = d.get('est_grade') or 'C', d.get('liquidity') or 0
    if tier == 'trap':
        return 'C'
    if tier == 'verified':
        if liquid < 40:
            return 'C'
        sure_sizes = bool(d.get('sizes')) or d.get('source_type') == 'rss'
        return 'A' if liquid >= (54 if hero else 60) and sure_sizes and not d.get('kit') else 'B'
    if tier == 'thin' and profit is not None:
        return 'B' if profit >= THIN_FROM and liquid >= 48 else 'C'
    return 'B' if est in ('A', 'B') else 'C'

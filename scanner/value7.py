"""Cennik odsprzedaży. Dopasowania po samej nazwie służą wyłącznie do ręcznego porównania."""
import json
import math
import re
import time
from collections import defaultdict
from .core import matching as M
from .core.vinted import parse_catalog_items, _quantile_price, build_query, store_kind, is_new_condition
from .models import vinted_search_url
from .history7 import sizes, DAY
from .http import fetch, is_blocked

# Tylko kody wariantu, nigdy identyfikator sklepu, ogólny rdzeń ani sama nazwa serii.
CODES = {
    'Nike':r'(?:[A-Z]{2}\d{4}|\d{6})[- ]?\d{3}',
    'adidas':r'(?:[A-Z]{2}\d{4}|[A-Z]\d{5})',
    'Puma':r'\d{6}[-_ ]\d{2}',
    'New Balance':r'[A-Z]{1,3}\d{3,4}[A-Z]{2,4}',
    'Reebok':r'100\d{6}',
    'Converse':r'[A-Z]\d{5}C',
    'Under Armour':r'\d{7}[- ]\d{3}',
    'The North Face':r'(?:NF)?0A[A-Z0-9]{4,8}',
    'Salomon':r'L[C4]\d{6,7}',
    'Carhartt WIP':r'I0\d{5,6}',
    'Tommy Hilfiger':r'(?:MW|WW|DM|DW|KB|KG|UM|UW)0[A-Z]{2}\d{5}',
    'Calvin Klein':r'(?:J30J|J20J|K10K|K20K|LV04)\d{5,6}',
    'Vans':r'VN0[A-Z0-9]{5,8}',
    'Asics':r'\d{4}[A-Z]\d{3}',
    'Lacoste':r'(?:TH|SH|PH|BH|XH|CH|EF|PF|SF)\d{4}',
    'Lyle & Scott':r'(?:TS|ML|JK|SH|KN)\d{3,4}[A-Z]{1,3}(?:-[A-Z0-9]{2,5})?',
    'Dickies':r'(?:\d{5}[- ]\d{5}|DK0A[A-Z0-9]{4,8})',
    'Ellesse':r'SH[A-Z]\d{5}',
    'Fila':r'F[A-Z]{2}\d{4}',
    'Kappa':r'3[01][A-Z0-9]{5}',
}
CODES['Jordan'] = CODES['Nike']
COLORS = {'black':'black schwarz czarn noir nero', 'white':'white weiss bial blanc bianco',
          'red':'red rot czerwon scarlet rouge', 'blue':'blue blau niebies granat navy',
          'green':'green grun zielon', 'pink':'pink rozow', 'yellow':'yellow zol',
          'grey':'grey gray grau szar', 'brown':'brown brazow', 'purple':'purple fiolet'}


def codes(brand, value):
    if brand not in CODES:
        return set()
    hits = re.findall(r'(?<![A-Z0-9])('+CODES[brand]+r')(?![A-Z0-9])',value.upper())
    return {re.sub('[-_ ]','',x) for x in hits}


def code(o):
    # MandM ma wewnętrzne kody towaru. Nie wolno ich traktować jak kodów producenta.
    src = o.title+' '+o.sku
    if 'mandm.com' not in o.url:
        src += ' '+o.url.split('?')[0]
    matches = codes(o.brand,src)
    if len(matches) != 1:
        return ''
    return next(iter(matches))


def search(o):
    sku = code(o)
    if sku and o.brand in ('Nike','Jordan','Under Armour'):
        sku = sku[:-3]+'-'+sku[-3:]
    elif sku and o.brand == 'Puma' and len(sku) == 8 and sku.isdigit():
        sku = sku[:-2]+'-'+sku[-2:]
    return (o.brand+' '+sku) if sku else build_query(o.brand,o.title)


def colors(title):
    words = M.norm(title).split()
    return {c for c,toks in COLORS.items() if any(
        w==tok or (tok in ('czarn','bial','czerwon','granat','niebies','zielon','rozow','szar','fiolet','brazow') and w.startswith(tok))
        for w in words for tok in toks.split())}


def groups(o, items):
    key = code(o)
    out = defaultdict(list)
    if not key:
        return {}
    seen = set()
    palette = colors(o.title)
    valid = set(sizes(o))
    if not valid:
        return {}
    for it in items:
        title = it['title']
        if (not it.get('id') or it['id'] in seen or codes(o.brand,title)!={key}
                or M.brand_of('',it.get('brand','')) != o.brand):
            continue
        if re.search(r'\b(replika|fake|zestaw|pudelko|box|junior|dziec\w*|kids|uszkodz\w*)\b',M.norm(title)):
            continue
        other = colors(title)
        if palette and other and palette!=other:
            continue
        kind = store_kind(o.title,o.category)
        other_kind = store_kind(title,'')
        if kind and other_kind and kind!=other_kind:
            continue
        size = M.clean_size_token(it.get('size','')).upper().replace(',','.').removeprefix('EU ').strip()
        if size not in valid:
            continue
        cond = M.norm(it.get('condition','')).strip()
        if not cond:
            continue
        if re.search(r'\b(nie|not|uzywan\w*|used)\b',cond):
            continue
        if is_new_condition(cond):
            label = 'no_tag' if ('bez' in cond or 'without' in cond) else 'tag'
        elif 'bardzo dobr' in cond or 'very good' in cond:
            label = 'used'
        else:
            continue
        if 1 <= it['price'] < 10000:
            out[label,size].append(it['price'])
            seen.add(it['id'])
    chosen={}
    for (label,size),vals in out.items():
        if len(vals)<3:
            continue
        p=round(_quantile_price(vals,.25),2)
        if label not in chosen or p<chosen[label][0]:
            chosen[label]=[p,len(vals),size]
    return chosen


def economics(cost, target, reserve, quotes):
    comparable = [v[0] for k,v in quotes.items() if k in ('tag','no_tag') and v[1]>=3]
    ref = min(comparable) if comparable else None
    return dict(ref=ref, profit=round(ref*(1-reserve)-cost,2) if ref else None,
                needed=math.ceil((cost+target)/(1-reserve)-1e-8))


PREMIUM_BRANDS = {
    'Carhartt WIP', 'The North Face', 'Ralph Lauren', 'Patagonia', 'Salomon', 'Lacoste',
    'Tommy Hilfiger', 'Calvin Klein', "Levi's", 'Dickies', 'Hugo Boss', 'Diesel',
    'Napapijri', 'Helly Hansen', 'Stüssy', "Arc'teryx", 'Champion', 'Lyle & Scott',
    'Fred Perry', 'Gant', 'EA7', 'Timberland', 'Jordan',
}
HYPE_SUBLINE_RE = re.compile(r'\b(?:tech fleece|acg|nike sb|firebird|originals|terrex|reverse weave|premium|gore ?tex)\b')
GARMENT_RULES = (
    ('jacket', re.compile(r'\b(?:kurtk\w*|plaszcz\w*|jacke\w*|jacket\w*|coat|parka|windbreaker|bomber|anorak|softshell|kamizel\w*|bezrekaw\w*|gilet|vest|weste|puchow\w*)\b')),
    ('shorts', re.compile(r'\b(?:szort\w*|spodenk\w*|shorts?|bermud\w*)\b')),
    ('tee', re.compile(r'\b(?:koszul\w*|t ?shirt\w*|tee|polo|bluzk\w*|top|tank|longsleeve|singlet|jersey|trikot)\b')),
    ('hoodie', re.compile(r'\b(?:bluz(?:a|y|e|ie|o)?|hood\w*|sweatshirt\w*|polar\w*|fleece|swet\w*|pullover|crewneck|crew neck|cardigan|kardigan|track ?top)\b')),
    ('pants', re.compile(r'\b(?:spodn\w*|jogger\w*|jeans\w*|dres\w*|track ?pant\w*|tracksuit|hose\w*|trouser\w*|pants?|chinos?|cargo)\b')),
)
# Orientacyjne przedzialy Vinted PL (low, mid, high, realny_cel_zysku) skalibrowane z data/vinted_prices.json.
VINTED_BANDS = {
    ('tee', False): (40, 58, 80, 25),
    ('tee', True): (70, 100, 145, 35),
    ('shorts', False): (45, 70, 95, 25),
    ('shorts', True): (80, 115, 160, 40),
    ('pants', False): (90, 125, 165, 50),
    ('pants', True): (135, 185, 250, 50),
    ('hoodie', False): (95, 135, 175, 50),
    ('hoodie', True): (150, 205, 280, 50),
    ('jacket', False): (145, 210, 290, 70),
    ('jacket', True): (220, 310, 450, 70),
    ('shoe', False): (145, 195, 260, 80),
    ('shoe', True): (200, 280, 390, 80),
    ('other', False): (55, 80, 115, 30),
    ('other', True): (90, 130, 185, 45),
}


def garment_of(title, ptype='', category='apparel'):
    if category == 'footwear':
        return 'shoe'
    t = M.norm(title + ' ' + ptype)
    for kind, pat in GARMENT_RULES:
        if pat.search(t):
            return kind
    return 'other'


TOP_SPORT_BRANDS = {'Nike', 'Jordan', 'adidas'}
VINTED_BANDS_TOP_SPORT = {
    'tee': (50, 72, 105, 25),
    'shorts': (55, 82, 115, 30),
    'pants': (105, 145, 195, 50),
    'hoodie': (115, 160, 215, 50),
    'jacket': (165, 240, 340, 70),
    'shoe': (165, 225, 310, 80),
    'other': (65, 95, 135, 35),
}


def market_realism(garment, brand, title, price, fee, free_threshold, shipping_unknown, reserve=0.1):
    """Realna oplacalnosc odsprzedazy na Vinted PL (pojedynczo i w paczce 4 szt.)."""
    hype = bool(HYPE_SUBLINE_RE.search(M.norm(title)))
    premium = brand in PREMIUM_BRANDS or hype
    if brand in TOP_SPORT_BRANDS and not hype and brand != 'Jordan':
        low, mid, high, cat_goal = VINTED_BANDS_TOP_SPORT.get(garment, VINTED_BANDS[('other', False)])
    else:
        low, mid, high, cat_goal = VINTED_BANDS.get((garment, premium), VINTED_BANDS[('other', False)])
    if shipping_unknown:
        basket_fee = 0.0
    elif free_threshold and price * 4 >= free_threshold:
        basket_fee = 0.0
    else:
        basket_fee = round(fee / 4.0, 2)
    basket_cost = round(price + basket_fee, 2)
    est_mid = round(mid * (1 - reserve) - basket_cost, 2)
    est_high = round(high * (1 - reserve) - basket_cost, 2)
    if est_mid >= 50:
        verdict = 'hit50'
    elif est_mid >= 20:
        verdict = 'basket'
    else:
        verdict = 'tight'
    return dict(garment=garment, cat_goal=cat_goal, band=[low, mid, high],
                basket_fee=basket_fee, basket_cost=basket_cost,
                est_mid=est_mid, est_high=est_high, verdict=verdict)


def lookup(db, candidates, budget, now, interval=1.5):
    """Jedno wspólne wyszukanie stanu i rozmiaru. Bez ponawiania po odmowie."""
    blocked = db.execute("SELECT 1 FROM limits WHERE domain='vinted.pl' AND until>?",(now,)).fetchone()
    stats = {'queries':0,'blocked':int(bool(blocked)),'priced':0}
    last = 0
    for o,d in candidates:
        if not d['sku'] or not sizes(o):
            continue
        key = search(o)
        row = db.execute('SELECT stamp,payload FROM quotes WHERE ref=?',(key,)).fetchone()
        if (not row or now-row[0]>DAY) and not blocked and stats['queries']<budget:
            time.sleep(max(0,interval-(time.monotonic()-last)))
            status,body = fetch(vinted_search_url(key,False),timeout=10,retries=0,use_cache=False)
            last=time.monotonic()
            stats['queries']+=1
            if is_blocked(status):
                blocked=True
                stats['blocked']=1
                with db:
                    db.execute("INSERT OR REPLACE INTO limits VALUES('vinted.pl',?)",(now+12*3600,))
            elif status==200:
                listings=parse_catalog_items(body)
                if listings:
                    row=(now,json.dumps(listings,ensure_ascii=False))
                    with db:
                        db.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?)',(key,*row))
        if row and now-row[0] <= 2*DAY:
            d['quotes'] = groups(o,json.loads(row[1]))
            if d['quotes']:
                d['quote_at']=row[0]
                stats['priced']+=1
    return stats


def google_lookup(db, candidates, now, max_daily=90):
    """Opcjonalna darmowa weryfikacja cen przez Google Custom Search API (100/dzień).
    Działa tylko po ustawieniu zmiennych GOOGLE_CSE_KEY i GOOGLE_CSE_CX. Cache 7 dni."""
    import os
    from urllib.parse import urlencode
    key, cx = os.environ.get('GOOGLE_CSE_KEY','').strip(), os.environ.get('GOOGLE_CSE_CX','').strip()
    if not key or not cx:
        return 0
    day_key = 'gcse_' + time.strftime('%Y%m%d', time.gmtime(now))
    row = db.execute('SELECT v FROM meta WHERE k=?', (day_key,)).fetchone()
    used = int(row[0]) if row else 0
    hits = 0
    for o, d in candidates:
        if used >= max_daily or not d.get('sku') or d.get('market'):
            continue
        q = search(o)
        cache_k = 'gcse:' + q
        cached = db.execute('SELECT stamp,payload FROM quotes WHERE ref=?', (cache_k,)).fetchone()
        if cached and now - cached[0] <= 7 * DAY:
            vals = json.loads(cached[1])
        else:
            url = 'https://www.googleapis.com/customsearch/v1?' + urlencode(dict(key=key, cx=cx, q=q + ' cena', num=5, gl='pl', hl='pl'))
            st, body = fetch(url, timeout=8, retries=0, use_cache=False)
            used += 1
            with db:
                db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (day_key, str(used)))
            if st != 200:
                if st in (403, 429):
                    break
                continue
            vals = []
            try:
                items = json.loads(body).get('items') or []
            except ValueError:
                items = []
            sku_norm = re.sub(r'[-_ ]', '', d['sku']).upper()
            for it in items:
                blob = (it.get('title','') + ' ' + it.get('snippet',''))
                if d['brand'].lower() not in blob.lower() or sku_norm not in re.sub(r'[-_ ]', '', blob).upper():
                    continue
                for m in re.findall(r'(\d{2,4}[.,]\d{2})\s*(?:zł|PLN)', blob):
                    p = float(m.replace(',', '.'))
                    if 15 <= p < 5000:
                        vals.append(p)
            with db:
                db.execute('INSERT OR REPLACE INTO quotes VALUES(?,?,?)', (cache_k, now, json.dumps(vals)))
        if len(vals) >= 2:
            vals.sort()
            d['market'] = round(vals[len(vals)//2], 2)
            d['competitors'] = max(d.get('competitors', 0), len(vals))
            hits += 1
    return hits

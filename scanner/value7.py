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

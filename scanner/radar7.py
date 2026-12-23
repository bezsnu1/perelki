"""Oddzielny ranking okazji i odsprzedaży. Rabat katalogowy nie jest wyceną."""
import re
import statistics
import time
from urllib.parse import urlsplit
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from .core import matching as M
from .core.vinted import store_kind, build_query
from .models import vinted_search_url
from .history7 import url_key, uid, sizes
from . import value7
from .connectors import outlets, html

BRAND_SHOPS = {'adidas.pl','nike.com','reebok.eu','puma.com','newbalance.pl','converse.pl'}
BAD = re.compile(r'\b(?:niemowl\w*|kinder\w*|jugend\w*|madchen\w*|jungen\w*|chlopie\w*|dziewcz\w*|dziec\w*|mlodziez\w*|junior\w*|kids?|boys?|girls?|baby|infant|toddler|youth|yth|bambin[oa]|enfant|juniores|y nk|b nk|g nk|b fl|g fl|jr|socks?|skarp\w*|crew 1p|crew 3p|crew 6p|3 pack|6 pack|rekawiczki|bikini|kapielowki|slipy|majtki|bielizna|plecak|czapka|boxer|backpack|underwear|bra|biustonosz|baselayer|base layer|kompresyjn\w*|compression|sporttight\w*|tights?|leggings?|capri|radlerhose|bluzk\w*|b ware|trainingsmatte|fitnessmatte|122 128|128 137|137 147|147 158|158 170)\b')
CLOTH = re.compile(r'\b(?:tee|t ?shirt\w*|koszul\w*|jack\w*|kurt\w*|spodn\w*|jogger\w*|dres\w*|hood\w*|sweatshirt\w*|shorts?|szorty|pants?|shirts?|pol[o]|top|bluz(?:a|y|e|ie|o)?|polar\w*|fleece|swet\w*|jeans|tracksuit|kamizel\w*|west[e]|hose|trouser\w*|crewneck|windbreaker|pullover|bomber)\b')
SHOE = re.compile(r'\b(?:shoes?|schuh\w*|obuwie|buty|sneakers\w*|klapki|boots?|sandaly|trampki|korki|trainers|adidasy|laczki)\b')
KIDS_SZ_RE = re.compile(r'(?:122|128|137|140|147|152|158|164|170|\bCM\b|\bYTH\b|\bJR\b)', re.I)
MEN_RE = re.compile(r'\b(?:mesk\w*|mezczyzn\w*|herren|men|mens|homme|uomo|hombre|dla niego)\b')
WOMEN_RE = re.compile(r'\b(?:damsk\w*|kobiet\w*|damen|women|womens|femme|donna|mujer|dla niej)\b')
LIQUID_SIZES = {'S','M','L','XL','28','29','30','31','32','33','34','36','38','39','40','41','42','43','44','45','46'}
KIT_RE = re.compile(r'\b(?:replica|replic[ak]|trikot|jersey|club kit|teamwear|heimtrikot|auswarts|auswartstrikot|domow[ae]|wyjazdow[ae]|spanien|spain|deutschland|dfb|fef|arsenal|chelsea|bayern|juventus|barcelona|real madrid|inter milan|ac milan|manchester)\b')


def gender_of(o, store_url=''):
    t = M.norm(o.title + ' ' + o.url.split('?')[0].replace('/', ' ') + ' ' + store_url.split('?')[0].replace('/', ' '))
    has_w = bool(WOMEN_RE.search(t))
    has_m = bool(MEN_RE.search(t))
    if has_m and not has_w:
        return 'm'
    if has_w and not has_m:
        return 'w'
    return 'u'


def eligible(o,store,blacklist):
    u=urlsplit(o.url)
    dom=M.domain_of(o.url)
    if (u.scheme!='https' or u.username or not u.path.strip('/') or dom!=M.domain_of(store['url'])
            or url_key(o.url)==url_key(store['url']) or o.out_of_stock or not 1<=o.price_pln<100000):
        return False
    # Duński skateshop thebossshop.dk sprzedaje własną linię "The Boss" (to nie Hugo Boss).
    if dom=='thebossshop.dk' and o.brand=='Hugo Boss' and 'hugo' not in M.norm(o.title):
        return False
    label=M.norm(o.title+' '+o.ptype)
    if BAD.search(label) or M.junk_reason(o.title,o.ptype,blacklist,o.url):
        return False
    if o.sizes and any(KIDS_SZ_RE.search(str(s)) for s in o.sizes):
        return False
    if SHOE.search(label):
        o.category='footwear'
    if o.category=='apparel' and not (CLOTH.search(label) or M.is_apparel_text(o.title)):
        return False
    return not M.only_kids_sizes(o.sizes,o.category)


def pct(old, price):
    return round(100*(1-price/old),1) if old and old>0 else None


def classify(o, hist, market, variant, cfg):
    """Sygnały niezależne od Vinted. Porównujemy obserwacje tego samego wariantu."""
    price=o.price_pln
    disc=o.discount_pct
    shoe=o.category=='footwear'
    signals=[]
    drop=hist.get('drop',0)
    market_drop=pct(market,price) or 0
    size_drop=pct(variant,price) or 0
    low=pct(o.omnibus_pln,price)
    if drop>=45:
        signals.append('Nagły spadek')
    elif drop>=20:
        signals.append('Spadek w historii')
    if market_drop>=50:
        signals.append('Taniej niż w innych sklepach')
    if size_drop>=55:
        signals.append('Różnica rozmiarów')
    if low is not None and low>=50:
        signals.append('Poniżej minimum sklepu')
    if (hist.get('low_drop') or 0)>=35 and drop>0:
        signals.append('Nowe minimum')
    if o.promo_price_pln and 0<o.promo_price_pln<price and o.promo_discount_pct>=60:
        signals.append('Sprawdź kod')
    alarm=drop>=60 or market_drop>=65 or size_drop>=65 or (disc>=80 and (low is None or low>=50))
    prior=getattr(o,'list_previous',None)
    if prior and (pct(prior,price) or 0)<35 and max(drop,market_drop,size_drop,(low or 0))<50:
        alarm=False
    if shoe:
        if max(disc,drop,market_drop,size_drop) < cfg['shoe_min_discount'] or price>250:
            return None
        if low is not None and low<40 and max(drop,market_drop,size_drop)<60:
            return None
    else:
        g_type=value7.garment_of(o.title,o.ptype,o.category)
        prem=o.brand in value7.PREMIUM_BRANDS or bool(value7.HYPE_SUBLINE_RE.search(M.norm(o.title)))
        cap={'jacket':175,'hoodie':135 if prem else 115,'pants':125 if prem else 105,
             'shorts':95 if prem else 75,'tee':85 if prem else 65}.get(g_type,cfg['apparel_max'])
        if price>cap and not (alarm and price<=max(150,cap+30)):
            return None
    if not signals and disc<55 and not alarm:
        return None
    if alarm and not signals:
        signals.append('Głęboka przecena katalogowa')
    score=(30 if o.brand in cfg['priority'] else 0)+(24 if o.brand in ('Nike','Jordan','adidas') else 0)
    score+=min(100,max(0,disc,drop,market_drop,size_drop))*.55
    score+=18*(drop>=25)+10*(drop>=45)+15*(market_drop>=50)+10*(size_drop>=55)
    if prior and (pct(prior,price) or 0)<25:
        score-=15
    if low is not None and low<15:
        score-=20
    if not shoe and price<=70:
        score+=8
    if not shoe and re.search(r'\b(?:hood\w*|bluz\w*|tee|t ?shirt\w*|sweat\w*|jogger\w*|dres\w*|fleece|spodn\w*|kurt\w*)\b',M.norm(o.title)):
        score+=10
    if KIT_RE.search(M.norm(o.title)):
        score-=22
    return dict(signals=signals,radar=alarm,score=round(score,1))


def rank(d):
    return (d['shoe'],not d['target_ok'],-d['score'],not d['radar'],d['cost'],d['id'])


def verify(pairs, stores, fx, fast):
    buckets=defaultdict(list)
    for o,d in pairs:
        conn=stores[o.store_id]['connector']
        if conn in ('mandm','sportspar') or (conn=='html' and not fast and o.currency=='PLN'):
            buckets[d['domain']].append((o,d))
    def visit(group):
        for i,(o,d) in enumerate(group):
            if i:
                time.sleep(1)
            kind=stores[o.store_id]['connector']
            try:
                if kind=='html':
                    html.enrich_product_page(o,timeout=6)
                    state='sold' if o.out_of_stock else 'unknown'
                else:
                    state=outlets.verify(o,kind,fx[o.currency])
                d['check']=state
                if state in ('403','429','401'):
                    break
            except (ValueError,TypeError,KeyError,IndexError):
                d['check']='unknown'
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(visit,[g[:(8 if fast else 22)] for g in list(buckets.values())[:16]]))


def evaluate(offers, histories, stores, cfg, rules, db, fx, now, budget, fast=False, online=True):
    bl=M.compile_blacklist(rules['blacklist_substrings'],rules['blacklist_words'],rules.get('blacklist_exceptions',[]))
    market=defaultdict(dict)
    variants=defaultdict(list)
    keep=[]
    for o in offers:
        store=stores[o.store_id]
        if not eligible(o,store,bl):
            continue
        dom=M.domain_of(o.url)
        c=value7.code(o)
        if c:
            key=(o.brand,c,o.category)
            market[key][dom]=min(o.price_pln,market[key].get(dom,float('inf')))
        if sizes(o):
            variants[url_key(o.url)].append(o)
        keep.append((o,dom,c))
    multiplicity=Counter(url_key(o.url) for o,_,_ in keep)
    pairs=[]
    for o,dom,c in keep:
        other=[p for k,p in market.get((o.brand,c,o.category),{}).items() if k!=dom] if c else []
        median=round(statistics.median(other),2) if len(other)>=2 else None
        others=[p.price_pln for p in variants[url_key(o.url)] if p is not o and
                set(sizes(p)).isdisjoint(sizes(o)) and c and c==value7.code(p)]
        hist=histories.get(id(o),{})
        variant=min(others,default=None)
        cand=classify(o,hist,median,variant,cfg)
        if not cand:
            continue
        key=url_key(o.url)
        if multiplicity[key]>1:
            key+='|'+'|'.join(sizes(o))
        pairs.append((o,dict(cand,id=uid(key),domain=dom,store_id=o.store_id,brand=o.brand,
              title=o.title,url=o.url,price=o.price_pln,original=o.original_price_pln,
              previous=getattr(o,'list_previous',None),history=hist,market=median,competitors=len(other),
              variant=variant,shoe=o.category=='footwear',quotes={},check='unknown',stamp=now,
              seller='Sklep marki' if dom in BRAND_SHOPS else ('Deklaracja sklepu' if dom=='mandm.com' else 'Sprawdź sprzedawcę'),
              promo=o.promo_code,promo_price=o.promo_price_pln,promo_min=o.promo_min_cart_pln)))
    pairs.sort(key=lambda t:(t[1]['shoe'],-t[1]['score']))
    if online:
        verify(pairs,stores,fx,fast)
    valid=[]
    rejected=[]
    for o,d in pairs:
        if d['check'] in ('sold','changed'):
            rejected.append(d['id'])
            continue
        if M.only_kids_sizes(o.sizes,o.category):
            continue
        st=stores[o.store_id]
        free=st.get('free_from')
        threshold=round(free*fx[st['currency']],2) if free else None
        base_fee=round(st.get('shipping_to_pl',0)*fx[st.get('shipping_currency') or st['currency']],2)
        free_shipping=bool(threshold and o.price_pln>=threshold)
        fee=0 if free_shipping else base_fee
        token=sizes(o)
        discount=classify(o,d['history'],d['market'],d['variant'],cfg)
        if not discount:
            continue
        d.update(discount)
        d.update(sku=value7.code(o),gender=gender_of(o,st['url']),
                 sizes=token,discount=o.discount_pct,omnibus=o.omnibus_pln,fee=fee,free=threshold,
                 cost=round(o.price_pln+fee,2),image=o.image,query=value7.search(o),
                 broader=build_query(o.brand,o.title),shipping_unknown=not fee and not free_shipping,
                 vinted=vinted_search_url(value7.search(o),False,store_kind(o.title,o.category)))
        valid.append((o,d))
    stats=value7.lookup(db,valid,budget if online else 0,now,rules['vinted']['min_interval_seconds'])
    if online and not fast:
        stats['google']=value7.google_lookup(db,valid,now)
    items=[]
    for o,d in valid:
        goal=cfg['shoe_min_profit'] if d['shoe'] else cfg['target']
        d.update(value7.economics(d['cost'],goal,cfg['buffer'],d['quotes']))
        g_type=value7.garment_of(o.title,o.ptype,o.category)
        real=value7.market_realism(g_type,d['brand'],d['title'],d['price'],d['fee'],d['free'],d['shipping_unknown'],cfg['buffer'])
        d.update(real)
        d['goal']=goal
        if d['shipping_unknown']:
            d['profit']=None
        d['target_ok']=d['profit'] is not None and d['profit']>=goal and bool(d['sizes'])
        if d['shoe'] and d['profit'] is not None and not d['target_ok']:
            continue
        sz_set=set(d['sizes'])
        has_liquid=bool(sz_set&LIQUID_SIZES)
        only_extreme=bool(sz_set) and not has_liquid
        d['score']+=10*(d['check']=='confirmed')+9*has_liquid-18*only_extreme-10*(not sz_set)
        d['score']+=24*(real['verdict']=='hit50')+6*(real['verdict']=='basket')-26*(real['verdict']=='tight')
        if d['target_ok']:
            d['score']+=min(d['profit'],150)*.2
        d['score']-=12*d['shipping_unknown']+min(16,real['basket_fee']*.5)
        items.append(d)
    stats['_rejected']=rejected
    return sorted(items,key=rank),stats

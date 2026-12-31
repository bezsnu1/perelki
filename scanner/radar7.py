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
from .connectors import deals_rss, outlets, html

BRAND_SHOPS = {'adidas.pl','nike.com','reebok.eu','puma.com','newbalance.pl','converse.pl'}
BAD = re.compile(
    r'\b(?:niemowl\w*|kinder\w*|jugend\w*|madchen\w*|jungen\w*|chlopie\w*|dziewcz\w*|dziec\w*|'
    r'mlodziez\w*|junior\w*|kids?|boys?|girls?|baby|infant|toddler|youth|yth|bambin[oa]|enfant|'
    r'juniores|y nk|b nk|g nk|b fl|g fl|jr|socks?|skarp\w*|crew 1p|crew 3p|crew 6p|3 pack|6 pack|'
    r'rekawiczki|bikini|kapielowki|badehose|schwimm\w*|rashguard|slipy|majtki|bielizna|plecak|'
    r'czapka|boxer|backpack|underwear|bra|biustonosz|baselayer|base layer|kompresyjn\w*|'
    r'compression|sporttight\w*|tights?|leggings?|leggins\w*|capri|radlerhose|bluzk\w*|b ware|'
    r'trainingsmatte|fitnessmatte|high visibility|hi ?vis|sicherheitsweste|warnweste|'
    r'odblaskow\w*|trainingsleibchen|leibchen|znacznik\w*|szalik|komin|opaska|getry|'
    r'ochraniacz\w*|poncho|maseczk\w*|short sleeve hood\w*|badeschlappen|klapki|flip ?flop\w*|spodnic\w*|skirt|sukienk\w*|dress|'
    r'sac a dos|sedziowsk\w*|122 128|128 137|137 147|147 158|158 170)\b'
)
SHORT_SLEEVE_HOODIE_RE = re.compile(r'(?:bluz\w*.{0,45}krotki\w*\s+rekaw\w*|krotki\w*\s+rekaw\w*.{0,45}bluz\w*)')
CLOTH = re.compile(r'\b(?:tee|t ?shirt\w*|koszul\w*|jack\w*|kurt\w*|spodn\w*|jogger\w*|dres\w*|hood\w*|sweatshirt\w*|shorts?|szorty|pants?|shirts?|pol[o]|top|bluz(?:a|y|e|ie|o)?|polar\w*|fleece|swet\w*|jeans|tracksuit|kamizel\w*|west[e]|hose|trouser\w*|crewneck|windbreaker|pullover|bomber|track ?tops?)\b')
SHOE = re.compile(r'\b(?:shoes?|schuh\w*|obuwie|buty|sneakers\w*|klapki|boots?|sandaly|trampki|korki|trainers|adidasy|laczki)\b')
# Wzrost dziecka w tytule ('na 158 cm', 'rozm. 152'), nawet gdy sklep podaje dorosly rozmiar S.
KIDS_CM_RE = re.compile(r'\b(?:(?:8[06]|9[28]|1[0-5]\d|16[0-4]) ?cm|(?:rozm\w*|roz|wzrost\w*|size|gr) (?:8[06]|9[28]|1[0-5]\d|16[0-4]))\b')
LETTER_SZ_RE = re.compile(r'(?:\d?X{0,3}[SL]|M)')
KIDS_SZ_RE = re.compile(r'(?:\b(?:122|128|137|140|147|152|158|164|170)\b|\b(?:8[06]|9[28]|1[0-6]\d|170)\s*cm\b|\bYTH\b|\bJR\b)', re.I)
MEN_RE = re.compile(r'\b(?:mesk\w*|mezczyzn\w*|herren|men|mens|homme|uomo|hombre|dla niego)\b')
WOMEN_RE = re.compile(r'\b(?:damsk\w*|kobiet\w*|damen|women|womens|femme|donna|mujer|dla niej)\b')
LIQUID_SIZES = {'S','M','L','XL','28','29','30','31','32','33','34','36','38','39','40','41','42','43','44','45','46'}
KIT_RE = re.compile(r'\b(?:replica|replic[ak]|trikot|jersey|club kit|teamwear|heimtrikot|auswarts|auswartstrikot|domow[aey]|wyjazdow[aey]|spanien|spain|deutschland|dfb|fef|ffr|rugby|arsenal|chelsea|bayern|juventus|barcelona|real madrid|atletico|madryt|psg|liverpool|borussia|bvb|legia|inter milan|ac milan|manchester)\b')

# 'Single jersey' to nazwa dzianiny, a nie koszulka klubowa.
JERSEY_FABRIC_RE = re.compile(
    r'\b(?:single|double|french|interlock|cotton|soft|heavy|t ?shirt) jersey\b|'
    r'\bjersey (?:pants?|joggers?|shorts?|tee|t ?shirts?|crew|hood\w*|track|fabric|dress|knit|easy|spodn\w*|szort\w*)\b')


def is_kit(label):
    """Stroj klubu albo reprezentacji (tekst po M.norm)."""
    return bool(KIT_RE.search(JERSEY_FABRIC_RE.sub(' ', label)))


def unwanted(label):
    """Rzecz dziecieca, bielizna, dodatki itp. (tekst po M.norm)."""
    return bool(BAD.search(label) or SHORT_SLEEVE_HOODIE_RE.search(label) or KIDS_CM_RE.search(label))


def category_for(label, szs, category):
    """Obuwie czy odziez. Rozmiary literowe przy slowie odziezowym rozstrzygaja ('X Moon Boot Tracktop' L/XL)."""
    letters = [str(s).upper().split('/')[0].strip() for s in szs or [] if s]
    if letters and all(LETTER_SZ_RE.fullmatch(s) for s in letters) and (CLOTH.search(label) or not SHOE.search(label)):
        return 'apparel'
    return 'footwear' if SHOE.search(label) else category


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
    if unwanted(label) or M.junk_reason(o.title,o.ptype,blacklist,o.url):
        return False
    if o.sizes and any(KIDS_SZ_RE.search(str(s)) for s in o.sizes):
        return False
    o.category=category_for(label,o.sizes,o.category)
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
    if low is not None and low>=45:
        signals.append('Poniżej minimum sklepu')
    if (hist.get('low_drop') or 0)>=35 and drop>0:
        signals.append('Nowe minimum')
    if o.promo_price_pln and 0<o.promo_price_pln<price and o.promo_discount_pct>=60:
        signals.append('Sprawdź kod')
    alarm=drop>=60 or market_drop>=65 or size_drop>=65 or (disc>=80 and (low is None or low>=50))
    prior=getattr(o,'list_previous',None)
    if prior and (pct(prior,price) or 0)<35 and max(drop,market_drop,size_drop,(low or 0))<50:
        alarm=False
    src_type = getattr(o, 'source_type', 'store')
    is_rss = src_type == 'rss'
    is_local = src_type == 'local'
    is_hero = o.brand in ('Nike', 'Jordan', 'adidas')
    if is_local and not is_hero:
        return None
    g_type = value7.garment_of(o.title, o.ptype, o.category)
    hype_label, wl_band = value7.match_whitelist(o.brand, o.title, g_type)
    if shoe:
        shoe_cap = round(wl_band[1] * 0.65) if wl_band else 250
        if is_rss:
            if price > max(220, shoe_cap):
                return None
        elif is_local:
            return None
        else:
            # A prior low or a market comparison can qualify footwear for verification.
            supported = (max(drop, market_drop, low or 0) >= 45 and value7.code(o)
                         and max(market or 0, o.omnibus_pln or 0, hist.get('prev') or 0) * .65 >= price + 60)
            if (max(disc,drop,market_drop,size_drop) < cfg['shoe_min_discount'] and not supported) or price > shoe_cap:
                return None
            if low is not None and low<40 and max(drop,market_drop,size_drop)<60:
                return None
    else:
        prem=o.brand in value7.PREMIUM_BRANDS or bool(hype_label or value7.HYPE_SUBLINE_RE.search(M.norm(o.title)))
        if is_local:
            cap={'jacket':200,'hoodie':110,'pants':100,'shorts':55,'tee':45}.get(g_type,95)
            if price > cap:
                return None
        else:
            # Dobra kurtka kosztuje więcej, ale też sprzedaje się drożej, dlatego jej limit jest wyraźnie wyższy.
            cap={'jacket':270 if (prem or is_hero) else 210,'hoodie':140 if (prem or is_hero) else 115,
                 'pants':130 if (prem or is_hero) else 105,'shorts':95 if prem else 75,'tee':85 if prem else 65}.get(g_type,cfg['apparel_max'])
            if wl_band:
                cap = max(cap, round(wl_band[1] * 0.64))
            if price>cap and not (alarm and price<=max(150,cap+30)):
                return None
    if is_rss:
        signals.append('Okazja społeczności')
        if o.promo_code:
            signals.append('Kod: ' + o.promo_code)
    elif is_local:
        signals.append('Nowe lokalnie (sprawdź metkę)')
    hero_steal_price = is_hero and not shoe and (
        (g_type == 'hoodie' and price <= 105) or (g_type == 'pants' and price <= 95) or
        (g_type == 'jacket' and price <= 190) or (g_type in ('tee', 'shorts') and price <= 55)
    )
    if is_hero:
        min_disc = 25 if hero_steal_price else 35
    else:
        min_disc = 42 if hype_label else 56
    if not signals and disc < min_disc and not alarm:
        return None
    if alarm and not signals:
        signals.append('Głęboka przecena katalogowa')
    score=(26 if o.brand in cfg['priority'] else 0)+(38 if is_hero else 0)
    score+=22 if hype_label else 0
    score+=18 if is_rss else (12 if is_local else 0)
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
    if is_kit(M.norm(o.title)):
        score-=28
    return dict(signals=signals,radar=alarm or is_rss or is_local,score=round(score,1))


def for_board(o, hist, market, variant, cfg):
    # Keep regular deals and alerts intact. Low prices alone are for manual review.
    deal = classify(o, hist, market, variant, cfg)
    if deal:
        return deal
    if (getattr(o, 'source_type', 'store') == 'store' and o.brand in ('Nike', 'adidas')
            and 1 <= o.price_pln <= cfg.get('browse_max_pln', 0)):
        return dict(signals=[], radar=False, score=0, browse_only=True)
    return None


def rank(d):
    grade_ord = {'A': 0, 'B': 1, 'C': 2}.get(d.get('buy_grade'), 2)
    hero_ord = 0 if d.get('brand') in ('Nike', 'Jordan', 'adidas') else 1
    return (d['shoe'],not d['target_ok'],hero_ord,grade_ord,-d['score'],not d['radar'],d['cost'],d['id'])


_HERO_BRANDS = {'Nike', 'Jordan', 'adidas'}
_VERIFY_TOP_BRANDS = _HERO_BRANDS | {
    'Carhartt WIP', 'The North Face', 'Dickies', 'Patagonia', 'Ralph Lauren',
    'Salomon', 'New Balance', "Levi's", 'Champion', 'Tommy Hilfiger', 'Lacoste',
}


PAGES = {True: 12, False: 60}   # tyle stron produktów jednego sklepu czyta skan szybki i pełny
SHOP_SECONDS = 120              # wolny sklep nie może zatrzymać całego skanu
READ_KEEP = 10800               # tyle wierzymy odczytowi strony: rozmiarom i informacji, że towar zniknął


def price_shock(d, previous):
    """A sudden listing drop needs a fresh detail check, even for a known URL."""
    price = d.get('price')
    return bool(price and previous and 0 < price <= .70 * previous)


def shop_queue(buckets, memory, limit=40):
    # Include unsuccessful attempts. A shop returning no sizes should also yield its slot.
    groups=list(buckets.values())
    if len(groups) <= limit:
        return groups
    attempts=memory.get('attempts', {})
    def last_visit(group):
        return max((attempts.get(d['id'],0) for _,d in group),default=0)
    return sorted(groups,key=last_visit)[:limit]


def page_queue(group, limit, memory, now):
    """Najpierw oferty wycenione i dawno nieczytane, potem te, których stron nikt nie czytał, na końcu czytane ostatnio."""
    if len(group) <= limit:
        return group
    read, gone, first = memory.get('read', {}), memory.get('gone', {}), memory.get('first', ())
    attempts=memory.get('attempts', {})
    def turn(t):
        k = t[1]['id']
        at = max(read.get(k, 0), gone.get(k, 0), attempts.get(k, 0))
        return (0 if k in first and now-at > 2400 else 1, at)
    # Reserve part of the existing budget for sudden drops, leave the rest in rotation.
    prices = memory.get('prices', {})
    urgent = [t for t in group if price_shock(t[1], prices.get(t[1]['id']))
              and gone.get(t[1]['id'], 0) < read.get(t[1]['id'], 0)]
    urgent.sort(key=lambda t: t[1]['price']/prices[t[1]['id']])
    picks = urgent[:max(1, limit//4)] if limit else []
    # Give the least expensive unchecked tops a share, never the entire queue.
    if limit >= 4:
        tops=[]
        for pair in group:
            o,d=pair
            if (not o or d.get('brand') not in ('Nike','adidas') or d.get('shoe')
                    or not d.get('price') or d['price']>150 or turn(pair)[1]
                    or d.get('source_type')!='store'):
                continue
            if value7.garment_of(o.title,o.ptype,o.category) in ('tee','hoodie'):
                tops.append(pair)
        picks.extend(sorted(tops,key=lambda t:t[1]['price'])[:limit//4])
    ids = {x[1]['id'] for x in picks}
    return picks + sorted((t for t in group if t[1]['id'] not in ids), key=turn)[:limit-len(picks)]


def recall(pairs, memory, now):
    """Gdy w tym skanie zabrakło miejsca na stronę produktu, korzystamy z odczytu sprzed najwyżej trzech godzin."""
    for o,d in pairs:
        if d['check'] != 'unknown':
            continue
        gone = memory.get('gone', {}).get(d['id'], 0)
        at, known = memory.get('sizes', {}).get(d['id'], (0, []))
        if gone and at <= gone and now-gone <= READ_KEEP:
            d['check'] = 'gone'
        elif (known and not o.sizes and 0 <= now-at <= READ_KEEP
              and not price_shock(d, memory.get('prices', {}).get(d['id']))):
            o.sizes = list(known)
            d.update(check='confirmed', read=at)


def verify(pairs, stores, fx, fast, memory=None, now=None):
    memory, now = memory or {}, now or int(time.time())
    buckets=defaultdict(list)
    for o,d in pairs:
        last=memory.get('attempts',{}).get(d['id'])
        if last:
            d['detail_attempt']=last
        conn=stores[o.store_id]['connector']
        if conn in ('mandm','sportspar','outlet46','limango','deals_rss','aboutyou','futbolemotion','tradeinn','otrium') or (conn=='html' and (not fast or d['domain'] in ('eastend.pl','picksport.de','snipes.pl','jdsports.pl','sklep.sizeer.com','50style.pl','sportano.pl','pepegi.eu','selectshop.pl','sklepmartes.pl','r-gol.com','butysportowe.pl','butyjana.pl','xwearfactory.pl','basketzone.pl'))):
            buckets[d['domain']].append((o,d))
    for dom, grp in buckets.items():
        grp.sort(key=lambda t: (
            t[1]['shoe'],
            0 if t[1]['brand'] in _HERO_BRANDS else (1 if t[1]['brand'] in _VERIFY_TOP_BRANDS else 2),
            -t[1]['score'],
        ))
    def visit(group):
        start=time.monotonic()
        for i,(o,d) in enumerate(group):
            if time.monotonic()-start>SHOP_SECONDS:
                break
            if i:
                time.sleep(0.35)
            d['detail_attempt']=now
            kind=stores[o.store_id]['connector']
            try:
                if kind=='html':
                    if price_shock(d, memory.get("prices", {}).get(d["id"])):
                        html.enrich_product_page(o,timeout=8,recheck_price=True)
                    else:
                        html.enrich_product_page(o,timeout=8)
                    state='sold' if o.out_of_stock else getattr(o, 'detail_status', 'unknown')
                elif kind=='deals_rss':
                    state=deals_rss.verify(o)
                else:
                    state=outlets.verify(o,kind,fx[o.currency])
                d['check']=state if state in ('confirmed','sold','changed') else 'unknown'
                if state in ('403','429','401'):
                    break
            except (ValueError,TypeError,KeyError,IndexError):
                d['check']='unknown'
            if d['check'] != 'unknown':
                d['read']=now
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(visit,[page_queue(g,PAGES[bool(fast)],memory,now) for g in shop_queue(buckets,memory)]))


def evaluate(offers, histories, stores, cfg, rules, db, fx, now, budget, fast=False, online=True, memory=None):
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
            if dom not in market[key] or o.price_pln<market[key][dom][0]:
                market[key][dom]=(o.price_pln,o.url,sizes(o))
        if sizes(o):
            variants[url_key(o.url)].append(o)
        keep.append((o,dom,c))
    multiplicity=Counter(url_key(o.url) for o,_,_ in keep)
    pairs=[]
    for o,dom,c in keep:
        rivals=sorted((p,u,k,sz) for k,(p,u,sz) in market.get((o.brand,c,o.category),{}).items()
                      if k!=dom and not (sz and sizes(o) and set(sz).isdisjoint(sizes(o)))) if c else []
        other=[p for p,_,_,_ in rivals]
        median=round(statistics.median(other),2) if len(other)>=2 else None
        others=[p.price_pln for p in variants[url_key(o.url)] if p is not o and
                set(sizes(p)).isdisjoint(sizes(o)) and c and c==value7.code(p)]
        hist=histories.get(id(o),{})
        variant=min(others,default=None)
        cand=for_board(o,hist,median,variant,cfg)
        if not cand:
            continue
        key=url_key(o.url)
        if multiplicity[key]>1:
            key+='|'+'|'.join(sizes(o))
        pairs.append((o,dict(cand,id=uid(key),domain=dom,store_id=o.store_id,brand=o.brand,
              title=o.title,url=o.url,price=o.price_pln,original=o.original_price_pln,
              previous=getattr(o,'list_previous',None),history=hist,market=median,competitors=len(other),
              variant=variant,peers=[dict(store=k,price=round(p,2),url=u,sizes=sz,at=now) for p,u,k,sz in rivals[:4]],
              shoe=o.category=='footwear',quotes={},check='unknown',stamp=now,
              source_type=getattr(o,'source_type','store'),merchant=getattr(o,'merchant',''),
              hot_temp=getattr(o,'hot_temp',None),
              seller=getattr(o,'merchant','') or ('Sklep marki' if dom in BRAND_SHOPS else ('Deklaracja sklepu' if dom=='mandm.com' else 'Sprawdź sprzedawcę')),
              promo=o.promo_code,promo_price=o.promo_price_pln,promo_min=o.promo_min_cart_pln)))
    pairs.sort(key=lambda t:(t[1]['shoe'],-t[1]['score']))
    if online:
        verify(pairs,stores,fx,fast,memory,now)
    recall(pairs,memory or {},now)
    valid=[]
    rejected=[]
    for o,d in pairs:
        if d['check'] in ('sold','changed'):
            rejected.append(d['id'])
            continue
        if d['check']=='gone':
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
        discount=for_board(o,d['history'],d['market'],d['variant'],cfg)
        if not discount:
            continue
        d.update(discount)
        d.update(sku=value7.code(o),gender=gender_of(o,st['url']),
                 sizes=token,discount=o.discount_pct,omnibus=o.omnibus_pln,fee=fee,free=threshold,
                 base_fee=base_fee,currency=o.currency,
                 cost=round(o.price_pln+fee,2),image=o.image,query=value7.search(o),
                 broader=build_query(o.brand,o.title),shipping_unknown=(not fee and not free_shipping and d.get('source_type')!='rss'),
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
        real=value7.market_realism(g_type,d['brand'],d['title'],d['price'],d['fee'],d['free'],d['shipping_unknown'],cfg['buffer'],d['original'])
        d.update(real)
        first_seen = (d.get('history') or {}).get('first_seen') or now
        age_h = round(max(0, now - first_seen) / 3600.0, 1)
        has_drop = bool((d.get('history') or {}).get('drop', 0) >= 20)
        liq = value7.liquidity_profile(
            d['brand'], d['title'], g_type, d['gender'], d['sizes'],
            real['basket_cost'], real['est_mid'], age_h=age_h,
            is_rss=(d.get('source_type') == 'rss'), has_drop=has_drop,
            is_local=(d.get('source_type') == 'local'),
        )
        # Nigdy klasa A dla strojow klubowych/reprezentacji (DFB, Bayern itp.) ani ofert bez potwierdzonych rozmiarow (poza RSS).
        if liq['buy_grade'] == 'A' and (is_kit(M.norm(d['title'])) or (not d['sizes'] and d.get('source_type') != 'rss')):
            liq['buy_grade'] = 'B'
        d.update(liq, first_seen=first_seen, age_h=age_h)
        d['goal']=goal
        if d['shipping_unknown']:
            d['profit']=None
        d['target_ok']=d['profit'] is not None and d['profit']>=goal and bool(d['sizes'])
        if d['shoe'] and d['profit'] is not None and not d['target_ok'] and not d.get('browse_only'):
            continue
        sz_set={str(s).upper().split('/')[0] for s in d['sizes'] if s}
        core_set, small_set = value7.size_tiers_for(g_type)
        has_liquid=bool(sz_set&(core_set|small_set))
        only_extreme=bool(sz_set) and not has_liquid
        d['score']+=10*(d['check']=='confirmed')+9*has_liquid-18*only_extreme-10*(not sz_set and d.get('source_type')!='rss')
        d['score']+=24*(real['verdict']=='hit50')+6*(real['verdict']=='basket')-26*(real['verdict']=='tight')
        d['score']+=round((liq['liquidity']-50)*0.45,1)
        if age_h <= 6 or has_drop:
            d['score']+=12
        elif age_h >= 168 and not has_drop:
            d['score']-=16
        if d['target_ok']:
            d['score']+=min(d['profit'],150)*.2
        d['score']-=12*d['shipping_unknown']+min(16,real['basket_fee']*.5)
        d['score']=round(d['score'],1)
        items.append(d)
    stats['_rejected']=rejected
    return sorted(items,key=rank),stats

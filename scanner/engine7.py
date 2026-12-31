"""Skan odzieży, niezależne wyniki każdego urządzenia, wspólny widok strony."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import unquote, urlsplit
from . import compare7, drops7, http, history7, match7, radar7, value7, valuation7, market7
from .connectors import deals_rss
from .core.matching import domain_of
from .pipeline import _fetch_all, fetch_rates, load_rules
from .sources7 import config, discover


def write_json(path, obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf8',delete=False,dir=path.parent) as tmp:
        json.dump(obj,tmp,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    os.replace(tmp.name,path)


def unique(offers, stores):
    found={}
    for o in offers:
        if not o.url or o.price_pln<=0 or domain_of(o.url)!=domain_of(stores[o.store_id]['url']):
            continue
        key=(history7.url_key(o.url),o.price_pln)
        if key in found:
            prior=found[key]
            if o.sizes and not prior.sizes:
                prior.sizes=o.sizes
            if o.omnibus_pln and not prior.omnibus_pln:
                prior.omnibus_pln=o.omnibus_pln
            continue
        found[key]=o
    return list(found.values())


DAILY_AGE = 93600               # komputer skanuje raz na dobę, więc jego odczyt żyje dobę i dwie godziny zapasu


def max_age(d):
    return DAILY_AGE if d.get('daily') else 21600


def _merge_peer_history(rows, feeds, now=None):
    """Zachowaj najsilniejszy znany spadek (dla aktualnej ceny), najnizsze minimum 30 dni i najwczesniejsze first_seen ze wszystkich maszyn."""
    best_h={}
    for feed in feeds:
        if feed.get('format')!=7:
            continue
        for item in feed.get('items',[]):
            if now is not None and not -120<=now-int(item.get('stamp') or 0)<=21600:
                continue
            k=item.get('id')
            fs=item.get('first_seen') or (item.get('history') or {}).get('first_seen')
            h=item.get('history')
            if not fs and not (isinstance(h,dict) and (h.get('drop') or h.get('low30'))):
                continue
            cur=best_h.setdefault(k,{})
            if fs and (not cur.get('first_seen') or fs<cur['first_seen']):
                cur['first_seen']=fs
            if not isinstance(h,dict):
                continue
            if h.get('drop') and h['drop']>(cur.get('drop') or 0):
                cur['drop']=h['drop']
                cur['_drop_price']=item.get('price')
                if h.get('prev'): cur['prev']=h['prev']
                if h.get('drop_size'): cur['drop_size']=h['drop_size']
            if h.get('low30') and (not cur.get('low30') or h['low30']<cur['low30']):
                cur['low30']=h['low30']
    return best_h


def _ingest_peer_history(db, repo_feeds, local_feeds, own_name, now):
    """Wspolna pamiec historii cen: importuje swieze obserwacje cen z innych wezlow (PC/Serwer/Chmura)."""
    seen=set()
    for folder in (repo_feeds, local_feeds):
        if not folder or not Path(folder).exists():
            continue
        for path in Path(folder).glob('*.json'):
            if path.stem==own_name or path.stem in seen:
                continue
            seen.add(path.stem)
            try:
                f=json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if f.get('format')!=7 or now-int(f.get('stamp') or 0)>21600:
                continue
            ts=int(f.get('stamp') or now)
            with db:
                for it in f.get('items',[]):
                    u=it.get('url') or ''
                    pr=float(it.get('price') or 0)
                    if not u or pr<=0:
                        continue
                    cents=round(pr*100)
                    ref=history7.url_key(u)+'|PLN|*'
                    row=db.execute('SELECT id,last FROM product WHERE ref=?',(ref,)).fetchone()
                    if row is None:
                        cur=db.execute('INSERT INTO product(ref,url,title,currency,size,last,changed,seen) VALUES(?,?,?,?,?,?,?,?)',
                                       (ref,u,it.get('title','')[:120],'PLN','*',cents,ts,ts))
                        db.execute('INSERT OR IGNORE INTO prices VALUES(?,?,?)',(cur.lastrowid,ts,cents))
                    elif row[1]!=cents:
                        db.execute('INSERT OR IGNORE INTO prices VALUES(?,?,?)',(row[0],ts,cents))
                        db.execute('UPDATE product SET last=?,changed=?,seen=? WHERE id=?',(cents,ts,ts,row[0]))


def page_memory(folders, now):
    """Co maszyny wiedzą już ze stron produktów: kiedy były czytane, jakie miały rozmiary i czego już nie ma."""
    read,sizes,gone,prices,attempts={},{},{},{},{}
    for folder in folders:
        for path in Path(folder).glob('*.json'):
            try:
                feed=json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if feed.get('format')!=7:
                continue
            for k,at in (feed.get('removed') or {}).items():
                gone[k]=max(int(at),gone.get(k,0))
            for d in feed.get('items',[]):
                d=fair_sizes(d,feed)
                tried=d.get('detail_attempt')
                if isinstance(tried,int) and 0 < tried <= now+120:
                    attempts[d['id']]=max(attempts.get(d['id'],0),tried)
                at=int(d.get('read') or (d.get('stamp') if d.get('check')=='confirmed' else 0) or 0)
                if not at or at>now+120:
                    continue
                read[d['id']]=max(at,read.get(d['id'],0))
                if d.get('sizes') and d.get('check')=='confirmed' and at>sizes.get(d['id'],(0,))[0]:
                    sizes[d['id']]=(at,d['sizes'])
                    prices[d['id']]=d.get('price')
    first={k for k,r in _load_lens_live().items() if isinstance(r,dict) and -300<=now-int(r.get('stamp') or 0)<=valuation7.MAX_AGE
           and (r.get('live_stores') or r.get('p25') or r.get('median'))}
    memory=dict(read=read,sizes=sizes,gone=gone,first=first)
    if attempts:
        memory['attempts']=attempts
    if any(prices.values()):
        memory['prices']={k:v for k,v in prices.items() if v}
    return memory


def _load_vinted_live():
    for p in (Path(__file__).resolve().parents[1]/'data'/'vinted_live.json',
              Path(__file__).resolve().parents[1]/'data'/'runtime7'/'vinted_live.json'):
        if p.exists():
            try:
                return json.loads(p.read_text('utf8'))
            except (OSError, ValueError):
                pass
    return {}


def merge_previews(existing, extra, now):
    """Merge each URL independently. A new search never renews an old observation."""
    for key, rec in extra.items():
        if not isinstance(rec, dict) or not -120 <= now - int(rec.get("stamp") or 0) <= valuation7.MAX_AGE:
            continue
        old = existing.get(key) or {}
        if not -120 <= now - int(old.get("stamp") or 0) <= valuation7.MAX_AGE:
            old = {}
        timers = {k: max(old.get(k) or 0, rec.get(k) or 0) for k in ("code_try", "lens_try")}
        newer = rec["stamp"] >= old.get("stamp", 0)
        base = rec if not old or (newer and (rec.get("count") or rec.get("live_stores"))) else old
        merged = dict(base, **timers)
        links = {}
        for record in (old, rec):
            entries = list(record.get("live_stores") or [])
            if record.get("cheapest_live"):
                entries.append(record["cheapest_live"])
            for x in entries:
                url = x.get("url")
                at = x.get("at") or record.get("stamp", 0)
                if not url or not -120 <= now - at <= valuation7.MAX_AGE:
                    continue
                rank = (bool(x.get("live") or x.get("why")), at, bool(x.get("live")))
                if url not in links or rank > links[url][0]:
                    links[url] = rank, dict(x, at=at)
        for url in rec.get("removed_urls") or []:
            if url in links and links[url][1]["at"] <= rec["stamp"]:
                links.pop(url)
        if links or rec.get("removed_urls"):
            merged["live_stores"] = [q for _, q in links.values()]
            merged.pop("cheapest_live", None)
        if merged.get("source") == "code":
            visual = old.get("visual") if old.get("source") == "code" else old
            if visual and visual.get("stores") and visual.get("stamp", 0) > (merged.get("visual") or {}).get("stamp", 0):
                merged["visual"] = dict(stamp=visual["stamp"], stores=visual["stores"][:12])
        existing[key] = merged


def _load_lens_live():
    for p in (Path(__file__).resolve().parents[1]/'data'/'lens_live.json',
              Path(__file__).resolve().parents[1]/'data'/'runtime7'/'lens_live.json'):
        if p.exists():
            try:
                return json.loads(p.read_text('utf8'))
            except (OSError, ValueError):
                pass
    return {}


def _load_store_prices():
    """Ceny ze stron sklepow odswiezane skryptem scripts/price_recheck.py, klucz: adres strony."""
    p=Path(__file__).resolve().parents[1]/'data'/'store_prices.json'
    try:
        raw=json.loads(p.read_text('utf8'))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw,dict) else {}


def _load_sku_cache():
    """Historyczna baza cen per SKU (data/sku_price_cache.json)."""
    from .sku_cache import SkuPriceCache, default_cache_path
    p=default_cache_path(Path(__file__).resolve().parents[1])
    return SkuPriceCache(p) if p.exists() else SkuPriceCache()


# Zdjecia z ogloszen maja nawet 3000 px i 500 KB. Te serwisy same podaja mniejsza wersje (sprawdzone 24.12.2026).
SMALL_PHOTO=(
    (re.compile(r'(?<=/image);s=\d+x\d+$'),';s=480x640'),
    (re.compile(r'^(https://a\.allegroimg\.com)/original/'),r'\1/s512/'),
    (re.compile(r'(?<=/re/)150x150(?=/)'),'300x300'),
    (re.compile(r'^(https://i1\.adis\.ws/i/[^?]+)$'),r'\1?w=480'),
)


def fix_image(url):
    """Starszy kod wklejal caly opis zdjecia jako adres. Wyciagamy z niego prawdziwy link."""
    url=str(url or '')
    if '{' in url or '%7B' in url:
        m=re.search(r"['\"]url['\"]\s*:\s*['\"](https):/{1,2}([^'\"\s]+)",unquote(url))
        url=m[1]+'://'+m[2] if m else ''
    for pattern,small in SMALL_PHOTO:
        url=pattern.sub(small,url)
    return url


def share_by_code(lens, items):
    """Wynik szukania po kodzie nalezy do towaru, nie do sklepu: korzystaja z niego wszystkie oferty z tym kodem."""
    best={}
    for d in items:
        rec=lens.get(d['id'])
        if d.get('sku') and isinstance(rec,dict) and rec.get('source')=='code' and rec.get('live_stores'):
            key=(d['brand'],match7.norm_code(d['sku']))
            if key not in best or int(rec.get('stamp') or 0)>int(best[key].get('stamp') or 0):
                best[key]=rec
    return best


def overlay(rec, item_id, prices):
    """Nowszy odczyt strony sklepu zastepuje cene z rekordu Lens. Strona wyprzedana lub z innym towarem znika."""
    links=[]
    for x in rec.get('live_stores') or []:
        p=prices.get(x.get('url') or '') if isinstance(x,dict) else None
        if not p or int(p.get('at') or 0)<=int(x.get('at') or rec.get('checked_at') or rec.get('stamp') or 0):
            links.append(x)
            continue
        kinds=p.get('m') or {}
        kind=kinds.get(item_id) or (next(iter(kinds.values()),None) if rec.get('source')=='code' else None)
        if p.get('ok') and kind in ('exact','similar'):
            links.append(dict(x,price=p['price'],match=kind,code=p.get('code') or '',name=p.get('name') or '',
                              in_stock=p.get('in_stock',True),live=p.get('in_stock',True) is True,at=p['at'],
                              why=p.get('why') or kind,
                              previous_price=p.get('previous_price'), previous_at=p.get('previous_at')))
        elif p.get('ok') and item_id not in kinds and rec.get('source')!='code':
            # URL byl odswiezony dla innej oferty (deduplikacja po URL w price_recheck) - nie kasuj poprawnego wpisu.
            links.append(x)
        elif not p.get('ok') and str(p.get('reason') or '').startswith(match7.SOFT_FAIL+(() if x.get('live') else match7.UNREAD)):
            links.append(x)
    rec=dict(rec,live_stores=links)
    rec.pop('cheapest_live',None)
    return rec


def revalue(d, rec, now, reserve):
    """Kazda oferta, bez wzgledu na to, ktora maszyna i jaka wersja ja znalazla, dostaje te sama aktualna ocene."""
    title=d.get('title') or ''
    label=radar7.M.norm(title)
    if radar7.unwanted(label):
        return None
    shoe=radar7.category_for(label,d.get('sizes'),'footwear' if d.get('shoe') else 'apparel')=='footwear'
    garment=value7.garment_of(title,'','footwear' if shoe else 'apparel')
    if garment=='other' and d.get('garment') not in (None,'','shoe'):
        garment=d['garment']
    d.update(shoe=shoe,kit=radar7.is_kit(label),image=fix_image(d.get('image')))
    d.update(value7.market_realism(garment,d.get('brand',''),title,d.get('price') or 0,d.get('fee') or 0,d.get('free'),
                                   bool(d.get('shipping_unknown')),reserve,d.get('original'),
                                   split=1 if d.get('source_type')=='local' else 4))      # prywatnych ogloszen nie da sie polaczyc w paczke
    first=d.get('first_seen') or (d.get('history') or {}).get('first_seen') or d.get('stamp') or now
    age=round(max(0,now-first)/3600.0,1)
    liq=value7.liquidity_profile(d.get('brand',''),title,garment,d.get('gender','u'),d.get('sizes') or [],d['basket_cost'],d['est_mid'],
        age_h=age,is_rss=d.get('source_type')=='rss',has_drop=(d.get('history') or {}).get('drop',0)>=20,is_local=d.get('source_type')=='local')
    est=liq.pop('buy_grade')
    if est=='A' and (d['kit'] or (not d.get('sizes') and d.get('source_type')!='rss')):
        est='B'
    d.update(liq,est_grade=est,first_seen=first,age_h=age)
    for stale in ('lens_live','cheapest_live','lens_resale','lens_profit','lens_trap','lens_verified','lens_low_conf','lens_confidence'):
        d.pop(stale,None)
    if isinstance(rec,dict) and -300<=now-int(rec.get('stamp') or 0)<=valuation7.MAX_AGE:
        d['lens_live']=rec
        hint=str(rec.get('sku') or '').strip().upper()
        # Kod odczytany przez Lens to tylko podpowiedz do szukania: bywa z sasiedniego produktu.
        if hint and not d.get('sku') and int(rec.get('sku_votes') or 0)>=2 and value7.codes(d.get('brand',''),hint):
            d['sku_hint']=hint
    return d


def add_peers(rows, feeds, now):
    """Najpierw aktualny odczyt URL, potem najtańszy zgodny rozmiar u sprzedawcy."""

    def sizes(item):
        return {history7.clean_size_token(x).upper().replace(',', '.').removeprefix('EU ').strip()
                for x in item.get('sizes') or [] if x} - {''}

    feeds = [f for f in feeds if f.get('format') == 7]
    removed = {}
    for feed in feeds:
        for key, stamp in (feed.get('removed') or {}).items():
            if -120 <= now - stamp <= 21600:
                removed[key] = max(stamp, removed.get(key, 0))

    latest = {}
    removed_urls = set()
    known_sizes = {}

    def put(item, stamp, brand, sku, direct):
        url = item.get('url') or ''
        if not isinstance(url, str) or not url.startswith('https://'):
            return
        if not isinstance(stamp, (int, float)) or not -120 <= now - stamp <= 21600:
            return
        try:
            key = history7.url_key(url)
            dom = domain_of(url)
        except ValueError:
            return
        if not dom or urlsplit(url).username is not None:
            return
        available = sizes(item)
        if direct:
            if item.get('id') in removed:
                removed_urls.add(key)
            if available:
                previous, seen = known_sizes.get(key, (0, set()))
                if stamp >= previous:
                    known_sizes[key] = (stamp, seen | available if stamp == previous else available)
        # Ten sam URL może mieć osobne ceny rozmiarów z jednego odczytu.
        # Przy tym samym czasie pełny odczyt wygrywa z kopią w polu peers.
        rank = (stamp, direct)
        current, offers = latest.get(key, (None, []))
        if current is not None and current > rank:
            return
        if rank != current:
            offers = []
            latest[key] = rank, offers
        if stamp <= max(removed.get(item.get('id'), 0), removed.get(history7.uid(key), 0)):
            return
        price = item.get('price')
        if not brand or not sku or isinstance(price, bool) or not isinstance(price, (float, int)):
            return
        if not 1 <= price < 100000:
            return
        code = match7.norm_code(sku)
        if not code or item.get("brand", brand) != brand or match7.norm_code(item.get("sku") or sku) != code:
            return
        offers.append(((brand, code), available, dict(store=dom, price=round(price, 2), url=url, at=stamp, direct=direct)))

    for feed in feeds:
        for item in feed.get('items', []):
            stamp = item.get('stamp') or 0
            put(item, stamp, item.get('brand'), item.get('sku'), True)
            if stamp <= removed.get(item.get('id'), 0) or not -120 <= now - stamp <= 21600:
                continue
            for peer in item.get('peers') or []:
                if isinstance(peer, dict):
                    put(peer, peer.get('stamp') or peer.get('at') or stamp, item.get('brand'), item.get('sku'), False)
    found = {}
    for url_key, ((_, direct), offers) in latest.items():
        # Skrócony wpis bez rozmiarów nie może przywrócić wycofanego wariantu.
        if not direct and url_key in removed_urls:
            continue
        for key, available, peer in offers:
            if not direct and not available and url_key in known_sizes:
                available = known_sizes[url_key][1]
            found.setdefault(key, []).append((available, peer))
    for d in rows:
        d.pop('peers',None)
        if not d.get('sku'):
            continue
        own=domain_of(d.get('url') or '')
        wanted = sizes(d)
        shops = {}
        for available, peer in found.get((d['brand'], match7.norm_code(d['sku'])), []):
            dom = peer['store']
            if dom == own or (wanted and available and wanted.isdisjoint(available)):
                continue
            if dom not in shops or peer['price'] < shops[dom]['price']:
                shops[dom] = peer
        others = list(shops.values())
        if others:
            # Drugi szyld tej samej firmy i sklep zagraniczny to dobra podpowiedz, ale nie dowod ceny w Polsce.
            mine=valuation7.seller(d.get('url') or '')
            tagged=[dict(p,note='firma') if valuation7.seller(p['url'])==mine else p if valuation7.sells_in_poland(p['url']) else dict(p,note='zagranica')
                    for p in others]
            d['peers']=sorted(tagged,key=lambda p:('note' in p,p['price']))[:4]


# PickSport pokazuje te same rzeczy pod adresem polskim (/pl/) i niemieckim. Końcówka adresu to numer towaru.
PICKSPORT=re.compile(r'^https://www\.picksport\.de/(pl/)?[^?#]*?([^-/?#]+)/?(?:[?#].*)?$')


READER=4   # A failed product page must not turn listing sizes into confirmed inventory.
STOCK_SHOPS=frozenset(('sklep.sizeer.com','jdsports.pl','50style.pl','butysportowe.pl','eastend.pl','r-gol.com','outlet46.de'))


def fair_sizes(d, feed):
    """Starszy kod czytał na części stron także rozmiary wyprzedane. Lepszy brak rozmiaru niż błędny."""
    reader=int(feed.get('reader') or 0)
    if reader < 4 and d.get('domain') == 'eastend.pl' and d.get('check') == 'confirmed':
        return dict(d, check='unknown', read=None)
    m=PICKSPORT.match(d.get('url') or '')
    if (m and not m[1] and reader<2) or (d.get('domain') in STOCK_SHOPS and reader<3 and d.get('sizes') and d.get('check')!='unknown'):
        return dict(d,sizes=[],check='unknown')
    return d


def _picksport_code(url):
    m=PICKSPORT.match(url or '')
    if not m:
        return None
    tail=m[2]
    # Ochrona przed kolizja na generycznych slowach koloru (-black, -czarny): prawdziwy numer towaru zawiera >=3 cyfry.
    if sum(ch.isdigit() for ch in tail)<3:
        return None
    return bool(m[1]),tail


def drop_twins(rows):
    twins={c[1] for d in rows.values() if (c:=_picksport_code(d.get('url'))) and c[0]}
    return {k:d for k,d in rows.items() if not ((c:=_picksport_code(d.get('url'))) and not c[0] and c[1] in twins)}


def _row_rank(d):
    return (
        int(d.get('stamp') or 0),
        1 if d.get('check')=='confirmed' else 0,
        int(d.get('read') or 0),
        1 if d.get('sizes') else 0,
        1 if d.get('sku') else 0,
        1 if d.get('image') else 0,
    )


def combine(feeds,now,reserve=.1,sku_cache=None):
    from . import resell_engine
    from .value7 import economics
    rows={}
    priced={}
    removed={}
    known={}
    confirmed_sizes={}
    confirmed_at={}
    peer_h=_merge_peer_history(rows,feeds,now=now)
    variants = compare7.snapshot()
    comparisons = dict(variants.get('comparisons') or {})
    for feed in feeds:
        if feed.get("format") == 7 and feed.get("node") in ("cloud", "laptop"):
            for key, entry in (feed.get("comparisons") or {}).items():
                if entry["at"] >= comparisons.get(key, {}).get("at", 0):
                    comparisons[key] = entry
    live_lens=dict(_load_lens_live())
    for feed in feeds:
        if feed.get("format") == 7 and feed.get("node") == "laptop":
            merge_previews(live_lens, feed.get("auto_prices") or {}, now)
    local = Path(__file__).resolve().parents[1] / 'data/runtime7/auto_prices.json'
    if local.is_file():
        try:
            extra = json.loads(local.read_bytes())
            if isinstance(extra, dict):
                merge_previews(live_lens, extra, now)
        except (OSError, ValueError):
            pass
    fresh_prices=_load_store_prices()
    price_index = market7.index_prices(fresh_prices, now)
    cache=sku_cache if sku_cache is not None else _load_sku_cache()
    if fresh_prices:
        live_lens={k:overlay(v,k,fresh_prices) if isinstance(v,dict) else v for k,v in live_lens.items()}
    for feed in feeds:
        if feed.get('format')!=7:
            continue
        for key,stamp in feed.get('removed',{}).items():
            if -120<=now-stamp<=DAILY_AGE:
                removed[key]=max(stamp,removed.get(key,0))
        for d in feed.get('items',[]):
            if not -120<=now-d['stamp']<=max_age(d):
                continue
            if d.get('source_type')=='rss' and deals_rss.conditional(d.get('title')):
                continue
            d=fair_sizes(d,feed)
            key=d['id']
            if d.get('sku') and d.get('quotes') and -120<=now-d.get('quote_at',0)<=172800:
                if key not in priced or d['quote_at']>priced[key]['quote_at']:
                    priced[key]=d
            # Najnowszy zapis wygrywa, ale nie kasuje zdjęcia, kodu ani rozmiarów, które zna inny skan.
            for field in ('image','sku','sizes'):
                at=(d.get('read') if field=='sizes' else 0) or d['stamp']
                if d.get(field) and at>known.get((key,field),(0,))[0]:
                    known[key,field]=(at,d[field])
            if d.get('check')=='confirmed':
                c_at=int(d.get('read') or d['stamp'])
                confirmed_at[key]=max(c_at,confirmed_at.get(key,0))
                if d.get('sizes') and c_at>confirmed_sizes.get(key,(0,))[0]:
                    confirmed_sizes[key]=(c_at,d['sizes'],d.get('price'))
            if key not in rows or _row_rank(d)>_row_rank(rows[key]):
                rows[key]=d
    merged=[]
    rows=drop_twins(rows)
    rows = {k:dict(d) for k,d in rows.items()}
    compare7.recover_codes(rows.values(), feeds, now, variants.get('codes', []))
    by_code=share_by_code(live_lens,rows.values())
    for k,d in rows.items():
        gone=removed.get(k,0)
        if gone>=d['stamp']:
            continue
        # Lista sklepu potrafi pokazywać towar, którego strona mówi już „wyprzedane”. Wierzymy stronie, dopóki ktoś nie odczyta jej ponownie.
        proof=0 if d.get('check')=='unknown' else d.get('read') or d['stamp']
        if d.get('source_type')!='rss':      # rozmiary promocji z forum pochodzą z tytułu, więc nie dowodzą, że jeszcze działa
            proof=max(proof,confirmed_at.get(k,0))
        if gone and proof<=gone and d['stamp']-gone<=radar7.READ_KEEP:
            continue
        d=dict(d)
        # Jesli najnowszy wpis pochodzi z szybkiego listingu (check='unknown'), zachowaj swiezo potwierdzone rozmiary z innej maszyny.
        c_at,c_sz,c_price=confirmed_sizes.get(k,(0,None,None))
        if d.get('check')=='unknown' and c_sz and not radar7.price_shock(d, c_price) and c_at>gone and d['stamp']-c_at<=radar7.READ_KEEP:
            d['sizes']=c_sz
            d['check']='confirmed'
            d['read']=c_at
        for field,age in (('image',21600),('sku',21600),('sizes',radar7.READ_KEEP)):
            seen,value=known.get((k,field),(0,None))
            if value and not d.get(field) and seen>gone and d['stamp']-seen<=age:
                if field=='sizes':
                    # A different listing cannot confirm variants for a newly reduced price.
                    if radar7.price_shock(d, c_price) or d.get('check')=='confirmed':
                        continue
                d[field]=value
        if k in peer_h:
            dh=dict(d.get('history') or {})
            ph=peer_h[k]
            drop_pr=ph.get('_drop_price')
            same_price=not (drop_pr and d.get('price') and abs(float(drop_pr)-float(d['price']))/max(float(d['price']),1.0)>0.02)
            if same_price and ph.get('drop') and ph['drop']>(dh.get('drop') or 0):
                dh['drop']=ph['drop']
                if ph.get('prev'): dh['prev']=ph['prev']
                if ph.get('drop_size'): dh['drop_size']=ph['drop_size']
            if ph.get('low30') and (not dh.get('low30') or ph['low30']<dh['low30']):
                dh['low30']=ph['low30']
            if ph.get('first_seen'):
                old_fs=d.get('first_seen') or dh.get('first_seen') or now
                best_fs=min(old_fs,ph['first_seen'])
                dh['first_seen']=best_fs
                d['first_seen']=best_fs
                d['age_h']=round(max(0,now-best_fs)/3600.0,1)
            d['history']=dh
        if d.get('sku'):
            old=priced.get(k,{})
            quotes={}
            if all(d.get(f)==old.get(f) for f in ('sku','brand','title','shoe')):
                quotes={a:b for a,b in old['quotes'].items() if len(b)==3 and b[2] in d['sizes']}
            d=dict(d,quotes=quotes,quote_at=old.get('quote_at') if quotes else None)
            d.update(economics(d['cost'],d['goal'],reserve,quotes))
            if d['shipping_unknown']:
                d['profit']=None
            d['target_ok']=d['profit'] is not None and d['profit']>=d['goal']
            if d['shoe'] and d['profit'] is not None and not d['target_ok'] and not d.get('browse_only'):
                continue
        rec=live_lens.get(k)
        if d.get('sku') and not (isinstance(rec,dict) and rec.get('source')=='code' and rec.get('live_stores')):
            rec=by_code.get((d['brand'],match7.norm_code(d['sku'])),rec)
        merged.append(revalue(d,rec,now,reserve))
    merged=[d for d in merged if d]
    add_peers(merged,feeds,now)
    # Older feeds store converted PLN prices, but omit the original billing currency.
    stores = {}
    if any(d.get('store_id') and not d.get('currency') for d in merged):
        _, stores = config(Path(__file__).resolve().parents[1], 'local')
    for d in merged:
        if not d.get('currency') and d.get('store_id') in stores:
            st = stores[d['store_id']]
            d['currency'] = st.get('currency') or 'PLN'
            if (st.get('shipping_currency') or d['currency']) == 'PLN':
                d.setdefault('base_fee', d.get('fee') or st.get('shipping_to_pl') or 0)
        d.pop("comparisons", None)
        d.pop("retail_ceiling", None)
        compare7.attach(d, comparisons, now)
        market7.attach_prices(d, price_index)
        d.update(valuation7.value(d,d.get('lens_live'),now,reserve))
        resell_engine.enrich_deal(d,sku_cache=cache,now=now)
    return sorted(merged,key=lambda d:(bool(d.get('is_risky')),-int(d.get('resell_score') or 0),-float(d.get('net_profit_pln') or 0.0),radar7.rank(d)))


def snapshot(node,fast,items,report,now,prev,rejected=()):
    # Brak towaru na jednej stronie listy nie unieważnia danych innej maszyny.
    ok={r['id'] for r in report if r['status']=='ok'}
    active={x['id']:x for x in items}
    removed={k:t for k,t in prev.get('removed',{}).items() if now-t<DAILY_AGE}
    for d in prev.get('items',[]):
        if d['id'] in active or now-d['stamp']>max_age(d):
            continue
        if d['store_id'] not in ok and d['id'] not in rejected:
            active[d['id']]=fair_sizes(d,prev)
    if node=='laptop' and not fast:
        for d in active.values():
            d['daily']=True
    for k in rejected:
        removed[k]=now
    for k in active:
        removed.pop(k,None)
    return dict(format=7,reader=READER,node=node,fast=fast,stamp=now,
                items=sorted(active.values(),key=radar7.rank),removed=removed)


def store_coverage(report, stores, now):
    coverage = {}
    priority = {'ok': 6, 'blocked': 5, 'cooldown': 4, 'empty': 3, 'error': 2, 'shopify_rotate': 1}
    for r in report:
        if r['status'] not in priority:
            continue
        host = domain_of(stores[r['id']]['url'])
        row = coverage.setdefault(host, dict(status=r['status'], offers=0, at=now))
        row['offers'] += r['offers']
        if priority[r['status']] >= priority[row['status']]:
            row['status'] = r['status']
            if r.get('http'):
                row.update(http=r['http'], retry_at=r['retry_at'])
    return coverage


def run(base,out,site,node,fast=False,offline_data=None,limit=None,dry=False,live=True):
    started=time.time()
    base=Path(base)
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    mode='cloud' if node=='cloud' else 'local'
    cfg,stores=config(base,mode,fast)
    rules=load_rules(str(base))
    db=history7.connect(':memory:' if dry else out/'history7.db')
    stamp=int(started)
    fx=rules['fallback_rates'].copy()
    # Nie skracaj Retry-After zapisanego w poprzednim przebiegu.
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS store_roi(store_id TEXT PRIMARY KEY,last_hits INTEGER,last_run INTEGER,zero_streak INTEGER)')
        db.execute("DELETE FROM limits WHERE domain!='vinted.pl' AND until<=?",(stamp,))
    blocked={d for d, in db.execute('SELECT domain FROM limits WHERE until>?',(stamp,))}
    # 3-poziomowy harmonogram (self-healing ROI):
    # - Tier 1 (fast): wyselekcjonowane szybkie outlety + RSS co 10-15 min
    # - Tier 2 (co godzine): wszystkie outlety v7_* + chronione kluczowe sklepy PL/EU + sklepy dajace okazje
    # - Tier 3 (co 6h): wolne/puste mniejsze sklepy ze starszego stores.yaml (zero_streak >= 2)
    PROTECTED_DOMAINS = {
        'sklep.sizeer.com', '50style.pl', 'jdsports.pl', 'nike.com', 'eastend.pl',
        'sportano.pl', 'picksport.de', 'outlet46.de', 'pepegi.eu', 'limango.pl',
        'asphaltgold.com', 'overkillshop.com', 'slamjam.com', 'afew-store.com', 'kith.com',
        'sneakersnstuff.com', 'nakedcph.com', 'rezetstore.com', 'ubierzsie.com',
        'baskets-store.com', 'selectshop.pl', 'californiaskateshop.pl', 'r-gol.com',
        '43einhalb.com', 'basketzone.pl', 'adrenaline.pl', 'xwearfactory.pl', '11teamsports.pl',
        'desportivo.pl', 'streetstyle24.pl', 'sklepmartes.pl', 'intersport.pl',
        'butyjana.pl', 'butysportowe.pl', 'allegrolokalnie.pl', 'olx.pl',
    }
    run_tier3 = (int(time.strftime('%H', time.localtime(stamp))) % 6 == 0)
    tier3_skip = set()
    if not fast and offline_data is None and limit is None and not run_tier3:
        tier3_skip = {
            sid for sid, in db.execute('SELECT store_id FROM store_roi WHERE zero_streak>=2')
            if not sid.startswith('v7_') and sid in stores and domain_of(stores[sid]['url']) not in PROTECTED_DOMAINS
        }
    # Rotacja sklepow Shopify (max 18 na lokalny skan, priorytet dla top 15 outletow EU i najstarszych):
    # chroni globalny limit IP Shopify przed masowym 429 i daje staly doplyw swiezych ofert.
    TOP_SHOPIFY = {
        'asphaltgold.com', 'overkillshop.com', 'slamjam.com', 'afew-store.com', 'kith.com',
        'ubierzsie.com', 'sneakersnstuff.com', 'nakedcph.com', 'rezetstore.com',
        'baskets-store.com', 'oneblockdown.it', 'patta.nl', 'freshcotton.com',
        'caliroots.com', 'footdistrict.com', 'urbanexcess.com',
    }
    shopify_skip = set()
    if offline_data is None and limit is None:
        last_runs = dict(db.execute('SELECT store_id, last_run FROM store_roi').fetchall())
        sh_cands = [
            s for s in stores.values() if s.get('connector') == 'shopify'
            and (node == 'laptop' or domain_of(s['url']) in TOP_SHOPIFY)
            and domain_of(s['url']) not in blocked and s['id'] not in tier3_skip
        ]
        # Po max 1 sklepie na domene Shopify w jednym przebiegu (najwazniejsze domeny najpierw, potem najdawniej skanowane).
        sh_cands.sort(key=lambda s: (
            0 if domain_of(s['url']) in TOP_SHOPIFY else 1,
            last_runs.get(s['id'], 0),
            s['id'],
        ))
        chosen_doms = set()
        kept_sh = set()
        sh_cap = 6 if fast else (18 if node == 'laptop' else len(sh_cands))
        for s in sh_cands:
            d = domain_of(s['url'])
            if d in chosen_doms:
                continue
            chosen_doms.add(d)
            kept_sh.add(s['id'])
            if len(kept_sh) >= sh_cap:
                break
        shopify_skip = {s['id'] for s in sh_cands if s['id'] not in kept_sh}
    todo=[]
    for s in stores.values():
        if domain_of(s['url']) in blocked or s['id'] in tier3_skip or s['id'] in shopify_skip:
            continue
        if (s.get('connector') == 'shopify' and offline_data is None
                and (node == 'laptop' or domain_of(s['url']) in TOP_SHOPIFY)):
            s = dict(s, max_pages=1)
        todo.append(s)
    if not fast and offline_data is None and limit is None:
        # Without rotation a shared HTTP 429 budget always favours the first two catalogues.
        slots = [i for i, s in enumerate(todo) if s.get('connector') == 'shopify'
                 and domain_of(s['url']) in TOP_SHOPIFY]
        if slots:
            shift = stamp // 3600 % len(slots)
            rotated = [todo[i] for i in slots[shift:] + slots[:shift]]
            for i, source in zip(slots, rotated):
                todo[i] = source
    todo = todo[:limit]
    report=[]
    for s in stores.values():
        if domain_of(s['url']) in blocked:
            report.append(dict(id=s['id'],status='cooldown',offers=0))
        elif s['id'] in tier3_skip:
            report.append(dict(id=s['id'],status='tier3_skip',offers=0))
        elif s['id'] in shopify_skip:
            report.append(dict(id=s['id'],status='shopify_rotate',offers=0))
    try:
        from .connectors import shopify as shopify_conn
        shopify_conn.reset_shopify_circuit()
        if offline_data is None:
            http.configure_cache(str(out/'cache7.db'))
            rates=fetch_rates()
            fx.update(rates)
            fx['PLN']=1
            results=_fetch_all(todo,fx,0.55 if node=='laptop' else 0.85,18 if node=='laptop' else 12,domain_concurrency=2)
        else:
            fx,results=offline_data
            rates={}
        all_offers=[]
        cooldown_s=2700 if fast else 7200
        for s,(oo,error,secs) in zip(todo,results,strict=True):
            if str(error) == 'shopify_budget':
                state='shopify_rotate'
            elif str(error) in ('401','403','429'):
                state='blocked'
                until = max(int(time.time()) + cooldown_s, http.refusal(s['url'])[1])
                db.execute("INSERT OR REPLACE INTO limits VALUES(?,?)",(domain_of(s['url']),until))
            elif oo:
                state='ok'
                all_offers.extend(oo)
            else:
                state='error' if error else 'empty'
            report.append(dict(id=s['id'],status=state,offers=len(oo),seconds=secs))
            if state == 'blocked':
                report[-1].update(http=int(error), retry_at=until)
        db.commit()
        offers=unique(all_offers,stores)
        now=int(time.time())
        for o in offers:
            if not o.raw_price and o.currency!='PLN' and fx.get(o.currency):
                o.raw_price=round(o.price_pln/fx[o.currency],2)
        if not dry and offline_data is None:
            _ingest_peer_history(db, base/'data'/'feeds7', out/'feeds7', node+('-fast' if fast else '-full'), now)
        histories=history7.track(db,offers,now)
        items,stats=radar7.evaluate(offers,histories,stores,cfg,rules,db,fx,now,
            rules['vinted']['max_queries_per_run_local'] if node=='laptop' and not fast else 0,
            fast,online=live,memory=page_memory((base/'data'/'feeds7',out/'feeds7'),now) if live and not dry else None)
        if not dry and not fast and offline_data is None and limit is None:
            hits_by_sid=Counter(x['store_id'] for x in items)
            with db:
                for r in report:
                    if r['status'] not in ('ok','empty','error'):
                        continue
                    sid=r['id']
                    h=hits_by_sid.get(sid,0)
                    prev_row=db.execute('SELECT zero_streak FROM store_roi WHERE store_id=?',(sid,)).fetchone()
                    streak=0 if h>0 else (int(prev_row[0])+1 if prev_row else 1)
                    db.execute('INSERT OR REPLACE INTO store_roi VALUES(?,?,?,?)',(sid,h,now,streak))
        rejected=stats.pop('_rejected',[])
        counts=Counter(r['status'] for r in report)
        if not dry and live and not fast and node=='laptop':
            try:
                discover(db,now,stores,out)
            except (OSError,ValueError) as err:
                stats['discovery_error']=type(err).__name__
        summary=dict(mode=node,fast=fast,stores_total=len(report),stores_ok=counts['ok'],
                statuses=dict(counts),offers=len(offers),active=len(items),clothing=sum(not x['shoe'] for x in items),
                radar=sum(x['radar'] for x in items),priced=sum(x['profit'] is not None for x in items),
                history=db.execute('SELECT count(*) FROM product').fetchone()[0],
                prices=db.execute('SELECT count(*) FROM prices').fetchone()[0],vinted=stats,
                fx='NBP' if rates else 'test' if offline_data else 'zapasowy',
                seconds=round(time.time()-started,1),stamp=now)
        # Keep aggregated diagnostics, never raw page contents or response headers.
        summary['coverage'] = store_coverage(report, stores, now)
        name=node+('-fast' if fast else '-full')
        feedpath=out/'feeds7'/(name+'.json')
        prev=json.loads(feedpath.read_bytes()) if feedpath.exists() else {}
        feed=snapshot(node,fast,items,report,now,prev,rejected)
        feed['summary']=summary
        if not (dry or fast or limit) and live and node in ('cloud','laptop') and offline_data is None:
            if node=='cloud':
                feed['gaps'] = drops7.collect(now)
            now = int(time.time())
            # Rotate codes and sizes across all active machines, including laptop-only offers.
            peers = [json.loads(p.read_bytes()) for p in (out/'feeds7').glob('*.json') if p != feedpath]
            candidates = combine([feed]+peers, now, cfg['buffer'])
            from . import resell_radar
            resell_radar.enrich(candidates, now)
            feed['comparisons'] = compare7.refresh(candidates, prev.get('comparisons') or {}, now)
            summary['size_quotes'] = sum(len(v['rows']) for v in feed['comparisons'].values())
        summary['seconds'] = round(time.time()-started, 1)
        if not dry and not limit:
            write_json(out/(name+'-report.json'),dict(summary=summary,stores=report))
            write_json(feedpath,feed)
            if live and not fast and node == 'laptop' and offline_data is None and base.resolve() == Path(__file__).resolve().parents[1]:
                from scripts import auto_prices
                summary['google_auto'] = auto_prices.run()
                feed['auto_prices'] = auto_prices.helper._load_lens(auto_prices.CACHE, int(time.time()))
                write_json(feedpath, feed)
                write_json(out/(name+'-report.json'),dict(summary=summary,stores=report))
                now = int(time.time())
        from .page7 import render
        other=[json.loads(path.read_bytes()) for path in (out/'feeds7').glob('*.json') if path!=feedpath]
        render([feed]+other,cfg,site,now)
        if live and not (dry or fast or limit) and node == 'laptop' and offline_data is None and base.resolve() == Path(__file__).resolve().parents[1]:
            # Run only on a full local scan. No private result or account status enters the feed.
            try:
                from scripts import sold_sync
                sold_sync.run(json.loads((Path(site)/'data.json').read_bytes())['items'])
            except (OSError, ValueError, KeyError, TypeError):
                print('Nie udało się odświeżyć lokalnej historii sprzedaży.', file=__import__('sys').stderr)
        return summary
    finally:
        http.configure_cache(None)
        db.close()

"""Skan odzieży, niezależne wyniki każdego urządzenia, wspólny widok strony."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit
from . import http, history7, radar7, value7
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


def _merge_peer_history(rows, feeds):
    """Zachowaj najsilniejszy znany spadek, najnizsze minimum 30 dni i najwczesniejsze first_seen ze wszystkich maszyn."""
    best_h={}
    for feed in feeds:
        if feed.get('format')!=7:
            continue
        for item in feed.get('items',[]):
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


def _load_vinted_live():
    for p in (Path(__file__).resolve().parents[1]/'data'/'vinted_live.json',
              Path(__file__).resolve().parents[1]/'data'/'runtime7'/'vinted_live.json'):
        if p.exists():
            try:
                return json.loads(p.read_text('utf8'))
            except (OSError, ValueError):
                pass
    return {}


def _load_lens_live():
    for p in (Path(__file__).resolve().parents[1]/'data'/'lens_live.json',
              Path(__file__).resolve().parents[1]/'data'/'runtime7'/'lens_live.json'):
        if p.exists():
            try:
                return json.loads(p.read_text('utf8'))
            except (OSError, ValueError):
                pass
    return {}


def combine(feeds,now,reserve=.1):
    from .value7 import economics
    from .models import vinted_search_url
    rows={}
    priced={}
    removed={}
    peer_h=_merge_peer_history(rows,feeds)
    live_lens=_load_lens_live()
    for feed in feeds:
        if feed.get('format')!=7:
            continue
        for key,stamp in feed.get('removed',{}).items():
            if 0<=now-stamp<=21600:
                removed[key]=max(stamp,removed.get(key,0))
        for d in feed.get('items',[]):
            if not -120<=now-d['stamp']<=21600:
                continue
            key=d['id']
            if d.get('sku') and d.get('quotes') and 0<=now-d.get('quote_at',0)<=172800:
                if key not in priced or d['quote_at']>priced[key]['quote_at']:
                    priced[key]=d
            if key not in rows or d['stamp']>rows[key]['stamp']:
                rows[key]=d
    merged=[]
    for k,d in rows.items():
        if removed.get(k,0)>=d['stamp']:
            continue
        d=dict(d)
        if k in peer_h:
            dh=dict(d.get('history') or {})
            ph=peer_h[k]
            if ph.get('drop') and ph['drop']>(dh.get('drop') or 0):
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
            if d['shoe'] and d['profit'] is not None and not d['target_ok']:
                continue
        if (d.get('buy_grade') is None or d.get('liquidity') is None) and d.get('brand') and d.get('title') and d.get('price'):
            g_type=d.get('garment') or value7.garment_of(d.get('title',''), '', 'footwear' if d.get('shoe') else 'apparel')
            real=value7.market_realism(g_type, d.get('brand',''), d.get('title',''), d.get('price',0), d.get('fee',0), d.get('free'), bool(d.get('shipping_unknown')), reserve)
            d.update(real)
            fs=d.get('first_seen') or (d.get('history') or {}).get('first_seen') or d.get('stamp') or now
            ah=round(max(0, now-fs)/3600.0, 1)
            hd=bool((d.get('history') or {}).get('drop', 0) >= 20)
            liq=value7.liquidity_profile(d.get('brand',''), d.get('title',''), g_type, d.get('gender','u'), d.get('sizes') or [], real['basket_cost'], real['est_mid'], age_h=ah, is_rss=(d.get('source_type')=='rss'), has_drop=hd, is_local=(d.get('source_type')=='local'))
            if liq['buy_grade']=='A' and (radar7.KIT_RE.search(radar7.M.norm(d.get('title',''))) or (not d.get('sizes') and d.get('source_type')!='rss')):
                liq['buy_grade']='B'
            d.update(liq, first_seen=fs, age_h=ah)
        if live_lens and d.get('id') in live_lens:
            ll=live_lens[d['id']]
            if isinstance(ll,dict) and -300<=now-int(ll.get('stamp') or 0)<=259200:
                cl=ll.get('cheapest_live') if isinstance(ll.get('cheapest_live'),dict) else None
                live_p=float(cl.get('price') or 0) if cl and cl.get('in_stock') is not False else 0
                if (ll.get('low') or 0)>0 or (ll.get('median') or 0)>0 or live_p>0 or ll.get('sku'):
                    d['lens_live']=ll
                    if cl and live_p>0:
                        d['cheapest_live']=cl
                    if ll.get('sku') and not d.get('sku'):
                        valid_sku=value7.codes(d.get('brand',''),str(ll['sku']))
                        if valid_sku or (d.get('brand','') not in value7.CODES and not re.fullmatch(r'\d{8,}',str(ll['sku']).strip())):
                            d['sku']=str(ll['sku']).strip().upper()
                            d['query']=(d.get('brand','')+' '+d['sku']).strip()
                            d['vinted']=vinted_search_url(d['query'],False)
                    # Priorytet dla cen na zywo ze stron sklepow (InStock) + zaufanych polskich sklepow z Lens
                    t_cnt=int(ll.get('trusted_count') or 0)
                    anchor=(ll.get('trusted_p25') if t_cnt>=2 and (ll.get('trusted_p25') or 0)>0 else None) or ll.get('p25') or ll.get('low') or ll.get('median') or 0
                    if live_p>0:
                        anchor=min(anchor, live_p) if anchor>0 else live_p
                    med=(ll.get('trusted_med') if t_cnt>=2 and (ll.get('trusted_med') or 0)>0 else None) or ll.get('median') or anchor
                    conf=ll.get('confidence')
                    if int(ll.get('live_checked_count') or 0)>=2 and live_p>0:
                        conf='high'
                    elif not conf:
                        cnt=int(ll.get('count') or 0)
                        conf='medium' if ((cnt>=3 and anchor>0 and med/anchor<=2.2) or live_p>0) else 'low'
                    d['lens_confidence']=conf
                    if med>0 and not d.get('market'):
                        d['market']=med
                        d['competitors']=max(d.get('competitors') or 0, int(ll.get('count') or 0), int(ll.get('live_checked_count') or 0))
                    if anchor>0 and conf in ('high','medium'):
                        ceil_p=round(min(anchor*0.80, med*0.74))
                        bc=d.get('basket_cost') or d.get('cost') or d.get('price') or 0
                        d['lens_resale']=ceil_p
                        lens_profit=round(ceil_p*(1-reserve)-bc, 2) if bc>0 else None
                        d['lens_profit']=lens_profit
                        if bc>0 and lens_profit is not None and lens_profit<25:
                            d['lens_trap']=True
                            d['buy_grade']='C'
                            d['verdict']='tight'
                        elif bc>0 and lens_profit is not None and lens_profit>=(35 if d.get('brand') in ('Nike','Jordan','adidas') else 40):
                            d['lens_verified']=True
                            if d.get('buy_grade')!='A' and (d.get('liquidity') or 0)>=(54 if d.get('brand') in ('Nike','Jordan','adidas') else 60):
                                d['buy_grade']='A'
                    elif anchor>0:
                        d['lens_low_conf']=True
        merged.append(d)
    return sorted(merged,key=radar7.rank)


def snapshot(node,fast,items,report,now,prev,rejected=()):
    # Brak towaru na jednej stronie listy nie unieważnia danych innej maszyny.
    ok={r['id'] for r in report if r['status']=='ok'}
    active={x['id']:x for x in items}
    removed={k:t for k,t in prev.get('removed',{}).items() if now-t<21600}
    for d in prev.get('items',[]):
        if d['id'] in active or now-d['stamp']>21600:
            continue
        if d['store_id'] not in ok and d['id'] not in rejected:
            active[d['id']]=d
    for k in rejected:
        removed[k]=now
    for k in active:
        removed.pop(k,None)
    return dict(format=7,node=node,fast=fast,stamp=now,
                items=sorted(active.values(),key=radar7.rank),removed=removed)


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
    # Krótszy cooldown sklepów (2h) zamiast 12h i natychmiastowy commit przed siecią (brak blokady SQLite!).
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS store_roi(store_id TEXT PRIMARY KEY,last_hits INTEGER,last_run INTEGER,zero_streak INTEGER)')
        db.execute("DELETE FROM limits WHERE domain!='vinted.pl' AND until>?",(stamp+7200,))
    blocked={d for d, in db.execute('SELECT domain FROM limits WHERE until>?',(stamp,))}
    # 3-poziomowy harmonogram (self-healing ROI):
    # - Tier 1 (fast): wyselekcjonowane szybkie outlety + RSS co 10-15 min
    # - Tier 2 (co godzine): wszystkie outlety v7_* + chronione kluczowe sklepy PL/EU + sklepy dajace okazje
    # - Tier 3 (co 6h): wolne/puste mniejsze sklepy ze starszego stores.yaml (zero_streak >= 2)
    PROTECTED_DOMAINS = {
        'sklep.sizeer.com', '50style.pl', 'jdsports.pl', 'nike.com', 'eastend.pl',
        'sportano.pl', 'picksport.de', 'outlet46.de', 'pepegi.eu', 'limango.pl',
        'asphaltgold.com', 'overkillshop.com', 'slamjam.com', 'en.afew-store.com',
        'sneakersnstuff.com', 'nakedcph.com', 'rezetstore.com', 'ubierzsie.com',
        'baskets-store.com', 'selectshop.pl', 'californiaskateshop.pl', 'r-gol.com',
        'basketzone.pl', 'adrenaline.pl', 'xwearfactory.pl', '11teamsports.pl',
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
        'asphaltgold.com', 'overkillshop.com', 'slamjam.com', 'en.afew-store.com',
        'ubierzsie.com', 'sneakersnstuff.com', 'nakedcph.com', 'rezetstore.com',
        'baskets-store.com', 'oneblockdown.it', 'patta.nl', 'freshcotton.com',
        'caliroots.com', 'footdistrict.com', 'urbanexcess.com',
    }
    shopify_skip = set()
    if offline_data is None and limit is None and node == 'laptop':
        last_runs = dict(db.execute('SELECT store_id, last_run FROM store_roi').fetchall())
        sh_cands = [
            s for s in stores.values()
            if s.get('connector') == 'shopify' and domain_of(s['url']) not in blocked and s['id'] not in tier3_skip
        ]
        # Po max 1 sklepie na domene Shopify w jednym przebiegu (najwazniejsze domeny najpierw, potem najdawniej skanowane).
        sh_cands.sort(key=lambda s: (
            0 if domain_of(s['url']) in TOP_SHOPIFY else 1,
            last_runs.get(s['id'], 0),
            s['id'],
        ))
        chosen_doms = set()
        kept_sh = set()
        sh_cap = 6 if fast else 18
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
        if node == 'laptop' and s.get('connector') == 'shopify':
            s = dict(s, max_pages=1)
        todo.append(s)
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
                db.execute("INSERT OR REPLACE INTO limits VALUES(?,?)",(domain_of(s['url']),stamp+cooldown_s))
            elif oo:
                state='ok'
                all_offers.extend(oo)
            else:
                state='error' if error else 'empty'
            report.append(dict(id=s['id'],status=state,offers=len(oo),seconds=secs))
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
            fast,online=live)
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
        name=node+('-fast' if fast else '-full')
        feedpath=out/'feeds7'/(name+'.json')
        prev=json.loads(feedpath.read_bytes()) if feedpath.exists() else {}
        feed=snapshot(node,fast,items,report,now,prev,rejected)
        feed['summary']=summary
        if not dry and not limit:
            write_json(out/(name+'-report.json'),dict(summary=summary,stores=report))
            write_json(feedpath,feed)
        from .page7 import render
        other=[json.loads(path.read_bytes()) for path in (out/'feeds7').glob('*.json') if path!=feedpath]
        render([feed]+other,cfg,site,now)
        return summary
    finally:
        http.configure_cache(None)
        db.close()

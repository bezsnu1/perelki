"""Skan odzieży, niezależne wyniki każdego urządzenia, wspólny widok strony."""
from collections import Counter
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit
from . import http, history7, radar7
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


def combine(feeds,now,reserve=.1):
    from .value7 import economics
    rows={}
    priced={}
    removed={}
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
    # Krótszy cooldown sklepów (2h) zamiast 12h, aby szybki skan nie dusił pełnego skanu serwera.
    db.execute("DELETE FROM limits WHERE domain!='vinted.pl' AND until>?",(stamp+7200,))
    blocked={d for d, in db.execute('SELECT domain FROM limits WHERE until>?',(stamp,))}
    todo=[s for s in stores.values() if domain_of(s['url']) not in blocked][:limit]
    report=[]
    for s in stores.values():
        if domain_of(s['url']) in blocked:
            report.append(dict(id=s['id'],status='cooldown',offers=0))
    try:
        if offline_data is None:
            http.configure_cache(str(out/'cache7.db'))
            rates=fetch_rates()
            fx.update(rates)
            fx['PLN']=1
            results=_fetch_all(todo,fx,1,16 if node=='laptop' else 10,domain_concurrency=1)
        else:
            fx,results=offline_data
            rates={}
        all_offers=[]
        cooldown_s=2700 if fast else 7200
        for s,(oo,error,secs) in zip(todo,results,strict=True):
            if str(error) in ('401','403','429'):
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
        histories=history7.track(db,offers,now)
        items,stats=radar7.evaluate(offers,histories,stores,cfg,rules,db,fx,now,
            rules['vinted']['max_queries_per_run_local'] if node=='laptop' and not fast else 0,
            fast,online=live)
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

"""Konfiguracja sklepów i codzienna lista nowych sprzedawców do weryfikacji."""
import json
import re
from pathlib import Path
from html import unescape
from .core.matching import domain_of,norm
from .pipeline import load_stores
from .http import fetch
from .history7 import DAY


def config(base,mode,fast=False):
    cfg=json.loads((Path(base)/'config/v7.json').read_bytes())
    stores={}
    for s in load_stores(base,mode)+cfg['stores']:
        if not s.get('enabled'):
            continue
        dom=domain_of(s['url'])
        if s['id']=='footlocker_pl_sale_m_shoes':
            s=dict(s,url='https://www.footlocker.pl/category/sale/men/shoes.html')
        if dom in ('picksport.de','outlet46.de','asphaltgold.com','sportrabat.pl','ubierzsie.com','booztlet.com','overkillshop.com','nakedcph.com','rezetstore.com','vereinsexpress.de','bergzeit.pl','teamsport-philipp.de'):
            s['shipping_to_pl']={'picksport.de':5.99,'outlet46.de':16.99,'asphaltgold.com':4.95,
                                 'sportrabat.pl':25,'ubierzsie.com':9,'booztlet.com':29,
                                 'overkillshop.com':9.9,'nakedcph.com':15,'rezetstore.com':12,
                                 'vereinsexpress.de':9.9,'bergzeit.pl':19,'teamsport-philipp.de':9.9}[dom]
            if dom=='outlet46.de':
                s=dict(s,connector='outlet46')
            if dom=='picksport.de' and 'order=' not in s['url'] and any(k in s['id'] for k in ('70_90','50_70','herren','damen')):
                s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'order=price-asc')
            if dom=='asphaltgold.com':
                s['free_from']=140
            elif dom=='overkillshop.com':
                s['free_from']=150
            elif dom=='bergzeit.pl':
                s['free_from']=299
            elif dom=='sportrabat.pl':
                s['free_from']=500
            elif dom=='ubierzsie.com':
                s['free_from']=300
        if fast:
            if not (s.get('fast')
                    or re.search('picksport_70|picksport_50|picksport_herren_shirts|nike_pl_bluzy|nike_pl_dresy|sizeer_nike_wyp|sizeer_adidas_wyp|eastend_|pepegi_m_|desportivo_outlet',s['id'])):
                continue
            s['max_pages']=1
        if s['id'] in stores:
            raise ValueError('Powtórzony identyfikator '+s['id'])
        stores[s['id']]=s
    return cfg,stores


def catalog(body):
    for slug,label in re.findall(r'data-href="(/sklepy_[a-z0-9-]+/[^"]*)".{0,1800}?group-aria-checked:font-bold">([^<]+)</span>',body,re.S):
        yield unescape(label).strip()[:100], 'https://domodi.pl'+unescape(slug)


def discover(db,now,stores,dest):
    """Nie pobieraj nieznanych domen. Zapisuj jedynie odnośniki do katalogu porównywarki."""
    if db.execute("SELECT 1 FROM meta WHERE k='discover' AND CAST(v AS INTEGER)>?",(now-DAY,)).fetchone():
        return
    known={re.sub(r'[^a-z0-9]','',domain_of(s['url']).split('.')[0]) for s in stores.values()}
    path=Path(dest)/'outlets-review.json'
    found=json.loads(path.read_bytes()) if path.exists() else {}
    for page in ('/marki_nike/odziez','/marki_adidas/odziez','/odziez'):
        status,body=fetch('https://domodi.pl'+page,timeout=8,retries=0)
        if status==200:
            for name,link in catalog(body):
                token=re.sub(r'[^a-z0-9]','',norm(name.split('.')[0]).strip())
                if token and token not in known:
                    found[name]=dict(source=link,last_seen=now,check='sprzedawca, pochodzenie, dostawa PL, ceny wariantów')
        if status in (401,403,429):
            break
        if page!='/odziez':
            import time
            time.sleep(1)
    path.write_text(json.dumps(found,ensure_ascii=False,indent=2),'utf8')
    with db:
        db.execute("INSERT OR REPLACE INTO meta VALUES('discover',?)",(now,))

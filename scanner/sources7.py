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
        KNOWN_SHIP = {
            'picksport.de': 5.99, 'outlet46.de': 16.99, 'asphaltgold.com': 4.95,
            'sportrabat.pl': 25, 'ubierzsie.com': 9, 'booztlet.com': 29,
            'overkillshop.com': 9.9, 'nakedcph.com': 15, 'rezetstore.com': 12,
            'vereinsexpress.de': 9.9, 'bergzeit.pl': 19, 'teamsport-philipp.de': 9.9,
            'sklep.sizeer.com': 14.99, 'limango.pl': 15.95, '50style.pl': 9.99,
            'jdsports.pl': 14.99, 'sportano.pl': 12.99, 'eastend.pl': 12.99,
            'pepegi.eu': 12.99, 'selectshop.pl': 12.0, 'bludshop.com': 12.99,
            'californiaskateshop.pl': 14.99, 'butysportowe.pl': 12.99, 'r-gol.com': 12.99,
            'sklepmartes.pl': 12.0, 'adrenaline.pl': 12.99, 'desportivo.pl': 12.0,
            'streetstyle24.pl': 11.99, 'basketzone.pl': 9.9, 'xwearfactory.pl': 14.99,
            'intersport.pl': 12.99, 'modivo.pl': 9.99, 'butyjana.pl': 11.99,
            'aboutyou.pl': 4.90, 'futbolemotion.com': 7.99, 'tradeinn.com': 13.27,
            'runcolors.pl': 12.99, 'allegrolokalnie.pl': 10.99, 'olx.pl': 11.99,
        }
        KNOWN_FREE = {
            'aboutyou.pl': 99.90,
            'asphaltgold.com': 140, 'overkillshop.com': 150, 'bergzeit.pl': 299,
            'sportrabat.pl': 500, 'ubierzsie.com': 300, 'sklep.sizeer.com': 250,
            '50style.pl': 180, 'jdsports.pl': 250, 'sportano.pl': 150,
            'eastend.pl': 250, 'pepegi.eu': 200, 'sklepmartes.pl': 200,
            'adrenaline.pl': 250, 'desportivo.pl': 200, 'streetstyle24.pl': 200,
            'basketzone.pl': 300, 'xwearfactory.pl': 250, 'intersport.pl': 349,
            'modivo.pl': 199, 'butyjana.pl': 200, 'runcolors.pl': 250,
        }
        if dom in KNOWN_SHIP:
            s=dict(s,shipping_to_pl=KNOWN_SHIP[dom])
            if dom in KNOWN_FREE and not s.get('free_from'):
                s['free_from']=KNOWN_FREE[dom]
            if dom=='outlet46.de':
                s=dict(s,connector='outlet46')
            # Działy męskie i damskie bez sortowania: najtańsze są tam skarpetki i drobiazgi, ubrania spadały na dalsze strony.
            if dom=='picksport.de' and 'order=' not in s['url'] and any(k in s['id'] for k in ('70_90','50_70')):
                s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'order=price-asc')
            if dom in ('sklep.sizeer.com','50style.pl','jdsports.pl') and 'sort=' not in s['url'] and any(k in s['url'].lower() for k in ('wyprzedaz','promo','do-100')):
                s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'sort=price_asc')
            if dom=='sportano.pl' and 'product_list_order=' not in s['url'] and any(k in s['url'].lower() for k in ('wyprzedaz','promocj')):
                s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'product_list_order=price')
            if dom=='eastend.pl' and 'order=' not in s['url'] and '/brand/' in s['url'].lower():
                s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'order=product.price.asc')
        if dom=='nike.com' and 'sortBy=' not in s['url'] and '/w/' in s['url']:
            s=dict(s,url=s['url']+('&' if '?' in s['url'] else '?')+'sortBy=priceAsc')
        if fast:
            if not (s.get('fast')
                    or re.search('picksport_70|picksport_50|picksport_herren_shirts|nike_pl_bluzy|nike_pl_dresy|sizeer_nike_wyp|sizeer_adidas_wyp|jdsports_nike_odziez|jdsports_adidas_odziez|sportano_nike_wyp|sportano_adidas_wyp|sklepmartes_wyprzedaz_odziez|eastend_nike|eastend_adidas|pepegi_m_bluzy|pepegi_m_kurtki|desportivo_outlet',s['id'])):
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

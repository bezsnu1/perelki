"""Read-only, local sold-price sync. No account data is written to a scan feed or site build."""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scanner import sold7, engine7, match7

PRIVATE = ROOT/'data/runtime7'
SNAP = PRIVATE/'sold_summary.json'
STATE = PRIVATE/'sold_budget.json'
LOOKUPS = {'ebay':'https://compsapi.com/ebay-sold-price-lookup',
           'vinted':'https://compsapi.com/vinted-sold-prices'}


def settings():
    path=ROOT/'.env'
    out={}
    if path.is_file() and not path.is_symlink():
        for line in path.read_text('utf-8-sig').splitlines():
            name,_,value=line.partition('=')
            if name.strip() in ('VINTED_PRO_TOKEN','ALLEGRO_ACCESS_TOKEN','COMPSAPI_KEY'):
                out[name.strip()]=value.strip().strip('"').strip("'")
    return out


class Refused(Exception):
    def __init__(self,status,delay=0):
        self.status=status
        self.delay=delay


def get(host,path,headers):
    # Fixed API hosts only. Never follow redirects with credentials.
    conn=http.client.HTTPSConnection(host,timeout=7)
    try:
        conn.request('GET',path,headers={'Accept':'application/json','User-Agent':'Perelki/1.0',**headers})
        res=conn.getresponse()
        if res.status!=200:
            retry=res.getheader('Retry-After','')
            raise Refused(res.status,int(retry) if retry.isdigit() else 0)
        data=res.read(6000001)
        if len(data)>6000000:
            raise ValueError('oversize')
        return json.loads(data)
    finally:
        conn.close()


def allegro(token,request=get):
    headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.allegro.public.v1+json'}
    rows=[]
    for offset in (0,100):
        path='/order/checkout-forms?status=READY_FOR_PROCESSING&fulfillment.status=PICKED_UP&limit=100&offset='+str(offset)
        page=request('api.allegro.pl',path,headers)['checkoutForms']
        rows.extend(page)
        if len(page)<100:
            break
    return rows


def vinted(token,request=get):
    access,secret=token.split(',',1)
    if not access or not secret:
        raise ValueError('configuration')
    def read(path):
        stamp=str(int(time.time()))
        payload='.'.join([stamp,'GET',path,access,''])
        sig=hmac.new(secret.encode(),payload.encode(),hashlib.sha256).hexdigest()
        return request('pro.svc.vinted.com',path,{'X-Vpi-Access-Key':access,'X-Vpi-Hmac-Sha256':'t='+stamp+',v1='+sig})
    jobs=[]
    cursor=0
    for _ in range(3):
        page=read('/api/v1/orders'+('?after-id='+str(cursor) if cursor else ''))['orders']
        if not page:
            break
        ids=[int(x['id']) for x in page if str(x.get('id','')).isdigit()]
        if not ids or max(ids)<=cursor:
            break
        cursor=max(ids)
        jobs.extend(x for x in page if x.get('status')=='COMPLETED'
                    and 0<=time.time()-sold7.when(x.get('created_at'))<sold7.WINDOW and str(x.get('id','')).isdigit())
    return [read('/api/v1/orders/'+str(int(x['id']))) for x in
            sorted(jobs,key=lambda x:x['created_at'],reverse=True)[:12]]


def local_csv(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>4_000_000:
        return []
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter=';')
        return [(r['source'].lower(),r) for r in reader if r.get('source')]


def phrase(d,source):
    # Broader search on Vinted. A title alone never establishes a matching SKU.
    code=match7.norm_code(d['sku'])
    if source=='vinted':
        for name in ('Chuck 70','Tiro 25','Adicolor','Sk8-Hi','Rebel Pant','Air Force 1','Dunk Low','Tech Fleece','Chuck Taylor'):
            if name.casefold() in d.get('title','').casefold():
                return d['brand']+' '+name
    return d['brand']+' '+code


def candidates(items,history,source,now):
    recent={x['query'] for x in history if x['source']==source and now-x['at']<7*sold7.DAY}
    ranked=sorted(items,key=lambda d:(not bool(d.get('flip')), d.get('size_tier')!='HOT',
                                      -(d.get('liquidity') or 0),d.get('price',0)))
    for d in ranked:
        if not d.get('basis') or d['basis']['expires']<=now or not d.get('sku') or d.get('is_risky'):
            continue
        q=phrase(d,source)
        if q not in recent and re.fullmatch(r"[\w .'-]{4,80}",q):
            return d,q


def lookup_browser(source,q):
    # Only the visible free form. Stop on empty results, rate limits, CAPTCHA or consent.
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({'channel':'chrome'} if sys.platform=='win32' else {}))
        try:
            page=browser.new_page()
            page.set_default_timeout(12000)
            res=page.goto(LOOKUPS[source],wait_until='domcontentloaded')
            if not res or res.status!=200 or page.url.rstrip('/')!=LOOKUPS[source]:
                raise Refused(res.status if res else 0)
            if 'two ' not in page.locator('body').inner_text().lower():
                raise ValueError('unexpected form')
            page.get_by_role('textbox').fill(q)
            page.get_by_role('button',name='Search',exact=True).click()
            page.locator('table tr td').first.wait_for(timeout=20000)
            table=page.locator('table tr').evaluate_all("els=>els.map(e=>Array.from(e.cells,c=>c.innerText))")
            m=re.search(r'([\d,]+)\s+(?:matching Vinted )?sales (?:in the last|· showing)',page.locator('body').inner_text(),re.I)
            return table,int(m[1].replace(',','')) if m else None
        finally:
            browser.close()


def lookup_api(source,q,token):
    from urllib.parse import urlencode
    params=dict(source=source,q=q,days=90,condition='new' if source=='ebay' else 'new_with_tags')
    if source=='ebay':
        params['completed']='only'
    else:
        params['market']='us'
    doc=get('api.compsapi.com','/v1/sold?'+urlencode(params),{'X-API-Key':token})
    results=[['ITEM','SOLD FOR','DATE','SIZE']]
    for x in doc['items']:
        if x.get('source',source)!=source or (source=='ebay' and x.get('completed') is not True):
            continue
        results.append([x['title'],'$'+str(x['price']),x['last_sold'],str((x.get('raw') or {}).get('size') or '')])
    return results,doc.get('count')


def lookup(source,q,token):
    if token:
        return lookup_api(source,q,token)
    try:
        return lookup_browser(source,q)
    except ImportError:
        py=PRIVATE/'lens-env/Scripts/python.exe'
        if not py.is_file() or py.resolve()==Path(sys.executable).resolve():
            raise
        proc=subprocess.run([str(py),'-B',str(Path(__file__).resolve()),'--browser',source,q],
                            timeout=50,capture_output=True,check=True)
        return json.loads(proc.stdout)


def sync(items,offline=False):
    now=int(time.time())
    def load(path,default):
        return json.loads(path.read_bytes()) if path.is_file() and not path.is_symlink() else default
    config=settings()
    state=load(STATE,{})
    examples=load(ROOT/'data/sold_examples7.json',[])
    previous=load(SNAP,{})
    history={}
    for x in examples+previous.get('foreign',[]):
        if 0<=now-x['at']<7*sold7.DAY:
            history[(x['source'],x['query'])]=x
    status={}
    records=[]
    try:
        records=local_csv(PRIVATE/'sold.csv')
        status['csv']='loaded' if records else 'empty'
    except (OSError,ValueError,csv.Error):
        status['csv']='error'
    for name,key,reader in [('allegro','ALLEGRO_ACCESS_TOKEN',allegro),('vinted','VINTED_PRO_TOKEN',vinted)]:
        if offline or not config.get(key):
            status[name]='offline' if offline else 'missing'
            continue
        if state.get(name,0)>now:
            status[name]='cooldown'
            continue
        try:
            rows=reader(config[key])
            records.extend((name,x) for x in rows)
            status[name]='read'
        except Refused as e:
            state[name]=now+max(3600,e.delay)
            status[name]='refused'
        except Exception:
            status[name]='error'
    domestic=sold7.private_stats(records,sold7.catalog(items),now)
    # Reserve each request before submitting it. Shared rolling quota across both forms.
    used={t for t in state.get('used',[]) if t>now-sold7.DAY}
    used.update(x['at'] for x in examples if x['at']>now-sold7.DAY)
    status['market']='offline' if offline else 'limit' if len(used)>=2 else 'idle'
    for source in ('ebay','vinted'):
        if offline or len(used)>=2 or state.get('pause',0)>now:
            break
        work=candidates(items,list(history.values()),source,now)
        if not work:
            continue
        d,q=work
        used.add(time.time())
        state['used']=sorted(used)
        engine7.write_json(STATE,state)
        try:
            table,total=lookup(source,q,config.get('COMPSAPI_KEY'))
            summary=sold7.public_stats(d,source,table,now,q,total)
            if not summary:
                raise ValueError('unrecognized results')
            history[source,q]=summary
            status['market']='read'
        except Exception as e:
            state['pause']=now+max(sold7.DAY,getattr(e,'delay',0))
            status['market']='paused'
            break
    if state.get('pause',0)>now:
        status['market']='paused'
    engine7.write_json(STATE,state)
    result=dict(at=now,domestic=domestic,foreign=list(history.values()),status=status,
                remaining=max(0,2-len(used)),read=len(records))
    engine7.write_json(SNAP,result)
    return dict(status=status,records=len(records),groups=len(domestic),foreign=len(history),remaining=result['remaining'])


def run(items=None,offline=False):
    PRIVATE.mkdir(exist_ok=True,parents=True)
    lock=PRIVATE/'sales.lock'
    if lock.exists() and time.time()-lock.stat().st_mtime>900:
        lock.unlink()
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        return dict(status='busy')
    try:
        if items is None:
            items=json.loads((ROOT/'build7/data.json').read_bytes())['items']
        return sync(items,offline)
    finally:
        lock.unlink(missing_ok=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--browser',nargs=2,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.browser:
        print(json.dumps(lookup_browser(*args.browser)))
    else:
        print(json.dumps(run(offline=args.offline)))

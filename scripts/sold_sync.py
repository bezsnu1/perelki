"""Read-only, local sold-price sync. No account data is written to a scan feed or site build."""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scanner import sold7, engine7

PRIVATE = ROOT/'data/runtime7'
SNAP = PRIVATE/'sold_summary.json'
STATE = PRIVATE/'sold_budget.json'


def settings():
    path=ROOT/'.env'
    out={}
    if path.is_file() and not path.is_symlink():
        for line in path.read_text('utf-8-sig').splitlines():
            name,_,value=line.partition('=')
            if name.strip() in ('VINTED_PRO_TOKEN','ALLEGRO_ACCESS_TOKEN'):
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


def sync(items,offline=False):
    now=int(time.time())
    def load(path,default):
        return json.loads(path.read_bytes()) if path.is_file() and not path.is_symlink() else default
    config=settings()
    state={k:v for k,v in load(STATE,{}).items() if k in ('vinted','allegro')}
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
    engine7.write_json(STATE,state)
    engine7.write_json(SNAP,dict(at=now,domestic=domestic,status=status,read=len(records)))
    return dict(status=status,records=len(records),groups=len(domestic))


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
    args=parser.parse_args()
    print(json.dumps(run(offline=args.offline)))

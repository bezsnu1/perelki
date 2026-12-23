from collections import Counter
import json
from pathlib import Path
from .engine7 import combine, write_json


def _health(feeds, items):
    by_dom = Counter(d.get('domain') for d in items if d.get('domain'))
    grade_a = Counter(d.get('domain') for d in items if d.get('buy_grade') == 'A' and d.get('domain'))
    nodes = {}
    for f in feeds:
        s = f.get('summary') or {}
        key = f['node'] + ('-fast' if f.get('fast') else '-full')
        nodes[key] = dict(
            ok=s.get('stores_ok'), total=s.get('stores_total'),
            offers=s.get('offers'), sec=s.get('seconds'),
            statuses=s.get('statuses') or {}, stamp=f.get('stamp'),
        )
    top = [dict(domain=dom, active=cnt, grade_a=grade_a.get(dom, 0))
           for dom, cnt in by_dom.most_common(25)]
    return dict(top_domains=top, nodes=nodes)


def render(feeds,cfg,site,now):
    path=Path(site)
    path.mkdir(parents=True,exist_ok=True)
    items=combine(feeds,now,cfg['buffer'])
    data={'items':items,'stamp':now,'links':cfg['manual'],'reserve':cfg['buffer'],
          'nodes':{f['node']+('-fast' if f['fast'] else '-full'):f['stamp'] for f in feeds},
          'health':_health(feeds,items)}
    template=Path(__file__).with_name('board7.html').read_text('utf8')
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    result=template.replace('/*SNAPSHOT*/null',payload)
    (path/'index.html').write_text(result,'utf8')
    write_json(path/'deals.json',data['items'])

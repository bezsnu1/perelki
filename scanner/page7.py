import json
from pathlib import Path
from .engine7 import combine, write_json


def render(feeds,cfg,site,now):
    path=Path(site)
    path.mkdir(parents=True,exist_ok=True)
    data={'items':combine(feeds,now,cfg['buffer']),'stamp':now,'links':cfg['manual'],'reserve':cfg['buffer'],
          'nodes':{f['node']+('-fast' if f['fast'] else '-full'):f['stamp'] for f in feeds}}
    template=Path(__file__).with_name('board7.html').read_text('utf8')
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    result=template.replace('/*SNAPSHOT*/null',payload)
    (path/'index.html').write_text(result,'utf8')
    write_json(path/'deals.json',data['items'])

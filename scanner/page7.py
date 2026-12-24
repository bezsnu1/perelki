from collections import Counter
import json
from pathlib import Path
from . import valuation7
from .engine7 import combine, write_json

# Tylko tyle danych trafia na strone. Reszta zostaje w deals.json.
FIELDS = ('id', 'domain', 'brand', 'title', 'url', 'price', 'original', 'discount', 'stamp', 'source_type', 'merchant', 'hot_temp',
          'promo', 'promo_price', 'sku', 'sku_hint', 'gender', 'sizes', 'fee', 'free', 'image', 'shipping_unknown', 'vinted', 'garment',
          'band', 'basket_fee', 'basket_cost', 'est_mid', 'hype_line', 'color_tier', 'liquidity', 'first_seen', 'shoe', 'kit', 'radar',
          'shops', 'peers', 'proof', 'clash', 'lens_confidence', 'lens_anchor', 'lens_med', 'lens_resale', 'lens_resale_max', 'lens_profit',
          'lens_profit_max', 'sure', 'tier', 'buy_grade', 'est_grade')


def _slim(d):
    out = {k: d[k] for k in FIELDS if d.get(k) is not None and d[k] is not False and d[k] not in ('', [], {})}
    out['history'] = {k: v for k, v in (d.get('history') or {}).items() if k in ('drop', 'prev', 'low30') and v}
    rec = d.get('lens_live') or {}
    if rec:
        out['check'] = {k: v for k, v in dict(at=rec.get('stamp'), n=rec.get('count'), src=rec.get('source') or 'lens',
                        gone=[dict(store=x.get('store'), price=x.get('price'), url=x.get('url')) for x in (rec.get('sold_out') or [])[:3]]).items() if v}
    return out


def _checks(items):
    """Ile obiecujacych ofert ma sprawdzona cene i kiedy ostatnio cokolwiek sprawdzano."""
    good = [d for d in items if d.get('brand') in valuation7.HERO and not d.get('shoe') and
            (d.get('est_grade') in ('A', 'B') or d.get('tier') in ('verified', 'trap'))]
    seen = [int((d.get('lens_live') or {}).get('stamp') or 0) for d in items]
    shops = [int(x.get('at') or 0) for d in items for x in d.get('shops') or [] if x.get('live')]
    return dict(total=len(good), done=sum(1 for d in good if d.get('tier') != 'guess'), last=max(seen, default=0), shops=max(shops, default=0))


def _health(feeds, items):
    by_dom = Counter(d.get('domain') for d in items if d.get('domain'))
    grade_a = Counter(d.get('domain') for d in items if d.get('tier') == 'verified' and d.get('domain'))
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
    data={'items':[_slim(d) for d in items],'stamp':now,'links':cfg['manual'],'reserve':cfg['buffer'],
          'nodes':{f['node']+('-fast' if f['fast'] else '-full'):f['stamp'] for f in feeds},
          'rules':{'trap':valuation7.TRAP_BELOW,'hero':valuation7.SURE_FROM[True],'shoe':60,'other':valuation7.SURE_FROM[False],'thin':valuation7.THIN_FROM},
          'checks':_checks(items),'health':_health(feeds,items)}
    template=Path(__file__).with_name('board7.html').read_text('utf8')
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    result=template.replace('/*SNAPSHOT*/null',payload)
    (path/'index.html').write_text(result,'utf8')
    (path/'data.json').write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),'utf8')
    write_json(path/'deals.json',items)

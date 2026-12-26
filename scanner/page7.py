from collections import Counter
import json
from pathlib import Path
from . import valuation7, resell_radar, market7
from .engine7 import combine, write_json

# Tylko tyle danych trafia na strone. Reszta zostaje w deals.json.
FIELDS = ('id', 'domain', 'brand', 'title', 'url', 'price', 'original', 'discount', 'stamp', 'source_type', 'merchant', 'hot_temp',
          'promo', 'promo_price', 'sku', 'sku_hint', 'gender', 'sizes', 'fee', 'base_fee', 'currency', 'free', 'image', 'shipping_unknown', 'vinted', 'garment',
          'band', 'basket_fee', 'basket_cost', 'est_mid', 'hype_line', 'color_tier', 'liquidity', 'first_seen', 'shoe', 'kit', 'radar',
          'shops', 'peers', 'proof', 'clash', 'lens_confidence', 'lens_anchor', 'lens_med', 'lens_resale', 'lens_resale_max', 'lens_profit',
          'lens_profit_max', 'sure', 'tier', 'buy_grade', 'est_grade',
          'resell_score', 'net_profit_pln', 'roi_pct', 'margin_pct', 'resell_gross_pln', 'resell_base_pln', 'total_buy_cost_pln',
          'selling_costs_pln', 'platform_fee_pln', 'negotiation_buffer_pln', 'packaging_pln', 'return_risk_pln', 'return_risk_tier',
          'return_risk_label', 'resell_platform', 'resell_source', 'platform_profits', 'size_tier', 'size_score', 'hot_sizes',
          'mid_sizes', 'brick_sizes', 'size_note', 'condition_grade', 'basis', 'sku_at', 'flip', 'evidence', 'comparisons', 'traps', 'trap_codes', 'risk_level', 'is_risky',
          'confidence_score', 'confidence_label', 'resell_label', 'sku_cache_used')


def _slim(d, now=None):
    out = {k: d[k] for k in FIELDS if d.get(k) is not None and d[k] is not False and d[k] not in ('', [], {})}
    out['stock_verified'] = d.get('check') == 'confirmed'
    out['history'] = {k: v for k, v in (d.get('history') or {}).items() if k in ('drop', 'prev', 'low30') and v}
    if now is not None:
        previews = market7.visual_prices(d, now)
        if previews:
            out['previews'] = previews
    rec = d.get('lens_live') or {}
    if rec:
        visual = rec if rec.get('source') == 'lens' else rec.get('visual')
        if visual and visual.get('stamp') and (visual.get('stores') or visual.get('count') or visual.get('live_stores')):
            out['lens'] = dict(at=visual['stamp'], sku=visual.get('sku') or '',
                               votes=visual.get('sku_votes') or 0, conflict=valuation7.other_code(d,visual))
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


def _resell_stats(items):
    """Podsumowanie silnika resell dla KPI na stronie."""
    return dict(
        top_gems=sum(1 for d in items if not d.get('is_risky') and (d.get('resell_score') or 0) >= 65 and (d.get('net_profit_pln') or 0) >= 50),
        hot_sizes=sum(1 for d in items if d.get('size_tier') == 'HOT' and not d.get('is_risky')),
        risky_blocked=sum(1 for d in items if d.get('is_risky')),
        brick_only=sum(1 for d in items if d.get('size_tier') == 'BRICK'),
        sku_cache_hits=sum(1 for d in items if d.get('sku_cache_used')),
    )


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
    coverage = {}
    for feed in feeds:
        for host, row in ((feed.get('summary') or {}).get('coverage') or {}).items():
            if row.get('at', 0) > coverage.get(host, {}).get('at', 0):
                coverage[host] = row
    return dict(top_domains=top, nodes=nodes, coverage=coverage)


def gap_scenario(row):
    # Test the discount from an independent retail ask, then stress the resale estimate.
    from .flip_margin import margin
    first, second = row['shops'][:2]
    sell = round(second['price'] * .85, 2)
    result = margin(dict(price=first['price'], fee=first['fee'], domain=first['store'],
                         shoe=row['url'].startswith('https://butoteka.pl/'), resell_gross_pln=sell),
                    min_net=resell_radar.MIN_NET, min_roi=resell_radar.MIN_ROI)
    return dict(row, scenario=dict(listing=sell, reduced=result['stress_sell'], net=result['stress_net'],
                                  roi=result['stress_roi'], meets=result['stress_sell'] >= result['target_sell']))


def render(feeds,cfg,site,now):
    path=Path(site)
    path.mkdir(parents=True,exist_ok=True)
    items=combine(feeds,now,cfg['buffer'])
    resell_radar.enrich(items, now)
    # A newer cloud scan, including a successful empty result, replaces the initial sample.
    snapshot = Path(__file__).resolve().parents[1] / 'data/price_drops7.json'
    gaps = json.loads(snapshot.read_bytes()) if snapshot.exists() else []
    latest = max((x.get('at', 0) for x in gaps), default=0)
    for feed in feeds:
        if feed.get('node') == 'cloud' and 'gaps' in feed and feed['stamp'] >= latest:
            latest, gaps = feed['stamp'], feed['gaps']
    gaps = [gap_scenario(x) for x in gaps if -120 <= now-x['at'] < 21600 and len(x.get('shops') or []) >= 2]
    gaps.sort(key=lambda x: (not x['scenario']['meets'], -x['scenario']['net']))
    # Browser health comes only from the last laptop run. A page rebuild cannot refresh Lens.
    last = max((f for f in feeds if f.get('node') == 'laptop' and not f.get('fast')),
               key=lambda f: f.get('stamp') or 0, default={})
    report = (last.get('summary') or {}).get('google_auto') or {}
    health = dict(at=last.get('stamp'), **{k:report[k] for k in ('status','until','lens_checked','direct','exact') if k in report})
    if (Path(__file__).resolve().parents[1] / 'data/runtime7/captcha.json').is_file():
        from scripts import price_bridge
        until = price_bridge.captcha_until(now)
        if until:
            health = dict(at=until-price_bridge.CAPTCHA_BREAK, status='cooldown', until=until)
    # Only the reviewed public market sample. Private summaries stay outside the site artifact.
    samples = Path(__file__).resolve().parents[1] / 'data/sold_examples7.json'
    public = json.loads(samples.read_bytes()) if samples.is_file() else []
    data={'soldExamples':[x for x in public if 0 <= now-x['at'] < 7*86400], 'lensHealth':health, 'gaps':gaps, 'items':[_slim(d, now) for d in items],'stamp':now,'links':cfg['manual'],'reserve':cfg['buffer'],
          'nodes':{f['node']+('-fast' if f['fast'] else '-full'):f['stamp'] for f in feeds},
          'rules':{'trap':valuation7.TRAP_BELOW,'hero':valuation7.SURE_FROM[True],'shoe':60,'other':valuation7.SURE_FROM[False],'thin':valuation7.THIN_FROM},
          'checks':_checks(items),'resell_stats':_resell_stats(items),'health':_health(feeds,items)}
    template=Path(__file__).with_name('board7.html').read_text('utf8')
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    result=template.replace('/*SNAPSHOT*/null',payload)
    (path/'index.html').write_text(result,'utf8')
    (path/'data.json').write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')),'utf8')
    write_json(path/'deals.json',items)
    quick_flip_src=Path(__file__).with_name('quick_flip.html')
    if quick_flip_src.exists():
        (path/'quick_flip.html').write_bytes(quick_flip_src.read_bytes())

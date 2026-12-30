"""Read retail asking prices by manufacturer code and EU size from public catalogues."""
import json
import math
import re
import time
from html import unescape
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

from . import http, match7, valuation7, value7

TTL = 86400


def snapshot():
    source = Path(__file__).resolve().parents[1] / 'data/variants7.json'
    return json.loads(source.read_bytes()) if source.exists() else {}


def valid_code(brand, raw):
    """Check normalized codes without accepting partial colour variants."""
    code = match7.norm_code(raw)
    style, colour = match7.split_code(brand, code)
    if brand in ('Nike', 'Jordan', 'Puma', 'Under Armour', 'Champion') and not colour:
        return False
    if brand == 'Carhartt WIP':
        return bool(re.fullmatch(r'I0\d{5}[A-Z0-9]{4}', code))
    formatted = style + '-' + colour if colour else code
    return code in value7.codes(brand, formatted)


def recover_codes(items, feeds, now, observations=()):
    """Reuse only an unambiguous product identity. Stock, dates and prices are never copied."""
    codes = {}
    for batch in [observations] + [f.get('items', []) for f in feeds if f.get('format') == 7]:
        for x in batch:
            if x.get('check') != 'confirmed' or not x.get('sku') or x.get('source_type') != 'store':
                continue
            at = x.get('sku_at') or x.get('read') or x.get('stamp') or 0
            if not -120 <= now - at < 7 * TTL or not valid_code(x.get('brand'), x['sku']):
                continue
            key = tuple(x.get(k) for k in ('id', 'brand', 'url', 'title'))
            if all(key):
                code = match7.norm_code(x['sku'])
                group = codes.setdefault(key, {})
                group[code] = max(at, group.get(code, 0))
    for d in items:
        if d.get('sku') or d.get('source_type') != 'store':
            continue
        key = tuple(d.get(k) for k in ('id', 'brand', 'url', 'title'))
        found = codes.get(key, {})
        if len(found) == 1:
            sku, at = next(iter(found.items()))
            d.update(sku=sku, sku_at=at)


def query(d):
    host = 'butoteka.pl' if d.get('shoe') else 'modao.pl'
    sku = str(d.get('sku') or '').upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{4,24}', sku) or not re.search(r'\d', sku):
        return None
    if not valid_code(d['brand'], sku):
        return None
    return 'https://' + host + '/szukaj?q=' + quote_plus(sku)


def product_urls(search, body, size, title='', limit=3):
    """Wyniki wyszukiwania od najbardziej podobnego do naszej nazwy. Kod sprawdza dopiero strona produktu."""
    # A search can return a near miss. Never follow arbitrary result URLs.
    if not re.fullmatch(r'[A-Za-z0-9., /]{1,12}', size):
        return []
    words = lambda s: {w for w in re.findall(r'[^\W_]{3,}', unescape(re.sub(r'<[^>]+>', ' ', s)).lower())}
    wanted, found = words(title), {}
    links = list(re.finditer(r'href="/(\d{4,10})(?:\?rozmiar=[^"]*)?"', body))
    for i, m in enumerate(links):
        card = body[m.end():links[i+1].start() if i+1 < len(links) else m.end()+1800]
        name = re.search(r'class="card-name">(.*?)</h3>', card, re.S)
        meta = re.search(r'class="card-meta">(.*?)</p>', card, re.S)
        have = words((name[1] if name else '')+' '+(meta[1] if meta else ''))
        found.setdefault(m[1], (-len(wanted & have), i))
    host = 'https://' + urlsplit(search).hostname + '/'
    return [host + k + '?rozmiar=' + quote_plus(size) for k in sorted(found, key=found.get)[:limit]]


def product_url(search, body, size, title=''):
    return next(iter(product_urls(search, body, size, title, 1)), None)


def parse(body, d, size, url, now):
    rows = {}
    for raw in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', body, re.I | re.S):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get('@type') != 'Product':
            continue
        brand = (obj.get('brand') or {}).get('name') or ''
        if brand.casefold() != d['brand'].casefold() or match7.norm_code(obj.get('mpn') or '') != match7.norm_code(d['sku']):
            continue
        if str((obj.get('size') or {}).get('name')) != size:
            continue
        if match7.misfit(obj.get('name') or '', url, d.get('title', ''), d.get('garment', ''), d.get('gender', '')):
            continue
        for opt in (obj.get('offers') or {}).get('offers') or []:
            if (not isinstance(opt, dict) or opt.get('priceCurrency') != 'PLN'
                    or opt.get('availability') != 'https://schema.org/InStock'
                    or opt.get('itemCondition') != 'https://schema.org/NewCondition'):
                continue
            host = (urlsplit(opt.get('url') or '').hostname or '').removeprefix('www.')
            price = valuation7._num(opt.get('price'))
            seller = valuation7.seller(host)
            if (not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', host) or match7.second_hand(host)
                    or not 15 <= price <= 5000 or not math.isfinite(price)):
                continue
            if seller not in rows or rows[seller]['price'] > price:
                rows[seller] = dict(store=host, price=round(price, 2), size=size, url=url, at=now,
                                    via=urlsplit(url).hostname, sku=d['sku'], brand=d['brand'])
    return list(sorted(rows.values(), key=lambda x: x['price']))[:8]


def refresh(items, previous, now, limit=24, fetch=http.fetch, seconds=90):
    """One bounded batch on full cloud and PC scans. Rotate even after a miss."""
    cache = {k: v for k, v in previous.items() if -120 <= now-v['at'] < TTL}
    # A missing model cannot be recovered by asking the same search for another size.
    misses = {k.split('|')[0] for k, v in cache.items() if v.get('no_product')}
    pending = []
    for d in items:
        if d.get('source_type') != 'store' or not d.get('sizes') or d.get('check') != 'confirmed':
            continue
        search = query(d)
        if not search or search in misses:
            continue
        hot = d.get('hot_sizes') or []
        sizes = list(dict.fromkeys(str(s) for s in d['sizes']))
        hot = {str(s).removeprefix('EU ') for s in hot}
        sizes.sort(key=lambda s: (s not in hot, s not in ('M','L','XL','38','39','42','43','44')))
        for i, size in enumerate(sizes):
            key = search + '|' + size
            if key in cache or not re.fullmatch(r'[A-Za-z0-9., /]{1,12}', size):
                continue
            # One preferred size per product first, then rotate through the rest.
            priority = (bool(i), not bool(d.get('anomaly')), not bool(d.get('flip')), -(d.get('liquidity') or 0),
                        -(d.get('discount') or 0), i, d['price'])
            pending.append((priority, key, search, size, d))
    until = time.monotonic() + seconds
    blocked, used, searches = set(), 0, {}
    # A busy catalogue must not starve second sizes forever. Prefer a model already
    # found in the comparison catalogue. Deduplicate cross-store candidates first.
    ordered = {}
    for entry in sorted(pending, key=lambda x: x[:2]):
        ordered.setdefault(entry[1], entry)
    queue = list(ordered.values())
    if limit > 1 and len(queue) > limit and not any(x[0][0] for x in queue[:limit]):
        known = {k.split('|')[0] for k, v in cache.items() if v.get('rows')}
        extra = next((x for x in queue[limit:] if x[0][0] and x[2] in known), None)
        if extra is None:
            extra = next((x for x in queue[limit:] if x[0][0] and x[2] == queue[0][2]), None)
        if extra is not None:
            queue.remove(extra)
            queue.insert(limit-1, extra)
    for _, key, search, size, d in queue:
        if used >= limit or time.monotonic() > until:
            break
        host = urlsplit(search).hostname
        if key in cache or host in blocked or search in misses:
            continue
        used += 1
        try:
            if search not in searches:
                if fetch is http.fetch:
                    time.sleep(1)
                status, body = fetch(search, retries=0, timeout=5)
                if status != 200:
                    blocked.add(host)
                    continue
                searches[search] = body
            urls = product_urls(search, searches[search], size, d.get('title') or '')
            url, rows = next(iter(urls), None), []
            for url in urls:
                if fetch is http.fetch:
                    time.sleep(1)
                status, body = fetch(url, retries=0, timeout=5)
                if status != 200:
                    blocked.add(host)
                    break
                rows = parse(body, d, size, url, now)
                if rows:
                    break
            if host in blocked:
                continue
            cache[key] = dict(at=now, rows=rows)
            if not url:
                cache[key]['no_product'] = True
                misses.add(search)
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            blocked.add(host)
    return cache


def attach(d, cache, now):
    search = query(d)
    if not search:
        return
    all_rows = []
    for size in d.get('sizes') or []:
        entry = cache.get(search + '|' + str(size))
        if not entry or not -120 <= now-entry['at'] < TTL:
            continue
        rows = [dict(x, own=valuation7.seller(x['store']) == valuation7.seller(d['url']))
                for x in entry['rows'] if x['brand'] == d['brand'] and x['sku'] == d['sku'] and x['size'] == size]
        for x in rows:
            if x['own'] and x['store'] != (urlsplit(d['url']).hostname or '').removeprefix('www.'):
                # Same group: cannot corroborate value, but its cheaper storefront can undercut us.
                x['alternate'] = True
            if -120 <= now-x['at'] < TTL:
                all_rows.append(x)
    if all_rows:
        d['comparisons'] = sorted(all_rows, key=lambda x: (x['price'], x['size']))
        rivals = [r['price'] for r in all_rows if not r['own'] or r.get('alternate')]
        if rivals:
            d['retail_ceiling'] = min(rivals)

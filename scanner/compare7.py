"""Read retail asking prices by manufacturer code and EU size from public catalogues."""
import json
import math
import re
import time
from urllib.parse import quote_plus, urlsplit

from . import http, match7, valuation7, value7

TTL = 86400


def query(d):
    host = 'butoteka.pl' if d.get('shoe') else 'modao.pl'
    sku = str(d.get('sku') or '').upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{4,24}', sku) or not re.search(r'\d', sku):
        return None
    if match7.norm_code(sku) not in value7.codes(d['brand'], sku):
        return None
    if d['brand'] in ('Nike', 'Jordan', 'Puma', 'Under Armour') and not match7.split_code(d['brand'], sku)[1]:
        return None
    return 'https://' + host + '/szukaj?q=' + quote_plus(sku)


def product_url(search, body, size):
    # A search can return a near miss. Never follow arbitrary result URLs.
    match = re.search(r'href="/(\d{4,10})(?:\?rozmiar=[^"]*)?"', body)
    if not match or not re.fullmatch(r'[A-Za-z0-9., /]{1,12}', size):
        return None
    return 'https://' + urlsplit(search).hostname + '/' + match[1] + '?rozmiar=' + quote_plus(size)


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


def refresh(items, previous, now, limit=6, fetch=http.fetch):
    """One bounded batch on full cloud scans only. Rotate even after a miss."""
    cache = {k: v for k, v in previous.items() if -120 <= now-v['at'] < TTL}
    pending = []
    for d in items:
        if d.get('source_type') != 'store' or not d.get('sizes') or d.get('check') != 'confirmed':
            continue
        search = query(d)
        if not search:
            continue
        size = str(d['sizes'][0])
        key = search + '|' + size
        if key in cache:
            continue
        # Prefer liquid items with a real markdown over cheap accessories.
        priority = (-(d.get('liquidity') or 0), -(d.get('discount') or 0), d['price'])
        pending.append((priority, key, search, size, d))
    until = time.monotonic() + 30
    blocked, used = set(), 0
    for _, key, search, size, d in sorted(pending, key=lambda x: x[:2]):
        if used >= limit or time.monotonic() > until:
            break
        host = urlsplit(search).hostname
        if key in cache or host in blocked:
            continue
        used += 1
        try:
            if fetch is http.fetch:
                time.sleep(1)
            status, body = fetch(search, retries=0, timeout=5)
            if status != 200:
                blocked.add(host)
                continue
            url = product_url(search, body, size)
            rows = []
            if url:
                if fetch is http.fetch:
                    time.sleep(1)
                status, body = fetch(url, retries=0, timeout=5)
                if status != 200:
                    blocked.add(host)
                    continue
                rows = parse(body, d, size, url, now)
            cache[key] = dict(at=now, rows=rows)
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            blocked.add(host)
    return cache


def attach(d, cache, now):
    search = query(d)
    if not search:
        return
    for size in d.get('sizes') or []:
        entry = cache.get(search + '|' + str(size))
        if not entry or not -120 <= now-entry['at'] < TTL:
            continue
        rows = [dict(x, own=valuation7.seller(x['store']) == valuation7.seller(d['url']))
                for x in entry['rows'] if x['brand'] == d['brand'] and x['sku'] == d['sku'] and x['size'] == size]
        if rows:
            d['comparisons'] = rows
            # A lower, size-specific asking price can only reduce an estimate.
            rivals = [r['price'] for r in rows if not r['own']]
            if rivals:
                d['retail_ceiling'] = min(rivals)
            return

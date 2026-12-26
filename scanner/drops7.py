"""Independent sale discovery. Catalogue offers are never confirmed sales or stock."""
import json
import re
import time
from urllib.parse import urlsplit, unquote_plus

from . import http, valuation7
from .connectors.cards import attr, num, text
from .flip_margin import margin
from .resell_radar import MIN_NET, MIN_ROI

HOSTS = ("modao.pl", "butoteka.pl")
BRANDS = re.compile(r'\b(?:adidas|nike|jordan|converse|reebok|vans|asics|puma|new balance|'
                    r'tommy jeans|tommy hilfiger|calvin klein|dickies|carhartt|the north face|salomon)\b', re.I)
EXCLUDE = re.compile(r'dzieci|junior|kids|niemowl|bieliz|skarpety|rękawiczki|klapki|komplet|zestaw|używan', re.I)


def listing(body, host):
    for card in body.split('<li class="card">')[1:]:
        card = card.split('</li>')[0]
        path = attr(card, 'href')
        tag = re.fullmatch(r'/(\d{4,10})\?rozmiar=([A-Za-z0-9+.%,-]{1,25})', path)
        pct = re.search(r'title="taniej niż 30 dni temu">↓\s*(\d+)%', card)
        price = re.search(r'<strong>([\d\s,]+) zł</strong>', card)
        label = text(card)
        if not (tag and pct and price and BRANDS.search(label) and not EXCLUDE.search(label)
                and re.search(r'\d+ sklep', label) and 35 <= int(pct[1]) < 95):
            continue
        size = unquote_plus(tag[2])
        if host == "butoteka.pl" and not 36 <= num(size) <= 46:
            continue
        yield dict(url='https://' + host + path, size=size, drop=int(pct[1]), price=num(price[1]), pid=tag[1])


def parse_product(body, info, now):
    host = urlsplit(info['url']).hostname
    shoe = host == 'butoteka.pl'
    for raw in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', body, re.I | re.S):
        try:
            p = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(p, dict) or p.get('@type') != 'Product':
            continue
        name, code = p.get('name') or '', str(p.get('mpn') or '')
        if (str(p.get('productID')) != info['pid'] or not BRANDS.search(name) or EXCLUDE.search(name)
                or not re.fullmatch(r'[\w.-]{5,32}', code)
                or (p.get('size') or {}).get('name') != info['size']):
            continue
        shops, domains = {}, {}
        for x in (p.get('offers') or {}).get('offers') or []:
            if (x.get('priceCurrency') != 'PLN' or x.get('availability') != 'https://schema.org/InStock'
                    or x.get('itemCondition') != 'https://schema.org/NewCondition'):
                continue
            u = urlsplit(x.get('url') or '')
            domain = (u.hostname or '').removeprefix('www.')
            label = (x.get('seller') or {}).get('name') or ''
            if (u.scheme != 'https' or not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', domain)
                    or domain in ('allegro.pl', 'amazon.pl', 'olx.pl', 'vinted.pl') or not label):
                continue
            # Marketplace storefront and its own site count once.
            alias = re.search(r'\(([^)]+)\)', label)
            merchant = (alias[1] if alias else label).lower().replace('-sma', '')
            merchant = {'queens': 'footshop'}.get(merchant, merchant)
            company = valuation7.seller(domain)
            merchant = domains.setdefault(company, merchant)
            price = num(x.get('price'))
            if not 15 <= price <= 3000 or price >= shops.get(merchant, {}).get('price', 3001):
                continue
            shipping = x.get('shippingDetails') or {}
            rate = shipping.get('shippingRate') or {}
            fee = rate.get('value') if (rate.get('currency') == 'PLN' and
                  (shipping.get('shippingDestination') or {}).get('addressCountry') == 'PL') else None
            shops[merchant] = dict(store=domain, price=price, fee=fee)
        rows = sorted(shops.values(), key=lambda x: x['price'])
        if len(rows) < 2 or rows[0]['price'] != info['price']:
            return None
        buy, next_price = rows[0], rows[1]['price']
        if not isinstance(buy['fee'], (int, float)) or not 0 <= buy['fee'] <= 100:
            return None
        calc = margin(dict(price=buy['price'], fee=buy['fee'], domain=buy['store'], shoe=shoe,
                           resell_gross_pln=next_price), min_net=MIN_NET, min_roi=MIN_ROI)
        if calc['target_sell'] >= next_price or buy['price'] > .75 * next_price:
            return None
        return dict(**info, name=name[:100], sku=code, color=str(p.get('color') or '')[:32],
                    at=now, shops=rows[:6], cost=calc['cost'], target=calc['target_sell'],
                    room=round(100*(1-calc['target_sell']/next_price), 1),
                    image='https://storage.'+host+'/'+info['pid']+'.webp')


def collect(now, fetch=http.fetch, limit=4):
    results = []
    deadline = time.monotonic() + 35
    for host in HOSTS:
        try:
            status, body = fetch('https://' + host + '/oferty?tanie=1', retries=0, timeout=5)
            if status != 200:
                continue
            candidates = list(listing(body, host))
            # Keep two leaders and rotate the remaining slots on subsequent scans.
            rest = candidates[2:]
            start = (now // 3600 * 2) % max(1, len(rest))
            for info in (candidates[:2] + rest[start:] + rest[:start])[:limit]:
                if time.monotonic() > deadline:
                    break
                time.sleep(1)
                status, page = fetch(info['url'], retries=0, timeout=5)
                if status in (401, 403, 429):
                    break
                if status == 200:
                    row = parse_product(page, info, now)
                    if row:
                        results.append(row)
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            continue
    return sorted(results, key=lambda x: -x['room'])

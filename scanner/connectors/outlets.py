"""Publiczne listy produktów. Każdy odczyt zachowuje lokalną walutę sklepu."""
import json
import re
from html import unescape
from urllib.parse import urljoin, urlsplit, parse_qs

from ..http import fetch
from ..core import matching as M
from ..models import Offer


def text(s):
    return ' '.join(unescape(re.sub('<[^>]+>', ' ', s)).split())


def find(pattern, s, default=''):
    m = re.search(pattern, s, re.I | re.S)
    return unescape(m[1]).strip() if m else default


def attr(s, key):
    return find(r'\b' + key + r'="([^"]*)"', s)


def number(x):
    return float(str(x or 0).replace('\xa0', '').replace(' ', '').replace(',', '.'))


def image(s):
    tag = find(r'(<img\b[^>]+>)', s)
    src = attr(tag, 'src')
    if src.startswith('/_next/image'):
        return parse_qs(urlsplit(src).query).get('url', [''])[0]
    return src


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for child in obj.values():
            yield from walk(child)
    elif isinstance(obj, list):
        for child in obj:
            yield from walk(child)


def next_data(body):
    return json.loads(re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', body, re.S)[1])


def mandm(body):
    links = list(re.finditer(r'<a\b[^>]*data-mm-id="product-description-[^"]+"[^>]*>', body))
    prev = 0
    for i, link in enumerate(links):
        a = link[0]
        chunk = body[link.end():links[i+1].start() if i+1 < len(links) else link.end()+4500]
        photo = image('<img '+body[prev:link.start()].rsplit('<img ', 1)[-1])
        prev = link.end()
        label = text(chunk[:4000])
        price = find(r'Current\s+([\d ,]+)\s*zł', label)
        if price and attr(a, 'href').startswith('/pl/pl/product/'):
            yield dict(title=attr(a, 'title'), url=attr(a, 'href'), price=price,
                       orig=find(r'Cena det\.\s+([\d ,]+)\s*zł', label), img=photo,
                       previous=find(r'Poprzednio\s+([\d ,]+)\s*zł', label))


def spar(body):
    for chunk in re.split(r'(?=<a href="/products/[^"]+" class="sp-card__image-container")', body)[1:]:
        chunk = chunk[:18000]
        title = text(find(r'class="sp-card__title-link"[^>]*>(.*?)</a>', chunk))
        price = find(r'sp-price-tag__sr-only">([\d.,]+)\s*(?:€|zł)', chunk)
        if title and price:
            sz = find(r'pointer-events:none;">([\dXSML.]+)</span>', chunk)
            yield dict(title=title, url=attr(chunk, 'href'), price=price, sizes=[sz] if sz else [],
                       orig=find(r'<del[^>]*>([\d.,]+)\s*(?:€|zł)', chunk), img=image(chunk))


def booztlet(body):
    m = re.search(r'"products"\s*:\s*\[', body)
    if not m:
        return
    try:
        arr, _ = json.JSONDecoder().raw_decode(body[m.end()-1:])
    except ValueError:
        return
    for entry in arr:
        if not isinstance(entry, dict) or entry.get('type') != 'product':
            continue
        p = entry.get('data') or {}
        if p.get('in_stock') is False:
            continue
        brand = (p.get('brand_name') or '').strip()
        name = (p.get('display_name') or p.get('product_name') or '').strip()
        href = p.get('product_url') or ''
        prices = p.get('prices') or {}
        base = (prices.get('base') or {}).get('price')
        sale = (prices.get('sale') or {}).get('price')
        optin = (prices.get('optin') or {}).get('price')
        prev = (prices.get('previous') or {}).get('price')
        cur = sale or optin or base
        if not (brand and name and href and cur):
            continue
        color = (p.get('color_name') or '').strip()
        title = (brand + ' ' + name) if brand.lower() not in name.lower() else name
        if color and color.lower() not in title.lower():
            title += ' ' + color
        media = p.get('media') or []
        img = media[0].get('url', '') if media and isinstance(media[0], dict) else ''
        sizes = [str(s).strip().upper() for s in (p.get('sizes') or []) if str(s).strip()]
        yield dict(title=title, vendor=brand, url=href, price=cur, orig=base or '',
                   low=prev or '', img=img, sizes=sizes)


def otrium(body):
    for p in walk(next_data(body)):
        if not p.get('slug') or 'regular_price' not in p or (p.get('currency') or {}).get('code') != 'PLN':
            continue
        if not p.get('available_sizes'):
            continue
        brand = p['brand']['name']
        yield dict(title=brand+' '+p['name'], vendor=brand, url='/product/'+p['slug'],
                   price=p['price'], orig=p['regular_price'], img=p.get('thumbnail'),
                   sizes=[s.replace('int-', '').upper() for s in p['available_sizes']])


def teams(body):
    for a, inner in re.findall(r'(<a [^>]+class="product-box-item[^>]+>)(.*?)</a>', body, re.S):
        if not attr(a, 'href').startswith('/p/') or 'zł' not in inner:
            continue
        title = text(find(r'class="[^"]*product-box-name[^"]*"[^>]*>(.*?)</', inner))
        name = attr(a, 'data-name')
        if not title or name not in title:
            title = attr(a, 'data-brand')+' '+name
        yield dict(title=title, vendor=attr(a, 'data-brand'), url=attr(a, 'href'),
                   price=attr(a, 'data-price'), orig=find(r'<del[^>]*>([\d ,.]+)\s*zł', inner),
                   low=find(r'Ostatnia najniższa cena\s*([\d ,.]+)\s*zł', text(inner)),
                   sizes=text(find(r'product-box-sizes[^>]*>(.*?)</div>', inner)).split(),
                   img=image(inner), sku=attr(a, 'data-id'), ptype=attr(a, 'data-category'))


def converse(body):
    for chunk in body.split('data-card-key="')[1:]:
        sl = chunk.split('"')[0]
        title = attr(find(r'(<img [^>]*>)', chunk), 'alt')
        m = re.search(r'RRP:\s*([\d., ]+) zł\s*([\d., ]+) PLN\s*\*?\s*([\d., ]+) PLN', text(chunk[:12000]))
        if m and title and sl:
            yield dict(title=title, vendor='Converse', url='/'+sl, price=m[3], orig=m[1],
                       img=image(chunk), sku=sl.split('-')[-1])


def puma(body):
    links = {k+'_'+v: href for href, k, v in re.findall(
        r'href="(/pl/pl/pd/[^"?]+/(\d+)\?swatch=(\d+))"', body)}
    for entry in walk(next_data(body)):
        for val in entry.values():
            if not isinstance(val, str) or '"productSearchHit":' not in val:
                continue
            for hit in val.split('"productSearchHit":')[1:]:
                obj, _ = json.JSONDecoder().raw_decode(hit.lstrip())
                if not obj:
                    continue
                v = obj.get('variantProduct') or {}
                key = v.get('id')
                if key not in links or not v.get('orderable'):
                    continue
                price = v['productPrice']
                yield dict(title='Puma '+v['name']+' '+v['colorName'], vendor='Puma', sku=key,
                           url=links[key], price=price.get('salePrice') or price['price'],
                           orig=price['price'], img=v.get('preview'),
                           ptype=obj['masterProduct'].get('productDivision',''))


def limango(body):
    for block in body.split('</article>'):
        link = find(r'(<a [^>]+data-testid="product-card-wrapper"[^>]+>)', block)
        if not link or not attr(link,'href').startswith('/shop/'):
            continue
        label = text(block[block.index(link):] if link in block else block[-5000:])
        vals = re.findall(r'(\d+(?:[,.]\d\d)?)\s*zł',label)
        if len(vals)!=2 or 'Cena producenta' not in label or 'Tylko z family' in label:
            continue
        yield dict(title=attr(link,'aria-label'), url=attr(link,'href'), price=vals[0],
                   orig=vals[1], img=image(block[block.find('data-testid="product-card-wrapper"'):]))


def outlet46(body):
    for chunk in re.split(r'(?=<div class="article-body )', body)[1:]:
        chunk = chunk[:14000]
        m_link = re.search(r'<a[^>]+href="([^"]+/a-\d+/?)"[^>]*title="([^"]+)"', chunk) or re.search(r'<a[^>]+title="([^"]+)"[^>]*href="([^"]+/a-\d+/?)"', chunk)
        if not m_link:
            continue
        href, title = (m_link[1], unescape(m_link[2]).strip()) if m_link[1].startswith('/') or m_link[1].startswith('http') else (m_link[2], unescape(m_link[1]).strip())
        prices = [number(p) for p in re.findall(r'(\d+[.,]\d{2})\s*€', chunk)]
        prices = [p for p in prices if 1 <= p < 2000]
        if not prices:
            continue
        cur = min(prices)
        orig = max(prices) if len(prices) >= 2 and max(prices) > cur else ''
        sizes = [text(s) for s in re.findall(r'class="availsize"[^>]*>(.*?)</span>', chunk, re.S)]
        sizes = [s for s in sizes if s and 'onesize' not in s.lower()]
        img = find(r'data-full="([^"]+)"', chunk) or image(chunk)
        yield dict(title=title, url=href, price=cur, orig=orig, img=img, sizes=sizes)


def bergzeit(body):
    # Bergzeit osadza obiekty produktow z priceForSchemaOrgOffer w JSON na stronie
    seen_ids = set()
    for m in re.finditer(r'"priceForSchemaOrgOffer"\s*:\s*"([\d.]+)"', body):
        cur = m[1]
        chunk = body[max(0, m.start()-3200):m.end()+3200]
        pid = find(r'"productId"\s*:\s*"(\d+)"', chunk) or find(r'"itemId"\s*:\s*"([^"]+)"', chunk)
        if not pid or pid in seen_ids:
            continue
        seen_ids.add(pid)
        name = find(r'"name"\s*:\s*"([^"]+)"', body[max(0, m.start()-500):m.end()+200])
        brand = find(r'"item_brand"\s*:\s*"([^"]+)"', chunk)
        orig = find(r'"old"\s*:\s*"([\d\s.,]+)(?:zł|z\\u0142)"', body[m.start():m.end()+400])
        low = find(r'"bestPrice"\s*:\s*"([\d\s.,]+)(?:zł|z\\u0142)"', body[m.start():m.end()+600])
        href = find(r'"url"\s*:\s*"(/p/[^"#]+/'+re.escape(pid.split('-')[0])+r'/)', chunk) or find(r'"url"\s*:\s*"(/p/[^"#]+)', chunk)
        img = find(r'"src"\s*:\s*"(https://static\.bergzeit\.com/[^"]+)"', body[max(0, m.start()-900):m.end()+200])
        sz = re.findall(r'"label"\s*:\s*"([XSML0-9/.-]{1,6})"\s*,\s*"url"\s*:\s*"/p/', chunk)
        if name and cur and href:
            full = (brand + ' ' + name) if brand and brand.lower() not in name.lower() else name
            yield dict(title=full, vendor=brand, url=href, price=cur, orig=orig, low=low,
                       img=img, sizes=list(dict.fromkeys(sz)))


def teamsport(body):
    for chunk in body.split('<div class="t-product__info">')[1:]:
        chunk = chunk[:4500]
        href = find(r'href="([^"]+)"[^>]*class="t-product__name"', chunk) or find(r'class="t-product__name"[^>]*href="([^"]+)"', chunk)
        title = text(find(r'class="t-product__name"[^>]*>(.*?)</a>', chunk))
        cur = find(r"class=['\"]t-price__price['\"]>([\d.,]+)\s*€", chunk)
        orig = find(r'UVP\s*([\d.,]+)\s*€', chunk)
        vendor = find(r'alt="([^"]+)"[^>]*class="t-product__manufacturer-image"', chunk)
        if title and cur and href:
            full = (vendor + ' ' + title) if vendor and vendor.lower() not in title.lower() else title
            yield dict(title=full, vendor=vendor, url=href, price=cur, orig=orig, img='')


_LOCAL_JUNK_RE = re.compile(
    r'\b(?:bulk|hurt\w*|paczka\s+ubra\w*|zestaw\s+ubra\w*|mix\s+ubra\w*|wyprzedaz\s+szafy|'
    r'replika\w*|1:1|podrob\w*|fejk\w*|fake|losow\w*|mystery|kupie|zamienie|poszukuje|'
    r'uzywan\w*|noszon\w*|uszkodz\w*|plam[ay]|dziur\w*|sprane|vintage|jak\s+now\w*|'
    r'raz\s+zaloz\w*|stan\s+bdb|stan\s+bardzo\w*|stan\s+dobr\w*|stan\s+idealn\w*)\b', re.I
)
_LOCAL_NEW_RE = re.compile(r'\b(?:now[aeiy]|z\s+metk\w*|metk[aiy]|nwt|deadstock|fabrycznie)\b', re.I)
_LOCAL_SIZE_EXPLICIT_RE = re.compile(r'(?:rozm(?:iar)?|r\.|size)\s*[:.]?\s*(XXS|XS|S|M|L|XL|XXL|2XL|3XL)(?![A-Za-z0-9-])', re.I)
_LOCAL_SIZE_BARE_RE = re.compile(r'(?<![A-Za-z0-9-])(XXS|XS|S|M|L|XL|XXL|2XL|3XL)(?![A-Za-z0-9-])')


def _extract_local_size(title):
    m = _LOCAL_SIZE_EXPLICIT_RE.search(title or '')
    if m:
        return [m.group(1).upper()]
    # Pomijamy kody typu M NK CLUB (M przed NK oznacza Men, nie rozmiar!)
    cleaned = re.sub(r'\b[MW]\s+NK\b', ' ', title or '', flags=re.I)
    m2 = _LOCAL_SIZE_BARE_RE.search(cleaned)
    return [m2.group(1).upper()] if m2 else []


def olx(body):
    m = re.search(r'window\.__PRERENDERED_STATE__\s*=\s*"(.*?)";', body or '', re.S)
    if not m:
        return
    try:
        data = json.loads(json.loads('"' + m.group(1) + '"'))
    except ValueError:
        return
    ads = ((data.get('listing') or {}).get('listing') or {}).get('ads') or []
    for a in ads:
        if not isinstance(a, dict):
            continue
        title = (a.get('title') or '').strip()
        href = (a.get('url') or '').strip()
        nt = M.norm(title)
        if not title or not href or _LOCAL_JUNK_RE.search(nt) or not _LOCAL_NEW_RE.search(nt):
            continue
        if M.brand_of(title, '') not in ('Nike', 'Jordan', 'adidas'):
            continue
        params = {p.get('key'): (p.get('normalizedValue') or p.get('value') or '') for p in (a.get('params') or []) if isinstance(p, dict)}
        if str(params.get('state', '')).lower() != 'new':
            continue
        pr = ((a.get('price') or {}).get('regularPrice') or {}).get('value')
        try:
            price = float(pr)
        except (TypeError, ValueError):
            continue
        if not 25 <= price <= 450:
            continue
        raw_sz = str(params.get('size', '')).strip().upper()
        sz = [raw_sz] if raw_sz and raw_sz != 'OTHER' else _extract_local_size(title)
        photos = a.get('photos') or []
        img = photos[0] if photos and isinstance(photos[0], str) else ''
        vendor = str(params.get('fashionbrand') or '').strip()
        yield dict(title=title, vendor=vendor, url=href, price=price, orig='', img=img,
                   sizes=sz, source_type='local', merchant='OLX · Nowe')


def allegro_local(body):
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', body or '', re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        entries = data.get('itemListElement') if isinstance(data, dict) else []
        if not isinstance(entries, list):
            continue
        for entry in entries:
            p = entry.get('item') if isinstance(entry, dict) and isinstance(entry.get('item'), dict) else entry
            if not isinstance(p, dict) or p.get('@type') != 'Product':
                continue
            title = unescape(str(p.get('name') or '')).strip()
            off = p.get('offers') or {}
            if isinstance(off, list):
                off = off[0] if off else {}
            href = str(off.get('url') or p.get('url') or '').strip()
            if not title or not href:
                continue
            nt = M.norm(title)
            if _LOCAL_JUNK_RE.search(nt) or not _LOCAL_NEW_RE.search(nt):
                continue
            try:
                price = number(off.get('price'))
            except ValueError:
                continue
            if not 25 <= price <= 450:
                continue
            img = p.get('image') or ''
            if isinstance(img, list):
                img = img[0] if img else ''
            if isinstance(img, dict):
                img = img.get('url') or img.get('contentUrl') or ''
            yield dict(title=title, vendor='', url=href, price=price, orig='', img=str(img),
                       sizes=_extract_local_size(title), source_type='local', merchant='Allegro Lokalnie · Nowe')


def aboutyou(body):
    """Kafelki działu marki. Strona podaje cenę, cenę przed obniżką, najniższą z 30 dni i rozmiary."""
    money = lambda tag, s: find(r'([\d ,.\xa0]+)\s*zł', text(find(r'data-testid="'+tag+r'"[^>]*>(.*?</span>(?:</div>)?.{0,300})', s)))
    for chunk in re.split(r'data-testid="productTile-(?=\d)', body)[1:]:
        chunk = re.split(r'data-testid="productTileTracker-', chunk)[0]
        link = find(r'href="(/p/[^"?]+)', chunk)
        brand = text(find(r'data-testid="brandName"[^>]*>(.*?)</p>', chunk))
        name = text(find(r'data-testid="productName"[^>]*>(.*?)</p>', chunk))
        price = money('finalPrice', chunk)
        # „od 99 zł” to cena tylko części rozmiarów, więc nie pokazujemy jej jako ceny oferty.
        if not (link and brand and name and price) or re.search(r'>\s*od\s', find(r'data-testid="finalPrice"(.{0,200})', chunk)):
            continue
        alt = unescape(attr(find(r'(<img[^>]+productImageView[^>]+>)', chunk), 'alt'))
        # Sklep nazywa bluzy „Bluzka sportowa” i dokleja opis kroju, który nic nie mówi o modelu.
        name = re.sub(r'^\w+ krój ', '', name.replace('Bluzka sportowa', 'Bluza sportowa'))
        color = find(r' w kolorze ([^:]+)', alt)
        low = find(r'data-testid="lowestProductPrice30D"(.*?)</div></div>', chunk)
        sizes = find(r'data-testid="SizesContainer"[^>]*>\s*Dostępne rozmiary:\s*([^<]+)', chunk)
        yield dict(title=brand+' '+name+(' '+color if color else ''), vendor=brand, url=link, price=price,
                   orig=money('originalPrice', chunk), low=find(r'([\d ,.\xa0]+)\s*zł', text(low)),
                   img=find(r'src="(https://cdn\.aboutstatic\.com/[^"?]+)', chunk),
                   sizes=[plain_size(s) for s in sizes.split(',') if s.strip()])


def plain_size(s):
    return re.sub(r'\s+(?:ROZMIARY NORMALNE|(?:X )?REGULAR)$', '', str(s).strip().upper())


def json_ld(body):
    for raw in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', body or '', re.I | re.S):
        try:
            yield from walk(json.loads(raw))
        except ValueError:
            continue


def futbolemotion(body):
    for p in json_ld(body):
        offer = p.get('offers')
        if p.get('@type') != 'Product' or 'productId' not in p or not isinstance(offer, dict):
            continue
        if offer.get('priceCurrency') != 'PLN' or offer.get('availability') != 'InStock':
            continue
        # Marka jest tylko w adresie: /pl/kup/koszulka/adidas/tiro-19...
        parts = urlsplit(p.get('url') or '').path.strip('/').split('/')
        if len(parts) < 5 or parts[1] != 'kup':
            continue
        brand = parts[3].replace('-', ' ')
        extra = {x.get('name'): x.get('value') for x in offer.get('extraPriceData') or [] if isinstance(x, dict)}
        yield dict(title=(brand.title() if brand != 'adidas' else brand)+' '+p['name'], vendor=brand, url=p['url'],
                   price=offer['price'], orig=find(r'([\d ,.\xa0]+)\s*zł', str(extra.get('OriginalPrice') or '')),
                   img=p.get('image'), ptype=parts[2].replace('-', ' '))


def tradeinn(body):
    """Lista marki. Sklep nie podaje tu ceny przed obniżką, dlatego okazję pokaże dopiero nasza historia cen."""
    for link, inner in re.findall(r'<a href="((?:https://www\.tradeinn\.com)?/[^"]+/p)" title="[^"]*">(.*?)</a>', body, re.S):
        title = text(find(r'js-nombre_producto_listado">(.*?)</', inner))
        price = find(r'js-precio_producto[^>]*>\s*zł\s*([\d.,]+)', inner)
        if title and price and 'odnowiony' not in title.lower():
            yield dict(title=title, url=link, price=price, img=attr(find(r'(<img[^>]+js-image_list_product[^>]+>)', inner), 'data-src'))


PARSERS = dict(aboutyou=aboutyou, futbolemotion=futbolemotion, tradeinn=tradeinn, limango=limango, mandm=mandm, sportspar=spar, otrium=otrium, teams=teams,
               converse=converse, puma=puma, booztlet=booztlet, outlet46=outlet46,
               bergzeit=bergzeit, teamsport=teamsport, olx=olx, allegro_local=allegro_local)


def parse(body, store, fx):
    url = store['url']
    cur = store['currency']
    rate = fx[cur]
    seen = set()
    for row in PARSERS[store['connector']](body):
        title = row['title'].strip()
        brand = M.brand_of(title, row.get('vendor',''))
        link = urljoin(url, row['url'])
        if (not brand or not title or link in seen or link == url or
                M.domain_of(link) != M.domain_of(url) or not link.startswith('https://')):
            continue
        try:
            raw = number(row['price'])
            price, orig, low, prev = [round(number(row.get(k))*rate, 2) for k in ('price','orig','low','previous')]
        except ValueError:
            continue
        if not 0 < price < 100000:
            continue
        seen.add(link)
        pt = row.get('ptype','')
        offer = Offer(store['id'],store['name'],title,brand,link,price,orig if orig>price else None,
                      currency=cur, raw_price=raw, shipping_pln=round(store['shipping_to_pl']*rate,2),
                      image=urljoin(url,row['img']) if row.get('img') else '', sizes=row.get('sizes',[]),
                      category=M.category_of(title,pt), sku=row.get('sku',''), ptype=pt,
                      omnibus_pln=low or None)
        offer.list_previous = prev or None
        if row.get('source_type'):
            offer.source_type = row['source_type']
        if row.get('merchant'):
            offer.merchant = row['merchant']
        yield offer


def fetch_store(store, fx, max_pages=1):
    import time
    all_offers = []
    seen = set()
    conn = store['connector']
    pages = max(1, int(max_pages or 1)) if conn in ('sportspar', 'otrium', 'outlet46') else 1
    for pg in range(1, pages + 1):
        if pg == 1:
            url = store['url']
        else:
            p_key = 'p' if conn == 'outlet46' else 'page'
            url = store['url'] + ('&' if '?' in store['url'] else '?') + f'{p_key}={pg}'
        if pg > 1:
            time.sleep(0.4)
        status, body = fetch(url)
        if status == 200 and conn == 'aboutyou' and 'productTile-' not in body:
            time.sleep(4)             # sklep czasem oddaje stronę bez listy, jedno ponowienie wystarcza
            status, body = fetch(url)
        if status != 200:
            return (all_offers, None) if all_offers else ([], str(status))
        batch = [o for o in parse(body, store, fx) if o.url not in seen]
        if not batch:
            break
        for o in batch:
            seen.add(o.url)
        all_offers.extend(batch)
    return all_offers, None


def verify(offer, kind, rate):
    """Potwierdzenie podstrony dla najważniejszych ofert. Nie zgadujemy rozmiarów."""
    status, body = fetch(offer.url, timeout=10, use_cache=True, fresh_ttl=1800.0)
    if status != 200:
        return str(status)
    if kind == 'mandm':
        block = find(r'(<select[^>]+id="selectSku".*?</select>)', body)
        sizes = [v.split('/')[-1] for attrs,v in re.findall(r'<option([^>]*?value="([^"]+)"[^>]*)>',block)
                 if 'disabled' not in attrs and v]
        raw = find(r'Current</dt>\s*<dd>([\d.,\s]+)zł', body)
        if not raw or not block:
            return 'unknown'
        if not sizes:
            return 'sold'
    elif kind == 'sportspar':
        raw = find(r'sp-price-tag__sr-only">([\d.,]+)\s*(?:€|zł)', body)
        sizes = [text(inner) for attrs,inner in re.findall(r'<button([^>]*)>(.{0,400}?)</button>',body,re.S)
                 if 'option-tile-text__text' in inner and 'disabled' not in attrs]
        if not raw or not sizes:
            return 'unknown'
    elif kind == 'outlet46':
        if re.search(r'schema\.org/(?:SoldOut|OutOfStock)', body, re.I) and not re.search(r'schema\.org/InStock', body, re.I):
            return 'sold'
        raw = find(r'"price"\s*:\s*"?([\d.,]+)"?', body) or find(r'(\d+[.,]\d{2})\s*€', body)
        from .html import page_stock
        sizes = page_stock(body, offer.url, offer.category)
        if sizes == []:
            return 'sold'
        if not sizes:
            sizes = [text(inner) for attrs, inner in re.findall(r'<option\b([^>]*)>(.*?)</option>', body, re.S)
                     if 'disabled' not in attrs.lower() and re.fullmatch(r'(?:XXS|XS|S|M|L|XL|XXL|2XL|3XL|\d{2}(?:[.,]5)?)', text(inner), re.I)]
        sizes = list(dict.fromkeys(s for s in sizes if s and 'onesize' not in s.lower()))
        if not sizes and re.search(r'ausverkauft|nicht\s+verfügbar|leider\s+vergriffen', body, re.I):
            return 'sold'
        if not raw:
            return 'unknown'
        if sizes:
            offer.sizes = sizes
        if abs(number(raw)*rate-offer.price_pln) > 1.5:
            return 'changed'
        return 'confirmed' if sizes else 'unknown'
    elif kind == 'limango':
        from .html import _extract_embedded_platform_sizes
        sizes = _extract_embedded_platform_sizes(body, offer.category)
        if sizes:
            offer.sizes = sizes
            return 'confirmed'
        if 'sizeOptionOutOfStock' in body and not sizes:
            return 'sold'
        return 'unknown'
    elif kind == 'aboutyou':
        variants = [v for g in json_ld(body) for v in (g.get('hasVariant') or []) if isinstance(v, dict)]
        live = [v for v in variants if str((v.get('offers') or {}).get('availability')).endswith('/InStock')
                and (v.get('offers') or {}).get('priceCurrency') == 'PLN']
        if not variants:
            return 'unknown'
        if not live:
            return 'sold'
        raw = min(number(v['offers']['price']) for v in live)
        sizes = [plain_size(v['size']) for v in live if number(v['offers']['price']) == raw and v.get('size')]
        if not sizes:
            return 'unknown'
    elif kind in ('futbolemotion', 'tradeinn'):
        product = next((p for p in json_ld(body) if p.get('@type') == 'Product' and p.get('offers')), None)
        if not product:
            return 'unknown'
        rows = product['offers'] if isinstance(product['offers'], list) else [product['offers']]
        rows = [r for r in rows if isinstance(r, dict) and r.get('priceCurrency') == 'PLN']
        live = [r for r in rows if str(r.get('availability')).endswith('/InStock')]
        if not rows:
            return 'unknown'
        if not live:
            return 'sold'
        code = str(product.get('mpn') if kind == 'tradeinn' else product.get('sku') or '')
        from ..value7 import codes
        found = codes(offer.brand, code)
        if len(found) == 1 and not offer.sku:
            offer.sku = code if codes(offer.brand, code) and re.fullmatch(r'[A-Za-z0-9 ./-]{5,20}', code) else found.pop()
        if kind == 'futbolemotion':
            # Rozmiary na tej stronie doczytują się osobno, więc potwierdzamy cenę i kod, ale nie rozmiar.
            return 'changed' if abs(number(live[0]['price'])*rate-offer.price_pln) > .02 else 'unknown'
        raw = min(number(r['price']) for r in live)
        sizes = [str(r.get('size') or '').upper() for r in live if number(r['price']) == raw and r.get('size')]
        if not sizes:
            return 'unknown'
    elif kind == 'otrium':
        from .html import shop_code
        if not offer.sku:
            offer.sku = shop_code(body, offer.brand, 'otrium.pl')
        return 'unknown'
    else:
        return 'unknown'
    if abs(number(raw)*rate-offer.price_pln) > .02:
        return 'changed'
    offer.sizes = sizes
    return 'confirmed'

"""Evidence used only by the local sales reader. No buyer or order identifiers in output."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from statistics import median

from . import match7, value7

DAY = 86400
WINDOW = 90 * DAY
SOURCES = ("vinted", "allegro", "ebay")
NOISE = re.compile(r'\b(?:bundle|lot|pack|komplet|zestaw|pakiet|replica|rep[lł]ika|fake|podr[oó]bk\w*|'
                   r'kids?|dzieci\w*|junior|toddler|used|używan\w*|worn|damaged|uszkodz\w*|box only|'
                   r'pre[ -]?owned|only box|samo pudełko|bez met\w*|without tags|nwot|GS|TD|PS)\b',re.I)
NEW = re.compile(r'\b(?:DS|NWT|BNWT|BNIB|now\w{1,2} z metk\w+|new with (?:tags|box))\b',re.I)


def when(raw):
    try:
        dt = datetime.fromisoformat(str(raw).removesuffix(' (approx.)').replace('Z','+00:00'))
        return int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0


def money(raw):
    try:
        n = Decimal(str(raw).strip().replace(',', '.'))
        if n.is_finite() and 0 < n <= 50000 and n == n.quantize(Decimal('.01')):
            return float(n)
    except (InvalidOperation, ValueError):
        pass
    return 0


def size(raw):
    return re.sub(r'^EU\s*', '', str(raw or '').upper().strip()).replace(',', '.')


def catalog(items):
    result = {}
    for d in items:
        if not d.get('basis') or not d.get('sku') or d.get('condition_grade') != 'DS':
            continue
        key = (d['brand'],match7.norm_code(d['sku']))
        result.setdefault(key, set()).update(size(s) for s in d['sizes'])
    return result


def variant(index, title, external='', brand='', sku='', label='', condition=''):
    """Exact variant only. Allow seller inventory identifiers like A12563C|EU 37|DS."""
    text = str(title or '') + ' ' + str(external or '')
    if NOISE.search(text) or len(text) > 500:
        return
    if condition:
        if condition.strip().upper() not in ('DS','NWT','NEW_WITH_TAGS','NEW WITH TAGS','NOWY Z METKĄ'):
            return
    elif not NEW.search(text):
        return
    tags = str(external or '').split('|')
    if len(tags) == 3 and tags[-1].upper() == 'DS':
        if sku and match7.norm_code(sku) != match7.norm_code(tags[0]):
            return
        sku = tags[0]
        if label and size(label) != size(tags[1]):
            return
        label = tags[1]
    matches = set()
    for b in {b for b,_ in index}:
        for c in value7.codes(b,text):
            if (b,c) in index:
                matches.add((b,c))
    if sku:
        matches.update(k for k in index if k[1] == match7.norm_code(sku) and (not brand or k[0].casefold()==brand.casefold()))
    if len(matches) != 1:
        return
    key, = matches
    b,c = key
    if (brand and b.casefold()!=brand.casefold()) or (sku and match7.norm_code(sku)!=c) or value7.codes(b,text)-{c}:
        return
    if not sku and not re.search(r'(?<!\w)'+re.escape(b)+r'(?!\w)',text,re.I):
        return
    sizes = {size(label)} if label else set()
    for m in re.finditer(r'\b(?:EU|rozmiar|rozm\.?|size)\s*[:=]?\s*(XX?S|S|M|L|X{1,3}L|\d{2}(?:[.,]\d)?)\b(?![./-]\d)',text,re.I):
        sizes.add(size(m[1]))
    if len(sizes) == 1 and sizes <= index[key]:
        return (*key, sizes.pop())


def order_fields(source, order):
    """Price of one paid item in PLN, excluding delivery and refunded/bundle orders."""
    if order.get('refunds') or order.get('refunded') or order.get('cancelled'):
        return
    if source=='vinted':
        if order.get('status')!='COMPLETED' or order.get('currency')!='PLN' or len(order.get('items') or [])!=1:
            return
        item = order['items'][0]
        price = money(order.get('amount'))
        if not price or price != money(item.get('price')):
            return
        return (order.get('id'), order.get('created_at'), price, item.get('title'), item.get('item_reference'))
    if source=='allegro':
        payment = order.get('payment') or {}
        if (order.get('status')!='READY_FOR_PROCESSING' or (order.get('fulfillment') or {}).get('status')!='PICKED_UP'
                or not payment.get('finishedAt') or payment.get('type')!='ONLINE' or len(order.get('lineItems') or [])!=1
                or order.get('discounts') or order.get('surcharges')):
            return
        item = order['lineItems'][0]
        offer = item.get('offer') or {}
        amount = item.get('price') or {}
        paid = payment.get('paidAmount') or {}
        due = (order.get('summary') or {}).get('totalToPay') or {}
        if (item.get('quantity')!=1 or item.get('discounts') or not money(amount.get('amount'))
                or any(x.get('currency')!='PLN' for x in (amount,paid,due))
                or money(paid.get('amount')) != money(due.get('amount'))
                or money(paid.get('amount')) < money(amount.get('amount'))):
            return
        return (item.get('id'), item.get('boughtAt'), money(amount['amount']), offer.get('name'), (offer.get('external') or {}).get('id'))


def private_stats(records, index, now):
    """Rebuild from the current snapshot. Never count duplicates, conflicting rows or cancelled orders."""
    rows, bad = {}, set()
    for source, order in records:
        try:
            if source not in SOURCES:
                continue
            if 'sold_pln' in order:
                ident, date, price = order.get('transaction_id'), order.get('sold_at'), money(order['sold_pln'])
                key = variant(index,'',brand=order['brand'],sku=order['sku'],label=order['size'],condition=order['condition'])
                if order.get('status')!='COMPLETED' or order.get('quantity')!='1' or not all(order.get(x) for x in ('brand','sku','size','condition')):
                    bad.add((source,str(ident)))
                    continue
            else:
                res = order_fields(source, order)
                if not res:
                    if source=='allegro':
                        bad.update((source,str(x.get('id'))) for x in order.get('lineItems',[]))
                    else:
                        bad.add((source,str(order.get('id'))))
                    continue
                ident, date, price, title, ref = res
                key = variant(index,title,ref)
            tag = source,str(ident)
            at = when(date)
            if not ident or not key or not 0 <= now-at < WINDOW or not price:
                continue
            record = key,at,price
            if rows.setdefault(tag,record)!=record:
                bad.add(tag)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    groups = defaultdict(list)
    for tag,(key,at,price) in rows.items():
        if tag not in bad:
            groups[key].append((price,at,tag[0]))
    out=[]
    for (brand,sku,label), group in groups.items():
        prices = sorted(p for p,_,_ in group)
        n = len(group)
        low = prices[(n-1)//4]
        high = prices[3*n//4]
        last = max(x[1] for x in group)
        out.append(dict(brand=brand,sku=sku,size=label,count=n,p25=low,median=round(median(prices),2),
                        last=last,expires=min(min(x[1] for x in group)+WINDOW, now+DAY),
                        reliable=n>=3 and last>now-30*DAY and high<=low*1.6 and prices[-1]<=prices[0]*2.5,
                        sources=sorted({x[2] for x in group})))
    return out


def public_stats(d, source, table, at, query, total):
    """Visible lookup rows only. USD research is separate from local settled PLN orders."""
    if source not in ('vinted','ebay') or not table or table[0][:2]!=['ITEM','SOLD FOR']:
        return
    code=match7.norm_code(d['sku'])
    by_size=defaultdict(list)
    checked=0
    for row in table[1:]:
        if len(row)<3 or not row[1].startswith('$'):
            continue
        title=row[0]
        price=money(row[1][1:].replace(',',''))
        stamp=when(row[2])
        if not price or not 0<=at-stamp<WINDOW:
            continue
        checked+=1
        if NOISE.search(title) or value7.codes(d['brand'],title)!={code}:
            continue
        labels = re.findall(r'\bEU\s*(\d{2}(?:[.,]\d)?)\b(?![.,/-]\d)',title,re.I) if d.get('shoe') else re.findall(r'\b(?:size|sz)\s+(XX?S|S|M|L|X{1,3}L)\b',title,re.I)
        if source=='vinted' and not d.get('shoe') and len(row)>3:
            labels.append(row[3])
        labels={size(x) for x in labels}
        if len(labels)!=1 or not labels <= {size(s) for s in d['sizes']}:
            continue
        by_size[labels.pop()].append((price,stamp))
    return dict(brand=d['brand'],sku=code,source=source,at=at,query=query,total=total,reviewed=checked,
                matches=[dict(size=s,count=len(a),usd=median(x[0] for x in a),last=max(x[1] for x in a))
                         for s,a in by_size.items()])

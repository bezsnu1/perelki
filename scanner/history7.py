"""Historia lokalna. Zmiany ceny w walucie źródłowej, osobno dla każdego rozmiaru."""
import hashlib
import sqlite3
from urllib.parse import urlsplit, parse_qsl, urlencode
from .core.matching import clean_size_token

DAY = 86400


def sizes(o):
    return sorted({clean_size_token(s).upper().replace(',', '.').removeprefix('EU ').strip()
                   for s in o.sizes if s} - {''})


def url_key(url):
    u = urlsplit(url)
    query = [(a,b) for a,b in parse_qsl(u.query) if not a.startswith('utm_') and a not in ('gclid','fbclid')]
    return u.netloc.lower().removeprefix('www.')+u.path.rstrip('/')+'?'+urlencode(sorted(query))


def uid(key):
    return hashlib.sha256(key.encode()).hexdigest()[:32]


def connect(path):
    db = sqlite3.connect(path, timeout=60)
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    PRAGMA busy_timeout=60000;
    CREATE TABLE IF NOT EXISTS product(id INTEGER PRIMARY KEY, ref TEXT UNIQUE, url TEXT, title TEXT,
      currency TEXT, size TEXT, last INTEGER, changed INTEGER, seen INTEGER);
    CREATE TABLE IF NOT EXISTS prices(id INTEGER, stamp INTEGER, cents INTEGER, PRIMARY KEY(id,stamp)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS quotes(ref TEXT PRIMARY KEY, stamp INTEGER, payload TEXT);
    CREATE TABLE IF NOT EXISTS limits(domain TEXT PRIMARY KEY, until INTEGER);
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    """)
    return db


def track(db, offers, now):
    """Zwróć poprzednią cenę i minima sprzed obecnej zmiany. Bez fikcyjnej historii dla nowych ofert."""
    now = int(now)
    rows = {r[0]:r[1:] for r in db.execute('SELECT ref,id,last,changed,seen FROM product')}
    first_map = dict(db.execute('SELECT id, min(stamp) FROM prices GROUP BY id').fetchall())
    result = {}
    seen = set()
    with db:
        for o in offers:
            price = round((o.raw_price or o.price_pln)*100)
            if price <= 0:
                continue
            fx = o.price_pln/price
            base = url_key(o.url)+'|'+o.currency+'|'
            for size in sizes(o) or ['?']:
                ref = uid(base+size)
                if ref in seen:
                    continue
                seen.add(ref)
                if ref not in rows:
                    pk = db.execute('INSERT INTO product(ref,url,title,currency,size,last,changed,seen) VALUES(?,?,?,?,?,?,?,?)',
                                    (ref,o.url,o.title,o.currency,size,price,now,now)).lastrowid
                    db.execute('INSERT INTO prices VALUES(?,?,?)',(pk,now,price))
                    first_map[pk] = now
                    continue
                pk,last,changed,seen_at = rows[ref]
                first_ts = first_map.get(pk) or changed or now
                if now <= seen_at:
                    continue
                if seen_at < now-30*DAY:
                    db.execute('DELETE FROM prices WHERE id=?',(pk,))
                    db.execute('UPDATE product SET last=?,changed=?,seen=? WHERE id=?',(price,now,now,pk))
                    db.execute('INSERT INTO prices VALUES(?,?,?)',(pk,now,price))
                    first_map[pk] = now
                    continue
                if price != last:
                    db.execute('UPDATE product SET last=?,changed=?,seen=? WHERE id=?',(price,now,now,pk))
                    db.execute('INSERT INTO prices VALUES(?,?,?)',(pk,now,price))
                else:
                    db.execute('UPDATE product SET seen=? WHERE id=?',(now,pk))
                # Zmiana waluty nie tworzy zdarzenia. Minimum uwzględnia cenę na początku okna.
                cutoff = now if last!=price else changed
                if cutoff < now-30*DAY:
                    result.setdefault(id(o),dict(low30=round(price*fx,2),drop=0,first_seen=first_ts))
                    continue
                events = db.execute("""SELECT stamp,cents FROM prices WHERE id=? AND stamp>=
                     coalesce((SELECT max(stamp) FROM prices WHERE id=? AND stamp<=?),0)
                     AND stamp<? ORDER BY stamp""",(pk,pk,now-30*DAY,cutoff)).fetchall()
                if not events:
                    if last==price:
                        result.setdefault(id(o),dict(low30=round(price*fx,2),drop=0,first_seen=first_ts))
                    continue
                low = min(v for _,v in events)
                prev = events[-1][1]
                drop = round(100*(1-price/prev),1) if cutoff>=now-DAY and seen_at>=now-DAY else 0
                hist = dict(low30=round(low*fx,2),prev=round(prev*fx,2),changed=cutoff,
                            drop=drop,drop_size=size,low_drop=round(100*(1-price/low),1),
                            first_seen=first_ts)
                if drop > result.get(id(o),{}).get('drop',-100000):
                    result[id(o)] = hist
        if db.execute("SELECT 1 FROM meta WHERE k='prune' AND CAST(v AS INTEGER)>?",(now-DAY,)).fetchone() is None:
            db.execute("DELETE FROM prices WHERE id IN (SELECT id FROM product WHERE seen<?)",(now-90*DAY,))
            db.execute("DELETE FROM product WHERE seen<?",(now-90*DAY,))
            db.execute("""DELETE FROM prices WHERE stamp<? AND stamp<(SELECT max(p.stamp) FROM prices p
                          WHERE p.id=prices.id AND p.stamp<=?)""",(now-90*DAY,now-90*DAY))
            db.execute('DELETE FROM quotes WHERE stamp<?',(now-7*DAY,))
            db.execute("INSERT OR REPLACE INTO meta VALUES('prune',?)",(now,))
    return result

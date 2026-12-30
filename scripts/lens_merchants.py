"""Small, fixed set of merchant product routes for unattended price checks."""
import http.client as client
import re
import time
from urllib.parse import urlsplit

from scanner import http, match7, valuation7
from scripts import lens_store_checker

# Never request arbitrary result URLs or follow redirects. Query parameters may select
# another colour or contain tracking information, so accept only clean product paths.
ROUTES = {
    "intersport.pl": r"/[\w-]+\.html",
    "unisport.pl": r"/[\w-]+/[\w-]+/\d+/?",
    "sportano.pl": r"/p/\d+/[\w-]+/?",
    "modivo.pl": r"/p/[\w-]+/?",
    "skstore.eu": r"/[\w-]+\.html",
    "warsawsneakerstore.com": r"/[\w-]+\.html",
    "sklepmartes.pl": r"/[\w-]+\.html",
    "boozt.com": r"/pl/pl/[\w-]+/[\w-]+_\d+(?:/\d+)?",
    "booztlet.com": r"/pl/pl/[\w-]+/[\w-]+_\d+(?:/\d+)?",
    "aboutyou.pl": r"/p/[\w-]+/[\w%-]+-\d+",
    "tradeinn.com": r"/\w+/pl/[^/?#]+/\d+/p",
    "pl.futbolemotion.com": r"/pl/kup/[\w-]+/[\w-]+/[\w-]+",
    "jdsports.pl": r"/[\w-]+/[\w-]+/[\w-]+(?:/[\w-]+)*",
    "50style.pl": r"/[\w-]+/[\w-]+/[\w-]+(?:/[\w-]+)*",
    "sklep.sizeer.com": r"/[\w-]+/[\w-]+/[\w-]+(?:/[\w-]+)*",
    "adidas.pl": r"/[\w-]+/[A-Za-z0-9-]+\.html",
    "r-gol.com": r"/[\w-]+,p-\d+",
    "11teamsports.pl": r"/p/[\w-]+",
    "top4running.pl": r"/p/[\w-]+",
    "eastend.pl": r"/[\w-]+/\d+-\d+-[\w-]+\.html",
    "eobuwie.com.pl": r"/p/[\w-]+",
    "decathlon.pl": r"/p/(?:mp/)?[\w-]+/[\w-]+(?:/[\w-]+)?",
    "8a.pl": r"/[\w-]+",
    "footshop.pl": r"/pl/[\w-]+/\d+-[\w-]+\.html",
    "answear.com": r"/p/[\w-]+",
    "sportgrand.pl": r"/product-pol-\d+-[\w-]+\.html",
    "sporttiw.pl": r"/product-pol-\d+-[\w-]+\.html",
    "butomaniak.pl": r"/product-pol-\d+-[\w-]+\.html",
    "butyjana.pl": r"/[\w-]+\.html",
    "supersklep.pl": r"/i\d+-[\w-]+",
    "miniramp.pl": r"/product-pol-\d+-[\w-]+\.html",
}


def merchant(url):
    try:
        p = urlsplit(url)
        key = (p.hostname or "").removeprefix("www.")
        if (p.scheme == "https" and p.netloc == p.hostname and not p.query and not p.fragment
                and key in ROUTES and len(p.path) <= 320 and p.path.isascii()
                and re.fullmatch(ROUTES[key], p.path)):
            return key
    except (ValueError, TypeError):
        pass
    return ""


def get_page(url):
    if not merchant(url) or http.refusal(url)[0]:
        return ""
    p = urlsplit(url)
    connection = client.HTTPSConnection(p.hostname, timeout=5)
    try:
        connection.request("GET", p.path, headers={"User-Agent": "Perelki/1.0 (+https://github.com/bezsnu1/perelki)",
                                                  "Accept": "text/html", "Accept-Encoding": "identity"})
        response = connection.getresponse()
        http._record_refusal(url, response.status, response.getheader("Retry-After"))
        if response.status != 200 or "text/html" not in response.getheader("Content-Type", "").lower():
            return ""
        body = response.read(4_000_001)
        return body.decode("utf8", "replace") if len(body) <= 4_000_000 else ""
    except (OSError, client.HTTPException):
        return ""
    finally:
        connection.close()


def enrich(job, raw, rec, visited, fetch=get_page):
    """Bind the retailer's price to the original SKU, not a SKU suggested by Google."""
    known = {x["url"]: x for x in rec.get("live_stores") or []}
    removed = set()
    for hit in (raw.get("matched_urls") or [])[:5]:
        url = hit.get("url") if isinstance(hit, dict) else ""
        host = merchant(url)
        seller = valuation7.seller(host) if host else ""
        if (not host or seller in visited or seller == valuation7.seller(job["domain"])
                or len(visited) >= 4 or hit.get("gone")):
            continue
        visited.add(seller)
        try:
            body = fetch(url)
            if not body:
                continue
            q = lens_store_checker.parse_store_page(body, url, brand=job["brand"], sku=job.get("sku") or "",
                                                    title=job["title"], garment=job["garment"], gender=job.get("gender", ""))
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            continue
        if not q.get("ok") or q.get("currency") != "PLN":
            if q.get("in_stock") is False or q.get("reason", "").startswith(("misfit", "brand_mismatch", "noise")):
                known.pop(url, None)
                removed.add(url)
            continue
        quote = {k: q[k] for k in ("store", "price", "url", "match", "why", "code", "name", "in_stock", "live")}
        known[url] = dict(quote, at=int(time.time()), via=job["mode"], auto=True)
    if known or removed:
        rec.update(live_stores=list(known.values()), removed_urls=sorted(removed))
    return rec

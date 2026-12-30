"""Independent observations for v17. Google results are offers, never completed sales."""
from __future__ import annotations

import math
import re
from urllib.parse import urlsplit

from . import match7, valuation7, value7

# Without a full colour-specific code a cached quote must not be shared between products.
REUSABLE = {"Nike", "Jordan", "adidas", "Under Armour", "Puma", "Converse", "New Balance",
            "Reebok", "Vans", "Dickies", "Salomon"}
MAX_AGE = 86400


def index_prices(prices, now):
    by_code = {}
    for url, q in prices.items():
        if not isinstance(q, dict) or not q.get("ok") or q.get("in_stock", True) is not True:
            continue
        at, price = q.get("at"), q.get("price")
        if not isinstance(at, (int, float)) or not -120 <= now - at <= MAX_AGE:
            continue
        if not isinstance(price, (float, int)) or not 15 <= price <= 2500 or q.get("currency") != "PLN":
            continue
        code = match7.norm_code(q.get("code") or "")
        if not code or "exact" not in (q.get("m") or {}).values():
            continue
        try:
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.username is not None or not u.hostname.endswith(".pl"):
                continue
        except ValueError:
            continue
        if match7.second_hand(u.hostname) or valuation7.COMPARE_RE.search(valuation7.seller(url)):
            continue
        by_code.setdefault(code, []).append(dict(url=url, store=u.hostname.removeprefix("www."), name=q.get("name") or "",
                                                  code=code, match="exact", price=price, live=True, in_stock=True, at=at,
                                                  previous_price=q.get("previous_price"), previous_at=q.get("previous_at")))
    return by_code


def attach_prices(d, index):
    brand, sku = d.get("brand"), d.get("sku")
    if not sku or brand not in REUSABLE:
        return
    code = match7.norm_code(sku)
    if code not in index or code not in value7.codes(brand, sku):
        return
    rec = d.get("lens_live") or {}
    links = list(rec.get("live_stores") or [])
    seen = {x.get("url") for x in links}
    extra = []
    for q in index[code]:
        if q["url"] in seen or valuation7.seller(q["url"]) == valuation7.seller(d.get("url")):
            continue
        # The page must show this code in its title or product path, not just in a URL parameter.
        if not match7.has_code(brand, sku, q["name"] + " " + urlsplit(q["url"]).path):
            continue
        if match7.misfit(q["name"], q["url"], d.get("title", ""), d.get("garment", ""), d.get("gender", "")):
            continue
        extra.append(q)
    if extra:
        if not rec:
            rec = dict(source="code", stamp=max(x["at"] for x in extra))
        d["lens_live"] = dict(rec, live_stores=links + extra)


def _key(name):
    name = re.sub(r"^www\.|\.(com\.pl|pl|com|de|eu)$", "", name.strip().casefold())
    return re.sub(r"[^a-z0-9]", "", name)


def _link(raw):
    """A shop link from a Lens card, or nothing. Never a Google, marketplace or odd address."""
    try:
        u = urlsplit(str(raw or ""))
        if (u.scheme != "https" or not u.hostname or u.username is not None or u.port or len(raw) > 600
                or re.search(r"[<>\"'\s]", raw) or "google." in u.hostname or match7.second_hand(u.hostname)):
            return ""
    except ValueError:
        return ""
    return raw


def visual_prices(d, now):
    """Keep one preview per merchant: the same product first, then the cheapest. No guessed links or availability."""
    rec = d.get("lens_live") or {}
    visual = rec.get("visual") if rec.get("source") == "code" else rec
    if not isinstance(visual, dict):
        return []
    at = visual.get("stamp")
    if not isinstance(at, (int, float)) or not -120 <= now - at < valuation7.MAX_AGE:
        return []
    seen = {_key(d.get("domain") or ""), "sklep", "google", "vinted", "olx", "allegrolokalnie"}
    seen.update(_key(x.get("store") or "") for x in (d.get("shops") or []) + (d.get("peers") or []))
    best = {}
    for x in visual.get("stores") or []:
        if not isinstance(x, dict):
            continue
        store = " ".join(str(x.get("store") or "").split())[:52]
        key, price = _key(store), x.get("price")
        if len(key) < 2 or key in seen or re.search(r"[@<>{}/\\]|https?:", store, re.I):
            continue
        if not isinstance(price, (int, float)) or not math.isfinite(price) or not 15 <= price <= 2500:
            continue
        same = x.get("same") is True
        if key not in best or (not same, price) < (not best[key].get("same"), best[key]["price"]):
            best[key] = dict(store=store, price=round(price, 2), at=at)
            if link := _link(x.get("url")):
                best[key]["url"] = link
            if same:
                best[key]["same"] = True
    return sorted(best.values(), key=lambda x: (not x.get("same"), x["price"]))[:12]

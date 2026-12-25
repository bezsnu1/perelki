"""Conservative one-item screen. A retail comparison is never a completed resale."""
from __future__ import annotations

import math
from urllib.parse import urlsplit

from . import match7, valuation7
from .flip_margin import margin

MIN_NET = 25
MIN_ROI = 20
MAX_STOCK_AGE = 6 * 3600
MAX_REFERENCE_AGE = 24 * 3600


def _safe_link(url):
    try:
        p = urlsplit(url or "")
        return p.scheme == "https" and bool(p.hostname) and p.username is None and p.password is None
    except (ValueError, TypeError):
        return False


def _exact(d, now):
    """Keep the lowest live exact offer per independent merchant in Poland."""
    if not d.get("sku") or d.get("proof") != "code" or not d.get("exact_n"):
        return []
    brand = d.get("brand", "")
    if brand in ("Nike", "Jordan", "Puma", "Under Armour", "Champion") and not match7.split_code(brand, d["sku"])[1]:
        return []
    own = valuation7.seller(d.get("url"))
    found = {}
    links = [x for x in d.get("shops") or [] if x.get("kind") == "exact" and x.get("live")]
    for x in links + [p for p in d.get("peers") or [] if p.get("direct")]:
        url = x.get("url")
        if not _safe_link(url) or x.get("note") or not valuation7.sells_in_poland(url):
            continue
        seller = valuation7.seller(url)
        if not seller or seller == own or valuation7.COMPARE_RE.search(seller) or match7.second_hand(seller):
            continue
        at = int(x.get("at") or 0)
        if not -120 <= now - at <= MAX_REFERENCE_AGE:
            continue
        price = valuation7._num(x.get("price"))
        if price and math.isfinite(price) and (seller not in found or price < found[seller]["price"]):
            found[seller] = dict(store=seller, price=price, url=url, at=at)
    return sorted(found.values(), key=lambda x: x["price"])


def assess(d, now):
    """Separate price evidence from unpriced SKU leads. Do not rank missing stock or uncertain shipping."""
    if (d.get("source_type") != "store" or d.get("check") != "confirmed" or not d.get("sizes")
            or d.get("size_tier") not in ("HOT", "MID") or (d.get("liquidity") or 0) < 45
            or d.get("condition_grade") != "DS" or d.get("shipping_unknown") or d.get("fee") is None
            or d.get("kit") or d.get("clash") or d.get("is_risky") or d.get("risk_level") in ("high", "critical")
            or d.get("tier") == "trap" or not _safe_link(d.get("url"))):
        return None
    stamp = int(d.get("stamp") or 0)
    read = int(d.get("read") or stamp)
    if not all(-120 <= now - t <= MAX_STOCK_AGE for t in (stamp, read)):
        return None
    fee = d.get("base_fee", d["fee"])
    if isinstance(fee, bool) or not isinstance(fee, (float, int)) or not math.isfinite(fee) or fee < 0:
        return None
    values = margin(d, min_net=MIN_NET, min_roi=MIN_ROI)
    if values["cost"] <= 0 or values["stress_net"] < MIN_NET or values["stress_sell"] < values["target_sell"]:
        return None

    exact = _exact(d, now)
    src = d.get("resell_source")
    if src == "code" and exact and d.get("sure") and (d.get("confidence_score") or 0) >= 60:
        level, reason = "exact", "Ten sam kod w innym sklepie"
    elif src in ("lens", "lens+sku_cache", "code", "sku_cache") and (d.get("confidence_score") or 0) >= 50:
        level = "verify"
        reason = {"lens": "Zdjęcie • sprawdź wariant", "lens+sku_cache": "Zdjęcie i historia ceny",
                  "code": "Kod • zweryfikuj cenę i wariant", "sku_cache": "Historyczna cena SKU"}[src]
    elif d.get("sku") and src in ("guess", "sku_cache_style", "peer_market"):
        level, reason = "research", "Brak porównania • sprawdź kod"
    else:
        return None
    expires = min(stamp, read) + MAX_STOCK_AGE
    if level == "exact":
        expires = min(expires, exact[0]["at"] + MAX_REFERENCE_AGE)
    result = dict(values, level=level, reason=reason, expires=expires, checked=read)
    if level == "exact":
        result.update(reference=exact[0], matches=len(exact), priced_at=exact[0]["at"])
    if level == "verify" and src in ("lens", "lens+sku_cache"):
        at = (d.get("lens_live") or {}).get("stamp")
        if not isinstance(at, (int, float)) or not -120 <= now - at < valuation7.MAX_AGE:
            return None
        result.update(priced_at=at, expires=min(expires, at + valuation7.MAX_AGE))
    # No projected profit in the unpriced queue. Show the listing price needed for the target instead.
    if level == "research":
        for key in ("net", "stress_net", "stress_roi", "stress_sell"):
            result.pop(key)
    return result


def enrich(items, now):
    for d in items:
        d.pop("flip", None)
        estimate = assess(d, now)
        if estimate:
            d["flip"] = estimate

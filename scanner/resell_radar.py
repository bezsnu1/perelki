"""Conservative one-item screen. A retail comparison is never a completed resale."""
from __future__ import annotations

import math
from urllib.parse import urlsplit

from . import match7, valuation7
from .flip_margin import margin

MIN_NET = 50
MIN_ROI = 30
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
        if not _safe_link(url) or x.get("note") or x.get("mismatch") or not valuation7.sells_in_poland(url):
            continue
        seller = valuation7.seller(url)
        if not seller or seller == own or valuation7.COMPARE_RE.search(seller) or match7.second_hand(seller):
            continue
        at = int(x.get("at") or 0)
        if not -120 <= now - at <= MAX_REFERENCE_AGE:
            continue
        price = valuation7._num(x.get("price"))
        if 1 <= price < 100000 and not isinstance(x.get("price"), bool) and (seller not in found or price < found[seller]["price"]):
            found[seller] = dict(store=seller, price=price, url=url, at=at)
    return sorted(found.values(), key=lambda x: x["price"])


def price_evidence(d, now):
    """Report movement against prior lows separately from competing retail asks."""
    price = valuation7._num(d.get("price"))
    if not price or not math.isfinite(price) or d.get("source_type") != "store":
        return {}
    history = d.get("history") or {}
    lows = {}
    size = str(history.get("drop_size") or "")
    compatible = not size or size in (d.get("sizes") or [])
    # A first observation copied into low30 is not a prior price.
    if compatible and history.get("prev") and history.get("low30"):
        lows["history"] = valuation7._num(history["low30"])
    lows["omnibus"] = valuation7._num(d.get("omnibus"))
    lows = {k: v for k, v in lows.items() if 1 <= v < 100000}
    evidence = dict(lows, status="unknown")
    if size and "history" in lows:
        evidence["size"] = size
    if lows:
        low = min(lows.values())
        pct = round((1 - price / low) * 100, 1)
        evidence.update(low=low, pct=pct, status="drop" if pct >= 10 else "small" if pct > 0 else "ordinary")
    exact = _exact(d, now)
    if exact:
        ref = exact[0]
        evidence.update(retail=ref["price"], merchant=ref["store"], at=ref["at"])
        if ref["price"] <= price:
            evidence["status"] = "cheaper"
    competitors = [x for x in d.get("comparisons") or [] if not x.get("own") or x.get('alternate')]
    if competitors:
        other = min(competitors, key=lambda x: x["price"])
        if other["price"] < evidence.get("retail", math.inf):
            evidence.update(retail=other["price"], merchant=other["store"], at=other["at"], match_size=other["size"])
            if other["price"] <= price:
                evidence["status"] = "cheaper"
    return evidence


def _screen(d, now):
    """Separate price evidence from unpriced SKU leads. Do not rank missing stock or uncertain shipping."""
    if (d.get("source_type") != "store" or d.get("check") != "confirmed" or not d.get("sizes")
            or d.get("size_tier") not in ("HOT", "MID") or (d.get("liquidity") or 0) < 45
            or d.get("condition_grade") != "DS" or d.get("shipping_unknown") or d.get("fee") is None
            or d.get("kit") or d.get("clash") or d.get("is_risky") or d.get("risk_level") in ("high", "critical")
            or d.get("tier") == "trap" or not _safe_link(d.get("url"))):
        return None
    stamp = int(d.get("stamp") or 0)
    read = int(d.get("read") or stamp)
    if not all(-120 <= now - t < MAX_STOCK_AGE for t in (stamp, read)):
        return None
    fee = d.get("base_fee", d["fee"])
    if isinstance(fee, bool) or not isinstance(fee, (float, int)) or not math.isfinite(fee) or fee < 0:
        return None
    exact = _exact(d, now)
    caps = [x["price"] for x in exact]
    if ceiling := valuation7._num(d.get("retail_ceiling")):
        caps.append(ceiling)
    # Apply the retail ceiling BEFORE the 15% stress test and negotiations.
    values = margin(d, min_net=MIN_NET, min_roi=MIN_ROI)
    if caps and values["stress_sell"] > round(.85 * min(caps), 2):
        values = margin(dict(d, resell_gross_pln=min(caps)), min_net=MIN_NET, min_roi=MIN_ROI)
    if values["cost"] <= 0:
        return None
    return values, exact, min(stamp, read) + MAX_STOCK_AGE, read


def anomaly(d, now, screen=None):
    """Prioritize unusual prices for investigation, without inferring a sale."""
    screen = screen or _screen(d, now)
    if not screen or not (d.get("sku") or _safe_link(d.get("image"))):
        return None
    values, exact, expires, read = screen
    evidence = price_evidence(d, now)
    cost = values["cost"]
    # A previous low and a retail listing are both upper bounds, never a profit forecast.
    required = math.ceil(values["target_sell"] * 10000 / 85 - 1e-8) / 100
    refs = [p for p in (evidence.get("retail"), valuation7._num(d.get("retail_ceiling"))) if p]
    if refs and min(refs) < required:
        return None
    size = evidence.get("size")
    observed = bool(size and size in d["sizes"] and size not in (d.get("brick_sizes") or []))
    low = evidence.get("low")
    if low and low < required:
        return None
    if len(exact) >= 2 and cost <= .55 * exact[0]["price"]:
        anchor = exact[0]["price"]
        kind, reason = "market", "Ten sam kod w co najmniej dwóch sklepach • sprawdź rozmiar"
        expires = min(expires, min(x["at"] for x in exact[:2]) + MAX_REFERENCE_AGE)
    elif observed and low and cost <= .55 * low:
        anchor = low
        kind, reason = "history", "Spadek względem wcześniejszych skanów • rozmiar " + str(size)
    elif evidence.get("omnibus") and cost <= .35 * low:
        anchor = low
        kind, reason = "store", "Sygnał ze sklepu • sprawdź minimum i cenę przy kasie"
    else:
        return None
    return dict(kind=kind, reason=reason, cost=cost, required=required, expires=expires,
                anchor=anchor, saving=round(100*(1-cost/anchor), 1), size=size if kind=="history" else "")


def assess(d, now, screen=None):
    screen = screen or _screen(d, now)
    if not screen:
        return None
    values, exact, expires, read = screen
    meets = values["stress_net"] >= MIN_NET and values["stress_sell"] >= values["target_sell"]
    # A deep discount only earns a place in the research queue. A list price is not a resale quote.
    original = valuation7._num(d.get("original"))
    discovery = (math.isfinite(original) and 0 < valuation7._num(d.get("price")) <= .35 * original
                 and values["target_sell"] <= .62 * original and values["stress_net"] > 0
                 and (d.get("sku") or _safe_link(d.get("image"))))
    if not meets and not discovery:
        return None

    src = d.get("resell_source")
    if src in ("guess", "sku_cache_style", "peer_market") and (discovery or (meets and d.get("sku"))):
        level = "research"
        reason = "Sprawdź kod i cenę" if d.get("sku") else "Sprawdź zdjęcie w Google Lens"
    elif not meets:
        return None
    elif src == "code" and exact and d.get("sure") and (d.get("confidence_score") or 0) >= 60:
        level, reason = "exact", "Ten sam kod w innym sklepie"
    elif src in ("lens", "lens+sku_cache", "code", "sku_cache") and (d.get("confidence_score") or 0) >= 50:
        level = "verify"
        reason = {"lens": "Zdjęcie • sprawdź wariant", "lens+sku_cache": "Zdjęcie i historia ceny",
                  "code": "Kod • zweryfikuj cenę i wariant", "sku_cache": "Historyczna cena SKU"}[src]
    else:
        return None
    if d.get("retail_ceiling") and values["target_sell"] > d["retail_ceiling"]:
        return None
    if exact and values["target_sell"] > exact[0]["price"]:
        return None
    if level == "exact":
        expires = min(expires, exact[0]["at"] + MAX_REFERENCE_AGE)
    result = dict(values, level=level, reason=reason, expires=expires, checked=read)
    if level == "exact":
        result.update(reference=exact[0], matches=len(exact), priced_at=exact[0]["at"])
    if level == "verify" and src in ("lens", "lens+sku_cache"):
        at = (d.get("lens_live") or {}).get("stamp")
        if not isinstance(at, (int, float)) or not -120 <= now - at < MAX_REFERENCE_AGE:
            return None
        result.update(priced_at=at, expires=min(expires, at + MAX_REFERENCE_AGE))
    # No projected profit in the unpriced queue. Show the listing price needed for the target instead.
    if level == "research":
        result["priority"] = round((d.get("liquidity") or 0) + min(60, values["stress_net"] / 2)
                                   + (12 if d.get("sku") else 0) + min(15, (d.get("history") or {}).get("drop") or 0))
        for key in ("net", "stress_net", "stress_roi", "stress_sell"):
            result.pop(key)
    return result


def market_basis(d, now):
    """Single-unit costs and price ceilings for private resale history on this browser."""
    from .compare7 import valid_code
    if (d.get("source_type") != "store" or d.get("check") != "confirmed"
            or not d.get("sizes") or d.get("condition_grade") != "DS"
            or d.get("is_risky") or d.get("kit") or d.get("shipping_unknown")
            or d.get("risk_level") in ("high", "critical") or not _safe_link(d.get('url'))
            or not valid_code(d.get('brand'), d.get('sku'))):
        return None
    stamp = d.get("stamp") or 0
    read = d.get("read") or stamp
    if not all(-120 <= now - t < MAX_STOCK_AGE for t in (stamp, read)):
        return None
    fee = d.get("base_fee", d.get("fee"))
    if type(fee) not in (int, float) or not math.isfinite(fee) or fee < 0:
        return None
    values = margin(d, min_net=MIN_NET, min_roi=MIN_ROI)
    if not values["cost"]:
        return None
    refs = _exact(d, now)
    caps = [dict(x, size="") for x in refs[:1]]
    for x in d.get("comparisons") or []:
        if ((not x.get("own") or x.get("alternate")) and x["size"] in d["sizes"]
                and -120 <= now-x["at"] < MAX_REFERENCE_AGE):
            caps.append(x)
    return dict(cost=values["cost"], fixed=values["fixed_cost"], target=values["target_sell"],
                neg=values["negotiation_pct"], expires=min(stamp, read)+MAX_STOCK_AGE,
                caps=[{k:x[k] for k in ("store","at","size","price")} for x in caps])


def enrich(items, now):
    for d in items:
        d["evidence"] = price_evidence(d, now)
        d["basis"] = market_basis(d, now)
        d.pop("flip", None)
        d.pop("anomaly", None)
        screen = _screen(d, now)
        if not screen:
            continue
        if signal := anomaly(d, now, screen):
            d["anomaly"] = signal
        estimate = assess(d, now, screen)
        if estimate:
            d["flip"] = estimate

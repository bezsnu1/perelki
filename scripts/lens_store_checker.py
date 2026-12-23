"""Etap 2 systemu Google Lens v16: sprawdza na zywo znalezione przez Lens strony produktowe sklepow,
wyciaga aktualna cene (przeliczona na PLN) i status dostepnosci (InStock / OutOfStock),
oraz wyznacza najtansza realnie dostepna oferte konkurencji (cheapest_live + live_stores)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import unescape
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import http
from scanner.connectors.cards import num as parse_num
from scanner.core import matching as M
from scanner.pipeline import fetch_rates

_JSONLD_RE = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
_TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.S | re.I)
_META_PRICE_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:product:price:amount|og:price:amount)["\'][^>]+content=["\']([^"\']+)["\']|'
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:product:price:amount|og:price:amount)["\']',
    re.I,
)
_META_CUR_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:product:price:currency|og:price:currency)["\'][^>]+content=["\']([^"\']+)["\']|'
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:product:price:currency|og:price:currency)["\']',
    re.I,
)
_ITEMPROP_PRICE_RE = re.compile(r'itemprop=["\']price["\'][^>]*content=["\']([^"\']+)["\']', re.I)
_ITEMPROP_CUR_RE = re.compile(r'itemprop=["\']priceCurrency["\'][^>]*content=["\']([^"\']+)["\']', re.I)
_OOS_TEXT_RE = re.compile(
    r'(?:produkt\s+(?:chwilowo\s+)?niedostępny|brak\s+w\s+magazynie|wyprzedan[yeao]|'
    r'towar\s+niedostępny|chwilowo\s+brak|out\s+of\s+stock|sold\s+out|ausverkauft|'
    r'nicht\s+verfügbar|leider\s+vergriffen)',
    re.I,
)
_NOISE_TITLE_RE = re.compile(
    r'\b(?:dzieci|junior|kids|chłopięc|dziewczęc|młodzież|niemowl|122|128|137|140|147|152|158|164|170|'
    r'używan\w*|pre-?owned|second\s*hand|vintage|outlet\s*-\s*kategoria)\b',
    re.I,
)

_DEFAULT_FX = {"PLN": 1.0, "EUR": 4.28, "GBP": 5.05, "USD": 4.02, "CZK": 0.17, "DKK": 0.57, "SEK": 0.39}


def _walk_products(obj, depth: int = 0) -> list[dict]:
    if depth > 6:
        return []
    out: list[dict] = []
    if isinstance(obj, list):
        for x in obj:
            out.extend(_walk_products(x, depth + 1))
    elif isinstance(obj, dict):
        t = obj.get("@type")
        types = t if isinstance(t, list) else [t]
        if any(str(x) in ("Product", "Offer", "AggregateOffer") for x in types):
            out.append(obj)
        for k in ("@graph", "mainEntity", "item", "offers"):
            if obj.get(k):
                out.extend(_walk_products(obj[k], depth + 1))
    return out


def _extract_jsonld_price(body: str, host: str) -> tuple[float | None, str, bool | None]:
    """Zwraca (cena, waluta, in_stock: True/False/None) z JSON-LD strony produktu."""
    best_in: list[tuple[float, str]] = []
    best_any: list[tuple[float, str]] = []
    saw_oos = False
    for m in _JSONLD_RE.finditer(body or ""):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        for node in _walk_products(data):
            t = node.get("@type")
            types = t if isinstance(t, list) else [t]
            if "Product" in types:
                offs = node.get("offers")
                offs = offs if isinstance(offs, list) else ([offs] if isinstance(offs, dict) else [])
            elif any(x in ("Offer", "AggregateOffer") for x in types):
                offs = [node]
            else:
                offs = []
            for off in offs:
                if not isinstance(off, dict):
                    continue
                avail = str(off.get("availability") or "")
                is_oos = bool(re.search(r"OutOfStock|SoldOut|Discontinued", avail, re.I))
                is_in = bool(re.search(r"InStock|LimitedAvailability|OnlineOnly", avail, re.I))
                if is_oos:
                    saw_oos = True
                raw_p = off.get("lowPrice") if off.get("lowPrice") not in (None, "") else off.get("price")
                if raw_p in (None, ""):
                    continue
                val = parse_num(raw_p)
                if not 10 <= val <= 5000:
                    continue
                cur = str(off.get("priceCurrency") or ("PLN" if host.endswith(".pl") else "EUR")).upper()
                if is_in:
                    best_in.append((val, cur))
                elif not is_oos:
                    best_any.append((val, cur))
    if best_in:
        val, cur = min(best_in, key=lambda x: x[0])
        return val, cur, True
    if best_any:
        val, cur = min(best_any, key=lambda x: x[0])
        return val, cur, None
    if saw_oos:
        return None, "PLN", False
    return None, "PLN", None


def parse_store_page(body: str, url: str, brand: str = "", fx: dict | None = None) -> dict:
    """Wyciaga aktualna cene w PLN i status magazynowy z HTML strony produktu sklepu."""
    fx_map = dict(_DEFAULT_FX, **(fx or {}))
    host = urlsplit(url).hostname or ""
    host = host.lower().removeprefix("www.")
    m_t = _TITLE_RE.search(body or "")
    page_title = " ".join(unescape(m_t.group(1)).split()) if m_t else ""
    if page_title and _NOISE_TITLE_RE.search(page_title):
        return {"ok": False, "reason": "noise_title", "store": host, "url": url}
    if brand and page_title:
        bw = brand.lower()
        pt = page_title.lower()
        ok_b = (bw in pt) or (bw == "jordan" and ("jordan" in pt or "nike" in pt)) or (bw == "adidas" and ("adidas" in pt or "originals" in pt or "terrex" in pt))
        if not ok_b and "ceneo.pl" not in host:
            return {"ok": False, "reason": "brand_mismatch", "store": host, "url": url}

    price_val, cur, in_stock = _extract_jsonld_price(body, host)
    if price_val is None and in_stock is False:
        return {"ok": False, "reason": "out_of_stock", "in_stock": False, "store": host, "url": url}

    if price_val is None:
        mp = _META_PRICE_RE.search(body or "")
        if mp:
            price_val = parse_num(mp.group(1) or mp.group(2))
            mc = _META_CUR_RE.search(body or "")
            cur = (mc.group(1) or mc.group(2)).upper() if mc else ("PLN" if host.endswith(".pl") else "EUR")
    if price_val is None:
        ip = _ITEMPROP_PRICE_RE.search(body or "")
        if ip:
            price_val = parse_num(ip.group(1))
            ic = _ITEMPROP_CUR_RE.search(body or "")
            cur = ic.group(1).upper() if ic else ("PLN" if host.endswith(".pl") else "EUR")

    if not price_val or not 10 <= price_val <= 5000:
        return {"ok": False, "reason": "no_price", "store": host, "url": url}

    # Gdy JSON-LD nie dal jawnie InStock, sprawdz w tresci strony czy produkt nie jest wyprzedany
    if in_stock is None:
        snippet = (body or "")[:120000]
        if _OOS_TEXT_RE.search(snippet) and not re.search(r'dodaj\s+do\s+koszyka|add\s+to\s+cart|do\s+koszyka|in\s+den\s+warenkorb', snippet, re.I):
            return {"ok": False, "reason": "out_of_stock_text", "in_stock": False, "store": host, "url": url}
        in_stock = True

    rate = float(fx_map.get(cur) or fx_map.get("EUR") or 1.0)
    price_pln = round(price_val * rate)
    if not 30 <= price_pln <= 2500:
        return {"ok": False, "reason": "price_out_of_range", "store": host, "url": url}

    return {
        "ok": True,
        "store": host,
        "price": price_pln,
        "raw_price": round(price_val, 2),
        "currency": cur,
        "url": url,
        "in_stock": bool(in_stock),
        "live": True,
    }


def check_urls_for_item(item_rec: dict, fx: dict | None = None, max_urls: int = 5) -> dict:
    """Sprawdza na zywo do max_urls stron produktowych z matched_urls i dopisuje cheapest_live + live_stores."""
    urls = item_rec.get("matched_urls") or []
    if not urls:
        return item_rec
    brand = item_rec.get("brand", "")
    lens_p25 = float(item_rec.get("trusted_p25") or item_rec.get("p25") or item_rec.get("low") or 0)
    fx_map = fx or _DEFAULT_FX

    def visit(u_obj: dict) -> dict:
        u = u_obj.get("url", "")
        if not u.startswith("https://"):
            return {"ok": False, "reason": "bad_url"}
        try:
            st, body = http.fetch(u, timeout=8, retries=0, use_cache=True, fresh_ttl=3600.0)
        except Exception:
            return {"ok": False, "reason": "net_err"}
        if st != 200 or not body:
            return {
                "ok": False, "reason": f"http_{st}",
                "store": u_obj.get("store", ""), "url": u,
                "lens_price": u_obj.get("lens_price", 0), "trusted": u_obj.get("trusted", False),
            }
        parsed = parse_store_page(body, u, brand=brand, fx=fx_map)
        parsed["trusted"] = bool(u_obj.get("trusted"))
        return parsed

    checked = []
    with ThreadPoolExecutor(max_workers=min(5, len(urls[:max_urls]))) as pool:
        checked = list(pool.map(visit, urls[:max_urls]))

    live_ok = []
    oos_count = 0
    for r in checked:
        if r.get("reason", "").startswith("out_of_stock"):
            oos_count += 1
            continue
        if r.get("ok"):
            # Odrzuc podejrzane ceny (np. 30 zl akcesorium na stronie z produktem za 250 zl)
            if lens_p25 > 0 and r["price"] < lens_p25 * 0.35:
                continue
            live_ok.append({
                "store": r["store"],
                "price": r["price"],
                "url": r["url"],
                "in_stock": True,
                "live": True,
                "trusted": bool(r.get("trusted")),
            })

    # Dolacz jako uzupelnienie linki z Lens (nawet jesli dany sklep zablokowal HTTP 403 np. Zalando)
    seen_hosts = {x["store"] for x in live_ok}
    fallback_links = []
    for u_obj in urls[:max_urls]:
        h = u_obj.get("store", "")
        lp = int(u_obj.get("lens_price") or 0)
        if h and h not in seen_hosts and lp >= 35:
            fallback_links.append({
                "store": h,
                "price": lp,
                "url": u_obj.get("url", ""),
                "in_stock": None,
                "live": False,
                "trusted": bool(u_obj.get("trusted")),
            })
            seen_hosts.add(h)

    live_ok.sort(key=lambda x: x["price"])
    combined_links = (live_ok + sorted(fallback_links, key=lambda x: x["price"]))[:5]
    out = dict(item_rec)
    if live_ok:
        out["cheapest_live"] = live_ok[0]
        out["live_checked_count"] = len(live_ok)
    out["oos_skipped"] = oos_count
    if combined_links:
        out["live_stores"] = combined_links
    # Nie zasmiecaj lens_live.json surowa dluga tablica matched_urls po sprawdzeniu
    out.pop("matched_urls", None)
    return out


def enrich_payload(payload: dict) -> dict:
    """Wzbogaca caly batch wynikow Lens o weryfikacje cen na zywo ze stron sklepow."""
    fx = dict(_DEFAULT_FX)
    try:
        rates = fetch_rates()
        if rates:
            fx.update(rates)
    except Exception:
        pass
    out = {}
    to_check = [(k, rec) for k, rec in payload.items() if isinstance(rec, dict) and rec.get("matched_urls")]
    for k, rec in payload.items():
        if not (isinstance(rec, dict) and rec.get("matched_urls")):
            out[k] = rec
    if to_check:
        with ThreadPoolExecutor(max_workers=min(6, len(to_check))) as pool:
            futs = [(k, pool.submit(check_urls_for_item, rec, fx)) for k, rec in to_check]
            for k, fut in futs:
                out[k] = fut.result()
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python lens_store_checker.py <payload.json>")
        return 1
    p = Path(sys.argv[1])
    raw = json.loads(p.read_text(encoding="utf-8"))
    enriched = enrich_payload(raw)
    p.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    live_n = sum(1 for v in enriched.values() if isinstance(v, dict) and v.get("cheapest_live"))
    print(json.dumps({"items": len(enriched), "with_live_store_price": live_n}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

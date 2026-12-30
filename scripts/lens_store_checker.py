"""Etap 2 Google Lens: otwiera strony sklepów znalezione przez Lens i sprawdza trzy rzeczy:
1. czy to DOKŁADNIE ten sam towar (własny kod producenta oferty), czy tylko podobny model,
2. ile kosztuje dziś (w zł), 3. czy jest dostępny.
Tylko ceny tego samego kodu trafiają do cheapest_live. Podobne modele zostają w live_stores
z match='similar' i służą wyłącznie do podglądu."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import http, match7
from scanner.connectors.cards import num as parse_num
from scanner.core import matching as M
from scanner.pipeline import fetch_rates

_META = r'<meta\b(?=[^>]*(?:property|name|itemprop)=["\'](?:%s)["\'])[^>]*?content=["\']([^"\']*)["\']'
_META_PRICE_RE = re.compile(_META % r'product:sale_price:amount|product:price:amount|og:price:amount', re.I)
_META_CUR_RE = re.compile(_META % r'product:sale_price:currency|product:price:currency|og:price:currency', re.I)
_META_AVAIL_RE = re.compile(_META % r'product:availability|og:availability', re.I)
_ITEMPROP_PRICE_RE = re.compile(r'itemprop=["\']price["\'][^>]*content=["\']([^"\']+)["\']', re.I)
_ITEMPROP_TEXT_RE = re.compile(r'itemprop=["\']price["\'][^>]*>\s*(\d[\d\s.,]*)', re.I)     # <span itemprop="price">69.00</span>
_ITEMPROP_CUR_RE = re.compile(r'itemprop=["\']priceCurrency["\'][^>]*content=["\']([^"\']+)["\']', re.I)
_OOS_RE = re.compile(r'out[\s_-]*of[\s_-]*stock|sold[\s_-]*out|discontinued|^oos$', re.I)
_IN_RE = re.compile(r'in[\s_-]*stock|limited[\s_-]*availability|online[\s_-]*only|^available', re.I)
_OOS_TEXT_RE = re.compile(
    r'(?:produkt\s+(?:chwilowo\s+)?niedostępny|brak\s+w\s+magazynie|wyprzedan[yeao]|'
    r'towar\s+niedostępny|chwilowo\s+brak|chwilowo\s+niedostępny|brak\s+rozmiarów|'
    r'oferta\s+zakończona|ogłoszenie\s+zakończone|\bzakończon[ae]\b|archiwum|'
    r'out\s+of\s+stock|sold\s+out|ausverkauft|'
    r'nicht\s+verfügbar|leider\s+vergriffen)',
    re.I,
)
_BUY_TEXT_RE = re.compile(r'dodaj\s+do\s+koszyka|add\s+to\s+(?:cart|bag|basket)|do\s+koszyka|in\s+den\s+warenkorb', re.I)

_DEFAULT_FX = {"PLN": 1.0, "EUR": 4.28, "GBP": 5.05, "USD": 4.02, "CZK": 0.17, "DKK": 0.57, "SEK": 0.39}
_TLD_CUR = {
    "pl": "PLN", "de": "EUR", "at": "EUR", "fr": "EUR", "nl": "EUR", "be": "EUR", "it": "EUR", "es": "EUR",
    "ie": "EUR", "sk": "EUR", "fi": "EUR", "pt": "EUR", "cz": "CZK", "dk": "DKK", "se": "SEK", "uk": "GBP",
}
_SAME_HOST = {"boozt.com": "boozt", "booztlet.com": "boozt"}
_CUR_ALIAS = {"ZŁ": "PLN", "ZL": "PLN", "€": "EUR", "£": "GBP", "$": "USD"}


def shop_key(url: str) -> str:
    dom = M.domain_of(url)
    return _SAME_HOST.get(dom, dom)


def rates() -> dict:
    """Kursy walut, a gdy bank nie odpowiada, ostatnie znane wartości."""
    try:
        return dict(_DEFAULT_FX, **(fetch_rates() or {}))
    except Exception:
        return dict(_DEFAULT_FX)


class Pacer:
    """Jedno zapytanie naraz do sklepu, z przerwą, a po odmowie (403/429) koniec wizyt w tym przebiegu."""

    def __init__(self, gap: float = 1.2):
        self.gap, self._guard, self._shops = gap, threading.Lock(), {}

    def get(self, url: str, timeout: float = 8, fresh_ttl: float = 3600.0) -> tuple[int, str]:
        with self._guard:
            shop = self._shops.setdefault(shop_key(url), {"lock": threading.Lock(), "next": 0.0, "stop": 0})
        with shop["lock"]:
            if shop["stop"]:
                return shop["stop"], ""
            time.sleep(max(0.0, shop["next"] - time.monotonic()))
            try:
                status, body = http.fetch(url, timeout=timeout, retries=0, use_cache=True, fresh_ttl=fresh_ttl)
            finally:
                shop["next"] = time.monotonic() + self.gap
            if status in (401, 403, 429):
                shop["stop"] = status
            return status, body


def _currency(raw, host: str) -> str:
    """Waluta ze strony, a gdy jej brak, z końcówki domeny. Pusty tekst = nie wiadomo."""
    cur = str(raw or "").strip().upper()
    return _CUR_ALIAS.get(cur, cur) if cur else _TLD_CUR.get(host.rsplit(".", 1)[-1], "")


def _number(raw) -> float:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    s = str(raw or "").strip()
    return float(s) if re.fullmatch(r"\d+(?:\.\d+)?", s) else parse_num(s)


_BRAND_WORDS = {
    "nike": ("nike", "nikelab", "nikesb", "nikecourt", "swoosh", "dri fit", "drifit", "tech fleece", "air max", "air force", "nsw"),
    "jordan": ("jordan", "air jordan", "jumpman", "nike m j", "nike w j"),
    "adidas": ("adidas", "adidasoriginals", "adicolor", "trefoil", "terrex", "tiro", "firebird", "beckenbauer", "zne", "z n e"),
}


def _names_brand(brand: str, text: str, *, allow_family: bool = False) -> bool:
    if not brand or not text:
        return False
    norm_t = M.norm(text)
    b_low = brand.lower().strip()
    b_norm = M.norm(brand).strip()
    aliases = list(_BRAND_WORDS.get(b_low, ()))
    if b_low == "jordan" and allow_family:
        aliases.append("nike")
    for a in M.BRAND_ALIASES.get(brand, ()):
        an = M.norm(a).strip()
        if an and an not in aliases:
            aliases.append(an)
    if b_norm and b_norm not in aliases:
        aliases.append(b_norm)
    if not any(f" {w} " in norm_t for w in aliases):
        return False
    # Jesli strona podaje wprost inna znana marke i nie wymienia naszej (np. "Puma Tiro" lub "Jack & Jones"), odrzuc.
    found = M.brand_of(text)
    if found and M.brand_family(found) != M.brand_family(brand) and f" {b_norm} " not in norm_t:
        return False
    return True


def _offer_nodes(product: dict, depth: int = 0) -> list[dict]:
    out: list[dict] = []
    if depth > 3:
        return out
    for key in ("offers", "hasVariant"):
        val = product.get(key)
        for node in val if isinstance(val, list) else [val]:
            if not isinstance(node, dict):
                continue
            if key == "offers":
                inner = node.get("offers")
                if isinstance(inner, (list, dict)) and node.get("lowPrice") in (None, "") and node.get("price") in (None, ""):
                    out.extend(_offer_nodes(node, depth + 1))
                else:
                    out.append(node)
            else:
                out.extend(_offer_nodes(node, depth + 1))
    return out


def _offer_price(off: dict) -> tuple[float, object]:
    for key in ("lowPrice", "price"):
        if off.get(key) not in (None, ""):
            return _number(off[key]), off.get("priceCurrency")
    specs = off.get("priceSpecification")
    best = (0.0, None)
    for sp in specs if isinstance(specs, list) else [specs]:
        if not isinstance(sp, dict) or re.search(r"list|strikethrough|srp|msrp|regular", str(sp.get("priceType") or ""), re.I):
            continue
        val = _number(sp.get("price"))
        if val > 0 and (not best[0] or val < best[0]):
            best = (val, sp.get("priceCurrency") or off.get("priceCurrency"))
    return best


def _product_price(product: dict | None, host: str) -> tuple[float | None, str, bool | None]:
    """(cena, waluta, dostępny: True/False/None) wyłącznie z ofert głównego produktu."""
    ready: list[tuple[float, str]] = []
    unsure: list[tuple[float, str]] = []
    saw_oos = False
    for off in _offer_nodes(product or {}):
        avail = str(off.get("availability") or "")
        if _OOS_RE.search(avail):
            saw_oos = True
            continue
        val, raw_cur = _offer_price(off)
        if not 1 <= val <= 100000:
            continue
        (ready if _IN_RE.search(avail) else unsure).append((val, _currency(raw_cur, host)))
    if ready:
        return (*min(ready), True)
    if unsure:
        return (*min(unsure), None)
    return None, "", False if saw_oos else None


def parse_store_page(body: str, url: str, brand: str = "", fx: dict | None = None,
                     sku: str = "", title: str = "", garment: str = "", gender: str = "") -> dict:
    """Aktualna cena w PLN, dostępność i rodzaj dopasowania (exact/similar) strony sklepu."""
    fx_map = dict(_DEFAULT_FX, **(fx or {}))
    body = body or ""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    base = {"store": host, "url": url}

    def no(reason: str, **extra) -> dict:
        return {"ok": False, "reason": reason, **base, **extra}

    if match7.second_hand(host):
        return no("second_hand")
    facts = match7.page_facts(body, url, brand, sku)
    if not facts["product"] and not facts["name"]:
        return no("blocked_page")  # np. ceneo.pl oddaje programom pustą stronę bez nazwy towaru
    # A query parameter or an old URL may mention the requested item even after
    # a redirect. The product shown on the page has priority over the slug.
    shown = dict(facts, strong=facts["shown"])
    kind, page_code = match7.match_kind(shown, body, brand, sku)
    if kind == "unknown":
        kind, page_code = match7.match_kind(facts, body, brand, sku)
        if kind == "exact" and not match7.has_code(brand, sku, match7.url_text(url.split("?")[0])):
            kind, page_code = "unknown", ""
    exact = kind == "exact"
    if exact and brand and not match7.has_code(brand, sku, facts["shown"]) and not _names_brand(brand, facts["shown"], allow_family=True):
        return no("gone_page", in_stock=False)  # kod został tylko w adresie, a strona pokazuje już co innego
    if exact and match7.dearer_set(facts["name"], title or facts["name"]):
        return no("misfit_set", name=facts["name"][:80])
    page_label = M.norm(facts["title"] + " " + facts["name"] + " " + match7.url_text(url))
    if match7.USED_RE.search(page_label):
        return no("noise_title")
    if match7.KIDS_RE.search(page_label) and not match7.KIDS_RE.search(M.norm(title)):
        return no("noise_title")
    if exact and garment and match7.severe_garment_clash(facts["name"], url, garment):
        return no("misfit_garment", name=facts["name"][:80])
    if not exact:
        if match7.KIDS_RE.search(M.norm(facts["title"])) or match7.USED_RE.search(M.norm(facts["title"])):
            return no("noise_title")
        if brand and facts["strong"]:
            if not _names_brand(brand, facts["strong"]):
                return no("brand_mismatch")
        if title:
            why = match7.misfit(facts["name"], url, title, garment, gender)
            if why:
                return no("misfit_" + why, name=facts["name"][:80])

    price_val, cur, in_stock = _product_price(facts["product"], host)
    if price_val is None and in_stock is False:
        return no("out_of_stock", in_stock=False, match="exact" if exact else "similar")
    if price_val is None:
        for rx_p, rx_c in ((_META_PRICE_RE, _META_CUR_RE), (_ITEMPROP_PRICE_RE, _ITEMPROP_CUR_RE),
                           (_ITEMPROP_TEXT_RE, _ITEMPROP_CUR_RE)):
            mp = rx_p.search(body)
            if mp and _number(mp.group(1)) > 0:
                mc = rx_c.search(body)
                price_val, cur = _number(mp.group(1)), _currency(mc.group(1) if mc else "", host)
                break
    if not price_val:
        return no("no_price")
    if in_stock is None:
        ma = _META_AVAIL_RE.search(body)
        snippet = body[:160000]
        if ma and _OOS_RE.search(ma.group(1)):
            return no("out_of_stock", in_stock=False, match="exact" if exact else "similar")
        if not (ma and _IN_RE.search(ma.group(1))) and _OOS_TEXT_RE.search(snippet) and not _BUY_TEXT_RE.search(snippet):
            return no("out_of_stock_text", in_stock=False, match="exact" if exact else "similar")

        if ma and _IN_RE.search(ma.group(1)):
            in_stock = True

    # Nieznana waluta oznacza brak ceny. Zgadywanie kursu dawało wyniki kilka razy za wysokie.
    rate = float(fx_map.get(cur) or 0)
    if not cur or rate <= 0:
        return no("currency_unknown")
    price_pln = round(price_val * rate, 2)
    if not 15 <= price_pln <= 2500:
        return no("price_out_of_range")
    return {
        "ok": True, **base,
        "price": price_pln,
        "raw_price": round(price_val, 2),
        "currency": cur,
        "in_stock": in_stock,
        "live": in_stock is True,
        "match": "exact" if exact else "similar",
        "why": kind,
        "code": page_code,
        "name": facts["name"][:80],
    }


def check_urls_for_item(item_rec: dict, fx: dict | None = None, max_urls: int = 0, own: dict | None = None,
                        pacer: Pacer | None = None) -> dict:
    """Sprawdza na żywo strony z matched_urls. own = {sku, title, garment, gender, domain, brand} samej oferty.
    Kod odczytany przez Lens nie jest dowodem, więc bez own['sku'] nic nie dostaje match='exact'."""
    urls = item_rec.get("matched_urls") or []
    if not urls:
        return item_rec
    own = own or {}
    by_code = item_rec.get("source") == "code"      # Google pokazał własny kod oferty przy każdym z tych sklepów
    max_urls = max_urls or (8 if by_code else 5)
    brand = own.get("brand") or item_rec.get("brand", "")
    own_dom = str(own.get("domain") or "").lower()
    lens_p25 = float(item_rec.get("trusted_p25") or item_rec.get("p25") or item_rec.get("low") or 0)
    now = int(time.time())
    pacer = pacer or Pacer()

    def visit(u_obj: dict) -> dict:
        u = u_obj.get("url", "")
        host = (urlsplit(u).hostname or "").lower().removeprefix("www.")
        if not u.startswith("https://") or match7.second_hand(host) or (own_dom and M.domain_of(u) == own_dom):
            return {"ok": False, "reason": "bad_url"}
        try:
            st, body = pacer.get(u)
        except Exception:
            return {"ok": False, "reason": "net_err", "store": host, "url": u}
        if st != 200 or not body:
            return {"ok": False, "reason": f"http_{st}", "store": host, "url": u}
        parsed = parse_store_page(body, u, brand=brand, fx=fx or _DEFAULT_FX, sku=own.get("sku", ""),
                                  title=own.get("title", ""), garment=own.get("garment", ""), gender=own.get("gender", ""))
        parsed["trusted"] = bool(u_obj.get("trusted"))
        return parsed

    with ThreadPoolExecutor(max_workers=min(5, len(urls[:max_urls]))) as pool:
        checked = list(pool.map(visit, urls[:max_urls]))

    live = []
    dead_hosts = set()
    for r in checked:
        if not r.get("ok"):
            if not r.get("reason", "").startswith(match7.SOFT_FAIL + (match7.UNREAD if by_code else ())):
                dead_hosts.add(r.get("store"))
            continue
        if r["match"] != "exact" and lens_p25 > 0 and not 0.35 <= r["price"] / lens_p25 <= 2.5:
            continue
        live.append({**{k: r[k] for k in ("store", "price", "url", "match", "why", "code", "name")},
                     "in_stock": r.get("in_stock"), "live": bool(r.get("live")), "trusted": bool(r.get("trusted")), "at": now})

    # Sklep zablokował odczyt (np. Zalando): zostaje cena z podglądu Lens, wyraźnie jako niesprawdzona.
    seen = {x["store"] for x in live} | dead_hosts
    preview = []
    for u_obj in urls[:max_urls]:
        host, lens_price = u_obj.get("store", ""), int(u_obj.get("lens_price") or 0)
        u = u_obj.get("url", "")
        if not (host and host not in seen and lens_price >= 35 and not match7.second_hand(host)):
            continue
        url_norm = M.norm(match7.url_text(u))
        if match7.USED_RE.search(url_norm) or (match7.KIDS_RE.search(url_norm) and not match7.KIDS_RE.search(M.norm(own.get("title", "")))):
            continue
        if own.get("sku") and match7.conflicting_url_code(brand, own["sku"], u):
            continue
        if own.get("garment") and match7.severe_garment_clash("", u, own["garment"]):
            continue
        path_only = match7.url_text(u.split("?", 1)[0].split("#", 1)[0])
        same = bool(own.get("sku")) and match7.has_code(brand, own["sku"], path_only)
        preview.append({"store": host, "price": lens_price, "url": u, "match": "exact" if same else "similar",
                        "in_stock": None, "live": False, "trusted": bool(u_obj.get("trusted")), "at": now})
        seen.add(host)

    live.sort(key=lambda x: (x["match"] != "exact", x["price"]))
    exact = [x for x in live if x["match"] == "exact" and x["live"]]
    out = {k: v for k, v in item_rec.items() if k not in ("matched_urls", "cheapest_live", "live_checked_count", "live_stores")}
    if exact:
        out["cheapest_live"] = exact[0]
    out["live_checked_count"] = len({x["store"] for x in exact})
    out["oos_skipped"] = sum(1 for r in checked if r.get("reason", "").startswith("out_of_stock"))
    links = (live + sorted(preview, key=lambda x: (x["match"] != "exact", x["price"])))[:max_urls]
    if links:
        out["live_stores"] = links
    out["checked_at"] = now
    return out


def enrich_payload(payload: dict, own: dict | None = None) -> dict:
    """Wzbogaca paczkę wyników Lens o ceny ze stron sklepów. own = {id oferty: dane samej oferty}."""
    fx = rates()
    own = own or {}
    out = {k: rec for k, rec in payload.items() if not (isinstance(rec, dict) and rec.get("matched_urls"))}
    todo = [(k, rec) for k, rec in payload.items() if k not in out]
    pacer = Pacer()
    if todo:
        with ThreadPoolExecutor(max_workers=min(6, len(todo))) as pool:
            futs = [(k, pool.submit(check_urls_for_item, rec, fx, 0, own.get(k), pacer)) for k, rec in todo]
            for k, fut in futs:
                out[k] = fut.result()
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python lens_store_checker.py <payload.json>")
        return 1
    from scripts import lens_live_helper
    p = Path(sys.argv[1])
    raw = json.loads(p.read_text(encoding="utf-8"))
    enriched = enrich_payload(raw, lens_live_helper.own_facts(raw))
    p.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    live_n = sum(1 for v in enriched.values() if isinstance(v, dict) and v.get("cheapest_live"))
    print(json.dumps({"items": len(enriched), "with_live_store_price": live_n}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

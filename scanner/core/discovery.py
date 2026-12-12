"""Autonomiczny odkrywca nowych sklepow PL i UE (python -m scanner --discover ...).

Testuje podane domeny (lub plik z kandydatami):
1. Sprawdza HTTP 200 oraz walute (odrzuca sklepy spoza unii celnej UE: GBP/USD/NOK/CHF).
2. Rozpoznaje platforme: Shopify (/cart.js + /collections.json) albo HTML (15+ szablonow).
3. Szuka najlepszej podstrony wyprzedazy / outletu i parsuje prawdziwe przecenione oferty
   marek z whitelisty.
4. Zwraca gotowe rekordy do config/stores.yaml (lub dopisuje je automatycznie z --save).
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
from urllib.parse import urljoin, urlparse

import yaml

from ..connectors import html as html_conn
from ..connectors import shopify as shopify_conn
from ..http import fetch
from . import matching as M

ALLOWED_EU_CURRENCIES = {"PLN", "EUR", "DKK", "SEK", "CZK"}
NON_EU_TLDS = (".co.uk", ".uk", ".no", ".ch", ".us", ".ca", ".au", ".jp", ".ru")

_SALE_EXACT = re.compile(
    r"^(?:sale|outlet|wyprzedaz|wyprzedaze|promocje|promocoes|rebajas|saldi|soldes|"
    r"angebote|clearance|markdowns|archive-sale|sale-1|udsalg|tilbud|rea|ale|sleva|"
    r"end-of-season-sale(?:-1)?|super-sale)$",
    re.I,
)
_SALE_PART = re.compile(
    r"sale|outlet|wyprzeda|promoc|rebaj|saldi|soldes|angeb|clear|mark|udsalg|tilbud|rea|archiv|redu",
    re.I,
)
_KIDS = re.compile(r"kids|junior|kinder|dziec|baby|enfant|youth", re.I)
_HTML_HREF = re.compile(
    r'href=["\']([^"\']*(?:wyprzeda|outlet|promocj|przecen|sale|okazj|sdiscount|spromo|promotions|discounts)[^"\']*)["\']',
    re.I,
)
_HTML_PATHS = (
    "/Przecena-sdiscount-pol.html",
    "/Promocja-spromo-pol.html",
    "/wyprzedaz",
    "/outlet",
    "/promocje",
    "/pl/promotions",
    "/sale",
    "/wyprzedaze.html",
)
_DEFAULT_SHIP = {"PLN": 13.99, "EUR": 12.0, "DKK": 95.0, "SEK": 140.0, "CZK": 190.0}


def _slug_id(dom: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", dom.split(".")[0].lower()).strip("_")
    return f"{base}_sale"


def probe_domain(domain: str, fx: dict) -> dict | None:
    clean = domain.strip().lower()
    clean = re.sub(r"^https?://", "", clean).split("/")[0].replace("www.", "")
    if not clean or "." not in clean or any(clean.endswith(t) for t in NON_EU_TLDS):
        return None

    base = f"https://{clean}"
    st, home = fetch(base + "/", timeout=8.0, retries=0)
    if st != 200 or not home:
        base = f"https://www.{clean}"
        st, home = fetch(base + "/", timeout=8.0, retries=0)
    if st != 200 or not home:
        return None

    # 1. Shopify
    cst, cbody = fetch(f"{base}/cart.js", accept_json=True, timeout=7.0, retries=0)
    if cst == 200 and cbody and '"currency"' in cbody:
        try:
            cur = str(json.loads(cbody).get("currency") or "").upper()
        except Exception:
            cur = ""
        if cur not in ALLOWED_EU_CURRENCIES:
            return None
        # Jesli sklep ma Shopify.currency z przelicznikiem != 1.0 i domena nie jest .pl,
        # bazowa waluta w chmurze bedzie EUR (chronimy przed amerykanskimi sklepami z PLN).
        m_sc = re.search(
            r'Shopify\.currency\s*=\s*\{\s*"active"\s*:\s*"([A-Z]{3})"\s*,\s*"rate"\s*:\s*"([0-9.]+)"',
            home,
        )
        sh_rate = float(m_sc.group(2)) if m_sc else 1.0
        is_geo_pln = cur == "PLN" and abs(sh_rate - 1.0) > 0.05 and not clean.endswith(".pl")
        store_cur = "EUR" if is_geo_pln else cur

        colls: list[str] = []
        lst, lbody = fetch(f"{base}/collections.json?limit=250", accept_json=True, timeout=8.0, retries=0)
        if lst == 200 and lbody:
            try:
                scored = []
                for c in json.loads(lbody).get("collections", []) or []:
                    h = str(c.get("handle") or "")
                    t = str(c.get("title") or "")
                    cnt = int(c.get("products_count") or 0)
                    if not h or _KIDS.search(f"{h} {t}"):
                        continue
                    if _SALE_EXACT.match(h):
                        scored.append((0, -cnt, h))
                    elif _SALE_PART.search(f"{h} {t}"):
                        scored.append((1, -cnt, h))
                scored.sort()
                colls = [f"/collections/{h}" for _, _, h in scored[:4]]
            except Exception:
                pass
        for fh in ("/collections/sale", "/collections/outlet", "/collections/wyprzedaz", ""):
            if fh not in colls:
                colls.append(fh)

        ship = _DEFAULT_SHIP.get(store_cur, 14.0)
        best = None
        for coll in colls[:4]:
            u = base + coll
            qst, qbody = fetch(f"{u}/products.json?limit=250&page=1", accept_json=True, timeout=9.0, retries=0)
            if qst != 200 or not qbody:
                continue
            try:
                prods = json.loads(qbody).get("products", [])
            except Exception:
                continue
            if not prods:
                continue
            cfg = {"id": _slug_id(clean), "name": clean, "url": u, "currency": store_cur, "shipping_to_pl": ship}
            offs = shopify_conn.parse_products(prods, cfg, fx, base, price_currency=cur)
            if offs and (not best or len(offs) > best["discounted"]):
                best = {
                    "id": _slug_id(clean),
                    "name": f"{clean} — Sale",
                    "url": u,
                    "connector": "shopify",
                    "currency": store_cur,
                    "shipping_to_pl": ship,
                    "enabled": True,
                    "max_pages": 2,
                    "discounted": len(offs),
                    "sample": offs[0].title,
                }
            if best and best["discounted"] >= 15 and coll != "":
                break
        return best

    # 2. HTML (Polska / UE)
    cur = "PLN" if clean.endswith(".pl") else "EUR"
    ship = _DEFAULT_SHIP[cur]
    cands: list[str] = []
    for m in _HTML_HREF.finditer(home):
        href = m.group(1).strip().replace("&amp;", "&")
        if any(b in href.lower() for b in ("javascript:", "#", ".css", ".js", ".jpg", ".png", "dziec", "kids", "salewa")):
            continue
        full = urljoin(base + "/", href)
        if M.domain_of(full) == M.domain_of(base) and full not in cands:
            cands.append(full)
    cands.sort(key=lambda u: len(urlparse(u).path))
    for p in _HTML_PATHS:
        gu = base + p
        if gu not in cands:
            cands.append(gu)

    best = None
    for u in cands[:5]:
        ust, ubody = fetch(u, timeout=9.0, retries=0)
        if ust != 200 or not ubody:
            continue
        cfg = {"id": _slug_id(clean), "name": clean, "url": u, "currency": cur, "shipping_to_pl": ship}
        offs = html_conn.parse_page(ubody, cfg, fx, page_url=u)
        disc = [o for o in offs if o.original_price_pln and o.original_price_pln > o.price_pln]
        if disc and (not best or len(disc) > best["discounted"]):
            best = {
                "id": _slug_id(clean),
                "name": f"{clean} — Wyprzedaż",
                "url": u,
                "connector": "html",
                "currency": cur,
                "shipping_to_pl": ship,
                "enabled": True,
                "max_pages": 2,
                "discounted": len(disc),
                "sample": disc[0].title,
            }
        if best and best["discounted"] >= 12:
            break
    return best


def discover_domains(domains: list[str], base_dir: str, save: bool = False) -> list[dict]:
    rules = yaml.safe_load(open(os.path.join(base_dir, "config", "rules.yaml"), encoding="utf-8"))
    fx = dict(rules.get("fallback_rates", {}), PLN=1.0)
    stores_path = os.path.join(base_dir, "config", "stores.yaml")
    local_path = os.path.join(base_dir, "config", "stores_local.yaml")
    s1 = yaml.safe_load(open(stores_path, encoding="utf-8"))["stores"]
    s2 = yaml.safe_load(open(local_path, encoding="utf-8"))["stores"] if os.path.exists(local_path) else []
    existing_doms = {M.domain_of(s.get("url", "")) for s in s1 + s2 if s.get("enabled")}
    existing_ids = {s["id"] for s in s1 + s2}

    todo = []
    for d in domains:
        clean = re.sub(r"^https?://", "", d.strip().lower()).split("/")[0].replace("www.", "")
        if clean and clean not in existing_doms and clean not in todo:
            todo.append(clean)

    found: list[dict] = []
    if not todo:
        return found
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(16, len(todo))) as ex:
        for res in ex.map(lambda dom: probe_domain(dom, fx), todo):
            if res and res["discounted"] > 0:
                base_id = res["id"]
                n = 2
                while res["id"] in existing_ids:
                    res["id"] = f"{base_id}_{n}"
                    n += 1
                existing_ids.add(res["id"])
                found.append(res)

    if save and found:
        with open(stores_path, encoding="utf-8") as f:
            raw_text = f.read()
        lines = ["\n  # --- Auto-discovered stores (scanner --discover) ---"]
        for r in found:
            lines.extend([
                f"  - id: {r['id']}",
                f'    name: "{r["name"]}"',
                f"    url: {r['url']}",
                f"    connector: {r['connector']}",
                f"    currency: {r['currency']}",
                f"    shipping_to_pl: {r['shipping_to_pl']}",
                "    enabled: true",
                f"    max_pages: {r['max_pages']}",
            ])
        with open(stores_path, "w", encoding="utf-8") as f:
            f.write(raw_text.rstrip() + "\n" + "\n".join(lines) + "\n")
    return found

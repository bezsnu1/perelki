#!/usr/bin/env python3
"""Perełki: skaner okazji ubraniowych pod resell na Vinted.

Co robi (wszystko za darmo):
  1. Pobiera /products.json ze sklepów Shopify (shops.json + automatycznie odkryte z candidates.txt).
  2. Wyłapuje markowe produkty z dużym rabatem lub nagłym spadkiem ceny (błąd cenowy).
  3. Sprawdza ceny podobnych ofert na Vinted i liczy szacowany zysk.
  4. Czyta RSS portali z okazjami (błędy cenowe).
  5. Wysyła alerty na Telegram.
"""
import argparse
import html
import json
import os
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
NOISE = {"men", "mens", "men's", "women", "womens", "women's", "unisex", "the", "and", "with", "new",
         "ss23", "ss24", "ss25", "aw23", "aw24", "aw25", "fw23", "fw24", "fw25", "sale", "-", "–", "|"}


# ----------------------------------------------------------------------------- HTTP
def http_get(url, params=None, headers=None, timeout=20, retries=2):
    h = {"User-Agent": UA, "Accept": "application/json,text/html,*/*;q=0.8"}
    if headers:
        h.update(headers)
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code in (429, 503) and attempt < retries:
                time.sleep(2 + attempt * 3)
                continue
            return r
        except requests.RequestException:
            if attempt < retries:
                time.sleep(1 + attempt)
    return None


def now_ts():
    return int(time.time())


# ----------------------------------------------------------------------------- stan
def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_state(path):
    st = load_json(path, {})
    for k, v in (("prices", {}), ("alerts", {}), ("shops", {}), ("extra_shops", []), ("tested", []),
                 ("vinted", {}), ("seen_links", {}), ("daily", {}), ("last_summary", "")):
        st.setdefault(k, v)
    return st


def save_state(path, st):
    Path(path).write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ----------------------------------------------------------------------------- kursy
def get_rates(cfg):
    rates = dict(cfg["rates_to_pln"])
    r = http_get("https://api.frankfurter.app/latest", params={"from": "PLN"}, timeout=10, retries=0)
    try:
        if r is not None and r.status_code == 200:
            for cur, per_pln in r.json().get("rates", {}).items():
                if per_pln:
                    rates[cur] = 1.0 / per_pln
    except (ValueError, ZeroDivisionError):
        pass
    return rates


# ----------------------------------------------------------------------------- Shopify
def fetch_shop_products(shop, cfg):
    base = "https://" + shop["domain"]
    path = shop.get("path", "/products.json")
    products = []
    for page in range(1, shop.get("max_pages", cfg["max_pages"]) + 1):
        r = http_get(f"{base}{path}", params={"limit": 250, "page": page})
        if r is None or r.status_code != 200:
            if page == 1:
                return None
            break
        try:
            items = r.json().get("products", [])
        except ValueError:
            return None if page == 1 else products
        if not items:
            break
        products += items
        if len(items) < 250:
            break
        time.sleep(0.3)
    return products


CANON = {}


def brand_pattern(brands):
    CANON.clear()
    CANON.update({b.lower(): b for b in brands})
    parts = sorted((re.escape(b.lower()) for b in brands), key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(" + "|".join(parts) + r")(?![a-z0-9])")


def parse_offer(product, shop, cfg, rates, bre):
    hay = f"{product.get('vendor', '')} {product.get('title', '')}".lower()
    m = bre.search(hay)
    if not m:
        return None
    if any(k in hay or k in (product.get("product_type") or "").lower() for k in cfg["exclude_keywords"]):
        return None
    best = None
    sizes = []
    for v in product.get("variants", []):
        if not v.get("available"):
            continue
        try:
            price = float(v["price"])
            cmp_ = float(v["compare_at_price"]) if v.get("compare_at_price") else 0.0
        except (TypeError, ValueError, KeyError):
            continue
        if price <= 0:
            continue
        size = v.get("option1") or v.get("title")
        if size and size != "Default Title":
            sizes.append(str(size))
        if best is None or price < best[0]:
            best = (price, cmp_)
    if best is None:
        return None
    price, cmp_ = best
    cur = shop.get("currency", "EUR")
    rate = rates.get(cur, 1.0)
    img = None
    if product.get("images"):
        img = product["images"][0].get("src")
    elif product.get("image"):
        img = product["image"].get("src")
    return {
        "key": f"{shop['domain']}:{product.get('id')}",
        "shop": shop["domain"], "title": product.get("title", ""), "vendor": product.get("vendor", ""),
        "brand": CANON.get(m.group(1), m.group(1)), "url": f"https://{shop['domain']}/products/{product.get('handle')}",
        "image": img, "price": price, "compare_at": cmp_, "currency": cur,
        "price_pln": price * rate, "compare_pln": cmp_ * rate,
        "discount": (1 - price / cmp_) if cmp_ > price else 0.0,
        "sizes": sorted(set(sizes))[:10], "type": product.get("product_type", ""),
        "ship_pln": shop.get("ship_pln", cfg["default_ship_pln"]),
    }


# ----------------------------------------------------------------------------- Vinted
class Vinted:
    def __init__(self, cfg, state):
        self.cfg, self.state = cfg, state
        self.domain = cfg["vinted_domain"]
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8"})
        self.ready = None
        self.lookups = 0

    def _init(self):
        if self.ready is None:
            try:
                r = self.s.get(f"https://{self.domain}/", timeout=20)
                self.ready = r.status_code == 200
            except requests.RequestException:
                self.ready = False
        return self.ready

    @staticmethod
    def build_query(offer):
        words = re.sub(r"[^\w\s'.-]", " ", offer["title"].lower()).split()
        brand_words = set(offer["brand"].lower().split())
        words = [w for w in words if w not in NOISE and w not in brand_words and not re.fullmatch(r"\d{2,}", w)]
        return " ".join([offer["brand"]] + words[:4])

    def search_url(self, query):
        return f"https://{self.domain}/catalog?search_text={requests.utils.quote(query)}"

    def comps(self, offer):
        """Zwraca (est_sale_pln, n_comps, median) albo None."""
        query = self.build_query(offer)
        cache = self.state["vinted"].get(query)
        ttl = self.cfg["vinted_cache_days"] * 86400
        if cache and now_ts() - cache["ts"] < ttl:
            return self._estimate(cache["prices"])
        if self.lookups >= self.cfg["vinted_max_lookups_per_run"] or not self._init():
            return None
        self.lookups += 1
        time.sleep(random.uniform(1.0, 2.0))
        try:
            r = self.s.get(f"https://{self.domain}/api/v2/catalog/items",
                           params={"search_text": query, "order": "relevance", "per_page": 40},
                           headers={"Accept": "application/json"}, timeout=20)
            if r.status_code != 200:
                return None
            items = r.json().get("items", [])
        except (requests.RequestException, ValueError):
            return None
        prices = []
        brand_l = offer["brand"].lower()
        for it in items:
            blob = f"{it.get('brand_title', '')} {it.get('title', '')}".lower()
            if brand_l.split()[0] not in blob:
                continue
            p = it.get("price")
            try:
                p = float(p["amount"] if isinstance(p, dict) else p)
            except (TypeError, ValueError, KeyError):
                continue
            if p > 0:
                prices.append(p)
        self.state["vinted"][query] = {"ts": now_ts(), "prices": prices}
        return self._estimate(prices)

    def _estimate(self, prices):
        if len(prices) < self.cfg["vinted_min_comps"]:
            return None
        s = sorted(prices)
        p40 = s[int(len(s) * 0.4)]
        return p40 * self.cfg["vinted_haircut"], len(s), statistics.median(s)


# ----------------------------------------------------------------------------- ocena
def evaluate(offer, vinted, cfg, state):
    """Zwraca dict z alertem albo None."""
    prev = state["prices"].get(offer["key"])
    price_drop = bool(prev and offer["price"] <= prev * (1 - cfg["price_drop_alert"]))
    if offer["price_pln"] < cfg["min_price_pln"]:
        return None
    if not (offer["discount"] >= cfg["min_discount"] or price_drop):
        return None
    est = vinted.comps(offer) if vinted else None
    offer = dict(offer, price_drop=price_drop, prev_price=prev, vinted_query=Vinted.build_query(offer))
    if est:
        sale, n, median = est
        cost = offer["price_pln"] + offer["ship_pln"]
        profit = sale - cost
        roi = profit / cost if cost else 0
        if profit < cfg["min_profit_pln"] or roi < cfg["min_roi"]:
            return None
        offer.update(sale=sale, comps=n, median=median, profit=profit, roi=roi,
                     error=bool(offer["price_pln"] <= cfg["error_price_ratio"] * median
                                or offer["discount"] >= cfg["error_discount"] or price_drop))
    else:
        if offer["discount"] < cfg["no_vinted_min_discount"] and not price_drop:
            return None
        offer.update(sale=None, comps=0, median=None, profit=None, roi=None,
                     error=bool(offer["discount"] >= cfg["error_discount"] or price_drop))
    return offer


def dedupe(offer, state):
    old = state["alerts"].get(offer["key"])
    if old and offer["price"] >= old["price"] * 0.9:
        return False
    return True


# ----------------------------------------------------------------------------- Telegram
def tg_call(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return None
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=20)
    except requests.RequestException:
        return None


def notify(text, photo=None, buttons=None, dry=False):
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if dry or not os.environ.get("TELEGRAM_BOT_TOKEN") or not chat:
        print("\n[ALERT]" + ("[foto " + photo + "]" if photo else ""), re.sub(r"<[^>]+>", "", text), buttons or "")
        return True
    markup = {"inline_keyboard": [[{"text": t, "url": u} for t, u in row] for row in buttons]} if buttons else None
    if photo:
        r = tg_call("sendPhoto", {"chat_id": chat, "photo": photo, "caption": text[:1000],
                                  "parse_mode": "HTML", **({"reply_markup": markup} if markup else {})})
        if r is not None and r.status_code == 200:
            return True
    r = tg_call("sendMessage", {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                "disable_web_page_preview": False, **({"reply_markup": markup} if markup else {})})
    return bool(r is not None and r.status_code == 200)


def format_offer(o, vinted):
    e = html.escape
    head = "🚨 <b>BŁĄD CENOWY?</b>" if o["error"] else "💎 <b>Perełka</b>"
    lines = [f"{head} · {e(o['brand'])}", f"<b>{e(o['title'][:90])}</b>", f"🏪 {e(o['shop'])}"]
    price = f"{o['price']:.2f} {o['currency']} (~{o['price_pln']:.0f} zł)"
    if o["compare_at"] > o["price"]:
        price += f" ← było {o['compare_at']:.0f} {o['currency']} (−{o['discount'] * 100:.0f}%)"
    lines.append("💰 " + price)
    if o.get("price_drop") and o.get("prev_price"):
        lines.append(f"📉 Spadek z {o['prev_price']:.2f} {o['currency']} od ostatniego skanu")
    if o["sizes"]:
        lines.append("📏 Rozmiary: " + e(", ".join(o["sizes"])))
    if o["profit"] is not None:
        lines.append(f"📈 Vinted: ok. {o['sale']:.0f} zł ({o['comps']} ofert, mediana {o['median']:.0f} zł)")
        lines.append(f"✅ Szac. zysk: <b>{o['profit']:.0f} zł</b> (ROI {o['roi'] * 100:.0f}%, w tym wysyłka ~{o['ship_pln']:.0f} zł)")
    else:
        lines.append("⚠️ Brak wyceny z Vinted – sprawdź ręcznie")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- RSS
def parse_rss(xml_text):
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for it in root.iter("item"):
        out.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                    "desc": re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))})
    return out


def scan_feeds(cfg, state, bre, dry):
    sent, ok, fail = 0, 0, []
    kw = [k.lower() for k in cfg["error_keywords"]]
    for feed in cfg["feeds"]:
        items = []
        for url in feed.get("urls") or [feed["url"]]:
            r = http_get(url, headers={"Accept": "application/rss+xml,application/xml,text/xml"}, retries=1)
            if r is not None and r.status_code == 200:
                items = parse_rss(r.text)
                if items:
                    break
        if not items:
            fail.append(feed["name"])
            continue
        ok += 1
        for it in items:
            if not it["link"] or it["link"] in state["seen_links"]:
                continue
            blob = f"{it['title']} {it['desc'][:600]}".lower()
            brand = bre.search(blob)
            is_err = any(k in blob for k in kw)
            pct = [int(x) for x in re.findall(r"-\s?(\d{2})\s?%", blob)]
            big = bool(pct) and max(pct) >= cfg["rss_min_percent"]
            if brand and (is_err or big):
                state["seen_links"][it["link"]] = now_ts()
                tag = "🚨 <b>Możliwy błąd cenowy</b>" if is_err else "🔥 <b>Duża przecena</b>"
                notify(f"{tag} · {html.escape(feed['name'])}\n<b>{html.escape(it['title'][:140])}</b>",
                       buttons=[[("🔗 Otwórz", it["link"])]], dry=dry)
                sent += 1
    return sent, ok, fail


# ----------------------------------------------------------------------------- odkrywanie sklepów
def discover_shops(cfg, state):
    path = ROOT / "candidates.txt"
    if not path.exists():
        return 0
    known = {s["domain"] for s in load_json(ROOT / "shops.json", [])} | {s["domain"] for s in state["extra_shops"]}
    todo = []
    for line in path.read_text(encoding="utf-8").splitlines():
        d = line.strip()
        if d and not d.startswith("#") and d not in known and d not in state["tested"]:
            todo.append(d)
    added = 0
    for d in todo[:cfg["discover_per_run"]]:
        state["tested"].append(d)
        r = http_get(f"https://{d}/products.json", params={"limit": 1}, retries=0, timeout=15)
        try:
            ok = bool(r is not None and r.status_code == 200 and r.json().get("products"))
        except ValueError:
            ok = False
        if not ok:
            continue
        cur = "EUR"
        m = http_get(f"https://{d}/meta.json", retries=0, timeout=15)
        try:
            if m is not None and m.status_code == 200:
                cur = m.json().get("currency") or "EUR"
        except ValueError:
            pass
        state["extra_shops"].append({"domain": d, "currency": cur})
        added += 1
    return added


# ----------------------------------------------------------------------------- główny przebieg
def run(args):
    cfg = load_json(ROOT / "config.json", {})
    state = load_state(args.state)
    shops = load_json(ROOT / "shops.json", []) + state["extra_shops"]
    bre = brand_pattern(cfg["brands"])
    rates = get_rates(cfg)
    vinted = Vinted(cfg, state)
    ts = now_ts()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    discovered = discover_shops(cfg, state)
    shops = load_json(ROOT / "shops.json", []) + state["extra_shops"]

    # które sklepy skanować (zepsute sprawdzamy rzadziej)
    active = []
    for s in shops:
        info = state["shops"].get(s["domain"], {})
        if info.get("fails", 0) >= 12 and ts - info.get("last_try", 0) < 86400:
            continue
        active.append(s)

    def work(shop):
        return shop, fetch_shop_products(shop, cfg)

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(work, active))

    offers, scanned, failed = [], 0, []
    for shop, products in results:
        info = state["shops"].setdefault(shop["domain"], {"fails": 0, "last_try": 0})
        info["last_try"] = ts
        if products is None:
            info["fails"] = info.get("fails", 0) + 1
            failed.append(shop["domain"])
            continue
        info["fails"] = 0
        info["count"] = len(products)
        scanned += len(products)
        for p in products:
            o = parse_offer(p, shop, cfg, rates, bre)
            if o:
                offers.append(o)

    # wycena i alerty
    alerts = []
    cand = sorted(offers, key=lambda o: -o["discount"])
    for o in cand:
        if not dedupe(o, state):
            continue
        res = evaluate(o, vinted, cfg, state)
        if res:
            alerts.append(res)
    alerts.sort(key=lambda a: (not a["error"], -(a["profit"] if a["profit"] is not None else -1)))

    sent = 0
    for a in alerts[:cfg["max_alerts_per_run"]]:
        buttons = [[("🛒 Kup", a["url"])], [("🔎 Vinted", vinted.search_url(a["vinted_query"]))]]
        if notify(format_offer(a, vinted), photo=a["image"], buttons=buttons, dry=args.dry_run):
            state["alerts"][a["key"]] = {"price": a["price"], "ts": ts}
            sent += 1
    if len(alerts) > cfg["max_alerts_per_run"]:
        notify(f"ℹ️ Jeszcze {len(alerts) - cfg['max_alerts_per_run']} okazji czeka – pokażę w kolejnym skanie.", dry=args.dry_run)

    # zapamiętaj ceny produktów markowych (do wykrywania spadków)
    for o in offers:
        state["prices"][o["key"]] = round(o["price"], 2)

    rss_sent, feeds_ok, feeds_fail = scan_feeds(cfg, state, bre, args.dry_run) if not args.no_rss else (0, 0, [])

    # sprzątanie
    state["alerts"] = {k: v for k, v in state["alerts"].items() if ts - v["ts"] < 14 * 86400}
    state["seen_links"] = {k: v for k, v in state["seen_links"].items() if ts - v < 14 * 86400}
    state["vinted"] = {k: v for k, v in state["vinted"].items() if ts - v["ts"] < 14 * 86400}
    d = state["daily"]
    d["alerts"] = d.get("alerts", 0) + sent + rss_sent
    d["scans"] = d.get("scans", 0) + 1

    # dzienne podsumowanie
    if state["last_summary"] != today and datetime.now(timezone.utc).hour >= 6 and not args.no_summary:
        broken = [dom for dom, i in state["shops"].items() if i.get("fails", 0) >= 3]
        text = (f"📊 <b>Perełki – raport dzienny</b>\n"
                f"Skanów: {d['scans']}, alertów: {d['alerts']}\n"
                f"Sklepów aktywnych: {len(shops) - len(broken)}/{len(shops)} (nowo odkryte dziś: {discovered})\n"
                f"Produktów markowych w obserwacji: {len(state['prices'])}\n"
                f"Vinted: {'działa' if vinted.ready else 'niedostępny/zablokowany' if vinted.ready is False else 'nie użyty'}\n"
                f"Źródła RSS ok: {feeds_ok}/{len(cfg['feeds'])}" +
                (f"\n⚠️ Nie działają: {', '.join(broken[:8])}" if broken else "") +
                (f"\n⚠️ RSS: {', '.join(feeds_fail)}" if feeds_fail else ""))
        notify(text, dry=args.dry_run)
        state["last_summary"] = today
        state["daily"] = {}

    print(f"Sklepów: {len(active)} (błędy: {len(failed)}), produktów: {scanned}, markowych: {len(offers)}, "
          f"alertów: {sent}+{rss_sent} RSS, odkryto: {discovered}")
    if failed:
        print("Nie działają:", ", ".join(failed))
    if not args.no_save:
        save_state(args.state, state)
    return {"alerts": alerts, "sent": sent, "state": state}


def get_chat_id():
    r = tg_call("getUpdates", {})
    if r is None or r.status_code != 200:
        print("Nie udało się pobrać wiadomości. Sprawdź TELEGRAM_BOT_TOKEN.")
        return
    for u in r.json().get("result", []):
        m = u.get("message") or {}
        if m.get("chat"):
            print("chat_id:", m["chat"]["id"], "| od:", m["chat"].get("first_name", ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default=str(ROOT / "state.json"))
    ap.add_argument("--dry-run", action="store_true", help="nie wysyłaj na Telegram, tylko wypisz")
    ap.add_argument("--no-rss", action="store_true")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--get-chat-id", action="store_true", help="wypisz chat_id po napisaniu do bota")
    ap.add_argument("--test-telegram", action="store_true")
    args = ap.parse_args()
    if args.get_chat_id:
        return get_chat_id()
    if args.test_telegram:
        ok = notify("✅ Perełki: połączenie z Telegramem działa.")
        sys.exit(0 if ok else 1)
    run(args)


if __name__ == "__main__":
    main()

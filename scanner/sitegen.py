"""Generator strony-kokpitu resellera (v4): lekki, szybki, 100% statyczny HTML+JS (0 zl).

Biale tlo, systemowa czcionka, jeden akcent (#1a7a3a).
Nowosci w Kokpicie Resellera:
- 3 zakladki: Okazje (1 szt.), Paczki UE (2 szt. w jednym sklepie), Prawie okazje (pod kod -10% / hity).
- Interaktywny Kalkulator Koszyka (liczba sztuk 1/2/3, kod rabatowy -10%/-15%/-20%, darmowa wysylka)
  przeliczajacy koszt i realny zysk na zywo w przegladarce.
- Odznaki ryzyka i plynnosci: FRESH DROP, plynnosc rozmiarow, ryzyko zwrotu (PL vs UE), zrodlo Vinted (Nowe P25).
- Prywatna Pamiec Flipow (localStorage + eksport JSON): Kupilem / Sprzedane / Ukryj + licznik zamrozonego kapitalu.
"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

ACCENT = "#1a7a3a"
AFFILIATE_ENABLED = False
CONTACT_EMAIL = os.environ.get("PERELKI_CONTACT_EMAIL", "").strip()
EU_CURRENCIES = {"PLN", "EUR", "DKK", "SEK", "NOK"}

TIER_LABEL = {
    "VERIFIED": "zweryfikowane na Vinted (Nowe)",
    "PRICE_ERROR": "możliwy błąd cenowy",
    "MEGA_DEAL": "mega okazja",
    "MARKET": "okazja (mediana sklepów)",
    "BUNDLE_2X": "paczka 2 szt. (UE)",
    "NEAR_MISS": "blisko progu / pod kod -10%",
}

SIZE_LABEL = {
    "good": ("Rozmiary OK (2+)", "ok"),
    "single": ("UWAGA: 1 rozmiar", "warn"),
    "extreme": ("Rozmiary skrajne", "bad"),
    "unknown": ("Rozmiary: sprawdź w sklepie", "muted"),
}


def _contact_html() -> str:
    if CONTACT_EMAIL:
        e = html.escape(CONTACT_EMAIL)
        return f'<a href="mailto:{e}">{e}</a>'
    return "adres kontaktowy wkrótce"


TELEGRAM_URL = os.environ.get("PERELKI_TELEGRAM_URL", "").strip()


def _telegram_header() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'<a class="tg" href="{html.escape(TELEGRAM_URL)}">Telegram</a>'
    return ""


def _telegram_contact() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'Telegram: <a href="{html.escape(TELEGRAM_URL)}">grupa z alertami</a>.'
    return "Telegram: alerty z tych ofert idą też do grupy na Telegramie."


def _last_sunday(year: int, month: int) -> datetime:
    nxt = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def pl_time(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        loc = dt.astimezone(ZoneInfo("Europe/Warsaw"))
    except Exception:
        start = _last_sunday(dt.year, 3).replace(hour=1)
        end = _last_sunday(dt.year, 10).replace(hour=1)
        loc = dt.astimezone(timezone(timedelta(hours=2 if start <= dt < end else 1)))
    return loc.strftime("%d.%m.%Y, %H:%M")


CSS = """*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#111;background:#fff;line-height:1.45}
a{color:#1a7a3a}
.wrap{max-width:1060px;margin:0 auto;padding:0 16px}
.top{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;z-index:10}
.top .wrap{display:flex;align-items:center;gap:20px;padding:10px 16px;flex-wrap:wrap}
.brand{font-size:19px;font-weight:700;text-decoration:none;color:#111;white-space:nowrap}
.brand span{color:#1a7a3a}
nav{display:flex;gap:16px;flex-wrap:wrap;margin-left:auto}
nav a,.tg{color:#333;text-decoration:none;font-size:14px}
nav a:hover,.tg:hover{text-decoration:underline}
.intro{padding:20px 0 8px}
.intro h1{margin:0 0 6px;font-size:24px;line-height:1.25}
.intro p{margin:0;color:#444;font-size:15px;max-width:780px}
.demo{background:#f5f5f5;border:1px solid #ddd;padding:10px 12px;font-size:14px;margin:14px 0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:0;border:1px solid #ddd;margin:16px 0}
.stat{padding:12px 14px;border-right:1px solid #ddd}
.stat:last-child{border-right:0}
.stat b{display:block;font-size:22px;line-height:1.2}
.stat span{font-size:13px;color:#555}
.cockpit-bar{background:#f8faf8;border:1px solid #cce0d1;padding:12px 14px;margin:14px 0;display:flex;gap:14px;flex-wrap:wrap;align-items:center;font-size:14px}
.cockpit-bar strong{color:#1a7a3a}
.cockpit-bar select,.cockpit-bar button{padding:5px 8px;border:1px solid #bbb;border-radius:4px;background:#fff;font:inherit;cursor:pointer}
.tracker-bar{background:#fafafa;border:1px solid #ddd;padding:10px 14px;margin:0 0 14px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;font-size:13px;color:#333}
.tracker-bar b{color:#111}
.tracker-bar button{margin-left:auto;padding:4px 9px;border:1px solid #bbb;border-radius:4px;background:#fff;font-size:12px;cursor:pointer}
.tabs{display:flex;gap:6px;border-bottom:2px solid #ddd;margin:18px 0 0;flex-wrap:wrap}
.tab{padding:9px 14px;border:1px solid #ddd;border-bottom:0;background:#f7f7f7;cursor:pointer;font:inherit;font-size:14px;font-weight:600;color:#333;border-radius:4px 4px 0 0}
.tab.active{background:#fff;color:#1a7a3a;border-color:#1a7a3a;margin-bottom:-2px;padding-bottom:11px}
.tab-panel{display:none}
.tab-panel.active{display:block}
h2{margin:26px 0 10px;font-size:19px}
.section-note{margin:0 0 10px;color:#555;font-size:14px}
.featured{border:1px solid #ddd}
.feat{display:flex;gap:16px;padding:14px;border-bottom:1px solid #e5e5e5}
.feat:last-child{border-bottom:0}
.feat .thumb{width:140px;min-width:140px}
.feat .thumb img{width:140px;height:140px;object-fit:cover;display:block}
.feat h3{font-size:17px}
.rank{font-size:12px;color:#555;margin:0 0 4px}
.filters{padding:12px 0;border-bottom:1px solid #ddd;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.filters select,.filters input{padding:7px 8px;border:1px solid #bbb;border-radius:4px;font:inherit;background:#fff}
.filters label{font-size:14px}
.count{font-size:14px;color:#555;margin:12px 0 0}
.deal,.extra-deal{display:flex;gap:14px;padding:14px 4px;border-bottom:1px solid #e5e5e5}
.deal.is-bought,.extra-deal.is-bought{background:#f3fbf5}
.deal.is-sold,.extra-deal.is-sold{background:#f6f6f6;opacity:0.75}
.thumb{width:96px;min-width:96px}
.thumb img{width:96px;height:96px;object-fit:cover;display:block}
.noimg{display:block;width:96px;height:96px;background:#f0f0f0;color:#777;font-size:12px;text-align:center;line-height:96px}
.feat .noimg{line-height:140px}
.main{flex:1;min-width:0}
.main h3{margin:0 0 4px;font-size:16px;padding:0}
.meta{margin:2px 0;color:#555;font-size:13px}
.tier{font-weight:600;color:#111}
.badges{display:flex;gap:6px;flex-wrap:wrap;margin:5px 0}
.badge{display:inline-block;font-size:11px;padding:2px 6px;border-radius:3px;border:1px solid #ccc;color:#333;background:#fff}
.badge.drop{border-color:#b00020;color:#b00020;font-weight:700;background:#fff5f5}
.badge.ok{border-color:#1a7a3a;color:#1a7a3a;background:#f2faf4}
.badge.warn{border-color:#b26a00;color:#8a5100;background:#fff9eb}
.badge.bad{border-color:#b00020;color:#b00020;background:#fff5f5}
.badge.muted{border-color:#bbb;color:#555}
.sizes{margin:6px 0 0;font-size:13px}
.actions{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap}
.act-btn{padding:3px 8px;font-size:12px;border:1px solid #bbb;border-radius:3px;background:#fff;cursor:pointer;color:#222}
.act-btn:hover{border-color:#1a7a3a;color:#1a7a3a}
.prices{width:255px;min-width:255px;text-align:right}
.price{font-size:17px;font-weight:700}
.price s{color:#777;font-weight:400;font-size:14px}
.disc{color:#b00020;font-weight:700}
.profit{color:#1a7a3a;font-weight:700}
.profit.neg{color:#b00020}
.buy{display:inline-block;margin-top:8px;color:#1a7a3a;font-weight:600}
.vinted{display:inline-block;margin-top:4px;font-size:13px}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:0;border:1px solid #ddd}
.step{padding:14px;border-right:1px solid #ddd}
.step:last-child{border-right:0}
.step b{display:block;font-size:15px;margin-bottom:4px}
.step p{margin:0;font-size:14px;color:#444}
.shops-search{width:100%;max-width:360px;padding:8px 10px;border:1px solid #bbb;border-radius:4px;font:inherit;margin-bottom:12px}
.shops{display:grid;grid-template-columns:repeat(3,1fr);gap:0;border:1px solid #ddd}
.shop{padding:12px 14px;border-bottom:1px solid #e5e5e5;border-right:1px solid #e5e5e5}
.shop:nth-child(3n){border-right:0}
.shop h3{font-size:15px}
.shop h3 a{color:#111;text-decoration:none}
.shop h3 a:hover{text-decoration:underline}
.shop p{margin:2px 0;font-size:13px;color:#555}
.tag{display:inline-block;font-size:12px;border:1px solid #bbb;border-radius:3px;padding:1px 6px;margin-top:6px;color:#333}
.tag.local{border-color:#1a7a3a;color:#1a7a3a}
.tag.off{border-color:#b00020;color:#b00020}
.biz{border:1px solid #ddd;padding:16px}
.biz ul{margin:8px 0;padding-left:20px}
.biz li{margin:4px 0;font-size:14px}
.textblock p{margin:0 0 8px;max-width:760px;font-size:15px}
footer nav{display:flex;gap:16px;flex-wrap:wrap;margin:0 0 10px}
footer nav a{color:#1a7a3a;text-decoration:none}
footer nav a:hover{text-decoration:underline}
.contact{font-size:15px}
footer{border-top:1px solid #ddd;padding:18px 0 28px;color:#555;font-size:13px;margin-top:32px}
footer p{margin:6px 0;max-width:760px}
@media(max-width:760px){.stats{grid-template-columns:repeat(2,1fr)}.stat:nth-child(2){border-right:0}.steps{grid-template-columns:1fr}.step{border-right:0;border-bottom:1px solid #ddd}.step:last-child{border-bottom:0}.shops{grid-template-columns:repeat(2,1fr)}.shop:nth-child(3n){border-right:1px solid #e5e5e5}.shop:nth-child(2n){border-right:0}}
@media(max-width:640px){.deal,.extra-deal,.feat{flex-wrap:wrap}.prices{width:100%;min-width:0;text-align:left}.feat .thumb{width:96px;min-width:96px}.feat .thumb img,.feat .noimg{width:96px;height:96px}.feat .noimg{line-height:96px}.shops{grid-template-columns:1fr}.shop{border-right:0}nav{gap:12px}}
"""


def affiliate_url(url: str) -> str:
    if not AFFILIATE_ENABLED:
        return url
    return url


def affiliate_rel() -> str:
    return ' rel="sponsored nofollow"' if AFFILIATE_ENABLED else ""


_TLD_COUNTRY = {
    "pl": "Polska", "de": "Niemcy", "nl": "Holandia", "fr": "Francja",
    "it": "Włochy", "uk": "Wielka Brytania", "se": "Szwecja",
    "dk": "Dania", "fi": "Finlandia", "es": "Hiszpania",
    "at": "Austria", "no": "Norwegia", "eu": "UE", "be": "Belgia",
    "ch": "Szwajcaria", "pt": "Portugalia", "cz": "Czechy",
}


def _clean_name(full: str) -> str:
    name = (full or "").split(" — ")[0].split(" - ")[0].strip()
    name = re.sub(r"\s*\(.*\)\s*$", "", name).strip()
    return name or full or "Sklep"


def _shop_category(full: str, connector: str) -> str:
    low = (full or "").lower()
    if any(w in low for w in ("outlet", "sale", "wyprzeda", "promocj", "przecena", "okazj")):
        return "Outlet / wyprzedaż"
    return "Sklep" + (" · Shopify" if connector == "shopify" else "")


def load_shops() -> tuple[list[dict], int, int]:
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    shops: dict[str, dict] = {}
    n_cloud = 0
    n_local = 0
    try:
        import yaml  # type: ignore
    except Exception:
        return [], 0, 0
    for fname, is_local in (("config/stores.yaml", False), ("config/stores_local.yaml", True)):
        path = os.path.join(base, fname)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}
        except Exception:
            continue
        stores = data.get("stores") or []
        n_enabled = sum(1 for s in stores if s.get("enabled"))
        if is_local:
            n_local += n_enabled
        else:
            n_cloud += n_enabled
        entries = [s for s in stores
                   if s.get("enabled") or (s.get("off_reason") and
                                           str(s.get("currency", "")).upper() in EU_CURRENCIES)]
        for s in entries:
            url = (s.get("url") or "").split("?")[0]
            dom = urlparse(url).netloc.replace("www.", "")
            if not dom or "example" in dom:
                continue
            tld = dom.rsplit(".", 1)[-1].lower()
            country = _TLD_COUNTRY.get(tld, "UE")
            if tld == "uk" or dom.endswith(".co.uk"):
                country = "Wielka Brytania"
            enabled = bool(s.get("enabled"))
            if dom not in shops:
                shops[dom] = {
                    "name": _clean_name(s.get("name", "")),
                    "domain": dom,
                    "url": url,
                    "enabled": enabled,
                    "local": is_local,
                    "category": _shop_category(s.get("name", ""), s.get("connector", "")),
                    "country": country,
                    "off_reason": "" if enabled else str(s.get("off_reason", "")),
                }
            elif enabled and not shops[dom]["enabled"]:
                shops[dom].update(enabled=True, off_reason="", local=is_local)
    ordered = sorted(shops.values(), key=lambda x: x["name"].lower())
    return ordered, n_cloud, n_local


def _num(d: dict, key: str) -> float:
    try:
        return float(d.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _deal_badges(d: dict) -> str:
    esc = html.escape
    parts = []
    if d.get("fresh_drop"):
        prev = _num(d, "prev_price_pln")
        lbl = f"FRESH DROP (z {prev:.0f} zł)" if prev else "FRESH DROP"
        parts.append(f'<span class="badge drop">{esc(lbl)}</span>')
    sz_st = d.get("size_status") or "unknown"
    sz_lbl, sz_cls = SIZE_LABEL.get(sz_st, SIZE_LABEL["unknown"])
    parts.append(f'<span class="badge {sz_cls}">{esc(sz_lbl)}</span>')
    rr = d.get("return_risk") or ""
    if rr:
        r_cls = "ok" if "PL" in rr else ("warn" if "DE" in rr else "muted")
        parts.append(f'<span class="badge {r_cls}">Zwrot: {esc(rr)}</span>')
    src = d.get("vinted_source") or ""
    if src == "live_sku":
        parts.append('<span class="badge ok">Vinted po kodzie SKU</span>')
    elif src == "price_book":
        parts.append('<span class="badge muted">Cennik Vinted 24/7</span>')
    if d.get("sku"):
        parts.append(f'<span class="badge muted">SKU: {esc(str(d["sku"])[:18])}</span>')
    return f'<div class="badges">{"".join(parts)}</div>' if parts else ""


def _deal_html(d: dict, rank: int = 0, card_class: str = "deal") -> str:
    esc = html.escape
    img = (f'<img src="{esc(d.get("image") or "")}" alt="" loading="lazy">'
           if d.get("image") else '<span class="noimg">brak zdjęcia</span>')
    price = _num(d, "price_pln")
    orig = f'<s>{_num(d, "original_price_pln"):.0f} zł</s>' if d.get("original_price_pln") else ""
    disc = f'<span class="disc">-{_num(d, "discount_pct"):.0f}%</span>' if d.get("discount_pct") else ""
    omni = ""
    if d.get("omnibus_pln"):
        real = (f' (realnie -{_num(d, "real_discount_pct"):.0f}%)'
                if d.get("real_discount_pct") is not None else "")
        omni = f'<div class="meta">Najniższa cena z 30 dni: {_num(d, "omnibus_pln"):.0f} zł{real}</div>\n    '
    ship = _num(d, "shipping_pln")
    total_cost = _num(d, "total_cost_pln") or round(price + ship, 2)
    cost = (f'Koszt całkowity: <span class="js-cost">{total_cost:.0f}</span> zł'
            + (f' (w tym wysyłka {ship:.0f} zł)' if ship else ""))
    vref = _num(d, "vinted_median_pln")
    mref = _num(d, "market_median_pln")
    ref_for_js = vref if vref > 0 else mref
    if vref:
        vint = (f"Vinted (Nowe P25): {vref:.0f} zł "
                f"({int(_num(d, 'vinted_offers'))} ofert)")
    else:
        vint = "Vinted: niesprawdzone — sprawdź przed kupnem"
    p_val = _num(d, "profit_pln")
    mult_val = _num(d, "multiplier")
    profit = (f'<span class="profit js-profit">+{p_val:.0f} zł</span>'
              + (f' <span class="meta js-mult">(x{mult_val:.2f})</span>' if mult_val else "")
              if p_val else '<span class="js-profit">nieznany</span>')
    sizes = ", ".join(str(s) for s in (d.get("sizes") or []))[:70]
    title = esc(d.get("title", ""))
    tier = TIER_LABEL.get(d.get("tier", ""), d.get("tier", ""))
    seen = f' · od {esc(pl_time(d["first_seen"]))}' if d.get("first_seen") else ""
    vlink = ""
    if d.get("vinted_url"):
        label = "Oferty na Vinted (Nowe)" if d.get("verified") else "Sprawdź na Vinted (Nowe)"
        vlink = f'<br><a class="vinted" href="{esc(d["vinted_url"])}" target="_blank" rel="noopener">{label} →</a>'
    deal_key = esc(f"{d.get('store_id','')}|{d.get('title','')}|{price:.0f}")
    badges = _deal_badges(d) if not rank else ""
    actions = "" if rank else (
        f'<div class="actions">'
        f'<button type="button" class="act-btn js-buy" data-key="{deal_key}">Kupiłem</button>'
        f'<button type="button" class="act-btn js-sell" data-key="{deal_key}">Sprzedane</button>'
        f'<button type="button" class="act-btn js-hide" data-key="{deal_key}">Ukryj</button>'
        f'</div>'
    )
    if rank:
        cls, head, data = "feat", f'<p class="rank">#{rank} · najlepsza okazja</p>\n    ', ""
    else:
        cls, head = card_class, ""
        rr = d.get("return_risk") or ""
        is_pl = "1" if "PL" in rr else "0"
        data = (f' data-key="{deal_key}"'
                f' data-brand="{esc(d.get("brand", ""))}" data-cat="{esc(d.get("category", ""))}"'
                f' data-profit="{p_val:.0f}" data-discount="{_num(d, "discount_pct"):.1f}"'
                f' data-price="{price:.2f}" data-ship="{ship:.2f}" data-ref="{ref_for_js:.2f}"'
                f' data-verified="{1 if d.get("verified") else 0}"'
                f' data-size-status="{esc(d.get("size_status") or "unknown")}"'
                f' data-pl="{is_pl}"'
                f' data-seen="{esc(str(d.get("first_seen", "")))}" data-title="{title.lower()}"')
    buy_url = esc(affiliate_url(d.get("url") or "#"))
    rel = affiliate_rel()
    sizes_row = f'<div class="sizes">Rozmiary: {esc(sizes)}</div>' if sizes else ""
    note_row = f'<div class="meta">{esc(d.get("note", ""))}</div>' if d.get("note") else ""
    return (
        f'<article class="{cls}"{data}>\n'
        f'  <div class="thumb">{img}</div>\n'
        f'  <div class="main">\n'
        f'    {head}<h3>{title}</h3>\n'
        f'    <div class="meta"><span class="tier">{esc(tier)}</span> · {esc(d.get("brand", ""))} · {esc(d.get("store", ""))}{seen}</div>\n'
        f'    {badges}\n'
        f'    {omni}{sizes_row}\n'
        f'    {note_row}\n'
        f'    {actions}\n'
        f'  </div>\n'
        f'  <div class="prices">\n'
        f'    <div class="price">{price:.0f} zł {orig} {disc}</div>\n'
        f'    <div class="meta">{cost}</div>\n'
        f'    <div class="meta">{vint}</div>\n'
        f'    <div class="meta">Szacowany zysk: {profit}</div>\n'
        f'    <a class="buy" href="{buy_url}" target="_blank" rel="noopener"{rel}>Kup w sklepie →</a>{vlink}\n'
        f'  </div>\n'
        f'</article>'
    )


def _shops_html(shops: list[dict]) -> str:
    esc = html.escape
    cards = []
    for s in shops:
        if not s["enabled"]:
            tag = f'<span class="tag off">Chwilowo niedostępny ({esc(s["off_reason"])})</span>'
        elif s["local"]:
            tag = '<span class="tag local">Lokalny skan (PL IP)</span>'
        else:
            tag = '<span class="tag">Aktywny</span>'
        cards.append(
            f'<div class="shop" data-name="{esc(s["name"].lower() + " " + s["domain"].lower())}">\n'
            f'  <h3><a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s["name"])}</a></h3>\n'
            f'  <p>{esc(s["category"])} · {esc(s["country"])}</p>\n'
            f'  {tag}\n'
            f'</div>'
        )
    return "\n".join(cards)


def render(deals: list[dict], out_dir: str, generated_at: str, demo: bool = False,
           bundles: list[dict] | None = None, near_miss: list[dict] | None = None,
           price_book: dict | None = None) -> str:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "style.css"), "w", encoding="utf-8") as f:
        f.write(CSS)
    bundles = list(bundles or [])
    near_miss = list(near_miss or [])
    price_book = dict(price_book or {})
    shops, n_cloud, n_local = load_shops()
    n_shops = len(shops)
    n_deals = len(deals)
    n_verified = sum(1 for d in deals if d.get("verified"))
    best_profit = max((_num(d, "profit_pln") for d in deals), default=0.0)
    when = pl_time(generated_at)
    pb_count = int(price_book.get("count") or 0)
    pb_when = pl_time(price_book.get("updated_at") or "") if price_book.get("updated_at") else "brak danych"

    featured_deals = sorted(deals, key=lambda d: (-_num(d, "profit_pln"), -_num(d, "discount_pct")))[:3]
    featured_html = ("\n".join(_deal_html(d, rank=i + 1) for i, d in enumerate(featured_deals))
                     if featured_deals else "<p>Brak wyróżnionych ofert.</p>")
    deals_html = ("\n".join(_deal_html(d, rank=0, card_class="deal") for d in deals)
                  if deals else '<p class="meta">Teraz nie ma ofert spełniających progi. Sprawdź zakładkę Paczki UE albo Prawie okazje.</p>')
    bundles_html = ("\n".join(_deal_html(d, rank=0, card_class="extra-deal") for d in bundles)
                    if bundles else '<p class="meta">Brak par ofert w jednym sklepie UE w tym przebiegu.</p>')
    near_html = ("\n".join(_deal_html(d, rank=0, card_class="extra-deal") for d in near_miss)
                 if near_miss else '<p class="meta">Brak ofert blisko progu w tym przebiegu.</p>')
    demo_bar = '<div class="demo"><b>Tryb demo (offline):</b> przykładowe oferty do podglądu układu strony.</div>' if demo else ""

    page = f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Perełki — Kokpit Resellera: okazje do odsprzedaży na Vinted</title>
<meta name="description" content="Kokpit Resellera Perełki: okazje z polskich i europejskich sklepów wyceniane według nowych rzeczy na Vinted PL (P25) z kalkulatorem paczek i kodów rabatowych.">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="wrap">
<a class="brand" href="#top">Perełki <span>— Kokpit Resellera</span></a>
<nav>
<a href="#oferty">Kokpit ofert</a>
<a href="#sklepy">Sklepy</a>
<a href="#jak-to-dziala">Jak to działa</a>
<a href="#o-nas">O nas</a>
<a href="#kontakt">Kontakt</a>
</nav>
{_telegram_header()}
</div></header>
<div class="wrap" id="top">
<section class="intro">
<h1>Kokpit resellera: kup taniej, sprzedaj szybciej na Vinted</h1>
<p>Co godzinę sprawdzamy wyprzedaże w {n_shops} sklepach w Polsce i Europie. Porównujemy ceny wyłącznie do <b>nowych rzeczy na Vinted (dolny próg szybkiej sprzedaży P25)</b>, oceniamy rozmiary i ryzyko zwrotu oraz składamy paczki po 2 sztuki ze sklepów UE. Stan na {html.escape(when)} (czas polski).</p>
</section>
{demo_bar}
<section class="stats" aria-label="Statystyki">
<div class="stat"><b>{n_shops}</b><span>sklepów na liście<br>({n_cloud} źródeł chmura + {n_local} lokalnie)</span></div>
<div class="stat"><b>{n_deals}</b><span>okazji 1 szt.<br>zweryfikowane Vinted: {n_verified}</span></div>
<div class="stat"><b>{len(bundles)} / {len(near_miss)}</b><span>paczki UE / prawie okazje<br>gotowe pod kod -10%</span></div>
<div class="stat"><b>+{best_profit:.0f} zł</b><span>najlepszy zysk<br>cennik Vinted 24/7: {pb_count} modeli</span></div>
</section>

<section class="cockpit-bar" aria-label="Kalkulator koszyka">
  <strong>Kalkulator koszyka na żywo:</strong>
  <label>Sztuk w paczce:
    <select id="calc-qty">
      <option value="1" selected>1 sztuka (pełna wysyłka)</option>
      <option value="2">2 sztuki (wysyłka / 2)</option>
      <option value="3">3 sztuki (wysyłka / 3)</option>
    </select>
  </label>
  <label>Kod rabatowy:
    <select id="calc-code">
      <option value="0" selected>brak (0%)</option>
      <option value="10">newsletter -10%</option>
      <option value="15">aplikacja / promo -15%</option>
      <option value="20">extra kod -20%</option>
    </select>
  </label>
  <label><input id="calc-freeship" type="checkbox"> darmowa wysyłka</label>
</section>

<section class="tracker-bar" aria-label="Pamięć Twoich Flipów">
  <span>Aktywne zakupy: <b id="tr-active">0</b></span>
  <span>Zamrożony kapitał: <b id="tr-frozen">0 zł</b></span>
  <span>Zrealizowany zysk: <b id="tr-profit">0 zł</b></span>
  <span>Ukryte: <b id="tr-hidden">0</b></span>
  <button type="button" id="tr-unhide">Pokaż ukryte</button>
  <button type="button" id="tr-export">Eksportuj flipy (JSON)</button>
</section>

<h2>Wyróżnione oferty</h2>
<p class="section-note">Top 3 wg zysku po kosztach. To nie są reklamy, tylko oferty, które przeszły filtry skanera.</p>
<div class="featured">{featured_html}</div>

<h2 id="oferty">Kokpit ofert</h2>
<div class="tabs" role="tablist">
  <button type="button" class="tab active" data-tab="main">Okazje 1 szt. ({n_deals})</button>
  <button type="button" class="tab" data-tab="bundles">Paczki UE 2 szt. ({len(bundles)})</button>
  <button type="button" class="tab" data-tab="near">Prawie okazje / kod -10% ({len(near_miss)})</button>
</div>

<div id="tab-main" class="tab-panel active">
  <div class="filters">
  <label>Szukaj: <input id="f-search" type="search" placeholder="np. Air Force 1, bluza, Nike" style="width:210px"></label>
  <label>Marka: <select id="f-brand"><option value="">wszystkie</option></select></label>
  <label>Kategoria: <select id="f-cat"><option value="">wszystkie</option><option value="apparel">odzież</option><option value="footwear">buty</option></select></label>
  <label>Min. zysk (zł): <input id="f-profit" type="number" value="0" min="0" style="width:76px"></label>
  <label><input id="f-verified" type="checkbox"> tylko zweryfikowane Vinted</label>
  <label><input id="f-goodsizes" type="checkbox"> tylko dobre rozmiary (2+)</label>
  <label><input id="f-plonly" type="checkbox"> tylko Polska (tani zwrot)</label>
  <label>Sortuj: <select id="f-sort"><option value="profit">zysk: malejąco</option><option value="discount">zniżka: malejąco</option><option value="price">cena: rosnąco</option><option value="new">najnowsze</option></select></label>
  </div>
  <p class="count" id="f-count">Pokazano {n_deals} z {n_deals} ofert.</p>
  <div id="deals-list">{deals_html}</div>
</div>

<div id="tab-bundles" class="tab-panel">
  <p class="section-note" style="margin-top:12px">Oferty ze sklepów z drogą wysyłką UE, gdzie w tym samym sklepie są min. 2 opłacalne rzeczy. Przy zakupie 2 sztuk wysyłka dzieli się na pół.</p>
  <div id="bundles-list">{bundles_html}</div>
</div>

<div id="tab-near" class="tab-panel">
  <p class="section-note" style="margin-top:12px">Oferty blisko progu (zysk 25-49 zł) oraz droższe hity z Watchlisty. Włącz powyżej w Kalkulatorze kod -10% albo 2 sztuki, żeby sprawdzić realny zarobek.</p>
  <div id="near-list">{near_html}</div>
</div>

<h2 id="jak-to-dziala">Jak działa Darmowy Tandem (0 zł)</h2>
<div class="steps">
<div class="step"><b>1. Cennik Vinted Nowe (P25)</b><p>Lokalny skan pobiera z Vinted PL wyłącznie oferty nowe (z metką i bez metki), liczy dolny próg szybkiej sprzedaży (P25) i zapisuje cennik 24/7 (aktualizacja: {html.escape(pb_when)}).</p></div>
<div class="step"><b>2. Skan 80+ sklepów co godzinę</b><p>Chmura skanuje sklepy PL i UE przez całą dobę, korzystając z cennika Vinted nawet przy wyłączonym komputerze, a dla sklepów HTML dociąga rozmiary i kod producenta (SKU).</p></div>
<div class="step"><b>3. Filtry Anty-Wtopa</b><p>Oznaczamy świeże spadki cen (FRESH DROP), pojedyncze ryzykowne rozmiary, koszt zwrotu do kraju sklepu oraz paczki 2-sztukowe w drogich sklepach UE.</p></div>
</div>

<h2 id="sklepy">Sklepy ({n_shops})</h2>
<input class="shops-search" id="f-shops" type="search" placeholder="Szukaj sklepu po nazwie albo domenie...">
<div class="shops" id="shops-list">
{_shops_html(shops)}
</div>

<h2 id="o-nas">O nas</h2>
<div class="textblock">
<p>Perełki to darmowy skaner przecen markowych ubrań i butów pod odsprzedaż na Vinted. Działa bez płatnych serwerów i proxy, łącząc lokalną weryfikację Vinted z całodobowym skanem w chmurze.</p>
</div>

<h2 id="kontakt">Kontakt</h2>
<p class="contact">Pytania o oferty i współpracę: {_contact_html()}<br>
{_telegram_contact()}</p>

<footer><div class="wrap">
<nav>
<a href="#oferty">Kokpit ofert</a>
<a href="#jak-to-dziala">Jak to działa</a>
<a href="#sklepy">Sklepy</a>
<a href="#o-nas">O nas</a>
<a href="#kontakt">Kontakt</a>
</nav>
<p><b>Ujawnienie afiliacyjne.</b> Linki „Kup w sklepie” prowadzą bezpośrednio do sklepów. Na razie (stan na {html.escape(when)}) afiliacja jest wyłączona.</p>
<p>Perełki — Kokpit Resellera. Ostatnia aktualizacja strony: {html.escape(when)} (czas polski).</p>
</div></footer>
</div>
<script>
const STORAGE_KEY = 'perelki_flips_v1';
let state = {{bought:{{}}, sold:{{}}, hidden:{{}}}};
try {{ const raw = localStorage.getItem(STORAGE_KEY); if (raw) state = Object.assign(state, JSON.parse(raw)); }} catch (e) {{}}
function saveState() {{ try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }} catch (e) {{}} updateTracker(); }}

function updateTracker() {{
  let active = 0, frozen = 0, profit = 0;
  Object.entries(state.bought).forEach(([k, cost]) => {{
    if (state.sold[k] != null) {{
      profit += (state.sold[k] - cost);
    }} else {{
      active++; frozen += cost;
    }}
  }});
  document.getElementById('tr-active').textContent = active;
  document.getElementById('tr-frozen').textContent = Math.round(frozen) + ' zł';
  document.getElementById('tr-profit').textContent = (profit >= 0 ? '+' : '') + Math.round(profit) + ' zł';
  document.getElementById('tr-hidden').textContent = Object.keys(state.hidden).length;
  document.querySelectorAll('.deal, .extra-deal').forEach(el => {{
    const k = el.dataset.key;
    el.classList.toggle('is-bought', !!state.bought[k] && state.sold[k] == null);
    el.classList.toggle('is-sold', state.sold[k] != null);
    if (el.classList.contains('extra-deal')) el.style.display = state.hidden[k] ? 'none' : '';
  }});
}}

function recalcAll() {{
  const qty = Math.max(1, +document.getElementById('calc-qty').value || 1);
  const code = (+document.getElementById('calc-code').value || 0) / 100;
  const freeShip = document.getElementById('calc-freeship').checked;
  document.querySelectorAll('.deal, .extra-deal').forEach(el => {{
    const basePrice = +el.dataset.price || 0;
    const baseShip = +el.dataset.ship || 0;
    const ref = +el.dataset.ref || 0;
    const effPrice = basePrice * (1 - code);
    const effShip = freeShip ? 0 : (baseShip / qty);
    const cost = effPrice + effShip;
    const costNode = el.querySelector('.js-cost');
    if (costNode) costNode.textContent = Math.round(cost);
    if (ref > 0) {{
      const prof = ref * 0.9 - cost;
      const mult = cost > 0 ? ref / cost : 0;
      el.dataset.effProfit = Math.round(prof);
      const pNode = el.querySelector('.js-profit');
      if (pNode) {{
        pNode.textContent = (prof >= 0 ? '+' : '') + Math.round(prof) + ' zł';
        pNode.classList.toggle('neg', prof < 0);
      }}
      const mNode = el.querySelector('.js-mult');
      if (mNode) mNode.textContent = '(x' + mult.toFixed(2) + ')';
    }}
  }});
  apply();
}}

const deals = [...document.querySelectorAll('#deals-list .deal')];
const brands = [...new Set(deals.map(d => d.dataset.brand))].filter(Boolean).sort();
const sel = document.getElementById('f-brand');
brands.forEach(b => {{ const o = document.createElement('option'); o.value = b; o.textContent = b; sel.appendChild(o); }});
const list = document.getElementById('deals-list');
const count = document.getElementById('f-count');

function apply() {{
  const q = (document.getElementById('f-search').value || '').toLowerCase();
  const b = sel.value, c = document.getElementById('f-cat').value;
  const p = +document.getElementById('f-profit').value || 0;
  const v = document.getElementById('f-verified').checked;
  const gs = document.getElementById('f-goodsizes').checked;
  const pl = document.getElementById('f-plonly').checked;
  const sort = document.getElementById('f-sort').value;
  let shown = 0;
  const visible = deals.filter(d => {{
    if (state.hidden[d.dataset.key]) {{ d.style.display = 'none'; return false; }}
    const prof = d.dataset.effProfit !== undefined ? +d.dataset.effProfit : +d.dataset.profit;
    const ok = (!b || d.dataset.brand === b)
      && (!c || d.dataset.cat === c)
      && (!p || prof >= p)
      && (!v || d.dataset.verified === '1')
      && (!gs || d.dataset.sizeStatus === 'good')
      && (!pl || d.dataset.pl === '1')
      && (!q || d.dataset.title.includes(q));
    d.style.display = ok ? '' : 'none';
    if (ok) shown++;
    return ok;
  }});
  visible.sort((a, b2) => {{
    const pa = a.dataset.effProfit !== undefined ? +a.dataset.effProfit : +a.dataset.profit;
    const pb = b2.dataset.effProfit !== undefined ? +b2.dataset.effProfit : +b2.dataset.profit;
    if (sort === 'discount') return (+b2.dataset.discount) - (+a.dataset.discount);
    if (sort === 'price') return (+a.dataset.price) - (+b2.dataset.price);
    if (sort === 'new') return (b2.dataset.seen || '').localeCompare(a.dataset.seen || '');
    return (pb - pa) || ((+b2.dataset.discount) - (+a.dataset.discount));
  }});
  visible.forEach(d => list.appendChild(d));
  count.textContent = 'Pokazano ' + shown + ' z ' + deals.length + ' ofert.';
}}

document.querySelectorAll('#f-search,#f-profit,#f-verified,#f-goodsizes,#f-plonly').forEach(e => e.addEventListener('input', apply));
document.querySelectorAll('#f-brand,#f-cat,#f-sort').forEach(e => e.addEventListener('change', apply));
document.querySelectorAll('#calc-qty,#calc-code,#calc-freeship').forEach(e => e.addEventListener('change', recalcAll));

document.querySelectorAll('.tab').forEach(btn => btn.addEventListener('click', () => {{
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('tab-' + btn.dataset.tab).classList.add('active');
}}));

document.addEventListener('click', e => {{
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.key) return;
  const k = t.dataset.key;
  const card = t.closest('.deal, .extra-deal');
  if (t.classList.contains('js-buy')) {{
    const defCost = card ? Math.round((+card.dataset.price || 0) + (+card.dataset.ship || 0)) : 0;
    const val = prompt('Za ile kupiłeś łącznie z wysyłką (zł)?', String(defCost));
    if (val !== null && !isNaN(+val) && +val > 0) {{ state.bought[k] = +val; saveState(); }}
  }} else if (t.classList.contains('js-sell')) {{
    const val = prompt('Za ile sprzedałeś na Vinted (zł)?', '');
    if (val !== null && !isNaN(+val) && +val > 0) {{
      if (!state.bought[k] && card) state.bought[k] = Math.round((+card.dataset.price || 0) + (+card.dataset.ship || 0));
      state.sold[k] = +val; saveState();
    }}
  }} else if (t.classList.contains('js-hide')) {{
    state.hidden[k] = 1; saveState(); apply();
  }}
}});

document.getElementById('tr-unhide').addEventListener('click', () => {{ state.hidden = {{}}; saveState(); apply(); }});
document.getElementById('tr-export').addEventListener('click', () => {{
  const blob = new Blob([JSON.stringify(state, null, 2)], {{type:'application/json'}});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'perelki_flips.json'; a.click();
}});

const shopInput = document.getElementById('f-shops');
shopInput.addEventListener('input', () => {{
  const q = shopInput.value.toLowerCase();
  document.querySelectorAll('#shops-list .shop').forEach(s => {{
    s.style.display = (!q || s.dataset.name.includes(q)) ? '' : 'none';
  }});
}});
updateTracker();
apply();
</script>
</body>
</html>"""
    path = os.path.join(out_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(out_dir, "deals.json"), "w", encoding="utf-8") as f:
        json.dump(deals, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "cockpit.json"), "w", encoding="utf-8") as f:
        json.dump({"deals": deals, "bundles": bundles, "near_miss": near_miss,
                   "price_book": price_book, "generated_at": generated_at},
                  f, ensure_ascii=False, indent=2)
    return path

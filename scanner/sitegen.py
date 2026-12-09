"""Generator strony - jak prawdziwy serwis resale, nie AI slop.

Biale tlo, systemowa czcionka, czarny tekst, jeden akcent (ciemna zielen
tylko dla zysku i linkow). Bez gradientow, bez hero ze sloganem, bez emoji,
bez kart z cieniami. Gesta lista ofert jak na Vinted/OLX.

Linki afiliacyjne: JEDYNE miejsce podmiany to affiliate_url() ponizej
i flaga AFFILIATE_ENABLED. Na razie False - linki sa zwykle, bez
rel="sponsored". Po wlaczeniu afiliacji wystarczy ustawic True i dopisac
wlasciwa podmiane w affiliate_url(); wtedy linki dostana tez
rel="sponsored nofollow", a stopka juz zawiera ujawnienie afiliacyjne.
"""
from __future__ import annotations

import html
import json
import os
import re
from urllib.parse import urlparse

ACCENT = "#1a7a3a"  # ciemna zielen - tylko zysk i linki

# Afiliacja: na razie wylaczona. Wlaczyc dopiero po podpisaniu umow.
AFFILIATE_ENABLED = False

# Kontakt: prawdziwy adres ustaw w zmiennej srodowiskowej PERELKI_CONTACT_EMAIL
# (lokalnie albo jako GitHub Variable). Bez niej strona nie pokazuje
# zmyslonego adresu, tylko "adres wkrotce".
CONTACT_EMAIL = os.environ.get("PERELKI_CONTACT_EMAIL", "").strip()

# Sklepy wylaczone spoza tych walut (USA/UK/Azja) nie sa pokazywane na stronie:
# nie skanujemy ich celowo, wiec "chwilowo niedostepny" byloby nieprawda.
EU_CURRENCIES = {"PLN", "EUR", "DKK", "SEK", "NOK"}


def _contact_html() -> str:
    if CONTACT_EMAIL:
        e = html.escape(CONTACT_EMAIL)
        return f'<a href="mailto:{e}">{e}</a>'
    return "adres kontaktowy wkrótce"


# Link do grupy Telegram (zmienna PERELKI_TELEGRAM_URL w GitHub -> Variables).
# Bez linku strona tylko informuje, ze alerty ida na Telegram.
TELEGRAM_URL = os.environ.get("PERELKI_TELEGRAM_URL", "").strip()


def _telegram_header() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'<a class="telegram-soon" style="cursor:pointer;color:inherit" href="{html.escape(TELEGRAM_URL)}">Telegram</a>'
    return ""


def _telegram_contact() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'Telegram: <a href="{html.escape(TELEGRAM_URL)}">grupa z alertami</a>.'
    return "Telegram: alerty z tych ofert idą też do grupy na Telegramie."

CSS = """*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#111;background:#fff;line-height:1.45}
a{color:#1a7a3a}
.wrap{max-width:1020px;margin:0 auto;padding:0 16px}
.top{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;z-index:10}
.top .wrap{display:flex;align-items:center;gap:20px;padding:10px 16px;flex-wrap:wrap}
.brand{font-size:19px;font-weight:700;text-decoration:none;color:#111;white-space:nowrap}
.brand span{color:#1a7a3a}
nav{display:flex;gap:16px;flex-wrap:wrap;margin-left:auto}
nav a{color:#333;text-decoration:none;font-size:14px}
nav a:hover{text-decoration:underline}
.telegram-soon{color:#888;text-decoration:none;font-size:14px;cursor:not-allowed}
.intro{padding:20px 0 8px}
.intro h1{margin:0 0 6px;font-size:24px;line-height:1.25}
.intro p{margin:0;color:#444;font-size:15px;max-width:760px}
.demo{background:#f5f5f5;border:1px solid #ddd;padding:10px 12px;font-size:14px;margin:14px 0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:0;border:1px solid #ddd;margin:16px 0}
.stat{padding:12px 14px;border-right:1px solid #ddd}
.stat:last-child{border-right:0}
.stat b{display:block;font-size:22px;line-height:1.2}
.stat span{font-size:13px;color:#555}
h2{font-size:19px;margin:28px 0 8px;padding-top:8px}
h3{font-size:16px;margin:0 0 4px}
.section-note{color:#555;font-size:14px;margin:0 0 12px;max-width:760px}
.featured{display:grid;grid-template-columns:1fr;gap:0;border:1px solid #ddd}
.feat{display:flex;gap:16px;padding:16px;border-bottom:1px solid #e5e5e5}
.feat:last-child{border-bottom:0}
.feat .thumb img,.feat .noimg{width:140px;height:140px}
.feat h3{font-size:17px}
.rank{font-size:12px;color:#555;margin:0 0 4px}
.filters{padding:12px 0;border-top:1px solid #ddd;border-bottom:1px solid #ddd;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.filters select,.filters input{padding:7px 8px;border:1px solid #bbb;border-radius:4px;font:inherit;background:#fff}
.filters label{font-size:14px}
.count{font-size:14px;color:#555;margin:12px 0 0}
.deal{display:flex;gap:14px;padding:14px 4px;border-bottom:1px solid #e5e5e5}
.thumb{width:96px;min-width:96px}
.thumb img{width:96px;height:96px;object-fit:cover;display:block}
.noimg{display:block;width:96px;height:96px;background:#f0f0f0;color:#777;font-size:12px;text-align:center;line-height:96px}
.feat .noimg{line-height:140px}
.main{flex:1;min-width:0}
.main h2,.main h3{margin:0 0 4px;font-size:16px;padding:0}
.meta{margin:2px 0;color:#555;font-size:13px}
.sizes{margin:6px 0 0;font-size:13px}
.prices{width:210px;min-width:210px;text-align:right}
.price{font-size:17px;font-weight:700}
.price s{color:#777;font-weight:400;font-size:14px}
.disc{color:#b00020;font-weight:700}
.profit{color:#1a7a3a;font-weight:700}
.buy{display:inline-block;margin-top:8px;color:#1a7a3a;font-weight:600}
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
.textblock ul{margin:8px 0;padding-left:20px;max-width:760px}
.textblock li{margin:4px 0;font-size:15px}
footer nav{display:flex;gap:16px;flex-wrap:wrap;margin:0 0 10px}
footer nav a{color:#1a7a3a;text-decoration:none}
footer nav a:hover{text-decoration:underline}
.contact{font-size:15px}
footer{border-top:1px solid #ddd;padding:18px 0 28px;color:#555;font-size:13px;margin-top:32px}
footer p{margin:6px 0;max-width:760px}
@media(max-width:760px){.stats{grid-template-columns:repeat(2,1fr)}.stat:nth-child(2){border-right:0}.steps{grid-template-columns:1fr}.step{border-right:0;border-bottom:1px solid #ddd}.step:last-child{border-bottom:0}.shops{grid-template-columns:repeat(2,1fr)}.shop:nth-child(3n){border-right:1px solid #e5e5e5}.shop:nth-child(2n){border-right:0}}
@media(max-width:640px){.deal,.feat{flex-wrap:wrap}.prices{width:100%;text-align:left}.feat .thumb img,.feat .noimg{width:96px;height:96px}.feat .noimg{line-height:96px}.shops{grid-template-columns:1fr}.shop{border-right:0}nav{gap:12px}}
"""


def affiliate_url(url: str) -> str:
    """JEDYNE miejsce podmiany linku na afiliacyjny.

    Na razie (AFFILIATE_ENABLED=False) zwraca oryginal. Po podpisaniu
    umow afiliacyjnych: ustaw AFFILIATE_ENABLED=True i dopisz tu
    wlasciwa podmiane, np. return url + "?aff=perelki" albo link
    sieci afiliacyjnej. Nie zmieniaj linkow w szablonach.
    """
    if not AFFILIATE_ENABLED:
        return url
    return url


def affiliate_rel() -> str:
    """rel do linkow Kup. Bez afiliacji - pusty, po wlaczeniu - sponsored."""
    return ' rel="sponsored nofollow"' if AFFILIATE_ENABLED else ""


_TLD_COUNTRY = {
    "pl": "Polska", "de": "Niemcy", "nl": "Holandia", "fr": "Francja",
    "it": "Włochy", "uk": "Wielka Brytania", "se": "Szwecja",
    "dk": "Dania", "fi": "Finlandia", "es": "Hiszpania",
    "at": "Austria", "no": "Norwegia", "eu": "UE",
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
    """Zwraca (unikalne sklepy po domenie, liczba zrodel chmura, liczba zrodel lokalnie).

    Czyta prawdziwe config/stores.yaml i config/stores_local.yaml.
    Nic nie wymysla: jesli plikow nie ma, zwraca pusta liste.
    """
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
        entries = [s for s in (data.get("stores") or [])
                   if s.get("enabled") or str(s.get("currency", "")).upper() in EU_CURRENCIES]
        n_enabled = sum(1 for s in entries if s.get("enabled"))
        if is_local:
            n_local += n_enabled
        else:
            n_cloud += n_enabled
        for s in entries:
            url = (s.get("url") or "").split("?")[0]
            dom = urlparse(url).netloc.replace("www.", "")
            if not dom or "example" in dom:
                continue
            tld = dom.rsplit(".", 1)[-1].lower()
            country = _TLD_COUNTRY.get(tld, "UE")
            if tld == "uk" or dom.endswith(".co.uk"):
                country = "Wielka Brytania"
            if dom not in shops:
                shops[dom] = {
                    "name": _clean_name(s.get("name", "")),
                    "domain": dom,
                    "url": url,
                    "enabled": bool(s.get("enabled")),
                    "local": is_local,
                    "category": _shop_category(s.get("name", ""), s.get("connector", "")),
                    "country": country,
                }
            else:
                shops[dom]["enabled"] = shops[dom]["enabled"] or bool(s.get("enabled"))
    ordered = sorted(shops.values(), key=lambda x: x["name"].lower())
    return ordered, n_cloud, n_local


def _deal_rows(deals: list[dict]) -> str:
    rows = []
    for d in deals:
        img = (
            f'<img src="{html.escape(d.get("image") or "")}" alt="" loading="lazy">'
            if d.get("image")
            else '<span class="noimg">brak zdjęcia</span>'
        )
        vint = (
            f"Vinted: mediana {d['vinted_median_pln']:.0f} zł ({d['vinted_offers']} ofert)"
            if d.get("vinted_median_pln")
            else "Vinted: brak danych"
        )
        profit = (
            f'<span class="profit">+{d["profit_pln"]:.0f} zł</span>'
            if d.get("profit_pln")
            else '<span class="profit">—</span>'
        )
        orig = f'<s>{d["original_price_pln"]:.0f} zł</s>' if d.get("original_price_pln") else ""
        disc = f'<span class="disc">-{d["discount_pct"]:.0f}%</span>' if d.get("discount_pct") else ""
        sizes = ", ".join(d.get("sizes") or [])[:60]
        title = html.escape(d.get("title", ""))
        rows.append(f"""<article class="deal" data-brand="{html.escape(d.get('brand', ''))}" data-cat="{html.escape(d.get('category', ''))}" data-profit="{d.get('profit_pln') or 0}" data-discount="{d.get('discount_pct') or 0}" data-price="{d.get('price_pln') or 0}" data-title="{title.lower()}">
  <div class="thumb">{img}</div>
  <div class="main">
    <h3>{title}</h3>
    <p class="meta">{html.escape(d.get('brand', ''))} · {html.escape(d.get('store', ''))} · {html.escape(d.get('tier', ''))}{' · zweryfikowane' if d.get('verified') else ''}</p>
    <p class="meta">{html.escape(d.get('note', ''))}</p>
    <p class="sizes">Rozmiary: {html.escape(sizes) or '—'}</p>
  </div>
  <div class="prices">
    <div class="price">{d['price_pln']:.0f} zł {orig} {disc}</div>
    <div class="meta">Koszt całkowity: {d['total_cost_pln']:.0f} zł</div>
    <div class="meta">{vint}</div>
    <div class="meta">Zysk: {profit}</div>
    <a class="buy" href="{html.escape(affiliate_url(d.get('url', '')))}"{affiliate_rel()}>Kup w sklepie →</a>
  </div>
</article>""")
    return "\n".join(rows)


def render(deals: list[dict], out_dir: str, generated: str, demo: bool = False) -> str:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "style.css"), "w", encoding="utf-8") as f:
        f.write(CSS)

    shops, n_cloud, n_local = load_shops()
    n_active = sum(1 for s in shops if s["enabled"])
    discounts = [d["discount_pct"] for d in deals if d.get("discount_pct")]
    avg_disc = round(sum(discounts) / len(discounts)) if discounts else 0
    profits = [d["profit_pln"] for d in deals if d.get("profit_pln")]
    best_profit = max(profits) if profits else 0
    n_verified = sum(1 for d in deals if d.get("verified"))

    featured = sorted(
        deals, key=lambda d: (d.get("profit_pln") or 0, d.get("discount_pct") or 0), reverse=True
    )[:3]
    feat_rows = []
    for i, d in enumerate(featured, 1):
        img = (
            f'<img src="{html.escape(d.get("image") or "")}" alt="" loading="lazy">'
            if d.get("image")
            else '<span class="noimg">brak zdjęcia</span>'
        )
        vint = (
            f"Vinted: mediana {d['vinted_median_pln']:.0f} zł ({d['vinted_offers']} ofert)"
            if d.get("vinted_median_pln")
            else "Vinted: brak danych — sprawdź przed kupnem"
        )
        profit = (
            f'<span class="profit">+{d["profit_pln"]:.0f} zł</span>'
            if d.get("profit_pln")
            else '<span class="profit">—</span>'
        )
        orig = f'<s>{d["original_price_pln"]:.0f} zł</s>' if d.get("original_price_pln") else ""
        disc = f'<span class="disc">-{d["discount_pct"]:.0f}%</span>' if d.get("discount_pct") else ""
        sizes = ", ".join(d.get("sizes") or [])[:60]
        feat_rows.append(f"""<article class="feat">
  <div class="thumb">{img}</div>
  <div class="main">
    <p class="rank">#{i} · najlepsza okazja</p>
    <h3>{html.escape(d.get('title', ''))}</h3>
    <p class="meta">{html.escape(d.get('brand', ''))} · {html.escape(d.get('store', ''))} · {html.escape(d.get('tier', ''))}{' · zweryfikowane' if d.get('verified') else ''}</p>
    <p class="meta">{html.escape(d.get('note', ''))}</p>
    <p class="sizes">Rozmiary: {html.escape(sizes) or '—'}</p>
  </div>
  <div class="prices">
    <div class="price">{d['price_pln']:.0f} zł {orig} {disc}</div>
    <div class="meta">Koszt całkowity: {d['total_cost_pln']:.0f} zł</div>
    <div class="meta">{vint}</div>
    <div class="meta">Zysk: {profit}</div>
    <a class="buy" href="{html.escape(affiliate_url(d.get('url', '')))}"{affiliate_rel()}>Kup w sklepie →</a>
  </div>
</article>""")
    featured_html = "\n".join(feat_rows) if feat_rows else "<p>Brak wyróżnionych ofert.</p>"

    shop_rows = []
    for s in shops:
        if s["enabled"]:
            tag = '<span class="tag local">tylko lokalnie</span>' if s["local"] else '<span class="tag">na liście</span>'
        else:
            tag = '<span class="tag off">chwilowo niedostępny</span>'
        shop_rows.append(
            f'<article class="shop" data-name="{html.escape(s["name"].lower())} {html.escape(s["domain"].lower())}">'
            f'<h3><a href="{html.escape(s["url"])}">{html.escape(s["name"])}</a></h3>'
            f'<p>{html.escape(s["category"])} · {html.escape(s["country"])} · {html.escape(s["domain"])}</p>'
            f'{tag}</article>'
        )
    shops_html = "\n".join(shop_rows) if shop_rows else "<p>Lista sklepów jest pusta.</p>"
    off_names = [s["name"] for s in shops if not s["enabled"]]
    off_note = (
        f'<p class="section-note">Chwilowo wyłączone: {html.escape(", ".join(off_names))} — '
        "przy ostatnim teście ich strony odrzucały nasze zapytania (błąd 403). "
        "Wrócą na listę, gdy blokada zniknie.</p>"
        if off_names else ""
    )

    body = _deal_rows(deals) if deals else "<p>Brak ofert spełniających progi. Ostatni skan nie znalazł nic wartego wysłania.</p>"
    demo_note = (
        '<p class="demo"><b>DEMO — dane demonstracyjne.</b> Pokazane oferty to przykładowe '
        "dane, nie prawdziwe oferty. Prawdziwe oferty pojawią się po pierwszym "
        "przebiegu skanera.</p>"
        if demo else ""
    )
    page = f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Perełki — Radar Okazji: przeceny do resellu na Vinted</title>
<meta name="description" content="Perełki — Radar Okazji to skaner przecen markowych ubrań i butów do odsprzedaży na Vinted. Pokazujemy tylko oferty z zyskiem min. 50 zł po kosztach.">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="wrap">
<a class="brand" href="#top">Perełki <span>— Radar Okazji</span></a>
<nav>
<a href="#oferty">Oferty</a>
<a href="#sklepy">Sklepy</a>
<a href="#jak-to-dziala">Jak to działa</a>
<a href="#o-nas">O nas</a>
<a href="#dla-sklepow">Dla sklepów</a>
<a href="#kontakt">Kontakt</a>
</nav>
{_telegram_header()}
</div></header>
<div class="wrap" id="top">
<section class="intro">
<h1>Skaner przecen do resellu na Vinted</h1>
<p>Perełki — Radar Okazji to skaner przecen markowych ubrań i butów do odsprzedaży na Vinted. Sprawdzamy wyprzedaże w {n_active} sklepach w Polsce i Europie i pokazujemy tylko oferty z zyskiem min. 50 zł po kosztach. Bez zgadywania: cena ze sklepu, porównanie z innymi sklepami i mediana Vinted.</p>
</section>
{ demo_note }
<section class="stats" aria-label="Statystyki">
<div class="stat"><b>{n_active}</b><span>sklepów na liście<br>({n_cloud} źródeł chmura + {n_local} lokalnie)</span></div>
<div class="stat"><b>{len(deals)}</b><span>ofert na stronie<br>w tym zweryfikowanych: {n_verified}</span></div>
<div class="stat"><b>{avg_disc}%</b><span>średnia zniżka<br>na tej stronie</span></div>
<div class="stat"><b>+{best_profit:.0f} zł</b><span>najlepszy zysk<br>na tej stronie</span></div>
</section>

<h2>Wyróżnione oferty</h2>
<p class="section-note">Top 3 wg zysku po kosztach. To nie są reklamy — to oferty, które przeszły filtry skanera.</p>
<div class="featured">{featured_html}</div>

<h2 id="oferty">Wszystkie oferty</h2>
<div class="filters">
<label>Szukaj: <input id="f-search" type="search" placeholder="np. Air Force 1, bluza, Nike" style="width:220px"></label>
<label>Marka: <select id="f-brand"><option value="">wszystkie</option></select></label>
<label>Kategoria: <select id="f-cat"><option value="">wszystkie</option><option value="apparel">odzież</option><option value="footwear">buty</option></select></label>
<label>Min. zysk (zł): <input id="f-profit" type="number" value="50" min="0" style="width:80px"></label>
<label><input id="f-verified" type="checkbox"> tylko zweryfikowane Vinted</label>
<label>Sortuj: <select id="f-sort"><option value="profit">zysk: malejąco</option><option value="discount">zniżka: malejąco</option><option value="price">cena: rosnąco</option></select></label>
</div>
<p class="count" id="f-count">Pokazano {len(deals)} z {len(deals)} ofert.</p>
<main id="deals-list">{body}</main>

<h2 id="jak-to-dziala">Jak weryfikujemy oferty</h2>
<p class="section-note">Trzy kroki, bez marketingowego bełkotu. Jeśli któryś się nie zgadza, oferta nie trafia na listę jako zweryfikowana.</p>
<div class="steps">
<div class="step"><b>1. Cena w sklepie</b><p>Sprawdzamy aktualną cenę, starą cenę i dostępne rozmiary. Oferta bez rozmiaru albo z ceną liczoną od zawyżonej ceny „statt” nie przechodzi jako błąd cenowy.</p></div>
<div class="step"><b>2. Porównanie z innymi sklepami</b><p>Ten sam model szukamy w innych sklepach. Jeśli wszędzie kosztuje tyle samo, to nie jest okazja, tylko normalna cena.</p></div>
<div class="step"><b>3. Mediana Vinted i popyt</b><p>Lokalnie sprawdzamy realną medianę ofert na Vinted PL. Alert resale wychodzi tylko przy min. 3 ofertach na Vinted. 0–2 oferty to brak popytu — bez względu na cenę.</p></div>
</div>
<p class="section-note" style="margin-top:10px">W chmurze Vinted nie działa pewnie (blokady 403/429), więc chmura wysyła tylko możliwe błędy cenowe i mega okazje, oznaczone „sprawdź przed kupnem”. Zweryfikowane oferty z Vinted pochodzą z przebiegu lokalnego.</p>

<h2 id="sklepy">Sklepy, które skanujemy</h2>
<p class="section-note">Skanujemy {n_active} sklepów. Lista poniżej pochodzi z konfiguracji skanera, nie jest ręcznie dopisywana na stronie. Sklepy oznaczone „tylko lokalnie” działają tylko z polskiego IP.</p>
{off_note}
<input class="shops-search" id="f-shops" type="search" placeholder="Szukaj sklepu, np. 8a.pl, Asphaltgold">
<div class="shops" id="shops-list">{shops_html}</div>

<h2 id="o-nas">O nas</h2>
<div class="textblock">
<p>Perełki — Radar Okazji to niezależny projekt prowadzony przez jedną osobę. Nie jesteśmy sklepem ani porównywarką cen — prowadzimy automatyczny skaner, który codziennie sprawdza wyprzedaże w sklepach z markową odzieżą i butami i wybiera z nich to, co opłaca się kupić do odsprzedaży.</p>
<p>Strona jest dla resellerów na Vinted: osób, które kupują przecenione rzeczy i sprzedają je dalej. Pokazujemy tylko oferty, które same przeszły filtry ceny i popytu — nie promujemy sklepów ani produktów za pieniądze.</p>
<p>Nie obiecujemy, że każda oferta się sprzeda. Ceny i dostępność rozmiarów zmieniają się szybko, a zysk liczymy od mediany ofert na Vinted, nie od ceny, po której coś na pewno się sprzeda.</p>
</div>

<h2 id="dla-sklepow">Dla sklepów — współpraca</h2>
<div class="biz">
<p style="margin-top:0">Jeśli prowadzisz sklep z markową odzieżą lub butami i chcesz, żeby Twoje wyprzedaże trafiały do osób, które kupują do odsprzedaży, napisz do nas. Nie obiecujemy sprzedaży — obiecujemy, że Twoja oferta trafi do ludzi, którzy sprawdzają ceny i kupują szybko, gdy zniżka jest realna.</p>
<ul>
<li>Twoje produkty pojawiają się na liście tylko wtedy, gdy przechodzą filtry ceny i popytu — nie promujemy wszystkiego.</li>
<li>Ruch pochodzi od osób szukających okazji do resellu na Vinted, nie od przypadkowych kliknięć.</li>
<li>Współpraca może być oparta o linki afiliacyjne: link „Kup w sklepie” może prowadzić przez Twoją sieć afiliacyjną. Takie linki oznaczamy jako afiliacyjne.</li>
<li>Możesz też zgłosić sklep do listy skanowanych — sprawdzimy, czy jego strona da się skanować bez blokad. Wpisanie sklepu na listę nic nie kosztuje.</li>
</ul>
<p>Kontakt: {_contact_html()}.</p>
</div>

<h2 id="kontakt">Kontakt</h2>
<p class="contact">Pytania o oferty i współpracę: {_contact_html()}<br>
{_telegram_contact()}</p>

<h2 id="prywatnosc">Prywatność i afiliacja</h2>
<div class="textblock">
<p><b>Jakie dane zbieramy.</b> Praktycznie żadne. To statyczna strona: nie ma kont, formularzy ani newslettera, nie używamy ciasteczek ani narzędzi analitycznych. Jeśli napiszesz do nas maila, Twój adres wykorzystamy tylko do odpowiedzi.</p>
<p><b>Linki afiliacyjne.</b> Linki „Kup w sklepie” prowadzą bezpośrednio do sklepów. W przyszłości część z nich może być linkami afiliacyjnymi: jeśli kupisz przez taki link, możemy otrzymać prowizję od sklepu, bez dodatkowego kosztu dla Ciebie. Linki afiliacyjne będą oznaczone. Na razie afiliacja jest wyłączona.</p>
<p><b>Ceny i dostępność.</b> Ceny pochodzą z publicznych stron sklepów i katalogu Vinted PL i mogą się zmienić w każdej chwili. Zanim kupisz, sprawdź cenę i rozmiar w sklepie. Nie odpowiadamy za błędy w danych sklepów ani za to, czy dany produkt sprzeda się na Vinted i po jakiej cenie.</p>
<p><b>Znaki towarowe.</b> Nazwy marek i sklepów (m.in. Nike, adidas, Vinted) należą do ich właścicieli. Używamy ich tylko do opisania ofert i nie jesteśmy z tymi firmami powiązani.</p>
</div>
</div>
<footer><div class="wrap">
<nav>
<a href="#o-nas">O nas</a>
<a href="#jak-to-dziala">Jak to działa</a>
<a href="#dla-sklepow">Dla sklepów</a>
<a href="#kontakt">Kontakt</a>
<a href="#prywatnosc">Prywatność i afiliacja</a>
</nav>
<p><b>Ujawnienie afiliacyjne.</b> Linki „Kup w sklepie” prowadzą bezpośrednio do sklepów. W przyszłości część z nich może być linkami afiliacyjnymi: jeśli kupisz przez taki link, możemy otrzymać prowizję od sklepu, bez dodatkowego kosztu dla Ciebie. Linki afiliacyjne będą oznaczone. Na razie (stan na {html.escape(generated)}) afiliacja jest wyłączona.</p>
<p>Perełki — Radar Okazji. Ceny z publicznych stron sklepów i katalogu Vinted PL. Ceny i dostępność rozmiarów zmieniają się szybko — zanim kupisz, sprawdź je w sklepie. Ostatnia aktualizacja strony: {html.escape(generated)}.</p>
</div></footer>
<script>
const deals=[...document.querySelectorAll('#deals-list .deal')];
const brands=[...new Set(deals.map(d=>d.dataset.brand))].sort();
const sel=document.getElementById('f-brand'); brands.forEach(b=>{{const o=document.createElement('option');o.value=b;o.textContent=b;sel.appendChild(o);}});
const list=document.getElementById('deals-list');
const count=document.getElementById('f-count');
function apply(){{
const q=(document.getElementById('f-search').value||'').toLowerCase();
const b=sel.value,c=document.getElementById('f-cat').value,p=+document.getElementById('f-profit').value||0,v=document.getElementById('f-verified').checked;
const sort=document.getElementById('f-sort').value;
let shown=0;
const visible=deals.filter(d=>{{
const ok=(!b||d.dataset.brand===b)&&(!c||d.dataset.cat===c)&&(+d.dataset.profit>=p)&&(!v||d.textContent.includes('zweryfikowane'))&&(!q||d.dataset.title.includes(q));
d.style.display=ok?'':'none'; if(ok) shown++; return ok;
}});
visible.sort((a,b2)=>{{
if(sort==='discount') return (+b2.dataset.discount)-(+a.dataset.discount);
if(sort==='price') return (+a.dataset.price)-(+b2.dataset.price);
return (+b2.dataset.profit)-(+a.dataset.profit);
}});
visible.forEach(d=>list.appendChild(d));
count.textContent='Pokazano '+shown+' z '+deals.length+' ofert.';
}}
document.querySelectorAll('#f-search,#f-profit,#f-verified').forEach(e=>e.addEventListener('input',apply));
document.querySelectorAll('#f-brand,#f-cat,#f-sort').forEach(e=>e.addEventListener('change',apply));
const shopInput=document.getElementById('f-shops');
shopInput.addEventListener('input',()=>{{const q=shopInput.value.toLowerCase();document.querySelectorAll('#shops-list .shop').forEach(s=>{{s.style.display=(!q||s.dataset.name.includes(q))?'':'none';}});}});
apply();
</script>
</body>
</html>"""
    path = os.path.join(out_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(out_dir, "deals.json"), "w", encoding="utf-8") as f:
        json.dump(deals, f, ensure_ascii=False, indent=2)
    return path

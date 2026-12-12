"""Generator strony-kokpitu resellera (v4): lekki, szybki, 100% statyczny HTML+JS (0 zl).

Biale tlo, systemowa czcionka, jeden akcent (#1a7a3a).
Funkcje Kokpitu Resellera:
- 3 zakladki: Okazje (1 szt.), Paczki UE (2 szt. w jednym sklepie), Prawie okazje (pod kod -10% / hity).
- Wspolny pasek filtrow i sortowania dzialajacy we wszystkich 3 zakladkach + auto-wybor pierwszej niepustej zakladki.
- Interaktywny Kalkulator Koszyka (liczba sztuk 1/2/3, kod rabatowy -10%/-15%/-20%, darmowa wysylka, przycisk Resetuj)
  ze spojna matematyka dla 1 szt. oraz paczek 2+ szt.
- Odznaki ryzyka i plynnosci: FRESH DROP, plynnosc rozmiarow, ryzyko zwrotu (PL vs UE), prawdziwe SKU z kopiowaniem.
- Prywatna Pamiec Flipow (localStorage + eksport JSON): Kupilem / Sprzedane / Cofnij / Ukryj + szuflada Moje flipy.
"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from .core.matching import clean_size_token
from .core.vinted import extract_style_code

ACCENT = "#1a7a3a"
AFFILIATE_ENABLED = False
CONTACT_EMAIL = os.environ.get("PERELKI_CONTACT_EMAIL", "").strip()
REPO_ISSUES_URL = "https://github.com/bezsnu1/perelki/issues"
EU_CURRENCIES = {"PLN", "EUR", "DKK", "SEK", "CZK"}

FAVICON_DATA_URI = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='6' fill='%231a7a3a'/%3E"
    "%3Ctext x='16' y='22' font-family='Arial,sans-serif' font-size='18' font-weight='700' "
    "fill='%23fff' text-anchor='middle'%3EP%3C/text%3E%3C/svg%3E"
)

TIER_LABEL = {
    "VERIFIED": "zweryfikowane na Vinted (Nowe)",
    "PRICE_ERROR": "możliwy błąd cenowy",
    "MEGA_DEAL": "mega okazja",
    "MARKET": "okazja (mediana sklepów)",
    "CODE_DEAL": "strzał z aktywnym kodem",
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
    return f'<a href="{REPO_ISSUES_URL}" target="_blank" rel="noopener">zgłoś pytanie lub sklep na GitHubie</a>'


TELEGRAM_URL = os.environ.get("PERELKI_TELEGRAM_URL", "").strip()


def _telegram_header() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'<a class="tg" href="{html.escape(TELEGRAM_URL)}" target="_blank" rel="noopener">Telegram</a>'
    return ""


def _telegram_contact() -> str:
    if TELEGRAM_URL.startswith("https://t.me/"):
        return f'Telegram: <a href="{html.escape(TELEGRAM_URL)}" target="_blank" rel="noopener">grupa z alertami</a>.'
    return "Telegram: alerty o nowych okazjach trafiają automatycznie do grupy na Telegramie."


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


def _pl_offers(n: int) -> str:
    if n == 1:
        return "1 oferta"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return f"{n} oferty"
    return f"{n} ofert"


def _pl_feeds(n: int) -> str:
    if n == 1:
        return "1 dział"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return f"{n} działy"
    return f"{n} działów"


def _pl_return_risk(rr: str) -> str:
    return (rr or "").replace("srednie", "średnie")


def _format_sizes(raw_sizes: list) -> str:
    cleaned: list[str] = []
    for s in (raw_sizes or []):
        tok = clean_size_token(str(s))
        if tok and tok not in cleaned:
            cleaned.append(tok)
    if not cleaned:
        return ""
    if len(cleaned) > 14:
        return ", ".join(cleaned[:14]) + f" (+{len(cleaned) - 14} więcej)"
    return ", ".join(cleaned)


CSS = """*{box-sizing:border-box}
html{scroll-behavior:smooth}
[id]{scroll-margin-top:76px}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#111;background:#fff;line-height:1.45}
a{color:#1a7a3a}
.wrap{max-width:1060px;margin:0 auto;padding:0 16px}
.top{position:sticky;top:0;background:rgba(255,255,255,0.97);backdrop-filter:blur(6px);border-bottom:1px solid #ddd;z-index:20}
.top .wrap{display:flex;align-items:center;gap:20px;padding:11px 16px;flex-wrap:wrap}
.brand{font-size:19px;font-weight:700;text-decoration:none;color:#111;white-space:nowrap}
.brand span{color:#1a7a3a;font-weight:600}
nav{display:flex;gap:16px;flex-wrap:wrap;margin-left:auto}
nav a,.tg{color:#333;text-decoration:none;font-size:14px;font-weight:500}
nav a:hover,.tg:hover{color:#1a7a3a;text-decoration:underline}
.intro{padding:20px 0 8px}
.intro h1{margin:0 0 6px;font-size:24px;line-height:1.25}
.intro p{margin:0;color:#444;font-size:15px;max-width:820px}
.demo{background:#f5f5f5;border:1px solid #ddd;border-radius:6px;padding:10px 12px;font-size:14px;margin:14px 0}
.notice-bar{background:#f6faf7;border:1px solid #cce0d1;border-radius:6px;padding:10px 14px;font-size:13.5px;color:#234;margin:12px 0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:0;border:1px solid #ddd;border-radius:6px;overflow:hidden;margin:16px 0;background:#fff}
.stat{padding:12px 14px;border-right:1px solid #ddd}
.stat:last-child{border-right:0}
.stat b{display:block;font-size:22px;line-height:1.2;color:#111}
.stat.accent b{color:#1a7a3a}
.stat span{font-size:13px;color:#555}
.brain-bar{background:#f5f9f6;border:1px solid #cfe2d4;border-radius:6px;padding:9px 14px;margin:-4px 0 14px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;font-size:13px;color:#233}
.brain-bar b{color:#1a7a3a}
.tag.gold{border-color:#d4a017;color:#7a5800;background:#fffbeb;font-weight:600;margin-right:4px}
.badge.code-copy{cursor:pointer;font-weight:700;border-color:#1a7a3a;color:#1a7a3a;background:#eaf7ee}
.cockpit-bar{background:#f8faf8;border:1px solid #cce0d1;border-radius:6px;padding:11px 14px;margin:14px 0 10px;display:flex;gap:14px;flex-wrap:wrap;align-items:center;font-size:14px;transition:background .15s,border-color .15s}
.cockpit-bar.is-sim{background:#ecf7ef;border-color:#1a7a3a}
.cockpit-bar strong{color:#1a7a3a}
.cockpit-bar label{display:inline-flex;align-items:center;gap:6px}
.cockpit-bar select,.cockpit-bar button{padding:5px 9px;border:1px solid #bbb;border-radius:4px;background:#fff;font:inherit;font-size:13.5px;cursor:pointer}
.cockpit-bar button.reset-btn{border-color:#1a7a3a;color:#1a7a3a;font-weight:600;display:none}
.cockpit-bar.is-sim button.reset-btn{display:inline-block}
.sim-pill{font-size:12px;font-weight:600;color:#1a7a3a;background:#fff;border:1px solid #9cc8aa;padding:2px 8px;border-radius:99px;display:none}
.cockpit-bar.is-sim .sim-pill{display:inline-block}
.tracker-bar{background:#fafafa;border:1px solid #ddd;border-radius:6px;padding:10px 14px;margin:0 0 14px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;font-size:13px;color:#333}
.tracker-bar b{color:#111}
.tracker-actions{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.tracker-actions button{padding:4px 10px;border:1px solid #bbb;border-radius:4px;background:#fff;font:inherit;font-size:12px;cursor:pointer;color:#222}
.tracker-actions button:hover:not(:disabled){border-color:#1a7a3a;color:#1a7a3a}
.tracker-actions button:disabled{opacity:.45;cursor:default}
.flips-drawer{display:none;background:#fff;border:1px solid #ddd;border-radius:6px;padding:12px 14px;margin:-6px 0 16px;font-size:13px}
.flips-drawer.open{display:block}
.flips-drawer h3{margin:0 0 8px;font-size:14px}
.flip-row{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:7px 0;border-bottom:1px solid #eee;flex-wrap:wrap}
.flip-row:last-child{border-bottom:0}
.flip-row-actions{display:flex;gap:6px}
.featured-sec.is-empty{display:none}
.tabs{display:flex;gap:6px;border-bottom:2px solid #ddd;margin:14px 0 0;flex-wrap:wrap}
.tab{padding:9px 14px;border:1px solid #ddd;border-bottom:0;background:#f7f7f7;cursor:pointer;font:inherit;font-size:14px;font-weight:600;color:#333;border-radius:5px 5px 0 0}
.tab:hover{background:#f0f5f1}
.tab.active{background:#fff;color:#1a7a3a;border-color:#1a7a3a;border-width:2px 2px 0;margin-bottom:-2px;padding-bottom:11px}
.tab-panel{display:none}
.tab-panel.active{display:block}
h2{margin:26px 0 10px;font-size:19px}
.section-note{margin:0 0 10px;color:#555;font-size:14px}
.featured{border:1px solid #ddd;border-radius:6px;overflow:hidden}
.feat{display:flex;gap:16px;padding:14px;border-bottom:1px solid #e5e5e5}
.feat:last-child{border-bottom:0}
.feat .thumb{width:132px;min-width:132px}
.feat .thumb img,.feat .noimg{width:132px;height:132px}
.feat h3{font-size:17px}
.rank{font-size:12px;font-weight:600;color:#1a7a3a;margin:0 0 4px}
.quick-bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 6px;align-items:center}
.qchip{appearance:none;border:1px solid #d5dbe3;background:#fff;color:#1f2937;padding:6px 12px;border-radius:999px;font-size:13px;font-weight:600;cursor:pointer;transition:all .15s}
.qchip:hover{border-color:#111827;background:#f8fafc}
.qchip.active{background:#111827;color:#fff;border-color:#111827}
.filters{padding:12px 0;border-bottom:1px solid #ddd;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.filters select,.filters input[type="search"],.filters input[type="number"]{padding:6px 8px;border:1px solid #bbb;border-radius:4px;font:inherit;font-size:13.5px;background:#fff}
.filters label{font-size:13.5px;display:inline-flex;align-items:center;gap:5px;color:#222}
.filter-clear{padding:6px 10px;border:1px solid #bbb;border-radius:4px;background:#fff;font:inherit;font-size:13px;cursor:pointer;color:#333;display:none}
.filter-clear.visible{display:inline-block}
.filter-clear:hover{border-color:#1a7a3a;color:#1a7a3a}
.count-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:10px 0 2px}
.count{font-size:13.5px;color:#555;margin:0}
.empty-filter-msg{display:none;padding:18px 14px;background:#fafafa;border:1px dashed #ccc;border-radius:6px;margin:12px 0;font-size:14px;color:#444}
.deal,.extra-deal{display:flex;gap:14px;padding:14px 6px;border-bottom:1px solid #e5e5e5;transition:background .15s}
.deal.is-bought,.extra-deal.is-bought{background:#f3fbf5}
.deal.is-sold,.extra-deal.is-sold{background:#f7f7f7;opacity:0.82}
.thumb{width:100px;min-width:100px}
.thumb a{display:block;text-decoration:none}
.thumb img{width:100px;height:100px;object-fit:contain;background:#fafafa;border:1px solid #eee;border-radius:5px;padding:3px;display:block}
.noimg{display:flex;align-items:center;justify-content:center;width:100px;height:100px;background:#f4f4f4;border:1px solid #e5e5e5;border-radius:5px;color:#777;font-size:12px;text-align:center;padding:4px}
.main{flex:1;min-width:0}
.main h3{margin:0 0 4px;font-size:16px;padding:0;line-height:1.3;word-break:break-word}
.title-link{color:#111;text-decoration:none}
.title-link:hover{color:#1a7a3a;text-decoration:underline}
.meta{margin:2px 0;color:#555;font-size:13px}
.bundle-hint{color:#1a7a3a}
.tier{font-weight:600;color:#111}
.badges{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
.badge{display:inline-flex;align-items:center;font-size:11.5px;padding:2px 7px;border-radius:4px;border:1px solid #ccc;color:#333;background:#fff;line-height:1.35}
.badge.drop{border-color:#b00020;color:#b00020;font-weight:700;background:#fff5f5}
.badge.ok{border-color:#1a7a3a;color:#1a7a3a;background:#f2faf4}
.badge.warn{border-color:#b26a00;color:#8a5100;background:#fff9eb}
.badge.bad{border-color:#b00020;color:#b00020;background:#fff5f5}
.badge.muted{border-color:#c4c4c4;color:#555;background:#fafafa}
.badge.model{border-color:#9cc8aa;color:#155e2d;background:#f4fbf6;font-weight:600}
button.sku-copy{font-family:inherit;cursor:pointer}
button.sku-copy:hover{border-color:#1a7a3a;color:#1a7a3a;background:#f2faf4}
.sizes{margin:6px 0 0;font-size:13px;color:#222}
.sizes b{font-weight:600;color:#444}
.flip-note{margin:6px 0 0;font-size:12.5px;font-weight:600;color:#1a7a3a}
.actions{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.act-btn{padding:3px 9px;font-size:12px;border:1px solid #bbb;border-radius:4px;background:#fff;cursor:pointer;color:#222;font-family:inherit}
.act-btn:hover{border-color:#1a7a3a;color:#1a7a3a}
.act-btn.undo{border-color:#caa;color:#922}
.prices{width:265px;min-width:265px;text-align:right;display:flex;flex-direction:column;justify-content:center}
.price{font-size:18px;font-weight:700;color:#111}
.price s{color:#777;font-weight:400;font-size:14px;margin-left:3px}
.disc{color:#b00020;font-weight:700;font-size:15px;margin-left:3px}
.profit-line{margin:4px 0 2px;font-size:13.5px;color:#333}
.profit{color:#1a7a3a;font-weight:700;font-size:15px}
.profit.neg{color:#b00020}
.mult{color:#555;font-size:12.5px}
.cta-row{margin-top:8px;display:flex;flex-direction:column;align-items:flex-end;gap:5px}
.buy{display:inline-block;background:#1a7a3a;color:#fff;font-weight:600;font-size:13px;padding:6px 12px;border-radius:4px;text-decoration:none}
.buy:hover{background:#14612e;color:#fff}
.vinted{display:inline-block;font-size:12.5px;color:#1a7a3a;text-decoration:none}
.vinted:hover{text-decoration:underline}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:0;border:1px solid #ddd;border-radius:6px;overflow:hidden}
.step{padding:14px;border-right:1px solid #ddd}
.step:last-child{border-right:0}
.step b{display:block;font-size:15px;margin-bottom:4px}
.step p{margin:0;font-size:14px;color:#444}
.shops-toolbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
.shops-search{width:100%;max-width:340px;padding:7px 10px;border:1px solid #bbb;border-radius:4px;font:inherit;font-size:14px}
.shop-pills{display:flex;gap:6px;flex-wrap:wrap}
.shop-pill{padding:6px 11px;border:1px solid #ccc;border-radius:99px;background:#f7f7f7;font:inherit;font-size:13px;cursor:pointer;color:#333}
.shop-pill.active{background:#1a7a3a;border-color:#1a7a3a;color:#fff;font-weight:600}
.shops{display:grid;grid-template-columns:repeat(3,1fr);gap:0;border:1px solid #ddd;border-radius:6px;overflow:hidden}
.shop{padding:12px 14px;border-bottom:1px solid #e5e5e5;border-right:1px solid #e5e5e5}
.shop:nth-child(3n){border-right:0}
.shops.is-collapsed .shop.fold-extra{display:none}
.shop h3{margin:0 0 3px;font-size:15px}
.shop h3 a{color:#111;text-decoration:none}
.shop h3 a:hover{color:#1a7a3a;text-decoration:underline}
.shop p{margin:2px 0;font-size:13px;color:#555}
.shops-more-wrap{margin-top:10px}
.shops-more{padding:7px 14px;border:1px solid #bbb;border-radius:4px;background:#fff;font:inherit;font-size:13.5px;cursor:pointer;color:#222;font-weight:500}
.shops-more:hover{border-color:#1a7a3a;color:#1a7a3a}
.tag{display:inline-block;font-size:12px;border:1px solid #ccc;border-radius:3px;padding:1px 6px;margin-top:6px;color:#333;background:#fafafa}
.tag.local{border-color:#1a7a3a;color:#1a7a3a;background:#f2faf4}
.tag.off{border-color:#d6a0a8;color:#9e1c2e;background:#fff7f8}
.textblock p{margin:0 0 8px;max-width:760px;font-size:15px;color:#333}
footer nav{display:flex;gap:16px;flex-wrap:wrap;margin:0 0 10px}
footer nav a{color:#1a7a3a;text-decoration:none}
footer nav a:hover{text-decoration:underline}
.contact{font-size:15px;color:#333}
footer{border-top:1px solid #ddd;padding:18px 0 28px;color:#555;font-size:13px;margin-top:32px}
footer p{margin:6px 0;max-width:760px}
@media(max-width:760px){[id]{scroll-margin-top:106px}.stats{grid-template-columns:repeat(2,1fr)}.stat:nth-child(2){border-right:0}.stat:nth-child(1),.stat:nth-child(2){border-bottom:1px solid #ddd}.steps{grid-template-columns:1fr}.step{border-right:0;border-bottom:1px solid #ddd}.step:last-child{border-bottom:0}.shops{grid-template-columns:repeat(2,1fr)}.shop:nth-child(3n){border-right:1px solid #e5e5e5}.shop:nth-child(2n){border-right:0}.tracker-actions{margin-left:0;width:100%}}
@media(max-width:640px){.deal,.extra-deal,.feat{flex-wrap:wrap}.prices{width:100%;min-width:0;text-align:left}.cta-row{flex-direction:row;align-items:center;flex-wrap:wrap;gap:10px}.feat .thumb{width:96px;min-width:96px}.feat .thumb img,.feat .noimg{width:96px;height:96px}.shops{grid-template-columns:1fr}.shop{border-right:0!important}nav{gap:11px}.filters input[type="search"]{width:100%!important}}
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
    "ch": "Szwajcaria", "pt": "Portugalia", "cz": "Czechy", "sk": "Słowacja",
}

_CODE_COUNTRY = {
    "PL": "Polska", "DE": "Niemcy", "NL": "Holandia", "FR": "Francja",
    "IT": "Włochy", "SE": "Szwecja", "DK": "Dania", "FI": "Finlandia",
    "ES": "Hiszpania", "AT": "Austria", "NO": "Norwegia", "BE": "Belgia",
    "CH": "Szwajcaria", "PT": "Portugalia", "CZ": "Czechy", "SK": "Słowacja",
}
_NAME_CODE_RE = re.compile(r"\(([A-Z]{2})(?:/UE)?\)")


def _clean_name(full: str) -> str:
    name = (full or "").split(" — ")[0].split(" - ")[0].strip()
    name = re.sub(r"\s*\(.*\)\s*$", "", name).strip()
    return name or full or "Sklep"


def _shop_category(full: str) -> str:
    low = (full or "").lower()
    if any(w in low for w in ("outlet", "sale", "wyprzeda", "promocj", "przecena", "okazj")):
        return "Outlet / wyprzedaż"
    return "Sklep"


def _detect_country(full_name: str, dom: str, currency: str) -> str:
    tld = dom.rsplit(".", 1)[-1].lower()
    if tld == "uk" or dom.endswith(".co.uk"):
        return "Wielka Brytania"
    m = _NAME_CODE_RE.search(full_name or "")
    if m and m.group(1) in _CODE_COUNTRY:
        return _CODE_COUNTRY[m.group(1)]
    if tld in _TLD_COUNTRY and tld != "eu":
        return _TLD_COUNTRY[tld]
    if (currency or "").upper() == "PLN":
        return "Polska"
    return _TLD_COUNTRY.get(tld, "UE")


def _clean_off_reason(reason: str) -> str:
    r = (reason or "").strip()
    if not r:
        return "chwilowa przerwa"
    if "403" in r or "blokuje" in r.lower():
        return "blokada automatów (403)"
    return r.replace("(", "").replace(")", "")


def _load_default_brain(base: str) -> tuple[dict, dict]:
    p = os.path.join(base, "data", "scanner_brain.json")
    if not os.path.exists(p):
        return {}, {}
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return dict(data.get("summary") or {}), dict(data.get("stores") or {})
    except Exception:
        pass
    return {}, {}


def load_shops(store_scores: dict | None = None) -> tuple[list[dict], int, int]:
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if store_scores is None:
        _, store_scores = _load_default_brain(base)
    store_scores = store_scores or {}
    shops: dict[str, dict] = {}
    cloud_ids: set[str] = set()
    local_only_ids: set[str] = set()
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
        for s in stores:
            if s.get("enabled"):
                sid = str(s.get("id") or "")
                if is_local:
                    if sid not in cloud_ids:
                        local_only_ids.add(sid)
                else:
                    cloud_ids.add(sid)
        entries = [s for s in stores
                   if s.get("enabled") or (s.get("off_reason") and
                                           str(s.get("currency", "")).upper() in EU_CURRENCIES)]
        for s in entries:
            url = (s.get("url") or "").split("?")[0]
            dom = urlparse(url).netloc.replace("www.", "")
            if not dom or "example" in dom:
                continue
            sid = str(s.get("id") or "")
            st_brain = store_scores.get(sid) or {}
            is_gold = st_brain.get("tier") == "gold" or int(st_brain.get("deals_total") or 0) > 0
            is_healed = bool(st_brain.get("healed_url"))
            deals_cnt = int(st_brain.get("deals_total") or 0)
            y_score = float(st_brain.get("yield_score") or 0.0)
            country = _detect_country(s.get("name", ""), dom, str(s.get("currency", "")))
            enabled = bool(s.get("enabled"))
            if dom not in shops:
                shops[dom] = {
                    "name": _clean_name(s.get("name", "")),
                    "domain": dom,
                    "url": url,
                    "enabled": enabled,
                    "local": is_local,
                    "category": _shop_category(s.get("name", "")),
                    "country": country,
                    "off_reason": "" if enabled else str(s.get("off_reason", "")),
                    "feeds": 1 if enabled else 0,
                    "gold": is_gold and enabled,
                    "healed": is_healed and enabled,
                    "deals_total": deals_cnt,
                    "yield_score": y_score,
                }
            else:
                cur = shops[dom]
                if enabled:
                    cur["feeds"] = int(cur.get("feeds") or 0) + 1
                    if not cur["enabled"]:
                        cur.update(enabled=True, off_reason="", local=is_local, url=url)
                    if is_gold:
                        cur["gold"] = True
                    if is_healed:
                        cur["healed"] = True
                    cur["deals_total"] = int(cur.get("deals_total") or 0) + deals_cnt
                    cur["yield_score"] = max(float(cur.get("yield_score") or 0.0), y_score)
                if cur["country"] == "UE" and country != "UE":
                    cur["country"] = country
    ordered = sorted(shops.values(), key=lambda x: x["name"].lower())
    return ordered, len(cloud_ids), len(local_only_ids)


def _num(d: dict, key: str) -> float:
    try:
        return float(d.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _deal_badges(d: dict) -> str:
    esc = html.escape
    parts = []
    p_code = str(d.get("promo_code") or "").strip()
    if p_code:
        if p_code.upper().startswith("KOSZYK "):
            parts.append(f'<span class="badge ok">{esc(p_code)}</span>')
        else:
            parts.append(
                f'<button type="button" class="badge ok code-copy" data-code="{esc(p_code)}" '
                f'title="Kliknij, aby skopiować aktywny kod rabatowy">KOD: {esc(p_code)}</button>'
            )
    if d.get("fresh_drop"):
        prev = _num(d, "prev_price_pln")
        lbl = f"FRESH DROP (z {prev:.0f} zł)" if prev else "FRESH DROP"
        parts.append(f'<span class="badge drop">{esc(lbl)}</span>')
    if d.get("watchlist_match"):
        parts.append(f'<span class="badge model">{esc(str(d["watchlist_match"]))}</span>')
    elif d.get("rising_match"):
        parts.append(f'<span class="badge model">Trend Vinted: {esc(str(d["rising_match"]))}</span>')
    sz_st = d.get("size_status") or "unknown"
    sz_lbl, sz_cls = SIZE_LABEL.get(sz_st, SIZE_LABEL["unknown"])
    parts.append(f'<span class="badge {sz_cls}">{esc(sz_lbl)}</span>')
    rr = _pl_return_risk(d.get("return_risk") or "")
    if rr:
        r_cls = "ok" if "PL" in rr else ("warn" if "DE" in rr else "muted")
        parts.append(f'<span class="badge {r_cls}">Zwrot: {esc(rr)}</span>')
    src = d.get("vinted_source") or ""
    if src == "live_sku":
        parts.append('<span class="badge ok">Vinted po kodzie SKU</span>')
    elif src == "price_book":
        parts.append('<span class="badge muted">Cennik Vinted 24/7</span>')
    clean_sku = extract_style_code(
        str(d.get("sku") or ""),
        str(d.get("title") or ""),
        str(d.get("url") or ""),
    )
    if clean_sku:
        parts.append(
            f'<button type="button" class="badge muted sku-copy" data-sku="{esc(clean_sku)}" '
            f'title="Kliknij, aby skopiować kod producenta">SKU: {esc(clean_sku)}</button>'
        )
    return f'<div class="badges">{"".join(parts)}</div>' if parts else ""


def _card_context_note(d: dict, card_mode: str, single_cost: float, vref: float, mref: float) -> str:
    esc = html.escape
    m_stores = int(_num(d, "market_stores"))
    if not vref and mref and m_stores >= 2:
        return f'<div class="meta">Mediana ceny w {m_stores} innych sklepach: <b>{mref:.0f} zł</b></div>'
    if card_mode == "near":
        if single_cost > 250.0:
            return '<div class="meta">Droższy model powyżej limitu 250 zł · wysoki zysk kwotowy</div>'
        return '<div class="meta">Blisko progu +50 zł · sprawdź z kodem rabatowym lub w paczce</div>'
    if card_mode == "code":
        p_min = _num(d, "promo_min_cart_pln")
        base_p = _num(d, "price_pln")
        p_code = esc(str(d.get("promo_code") or "KOD"))
        if p_min > base_p + 0.01:
            return f'<div class="meta">Aktywny rabat <b>{p_code}</b> działa od {p_min:.0f} zł w koszyku (policzono dla 2 szt.)</div>'
        return f'<div class="meta">Aktywny kod <b>{p_code}</b> wykryty na karcie sklepu (cena bez kodu: {base_p:.0f} zł)</div>'
    if card_mode == "bundle":
        return '<div class="meta">W tym sklepie są min. 2 okazje · wysyłka rozkłada się na zamówienie</div>'
    return ""


def _deal_html(d: dict, rank: int = 0, card_class: str = "deal", card_mode: str = "main") -> str:
    esc = html.escape
    title = esc(d.get("title", ""))
    buy_url = esc(affiliate_url(d.get("url") or "#"))
    rel = affiliate_rel()
    if d.get("image"):
        img_inner = (
            f'<img src="{esc(d.get("image") or "")}" alt="{title}" loading="lazy" '
            f'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">'
            f'<span class="noimg" style="display:none">brak zdjęcia</span>'
        )
    else:
        img_inner = '<span class="noimg">brak zdjęcia</span>'
    img = f'<a href="{buy_url}" target="_blank" rel="noopener"{rel} tabindex="-1">{img_inner}</a>'

    base_price = _num(d, "price_pln")
    promo_price = _num(d, "promo_price_pln")
    promo_min_cart = _num(d, "promo_min_cart_pln")
    use_code_price = (card_mode == "code" and promo_price > 0 and promo_price < base_price)
    price = promo_price if use_code_price else base_price
    if use_code_price:
        orig_val = _num(d, "original_price_pln") or base_price
        orig = f'<s>{orig_val:.0f} zł</s>' if orig_val > price else ""
        p_disc = _num(d, "promo_discount_pct") or (round(100.0 * (1.0 - price / orig_val), 1) if orig_val > price else 0.0)
        disc = f'<span class="disc">-{p_disc:.0f}% z kodem</span>' if p_disc else ""
    else:
        orig = f'<s>{_num(d, "original_price_pln"):.0f} zł</s>' if d.get("original_price_pln") else ""
        disc = f'<span class="disc">-{_num(d, "discount_pct"):.0f}%</span>' if d.get("discount_pct") else ""
    omni = ""
    if d.get("omnibus_pln"):
        real = (f' (realnie -{_num(d, "real_discount_pct"):.0f}%)'
                if d.get("real_discount_pct") is not None else "")
        omni = f'<div class="meta">Najniższa cena z 30 dni: {_num(d, "omnibus_pln"):.0f} zł{real}</div>\n    '

    ship = _num(d, "shipping_pln")
    if use_code_price:
        min_qty = 2 if promo_min_cart > base_price + 0.01 else 1
        init_ship = round(ship / min_qty, 2) if ship else 0.0
        single_cost = round(price + init_ship, 2)
        init_cost = single_cost
    else:
        single_cost = _num(d, "total_cost_pln") or round(price + ship, 2)
        min_qty = 2 if card_mode == "bundle" else 1
        init_ship = round(ship / min_qty, 2) if ship else 0.0
        init_cost = round(price + init_ship, 2) if min_qty > 1 else single_cost

    vref = _num(d, "vinted_median_pln")
    mref = _num(d, "market_median_pln") if int(_num(d, "market_stores")) >= 2 else 0.0
    ref_for_js = vref if vref > 0 else mref

    if ref_for_js > 0:
        init_profit = round(ref_for_js * 0.90 - init_cost, 2)
        init_mult = round(ref_for_js / init_cost, 2) if init_cost > 0 else 0.0
    else:
        init_profit = _num(d, "profit_pln")
        init_mult = _num(d, "multiplier")

    if min_qty >= 2:
        ship_txt = f' (wysyłka <span class="js-ship">{init_ship:.0f}</span> zł/szt.)' if ship else ""
        cost = f'Koszt 1 szt. (<span class="js-qty-lbl">w paczce 2 szt.</span>): <b class="js-cost">{init_cost:.0f}</b> zł{ship_txt}'
    else:
        ship_txt = f' (w tym wysyłka <span class="js-ship">{ship:.0f}</span> zł)' if ship else ""
        cost = f'Koszt całkowity<span class="js-qty-lbl"></span>: <b class="js-cost">{init_cost:.0f}</b> zł{ship_txt}'

    if vref:
        n_off = int(_num(d, "vinted_offers"))
        vint = f"Vinted (Nowe P25): <b>{vref:.0f} zł</b> ({_pl_offers(n_off)})"
    else:
        vint = "Vinted: niesprawdzone · sprawdź przed kupnem"

    if ref_for_js > 0 or init_profit:
        p_sign = "+" if init_profit >= 0 else ""
        p_cls = "profit neg js-profit" if init_profit < 0 else "profit js-profit"
        profit = (
            f'<span class="{p_cls}">{p_sign}{init_profit:.0f} zł</span>'
            + (f' <span class="mult js-mult">(x{init_mult:.2f})</span>' if init_mult else "")
        )
    else:
        profit = '<span class="js-profit">sprawdź ręcznie</span>'

    bundle_hint = ""
    if min_qty == 1 and ship >= 25.0 and ref_for_js > 0:
        b2_cost = price + ship / 2.0
        b2_prof = round(ref_for_js * 0.90 - b2_cost, 2)
        if b2_prof >= init_profit + 10.0:
            bundle_hint = (
                f'<div class="meta bundle-hint js-bundle-hint">'
                f'W paczce 2 szt.: <b>+{b2_prof:.0f} zł/szt.</b> (wysyłka na pół)</div>'
            )

    sizes = _format_sizes(d.get("sizes") or [])
    store_clean = esc(_clean_name(d.get("store", "")))
    tier = TIER_LABEL.get(d.get("tier", ""), d.get("tier", ""))
    seen = f' · od {esc(pl_time(d["first_seen"]))}' if d.get("first_seen") else ""
    vlink = ""
    if d.get("vinted_url"):
        label = "Oferty na Vinted (Nowe)" if d.get("verified") else "Sprawdź na Vinted (Nowe)"
        vlink = f'<a class="vinted" href="{esc(d["vinted_url"])}" target="_blank" rel="noopener">{label} →</a>'

    deal_key = esc(f"{d.get('store_id','')}|{d.get('title','')}|{price:.0f}")
    badges = _deal_badges(d)
    actions = "" if rank else (
        f'<div class="flip-note js-flip-note" style="display:none"></div>'
        f'<div class="actions">'
        f'<button type="button" class="act-btn js-buy" data-key="{deal_key}">Kupiłem</button>'
        f'<button type="button" class="act-btn js-sell" data-key="{deal_key}">Sprzedane</button>'
        f'<button type="button" class="act-btn undo js-undo" data-key="{deal_key}" style="display:none">Cofnij</button>'
        f'<button type="button" class="act-btn js-hide" data-key="{deal_key}">Ukryj</button>'
        f'</div>'
    )
    if rank:
        cls = "feat"
        head = f'<p class="rank">#{rank} · najlepsza okazja</p>\n    '
        data = (f' data-price="{price:.2f}" data-ship="{ship:.2f}"'
                f' data-ref="{ref_for_js:.2f}" data-min-qty="{min_qty}"')
    else:
        cls, head = card_class, ""
        rr = d.get("return_risk") or ""
        is_pl = "1" if "PL" in rr else "0"
        is_drop = "1" if d.get("fresh_drop") else "0"
        clean_sku = extract_style_code(
            str(d.get("sku") or ""),
            str(d.get("title") or ""),
            str(d.get("url") or ""),
        )
        search_blob = f"{d.get('title', '')} {d.get('brand', '')} {d.get('store', '')} {clean_sku}".lower()
        data = (f' data-key="{deal_key}"'
                f' data-brand="{esc(d.get("brand", ""))}" data-cat="{esc(d.get("category", ""))}"'
                f' data-profit="{init_profit:.0f}" data-discount="{_num(d, "discount_pct"):.1f}"'
                f' data-price="{price:.2f}" data-ship="{ship:.2f}" data-ref="{ref_for_js:.2f}"'
                f' data-min-qty="{min_qty}"'
                f' data-verified="{1 if d.get("verified") else 0}"'
                f' data-drop="{is_drop}"'
                f' data-size-status="{esc(d.get("size_status") or "unknown")}"'
                f' data-pl="{is_pl}"'
                f' data-store="{store_clean}"'
                f' data-url="{buy_url}"'
                f' data-label="{title}"'
                f' data-seen="{esc(str(d.get("first_seen", "")))}" data-title="{esc(search_blob)}"')

    sizes_row = f'<div class="sizes"><b>Rozmiary:</b> {esc(sizes)}</div>' if sizes else ""
    note_row = "" if rank else _card_context_note(d, card_mode, single_cost, vref, mref)
    return (
        f'<article class="{cls}"{data}>\n'
        f'  <div class="thumb">{img}</div>\n'
        f'  <div class="main">\n'
        f'    {head}<h3><a class="title-link" href="{buy_url}" target="_blank" rel="noopener"{rel}>{title}</a></h3>\n'
        f'    <div class="meta"><span class="tier">{esc(tier)}</span> · {esc(d.get("brand", ""))} · {store_clean}{seen}</div>\n'
        f'    {badges}\n'
        f'    {omni}{sizes_row}\n'
        f'    {note_row}\n'
        f'    {actions}\n'
        f'  </div>\n'
        f'  <div class="prices">\n'
        f'    <div class="price">{price:.0f} zł {orig} {disc}</div>\n'
        f'    <div class="meta">{cost}</div>\n'
        f'    <div class="meta">{vint}</div>\n'
        f'    <div class="profit-line">Szacowany zysk: {profit}</div>\n'
        f'    {bundle_hint}\n'
        f'    <div class="cta-row"><a class="buy" href="{buy_url}" target="_blank" rel="noopener"{rel}>Kup w sklepie →</a>{vlink}</div>\n'
        f'  </div>\n'
        f'</article>'
    )


def _shops_html(shops: list[dict], fold_after: int = 18) -> str:
    esc = html.escape
    cards = []
    for idx, s in enumerate(shops):
        tags = []
        if not s["enabled"]:
            clean_reason = _clean_off_reason(s["off_reason"])
            tags.append(f'<span class="tag off" title="{esc(s["off_reason"])}">Chwilowo niedostępny · {esc(clean_reason)}</span>')
        else:
            if s.get("gold"):
                d_cnt = int(s.get("deals_total") or 0)
                g_lbl = f"★ Top źródło ({_pl_offers(d_cnt)})" if d_cnt > 0 else "★ Top źródło"
                tags.append(f'<span class="tag gold">{esc(g_lbl)}</span>')
            if s["local"]:
                tags.append('<span class="tag local">Lokalny skan (PL IP)</span>')
            else:
                tags.append('<span class="tag">Aktywny</span>')
            if s.get("healed"):
                tags.append('<span class="tag local">Auto-naprawiony URL</span>')
        feeds_n = int(s.get("feeds") or 0)
        feeds_txt = f" · {_pl_feeds(feeds_n)}" if feeds_n > 1 else ""
        is_pl = "1" if s["country"] == "Polska" else "0"
        is_gold = "1" if s.get("gold") else "0"
        fold_cls = " fold-extra" if idx >= fold_after else ""
        search_key = f'{s["name"]} {s["domain"]} {s["country"]} {s["category"]}'.lower()
        cards.append(
            f'<div class="shop{fold_cls}" data-pl="{is_pl}" data-gold="{is_gold}" data-enabled="{1 if s["enabled"] else 0}" '
            f'data-name="{esc(search_key)}">\n'
            f'  <h3><a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s["name"])}</a></h3>\n'
            f'  <p>{esc(s["category"])} · {esc(s["country"])}{esc(feeds_txt)}</p>\n'
            f'  {"".join(tags)}\n'
            f'</div>'
        )
    return "\n".join(cards)


def _effective_card_profit(d: dict, min_qty: int = 1) -> float:
    price = _num(d, "price_pln")
    ship = _num(d, "shipping_pln")
    cost = (price + ship / min_qty) if min_qty > 1 else (_num(d, "total_cost_pln") or (price + ship))
    vref = _num(d, "vinted_median_pln")
    mref = _num(d, "market_median_pln") if int(_num(d, "market_stores")) >= 2 else 0.0
    ref = vref if vref > 0 else mref
    if ref > 0:
        return round(ref * 0.90 - cost, 2)
    return _num(d, "profit_pln")


def render(deals: list[dict], out_dir: str, generated_at: str, demo: bool = False,
           bundles: list[dict] | None = None, near_miss: list[dict] | None = None,
           price_book: dict | None = None, brain_summary: dict | None = None,
           store_scores: dict | None = None, code_deals: list[dict] | None = None) -> str:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "style.css"), "w", encoding="utf-8") as f:
        f.write(CSS)
    code_deals = list(code_deals or [])
    bundles = list(bundles or [])
    near_miss = list(near_miss or [])
    price_book = dict(price_book or {})
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if brain_summary is None or store_scores is None:
        def_sum, def_scores = _load_default_brain(base_dir)
        if brain_summary is None:
            brain_summary = def_sum
        if store_scores is None:
            store_scores = def_scores
    brain_summary = dict(brain_summary or {})
    shops, n_cloud, n_local = load_shops(store_scores)
    n_shops = len(shops)
    n_active_shops = sum(1 for s in shops if s["enabled"])
    n_pl_shops = sum(1 for s in shops if s["country"] == "Polska")
    n_foreign_shops = n_shops - n_pl_shops
    n_gold_shops = sum(1 for s in shops if s.get("gold"))
    healed_cnt = int(brain_summary.get("healed_stores") or sum(1 for s in shops if s.get("healed")))
    rising_cnt = int(brain_summary.get("rising_models") or 0)
    aliases_cnt = int(brain_summary.get("learned_aliases") or 0)
    n_deals = len(deals)
    n_verified = sum(1 for d in deals if d.get("verified"))

    best_main = max((_effective_card_profit(d, 1) for d in deals), default=0.0)
    best_alt = max(
        [_num(d, "code_profit_pln") or _num(d, "profit_pln") for d in code_deals]
        + [_effective_card_profit(d, 2) for d in bundles]
        + [_effective_card_profit(d, 1) for d in near_miss],
        default=0.0,
    )
    if n_deals > 0:
        best_profit = best_main
        best_label = "najlepszy zysk"
    elif best_alt > 0:
        best_profit = best_alt
        best_label = "najlepszy zysk (paczki / prawie)"
    else:
        best_profit = 0.0
        best_label = "najlepszy zysk"

    when = pl_time(generated_at)
    pb_count = int(price_book.get("count") or 0)
    pb_when = pl_time(price_book.get("updated_at") or "") if price_book.get("updated_at") else "brak danych"

    def _feat_key(d: dict):
        prof = _num(d, "profit_pln")
        ver = 0 if d.get("verified") else 1
        has_prof = 0 if prof > 0 else 1
        bad_sz = 1 if d.get("size_status") == "bad" else 0
        return (ver, has_prof, bad_sz if ver == 1 else 0, -prof, -_num(d, "discount_pct"))
    featured_deals = sorted(deals, key=_feat_key)[:3]
    featured_empty_cls = "" if featured_deals else " is-empty"
    featured_html = ("\n".join(_deal_html(d, rank=i + 1, card_mode="main") for i, d in enumerate(featured_deals))
                     if featured_deals else "<p>Brak wyróżnionych ofert.</p>")

    deals_html = ("\n".join(_deal_html(d, rank=0, card_class="deal", card_mode="main") for d in deals)
                  if deals else '<p class="meta">Teraz nie ma ofert spełniających progi. Sprawdź zakładkę Paczki UE albo Prawie okazje.</p>')
    code_html = ("\n".join(_deal_html(d, rank=0, card_class="extra-deal", card_mode="code") for d in code_deals)
                 if code_deals else '<p class="meta">Brak aktywnych okazji z kodem ze sklepów w tym przebiegu.</p>')
    bundles_html = ("\n".join(_deal_html(d, rank=0, card_class="extra-deal", card_mode="bundle") for d in bundles)
                    if bundles else '<p class="meta">Brak par ofert w jednym sklepie UE w tym przebiegu.</p>')
    near_html = ("\n".join(_deal_html(d, rank=0, card_class="extra-deal", card_mode="near") for d in near_miss)
                 if near_miss else '<p class="meta">Brak ofert blisko progu w tym przebiegu.</p>')

    if n_deals > 0:
        init_tab = "main"
    elif code_deals:
        init_tab = "code"
    elif bundles:
        init_tab = "bundles"
    elif near_miss:
        init_tab = "near"
    else:
        init_tab = "main"

    def _tab_cls(name: str, base: str) -> str:
        return f"{base} active" if init_tab == name else base

    def _aria_sel(name: str) -> str:
        return "true" if init_tab == name else "false"

    empty_main_notice = ""
    if n_deals == 0 and (bundles or near_miss):
        empty_main_notice = (
            '<div class="notice-bar">'
            '<b>Brak pojedynczych okazji 1 szt. w tym przebiegu</b> (próg: min. +50 zł na czysto i mnożnik x1.50 bez kuponów). '
            'Otworzyliśmy poniżej gotowe <b>Paczki UE 2 szt.</b> oraz <b>Prawie okazje</b> pod kod rabatowy.'
            '</div>'
        )

    demo_bar = '<div class="demo"><b>Tryb demo (offline):</b> przykładowe oferty do podglądu układu strony.</div>' if demo else ""
    fold_btn = (
        f'<div class="shops-more-wrap"><button type="button" class="shops-more" id="shops-toggle">'
        f'Pokaż wszystkie sklepy ({n_shops})</button></div>'
        if n_shops > 18 else ""
    )

    page = f"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Perełki — Kokpit Resellera: okazje do odsprzedaży na Vinted</title>
<meta name="description" content="Kokpit Resellera Perełki: okazje z polskich i europejskich sklepów wyceniane według nowych rzeczy na Vinted PL (P25) z kalkulatorem paczek i kodów rabatowych.">
<link rel="icon" href="{FAVICON_DATA_URI}">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="wrap">
<a class="brand" href="#top">Perełki <span>· Kokpit Resellera</span></a>
<nav aria-label="Nawigacja główna">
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
<p>Co godzinę sprawdzamy wyprzedaże w {n_active_shops} aktywnych sklepach w Polsce i Europie ({_pl_feeds(n_cloud + n_local)} wyprzedaży). Porównujemy ceny wyłącznie do <b>nowych rzeczy na Vinted (dolny próg szybkiej sprzedaży P25)</b>, oceniamy rozmiary i ryzyko zwrotu oraz składamy paczki po 2 sztuki ze sklepów UE. Stan na {html.escape(when)} (czas polski).</p>
</section>
{demo_bar}
<section class="stats" aria-label="Statystyki">
<div class="stat"><b>{n_active_shops} / {n_shops}</b><span>aktywnych sklepów<br>({n_cloud} działów chmura + {n_local} lokalnie)</span></div>
<div class="stat"><b>{n_deals}</b><span>okazji 1 szt.<br>zweryfikowane Vinted: {n_verified}</span></div>
<div class="stat"><b>{len(code_deals)} / {len(bundles)} / {len(near_miss)}</b><span>strzał z kodem / paczki UE<br>/ prawie okazje</span></div>
<div class="stat accent"><b>+{best_profit:.0f} zł</b><span>{best_label}<br>cennik Vinted 24/7: {pb_count} modeli</span></div>
</section>
<section class="brain-bar" aria-label="Mózg skanera — uczenie i rozwój">
  <span><b>Mózg skanera (uczenie 24/7):</b> {_pl_feeds(n_cloud + n_local)} w {n_active_shops} sklepach</span>
  <span>★ Złote źródła: <b>{n_gold_shops}</b></span>
  <span>Auto-naprawione adresy: <b>{healed_cnt}</b></span>
  <span>Wyuczone modele i zapytania Vinted: <b>{rising_cnt + aliases_cnt}</b></span>
</section>

<section class="cockpit-bar" id="cockpit-calc" aria-label="Kalkulator koszyka">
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
  <span class="sim-pill">Symulacja aktywna</span>
  <button type="button" class="reset-btn" id="calc-reset">Resetuj</button>
</section>

<section class="tracker-bar" aria-label="Pamięć Twoich Flipów">
  <span>Aktywne zakupy: <b id="tr-active">0</b></span>
  <span>Zamrożony kapitał: <b id="tr-frozen">0 zł</b></span>
  <span>Zrealizowany zysk: <b id="tr-profit">+0 zł</b></span>
  <span>Ukryte: <b id="tr-hidden">0</b></span>
  <div class="tracker-actions">
    <button type="button" id="tr-drawer-btn">Moje flipy (0)</button>
    <button type="button" id="tr-unhide" disabled>Pokaż ukryte</button>
    <button type="button" id="tr-export">Eksportuj (JSON)</button>
    <button type="button" id="tr-import">Importuj (JSON)</button>
    <input type="file" id="tr-import-file" accept="application/json" style="display:none">
  </div>
</section>
<div class="flips-drawer" id="flips-drawer" aria-label="Lista zapisanych zakupów">
  <h3>Zapisane zakupy i sprzedaże (przeglądarka)</h3>
  <div id="flips-list"></div>
</div>

<section class="featured-sec{featured_empty_cls}" aria-label="Wyróżnione oferty">
<h2>Wyróżnione oferty</h2>
<p class="section-note">Top 3 wg zysku po kosztach. To nie są reklamy, tylko oferty, które przeszły filtry skanera.</p>
<div class="featured">{featured_html}</div>
</section>

<h2 id="oferty">Kokpit ofert</h2>
{empty_main_notice}
<div class="tabs" role="tablist" aria-label="Kategorie okazji">
  <button type="button" role="tab" id="tab-btn-main" aria-controls="tab-main" aria-selected="{_aria_sel('main')}" class="{_tab_cls('main', 'tab')}" data-tab="main">Okazje 1 szt. ({n_deals})</button>
  <button type="button" role="tab" id="tab-btn-code" aria-controls="tab-code" aria-selected="{_aria_sel('code')}" class="{_tab_cls('code', 'tab')}" data-tab="code">Strzał z kodem ({len(code_deals)})</button>
  <button type="button" role="tab" id="tab-btn-bundles" aria-controls="tab-bundles" aria-selected="{_aria_sel('bundles')}" class="{_tab_cls('bundles', 'tab')}" data-tab="bundles">Paczki UE 2 szt. ({len(bundles)})</button>
  <button type="button" role="tab" id="tab-btn-near" aria-controls="tab-near" aria-selected="{_aria_sel('near')}" class="{_tab_cls('near', 'tab')}" data-tab="near">Prawie okazje ({len(near_miss)})</button>
</div>

<div class="quick-bar" aria-label="Szybkie filtry jednym kliknięciem">
  <button type="button" class="qchip active" data-qfilter="all">Wszystkie ({n_deals})</button>
  <button type="button" class="qchip" data-qfilter="apparel">Odzież ({sum(1 for d in deals if d.get('category') == 'apparel')})</button>
  <button type="button" class="qchip" data-qfilter="footwear">Buty ({sum(1 for d in deals if d.get('category') == 'footwear')})</button>
  <button type="button" class="qchip" data-qfilter="pl">Tylko Polska ({sum(1 for d in deals if 'PL' in str(d.get('return_risk') or '') or '(PL)' in str(d.get('store') or ''))})</button>
  <button type="button" class="qchip" data-qfilter="verified">Zweryfikowane Vinted ({n_verified})</button>
</div>
<div class="filters" aria-label="Filtry ofert">
  <label>Szukaj: <input id="f-search" type="search" placeholder="np. Air Force 1, Samba, sklep, SKU" style="width:225px"></label>
  <label>Marka: <select id="f-brand"><option value="">wszystkie</option></select></label>
  <label>Kategoria: <select id="f-cat"><option value="">wszystkie</option><option value="apparel">odzież</option><option value="footwear">buty</option></select></label>
  <label>Min. zysk (zł): <input id="f-profit" type="number" value="0" min="0" style="width:74px"></label>
  <label><input id="f-verified" type="checkbox"> tylko zweryfikowane Vinted</label>
  <label><input id="f-goodsizes" type="checkbox"> tylko dobre rozmiary (2+)</label>
  <label><input id="f-plonly" type="checkbox"> tylko Polska (tani zwrot)</label>
  <label><input id="f-drop" type="checkbox"> tylko FRESH DROP</label>
  <label>Sortuj: <select id="f-sort"><option value="profit">zysk: malejąco</option><option value="discount">zniżka: malejąco</option><option value="price">cena: rosnąco</option><option value="new">najnowsze</option></select></label>
  <button type="button" class="filter-clear" id="f-clear">Wyczyść filtry</button>
</div>
<div class="count-row">
  <p class="count" id="f-count">Pokazano {n_deals} z {n_deals} ofert.</p>
</div>
<div class="empty-filter-msg" id="f-empty-msg">Żadna oferta w tej zakładce nie pasuje do ustawionych filtrów. Przełącz zakładkę powyżej lub kliknij „Wyczyść filtry”.</div>

<div id="tab-main" role="tabpanel" aria-labelledby="tab-btn-main" class="{_tab_cls('main', 'tab-panel')}">
  <div id="deals-list">{deals_html}</div>
</div>

<div id="tab-code" role="tabpanel" aria-labelledby="tab-btn-code" class="{_tab_cls('code', 'tab-panel')}">
  <p class="section-note" style="margin-top:10px">Automatyczny radar kodów: oferty, na których skaner wykrył na żywo aktywny kod rabatowy albo automatyczny rabat w koszyku (np. Nike PL, Sportano, JD Sports, ButySportowe) i po jego użyciu czysty zysk na Vinted przebija pełne +50 zł. Kliknij zielony przycisk z kodem, aby go skopiować.</p>
  <div id="code-list">{code_html}</div>
</div>

<div id="tab-bundles" role="tabpanel" aria-labelledby="tab-btn-bundles" class="{_tab_cls('bundles', 'tab-panel')}">
  <p class="section-note" style="margin-top:10px">Oferty ze sklepów z droższą wysyłką UE, gdzie w tym samym sklepie są min. 2 opłacalne rzeczy. Koszt i zysk uwzględniają już podział wysyłki na 2 sztuki.</p>
  <div id="bundles-list">{bundles_html}</div>
</div>

<div id="tab-near" role="tabpanel" aria-labelledby="tab-btn-near" class="{_tab_cls('near', 'tab-panel')}">
  <p class="section-note" style="margin-top:10px">Oferty blisko progu (+25 do +49 zł zysku na 1 szt.) oraz droższe hity z Watchlisty. Włącz powyżej w Kalkulatorze kod -10% albo 2 sztuki, aby przeliczyć realny zarobek.</p>
  <div id="near-list">{near_html}</div>
</div>

<h2 id="jak-to-dziala">Jak działa Darmowy Tandem (0 zł)</h2>
<div class="steps">
<div class="step"><b>1. Cennik Vinted Nowe (P25)</b><p>Lokalny skan pobiera z Vinted PL wyłącznie oferty nowe (z metką i bez metki), liczy dolny próg szybkiej sprzedaży (P25) i zapisuje cennik 24/7 (aktualizacja: {html.escape(pb_when)}).</p></div>
<div class="step"><b>2. Skan {n_cloud + n_local} działów co godzinę</b><p>Chmura skanuje {n_active_shops} sklepów PL i UE przez całą dobę, korzystając z cennika Vinted nawet przy wyłączonym komputerze, a dla sklepów HTML dociąga rozmiary i kod producenta (SKU).</p></div>
<div class="step"><b>3. Filtry Anty-Wtopa</b><p>Oznaczamy świeże spadki cen (FRESH DROP), pojedyncze ryzykowne rozmiary, koszt zwrotu do kraju sklepu oraz paczki 2-sztukowe w drogich sklepach UE.</p></div>
</div>

<h2 id="sklepy">Sklepy ({n_shops})</h2>
<div class="shops-toolbar">
  <input class="shops-search" id="f-shops" type="search" placeholder="Szukaj po nazwie, domenie lub kraju (np. Polska, Niemcy)...">
  <div class="shop-pills" role="group" aria-label="Filtr kraju sklepów">
    <button type="button" class="shop-pill active" data-shop-filter="all">Wszystkie ({n_shops})</button>
    <button type="button" class="shop-pill" data-shop-filter="pl">Polska ({n_pl_shops})</button>
    <button type="button" class="shop-pill" data-shop-filter="foreign">Zagraniczne ({n_foreign_shops})</button>
    <button type="button" class="shop-pill" data-shop-filter="gold">★ Top źródła ({n_gold_shops})</button>
  </div>
</div>
<div class="shops{' is-collapsed' if n_shops > 18 else ''}" id="shops-list">
{_shops_html(shops)}
</div>
{fold_btn}

<h2 id="o-nas">O nas</h2>
<div class="textblock">
<p>Perełki to darmowy skaner przecen markowych ubrań i butów pod odsprzedaż na Vinted. Działa bez płatnych serwerów i proxy, łącząc lokalną weryfikację Vinted z całodobowym skanem w chmurze.</p>
</div>

<h2 id="kontakt">Kontakt</h2>
<p class="contact">Pytania o oferty i współpracę: {_contact_html()}<br>
{_telegram_contact()}</p>

<footer><div class="wrap">
<nav aria-label="Nawigacja w stopce">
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
function boughtCost(v) {{ return typeof v === 'number' ? v : (+(v && v.cost) || 0); }}
function boughtMeta(k, v) {{
  if (v && typeof v === 'object') return v;
  const parts = String(k).split('|');
  return {{cost: +v || 0, store: parts[0] || '', title: parts[1] || k, url: ''}};
}}
function saveState() {{ try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); }} catch (e) {{}} updateTracker(); }}

function renderDrawer() {{
  const box = document.getElementById('flips-list');
  const keys = Object.keys(state.bought);
  document.getElementById('tr-drawer-btn').textContent = 'Moje flipy (' + keys.length + ')';
  if (!keys.length) {{
    box.innerHTML = '<p class="meta">Brak zapisanych zakupów. Kliknij „Kupiłem” przy dowolnej ofercie, aby śledzić zamrożony kapitał i zysk.</p>';
    return;
  }}
  box.innerHTML = '';
  keys.forEach(k => {{
    const m = boughtMeta(k, state.bought[k]);
    const soldVal = state.sold[k];
    const row = document.createElement('div');
    row.className = 'flip-row';
    const info = document.createElement('span');
    const titleTxt = (m.store ? m.store + ' · ' : '') + (m.title || k);
    if (soldVal != null) {{
      const net = Math.round(soldVal - m.cost);
      info.textContent = titleTxt + ' — kupione: ' + Math.round(m.cost) + ' zł, sprzedane: ' + Math.round(soldVal) + ' zł (' + (net >= 0 ? '+' : '') + net + ' zł)';
    }} else {{
      info.textContent = titleTxt + ' — kupione za ' + Math.round(m.cost) + ' zł (w trakcie sprzedaży)';
    }}
    const acts = document.createElement('div');
    acts.className = 'flip-row-actions';
    if (soldVal == null) {{
      const sb = document.createElement('button');
      sb.type = 'button'; sb.className = 'act-btn js-sell'; sb.dataset.key = k; sb.textContent = 'Oznacz sprzedane';
      acts.appendChild(sb);
    }}
    const del = document.createElement('button');
    del.type = 'button'; del.className = 'act-btn undo js-undo'; del.dataset.key = k; del.textContent = 'Usuń';
    acts.appendChild(del);
    row.appendChild(info); row.appendChild(acts);
    box.appendChild(row);
  }});
}}

function updateTracker() {{
  let active = 0, frozen = 0, profit = 0;
  Object.entries(state.bought).forEach(([k, entry]) => {{
    const cost = boughtCost(entry);
    if (state.sold[k] != null) {{
      profit += (state.sold[k] - cost);
    }} else {{
      active++; frozen += cost;
    }}
  }});
  const hiddenCount = Object.keys(state.hidden).length;
  document.getElementById('tr-active').textContent = active;
  document.getElementById('tr-frozen').textContent = Math.round(frozen) + ' zł';
  document.getElementById('tr-profit').textContent = (profit >= 0 ? '+' : '') + Math.round(profit) + ' zł';
  document.getElementById('tr-hidden').textContent = hiddenCount;
  document.getElementById('tr-unhide').disabled = hiddenCount === 0;
  document.querySelectorAll('.deal, .extra-deal').forEach(el => {{
    const k = el.dataset.key;
    const hasBought = state.bought[k] != null;
    const hasSold = state.sold[k] != null;
    el.classList.toggle('is-bought', hasBought && !hasSold);
    el.classList.toggle('is-sold', hasSold);
    const noteEl = el.querySelector('.js-flip-note');
    const undoEl = el.querySelector('.js-undo');
    if (noteEl) {{
      if (hasSold) {{
        const net = Math.round(state.sold[k] - boughtCost(state.bought[k]));
        noteEl.textContent = 'Sprzedane za ' + Math.round(state.sold[k]) + ' zł · Twój zysk: ' + (net >= 0 ? '+' : '') + net + ' zł';
        noteEl.style.display = '';
      }} else if (hasBought) {{
        noteEl.textContent = 'Kupione za ' + Math.round(boughtCost(state.bought[k])) + ' zł';
        noteEl.style.display = '';
      }} else {{
        noteEl.style.display = 'none';
      }}
    }}
    if (undoEl) undoEl.style.display = (hasBought || hasSold) ? '' : 'none';
  }});
  renderDrawer();
}}

const allCards = [...document.querySelectorAll('.deal, .extra-deal')];
const calcCards = [...document.querySelectorAll('.feat, .deal, .extra-deal')];
const brands = [...new Set(allCards.map(d => d.dataset.brand))].filter(Boolean).sort((a, b) => a.localeCompare(b, 'pl'));
const sel = document.getElementById('f-brand');
brands.forEach(b => {{ const o = document.createElement('option'); o.value = b; o.textContent = b; sel.appendChild(o); }});
const countNode = document.getElementById('f-count');
const emptyMsgNode = document.getElementById('f-empty-msg');
const clearBtn = document.getElementById('f-clear');

function activeListContainer() {{
  const panel = document.querySelector('.tab-panel.active');
  if (!panel) return document.getElementById('deals-list');
  return panel.querySelector('#deals-list, #code-list, #bundles-list, #near-list') || panel;
}}

function hasActiveFilters() {{
  return !!(document.getElementById('f-search').value
    || sel.value
    || document.getElementById('f-cat').value
    || (+document.getElementById('f-profit').value > 0)
    || document.getElementById('f-verified').checked
    || document.getElementById('f-goodsizes').checked
    || document.getElementById('f-plonly').checked
    || document.getElementById('f-drop').checked);
}}

function recalcAll() {{
  const qty = Math.max(1, +document.getElementById('calc-qty').value || 1);
  const codePct = +document.getElementById('calc-code').value || 0;
  const code = codePct / 100;
  const freeShip = document.getElementById('calc-freeship').checked;
  const isSim = qty > 1 || codePct > 0 || freeShip;
  document.getElementById('cockpit-calc').classList.toggle('is-sim', isSim);

  calcCards.forEach(el => {{
    const basePrice = +el.dataset.price || 0;
    const baseShip = +el.dataset.ship || 0;
    const ref = +el.dataset.ref || 0;
    const minQty = Math.max(1, +el.dataset.minQty || 1);
    const effQty = Math.max(minQty, qty);
    const effPrice = basePrice * (1 - code);
    const effShip = freeShip ? 0 : (baseShip / effQty);
    const cost = effPrice + effShip;
    el.dataset.effCost = Math.round(cost);
    const costNode = el.querySelector('.js-cost');
    if (costNode) costNode.textContent = Math.round(cost);
    const shipNode = el.querySelector('.js-ship');
    if (shipNode) shipNode.textContent = Math.round(effShip);
    const qtyLbl = el.querySelector('.js-qty-lbl');
    if (qtyLbl) {{
      if (minQty >= 2) qtyLbl.textContent = 'w paczce ' + effQty + ' szt.';
      else qtyLbl.textContent = effQty > 1 ? ' (1 szt. w paczce ' + effQty + ' szt.)' : '';
    }}
    const hintNode = el.querySelector('.js-bundle-hint');
    if (hintNode) hintNode.style.display = (effQty >= 2 || freeShip) ? 'none' : '';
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

function apply() {{
  const q = (document.getElementById('f-search').value || '').trim().toLowerCase();
  const b = sel.value, c = document.getElementById('f-cat').value;
  const p = +document.getElementById('f-profit').value || 0;
  const v = document.getElementById('f-verified').checked;
  const gs = document.getElementById('f-goodsizes').checked;
  const pl = document.getElementById('f-plonly').checked;
  const dr = document.getElementById('f-drop').checked;
  const sort = document.getElementById('f-sort').value;
  const filtersOn = hasActiveFilters();
  clearBtn.classList.toggle('visible', filtersOn);

  const list = activeListContainer();
  const cards = [...list.querySelectorAll('.deal, .extra-deal')];
  let shown = 0;
  const visible = cards.filter(d => {{
    if (state.hidden[d.dataset.key]) {{ d.style.display = 'none'; return false; }}
    const prof = d.dataset.effProfit !== undefined ? +d.dataset.effProfit : +d.dataset.profit;
    const ok = (!b || d.dataset.brand === b)
      && (!c || d.dataset.cat === c)
      && (!p || prof >= p)
      && (!v || d.dataset.verified === '1')
      && (!gs || d.dataset.sizeStatus === 'good')
      && (!pl || d.dataset.pl === '1')
      && (!dr || d.dataset.drop === '1')
      && (!q || (d.dataset.title || '').includes(q));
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
  countNode.textContent = cards.length ? ('Pokazano ' + shown + ' z ' + cards.length + ' ofert.') : '';
  emptyMsgNode.style.display = (cards.length > 0 && shown === 0) ? 'block' : 'none';
}}

document.querySelectorAll('#f-search,#f-profit,#f-verified,#f-goodsizes,#f-plonly,#f-drop').forEach(e => e.addEventListener('input', apply));
document.querySelectorAll('#f-brand,#f-cat,#f-sort').forEach(e => e.addEventListener('change', apply));
document.getElementById('f-clear').addEventListener('click', () => {{
  document.getElementById('f-search').value = '';
  sel.value = '';
  document.getElementById('f-cat').value = '';
  document.getElementById('f-profit').value = '0';
  document.getElementById('f-verified').checked = false;
  document.getElementById('f-goodsizes').checked = false;
  document.getElementById('f-plonly').checked = false;
  document.getElementById('f-drop').checked = false;
  apply();
}});

document.querySelectorAll('#calc-qty,#calc-code,#calc-freeship').forEach(e => e.addEventListener('change', recalcAll));
document.getElementById('calc-reset').addEventListener('click', () => {{
  document.getElementById('calc-qty').value = '1';
  document.getElementById('calc-code').value = '0';
  document.getElementById('calc-freeship').checked = false;
  recalcAll();
}});

function syncQuickChips() {{
  const cat = document.getElementById('f-cat').value;
  const pl = document.getElementById('f-plonly').checked;
  const ver = document.getElementById('f-verified').checked;
  document.querySelectorAll('.qchip').forEach(ch => {{
    const q = ch.dataset.qfilter;
    let on = false;
    if (q === 'all') on = (!cat && !pl && !ver);
    else if (q === 'apparel') on = (cat === 'apparel');
    else if (q === 'footwear') on = (cat === 'footwear');
    else if (q === 'pl') on = pl;
    else if (q === 'verified') on = ver;
    ch.classList.toggle('active', on);
  }});
}}
document.querySelectorAll('.qchip').forEach(ch => ch.addEventListener('click', () => {{
  const q = ch.dataset.qfilter;
  const fCat = document.getElementById('f-cat');
  const fPl = document.getElementById('f-plonly');
  const fVer = document.getElementById('f-verified');
  if (q === 'all') {{
    fCat.value = ''; fPl.checked = false; fVer.checked = false;
  }} else if (q === 'apparel' || q === 'footwear') {{
    fCat.value = (fCat.value === q) ? '' : q;
  }} else if (q === 'pl') {{
    fPl.checked = !fPl.checked;
  }} else if (q === 'verified') {{
    fVer.checked = !fVer.checked;
  }}
  syncQuickChips();
  apply();
}}));
['f-cat','f-plonly','f-verified','f-clear'].forEach(id => {{
  const el = document.getElementById(id);
  if (el) el.addEventListener(id === 'f-clear' ? 'click' : 'change', () => setTimeout(syncQuickChips, 0));
}});

document.querySelectorAll('.tab').forEach(btn => btn.addEventListener('click', () => {{
  document.querySelectorAll('.tab').forEach(t => {{
    t.classList.remove('active');
    t.setAttribute('aria-selected', 'false');
  }});
  document.querySelectorAll('.tab-panel').forEach(p => {{
    p.classList.remove('active');
    p.hidden = true;
  }});
  btn.classList.add('active');
  btn.setAttribute('aria-selected', 'true');
  const activePanel = document.getElementById('tab-' + btn.dataset.tab);
  activePanel.classList.add('active');
  activePanel.hidden = false;
  apply();
}}));
document.querySelectorAll('.tab-panel').forEach(p => {{ p.hidden = !p.classList.contains('active'); }});

document.getElementById('tr-drawer-btn').addEventListener('click', () => {{
  document.getElementById('flips-drawer').classList.toggle('open');
}});

document.addEventListener('click', e => {{
  const codeBtn = e.target && e.target.closest ? e.target.closest('.code-copy') : null;
  if (codeBtn && codeBtn.dataset.code) {{
    const c = codeBtn.dataset.code;
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(c).catch(() => {{}});
    codeBtn.textContent = 'Skopiowano: ' + c;
    setTimeout(() => {{ codeBtn.textContent = 'KOD: ' + c; }}, 1600);
    return;
  }}
  const skuBtn = e.target && e.target.closest ? e.target.closest('.sku-copy') : null;
  if (skuBtn && skuBtn.dataset.sku) {{
    const code = skuBtn.dataset.sku;
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(code).catch(() => {{}});
    skuBtn.textContent = 'Skopiowano: ' + code;
    setTimeout(() => {{ skuBtn.textContent = 'SKU: ' + code; }}, 1600);
    return;
  }}
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.key) return;
  const k = t.dataset.key;
  const card = t.closest('.deal, .extra-deal');
  if (t.classList.contains('js-buy')) {{
    const prev = state.bought[k] != null ? boughtCost(state.bought[k]) : null;
    const calcCost = card ? (+card.dataset.effCost || Math.round((+card.dataset.price || 0) + (+card.dataset.ship || 0))) : 0;
    const val = prompt('Za ile kupiłeś łącznie z wysyłką (zł)?', String(prev != null ? Math.round(prev) : calcCost));
    if (val !== null && !isNaN(+val) && +val > 0) {{
      state.bought[k] = {{
        cost: +val,
        title: card ? (card.dataset.label || '') : boughtMeta(k, state.bought[k]).title,
        store: card ? (card.dataset.store || '') : boughtMeta(k, state.bought[k]).store,
        url: card ? (card.dataset.url || '') : ''
      }};
      saveState();
    }}
  }} else if (t.classList.contains('js-sell')) {{
    const prevSold = state.sold[k] != null ? String(Math.round(state.sold[k])) : '';
    const val = prompt('Za ile sprzedałeś na czysto na Vinted (zł)?', prevSold);
    if (val !== null && !isNaN(+val) && +val > 0) {{
      if (state.bought[k] == null) {{
        const defC = card ? (+card.dataset.effCost || Math.round((+card.dataset.price || 0) + (+card.dataset.ship || 0))) : 0;
        state.bought[k] = {{
          cost: defC,
          title: card ? (card.dataset.label || '') : '',
          store: card ? (card.dataset.store || '') : '',
          url: card ? (card.dataset.url || '') : ''
        }};
      }}
      state.sold[k] = +val; saveState();
    }}
  }} else if (t.classList.contains('js-undo')) {{
    delete state.bought[k];
    delete state.sold[k];
    saveState();
  }} else if (t.classList.contains('js-hide')) {{
    state.hidden[k] = 1; saveState(); apply();
  }}
}});

document.getElementById('tr-unhide').addEventListener('click', () => {{ state.hidden = {{}}; saveState(); apply(); }});
document.getElementById('tr-export').addEventListener('click', () => {{
  const blob = new Blob([JSON.stringify(state, null, 2)], {{type:'application/json'}});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'perelki_flips.json'; a.click();
}});
document.getElementById('tr-import').addEventListener('click', () => document.getElementById('tr-import-file').click());
document.getElementById('tr-import-file').addEventListener('change', ev => {{
  const file = ev.target.files && ev.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {{
    try {{
      const parsed = JSON.parse(String(reader.result || '{{}}'));
      if (parsed && typeof parsed === 'object') {{
        state.bought = Object.assign({{}}, state.bought, parsed.bought || {{}});
        state.sold = Object.assign({{}}, state.sold, parsed.sold || {{}});
        state.hidden = Object.assign({{}}, state.hidden, parsed.hidden || {{}});
        saveState(); apply();
      }}
    }} catch (err) {{ alert('Nieprawidłowy plik JSON z historią flipów.'); }}
    ev.target.value = '';
  }};
  reader.readAsText(file);
}});

const shopInput = document.getElementById('f-shops');
const shopsList = document.getElementById('shops-list');
const shopsToggle = document.getElementById('shops-toggle');
let shopCountryFilter = 'all';
let shopsExpanded = false;

function filterShops() {{
  const q = (shopInput.value || '').trim().toLowerCase();
  const filtering = !!q || shopCountryFilter !== 'all';
  shopsList.classList.toggle('is-collapsed', !shopsExpanded && !filtering);
  if (shopsToggle) shopsToggle.parentElement.style.display = filtering ? 'none' : '';
  document.querySelectorAll('#shops-list .shop').forEach(s => {{
    const countryOk = shopCountryFilter === 'all'
      || (shopCountryFilter === 'pl' && s.dataset.pl === '1')
      || (shopCountryFilter === 'foreign' && s.dataset.pl === '0')
      || (shopCountryFilter === 'gold' && s.dataset.gold === '1');
    const textOk = !q || (s.dataset.name || '').includes(q);
    s.style.display = (countryOk && textOk) ? '' : 'none';
  }});
}}

shopInput.addEventListener('input', filterShops);
document.querySelectorAll('.shop-pill').forEach(pill => pill.addEventListener('click', () => {{
  document.querySelectorAll('.shop-pill').forEach(p => p.classList.remove('active'));
  pill.classList.add('active');
  shopCountryFilter = pill.dataset.shopFilter || 'all';
  filterShops();
}}));
if (shopsToggle) {{
  shopsToggle.addEventListener('click', () => {{
    shopsExpanded = !shopsExpanded;
    shopsToggle.textContent = shopsExpanded ? 'Zwiń listę sklepów' : 'Pokaż wszystkie sklepy ({n_shops})';
    filterShops();
  }});
}}

updateTracker();
recalcAll();
</script>
</body>
</html>"""
    path = os.path.join(out_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    with open(os.path.join(out_dir, "deals.json"), "w", encoding="utf-8") as f:
        json.dump(deals, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "cockpit.json"), "w", encoding="utf-8") as f:
        json.dump({"deals": deals, "code_deals": code_deals, "bundles": bundles, "near_miss": near_miss,
                   "price_book": price_book, "brain": brain_summary, "generated_at": generated_at},
                  f, ensure_ascii=False, indent=2)
    return path

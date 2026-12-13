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


def _clean_sizes_list(raw_sizes: list) -> list[str]:
    cleaned: list[str] = []
    for s in (raw_sizes or []):
        tok = clean_size_token(str(s))
        if tok and tok not in cleaned:
            cleaned.append(tok)
    return cleaned


def _format_sizes(raw_sizes: list) -> str:
    cleaned = _clean_sizes_list(raw_sizes)
    if not cleaned:
        return ""
    if len(cleaned) > 14:
        return ", ".join(cleaned[:14]) + f" (+{len(cleaned) - 14} więcej)"
    return ", ".join(cleaned)


CSS = """*{box-sizing:border-box}
:root{
  --bg:#f4f6f8;
  --surface:#ffffff;
  --surface-soft:#f8fafc;
  --border:#e2e8f0;
  --border-strong:#cbd5e1;
  --ink:#0f172a;
  --ink-2:#334155;
  --muted:#64748b;
  --brand:#15803d;
  --brand-hover:#166534;
  --brand-soft:#ecfdf5;
  --brand-border:#bbf7d0;
  --danger:#dc2626;
  --danger-soft:#fef2f2;
  --danger-border:#fecaca;
  --warn:#b45309;
  --warn-soft:#fffbeb;
  --warn-border:#fde68a;
  --shadow-sm:0 1px 2px rgba(15,23,42,.04);
  --shadow:0 1px 3px rgba(15,23,42,.06),0 1px 2px rgba(15,23,42,.04);
  --shadow-md:0 6px 16px rgba(15,23,42,.08);
  --radius:12px;
  --radius-sm:8px;
}
html{scroll-behavior:smooth}
[id]{scroll-margin-top:82px}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Arial,sans-serif;color:var(--ink);background:var(--bg);line-height:1.5;-webkit-font-smoothing:antialiased}
a{color:var(--brand)}
.wrap{max-width:1140px;margin:0 auto;padding:0 20px}

/* Sticky Header */
.top{position:sticky;top:0;background:rgba(255,255,255,.92);backdrop-filter:blur(10px);border-bottom:1px solid var(--border);z-index:30}
.top .wrap{display:flex;align-items:center;gap:20px;padding:12px 20px;flex-wrap:wrap}
.brand{display:inline-flex;align-items:center;gap:8px;font-size:18px;font-weight:800;letter-spacing:-.02em;text-decoration:none;color:var(--ink);white-space:nowrap}
.brand::before{content:"◆";display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:8px;background:var(--brand);color:#fff;font-size:13px}
.brand span{color:var(--muted);font-weight:500;font-size:15px}
nav{display:flex;gap:18px;flex-wrap:wrap;margin-left:auto;align-items:center}
nav a,.tg{color:var(--ink-2);text-decoration:none;font-size:14px;font-weight:500;padding:4px 2px;transition:color .15s}
nav a:hover,.tg:hover{color:var(--brand)}

/* Hero */
.intro{padding:26px 0 14px}
.intro h1{margin:0 0 8px;font-size:28px;font-weight:800;letter-spacing:-.025em;line-height:1.2;color:var(--ink)}
.intro p{margin:0;color:var(--ink-2);font-size:15px;max-width:860px;line-height:1.55}
.demo{background:var(--warn-soft);border:1px solid var(--warn-border);border-radius:var(--radius-sm);padding:11px 14px;font-size:14px;margin:14px 0;color:var(--warn)}
.notice-bar{background:var(--brand-soft);border:1px solid var(--brand-border);border-radius:var(--radius-sm);padding:12px 16px;font-size:14px;color:#14532d;margin:14px 0}

/* KPI Stats */
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0 12px}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:14px 16px;box-shadow:var(--shadow-sm);display:flex;flex-direction:column;gap:4px}
.stat b{display:block;font-size:24px;font-weight:800;letter-spacing:-.02em;line-height:1.15;color:var(--ink);font-variant-numeric:tabular-nums}
.stat.accent{background:linear-gradient(135deg,#ecfdf5 0%,#ffffff 100%);border-color:var(--brand-border)}
.stat.accent b{color:var(--brand)}
.stat span{font-size:12.5px;color:var(--muted);line-height:1.4}

/* Subtle Brain Telemetry Strip */
.brain-bar{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-sm);padding:9px 14px;margin:0 0 10px;display:flex;gap:14px;flex-wrap:wrap;align-items:center;font-size:12.5px;color:var(--muted)}
.brain-bar b{color:var(--ink);font-weight:600}
.brain-bar span:first-child b{color:var(--brand)}

/* Compact Flip Tracker Bar */
.tracker-bar{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-sm);padding:10px 14px;margin:0 0 18px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;font-size:13px;color:var(--ink-2)}
.tracker-bar b{color:var(--ink);font-variant-numeric:tabular-nums}
.tracker-actions{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.tracker-actions button{padding:6px 11px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);background:var(--surface);font:inherit;font-size:12.5px;font-weight:500;cursor:pointer;color:var(--ink-2);transition:all .15s}
.tracker-actions button:hover:not(:disabled){border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
.tracker-actions button:disabled{opacity:.42;cursor:default}
.flips-drawer{display:none;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px;margin:-8px 0 20px;font-size:13.5px;box-shadow:var(--shadow)}
.flips-drawer.open{display:block}
.flips-drawer h3{margin:0 0 10px;font-size:15px;color:var(--ink)}
.flip-row{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:9px 0;border-bottom:1px solid var(--border);flex-wrap:wrap}
.flip-row:last-child{border-bottom:0}
.flip-row-actions{display:flex;gap:6px}

/* Section Headings */
h2{margin:28px 0 8px;font-size:21px;font-weight:800;letter-spacing:-.02em;color:var(--ink)}
.section-note{margin:0 0 14px;color:var(--muted);font-size:14px}

/* Featured Top 3 — Compact 3-Column Podium */
.featured-sec.is-empty{display:none}
.featured{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:8px}
.feat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:12px;transition:transform .15s,box-shadow .15s,border-color .15s;position:relative}
.feat:hover{transform:translateY(-2px);box-shadow:var(--shadow-md);border-color:var(--brand-border)}
.feat .thumb{width:100%;min-width:0}
.feat .thumb a{display:flex;align-items:center;justify-content:center;background:var(--surface-soft);border:1px solid #eef2f6;border-radius:10px;height:148px;padding:10px}
.feat .thumb img{width:100%;height:100%;object-fit:contain;background:transparent;border:0;padding:0;border-radius:0}
.feat .noimg{width:100%;height:100%;border:0;background:transparent;border-radius:0}
.feat .main{display:flex;flex-direction:column;flex:1}
.feat .rank{display:inline-flex;align-items:center;align-self:flex-start;font-size:11.5px;font-weight:700;color:var(--brand);background:var(--brand-soft);border:1px solid var(--brand-border);padding:2px 9px;border-radius:999px;margin:0 0 8px}
.feat h3{font-size:15.5px;line-height:1.35;margin:0 0 6px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.feat .badges{margin:6px 0 4px}
.feat .sizes{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.feat .prices{width:100%;min-width:0;margin-top:auto;text-align:left;padding:12px;border-radius:10px;background:var(--surface-soft);border:1px solid var(--border)}
.feat .cta-row{margin-top:10px}

/* Unified Cockpit Control Card */
.cockpit-shell{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px;box-shadow:var(--shadow-sm);margin:12px 0 16px}
.tabs{display:flex;gap:8px;flex-wrap:wrap;padding-bottom:14px;border-bottom:1px solid var(--border);margin:0}
.tab{padding:9px 15px;border:1px solid var(--border);background:var(--surface-soft);cursor:pointer;font:inherit;font-size:13.5px;font-weight:600;color:var(--ink-2);border-radius:999px;transition:all .15s}
.tab:hover{background:#eef2f6;color:var(--ink)}
.tab.active{background:var(--brand);color:#fff;border-color:var(--brand);box-shadow:0 2px 6px rgba(21,128,61,.22)}
.tab-panel{display:none}
.tab-panel.active{display:block}

/* Primary Filter Row + Quick Chips */
.toolbar-main{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:14px}
.search-wrap{flex:1;min-width:220px;position:relative}
.search-wrap input{width:100%;padding:9px 12px 9px 14px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);font:inherit;font-size:14px;background:var(--surface);color:var(--ink);transition:border-color .15s,box-shadow .15s}
.search-wrap input:focus{outline:none;border-color:var(--brand);box-shadow:0 0 0 3px rgba(21,128,61,.12)}
.sort-wrap{display:inline-flex;align-items:center;gap:6px;font-size:13.5px;color:var(--muted)}
.sort-wrap select{padding:8px 10px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);font:inherit;font-size:13.5px;background:var(--surface);color:var(--ink);cursor:pointer}
.adv-toggle{display:inline-flex;align-items:center;gap:6px;padding:8px 13px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink-2);font:inherit;font-size:13.5px;font-weight:600;cursor:pointer;transition:all .15s}
.adv-toggle:hover,.adv-toggle.is-open{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
.adv-badge{display:none;background:var(--brand);color:#fff;font-size:11px;font-weight:700;padding:1px 6px;border-radius:999px}
.adv-badge.visible{display:inline-block}

.quick-bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0;align-items:center}
.qchip{appearance:none;border:1px solid var(--border);background:var(--surface-soft);color:var(--ink-2);padding:6px 13px;border-radius:999px;font-size:13px;font-weight:600;cursor:pointer;transition:all .15s}
.qchip:hover{border-color:var(--ink);background:#eef2f6;color:var(--ink)}
.qchip.active{background:var(--ink);color:#fff;border-color:var(--ink)}

/* Expandable Advanced Filters */
.filters{display:none;padding:14px;margin-top:12px;background:var(--surface-soft);border:1px solid var(--border);border-radius:var(--radius-sm);gap:12px;flex-wrap:wrap;align-items:center}
.filters.is-open{display:flex}
.filters select,.filters input[type="number"]{padding:7px 10px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);font:inherit;font-size:13.5px;background:var(--surface);color:var(--ink)}
.filters label{font-size:13.5px;display:inline-flex;align-items:center;gap:6px;color:var(--ink-2);cursor:pointer}
.filter-clear{padding:7px 12px;border:1px solid var(--danger-border);border-radius:var(--radius-sm);background:var(--danger-soft);font:inherit;font-size:13px;font-weight:600;cursor:pointer;color:var(--danger);display:none}
.filter-clear.visible{display:inline-block}
.filter-clear:hover{background:#fee2e2}

/* Inline Live Calculator inside Cockpit */
.cockpit-bar{background:var(--surface-soft);border:1px solid var(--border);border-radius:var(--radius-sm);padding:10px 14px;margin:12px 0 0;display:flex;gap:14px;flex-wrap:wrap;align-items:center;font-size:13.5px;transition:background .15s,border-color .15s}
.cockpit-bar.is-sim{background:var(--brand-soft);border-color:var(--brand)}
.cockpit-bar strong{color:var(--brand);font-size:13px;white-space:nowrap}
.cockpit-bar label{display:inline-flex;align-items:center;gap:6px;color:var(--ink-2)}
.cockpit-bar select,.cockpit-bar button{padding:5px 9px;border:1px solid var(--border-strong);border-radius:6px;background:var(--surface);font:inherit;font-size:13px;cursor:pointer;color:var(--ink)}
.cockpit-bar button.reset-btn{border-color:var(--brand);color:var(--brand);font-weight:600;display:none}
.cockpit-bar.is-sim button.reset-btn{display:inline-block}
.sim-pill{font-size:11.5px;font-weight:700;color:var(--brand);background:#fff;border:1px solid var(--brand-border);padding:2px 9px;border-radius:999px;display:none}
.cockpit-bar.is-sim .sim-pill{display:inline-block}

.count-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin:12px 2px 10px}
.count{font-size:13.5px;font-weight:500;color:var(--muted);margin:0}
.empty-filter-msg{display:none;padding:24px 18px;background:var(--surface);border:1px dashed var(--border-strong);border-radius:var(--radius);margin:12px 0;font-size:14.5px;color:var(--ink-2);text-align:center}

/* Deal Cards */
.deal,.extra-deal{display:flex;gap:18px;padding:16px;margin-bottom:12px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow-sm);transition:border-color .15s,box-shadow .15s}
.deal:hover,.extra-deal:hover{border-color:var(--border-strong);box-shadow:var(--shadow)}
.deal.is-bought,.extra-deal.is-bought{background:#f0fdf4;border-color:var(--brand-border)}
.deal.is-sold,.extra-deal.is-sold{background:#f8fafc;opacity:.76}
.thumb{width:112px;min-width:112px}
.thumb a{display:block;text-decoration:none}
.thumb img{width:112px;height:112px;object-fit:contain;background:var(--surface-soft);border:1px solid #eef2f6;border-radius:10px;padding:6px;display:block}
.noimg{display:flex;align-items:center;justify-content:center;width:112px;height:112px;background:var(--surface-soft);border:1px solid var(--border);border-radius:10px;color:var(--muted);font-size:12px;text-align:center;padding:8px}
.main{flex:1;min-width:0;display:flex;flex-direction:column}
.main h3{margin:0 0 5px;font-size:16.5px;font-weight:700;padding:0;line-height:1.35;word-break:break-word;letter-spacing:-.01em}
.title-link{color:var(--ink);text-decoration:none}
.title-link:hover{color:var(--brand);text-decoration:underline}
.meta{margin:2px 0;color:var(--muted);font-size:13px;line-height:1.45}
.tier{font-weight:600;color:var(--ink-2)}
.badges{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 6px}
.badge{display:inline-flex;align-items:center;font-size:11.5px;font-weight:500;padding:3px 8px;border-radius:6px;border:1px solid transparent;color:var(--ink-2);background:#f1f5f9;line-height:1.3}
.badge.drop{color:var(--danger);font-weight:700;background:var(--danger-soft);border-color:var(--danger-border)}
.badge.ok{color:#166534;background:var(--brand-soft);border-color:var(--brand-border);font-weight:600}
.badge.warn{color:var(--warn);background:var(--warn-soft);border-color:var(--warn-border)}
.badge.bad{color:var(--danger);background:var(--danger-soft);border-color:var(--danger-border)}
.badge.muted{color:var(--muted);background:#f1f5f9}
.badge.model{color:#14532d;background:#dcfce7;font-weight:600}
.badge.code-copy{cursor:pointer;font-weight:700;border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
button.sku-copy{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11px;cursor:pointer;border:1px solid var(--border);background:#fff;color:var(--ink-2)}
button.sku-copy:hover{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
.sizes{margin:4px 0 0;font-size:13px;color:var(--ink-2);line-height:1.45}
.sizes b{font-weight:600;color:var(--muted)}
.flip-note{margin:8px 0 0;font-size:12.5px;font-weight:600;color:var(--brand)}
.actions{margin-top:auto;padding-top:10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.act-btn{padding:4px 10px;font-size:12px;font-weight:500;border:1px solid var(--border);border-radius:6px;background:var(--surface);cursor:pointer;color:var(--muted);font-family:inherit;transition:all .15s}
.act-btn:hover{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
.act-btn.undo{border-color:var(--danger-border);color:var(--danger);background:var(--danger-soft)}

/* Structured Right-Side Price & Profit Box */
.prices{width:284px;min-width:284px;background:var(--surface-soft);border:1px solid var(--border);border-radius:10px;padding:13px 15px;display:flex;flex-direction:column;justify-content:space-between;gap:8px;font-variant-numeric:tabular-nums}
.profit-hero{display:flex;align-items:baseline;justify-content:space-between;gap:8px;padding-bottom:8px;border-bottom:1px solid var(--border)}
.profit-label{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.03em;color:var(--muted)}
.profit-val{display:inline-flex;align-items:baseline;gap:5px}
.profit{color:var(--brand);font-weight:800;font-size:21px;line-height:1.1;letter-spacing:-.02em}
.profit.neg{color:var(--danger)}
.mult{color:var(--brand);background:var(--brand-soft);border:1px solid var(--brand-border);font-size:11.5px;font-weight:700;padding:1px 6px;border-radius:999px}
.price-breakdown{display:flex;flex-direction:column;gap:4px}
.price{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;font-size:17px;font-weight:800;color:var(--ink)}
.price s{color:var(--muted);font-weight:400;font-size:13px}
.disc{color:var(--danger);background:var(--danger-soft);font-weight:700;font-size:12px;padding:1px 6px;border-radius:6px}
.prices .meta{font-size:12.5px;color:var(--ink-2);margin:0}
.prices .meta b{color:var(--ink);font-weight:600}
.bundle-hint{color:var(--brand)!important;background:var(--brand-soft);border:1px solid var(--brand-border);border-radius:6px;padding:4px 8px;font-size:12px!important;margin-top:2px!important}
.cta-row{margin-top:4px;display:flex;flex-direction:column;gap:6px}
.buy{display:flex;align-items:center;justify-content:center;width:100%;background:var(--brand);color:#fff;font-weight:700;font-size:13.5px;padding:9px 14px;border-radius:var(--radius-sm);text-decoration:none;transition:background .15s}
.buy:hover{background:var(--brand-hover);color:#fff}
.vinted{display:flex;align-items:center;justify-content:center;width:100%;font-size:12.5px;font-weight:600;color:var(--ink-2);background:var(--surface);border:1px solid var(--border);padding:6px 10px;border-radius:var(--radius-sm);text-decoration:none;transition:all .15s}
.vinted:hover{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}

/* Steps / How it works */
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.step{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:18px;box-shadow:var(--shadow-sm)}
.step b{display:block;font-size:15.5px;margin-bottom:6px;color:var(--ink)}
.step p{margin:0;font-size:14px;color:var(--ink-2);line-height:1.55}

/* Shops Directory */
.shops-toolbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.shops-search{width:100%;max-width:360px;padding:8px 12px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);font:inherit;font-size:14px;background:var(--surface)}
.shop-pills{display:flex;gap:6px;flex-wrap:wrap}
.shop-pill{padding:7px 13px;border:1px solid var(--border);border-radius:999px;background:var(--surface);font:inherit;font-size:13px;font-weight:600;cursor:pointer;color:var(--ink-2);transition:all .15s}
.shop-pill:hover{border-color:var(--brand);color:var(--brand)}
.shop-pill.active{background:var(--brand);border-color:var(--brand);color:#fff}
.shops{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.shop{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:13px 15px;box-shadow:var(--shadow-sm);transition:border-color .15s}
.shop:hover{border-color:var(--border-strong)}
.shops.is-collapsed .shop.fold-extra{display:none}
.shop h3{margin:0 0 4px;font-size:15px}
.shop h3 a{color:var(--ink);text-decoration:none}
.shop h3 a:hover{color:var(--brand);text-decoration:underline}
.shop p{margin:2px 0;font-size:13px;color:var(--muted)}
.shops-more-wrap{margin-top:12px}
.shops-more{padding:8px 16px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);background:var(--surface);font:inherit;font-size:13.5px;cursor:pointer;color:var(--ink);font-weight:600;transition:all .15s}
.shops-more:hover{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
.tag{display:inline-block;font-size:11.5px;font-weight:500;border:1px solid var(--border);border-radius:6px;padding:2px 7px;margin-top:7px;margin-right:4px;color:var(--ink-2);background:var(--surface-soft)}
.tag.local{border-color:var(--brand-border);color:#166534;background:var(--brand-soft)}
.tag.gold{border-color:var(--warn-border);color:var(--warn);background:var(--warn-soft);font-weight:600}
.tag.off{border-color:var(--danger-border);color:var(--danger);background:var(--danger-soft)}

/* About, Contact & Footer */
.textblock{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px 18px;box-shadow:var(--shadow-sm)}
.textblock p{margin:0 0 8px;max-width:780px;font-size:15px;color:var(--ink-2)}
.textblock p:last-child{margin-bottom:0}
.contact{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:16px 18px;font-size:15px;color:var(--ink-2);box-shadow:var(--shadow-sm)}
footer{border-top:1px solid var(--border);padding:24px 0 36px;color:var(--muted);font-size:13px;margin-top:36px;background:var(--surface)}
footer nav{display:flex;gap:18px;flex-wrap:wrap;margin:0 0 12px;margin-left:0}
footer nav a{color:var(--brand);text-decoration:none;font-weight:500}
footer nav a:hover{text-decoration:underline}
footer p{margin:6px 0;max-width:800px}

/* Responsive */
@media(max-width:960px){
  .featured{grid-template-columns:1fr}
  .feat{flex-direction:row;flex-wrap:wrap}
  .feat .thumb{width:120px;min-width:120px}
  .feat .thumb a,.feat .noimg{height:120px}
  .feat .prices{width:260px;min-width:240px}
}
@media(max-width:780px){
  [id]{scroll-margin-top:106px}
  .intro h1{font-size:23px}
  .stats{grid-template-columns:repeat(2,1fr)}
  .steps{grid-template-columns:1fr}
  .shops{grid-template-columns:repeat(2,1fr)}
  .tracker-actions{margin-left:0;width:100%}
  .deal,.extra-deal{flex-wrap:wrap}
  .prices{width:100%;min-width:0}
}
.deal,.extra-deal{content-visibility:auto;contain-intrinsic-size:220px}
.deal.is-checked,.extra-deal.is-checked{opacity:.66;background:#f8fafc;border-style:dashed}
.act-btn.check-btn{border-color:var(--brand-border);color:var(--brand);background:var(--brand-soft);font-weight:600}
.act-btn.check-btn.is-on{background:var(--brand);color:#fff;border-color:var(--brand)}
.calc-toggle{display:none;align-items:center;gap:6px;padding:8px 12px;border:1px solid var(--border-strong);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink-2);font:inherit;font-size:13.5px;font-weight:600;cursor:pointer}
.calc-toggle.is-open{border-color:var(--brand);color:var(--brand);background:var(--brand-soft)}
@media(max-width:680px){
  .cockpit-shell{padding:12px}
  .tabs{flex-wrap:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none;padding-bottom:10px;gap:6px}
  .tabs::-webkit-scrollbar,.quick-bar::-webkit-scrollbar{display:none}
  .tab{flex:0 0 auto;white-space:nowrap}
  .quick-bar{flex-wrap:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none;padding:2px 0 4px;gap:6px}
  .qchip{flex:0 0 auto;white-space:nowrap;padding:7px 12px}
  .calc-toggle{display:inline-flex}
  .cockpit-bar{display:none}
  .cockpit-bar.is-open,.cockpit-bar.is-sim{display:flex}
  .filters.is-open{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .filters label{display:flex;flex-direction:column;gap:3px;font-size:12.5px}
  .filters label:has(input[type="checkbox"]){flex-direction:row;align-items:center;gap:6px;grid-column:span 2}
  .filters select,.filters input[type="number"]{width:100%!important;min-height:36px}
  .actions{display:grid;grid-template-columns:repeat(2,1fr);gap:6px}
  .actions .act-btn{min-height:38px;font-size:13px;justify-content:center}
  .actions .check-btn{grid-column:span 2}
  .cta-row .buy,.cta-row .vinted{min-height:40px;display:inline-flex;align-items:center;justify-content:center}
}
@media(max-width:580px){
  .wrap{padding:0 12px}
  .top .wrap{padding:9px 12px;gap:8px}
  nav{gap:10px}
  .thumb,.feat .thumb{width:84px;min-width:84px}
  .thumb img,.noimg,.feat .thumb a,.feat .noimg{width:84px;height:84px}
  .feat .prices{width:100%;min-width:0}
  .shops{grid-template-columns:1fr}
  .tab{padding:7px 11px;font-size:13px}
}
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

    cleaned_sizes = _clean_sizes_list(d.get("sizes") or [])
    sizes = _format_sizes(cleaned_sizes)
    sizes_pipe = ("|" + "|".join(s.upper() for s in cleaned_sizes) + "|") if cleaned_sizes else ""
    init_margin = round((init_profit / init_cost) * 100.0) if init_cost > 0 else 0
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
        f'<button type="button" class="act-btn check-btn js-check" data-key="{deal_key}">✓ Sprawdzone</button>'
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
                f' data-profit="{init_profit:.0f}" data-margin="{init_margin:.0f}" data-discount="{_num(d, "discount_pct"):.1f}"'
                f' data-sizes="{esc(sizes_pipe)}"'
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
        f'    <div class="profit-hero"><span class="profit-label">Szacowany zysk</span><span class="profit-val">{profit}</span></div>\n'
        f'    <div class="price-breakdown">\n'
        f'      <div class="price">{price:.0f} zł {orig} {disc}</div>\n'
        f'      <div class="meta">{cost}</div>\n'
        f'      <div class="meta">{vint}</div>\n'
        f'      {bundle_hint}\n'
        f'    </div>\n'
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

<section class="tracker-bar" aria-label="Pamięć Twoich Flipów">
  <span>Aktywne zakupy: <b id="tr-active">0</b></span>
  <span>Zamrożony kapitał: <b id="tr-frozen">0 zł</b></span>
  <span>Zrealizowany zysk: <b id="tr-profit">+0 zł</b></span>
  <span>Sprawdzone: <b id="tr-checked">0</b></span>
  <span>Ukryte: <b id="tr-hidden">0</b></span>
  <div class="tracker-actions">
    <button type="button" id="tr-drawer-btn">Moje flipy (0)</button>
    <button type="button" id="tr-uncheck" disabled>Wyczyść sprawdzone</button>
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
<div class="cockpit-shell">
<div class="tabs" role="tablist" aria-label="Widoki ofert">
  <button type="button" role="tab" id="tab-btn-main" aria-controls="tab-main" aria-selected="{_aria_sel('main')}" class="{_tab_cls('main', 'tab')}" data-tab="main">Okazje 1 szt. ({n_deals})</button>
  <button type="button" role="tab" id="tab-btn-code" aria-controls="tab-code" aria-selected="{_aria_sel('code')}" class="{_tab_cls('code', 'tab')}" data-tab="code">Strzał z kodem ({len(code_deals)})</button>
  <button type="button" role="tab" id="tab-btn-bundles" aria-controls="tab-bundles" aria-selected="{_aria_sel('bundles')}" class="{_tab_cls('bundles', 'tab')}" data-tab="bundles">Paczki UE 2 szt. ({len(bundles)})</button>
  <button type="button" role="tab" id="tab-btn-near" aria-controls="tab-near" aria-selected="{_aria_sel('near')}" class="{_tab_cls('near', 'tab')}" data-tab="near">Prawie okazje ({len(near_miss)})</button>
</div>

<div class="toolbar-main">
  <div class="search-wrap">
    <input id="f-search" type="search" aria-label="Szukaj ofert" placeholder="Szukaj po modelu, marce, sklepie lub SKU (np. Air Force 1, Samba)...">
  </div>
  <label class="sort-wrap">Sortuj:
    <select id="f-sort"><option value="profit">zysk: malejąco</option><option value="margin">marża (%): malejąco</option><option value="discount">zniżka: malejąco</option><option value="price">cena: rosnąco</option><option value="new">najnowsze</option></select>
  </label>
  <button type="button" class="adv-toggle" id="f-adv-toggle" aria-expanded="false" aria-controls="f-adv-panel">Filtry <span class="adv-badge" id="f-adv-badge">0</span></button>
  <button type="button" class="calc-toggle" id="calc-toggle" aria-expanded="false" aria-controls="cockpit-calc">Kalkulator</button>
  <button type="button" class="filter-clear" id="f-clear">Wyczyść filtry</button>
</div>

<div class="quick-bar" aria-label="Szybkie filtry jednym kliknięciem">
  <button type="button" class="qchip active" data-qfilter="all">Wszystkie</button>
  <button type="button" class="qchip" data-qfilter="unchecked">Nieprzejrzane</button>
  <button type="button" class="qchip" data-qfilter="profit80">Zysk +80 zł</button>
  <button type="button" class="qchip" data-qfilter="margin50">Marża ≥50%</button>
  <button type="button" class="qchip" data-qfilter="apparel">Odzież</button>
  <button type="button" class="qchip" data-qfilter="footwear">Buty</button>
  <button type="button" class="qchip" data-qfilter="pl">Polska</button>
  <button type="button" class="qchip" data-qfilter="verified">Vinted OK</button>
</div>

<div class="filters" id="f-adv-panel" aria-label="Filtry zaawansowane">
  <label>Sklep: <select id="f-store"><option value="">wszystkie</option></select></label>
  <label>Rozmiar: <select id="f-size"><option value="">wszystkie</option></select></label>
  <label>Marka: <select id="f-brand"><option value="">wszystkie</option></select></label>
  <label>Kategoria: <select id="f-cat"><option value="">wszystkie</option><option value="apparel">odzież</option><option value="footwear">buty</option></select></label>
  <label>Min. zysk (zł): <input id="f-profit" type="number" value="0" min="0" step="10" style="width:84px"></label>
  <label>Min. marża (%): <select id="f-margin"><option value="0">wszystkie</option><option value="30">≥ 30%</option><option value="50">≥ 50%</option><option value="75">≥ 75%</option><option value="100">≥ 100%</option></select></label>
  <label><input id="f-unchecked" type="checkbox"> ukryj sprawdzone</label>
  <label><input id="f-verified" type="checkbox"> tylko zweryfikowane Vinted</label>
  <label><input id="f-goodsizes" type="checkbox"> tylko dobre rozmiary (2+)</label>
  <label><input id="f-plonly" type="checkbox"> tylko Polska (tani zwrot)</label>
  <label><input id="f-drop" type="checkbox"> tylko FRESH DROP</label>
</div>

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
let state = {{bought:{{}}, sold:{{}}, hidden:{{}}, checked:{{}}}};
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
  const checkedCount = Object.keys(state.checked || {{}}).length;
  document.getElementById('tr-active').textContent = active;
  document.getElementById('tr-frozen').textContent = Math.round(frozen) + ' zł';
  document.getElementById('tr-profit').textContent = (profit >= 0 ? '+' : '') + Math.round(profit) + ' zł';
  document.getElementById('tr-checked').textContent = checkedCount;
  document.getElementById('tr-uncheck').disabled = checkedCount === 0;
  document.getElementById('tr-hidden').textContent = hiddenCount;
  document.getElementById('tr-unhide').disabled = hiddenCount === 0;
  document.querySelectorAll('.deal, .extra-deal').forEach(el => {{
    const k = el.dataset.key;
    const hasBought = state.bought[k] != null;
    const hasSold = state.sold[k] != null;
    const isChecked = !!(state.checked && state.checked[k]);
    el.classList.toggle('is-bought', hasBought && !hasSold);
    el.classList.toggle('is-sold', hasSold);
    el.classList.toggle('is-checked', isChecked);
    const chkBtn = el.querySelector('.js-check');
    if (chkBtn) {{
      chkBtn.classList.toggle('is-on', isChecked);
      chkBtn.textContent = isChecked ? 'Sprawdzone ✓' : '✓ Sprawdzone';
    }}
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
const storeCounts = {{}};
allCards.forEach(d => {{ const s = d.dataset.store; if (s) storeCounts[s] = (storeCounts[s] || 0) + 1; }});
const storeSel = document.getElementById('f-store');
Object.keys(storeCounts).sort((a, b) => a.localeCompare(b, 'pl')).forEach(s => {{
  const o = document.createElement('option'); o.value = s; o.textContent = s + ' (' + storeCounts[s] + ')'; storeSel.appendChild(o);
}});
const sizeOrder = ['XXS','XS','S','M','L','XL','XXL','2XL','3XL'];
const sizeSet = new Set();
allCards.forEach(d => {{ (d.dataset.sizes || '').split('|').filter(Boolean).forEach(sz => sizeSet.add(sz)); }});
const sizeSel = document.getElementById('f-size');
[...sizeSet].sort((a, b) => {{
  const ia = sizeOrder.indexOf(a), ib = sizeOrder.indexOf(b);
  if (ia !== -1 || ib !== -1) return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  const na = parseFloat(a.replace(/[^0-9.]/g, '')), nb = parseFloat(b.replace(/[^0-9.]/g, ''));
  if (!isNaN(na) && !isNaN(nb) && na !== nb) return na - nb;
  return a.localeCompare(b, 'pl');
}}).forEach(sz => {{
  const o = document.createElement('option'); o.value = sz; o.textContent = sz; sizeSel.appendChild(o);
}});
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
    || storeSel.value
    || sizeSel.value
    || document.getElementById('f-cat').value
    || (+document.getElementById('f-profit').value > 0)
    || (+document.getElementById('f-margin').value > 0)
    || document.getElementById('f-unchecked').checked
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
      el.dataset.effMargin = cost > 0 ? Math.round((prof / cost) * 100) : 0;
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
  const b = sel.value, st = storeSel.value, sz = sizeSel.value, c = document.getElementById('f-cat').value;
  const p = +document.getElementById('f-profit').value || 0;
  const mg = +document.getElementById('f-margin').value || 0;
  const unchk = document.getElementById('f-unchecked').checked;
  const v = document.getElementById('f-verified').checked;
  const gs = document.getElementById('f-goodsizes').checked;
  const pl = document.getElementById('f-plonly').checked;
  const dr = document.getElementById('f-drop').checked;
  const sort = document.getElementById('f-sort').value;
  const filtersOn = hasActiveFilters();
  clearBtn.classList.toggle('visible', filtersOn);
  const advCount = (b ? 1 : 0) + (st ? 1 : 0) + (sz ? 1 : 0) + (c ? 1 : 0) + (p > 0 ? 1 : 0) + (mg > 0 ? 1 : 0) + (unchk ? 1 : 0) + (v ? 1 : 0) + (gs ? 1 : 0) + (pl ? 1 : 0) + (dr ? 1 : 0);
  if (typeof advBadge !== 'undefined' && advBadge) {{
    advBadge.textContent = advCount;
    advBadge.classList.toggle('visible', advCount > 0);
  }}

  const list = activeListContainer();
  const cards = [...list.querySelectorAll('.deal, .extra-deal')];
  let shown = 0, tabChecked = 0;
  const visible = cards.filter(d => {{
    if (state.hidden[d.dataset.key]) {{ d.style.display = 'none'; return false; }}
    const isChk = !!(state.checked && state.checked[d.dataset.key]);
    if (isChk) tabChecked++;
    const prof = d.dataset.effProfit !== undefined ? +d.dataset.effProfit : +d.dataset.profit;
    const marg = d.dataset.effMargin !== undefined ? +d.dataset.effMargin : (+d.dataset.margin || 0);
    const ok = (!b || d.dataset.brand === b)
      && (!st || d.dataset.store === st)
      && (!sz || (d.dataset.sizes || '').includes('|' + sz + '|'))
      && (!c || d.dataset.cat === c)
      && (!p || prof >= p)
      && (!mg || marg >= mg)
      && (!unchk || !isChk)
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
    const ma = a.dataset.effMargin !== undefined ? +a.dataset.effMargin : (+a.dataset.margin || 0);
    const mb = b2.dataset.effMargin !== undefined ? +b2.dataset.effMargin : (+b2.dataset.margin || 0);
    if (sort === 'margin') return (mb - ma) || (pb - pa);
    if (sort === 'discount') return (+b2.dataset.discount) - (+a.dataset.discount);
    if (sort === 'price') return (+a.dataset.price) - (+b2.dataset.price);
    if (sort === 'new') return (b2.dataset.seen || '').localeCompare(a.dataset.seen || '');
    return (pb - pa) || ((+b2.dataset.discount) - (+a.dataset.discount));
  }});
  visible.forEach(d => list.appendChild(d));
  const chkNote = tabChecked ? (' (' + tabChecked + ' sprawdzonych)') : '';
  countNode.textContent = cards.length ? ('Pokazano ' + shown + ' z ' + cards.length + ' ofert' + chkNote + '.') : '';
  emptyMsgNode.style.display = (cards.length > 0 && shown === 0) ? 'block' : 'none';
}}

document.querySelectorAll('#f-search,#f-profit,#f-unchecked,#f-verified,#f-goodsizes,#f-plonly,#f-drop').forEach(e => e.addEventListener('input', apply));
document.querySelectorAll('#f-brand,#f-store,#f-size,#f-cat,#f-margin,#f-sort').forEach(e => e.addEventListener('change', apply));
document.getElementById('f-clear').addEventListener('click', () => {{
  document.getElementById('f-search').value = '';
  sel.value = '';
  storeSel.value = '';
  sizeSel.value = '';
  document.getElementById('f-cat').value = '';
  document.getElementById('f-profit').value = '0';
  document.getElementById('f-margin').value = '0';
  document.getElementById('f-unchecked').checked = false;
  document.getElementById('f-verified').checked = false;
  document.getElementById('f-goodsizes').checked = false;
  document.getElementById('f-plonly').checked = false;
  document.getElementById('f-drop').checked = false;
  syncQuickChips();
  apply();
}});

const advToggle = document.getElementById('f-adv-toggle');
const advPanel = document.getElementById('f-adv-panel');
const advBadge = document.getElementById('f-adv-badge');
if (advToggle && advPanel) {{
  advToggle.addEventListener('click', () => {{
    const open = advPanel.classList.toggle('is-open');
    advToggle.classList.toggle('is-open', open);
    advToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }});
}}
const calcToggle = document.getElementById('calc-toggle');
const calcBox = document.getElementById('cockpit-calc');
if (calcToggle && calcBox) {{
  calcToggle.addEventListener('click', () => {{
    const open = calcBox.classList.toggle('is-open');
    calcToggle.classList.toggle('is-open', open);
    calcToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }});
}}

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
  const unchk = document.getElementById('f-unchecked').checked;
  const prof = +document.getElementById('f-profit').value || 0;
  const marg = +document.getElementById('f-margin').value || 0;
  document.querySelectorAll('.qchip').forEach(ch => {{
    const q = ch.dataset.qfilter;
    let on = false;
    if (q === 'all') on = (!cat && !pl && !ver && !unchk && prof === 0 && marg === 0);
    else if (q === 'unchecked') on = unchk;
    else if (q === 'profit80') on = (prof >= 80);
    else if (q === 'margin50') on = (marg >= 50);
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
  const fUn = document.getElementById('f-unchecked');
  const fPr = document.getElementById('f-profit');
  const fMg = document.getElementById('f-margin');
  if (q === 'all') {{
    fCat.value = ''; fPl.checked = false; fVer.checked = false; fUn.checked = false; fPr.value = '0'; fMg.value = '0';
  }} else if (q === 'unchecked') {{
    fUn.checked = !fUn.checked;
  }} else if (q === 'profit80') {{
    fPr.value = (+fPr.value >= 80) ? '0' : '80';
  }} else if (q === 'margin50') {{
    fMg.value = (+fMg.value >= 50) ? '0' : '50';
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
['f-cat','f-plonly','f-verified','f-unchecked','f-profit','f-margin','f-clear'].forEach(id => {{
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
  }} else if (t.classList.contains('js-check')) {{
    state.checked = state.checked || {{}};
    if (state.checked[k]) delete state.checked[k];
    else state.checked[k] = 1;
    saveState(); apply();
  }} else if (t.classList.contains('js-hide')) {{
    state.hidden[k] = 1; saveState(); apply();
  }}
}});

document.getElementById('tr-uncheck').addEventListener('click', () => {{ state.checked = {{}}; saveState(); apply(); }});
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
        state.checked = Object.assign({{}}, state.checked || {{}}, parsed.checked || {{}});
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

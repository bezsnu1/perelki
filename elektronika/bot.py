"""Skaner elektroniki: przebieg skanu, stan, komendy Telegrama, raport dzienny, pętla i CLI."""
import argparse
import html
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import scanner
from . import alerts as al
from . import pipeline
from .http import Blocked, Polite, SourceError
from .models import Catalog
from .sources import REGISTRY
from .sources.sklepy import ShopScanner

ROOT = Path(__file__).resolve().parent.parent
BRANCH = "state-elektronika"
FUNNEL_ORDER = ["sklepy_produktow", "ofert", "bez_modelu", "wykluczone_podrobki_blokady", "wykluczone_akcesoria", "dopasowane_do_modelu",
                "wykluczone_uszkodzone", "uszkodzone_nienaprawialne", "kandydaci_do_naprawy", "stan_nie_nowy", "stan_nieznany",
                "stan_ok", "cena_za_niska", "cena_ponad_max", "cena_ok", "ocena_sprzedawcy_niska", "juz_wyslane",
                "brak_probki_5_ofert", "wycena_ok", "naprawa_za_droga", "zysk_za_maly", "roi_za_maly",
                "podejrzanie_tanio", "alert_glosny", "alert_cichy"]


# ----------------------------------------------------------------------------- stan
def load_estate(path):
    st = scanner.load_json(path, {})
    for k, v in (("alerts", {}), ("comps", {}), ("shopinfo", {}), ("shopstat", {}), ("shops_last", 0), ("rot", {}), ("sources", {}), ("daily", {}), ("last_funnel", {}),
                 ("paused", False), ("tg_offset", 0), ("last_scan", 0), ("last_summary", "")):
        st.setdefault(k, v)
    return st


def save_estate(path, st):
    scanner.save_state(path, st)


# ----------------------------------------------------------------------------- Telegram (osobny czat)
class Tg:
    """Token: ELEKTRONIKA_TELEGRAM_BOT_TOKEN (opcjonalnie), inaczej TELEGRAM_BOT_TOKEN. Czat: tylko
    ELEKTRONIKA_TELEGRAM_CHAT_ID – bez cichego fallbacku na czat głównego skanera. Brak czatu = tryb suchy."""

    def __init__(self, dry=False):
        self.token = os.environ.get("ELEKTRONIKA_TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat = os.environ.get("ELEKTRONIKA_TELEGRAM_CHAT_ID")
        self.dry = bool(dry or not self.token or not self.chat)
        if not dry and not self.chat:
            print("UWAGA: brak sekretu ELEKTRONIKA_TELEGRAM_CHAT_ID – alerty tylko w logu (osobny czat jest wymagany).")

    def send(self, text, photo=None, buttons=None, silent=False):
        return scanner.notify(text, photo=photo, buttons=buttons, dry=self.dry, silent=silent,
                              token=self.token, chat=self.chat)


# ----------------------------------------------------------------------------- komendy
def models_text(ecfg):
    by = {}
    for m in ecfg["models"]:
        by.setdefault(m["category"], []).append(f"• {html.escape(m['name'])} (do {min(m['max_buy_pln'], ecfg['max_buy_pln'])} zł)")
    return ["<b>" + html.escape(cat) + "</b>\n" + "\n".join(v) for cat, v in by.items()]


def status_text(state, ecfg):
    d = state["daily"]
    lines = [f"📟 <b>Elektronika – status</b>", "⏸️ PAUZA (wyślij /start, żeby wznowić)" if state["paused"] else "▶️ Skanowanie działa",
             f"Modeli: {len(ecfg['models'])}, skanów dziś: {d.get('scans', 0)}, alertów dziś: {d.get('alerts', 0)}"]
    if state["last_scan"]:
        lines.append("Ostatni skan: " + datetime.fromtimestamp(state["last_scan"], timezone.utc).strftime("%H:%M UTC"))
    lines += source_lines(state, ecfg)
    return "\n".join(lines)


def process_commands(state, ecfg, tg):
    """Komendy z getUpdates (tylko z naszego czatu). Zwraca True, jeśli stan się zmienił."""
    if tg.dry or not ecfg["telegram"]["commands_enabled"]:
        return False
    r = scanner.tg_call("getUpdates", {"offset": state["tg_offset"], "timeout": 0, "allowed_updates": ["message"]}, tg.token)
    if r is None or r.status_code != 200:
        return False
    changed = False
    for u in r.json().get("result", []):
        state["tg_offset"], changed = u["update_id"] + 1, True
        msg = u.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != str(tg.chat):
            continue
        words = (msg.get("text") or "").split()
        cmd = words[0].split("@")[0].lower() if words else ""
        if cmd == "/pauza":
            state["paused"] = True
            tg.send("⏸️ Pauza – skanowanie wstrzymane. /start wznawia.", silent=True)
        elif cmd == "/start":
            state["paused"] = False
            tg.send("▶️ Skanowanie włączone. Komendy: /status /pauza /start /modele", silent=True)
        elif cmd == "/status":
            tg.send(status_text(state, ecfg), silent=True)
        elif cmd == "/modele":
            for chunk in models_text(ecfg):
                tg.send(chunk, silent=True)
    return changed


def wait_with_commands(args, wait):
    """Czeka `wait` s, co command_poll_seconds sprawdzając komendy; zmiany stanu zapisuje i wypycha na gałąź."""
    cfg = scanner.load_json(ROOT / "config.json", {})["electronics"]
    poll = max(15, cfg["telegram"]["command_poll_seconds"])
    tg, end = Tg(args.dry_run), time.time() + wait
    while time.time() < end:
        time.sleep(min(poll, max(0, end - time.time())))
        if time.time() >= end:
            break
        st = load_estate(args.state)
        try:
            if process_commands(st, cfg, tg) and not args.no_save:
                save_estate(args.state, st)
                if os.environ.get("GITHUB_ACTIONS"):
                    scanner.push_state(args.state, BRANCH)
        except Exception as exc:                     # komendy nie mogą zatrzymać pętli
            print("Błąd obsługi komend:", repr(exc))


# ----------------------------------------------------------------------------- raport
def source_lines(state, ecfg):
    out = []
    for name, c in ecfg["sources"].items():
        if not c["enabled"]:
            continue
        s = state["sources"].get(name, {})
        label = al.SOURCE_NAMES.get(name, name)
        if s.get("blocked_runs"):
            out.append(f"⚠️ {label}: BLOKADA/niedostępne ({html.escape(str(s.get('last')))}), przebiegów z rzędu: {s['blocked_runs']} – pomijam, ponawiam z opóźnieniem")
        elif s.get("ok", 0) or s.get("err", 0):
            out.append(f"✅ {label}: działa (zapytań ok {s.get('ok', 0)}, błędów {s.get('err', 0)}, ofert {s.get('offers', 0)})")
        else:
            out.append(f"❔ {label}: jeszcze nie sprawdzone")
    st = state.get("shopstat") or {}
    if ecfg["shops"]["enabled"] and st:
        line = (f"🏬 Sklepy: działa {st['scanned']}/{st['working']} wykrytych (z {st['total']} sprawdzonych domen), "
                f"produktów w ostatnim skanie: {st['products']}")
        if st["failed"]:
            line += f"\n⚠️ Sklepy z błędem/blokadą: {', '.join(st['failed'][:8])}"
        if state["daily"].get("new_shops"):
            line += f"\n➕ Nowe sklepy: {', '.join(state['daily']['new_shops'][:15])}"
        out.append(line)
    return out


def daily_report(state, ecfg):
    d, f = state["daily"], state["daily"].get("funnel", {})
    lines = ["📊 <b>Elektronika – raport dzienny</b>",
             f"Skanów: {d.get('scans', 0)}, przeskanowanych ofert: {f.get('ofert', 0)}, alertów: {d.get('alerts', 0)}",
             "<b>Lejek</b> (dziś, łącznie):"]
    lines += [f"  {k}: {f[k]}" for k in FUNNEL_ORDER if k in f]
    lines.append("<b>Źródła</b>:")
    lines += ["  " + x for x in source_lines(state, ecfg)]
    top = sorted(d.get("top", []), key=lambda t: -t["profit"])[:5]
    if top:
        lines.append("<b>Top 5 okazji dnia</b>:")
        for i, t in enumerate(top, 1):
            lines.append(f"  {i}. {html.escape(t['name'])} – {t['price']:.0f} zł → zysk {t['profit']:.0f} zł "
                         f"({t['roi'] * 100:.0f}%) <a href=\"{html.escape(t['url'])}\">link</a>")
    else:
        lines.append("Top 5: brak okazji dziś.")
    bad = [al.SOURCE_NAMES.get(n, n) for n, c in ecfg["sources"].items() if c["enabled"] and state["sources"].get(n, {}).get("blocked_runs")]
    if bad:
        lines.append("⚠️ <b>Ostrzeżenie o blokadach</b>: " + ", ".join(bad) + " – oferty z tych źródeł nie są skanowane; sprawdź, czy źródło nie zmieniło API/regulaminu.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- skan
def update_source(state, name, key, last=None):
    s = state["sources"].setdefault(name, {"ok": 0, "err": 0, "offers": 0, "blocked_runs": 0, "last": None, "skip_until": 0})
    s[key] = s.get(key, 0) + 1
    if last is not None:
        s["last"] = last
    return s


def pool_entries(state, mid, ts, ecfg):
    ttl = ecfg["valuation"]["cache_hours"] * 3600
    out = []
    for c in state["comps"].get(mid, {}).values():
        if ts - c["ts"] <= ttl:
            out += c["p"]
    return out


def run(args):
    cfg = scanner.load_json(ROOT / "config.json", {})
    ecfg = cfg["electronics"]
    state = load_estate(args.state)
    tg = Tg(args.dry_run)
    ts = int(time.time())
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    process_commands(state, ecfg, tg)
    if not ecfg["enabled"] or state["paused"]:
        print("Pauza/wyłączone – pomijam skan.")
        if not args.no_save:
            save_estate(args.state, state)
        return {"alerts": [], "sent": 0, "state": state}

    cat = Catalog(ecfg)
    http = Polite(ecfg["http"])
    sources = {}
    for name, scfg in ecfg["sources"].items():
        if scfg["enabled"]:
            sources[name] = REGISTRY[name](scfg, http, state.setdefault("vinted_ctx", {}))
    funnel, prepared = {}, []
    rot = state["rot"]
    for name, src in sources.items():
        sst = state["sources"].setdefault(name, {"ok": 0, "err": 0, "offers": 0, "blocked_runs": 0, "last": None, "skip_until": 0})
        if sst.get("skip_until", 0) > ts:
            print(f"[{name}] w okresie ochłodzenia po blokadzie – pomijam.")
            continue
        order = sorted(ecfg["models"], key=lambda m: rot.setdefault(name, {}).get(m["id"], 0))
        streak, blocked = 0, False
        for m in order[:ecfg["sources"][name]["queries_per_run"]]:
            try:
                offers = src.fetch(m)
            except Blocked as exc:
                streak += 1
                sst["last"] = str(exc)
                update_source(state, name, "err")
                if streak >= ecfg["http"]["block_after"]:
                    blocked = True
                    break
                continue
            except SourceError as exc:                  # timeout, 5xx, zły format – też liczymy do przerwania źródła
                streak += 1
                update_source(state, name, "err", str(exc))
                if streak >= ecfg["http"]["block_after"]:
                    blocked = True
                    break
                continue
            streak = 0
            update_source(state, name, "ok")
            sst["offers"] += len(offers)
            rot.setdefault(name, {})[m["id"]] = ts
            mine = []
            for o in offers:
                p = pipeline.prepare(o, cat, funnel)
                if p and p["model"]["id"] == m["id"]:
                    mine.append(p)
            state["comps"].setdefault(m["id"], {})[name] = {"ts": ts, "p": [e for e in (pipeline.pool_entry(p) for p in mine) if e][:150]}
            prepared += mine
        if blocked:
            sst["blocked_runs"] = sst.get("blocked_runs", 0) + 1
            cool = min(ecfg["http"]["source_cooldown_min"] * sst["blocked_runs"], ecfg["http"]["source_cooldown_max_min"])
            sst["skip_until"] = ts + cool * 60
            print(f"[{name}] niedostępne/blokada ({sst['last']}) – pomijam źródło na {cool} min.")
        elif streak == 0:
            sst["blocked_runs"] = 0

    shops = ecfg["shops"]
    if shops["enabled"] and ts - state["shops_last"] >= shops["interval_min"] * 60 - 120:      # sklepy: raz na godzinę
        sc = ShopScanner(shops, ecfg["http"], cfg, ROOT)
        new = sc.discover(state, ts)
        if new:
            state["daily"].setdefault("new_shops", []).extend(new)
        offers = sc.scan(state, ts, scanner.get_rates(cfg))
        state["shops_last"] = ts
        funnel["sklepy_produktow"] = state["shopstat"]["products"]
        print(f"Sklepy: {state['shopstat']['scanned']}/{state['shopstat']['working']} działa, ofert do oceny: {len(offers)}, nowe: {len(new)}")
        for o in offers:                                # oferty sklepowe: tylko kandydaci (nie wchodzą do próbki wyceny)
            p = pipeline.prepare(o, cat, funnel)
            if p:
                prepared.append(p)

    found = []
    for p in prepared:
        a = pipeline.evaluate(p, pool_entries(state, p["model"]["id"], ts, ecfg), cat, ecfg, state, funnel)
        if a:
            found.append(a)
    found.sort(key=lambda a: -a["profit"])

    sent = 0
    d = state["daily"]
    for a in found[:ecfg["max_alerts_per_run"]]:
        if tg.send(al.format_alert(a, ecfg), photo=a["image"], buttons=al.buttons(a), silent=not a["loud"]):
            state["alerts"][a["key"]] = {"price": a["price"], "ts": ts}
            sent += 1
            top = d.setdefault("top", [])
            top.append({"name": a["model"]["name"], "price": a["price"], "profit": a["profit"], "roi": a["roi"], "url": a["url"]})
            d["top"] = sorted(top, key=lambda t: -t["profit"])[:5]
    if len(found) > ecfg["max_alerts_per_run"]:
        tg.send(f"ℹ️ Jeszcze {len(found) - ecfg['max_alerts_per_run']} okazji czeka – pokażę w kolejnym skanie.", silent=True)

    state["alerts"] = {k: v for k, v in state["alerts"].items() if ts - v["ts"] < 14 * 86400}
    state["comps"] = {mid: {s: c for s, c in v.items() if ts - c["ts"] < 86400} for mid, v in state["comps"].items()}
    state["last_funnel"], state["last_scan"] = funnel, ts
    d["scans"], d["alerts"] = d.get("scans", 0) + 1, d.get("alerts", 0) + sent
    df = d.setdefault("funnel", {})
    for k, v in funnel.items():
        df[k] = df.get(k, 0) + v
    print("Lejek:", ", ".join(f"{k}={funnel[k]}" for k in FUNNEL_ORDER if k in funnel))
    print(f"Zapytań HTTP: {http.requests}, alertów: {sent}")

    if state["last_summary"] != today and datetime.now(timezone.utc).hour >= ecfg["daily_report_hour_utc"] and not args.no_summary:
        tg.send(daily_report(state, ecfg), silent=True)
        state["last_summary"], state["daily"] = today, {}
        for s in state["sources"].values():
            s.update(ok=0, err=0, offers=0)
    if not args.no_save:
        save_estate(args.state, state)
    return {"alerts": found, "sent": sent, "state": state}


# ----------------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="elektronika")
    ap.add_argument("--state", default=str(ROOT / "state-elektronika.json"))
    ap.add_argument("--dry-run", action="store_true", help="nie wysyłaj na Telegram, tylko wypisz")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--loop", action="store_true", help="skanuj w pętli (GitHub Actions)")
    ap.add_argument("--interval", type=float, default=15)
    ap.add_argument("--max-minutes", type=float, default=335)
    ap.add_argument("--get-chat-id", action="store_true", help="wypisz chat_id czatów, które pisały do bota")
    ap.add_argument("--test-telegram", action="store_true")
    args = ap.parse_args(argv)
    if args.get_chat_id:
        r = scanner.tg_call("getUpdates", {}, Tg().token)
        for u in (r.json().get("result", []) if r is not None and r.status_code == 200 else []):
            c = (u.get("message") or {}).get("chat")
            if c:
                print("chat_id:", c["id"], "|", c.get("title") or c.get("first_name", ""))
        return
    if args.test_telegram:
        tg = Tg()
        if tg.dry:
            print("Brak ELEKTRONIKA_TELEGRAM_CHAT_ID albo tokenu – nic nie wysłano.")
            sys.exit(1)
        sys.exit(0 if tg.send("✅ Elektronika: połączenie z Telegramem działa.") else 1)
    if args.loop:
        scanner.loop(args, runner=run, branch=BRANCH, between=wait_with_commands)
    else:
        run(args)

"""Pomocnik Google v17 (najpierw kod producenta, potem zdjecie w Google Lens):
wybiera oferty Nike/Jordan/adidas do weryfikacji cen w polskich sklepach,
raportuje pokrycie i pewność (--status) oraz scala wyniki do data/lens_live.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote, quote_plus

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scanner import engine7, match7, value7, resell_radar

_HERO_BRANDS = {"Nike", "Jordan", "adidas"}
_STRONG_BRANDS = {"Carhartt WIP", "The North Face", "Levi's", "Tommy Hilfiger", "Lacoste", "Dickies"}
_SLOW_BRANDS = {"Fila", "Ellesse", "Kappa", "Umbro"}      # duzo ofert, slaby popyt: nie moga zapchac kolejki
_CDN_BLOCKED_DOMAINS = {"50style.pl", "sklep.sizeer.com", "jdsports.pl", "butysportowe.pl"}


def _clean_sku(sku: str, brand: str = "") -> str:
    s = str(sku or "").strip().upper()
    if not s or re.fullmatch(r"\d{8,}", s):
        return ""
    if brand and brand in value7.CODES:
        hits = value7.codes(brand, s)
        return s if hits else ""
    return s


def _fmt_sku_query(brand: str, sku: str) -> str:
    s = re.sub(r"[-_ ]+", "", str(sku or "").strip().upper())
    if brand in ("Nike", "Jordan", "Under Armour") and len(s) == 9:
        s = s[:-3] + "-" + s[-3:]
    elif brand == "Puma" and len(s) == 8 and s.isdigit():
        s = s[:-2] + "-" + s[-2:]
    return (brand + " " + s).strip()


def _load_lens(path: Path, now: int) -> dict:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        k: v for k, v in raw.items()
        if isinstance(v, dict) and -300 <= now - int(v.get("stamp") or 0) <= 259200
    }


def _load_combined_items(now: int) -> list[dict]:
    """Oferty ze WSZYSTKICH maszyn. Wczesniej kolejka widziala na komputerze tylko jego wlasny skan."""
    newest: dict[str, dict] = {}
    for folder in (ROOT / "data" / "feeds7", ROOT / "data" / "runtime7" / "feeds7"):
        for p in sorted(folder.glob("*.json")):
            try:
                feed = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(feed, dict) and int(feed.get("stamp") or 0) >= int((newest.get(p.name) or {}).get("stamp") or 0):
                newest[p.name] = feed
    return engine7.combine(list(newest.values()), now)


def own_facts(ids, items: list[dict] | None = None) -> dict:
    """Dane samej oferty (kod producenta, tytul, rodzaj), po ktorych sprawdzamy, czy sklep ma TEN SAM towar."""
    wanted = set(ids)
    if items is None:
        items = _load_combined_items(int(time.time()))
    return {
        it["id"]: dict(
            sku=_clean_sku(it.get("sku") or "", it.get("brand", "")), title=it.get("title", ""),
            garment=it.get("garment", ""), gender=it.get("gender", ""), domain=it.get("domain", ""), brand=it.get("brand", ""),
        ) for it in items if it["id"] in wanted
    }


def _code_of(it: dict) -> str:
    return _clean_sku(it.get("sku") or "", it.get("brand", ""))


def _is_worth_candidate(it: dict) -> bool:
    """Czy oferta zasluguje na sprawdzenie w Google. Nike/Jordan/adidas: kazda odziez z szansa na zysk."""
    if it.get("tier") == "trap" or it.get("lens_trap") or it.get("kit"):
        return False
    if it.get("tier") == "verified":
        return True
    est, hero = it.get("est_mid") or 0, it.get("brand") in _HERO_BRANDS
    good = it.get("est_grade") in ("A", "B")
    if it.get("shoe"):
        return hero and good and est >= 80       # buty tylko przy naprawde duzej okazji
    if hero or it.get("brand") in _STRONG_BRANDS:
        off = 100 * (1 - (it.get("price") or 0) / it["original"]) if it.get("original") else 0
        wearable = not it.get("sizes") or any(str(x).upper() in ("S", "M", "L", "XL") for x in it["sizes"])
        return good or (wearable and (est >= 0 or off >= 45))
    if it.get("source_type") in ("rss", "local") and est >= 30:
        return True
    return good and est >= 35 and (it.get("liquidity") or 0) >= 50


def _has_price(rec: dict | None) -> bool:
    rec = rec or {}
    return bool((rec.get("low") or 0) > 0 or (rec.get("median") or 0) > 0 or rec.get("cheapest_live") or rec.get("live_stores"))


def _code_proof(it: dict, rec: dict) -> bool:
    """Lens zaprowadzil juz do sklepu z tym samym kodem i dostepnym towarem: drugie szukanie nic nie wniesie."""
    return any(x.get("match") == "exact" and x.get("live") for x in rec.get("live_stores") or [] if isinstance(x, dict))


def _next_mode(it: dict, rec: dict | None, now: int, max_age_s: int) -> str:
    """'lens' = Google Lens po zdjeciu, 'code' = Google po kodzie producenta, '' = nic do zrobienia."""
    rec = rec or {}
    img, dom = (it.get("image") or "").strip(), (it.get("domain") or "").lower()
    can_lens = img.startswith("https://") and dom not in _CDN_BLOCKED_DOMAINS
    code_at, lens_at = int(rec.get("code_try") or 0), int(rec.get("lens_try") or 0)
    if not code_at and not lens_at and rec and rec.get("source") != "code":
        lens_at = int(rec.get("stamp") or 0)     # rekordy sprzed v17
    # Zdjecie pokazuje ten sam ciuch w innych sklepach razem z cena, wiec idzie pierwsze. Kod potwierdza potem wynik.
    if can_lens and now - lens_at >= max_age_s:
        return "lens"
    if _code_of(it) and now - code_at >= max_age_s and not _code_proof(it, rec):
        return "code"
    return ""


def _share_code_tries(items: list[dict], existing: dict) -> dict:
    """Jedno szukanie po kodzie sluzy wszystkim sklepom z tym samym towarem."""
    out = {}
    for it in items:
        rec = existing.get(it["id"])
        if rec and rec.get("source") == "code" and _code_of(it):
            key = (it.get("brand"), _code_of(it))
            if int(rec.get("code_try") or 0) > int((out.get(key) or {}).get("code_try") or 0):
                out[key] = rec
    return out


def _record_for(it: dict, existing: dict, by_code: dict) -> dict | None:
    rec, shared = existing.get(it["id"]), by_code.get((it.get("brand"), _code_of(it))) if _code_of(it) else None
    if shared and int(shared.get("code_try") or 0) > int((rec or {}).get("code_try") or 0):
        if rec and _has_price(rec) and not _has_price(shared):
            return dict(rec, code_try=shared["code_try"])
        return shared
    return rec


def coverage_status(max_age_s: int = 86400) -> dict:
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    engine7.merge_previews(existing, _load_lens(ROOT / "data/runtime7/auto_prices.json", now), now)
    items = _load_combined_items(now)
    by_code = _share_code_tries(items, existing)
    worth = [it for it in items if _is_worth_candidate(it)]
    groups = {
        "nike_adidas_retail": lambda it: it.get("brand") in _HERO_BRANDS and it.get("source_type") != "local",
        "other_retail": lambda it: it.get("brand") not in _HERO_BRANDS and it.get("source_type") != "local",
        "local": lambda it: it.get("source_type") == "local",
    }
    checked, priced, pending = set(), set(), []
    for it in worth:
        rec = _record_for(it, existing, by_code)
        if rec and now - int(rec.get("stamp") or 0) < 259200:
            checked.add(it["id"])
            if _has_price(rec):
                priced.add(it["id"])
        elif _next_mode(it, rec, now, max_age_s):
            pending.append(dict(id=it["id"], brand=it.get("brand"), domain=it.get("domain"), price=it.get("price"),
                                source_type=it.get("source_type", "store"), title=it.get("title", "")[:50]))
    out = {}
    for name, rule in groups.items():
        mine = [it["id"] for it in worth if rule(it)]
        out[name + "_total"] = len(mine)
        out[name + "_verified"] = sum(1 for i in mine if i in priced)
    tiers = {t: sum(1 for it in items if it.get("tier") == t) for t in ("verified", "thin", "trap", "guess")}
    return dict(
        out, worth_total=len(worth), worth_checked=len(checked), worth_verified=len(priced), worth_pending=len(pending),
        coverage_pct=round(100 * len(checked) / len(worth), 1) if worth else 100.0,
        lens_db_total=len(existing),
        deals_verified=tiers["verified"], deals_by_code=sum(1 for it in items if it.get("tier") == "verified" and it.get("proof") == "code"),
        deals_thin=tiers["thin"], traps_caught=tiers["trap"], not_checked=tiers["guess"],
        last_check=max((int(v.get("stamp") or 0) for v in existing.values()), default=0),
        pending_sample=pending[:15],
    )


def _mix(queue: list) -> list:
    """Na kazde dwie oferty Nike/Jordan/adidas jedna innej marki. Marki o slabym popycie na koncu."""
    hero = [x for x in queue if x[2].get("brand") in _HERO_BRANDS]
    slow = [x for x in queue if x[2].get("brand") in _SLOW_BRANDS]
    rest = [x for x in queue if x[2].get("brand") not in _HERO_BRANDS | _SLOW_BRANDS]
    out = []
    while hero and rest:
        out += hero[:2] + rest[:1]
        hero, rest = hero[2:], rest[1:]
    return out + hero + rest + slow


def pick_candidates(top_n: int = 24, max_age_s: int = 86400, upgrade_noisy: bool = False, need_live_stores: bool = False) -> list[dict]:
    """Kolejka do sprawdzenia: najpierw Nike/Jordan/adidas ze sklepow, od najwiekszej szansy na zysk.
    Kazda oferta idzie najpierw do Google Lens po zdjeciu, a oferta z kodem producenta potem takze po kodzie.
    Parametry upgrade_noisy i need_live_stores zostaly dla zgodnosci ze starszymi instrukcjami rutyny."""
    now = int(time.time())
    existing = _load_lens(ROOT / "data" / "lens_live.json", now)
    engine7.merge_previews(existing, _load_lens(ROOT / "data/runtime7/auto_prices.json", now), now)
    items = _load_combined_items(now)
    by_code = _share_code_tries(items, existing)
    queue = []
    for it in items:
        flip = resell_radar.assess(it, now)
        if it.get("is_risky") or not (flip or _is_worth_candidate(it)):
            continue
        rec = _record_for(it, existing, by_code)
        mode = _next_mode(it, rec, now, max_age_s)
        if not mode:
            continue
        hero = it.get("brand") in _HERO_BRANDS
        # Find unpriced bargains across all brands before refreshing generic hits.
        queue.append(((
            0 if flip and flip["level"] == "research" else 1 if flip else 2,
            -(flip or {}).get("priority", 0),
            0 if hero and it.get("source_type") != "local" else (1 if hero else 2),
            1 if _has_price(rec) else 0,
            -((it.get("est_mid") or 0) + (20 if it.get("est_grade") in ("A", "B") else 0) ),
        ), mode, it))
    queue.sort(key=lambda x: x[0])
    cands, seen = [], set()
    for _, mode, it in _mix(queue):
        brand, dom, sku = it.get("brand", ""), (it.get("domain") or "").lower(), _code_of(it)
        img = (it.get("image") or "").strip()
        sku_q = _fmt_sku_query(brand, sku) if sku else ""
        # Jeden wariant kolorystyczny tylko raz. Różne kolory miewają różne ceny.
        token = mode + "|" + (brand + match7.norm_code(sku) if mode == "code" else img)
        if token in seen:
            continue
        seen.add(token)
        url = ("https://www.google.com/search?hl=pl&gl=pl&q=" + quote_plus(sku_q + " cena") if mode == "code"
               else "https://lens.google.com/uploadbyurl?url=" + quote(img, safe="") + "&hl=pl")
        cands.append(dict(
            key=it["id"], mode=mode, url=url, brand=brand, domain=dom, sku=sku,
            garment=it.get("garment") or value7.garment_of(it.get("title", ""), "", "footwear" if it.get("shoe") else "apparel"),
            price=it.get("price"), source_type=it.get("source_type", "store"), title=it.get("title", "")[:160], gender=it.get("gender", ""),
        ))
        if len(cands) >= top_n:
            break
    return cands


def merge_record(old: dict | None, new: dict, now: int) -> dict:
    """Puste szukanie nie kasuje wczesniejszej ceny, a zdjecie nie zastepuje ceny znalezionej po kodzie."""
    old = old or {}
    field = "code_try" if new.get("source") == "code" else "lens_try"
    tries = {k: int(old[k]) for k in ("code_try", "lens_try") if old.get(k)}
    if old and not tries and old.get("source") != "code":
        tries["lens_try"] = int(old.get("stamp") or 0)
    tries[field] = now
    by_code = old.get("source") == "code" and _has_price(old)
    # A fresh SKU result supersedes a visual estimate but its merchant list remains useful.
    visual = old.get("visual") if by_code else old
    if by_code and field == "lens_try" and new.get("stores"):
        return dict(old, visual=dict(stamp=now, stores=new["stores"][:12]), **tries)
    if field == "code_try" and visual and visual.get("stores") and _has_price(new):
        new = dict(new, visual=dict(stamp=visual.get("stamp"), stores=visual["stores"][:12]))
    if _has_price(old) and (not _has_price(new) or (by_code and field == "lens_try")):
        return dict(old, **tries)
    return dict(new, stamp=now, **tries)


def merge_results(payload_json: str, check_stores: bool = True) -> int:
    now = int(time.time())
    lens_path = ROOT / "data" / "lens_live.json"
    existing = _load_lens(lens_path, now)
    incoming = {k: v for k, v in json.loads(payload_json).items() if isinstance(v, dict) and not v.get("captcha")}
    if check_stores and any(v.get("matched_urls") for v in incoming.values()):
        from scripts import lens_store_checker
        incoming = lens_store_checker.enrich_payload(incoming, own_facts(incoming))
    for k, v in incoming.items():
        if v.get("sku"):
            v["sku"] = _clean_sku(v["sku"], v.get("brand", ""))
        existing[k] = merge_record(existing.get(k), v, now)
    engine7.write_json(lens_path, existing)
    return len(incoming)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", type=int, default=0)
    ap.add_argument("--upgrade-noisy", action="store_true")
    ap.add_argument("--need-live-stores", action="store_true")
    ap.add_argument("--no-store-check", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--merge", type=str, default="")
    ap.add_argument("--merge-file", type=str, default="")
    args = ap.parse_args()
    if args.status:
        print(json.dumps(coverage_status(), ensure_ascii=False, indent=2))
    elif args.pick:
        print(json.dumps(pick_candidates(args.pick, upgrade_noisy=args.upgrade_noisy, need_live_stores=args.need_live_stores), ensure_ascii=False, indent=2))
    elif args.merge_file:
        raw = Path(args.merge_file).read_text(encoding="utf-8")
        print(json.dumps({"merged": merge_results(raw, check_stores=not args.no_store_check)}))
    elif args.merge:
        print(json.dumps({"merged": merge_results(args.merge, check_stores=not args.no_store_check)}))
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

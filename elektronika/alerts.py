"""Poziom i treść alertu Telegram (HTML)."""
import html

SOURCE_NAMES = {"vinted": "Vinted", "olx": "OLX", "allegro_lokalnie": "Allegro Lokalnie",
                "sklep_pl": "sklep (PL)", "sklep_eu": "sklep (UE)"}
LOUD, QUIET = "🔴", "🔕"


def is_loud(a, ecfg):
    """Głośny: zysk ≥ loud_profit_pln albo wysoka pewność (duża próbka tego samego stanu, stan „nowy” podany przez
    źródło) z ROI ≥ loud_high_confidence_roi. Podejrzanie tanie i tryb naprawy: zawsze cichy (chyba że repair_mode.alert_loud)."""
    if a.get("suspicious"):
        return False
    if a.get("repair") and not ecfg["repair_mode"]["alert_loud"]:
        return False
    return bool(a["profit"] >= ecfg["loud_profit_pln"] or
                (a["high_confidence"] and a["roi"] >= ecfg["loud_high_confidence_roi"]))


def high_confidence(a, ecfg):
    v = ecfg["valuation"]
    return bool(a["sample_n"] >= v["high_confidence_sample"] and not a["mixed"] and a["cond_explicit"]
                and not a.get("capped") and not a.get("suspicious") and not a.get("repair"))


def stars(seller):
    r = seller.get("rating")
    if r is None:
        return None
    n = seller.get("reviews")
    return f"⭐ {r:.1f}/5" + (f" ({n} opinii)" if n else "")


def format_alert(a, ecfg):
    e = html.escape
    loud = is_loud(a, ecfg)
    icon = LOUD if loud else QUIET
    kind = "Okazja do naprawy" if a.get("repair") else ("Okazja" if loud else "Okazja (cicha)")
    lines = [f"{icon} <b>{kind}</b> · {e(a['model']['name'])}", f"<b>{e(a['title'][:100])}</b>"]
    cost_note = []
    if a["fee"]:
        cost_note.append(f"opłata ~{a['fee']:.0f} zł")
    if a["ship"]:
        cost_note.append(f"wysyłka ~{a['ship']:.0f} zł")
    lines.append(f"💰 Cena zakupu: <b>{a['price']:.0f} zł</b>" + (f" (+ {', '.join(cost_note)})" if cost_note else ""))
    note = " – próbka mieszana (nowe + używane), niższa pewność" if a["mixed"] else ""
    note += " – wycena ucięta do ceny referencyjnej" if a.get("capped") else ""
    lines.append(f"📈 Wycena: <b>{a['sale']:.0f} zł</b> (mediana {a['median']:.0f} zł × {ecfg['valuation']['haircut']}, "
                 f"{a['sample_n']} ofert{note})")
    lines.append(f"✅ Zysk: <b>{a['profit']:.0f} zł</b> · ROI {a['roi'] * 100:.0f}%")
    if a.get("repair"):
        r = a["repair"]
        lines.append(f"🔧 Tryb naprawy: {e(r['label'])} – szac. koszt naprawy <b>{r['cost_pln']:.0f} zł</b> (wliczony w zysk)")
    where = " · ".join(x for x in (a.get("city"), a.get("shipping")) if x)
    lines.append(f"📍 {e(where) if where else 'lokalizacja nieznana'} · {SOURCE_NAMES.get(a['source'], a['source'])}")
    seller = a.get("seller") or {}
    st = stars(seller)
    if seller.get("name") or st:
        lines.append("👤 " + " · ".join(x for x in (e(seller["name"]) if seller.get("name") else None, st) if x))
    lines.append(f"🏷️ Stan: {'nowy' if a['cond'] == 'new' else a['cond']}" +
                 (" (wg opisu sprzedawcy)" if not a["cond_explicit"] else ""))
    if a.get("suspicious"):
        lines.append(f"⚠️ <b>Podejrzanie tanio</b> (−{(1 - a['price'] / a['median']) * 100:.0f}% vs mediana) – ryzyko oszustwa/podróbki. "
                     "Płać tylko przez platformę (Vinted/OLX Dostawa), nie przelewem poza nią.")
    return "\n".join(lines)


def buttons(a):
    return [[("🛒 Otwórz ofertę", a["url"])]]

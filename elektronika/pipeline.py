"""Potok oceny ofert (bez sieci): klasyfikacja → filtry → wycena → zysk → poziom alertu. Lejek liczy odpadnięcia."""
import scanner

from . import valuation
from .alerts import high_confidence, is_loud


def bump(funnel, key, n=1):
    funnel[key] = funnel.get(key, 0) + n


def prepare(offer, cat, funnel):
    """Klasyfikacja oferty: model, twarde wykluczenia (podróbki, akcesoria), stan. None = odpada (z licznikiem)."""
    bump(funnel, "ofert")
    found = cat.match(offer["title"])
    if not found:
        bump(funnel, "bez_modelu")
        return None
    model, kw = found
    flags = cat.classify_text(offer["title"], offer["desc"])
    if flags["fake"]:
        bump(funnel, "wykluczone_podrobki_blokady")
        return None
    if flags["accessory"]:
        bump(funnel, "wykluczone_akcesoria")
        return None
    bump(funnel, "dopasowane_do_modelu")
    return {"offer": offer, "model": model, "kw": kw, "damaged": flags["damaged"], "nt": flags["nt"], "nd": flags["nd"],
            "cond": cat.condition(offer["condition_raw"], flags["nt"], flags["nd"])}


def pool_entry(p):
    """Wpis do próbki wyceny: aktywna, niepodrobiona, niezepsuta oferta tego modelu (każdy stan, każda cena)."""
    return None if p["damaged"] else [round(p["offer"]["price"], 2), p["cond"]]


def evaluate(p, entries, cat, ecfg, state, funnel):
    """Alert (dict) albo None. `entries` – próbka cen modelu [(cena, stan), …] ze wszystkich źródeł."""
    o, model = p["offer"], p["model"]
    cond_cfg, rm = ecfg["condition"], ecfg["repair_mode"]
    repair = None
    if p["damaged"]:
        if not rm["enabled"]:
            bump(funnel, "wykluczone_uszkodzone")
            return None
        repair = cat.repair_issue(model, p["nt"], p["nd"])
        if not repair:
            bump(funnel, "uszkodzone_nienaprawialne")
            return None
        bump(funnel, "kandydaci_do_naprawy")
    elif cond_cfg["require_new"] and p["cond"] != "new":
        bump(funnel, "stan_nie_nowy" if p["cond"] == "used" else "stan_nieznany")
        if p["cond"] == "used" or cond_cfg["unknown_policy"] == "reject":
            return None
    bump(funnel, "stan_ok")

    max_buy = min(model["max_buy_pln"], ecfg["max_buy_pln"])
    if o["price"] < ecfg["min_price_pln"]:
        bump(funnel, "cena_za_niska")
        return None
    if o["price"] > max_buy:
        bump(funnel, "cena_ponad_max")
        return None
    bump(funnel, "cena_ok")

    rating = o["seller"].get("rating")
    if ecfg["min_seller_rating"] and rating is not None and rating < ecfg["min_seller_rating"]:
        bump(funnel, "ocena_sprzedawcy_niska")
        return None
    if not scanner.dedupe(o, state):
        bump(funnel, "juz_wyslane")
        return None

    est = valuation.estimate(entries, ecfg["valuation"], model["ref_price_pln"])
    if not est:
        bump(funnel, "brak_probki_5_ofert")
        return None
    bump(funnel, "wycena_ok")
    if repair and o["price"] > rm["max_price_ratio"] * est["median"]:
        bump(funnel, "naprawa_za_droga")
        return None
    pr = valuation.profit(o["price"], o["source"], est, ecfg, repair["cost_pln"] if repair else 0.0)
    if pr["profit"] < ecfg["min_profit_pln"]:
        bump(funnel, "zysk_za_maly")
        return None
    if pr["roi"] < ecfg["min_roi"]:
        bump(funnel, "roi_za_maly")
        return None
    sus = valuation.suspicious(o["price"], est["median"], ecfg)
    a = {"key": o["key"], "model": model, "title": o["title"], "price": o["price"], "url": o["url"], "image": o["image"],
         "source": o["source"], "city": o["city"], "shipping": o["shipping"], "seller": o["seller"],
         "cond": p["cond"] if not repair else "uszkodzony", "cond_explicit": bool(o["condition_raw"]) and p["cond"] == "new",
         "fee": pr["fee"], "ship": pr["ship"], "profit": pr["profit"], "roi": pr["roi"],
         "sale": est["sale"], "median": est["median"], "sample_n": est["n"], "mixed": est["mixed"], "capped": est["capped"],
         "repair": repair, "suspicious": sus}
    a["high_confidence"] = high_confidence(a, ecfg)
    a["loud"] = is_loud(a, ecfg)
    bump(funnel, "podejrzanie_tanio" if sus else ("alert_glosny" if a["loud"] else "alert_cichy"))
    return a

"""Filtry v3 - serce skanera. Tylko to, co daje realny zarobek.

Zasady (zatwierdzone przez Oskara):
- zysk min. 50 zl PO kosztach: (mediana Vinted * 0.90) - (cena + wysylka)
- max cena 150 zl ciuchy / 200 zl buty, max koszt calkowity 250 zl
- mnoznik min. 1.5 (mediana Vinted / koszt calkowity)
- filtr popytu: alert resale TYLKO przy >=3 ofertach na Vinted.
  0-2 oferty = brak popytu = brak alertu, bez wzgledu na cene.
  To ucina obscure buty Nike, ktorych nie ma nawet na Vinted.
- buty max 30% alertow (poza bledami cenowymi)
- blad cenowy / mega deal (znizka >=60%) moze wyjsc bez Vinted, ale oznaczony.
  Gdy dane z Vinted SA (lokalnie), to one rozstrzygaja - takze przy -80%.
- bez Vinted zysk 50 zl musi byc mozliwy chocby teoretycznie: sprzedaz po
  medianie innych sklepow (gdy jest) albo po cenie katalogowej, minus 10%.
"""
from __future__ import annotations

from ..models import Offer

RESALE_HAIRCUT = 0.90  # margines na negocjacje / nizsza cene / oplaty


def net_resale_pln(vinted_median_pln: float | None) -> float | None:
    if vinted_median_pln is None:
        return None
    return round(vinted_median_pln * RESALE_HAIRCUT, 2)


def profit_pln(offer: Offer, vinted_median_pln: float | None) -> float | None:
    net = net_resale_pln(vinted_median_pln)
    if net is None:
        return None
    return round(net - offer.total_cost_pln, 2)


def passes_price_caps(offer: Offer, rules: dict) -> bool:
    caps = rules["max_price_pln"]
    cap = caps["footwear"] if offer.category == "footwear" else caps["apparel"]
    if offer.price_pln > cap:
        return False
    return offer.total_cost_pln <= rules["max_total_cost_pln"]


def passes_price_error_caps(offer: Offer, rules: dict) -> bool:
    """Podwyzszony limit ceny wylacznie dla duzych bledow cenowych (np. kurtka 1400 -> 260 zl)."""
    pe_caps = rules.get("price_error_max_price_pln") or {"apparel": 450.0, "footwear": 500.0}
    cap = float(pe_caps.get("footwear", 500.0) if offer.category == "footwear" else pe_caps.get("apparel", 450.0))
    if offer.price_pln > cap:
        return False
    max_total = float(rules.get("price_error_max_total_cost_pln", 550.0))
    return offer.total_cost_pln <= max_total


def is_high_ticket_price_error(offer: Offer, rules: dict) -> bool:
    pe_bypass = float(rules.get("price_error_bypass_min_discount_pct", 75.0))
    return offer.discount_pct >= pe_bypass and passes_price_error_caps(offer, rules)


def _mult(value: float, offer: Offer) -> float:
    return round(value / offer.total_cost_pln, 2) if offer.total_cost_pln else 0.0


def classify(offer: Offer, vinted_median: float | None, vinted_offers: int,
             market_median: float | None, market_stores: int,
             watchlist_match: str, rules: dict, mode: str) -> tuple[str, float, float, bool, str]:
    """Zwraca (tier, profit, multiplier, verified, note).
    tier: VERIFIED | PRICE_ERROR | MEGA_DEAL | MARKET | '' (odrzucenie).
    profit/multiplier = 0 znaczy "nieznany" (brak danych do wyceny)."""
    if not passes_price_caps(offer, rules) and not is_high_ticket_price_error(offer, rules):
        return "", 0.0, 0.0, False, "powyzej limitu ceny"
    disc = offer.discount_pct
    min_profit = rules["min_profit_pln"]
    min_mult = rules["min_resale_multiplier"]

    # 0. Sa dane z Vinted -> Vinted rozstrzyga, takze przy znizkach 60-80%+.
    # Test lokalny 9.12.2026: "mega deale" Sambae (koszt 151 zl, mediana Vinted
    # 163 zl), Air Force 1 LV8 (koszt 156 zl, mediana 190 zl) i Campus 80s
    # (1 oferta na Vinted) przechodzily mimo braku zysku albo popytu, bo regula
    # znizki byla sprawdzana przed Vinted. Zysk min. 50 zl obowiazuje zawsze,
    # gdy da sie go policzyc. Bez danych Vinted (chmura) zostaja reguly 1-3.
    if vinted_median is not None:
        return _classify_vinted(
            offer, vinted_median, vinted_offers, watchlist_match, rules,
            market_median=market_median, market_stores=market_stores,
        )

    has_market = market_median is not None and market_stores >= 2
    # Gorna granica zysku bez Vinted. Uzywany towar na Vinted rzadko idzie
    # drozej niz w sklepach, wiec: sprzedaz po medianie innych sklepow (gdy
    # jest), inaczej po cenie katalogowej, minus 10%. Jesli nawet wtedy zysk
    # < 50 zl (tania rzecz + droga wysylka z UE), to alert nie ma sensu.
    ref = market_median if has_market else offer.original_price_pln
    ref_name = "mediana sklepow" if has_market else "cena katalogowa"
    if ref:
        ceiling = round(ref * RESALE_HAIRCUT - offer.total_cost_pln, 2)
        if ceiling < min_profit:
            return "", 0.0, 0.0, False, (
                "za maly zysk nawet przy sprzedazy po %s %.0f zl (max %.0f zl po kosztach)"
                % (ref_name, ref, ceiling))
    m_profit = round(market_median * RESALE_HAIRCUT - offer.total_cost_pln, 2) if has_market else 0.0
    m_mult = _mult(market_median, offer) if has_market else 0.0

    omnibus_note = ""
    # 1. Blad cenowy: TYLKO ekstremalna znizka. W outletach -70% to norma
    # (zawyzone ceny "statt"), nie blad - stad prog 80%.
    # ALE: sama znizka to za malo. Test na zywo 9.12.2026 (50 sklepow):
    # 8 z 9 deali to byly "bledy" -80-88% na koszulkach bramkarskich,
    # trykotach zapaśniczych i spodenkach druzynowych - towar, ktorego
    # nikt nie chce i nie ma na Vinted. Dlatego PRICE_ERROR wymaga
    # tez sygnalu popytu: popularny model z watchlisty, mediana rynkowa
    # z >=2 sklepow albo oferty na Vinted. Bez popytu to nie okazja,
    # tylko wyprzedaz martwego towaru.
    pe = rules["price_error_discount_pct"]
    if disc >= pe:
        has_demand = bool(watchlist_match) or has_market or vinted_offers >= 3
        if not has_demand:
            return "", 0.0, 0.0, False, "znizka %.0f%%, ale brak popytu (niepopularny model, brak ofert na Vinted)" % disc
        if has_market and m_mult < min_mult:
            return "", m_profit, m_mult, False, (
                "znizka %.0f%%, ale inne sklepy sprzedaja po %.0f zl (mnoznik %.2f)" % (disc, market_median, m_mult))
        real = offer.real_discount_pct
        if real >= pe:
            note = "mozliwy blad cenowy: znizka %.0f%%, sprawdz przed kupnem" % disc
            if has_market:
                note += "; mediana %d sklepow %.0f zl" % (market_stores, market_median)
            return "PRICE_ERROR", m_profit, m_mult, False, note
        # Omnibus: najnizsza cena z 30 dni byla juz niska - to nie nagly blad,
        # tylko dluga wyprzedaz. Sprawdzamy dalej jako mega okazje.
        omnibus_note = "; najnizsza cena z 30 dni %.0f zl (realnie -%.0f%%)" % (offer.omnibus_pln or 0, real)

    # 2. Mega deal: gleboka znizka + (popularny model LUB potwierdzenie rynkiem).
    # Sama znizka bez popytu to za malo - tak wlasnie powstawaly slabe oferty w v2.
    if disc >= rules["mega_deal_discount_pct"]:
        if has_market:
            if m_profit >= min_profit and m_mult >= min_mult:
                note = "mega deal: znizka %.0f%%, mediana %d sklepow %.0f zl" % (disc, market_stores, market_median)
                if watchlist_match:
                    note += "; popularny model: " + watchlist_match
                return "MEGA_DEAL", m_profit, m_mult, False, note + omnibus_note
        elif watchlist_match and mode == "cloud":
            return "MEGA_DEAL", 0.0, 0.0, False, (
                "mega deal: znizka %.0f%%, popularny model: %s - sprawdz Vinted przed kupnem"
                % (disc, watchlist_match)) + omnibus_note

    # Chmura wysyla TYLKO bledy cenowe (>=80%) i mega okazje (>=60%).
    if mode == "cloud":
        return "", 0.0, 0.0, False, "chmura: tylko bledy cenowe >=80% i mega okazje >=60%"

    # 3. Lokalnie bez danych Vinted (blokada/limit): tylko gdy ten sam produkt
    # jest drozszy w >=3 innych sklepach.
    if has_market and market_stores >= 3:
        if m_profit >= min_profit and m_mult >= min_mult:
            return "MARKET", m_profit, m_mult, False, "bez Vinted: mediana z %d sklepow %.0f zl - sprawdz Vinted przed kupnem" % (market_stores, market_median)
    return "", 0.0, 0.0, False, "brak weryfikacji (brak Vinted i brak mediany rynkowej)"


def _classify_vinted(offer: Offer, vinted_median: float, vinted_offers: int,
                     watchlist_match: str, rules: dict,
                     market_median: float | None = None,
                     market_stores: int = 0) -> tuple[str, float, float, bool, str]:
    """Resale zweryfikowany Vinted (w praktyce lokalnie).
    Jesli >=2 inne sklepy sprzedaja ten sam model taniej niz mediana Vinted,
    sufitem wyceny odsprzedazy jest mediana sklepow (nikt nie zaplaci drozej na Vinted)."""
    if vinted_offers < rules["min_vinted_offers"]:
        return "", 0.0, 0.0, False, "brak popytu: tylko %d ofert na Vinted" % vinted_offers
    has_lower_market = (
        market_median is not None and market_stores >= 2 and market_median < vinted_median
    )
    eff_ref = market_median if has_lower_market else vinted_median
    p = profit_pln(offer, eff_ref)
    mult = _mult(eff_ref, offer)
    if p is not None and p >= rules["min_profit_pln"] and mult >= rules["min_resale_multiplier"]:
        note = "zweryfikowane Vinted: mediana %.0f zl (%d ofert)" % (vinted_median, vinted_offers)
        if has_lower_market:
            note += "; ograniczone mediana %d sklepow %.0f zl" % (market_stores, market_median)
        if watchlist_match:
            note += "; popularny model: " + watchlist_match
        return "VERIFIED", p, mult, True, note
    if has_lower_market:
        return "", p or 0.0, mult, False, (
            "za maly zysk po ograniczeniu mediana %d sklepow %.0f zl (Vinted %.0f zl, zysk %.0f zl)"
            % (market_stores, market_median, vinted_median, p or 0.0)
        )
    return "", p or 0.0, mult, False, "za maly zysk po Vinted (%.0f zl)" % (p or 0.0)


def footwear_cap(apparel_count: int, max_share: float) -> int | None:
    """Ile butow (poza bledami cenowymi) moze wyjsc obok `apparel_count`
    alertow z odzieza, zeby buty byly max `max_share` wszystkich alertow
    (7 ciuchow -> 3 buty = 30%). Oryginal v3 liczyl round(wszystkie deale
    * 0.3), razem z butami, wiec przy 7 ciuchach i 6 butach puszczal 4 buty
    (36%). Bez zadnej odziezy: bez limitu (jak w oryginale), bo inaczej
    dobry but nigdy by nie wyszedl."""
    if apparel_count <= 0:
        return None
    if max_share >= 1:
        return None
    return max(1, int(apparel_count * max_share / (1 - max_share) + 1e-9))


def bundle_metrics(offer: Offer, ref_price: float | None) -> tuple[float, float]:
    """(zysk_za_sztuke, mnoznik) przy zamowieniu 2 sztuk z jednego sklepu (wysylka na pol)."""
    if not ref_price or ref_price <= 0:
        return 0.0, 0.0
    cost2 = offer.bundle_2x_cost_pln
    if cost2 <= 0:
        return 0.0, 0.0
    p = round(ref_price * RESALE_HAIRCUT - cost2, 2)
    m = round(ref_price / cost2, 2)
    return p, m


def classify_bundle_2x(offer: Offer, vinted_ref: float | None, vinted_offers: int,
                       market_median: float | None, market_stores: int,
                       watchlist_match: str, rules: dict) -> tuple[float, float, bool, str]:
    """Ocenia, czy oferta ze sklepu z droga wysylka UE (np. >25 zl) staje sie
    oplacalna po rozbiciu wysylki na 2 sztuki. Zwraca (profit, mult, verified, note)."""
    min_ship = float(rules.get("bundle_min_shipping_pln", 25.0))
    if offer.shipping_pln < min_ship:
        return 0.0, 0.0, False, ""
    caps = rules["max_price_pln"]
    cap = caps["footwear"] if offer.category == "footwear" else caps["apparel"]
    # Przy paczce 2 sztuk dopuszczamy cene produktu do limitu (+30 zl dla watchlisty),
    # a koszt jednostkowy z polowa wysylki musi zmiescic sie w max_total_cost_pln.
    allow_price = cap + (30.0 if watchlist_match else 0.0)
    if offer.price_pln > allow_price or offer.bundle_2x_cost_pln > rules["max_total_cost_pln"]:
        return 0.0, 0.0, False, ""
    min_profit = rules["min_profit_pln"]
    min_mult = rules["min_resale_multiplier"]
    if vinted_ref is not None:
        if vinted_offers < rules["min_vinted_offers"]:
            return 0.0, 0.0, False, ""
        has_lower_market = market_median is not None and market_stores >= 2 and market_median < vinted_ref
        eff_ref = market_median if has_lower_market else vinted_ref
        p, m = bundle_metrics(offer, eff_ref)
        bundle_mult = min(min_mult, 1.40)
        if p >= min_profit and m >= bundle_mult:
            note = (f"paczka 2 szt. (wysylka na pol -> koszt {offer.bundle_2x_cost_pln:.0f} zl): "
                    f"Vinted Nowe P25 {vinted_ref:.0f} zl ({vinted_offers} ofert)")
            if has_lower_market:
                note += f"; ograniczone mediana {market_stores} sklepow {market_median:.0f} zl"
            if watchlist_match:
                note += "; popularny model: " + watchlist_match
            return p, m, True, note
        return 0.0, 0.0, False, ""
    has_market = market_median is not None and market_stores >= 2
    if offer.discount_pct >= rules["mega_deal_discount_pct"] and (has_market or watchlist_match):
        if has_market:
            p, m = bundle_metrics(offer, market_median)
            if p >= min_profit and m >= min_mult:
                note = (f"paczka 2 szt.: znizka {offer.discount_pct:.0f}%, "
                        f"mediana {market_stores} sklepow {market_median:.0f} zl")
                return p, m, False, note
        elif watchlist_match:
            ref = offer.original_price_pln or 0.0
            if ref * RESALE_HAIRCUT - offer.bundle_2x_cost_pln >= min_profit:
                return 0.0, 0.0, False, (
                    f"paczka 2 szt.: znizka {offer.discount_pct:.0f}%, {watchlist_match} - sprawdz Vinted")
    return 0.0, 0.0, False, ""


def classify_near_miss(offer: Offer, vinted_ref: float | None, vinted_offers: int,
                       market_median: float | None, market_stores: int,
                       watchlist_match: str, rules: dict) -> tuple[float, float, bool, str]:
    """Oferty do zakladki 'Prawie okazje' w Kokpicie (NIE wysylane na Telegram):
    1) zweryfikowane Vinted z zyskiem 25-49 zl (z kodem -10% lub 2 szt. wchodza na +50 zl),
    2) hity z Watchlisty przecenione >=45% do 360 zl z realnym zyskiem >=60 zl."""
    min_near = float(rules.get("near_miss_min_profit_pln", 25.0))
    wl_max = float(rules.get("near_miss_watchlist_max_price_pln", 360.0))
    min_off = int(rules.get("min_vinted_offers", 3))
    if vinted_ref is not None and vinted_offers >= min_off:
        p = profit_pln(offer, vinted_ref) or 0.0
        m = _mult(vinted_ref, offer)
        bp, bm = bundle_metrics(offer, vinted_ref) if offer.shipping_pln >= float(rules.get("bundle_min_shipping_pln", 25.0)) else (0.0, 0.0)
        best_p, best_m = (bp, bm) if bp > p else (p, m)
        # Wariant 1: miesci sie w limicie ceny, ale brakuje do 50 zl zysku lub 1.5x
        if passes_price_caps(offer, rules) and best_p >= min_near:
            extra_txt = f" (przy 2 szt. +{bp:.0f} zl)" if bp > p + 10 else ""
            note = f"blisko progu{extra_txt}: Vinted Nowe P25 {vinted_ref:.0f} zl ({vinted_offers} ofert)"
            return best_p, best_m, True, note
        # Wariant 2: drozszy hit z Watchlisty (np. NB 1906R, AF1 LX, kurtka TNF/Carhartt)
        if watchlist_match and offer.price_pln <= wl_max and offer.discount_pct >= 45.0:
            if best_p >= 50.0 and best_m >= 1.30:
                extra_txt = f" (przy 2 szt. +{bp:.0f} zl)" if bp > p + 10 else ""
                note = f"hit z Watchlisty powyzej limitu {rules['max_total_cost_pln']:.0f} zl{extra_txt}: Vinted Nowe P25 {vinted_ref:.0f} zl ({vinted_offers} ofert)"
                return best_p, best_m, True, note
    elif watchlist_match and offer.price_pln <= wl_max and offer.discount_pct >= 55.0:
        if market_median and market_stores >= 2:
            p = round(market_median * RESALE_HAIRCUT - offer.total_cost_pln, 2)
            m = _mult(market_median, offer)
            if p >= 60.0 and m >= 1.35:
                note = f"hit z Watchlisty (-{offer.discount_pct:.0f}%): mediana {market_stores} sklepow {market_median:.0f} zl - sprawdz Vinted"
                return p, m, False, note
    return 0.0, 0.0, False, ""


def passes_code_candidate(offer: Offer, watchlist_match: str, rules: dict) -> bool:
    """Czy oferta posiada aktywny kod/rabat koszykowy wykryty na zywo w sklepie,
    ktory miesci ja w budzecie resellera."""
    if not offer.promo_code or not offer.promo_price_pln:
        return False
    if not (0 < offer.promo_price_pln < offer.price_pln - 0.5):
        return False
    caps = rules["max_price_pln"]
    cap = caps["footwear"] if offer.category == "footwear" else caps["apparel"]
    allow_price = cap + (30.0 if (watchlist_match or offer.promo_needs_2x) else 0.0)
    if offer.promo_price_pln > allow_price:
        return False
    return offer.effective_promo_cost_pln <= rules["max_total_cost_pln"]


def classify_code_deal(offer: Offer, vinted_ref: float | None, vinted_offers: int,
                       market_median: float | None, market_stores: int,
                       watchlist_match: str, rules: dict) -> tuple[float, float, bool, str]:
    """Ocenia okazje pod automatyczny 'Strzal z kodem' (gdy na karcie sklepu wykryto
    aktywny kod rabatowy albo automatyczny rabat koszykowy i po jego uzyciu zysk na
    Vinted przebija pelne +50 zl oraz mnoznik 1.5x / 1.4x przy 2 szt.)."""
    if not passes_code_candidate(offer, watchlist_match, rules):
        return 0.0, 0.0, False, ""
    eff_cost = offer.effective_promo_cost_pln
    if eff_cost <= 0:
        return 0.0, 0.0, False, ""
    min_profit = rules["min_profit_pln"]
    min_mult = rules["min_resale_multiplier"]
    req_mult = min(min_mult, 1.40) if offer.promo_needs_2x else min_mult
    cart_txt = (
        f" (2 szt. od {offer.promo_min_cart_pln:.0f} zl -> koszt {eff_cost:.0f} zl/szt.)"
        if offer.promo_needs_2x
        else f" (koszt {eff_cost:.0f} zl z wysylka)"
    )
    if vinted_ref is not None:
        if vinted_offers < rules["min_vinted_offers"]:
            return 0.0, 0.0, False, ""
        p = round(vinted_ref * RESALE_HAIRCUT - eff_cost, 2)
        m = round(vinted_ref / eff_cost, 2)
        if p >= min_profit and m >= req_mult:
            note = (
                f"strzal z kodem [{offer.promo_code}]: {offer.price_pln:.0f} -> {offer.promo_price_pln:.0f} zl"
                f"{cart_txt}; Vinted Nowe P25 {vinted_ref:.0f} zl ({vinted_offers} ofert)"
            )
            if watchlist_match:
                note += "; popularny model: " + watchlist_match
            return p, m, True, note
        return 0.0, 0.0, False, ""
    has_market = market_median is not None and market_stores >= 2
    if watchlist_match and offer.promo_discount_pct >= 50.0 and has_market:
        p = round(market_median * RESALE_HAIRCUT - eff_cost, 2)
        m = round(market_median / eff_cost, 2)
        if p >= min_profit and m >= min_mult:
            note = (
                f"strzal z kodem [{offer.promo_code}]: {offer.price_pln:.0f} -> {offer.promo_price_pln:.0f} zl"
                f" (-{offer.promo_discount_pct:.0f}%), mediana {market_stores} sklepow {market_median:.0f} zl - sprawdz Vinted"
            )
            return p, m, False, note
    return 0.0, 0.0, False, ""
def market_implied_discount_pct(offer: Offer, market_median: float | None) -> float:
    """Ile % taniej niz mediana innych sklepow (dla ofert z 0% znizki)."""
    if not market_median or market_median <= offer.price_pln or offer.price_pln <= 0:
        return 0.0
    return round(100.0 * (1.0 - offer.price_pln / market_median), 1)


def is_silent_price_anomaly_candidate(offer: Offer, market_median: float | None,
                                      market_stores: int, watchlist_match: str,
                                      rules: dict) -> bool:
    """Czy oferta z 0% znizki (bez przekreslonej ceny) ma podejrzanie niska cene
    wobec innych sklepow albo nalezy do tanich hitow Watchlisty do sprawdzenia na Vinted."""
    within_std = passes_price_caps(offer, rules)
    within_pe = passes_price_error_caps(offer, rules)
    if not within_std and not within_pe:
        return False
    min_profit = float(rules.get("min_profit_pln", 50.0))
    min_mult = float(rules.get("silent_error_min_vinted_multiplier", 1.8))
    min_mkt_disc = float(rules.get("silent_error_min_market_discount_pct", 50.0))
    if market_median is not None and market_stores >= 2:
        imp = market_implied_discount_pct(offer, market_median)
        m_profit = round(market_median * RESALE_HAIRCUT - offer.total_cost_pln, 2)
        m_mult = _mult(market_median, offer)
        pe_mkt_disc = float(rules.get("silent_error_price_error_discount_pct", 65.0))
        req_disc = min_mkt_disc if within_std else pe_mkt_disc
        if imp >= req_disc and m_profit >= min_profit and m_mult >= min_mult:
            return True
    if within_std and watchlist_match:
        wl_caps = rules.get("silent_error_watchlist_max_price_pln") or {}
        wl_cap = float(wl_caps.get("footwear", 170.0) if offer.category == "footwear" else wl_caps.get("apparel", 130.0))
        if offer.price_pln <= wl_cap:
            return True
    return False


def classify_silent_anomaly(offer: Offer, vinted_median: float | None, vinted_offers: int,
                            market_median: float | None, market_stores: int,
                            watchlist_match: str, rules: dict, mode: str) -> tuple[str, float, float, bool, str]:
    """Klasyfikacja ofert z 0% znizki (bez metki promocji).
    Pokazuje oferte TYLKO gdy cena jest podejrzanie niska wobec Vinted (Nowe P25)
    albo mediany z >=2 innych sklepow."""
    within_std = passes_price_caps(offer, rules)
    pe_mkt_disc_pre = float(rules.get("silent_error_price_error_discount_pct", 65.0))
    imp_pre = market_implied_discount_pct(offer, market_median) if (market_median is not None and market_stores >= 2) else 0.0
    if not within_std and not (passes_price_error_caps(offer, rules) and imp_pre >= pe_mkt_disc_pre):
        return "", 0.0, 0.0, False, "0% znizki: powyzej limitu ceny"
    min_profit = float(rules.get("min_profit_pln", 50.0))
    min_mult = float(rules.get("silent_error_min_vinted_multiplier", 1.8))
    min_mkt_disc = float(rules.get("silent_error_min_market_discount_pct", 50.0))
    pe_mkt_disc = float(rules.get("silent_error_price_error_discount_pct", 65.0))
    has_market = market_median is not None and market_stores >= 2
    imp = market_implied_discount_pct(offer, market_median) if has_market else 0.0

    # 1. Vinted rozstrzyga (lokalnie lub z cennika vinted_prices.json)
    if vinted_median is not None:
        if vinted_offers < int(rules.get("min_vinted_offers", 3)):
            return "", 0.0, 0.0, False, f"0% znizki: brak popytu na Vinted ({vinted_offers} ofert)"
        has_lower_market = has_market and market_median < vinted_median
        eff_ref = market_median if has_lower_market else vinted_median
        p = profit_pln(offer, eff_ref)
        mult = _mult(eff_ref, offer)
        if p is not None and p >= min_profit and mult >= min_mult:
            note = f"cichy blad cenowy (0% znizki): Vinted Nowe P25 {vinted_median:.0f} zl ({vinted_offers} ofert)"
            if has_lower_market:
                note += f"; ograniczone mediana {market_stores} sklepow {market_median:.0f} zl"
            elif has_market and imp >= min_mkt_disc:
                note += "; -%.0f%% wobec %d sklepow (%.0f zl)" % (imp, market_stores, market_median)
            if watchlist_match:
                note += "; popularny model: " + watchlist_match
            return "VERIFIED", p, mult, True, note
        return "", p or 0.0, mult, False, (
            f"0% znizki: cena nie jest podejrzanie niska wobec Vinted ({eff_ref:.0f} zl, mnoznik {mult:.2f}x)"
        )

    # 2. Bez Vinted: TYLKO gdy >=2 inne sklepy sprzedaja wyraznie drozej (min. -50% i >=1.8x)
    if has_market and imp >= min_mkt_disc:
        m_profit = round(market_median * RESALE_HAIRCUT - offer.total_cost_pln, 2)
        m_mult = _mult(market_median, offer)
        if m_profit >= min_profit and m_mult >= min_mult:
            tier = "PRICE_ERROR" if imp >= pe_mkt_disc else "MEGA_DEAL"
            note = (
                f"cichy blad cenowy (0% znizki): -{imp:.0f}% wobec mediany {market_stores} sklepow ({market_median:.0f} zl) - sprawdz przed kupnem"
            )
            if watchlist_match:
                note += "; popularny model: " + watchlist_match
            return tier, m_profit, m_mult, False, note
    return "", 0.0, 0.0, False, "0% znizki: brak potwierdzenia rynkowego"

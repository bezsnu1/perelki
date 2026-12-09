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


def classify(offer: Offer, vinted_median: float | None, vinted_offers: int,
             market_median: float | None, market_stores: int,
             watchlist_match: str, rules: dict, mode: str) -> tuple[str, float, float, bool, str]:
    """Zwraca (tier, profit, multiplier, verified, note).
    tier: VERIFIED | PRICE_ERROR | MEGA_DEAL | MARKET | '' (odrzucenie)."""
    if not passes_price_caps(offer, rules):
        return "", 0.0, 0.0, False, "powyzej limitu ceny"
    disc = offer.discount_pct

    # 0. Sa dane z Vinted -> Vinted rozstrzyga, takze przy znizkach 60-80%+.
    # Test lokalny 9.12.2026: "mega deale" Sambae (koszt 151 zl, mediana Vinted
    # 163 zl), Air Force 1 LV8 (koszt 156 zl, mediana 190 zl) i Campus 80s
    # (1 oferta na Vinted) przechodzily mimo braku zysku albo popytu, bo regula
    # znizki byla sprawdzana przed Vinted. Zysk min. 50 zl obowiazuje zawsze,
    # gdy da sie go policzyc. Bez danych Vinted (chmura) zostaja reguly 1-3.
    if vinted_median is not None:
        return _classify_vinted(offer, vinted_median, vinted_offers, watchlist_match, rules)

    # 1. Blad cenowy: TYLKO ekstremalna znizka. W outletach -70% to norma
    # (zawyzone ceny "statt"), nie blad - stad prog 80%.
    # ALE: sama znizka to za malo. Test na zywo 9.12.2026 (50 sklepow):
    # 8 z 9 deali to byly "bledy" -80-88% na koszulkach bramkarskich,
    # trykotach zapaśniczych i spodenkach druzynowych - towar, ktorego
    # nikt nie chce i nie ma na Vinted. Dlatego PRICE_ERROR wymaga
    # tez sygnalu popytu: popularny model z watchlisty, mediana rynkowa
    # z >=2 sklepow albo oferty na Vinted. Bez popytu to nie okazja,
    # tylko wyprzedaz martwego towaru.
    if disc >= rules["price_error_discount_pct"]:
        has_demand = bool(watchlist_match) or (market_median is not None and market_stores >= 2) or vinted_offers >= 3
        if has_demand:
            return "PRICE_ERROR", 0.0, 0.0, False, "mozliwy blad cenowy: znizka %.0f%%, sprawdz przed kupnem" % disc
        return "", 0.0, 0.0, False, "znizka %.0f%%, ale brak popytu (niepopularny model, brak ofert na Vinted)" % disc
    # 2. Mega deal: gleboka znizka + (popularny model LUB potwierdzenie rynkiem).
    # Sama znizka bez popytu to za malo - tak wlasnie powstawaly slabe oferty w v2.
    if disc >= rules["mega_deal_discount_pct"]:
        if watchlist_match:
            return "MEGA_DEAL", 0.0, 0.0, False, "mega deal: znizka %.0f%%, popularny model: %s - sprawdz Vinted przed kupnem" % (disc, watchlist_match)
        if market_median:
            mult = round(market_median / offer.total_cost_pln, 2) if offer.total_cost_pln else 0.0
            if mult >= rules["min_resale_multiplier"]:
                return "MEGA_DEAL", 0.0, mult, False, "mega deal: znizka %.0f%%, mediana rynkowa %.0f zl" % (disc, market_median)

    # Chmura wysyla TYLKO bledy cenowe (>=80%) i mega okazje (>=60%).
    if mode == "cloud":
        return "", 0.0, 0.0, False, "chmura: tylko bledy cenowe >=80% i mega okazje >=60%"

    # 3. Lokalnie bez danych Vinted (blokada/limit): tylko gdy ten sam produkt
    # jest drozszy w >=3 innych sklepach.
    if market_median and market_stores >= 3:
        mult = round(market_median / offer.total_cost_pln, 2) if offer.total_cost_pln else 0.0
        p = round(market_median * RESALE_HAIRCUT - offer.total_cost_pln, 2)
        if p >= rules["min_profit_pln"] and mult >= rules["min_resale_multiplier"]:
            return "MARKET", p, mult, False, "bez Vinted: mediana z %d sklepow %.0f zl - sprawdz Vinted przed kupnem" % (market_stores, market_median)
    return "", 0.0, 0.0, False, "brak weryfikacji (brak Vinted i brak mediany rynkowej)"


def _classify_vinted(offer: Offer, vinted_median: float, vinted_offers: int,
                     watchlist_match: str, rules: dict) -> tuple[str, float, float, bool, str]:
    """Resale zweryfikowany Vinted (w praktyce lokalnie)."""
    if vinted_offers < rules["min_vinted_offers"]:
        return "", 0.0, 0.0, False, "brak popytu: tylko %d ofert na Vinted" % vinted_offers
    p = profit_pln(offer, vinted_median)
    mult = round(vinted_median / offer.total_cost_pln, 2) if offer.total_cost_pln else 0.0
    if p is not None and p >= rules["min_profit_pln"] and mult >= rules["min_resale_multiplier"]:
        note = "zweryfikowane Vinted: mediana %.0f zl (%d ofert)" % (vinted_median, vinted_offers)
        if watchlist_match:
            note += "; popularny model: " + watchlist_match
        return "VERIFIED", p, mult, True, note
    return "", p or 0.0, mult, False, "za maly zysk po Vinted (%.0f zl)" % (p or 0.0)


def footwear_cap(total: int, apparel_count: int, max_share: float) -> int | None:
    if total <= 0 or apparel_count <= 0:
        return None
    return max(1, round(total * max_share))

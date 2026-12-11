"""Wycena rynkowa bez Vinted: mediana cen tego samego produktu (po tytule)
znalezionego w innych sklepach. Uczciwa i prosta - bez AI, bez tabelki
'szacunkow', ktora w v2 zawyzala ceny obscure modeli.

Poprawki (12.2026):
- "inny sklep" = inna domena. Kilka wpisow tego samego sklepu (np. SportSpar
  outlet + SportSpar Nike) liczylo sie wczesniej jak kilka sklepow.
- z kazdej domeny jedna cena (najnizsza pasujaca), mediana z domen.
- brane sa wszystkie ceny, nie tylko wyzsze od sprawdzanej oferty - stara
  wersja liczyla mediane tylko z drozszych ofert, czyli ja zawyzala.
- porownanie tylko w tej samej rodzinie marki i kategorii, bez slow typu
  "men's", "Schuhe", kolorow; indeks odwrocony zamiast porownan kazdy z
  kazdym (tysiace ofert = sekundy, nie minuty).
"""
from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

from .matching import BRAND_ALIASES, brand_family, domain_of, norm

_STOP = set("""
men mens man women womens woman wmns herren damen damski damska damskie meski meska meskie
unisex kids junior sneaker sneakers shoe shoes schuh schuhe buty obuwie trampki sneakersy chaussures
scarpe zapatillas sko skor the and with for de la le du des der die das und mit z ze i w na dla
white black grey gray blue red green yellow orange pink purple brown beige navy cream olive
weiss schwarz grau blau rot gruen gelb rosa braun bialy biale biala czarny czarne czarna szary
szare szara niebieski niebieskie czerwony czerwone zielony zielone granatowy granatowe brazowy
blanc noir gris bleu rouge vert bianco nero grigio blu rosso verde multi multicolor multicolour
originals sportswear
""".split())
_BRAND_TOKENS = {t for aliases in BRAND_ALIASES.values() for a in aliases for t in norm(a).split()}


def _tokens(offer) -> frozenset[str]:
    return frozenset(w for w in norm(offer.title).split()
                     if w not in _STOP and w not in _BRAND_TOKENS)


class MarketIndex:
    """Indeks ofert do szukania tego samego produktu w innych sklepach.
    Podobienstwo Jaccarda >= threshold na slowach tytulu (bez marki, koloru,
    plci, slow "buty"/"shoes"). Prefiksowe filtrowanie: dwa zbiory z J >= t
    musza miec wspolne slowo wsrod najrzadszych |A| - ceil(t*|A|) + 1."""

    def __init__(self, offers: list, threshold: float = 0.6, min_tokens: int = 2):
        self.t = threshold
        self.min_tokens = min_tokens
        self.offers = offers
        self.toks = [_tokens(o) for o in offers]
        self.df = Counter(w for ts in self.toks for w in ts)
        self.meta = [(domain_of(o.url) or o.store_id, brand_family(o.brand), o.category) for o in offers]
        self.index: dict[str, list[int]] = defaultdict(list)
        for i, ts in enumerate(self.toks):
            if len(ts) < self.min_tokens:
                continue
            for w in self._prefix(ts):
                self.index[w].append(i)

    def _prefix(self, ts) -> list[str]:
        ordered = sorted(ts, key=lambda w: (self.df.get(w, 0), w))
        p = len(ordered) - math.ceil(self.t * len(ordered)) + 1
        return ordered[:max(1, p)]

    def lookup(self, target) -> tuple[float | None, int]:
        """(mediana cen z innych domen, liczba domen). Mediana tylko przy >=2
        innych sklepach - jeden sklep to nie "rynek"."""
        ts = _tokens(target)
        if len(ts) < self.min_tokens:
            return None, 0
        dom = domain_of(target.url) or target.store_id
        fam = brand_family(target.brand)
        cat = target.category
        best: dict[str, float] = {}
        checked: set[int] = set()
        for w in self._prefix(ts):
            for i in self.index.get(w, ()):
                if i in checked:
                    continue
                checked.add(i)
                o_dom, o_fam, o_cat = self.meta[i]
                if o_dom == dom or o_fam != fam or o_cat != cat:
                    continue
                other = self.toks[i]
                inter = len(ts & other)
                if not inter or inter / len(ts | other) < self.t:
                    continue
                price = self.offers[i].price_pln
                if price > 0 and (o_dom not in best or price < best[o_dom]):
                    best[o_dom] = price
        if len(best) < 2:
            return None, len(best)
        return round(statistics.median(best.values()), 2), len(best)


def market_median(offers: list, target) -> tuple[float | None, int]:
    """Zgodnosc wsteczna: jednorazowe zapytanie (pipeline uzywa MarketIndex)."""
    return MarketIndex(offers).lookup(target)

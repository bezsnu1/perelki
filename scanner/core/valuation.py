"""Wycena rynkowa bez Vinted: mediana cen tego samego produktu (po tytule)
znalezionego w innych sklepach. Uczciwa i prosta - bez AI, bez tabelki
'szacunkow', ktora w v2 zawyzala ceny obscure modeli."""
from __future__ import annotations

import re
import statistics


def _norm(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(sorted(set(t.split())))


def market_median(offers: list, target) -> tuple[float | None, int]:
    """Dla oferty docelowej: mediana cen ofert o bardzo podobnym tytule
    z INNYCH sklepow (cena wyzsza od docelowej). Zwraca (mediana, liczba sklepow)."""
    key = set(_norm(target.title).split())
    if len(key) < 3:
        return None, 0
    prices: list[float] = []
    stores: set[str] = set()
    for o in offers:
        if o.store_id == target.store_id or o is target:
            continue
        other = set(_norm(o.title).split())
        if not other:
            continue
        overlap = len(key & other) / max(1, len(key | other))
        if overlap >= 0.6 and o.price_pln > target.price_pln:
            prices.append(o.price_pln)
            stores.add(o.store_id)
    if len(prices) < 3:
        return None, len(stores)
    return round(statistics.median(prices), 2), len(stores)

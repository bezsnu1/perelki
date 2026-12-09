"""Realne ceny Vinted PL - TYLKO lokalnie (polskie IP).

Uczciwie: w chmurze (GitHub Actions / serwerownia) pelne API Vinted czesto
pada na 403/429 (Cloudflare/DataDome). Prosty katalog HTML czasem odpowiada
(200), ale nie mozna na tym polegac. Dlatego:
- mode=local: pelne sprawdzanie, max 50 zapytan na przebieg, cache 24h.
- mode=cloud: proba tylko dla najlepszych kandydatow (max 20), a przy
  pierwszym 401/403/429 caly modul sie wylacza na ten przebieg i skaner
  przechodzi na wycene rynkowa - skan NIGDY nie pada przez Vinted.

Zrodlo: publiczny katalog https://www.vinted.pl/catalog?search_text=...
Ceny w PLN wyciagane z HTML (data-testid ...--price-text). Bez logowania.
Przy blokadzie nie probujemy dalej. Cache w SQLite (24h).
"""
from __future__ import annotations

import re
import sqlite3
import statistics
import time
from urllib.parse import quote_plus

from ..http import fetch, is_blocked

PRICE_RE = re.compile(
    r"product-item-id-\d+--price-text[^>]*>\s*([\d\s\u00a0\u202f]+[.,]\d{2})(?:\s|&nbsp;|&#160;)*(?:PLN|zł)",
    re.IGNORECASE,
)
# Stary regex z v2 lapal tez ceny w JSON (duplikaty). Ten jest scislejszy.


def parse_catalog_pln_prices(html: str) -> list[float]:
    prices: list[float] = []
    for raw in PRICE_RE.findall(html or ""):
        cleaned = raw.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
        try:
            v = float(cleaned)
        except ValueError:
            continue
        if 1.0 <= v <= 100_000.0:
            prices.append(round(v, 2))
    # UWAGA: nie odduplikowujemy cen - ta sama cena wystepuje w wielu
    # roznych ogloszeniach. Kazde ogloszenie ma swoj product-item-id.
    return prices


class VintedChecker:
    def __init__(self, db_path: str, mode: str = "local", max_queries: int = 50,
                 cache_ttl_hours: int = 24, min_interval: float = 2.0):
        self.mode = mode
        self.max_queries = max_queries
        self.ttl = cache_ttl_hours * 3600
        self.min_interval = min_interval
        self.queries_used = 0
        self.blocked_for_run = False
        self._last = 0.0
        self.db = sqlite3.connect(db_path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS vinted_cache "
            "(query TEXT PRIMARY KEY, median REAL, offers INTEGER, ts REAL)")
        self.db.commit()

    def close(self):
        self.db.close()

    def _cached(self, query: str):
        row = self.db.execute(
            "SELECT median, offers, ts FROM vinted_cache WHERE query=?", (query,)).fetchone()
        if row and time.time() - row[2] < self.ttl:
            return row[0], row[1]
        return None

    def _store(self, query: str, median: float, offers: int):
        self.db.execute("INSERT OR REPLACE INTO vinted_cache VALUES (?,?,?,?)",
                        (query, median, offers, time.time()))
        self.db.commit()

    def get_prices(self, query: str) -> tuple[float, int] | None:
        """Zwraca (mediana PLN, liczba ofert) albo None (brak danych / blokada)."""
        cached = self._cached(query)
        if cached:
            return cached
        if self.blocked_for_run or self.queries_used >= self.max_queries:
            return None
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        url = "https://www.vinted.pl/catalog?search_text=" + quote_plus(query)
        status, body = fetch(url, timeout=20.0)
        self._last = time.time()
        self.queries_used += 1
        if is_blocked(status):
            self.blocked_for_run = True
            return None
        if status != 200:
            return None
        prices = parse_catalog_pln_prices(body)
        if len(prices) < 1:
            return None
        ids = set(re.findall(r"product-item-id-(\d+)", body))
        offers = len(ids) if ids else len(prices)
        median = round(statistics.median(prices), 2)
        self._store(query, median, offers)
        return median, offers

    def enrich(self, candidates: list) -> int:
        """Dopisz mediane Vinted do najlepszych kandydatow.
        Kolejnosc: watchlista i najwieksza znizka pierwsze - to sa oferty
        z najwieksza szansa na realny zysk. (Poprzednio sortowano po cenie
        malejaco, czyli najdrozsze - najmniej oplacalne - pierwsze.)
        Zapytanie to marka + tytul, NIE wewnetrzny SKU sklepu: SKU ze
        sklepu prawie nigdy nie wystepuje na Vinted i marnowal zapytania.
        Zwraca liczbe wzbogaconych."""
        if not candidates:
            return 0
        ordered = sorted(
            candidates,
            key=lambda c: (0 if c.watchlist_match else 1, -c.offer.discount_pct, c.offer.price_pln),
        )
        enriched = 0
        for cand in ordered:
            if enriched >= self.max_queries or self.blocked_for_run:
                break
            q = f"{cand.offer.brand} {cand.offer.title}".strip()
            res = self.get_prices(q)
            if res is None:
                continue
            cand.vinted_median_pln, cand.vinted_offers = res
            enriched += 1
        return enriched

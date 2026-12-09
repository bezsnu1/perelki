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
Przy blokadzie nie probujemy dalej. Cache w SQLite (24h), takze pustych wynikow.
"""
from __future__ import annotations

import re
import sqlite3
import statistics
import time
from urllib.parse import quote_plus

from ..http import fetch, is_blocked

PRICE_RE = re.compile(
    r"product-item-id-\d+--price-text[^>]*>\s*([\d\s  ]+[.,]\d{2})(?:\s|&nbsp;|&#160;)*(?:PLN|zł)",
    re.IGNORECASE,
)
# Stary regex z v2 lapal tez ceny w JSON (duplikaty). Ten jest scislejszy.


def parse_catalog_pln_prices(html: str) -> list[float]:
    prices: list[float] = []
    for raw in PRICE_RE.findall(html or ""):
        cleaned = raw.replace(" ", "").replace(" ", "").replace(" ", "").replace(",", ".")
        try:
            v = float(cleaned)
        except ValueError:
            continue
        if 1.0 <= v <= 100_000.0:
            prices.append(round(v, 2))
    # UWAGA: nie odduplikowujemy cen - ta sama cena wystepuje w wielu
    # roznych ogloszeniach. Kazde ogloszenie ma swoj product-item-id.
    return prices


_FILLER = {
    "z", "ze", "do", "dla", "i", "w", "na", "the", "and", "with", "mit", "für", "fur",
    "męska", "meska", "męskie", "meskie", "męski", "meski", "damska", "damskie", "damski",
    "men's", "mens", "men", "women's", "womens", "women", "wmns", "herren", "damen",
    "unisex", "membraną", "membrana", "nowa", "nowe", "new", "sale", "outlet",
    # Opisy kategorii ze sklepow PL/DE: model (np. "Vapor 16 Club") mowi Vinted
    # wiecej niz "korki piłkarskie na trawę", a te slowa wypychaja model z limitu.
    "korki", "piłkarskie", "pilkarskie", "trawę", "trawe", "halowe", "tkane",
    "kobiety", "mężczyźni", "mezczyzni", "wyjazdowa", "domowa", "trainings",
    # Niemieckie slowa z tytulow sklepow DE - na polskim Vinted daja 0 wynikow
    # (test 9.12.2026: "Puma Stade Rennes EVOSTRIPE Freizeit Shorts" = 0 ofert).
    "jacke", "hose", "jogginghose", "freizeit", "auswärts", "auswarts", "heim",
    "schweißbänder", "schweissbaender", "ringeranzug", "kinder", "trainingsjacke",
    "kapuzenpullover", "laufschuh", "laufschuhe", "sportschuh", "sportschuhe",
}
_SKU_RE = re.compile(
    r"^(?=.*\d)(?=.*[a-z])[a-z0-9]{2,}[-/][a-z0-9-]{2,}$"   # CW2288-111, NF0A3C8D-LE4
    r"|^(?=(?:.*\d){3})(?=.*[a-z])[a-z0-9]{6,}$"           # B75806
    r"|^\d{5,}(?:[-/]\d+)*$",                               # 778793-10, 157518-0043
    re.I)


def _query_words(brand: str, title: str) -> list[str]:
    t = re.split(r"\s[-–|]\s|\s\(", title or "")[0]
    if brand:
        t = re.sub(re.escape(brand), " ", t, flags=re.I)
    words = []
    for w in t.split():
        wl = w.lower().strip(",.;:")
        if not wl or wl in _FILLER or _SKU_RE.match(wl):
            continue
        words.append(w.strip(",.;:"))
    return words


def build_query(brand: str, title: str, max_words: int = 6) -> str:
    """Krotkie zapytanie do Vinted: marka + model, bez koloru, kodu i wypelniaczy.
    "Kurtka z membraną Arcteryx Alpha SV Jacket - dynasty/black"
      -> "Arcteryx Kurtka Alpha SV Jacket".
    Pelny tytul ze sklepu (kolor, SKU, "męskie") daje na Vinted malo trafien
    albo przypadkowe wyniki, czyli zla mediane."""
    words = _query_words(brand, title)
    q = " ".join([brand] + words[:max_words - 1]) if brand else " ".join(words[:max_words])
    return q.strip()


_CATEGORY = {"buty", "but", "sneakersy", "trampki", "kurtka", "kurtki", "bluza", "bluzy",
             "koszulka", "t-shirt", "tshirt", "spodnie", "spodenki", "szorty", "kamizelka",
             "polar", "plecak", "czapka", "jacket", "hoodie", "shoes", "sneaker", "sneakers",
             "tee", "pants", "shorts", "shirt", "sweatshirt", "vest", "longsleeve", "dres"}


def query_variants(brand: str, title: str) -> list[str]:
    """Pelne zapytanie, potem krotsze: marka + 4 i marka + 3 slowa modelu
    (bez slow typu "Buty", "Kurtka"). Vinted zwraca 0 wynikow, gdy zapytanie
    jest zbyt szczegolowe (test 9.12.2026: 35 z 50 zapytan = 0 ofert).
    Krotsze zapytanie idzie tylko wtedy, gdy dluzsze nic nie dalo.
    Nie schodzimy ponizej 3 slow modelu: "Nike Air Max" to cala rodzina butow
    i mediana bylaby przypadkowa (zawyzony zysk = falszywy alert)."""
    words = _query_words(brand, title)
    model = [w for w in words if w.lower() not in _CATEGORY]
    head = [brand] if brand else []
    out = []
    for q in (" ".join(head + words[:5]),
              " ".join(head + model[:4]),
              " ".join(head + model[:3])):
        q = q.strip()
        if q and q not in out and len(q.split()) >= 2:
            out.append(q)
    return out


class VintedChecker:
    def __init__(self, db_path: str, mode: str = "local", max_queries: int = 50,
                 cache_ttl_hours: int = 24, min_interval: float = 2.0):
        self.mode = mode
        self.max_queries = max_queries
        self.ttl = cache_ttl_hours * 3600
        self.min_interval = min_interval
        self.queries_used = 0
        self.stats = {"queries": 0, "cache_hits": 0, "no_results": 0, "http_errors": 0, "blocked": 0}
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

    def _store(self, query: str, median: float | None, offers: int):
        self.db.execute("INSERT OR REPLACE INTO vinted_cache VALUES (?,?,?,?)",
                        (query, median, offers, time.time()))
        self.db.commit()

    def get_prices(self, query: str) -> tuple[float, int] | tuple[None, int] | None:
        """Zwraca (mediana PLN, liczba ofert), (None, 0) gdy Vinted nie ma
        zadnej oferty, albo None (brak danych: blokada, limit, blad HTTP)."""
        cached = self._cached(query)
        if cached:
            self.stats["cache_hits"] += 1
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
        self.stats["queries"] += 1
        if is_blocked(status):
            self.blocked_for_run = True
            self.stats["blocked"] += 1
            return None
        if status != 200:
            self.stats["http_errors"] += 1
            return None
        prices = parse_catalog_pln_prices(body)
        if not prices:
            self.stats["no_results"] += 1
            self._store(query, None, 0)
            return None, 0
        ids = set(re.findall(r"product-item-id-(\d+)", body))
        offers = len(ids) if ids else len(prices)
        median = round(statistics.median(prices), 2)
        self._store(query, median, offers)
        return median, offers

    def lookup(self, brand: str, title: str) -> tuple[float, int] | None:
        """Najdluzsze zapytanie, ktore cos znajdzie. None = brak danych."""
        for q in query_variants(brand, title):
            res = self.get_prices(q)
            if res is None:
                return None  # blokada / limit / blad - nie skracamy dalej
            if res[0] is not None:
                return res
        return None

    def enrich(self, candidates: list) -> int:
        """Dopisz mediane Vinted do najlepszych kandydatow.
        Kolejnosc: watchlista i najwieksza znizka pierwsze - to sa oferty
        z najwieksza szansa na realny zysk.
        Zapytanie to marka + model (query_variants), NIE wewnetrzny SKU sklepu.
        Zwraca liczbe wzbogaconych."""
        if not candidates:
            return 0
        ordered = sorted(
            candidates,
            key=lambda c: (0 if c.watchlist_match else 1, -c.offer.discount_pct, c.offer.price_pln),
        )
        enriched = 0
        for cand in ordered:
            # Po wyczerpaniu limitu dalej idziemy po liscie: wyniki z cache (24 h)
            # z poprzednich przebiegow nic nie kosztuja.
            if self.blocked_for_run:
                break
            res = self.lookup(cand.offer.brand, cand.offer.title)
            if res is None:
                continue
            cand.vinted_median_pln, cand.vinted_offers = res
            enriched += 1
        return enriched

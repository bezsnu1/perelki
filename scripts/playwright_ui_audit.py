#!/usr/bin/env python3
"""Playwright Visual & Functional UI Audit for Perełki (Desktop 1440x900 + Mobile 390x844).

Uruchamia lokalny serwer HTTP (`127.0.0.1:0` — realistyczne CSP `connect-src 'self'` i `localStorage`)
i automatycznie audytuje w headless Chromium:
  1. `scanner/quick_flip.html` (Quick-Flip Live Evaluator & Bookmarklet)
  2. Wyrenderowany Dashboard (`scrapers.dashboard.render_dashboard(...)` w katalogu tymczasowym
     z realistycznym snapshotem 8 zróżnicowanych okazji + 4 wpisami Flip Portfolio z 2026 r.).

Weryfikowane kryteria (dla 1440x900 oraz 390x844):
  - 0 błędów `console.error` oraz 0 nieobsłużonych wyjątków `pageerror`
  - 0 poziomego przewijania strony (`document.documentElement.scrollWidth <= window.innerWidth + 1`)
  - Widoczność i interaktywność kluczowych komponentów:
      * Sniper Deal Card, ROI %, Anti-Fake badge (SAFE + LIKELY_FAKE)
      * Hold-vs-Flip (prognoza Quick Flip / Short Hold / Long Hold)
      * Mapa rozmiarów EU / US / CM
      * Watchlista Top 150 SKU + działające wyszukiwanie
      * Alokator Kapitału 0-1 + kliknięcie budżetu `10 000 zł`
      * Pasek limitu NDG 2026 (na bazie 4 sprzedaży z 2026 r.)
      * Tabela 43 sklepów + filtr `Tier 1` oraz filtr marki `Nike`
  - Kontrast tekstu (WCAG AA: >=4.5:1 tekst zwykły, >=3.0:1 tekst duży)
  - Brak ukrytych/niewidocznych przycisków, wszystkie widoczne przyciski `height >= 28px`
  - Brak nachodzących na siebie nagłówków
  - Opcjonalny zapis zrzutów ekranu (`--screenshots-dir <path>` — ZAWSZE poza repozytorium!)

Wynik: czysty JSON na stdout + kod wyjścia `0` (PASS) albo `1` (lista konkretnych defektów).
"""
from __future__ import annotations

import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scrapers.dashboard import render_dashboard  # noqa: E402

VIEWPORTS: list[dict[str, Any]] = [
    {"name": "desktop_1440x900", "width": 1440, "height": 900, "is_mobile": False},
    {"name": "mobile_390x844", "width": 390, "height": 844, "is_mobile": True},
]

CHROME_FALLBACKS = (
    os.environ.get("PLAYWRIGHT_CHROME_PATH", ""),
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def build_realistic_audit_snapshot() -> tuple[dict[str, Any], dict[str, Any]]:
    """Buduje deterministyczny, realistyczny snapshot 8 okazji + 4 sprzedaży 2026 do Flip Portfolio."""
    now_iso = "2026-12-25T12:00:00Z"

    arbitrage = [
        # 1. Nike Kobe 6 Protro Reverse Grinch (Grade S, SAFE, HOT)
        {
            "sku": "FV4921-600",
            "styleCode": "FV4921-600",
            "brand": "Nike",
            "model": "Kobe 6 Protro",
            "colorway": "Reverse Grinch (Bright Crimson)",
            "title": "Nike Kobe 6 Protro Reverse Grinch FV4921-600",
            "source": "sizeer_pl",
            "sourceName": "Sizeer PL",
            "layer": "pl_retail",
            "url": "https://sizeer.pl/nike-kobe-6-protro-fv4921-600",
            "imageUrl": "",
            "buyPricePLN": 949.0,
            "shippingPLN": 0.0,
            "totalCostPLN": 949.0,
            "originalPricePLN": 1099.0,
            "discountPct": 13.6,
            "sizesEU": ["42", "42.5", "43", "44", "44.5", "45"],
            "hotSizes": ["42.5", "43", "44", "44.5"],
            "midSizes": ["42", "45"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 1750.0,
            "marketHighPLN": 1890.0,
            "marketLowPeerPLN": 1650.0,
            "resaleReferencePLN": 1750.0,
            "resaleFeePLN": 161.0,
            "netProfitPLN": 640.0,
            "roiPct": 67.4,
            "priceGapPct": 45.8,
            "peerStoresCount": 3,
            "resaleCompsCount": 4,
            "grade": "S",
            "matchType": "benchmark",
            "resellScore": 95,
            "sizeTier": "HOT",
            "sizeScore": 96,
            "sizeNote": "Rozmiary HOT 42.5–44.5 — topowa płynność",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 94,
            "confidenceLabel": "Bardzo wysoka",
            "resellLabel": "SNIPER GEM",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 4,
            "antiFakeScore": 96,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": ["Weryfikacja łusek cholewki i pudełka Protro"],
            "antiFakeSummary": "Autoryzowany sklep PL (Sizeer) — niskie ryzyko",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 640.0,
            "bestRoiPct": 67.4,
            "platformProfits": {
                "vinted": {"net_profit_pln": 640.0, "roi_pct": 67.4, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 592.0, "roi_pct": 62.4, "eligible": True},
                "stockx": {"net_profit_pln": 498.0, "roi_pct": 52.5, "eligible": True},
                "goat": {"net_profit_pln": 472.0, "roi_pct": 49.7, "eligible": True},
                "klekt": {"net_profit_pln": 459.0, "roi_pct": 48.4, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "FV4921-600",
                "targetBuyPLN": 1128,
                "breakEvenBuyPLN": 1410,
                "estSellDays": 4,
                "demandTier": "S",
            },
        },
        # 2. Jordan AJ4 Military Black (Grade S, SAFE, HOT)
        {
            "sku": "DH6927-111",
            "styleCode": "DH6927-111",
            "brand": "Jordan",
            "model": "Air Jordan 4 Retro",
            "colorway": "Military Black",
            "title": "Air Jordan 4 Retro Military Black DH6927-111",
            "source": "eobuwie_pl",
            "sourceName": "eobuwie.pl",
            "layer": "pl_retail",
            "url": "https://eobuwie.com.pl/p/air-jordan-4-military-black-dh6927-111",
            "imageUrl": "",
            "buyPricePLN": 829.0,
            "shippingPLN": 0.0,
            "totalCostPLN": 829.0,
            "originalPricePLN": 999.0,
            "discountPct": 17.0,
            "sizesEU": ["41", "42", "43", "44", "45"],
            "hotSizes": ["42", "43", "44"],
            "midSizes": ["41", "45"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 1480.0,
            "marketHighPLN": 1590.0,
            "marketLowPeerPLN": 1390.0,
            "resaleReferencePLN": 1480.0,
            "resaleFeePLN": 166.0,
            "netProfitPLN": 485.0,
            "roiPct": 58.5,
            "priceGapPct": 44.0,
            "peerStoresCount": 4,
            "resaleCompsCount": 5,
            "grade": "S",
            "matchType": "benchmark",
            "resellScore": 93,
            "sizeTier": "HOT",
            "sizeScore": 95,
            "sizeNote": "Kultowy AJ4 — DS Hold lub Quick Flip",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 95,
            "confidenceLabel": "Bardzo wysoka",
            "resellLabel": "SNIPER GEM",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 5,
            "antiFakeScore": 95,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": ["Sprawdź siatkę boczną i backtab po dostawie"],
            "antiFakeSummary": "Autoryzowany sklep PL (eobuwie.pl)",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 485.0,
            "bestRoiPct": 58.5,
            "platformProfits": {
                "vinted": {"net_profit_pln": 485.0, "roi_pct": 58.5, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 442.0, "roi_pct": 53.3, "eligible": True},
                "stockx": {"net_profit_pln": 376.0, "roi_pct": 45.4, "eligible": True},
                "goat": {"net_profit_pln": 349.0, "roi_pct": 42.1, "eligible": True},
                "klekt": {"net_profit_pln": 335.0, "roi_pct": 40.4, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "DH6927-111",
                "targetBuyPLN": 947,
                "breakEvenBuyPLN": 1190,
                "estSellDays": 4,
                "demandTier": "S",
            },
        },
        # 3. NB 9060 BSTN DE (EU 0% duty, Grade A, SAFE, HOT)
        {
            "sku": "U9060MAC",
            "styleCode": "U9060MAC",
            "brand": "New Balance",
            "model": "9060",
            "colorway": "Sea Salt / White",
            "title": "New Balance 9060 Sea Salt U9060MAC (BSTN DE)",
            "source": "bstn_eu",
            "sourceName": "BSTN DE",
            "layer": "eu_retail",
            "url": "https://www.bstn.com/eu_pl/p/new-balance-9060-u9060mac",
            "imageUrl": "",
            "buyPricePLN": 452.0,
            "shippingPLN": 43.0,
            "totalCostPLN": 495.0,
            "originalPricePLN": 819.0,
            "discountPct": 39.6,
            "sizesEU": ["41.5", "42.5", "43", "44", "45"],
            "hotSizes": ["42.5", "43", "44"],
            "midSizes": ["41.5", "45"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 740.0,
            "marketHighPLN": 790.0,
            "marketLowPeerPLN": 699.0,
            "resaleReferencePLN": 740.0,
            "resaleFeePLN": 60.0,
            "netProfitPLN": 185.0,
            "roiPct": 37.4,
            "priceGapPct": 33.1,
            "peerStoresCount": 3,
            "resaleCompsCount": 4,
            "grade": "A",
            "matchType": "sku",
            "resellScore": 84,
            "sizeTier": "HOT",
            "sizeScore": 90,
            "sizeNote": "UE 0% cła (BSTN DE) — szybki obrót",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 90,
            "confidenceLabel": "Wysoka",
            "resellLabel": "EU->PL FLIP",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 2,
            "antiFakeScore": 98,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": [],
            "antiFakeSummary": "Autoryzowany sklep DE (UE, 0% cła)",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 185.0,
            "bestRoiPct": 37.4,
            "platformProfits": {
                "vinted": {"net_profit_pln": 185.0, "roi_pct": 37.4, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 145.0, "roi_pct": 29.3, "eligible": True},
                "stockx": {"net_profit_pln": 99.0, "roi_pct": 20.0, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "U9060MAC",
                "targetBuyPLN": 523,
                "breakEvenBuyPLN": 645,
                "estSellDays": 6,
                "demandTier": "S",
            },
        },
        # 4. Footpatrol UK DDU trap (>150 EUR -> 16.9% duty + 23% VAT + broker fee)
        {
            "sku": "DH6927-111",
            "styleCode": "DH6927-111",
            "brand": "Jordan",
            "model": "Air Jordan 4 Retro",
            "colorway": "Military Black (UK DDU Trap)",
            "title": "Air Jordan 4 Military Black — Footpatrol UK £145 (Pułapka cła DDU)",
            "source": "footpatrol_uk",
            "sourceName": "Footpatrol UK (DDU)",
            "layer": "eu_retail",
            "url": "https://www.footpatrol.com/product/aj4-military-black-dh6927-111",
            "imageUrl": "",
            "buyPricePLN": 732.0,
            "shippingPLN": 456.0,
            "totalCostPLN": 1188.0,
            "originalPricePLN": 1050.0,
            "discountPct": 0.0,
            "sizesEU": ["41", "42", "45.5"],
            "hotSizes": ["42"],
            "midSizes": ["41", "45.5"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 1320.0,
            "marketHighPLN": 1420.0,
            "marketLowPeerPLN": 1250.0,
            "resaleReferencePLN": 1320.0,
            "resaleFeePLN": 158.0,
            "netProfitPLN": -26.0,
            "roiPct": -2.2,
            "priceGapPct": 10.0,
            "peerStoresCount": 2,
            "resaleCompsCount": 3,
            "grade": "C",
            "matchType": "benchmark",
            "resellScore": 28,
            "sizeTier": "MID",
            "sizeScore": 55,
            "sizeNote": "UK DDU >150 EUR niszczy marżę",
            "traps": [
                {
                    "code": "UK_DDU_CUSTOMS_TRAP",
                    "reason": "UK DDU >150 EUR: cło 16,9% + 23% VAT + 75 zł agencja celna",
                }
            ],
            "trapCodes": ["UK_DDU_CUSTOMS_TRAP"],
            "riskLevel": "high",
            "isRisky": True,
            "confidenceScore": 88,
            "confidenceLabel": "Wysoka",
            "resellLabel": "PUŁAPKA CŁA UK",
            "skuCacheUsed": False,
            "antiFakeRiskScore": 5,
            "antiFakeScore": 95,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": [],
            "antiFakeSummary": "Sklep legalny, ale DDU z UK generuje dopłatę celną",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": -26.0,
            "bestRoiPct": -2.2,
            "platformProfits": {
                "vinted": {"net_profit_pln": -26.0, "roi_pct": -2.2, "eligible": True},
                "stockx": {"net_profit_pln": -118.0, "roi_pct": -9.9, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "DH6927-111",
                "targetBuyPLN": 947,
                "breakEvenBuyPLN": 1190,
                "estSellDays": 12,
                "demandTier": "S",
            },
        },
        # 5. Fake OLX trap (LIKELY_FAKE, antiFakeBlocked=True, isRisky=True)
        {
            "sku": "DH6927-111",
            "styleCode": "DH6927-111",
            "brand": "Jordan",
            "model": "Air Jordan 4 Retro",
            "colorway": "Military Black 1:1 OLX Trap",
            "title": "Air Jordan 4 Military Black 1:1 EU 43 LJR batch bez pudełka i paragonu",
            "source": "olx_pl",
            "sourceName": "OLX.pl",
            "layer": "pl_resale",
            "url": "https://www.olx.pl/d/oferta/aj4-military-black-1-1-ljr",
            "imageUrl": "",
            "buyPricePLN": 320.0,
            "shippingPLN": 15.0,
            "totalCostPLN": 335.0,
            "originalPricePLN": 1480.0,
            "discountPct": 78.4,
            "sizesEU": ["43"],
            "hotSizes": ["43"],
            "midSizes": [],
            "brickSizes": [],
            "condition": "NO_BOX",
            "conditionGrade": "NO_BOX",
            "fetchedAt": now_iso,
            "marketMedianPLN": 1480.0,
            "marketHighPLN": 1590.0,
            "marketLowPeerPLN": 1350.0,
            "resaleReferencePLN": 1480.0,
            "resaleFeePLN": 120.0,
            "netProfitPLN": 1025.0,
            "roiPct": 306.0,
            "priceGapPct": 77.4,
            "peerStoresCount": 2,
            "resaleCompsCount": 4,
            "grade": "C",
            "matchType": "benchmark",
            "resellScore": 8,
            "sizeTier": "HOT",
            "sizeScore": 90,
            "sizeNote": "ZABLOKOWANE PRZEZ TARCZĘ ANTI-FAKE",
            "traps": [
                {
                    "code": "ANTI_FAKE_LIKELY_FAKE",
                    "reason": "Słowa kluczowe repliki (1:1, LJR batch) + cena 78% poniżej rynku",
                }
            ],
            "trapCodes": ["ANTI_FAKE_LIKELY_FAKE"],
            "riskLevel": "critical",
            "isRisky": True,
            "confidenceScore": 15,
            "confidenceLabel": "Bardzo niska",
            "resellLabel": "ZABLOKOWANA PODRÓBKA",
            "skuCacheUsed": False,
            "antiFakeRiskScore": 88,
            "antiFakeScore": 12,
            "antiFakeVerdict": "LIKELY_FAKE",
            "antiFakeBlocked": True,
            "antiFakeFlags": [
                {"severity": "critical", "points": 50, "reason": "Wykryto frazy repliki: 1:1, LJR batch"},
                {"severity": "high", "points": 38, "reason": "Podejrzanie niska cena (22% wartości rynkowej) + brak pudełka i paragonu"},
            ],
            "antiFakeChecks": [
                "OMIŃ OFERTĘ — jawne oznaczenie repliki 1:1 / LJR",
                "Nie płać BLIKiem ani przelewem poza bezpieczną platformą",
                "Sprawdź metkę wewnętrzną, szwy i UV wkładki na legitnych parach",
            ],
            "antiFakeSummary": "LIKELY_FAKE (ryzyko 88/100) — replika 1:1 / LJR na OLX",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 1025.0,
            "bestRoiPct": 306.0,
            "platformProfits": {
                "vinted": {"net_profit_pln": 1025.0, "roi_pct": 306.0, "eligible": False},
            },
            "benchmarkMatch": {
                "sku": "DH6927-111",
                "targetBuyPLN": 947,
                "breakEvenBuyPLN": 1190,
                "estSellDays": 4,
                "demandTier": "S",
            },
        },
        # 6. adidas Samba OG (Grade A, SAFE, HOT)
        {
            "sku": "B75806",
            "styleCode": "B75806",
            "brand": "adidas",
            "model": "Samba OG",
            "colorway": "Cloud White / Core Black",
            "title": "adidas Samba OG Cloud White / Core Black B75806",
            "source": "eobuwie_pl",
            "sourceName": "eobuwie.pl",
            "layer": "pl_retail",
            "url": "https://eobuwie.com.pl/p/adidas-samba-og-b75806",
            "imageUrl": "",
            "buyPricePLN": 259.0,
            "shippingPLN": 0.0,
            "totalCostPLN": 259.0,
            "originalPricePLN": 499.0,
            "discountPct": 48.1,
            "sizesEU": ["38", "39 1/3", "40 2/3", "42", "43 1/3", "44"],
            "hotSizes": ["38", "39 1/3", "42", "43 1/3"],
            "midSizes": ["40 2/3", "44"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 420.0,
            "marketHighPLN": 459.0,
            "marketLowPeerPLN": 399.0,
            "resaleReferencePLN": 420.0,
            "resaleFeePLN": 35.0,
            "netProfitPLN": 126.0,
            "roiPct": 48.6,
            "priceGapPct": 38.3,
            "peerStoresCount": 4,
            "resaleCompsCount": 6,
            "grade": "A",
            "matchType": "sku",
            "resellScore": 82,
            "sizeTier": "HOT",
            "sizeScore": 91,
            "sizeNote": "Błyskawiczny obrót ~4 dni (Quick Flip)",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 93,
            "confidenceLabel": "Bardzo wysoka",
            "resellLabel": "QUICK FLIP",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 3,
            "antiFakeScore": 97,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": [],
            "antiFakeSummary": "Autoryzowany sklep PL (eobuwie.pl)",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 126.0,
            "bestRoiPct": 48.6,
            "platformProfits": {
                "vinted": {"net_profit_pln": 126.0, "roi_pct": 48.6, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 94.0, "roi_pct": 36.3, "eligible": True},
                "stockx": {"net_profit_pln": 41.0, "roi_pct": 15.8, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "B75806",
                "targetBuyPLN": 294,
                "breakEvenBuyPLN": 365,
                "estSellDays": 4,
                "demandTier": "S",
            },
        },
        # 7. Salomon XT-6 GTX (Grade A, SAFE, HOT)
        {
            "sku": "L47450600",
            "styleCode": "L47450600",
            "brand": "Salomon",
            "model": "XT-6 GORE-TEX",
            "colorway": "Black / Ebony / Lunar Rock",
            "title": "Salomon XT-6 GORE-TEX Black / Ebony L47450600",
            "source": "sns_eu",
            "sourceName": "SNS EU",
            "layer": "eu_retail",
            "url": "https://www.sneakersnstuff.com/en/product/salomon-xt-6-gtx-l47450600",
            "imageUrl": "",
            "buyPricePLN": 539.0,
            "shippingPLN": 0.0,
            "totalCostPLN": 539.0,
            "originalPricePLN": 899.0,
            "discountPct": 40.0,
            "sizesEU": ["41 1/3", "42", "42 2/3", "43 1/3", "44", "44 2/3"],
            "hotSizes": ["42 2/3", "43 1/3", "44"],
            "midSizes": ["41 1/3", "42", "44 2/3"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 840.0,
            "marketHighPLN": 899.0,
            "marketLowPeerPLN": 799.0,
            "resaleReferencePLN": 840.0,
            "resaleFeePLN": 73.0,
            "netProfitPLN": 228.0,
            "roiPct": 42.3,
            "priceGapPct": 35.8,
            "peerStoresCount": 3,
            "resaleCompsCount": 3,
            "grade": "A",
            "matchType": "sku",
            "resellScore": 87,
            "sizeTier": "HOT",
            "sizeScore": 89,
            "sizeNote": "Szczyt popytu Q4/Q1 na GORE-TEX",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 91,
            "confidenceLabel": "Wysoka",
            "resellLabel": "GORPCORE GEM",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 2,
            "antiFakeScore": 98,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": [],
            "antiFakeSummary": "Autoryzowany sklep SE/UE (SNS, 0% cła)",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 228.0,
            "bestRoiPct": 42.3,
            "platformProfits": {
                "vinted": {"net_profit_pln": 228.0, "roi_pct": 42.3, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 182.0, "roi_pct": 33.8, "eligible": True},
                "stockx": {"net_profit_pln": 134.0, "roi_pct": 24.9, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "L47450600",
                "targetBuyPLN": 594,
                "breakEvenBuyPLN": 730,
                "estSellDays": 6,
                "demandTier": "A",
            },
        },
        # 8. Asics Gel-Kayano 14 (Grade S, SAFE, HOT)
        {
            "sku": "1201A019-108",
            "styleCode": "1201A019-108",
            "brand": "Asics",
            "model": "Gel-Kayano 14",
            "colorway": "Cream / Black Metallic Plum",
            "title": "Asics Gel-Kayano 14 Cream / Black Metallic Plum 1201A019-108",
            "source": "asphaltgold_eu",
            "sourceName": "Asphaltgold DE",
            "layer": "eu_retail",
            "url": "https://www.asphaltgold.com/en/product/asics-gel-kayano-14-1201a019-108",
            "imageUrl": "",
            "buyPricePLN": 499.0,
            "shippingPLN": 43.0,
            "totalCostPLN": 542.0,
            "originalPricePLN": 729.0,
            "discountPct": 31.6,
            "sizesEU": ["41.5", "42.5", "43.5", "44", "44.5"],
            "hotSizes": ["42.5", "43.5", "44"],
            "midSizes": ["41.5", "44.5"],
            "brickSizes": [],
            "condition": "DS",
            "conditionGrade": "DS",
            "fetchedAt": now_iso,
            "marketMedianPLN": 880.0,
            "marketHighPLN": 950.0,
            "marketLowPeerPLN": 840.0,
            "resaleReferencePLN": 880.0,
            "resaleFeePLN": 82.0,
            "netProfitPLN": 256.0,
            "roiPct": 47.2,
            "priceGapPct": 38.4,
            "peerStoresCount": 3,
            "resaleCompsCount": 4,
            "grade": "S",
            "matchType": "benchmark",
            "resellScore": 90,
            "sizeTier": "HOT",
            "sizeScore": 93,
            "sizeNote": "Najmocniejsza kolorystyka Kayano 14",
            "traps": [],
            "trapCodes": [],
            "riskLevel": "low",
            "isRisky": False,
            "confidenceScore": 92,
            "confidenceLabel": "Bardzo wysoka",
            "resellLabel": "SNIPER GEM",
            "skuCacheUsed": True,
            "antiFakeRiskScore": 2,
            "antiFakeScore": 98,
            "antiFakeVerdict": "SAFE",
            "antiFakeBlocked": False,
            "antiFakeFlags": [],
            "antiFakeChecks": [],
            "antiFakeSummary": "Autoryzowany sklep DE (Asphaltgold, 0% cła)",
            "bestPlatform": "vinted",
            "bestPlatformLabel": "Vinted PL",
            "bestNetProfitPLN": 256.0,
            "bestRoiPct": 47.2,
            "platformProfits": {
                "vinted": {"net_profit_pln": 256.0, "roi_pct": 47.2, "eligible": True},
                "allegro_lokalnie": {"net_profit_pln": 208.0, "roi_pct": 38.4, "eligible": True},
                "stockx": {"net_profit_pln": 168.0, "roi_pct": 31.0, "eligible": True},
            },
            "benchmarkMatch": {
                "sku": "1201A019-108",
                "targetBuyPLN": 546,
                "breakEvenBuyPLN": 765,
                "estSellDays": 5,
                "demandTier": "S",
            },
        },
    ]

    stores_health = [
        {"storeId": "sizeer_pl", "storeName": "Sizeer PL", "layer": "pl_retail", "status": "green", "httpStatus": 200, "latencyMs": 310, "offersCount": 42, "errorType": "none"},
        {"storeId": "eobuwie_pl", "storeName": "eobuwie.pl", "layer": "pl_retail", "status": "green", "httpStatus": 200, "latencyMs": 280, "offersCount": 68, "errorType": "none"},
        {"storeId": "bstn_eu", "storeName": "BSTN DE", "layer": "eu_retail", "status": "green", "httpStatus": 200, "latencyMs": 410, "offersCount": 55, "errorType": "none"},
        {"storeId": "sns_eu", "storeName": "SNS EU", "layer": "eu_retail", "status": "green", "httpStatus": 200, "latencyMs": 390, "offersCount": 49, "errorType": "none"},
        {"storeId": "asphaltgold_eu", "storeName": "Asphaltgold DE", "layer": "eu_retail", "status": "green", "httpStatus": 200, "latencyMs": 420, "offersCount": 37, "errorType": "none"},
        {"storeId": "footpatrol_uk", "storeName": "Footpatrol UK (DDU)", "layer": "eu_retail", "status": "yellow", "httpStatus": 200, "latencyMs": 890, "offersCount": 14, "errorType": "ddu_warning"},
        {"storeId": "olx_pl", "storeName": "OLX.pl", "layer": "pl_resale", "status": "yellow", "httpStatus": 200, "latencyMs": 620, "offersCount": 29, "errorType": "high_fake_rate"},
        {"storeId": "vinted_pl", "storeName": "Vinted PL", "layer": "pl_resale", "status": "green", "httpStatus": 200, "latencyMs": 540, "offersCount": 91, "errorType": "none"},
    ]

    snapshot = {
        "version": "4.0.0",
        "generatedAt": now_iso,
        "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
        "storesConfigured": 43,
        "storesScanned": len(stores_health),
        "offersCount": len(arbitrage),
        "arbitrageCount": len(arbitrage),
        "resellStats": {
            "topGems": 6,
            "hotSizes": 7,
            "brickOnly": 0,
            "riskyBlocked": 2,
            "antiFakeBlocked": 1,
            "antiFakeCaution": 0,
            "skuCacheHits": 6,
            "benchmarkHits": 8,
        },
        "arbitrage": arbitrage,
        "offers": [],
        "health": {
            "totalStores": len(stores_health),
            "green": sum(1 for s in stores_health if s["status"] == "green"),
            "yellow": sum(1 for s in stores_health if s["status"] == "yellow"),
            "red": sum(1 for s in stores_health if s["status"] == "red"),
            "totalOffers": sum(s["offersCount"] for s in stores_health),
            "stores": stores_health,
        },
    }

    # 4 sprzedane flipy w Q4 2026 -> przychód 4 970 zł (46,0% kwartalnego limitu NDG 2026: 10 813,50 zł)
    portfolio = {
        "version": "1.0.0",
        "updatedAt": now_iso,
        "items": [
            {
                "id": "pf_2026_kobe6",
                "purchaseDate": "2026-10-02",
                "sku": "FV4921-600",
                "brand": "Nike",
                "model": "Kobe 6 Protro Reverse Grinch",
                "sizeEU": "43",
                "sourceStore": "Sizeer PL",
                "buyPricePLN": 949.0,
                "buyShippingPLN": 0.0,
                "status": "sold",
                "platform": "StockX",
                "sellPricePLN": 1750.0,
                "feePLN": 218.75,
                "sellShippingPLN": 35.0,
                "soldDate": "2026-10-12",
                "notes": "Q4 2026 flip",
            },
            {
                "id": "pf_2026_aj4mb",
                "purchaseDate": "2026-10-25",
                "sku": "DH6927-111",
                "brand": "Jordan",
                "model": "Air Jordan 4 Military Black",
                "sizeEU": "43",
                "sourceStore": "eobuwie.pl",
                "buyPricePLN": 829.0,
                "buyShippingPLN": 0.0,
                "status": "sold",
                "platform": "Vinted",
                "sellPricePLN": 1480.0,
                "feePLN": 0.0,
                "sellShippingPLN": 8.0,
                "soldDate": "2026-11-05",
                "notes": "Q4 2026 flip",
            },
            {
                "id": "pf_2026_kayano14",
                "purchaseDate": "2026-11-18",
                "sku": "1201A019-108",
                "brand": "Asics",
                "model": "Gel-Kayano 14 Cream Metallic Plum",
                "sizeEU": "42.5",
                "sourceStore": "Asphaltgold DE",
                "buyPricePLN": 499.0,
                "buyShippingPLN": 43.0,
                "status": "sold",
                "platform": "Vinted",
                "sellPricePLN": 880.0,
                "feePLN": 0.0,
                "sellShippingPLN": 8.0,
                "soldDate": "2026-11-28",
                "notes": "Q4 2026 flip",
            },
            {
                "id": "pf_2026_xt6gtx",
                "purchaseDate": "2026-12-03",
                "sku": "L47450600",
                "brand": "Salomon",
                "model": "XT-6 GORE-TEX Black",
                "sizeEU": "43 1/3",
                "sourceStore": "SNS EU",
                "buyPricePLN": 539.0,
                "buyShippingPLN": 0.0,
                "status": "sold",
                "platform": "Allegro Lokalnie",
                "sellPricePLN": 860.0,
                "feePLN": 53.0,
                "sellShippingPLN": 8.0,
                "soldDate": "2026-12-14",
                "notes": "Q4 2026 flip",
            },
        ],
    }
    return snapshot, portfolio


class QuietAuditHTTPHandler(SimpleHTTPRequestHandler):
    """Serwer HTTP z obsługą 204 dla brakującego /favicon.ico i opcjonalnym fallbackiem do scripts/."""

    repo_root: Path = REPO_ROOT

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:
        clean_path = self.path.split("?", 1)[0]
        if clean_path == "/favicon.ico":
            target = Path(self.directory or ".") / "favicon.ico"
            if not target.exists():
                self.send_response(204)
                self.end_headers()
                return
        # Jeśli aplikacja ładuje zewnętrzny skrypt z /scripts/<file> lub /data/<file>, udostępnij read-only z repo
        if clean_path.startswith(("/scripts/", "/data/")):
            local_in_dir = Path(self.directory or ".") / clean_path.lstrip("/")
            if not local_in_dir.exists():
                candidate = (self.repo_root / clean_path.lstrip("/")).resolve()
                try:
                    candidate.relative_to(self.repo_root.resolve())
                except ValueError:
                    candidate = None  # type: ignore[assignment]
                if candidate and candidate.is_file():
                    data = candidate.read_bytes()
                    ctype = "application/javascript; charset=utf-8" if candidate.suffix == ".js" else "application/json; charset=utf-8"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
        super().do_GET()


def start_local_server(directory: Path) -> tuple[ThreadingHTTPServer, str]:
    handler = functools.partial(QuietAuditHTTPHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def launch_browser(pw: Any) -> tuple[Any, str]:
    """Uruchamia headless Chromium z bezpiecznym fallbackiem do /usr/bin/google-chrome."""
    default_exe = pw.chromium.executable_path
    launch_args = ["--disable-dev-shm-usage"]
    if default_exe and os.path.exists(default_exe):
        return pw.chromium.launch(headless=True, args=launch_args), default_exe
    for candidate in CHROME_FALLBACKS:
        if candidate and os.path.exists(candidate):
            return pw.chromium.launch(headless=True, executable_path=candidate, args=launch_args), candidate
    # Ostatnia próba — pozwól Playwrightowi rzucić jasny błąd
    return pw.chromium.launch(headless=True, args=launch_args), str(default_exe)


# ---------------------------------------------------------------------------
# In-page DOM / CSS / WCAG / Layout audit JS (executed via page.evaluate)
# ---------------------------------------------------------------------------

DOM_AUDIT_JS = r"""
() => {
  const innerW = window.innerWidth;
  const scrollW = document.documentElement.scrollWidth;
  const bodyScrollW = document.body ? document.body.scrollWidth : 0;
  const effectiveScrollW = Math.max(scrollW, bodyScrollW);
  const horizontalOverflowPx = Math.max(0, effectiveScrollW - innerW);

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') < 0.05) {
      return false;
    }
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0.5 || rect.height <= 0.5) return false;
    // Sprawdź przodków (np. ukryty .view-panel lub zamknięty modal)
    let cur = el.parentElement;
    while (cur && cur !== document.documentElement) {
      const cs = getComputedStyle(cur);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') < 0.05) {
        return false;
      }
      cur = cur.parentElement;
    }
    return true;
  }

  function isInsideScrollableContainer(el) {
    let cur = el.parentElement;
    while (cur && cur !== document.body && cur !== document.documentElement) {
      const cs = getComputedStyle(cur);
      if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll' || cs.overflow === 'auto' || cs.overflow === 'scroll') &&
          cur.scrollWidth > cur.clientWidth + 1) {
        return true;
      }
      cur = cur.parentElement;
    }
    return false;
  }

  // 1. Elementy wypychające stronę w poziomie
  const overflowOffenders = [];
  if (horizontalOverflowPx > 1) {
    for (const el of document.querySelectorAll('body *')) {
      if (!isVisible(el) || isInsideScrollableContainer(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.right > innerW + 1.5 && r.width > 10) {
        overflowOffenders.push({
          tag: el.tagName.toLowerCase(),
          id: el.id || '',
          cls: String(el.className || '').slice(0, 60),
          right: Math.round(r.right),
          overflowPx: Math.round(r.right - innerW),
          text: (el.innerText || '').trim().slice(0, 45),
        });
        if (overflowOffenders.length >= 8) break;
      }
    }
  }

  // 2. Pomocniki WCAG 2.1 do obliczania kontrastu (z kompozycją alfa i gradientów)
  function parseColor(str) {
    if (!str || str === 'transparent') return { r: 0, g: 0, b: 0, a: 0 };
    const m = str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
    if (!m) return null;
    return {
      r: Number(m[1]),
      g: Number(m[2]),
      b: Number(m[3]),
      a: m[4] !== undefined ? Number(m[4]) : 1,
    };
  }

  function extractGradientAvgColor(bgImg) {
    if (!bgImg || bgImg === 'none' || !bgImg.includes('gradient')) return null;
    const matches = [...bgImg.matchAll(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/gi)];
    if (!matches.length) return null;
    let r = 0, g = 0, b = 0, a = 0;
    for (const m of matches) {
      r += Number(m[1]);
      g += Number(m[2]);
      b += Number(m[3]);
      a += m[4] !== undefined ? Number(m[4]) : 1;
    }
    const n = matches.length;
    return { r: r / n, g: g / n, b: b / n, a: a / n };
  }

  function compositeOver(fg, bg) {
    const a = fg.a;
    if (a >= 0.999) return { r: fg.r, g: fg.g, b: fg.b, a: 1 };
    if (a <= 0.001) return bg;
    return {
      r: fg.r * a + bg.r * (1 - a),
      g: fg.g * a + bg.g * (1 - a),
      b: fg.b * a + bg.b * (1 - a),
      a: 1,
    };
  }

  function effectiveBg(el) {
    const layers = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      const grad = extractGradientAvgColor(cs.backgroundImage);
      const col = parseColor(cs.backgroundColor);
      if (grad && grad.a > 0.01) layers.push(grad);
      if (col && col.a > 0.01) layers.push(col);
      if (col && col.a >= 0.999 && !grad) break;
      cur = cur.parentElement;
    }
    let acc = { r: 11, g: 14, b: 20, a: 1 }; // fallback --bg #0b0e14
    for (let i = layers.length - 1; i >= 0; i--) {
      acc = compositeOver(layers[i], acc);
    }
    return acc;
  }

  function relLum(c) {
    const ch = [c.r, c.g, c.b].map(v => {
      const s = Math.max(0, Math.min(255, v)) / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }

  function contrastRatio(c1, c2) {
    const l1 = relLum(c1), l2 = relLum(c2);
    const hi = Math.max(l1, l2), lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }

  // 3. Audyt kontrastu na widocznych elementach tekstowych i kontrolkach
  const contrastSelector = 'h1, h2, h3, h4, button, a.btn, a.main-tab, .btn, .pill, .tag, .metric-val, .metric-label, .kpi, .kpi-val, .kpi-label, .pf-kpi-val, .fin-banner, .decision-word, .offer-chip, .card-title, th, td, label';
  let contrastChecked = 0;
  let minContrastSeen = 21;
  const contrastFailures = [];
  const seenContrastKeys = new Set();

  for (const el of document.querySelectorAll(contrastSelector)) {
    if (!isVisible(el)) continue;
    // Pomijaj kontenery bez bezpośredniego tekstu (np. <label> zawierające tylko zagnieżdżone dzieci lub ikony)
    const directText = [...el.childNodes]
      .filter(n => n.nodeType === 3)
      .map(n => n.textContent.trim())
      .join(' ')
      .trim();
    const visibleText = (directText || el.innerText || '').trim();
    // Pomiń same emoji / puste
    if (!visibleText || !/[A-Za-z0-9ĄĆĘŁŃÓŚŹŻąćęłńóśźż%zł€£$]/.test(visibleText)) continue;
    // Jeśli element ma widoczne pod-elementy z własnym kolorem i nie ma własnego tekstu, sprawdź dzieci
    if (!directText && el.querySelector('span, b, strong, div, button, a')) continue;

    const cs = getComputedStyle(el);
    const fgRaw = parseColor(cs.color);
    if (!fgRaw) continue;
    const bg = effectiveBg(el);
    const fg = compositeOver(fgRaw, bg);
    const ratio = contrastRatio(fg, bg);
    contrastChecked++;
    if (ratio < minContrastSeen) minContrastSeen = ratio;

    const fontSize = parseFloat(cs.fontSize || '14');
    const fontWeight = parseInt(cs.fontWeight || '400', 10) || 400;
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
    const threshold = isLarge ? 3.0 : 4.5;

    if (ratio < threshold) {
      const key = `${el.tagName}|${el.className}|${cs.color}|${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)}`;
      if (!seenContrastKeys.has(key)) {
        seenContrastKeys.add(key);
        contrastFailures.push({
          tag: el.tagName.toLowerCase(),
          id: el.id || '',
          cls: String(el.className || '').slice(0, 50),
          text: visibleText.slice(0, 45),
          ratio: Math.round(ratio * 100) / 100,
          required: threshold,
          fontSizePx: Math.round(fontSize * 10) / 10,
          fg: cs.color,
          bgApprox: `rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)})`,
        });
      }
    }
  }

  // 4. Audyt przycisków: height >= 28px oraz brak niewidocznych/pustych klikalnych przycisków
  const btnSelector = 'button, a.btn, a.main-tab, a.btn-bm, [role="button"]';
  let buttonsChecked = 0;
  let minButtonHeight = 999;
  const smallButtons = [];
  const invisibleButtons = [];

  for (const btn of document.querySelectorAll(btnSelector)) {
    // Pomiń przyciski wewnątrz nieaktywnego panelu zakładki lub zamkniętego modala
    const inactiveAncestor = btn.closest('.view-panel:not(.active), .modal-backdrop:not(.open), .health-layers.collapsed, [hidden]');
    if (inactiveAncestor) continue;

    const cs = getComputedStyle(btn);
    if (cs.display === 'none') continue;

    const rect = btn.getBoundingClientRect();
    const label = (btn.innerText || btn.getAttribute('aria-label') || btn.getAttribute('title') || '').trim();

    // Przycisk ma display != none, ale jest niewidoczny (opacity ~0, visibility:hidden, albo zerowy rozmiar)
    if (cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') < 0.35 || rect.width < 8 || rect.height < 8) {
      invisibleButtons.push({
        tag: btn.tagName.toLowerCase(),
        id: btn.id || '',
        cls: String(btn.className || '').slice(0, 50),
        text: label.slice(0, 40),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
        opacity: cs.opacity,
        visibility: cs.visibility,
      });
      continue;
    }

    buttonsChecked++;
    if (rect.height < minButtonHeight) minButtonHeight = rect.height;
    if (rect.height < 27.5) {
      smallButtons.push({
        tag: btn.tagName.toLowerCase(),
        id: btn.id || '',
        cls: String(btn.className || '').slice(0, 50),
        text: label.slice(0, 40),
        width: Math.round(rect.width * 10) / 10,
        height: Math.round(rect.height * 10) / 10,
      });
    }
  }

  // 5. Audyt nachodzących nagłówków (h1-h4, .brand, .brand-title) oraz kolizji nagłówka z sąsiednim przyciskiem
  const headingEls = [...document.querySelectorAll('h1, h2, h3, h4, .brand, .brand-title')].filter(isVisible);
  const overlappingHeaders = [];
  for (let i = 0; i < headingEls.length; i++) {
    const a = headingEls[i];
    const ra = a.getBoundingClientRect();
    for (let j = i + 1; j < headingEls.length; j++) {
      const b = headingEls[j];
      if (a.contains(b) || b.contains(a)) continue;
      const rb = b.getBoundingClientRect();
      const ox = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const oy = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (ox > 2 && oy > 2) {
        overlappingHeaders.push({
          a: (a.innerText || '').trim().slice(0, 40),
          b: (b.innerText || '').trim().slice(0, 40),
          overlapPx: { x: Math.round(ox), y: Math.round(oy) },
        });
      }
    }
  }

  return {
    viewportWidth: innerW,
    scrollWidth: effectiveScrollW,
    horizontalOverflowPx,
    horizontalOverflowPass: effectiveScrollW <= innerW + 1,
    overflowOffenders,
    contrastChecked,
    minContrastSeen: Math.round(minContrastSeen * 100) / 100,
    contrastFailures: contrastFailures.slice(0, 20),
    contrastPass: contrastFailures.length === 0,
    buttonsChecked,
    minButtonHeight: minButtonHeight === 999 ? null : Math.round(minButtonHeight * 10) / 10,
    smallButtons: smallButtons.slice(0, 20),
    invisibleButtons: invisibleButtons.slice(0, 10),
    buttonsPass: smallButtons.length === 0 && invisibleButtons.length === 0,
    headersChecked: headingEls.length,
    overlappingHeaders: overlappingHeaders.slice(0, 10),
    headersPass: overlappingHeaders.length === 0,
  };
}
"""


def _safe_screenshot(page: Any, screenshots_dir: Path | None, filename: str) -> str | None:
    if screenshots_dir is None:
        return None
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    out = screenshots_dir / filename
    page.screenshot(path=str(out), full_page=True)
    return str(out)


def _discover_tabs(page: Any) -> list[dict[str, str]]:
    """Wykrywa wszystkie przyciski zakładek (niebędące zewnętrznymi linkami <a>)."""
    return page.evaluate(
        r"""() => {
          const seen = new Set();
          const tabs = [];
          for (const el of document.querySelectorAll('button[data-tab], button[role="tab"], .main-tab[data-tab], .tab-btn[data-tab], [data-view-tab]')) {
            if (el.tagName === 'A') continue;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') continue;
            const key = el.id || el.getAttribute('data-tab') || el.getAttribute('data-view-tab') || (el.innerText || '').trim().slice(0, 30);
            if (seen.has(key)) continue;
            seen.add(key);
            tabs.push({
              id: el.id || '',
              dataTab: el.getAttribute('data-tab') || el.getAttribute('data-view-tab') || '',
              label: (el.innerText || '').trim().slice(0, 60),
            });
          }
          return tabs;
        }"""
    )


def _activate_tab(page: Any, tab: dict[str, str]) -> bool:
    if tab.get("id"):
        loc = page.locator(f"#{tab['id']}").first
        if loc.count() > 0:
            loc.click()
            page.wait_for_timeout(120)
            return True
    if tab.get("dataTab"):
        loc = page.locator(f"[data-tab='{tab['dataTab']}'], [data-view-tab='{tab['dataTab']}']").first
        if loc.count() > 0:
            loc.click()
            page.wait_for_timeout(120)
            return True
    return False


def _probe_current_view_features(page: Any) -> dict[str, Any]:
    """Sprawdza obecność i widoczność kluczowych komponentów w aktualnie aktywnym widoku."""
    return page.evaluate(
        r"""() => {
          function isVis(el) {
            if (!el) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') < 0.05) return false;
            const r = el.getBoundingClientRect();
            if (r.width <= 1 || r.height <= 1) return false;
            let cur = el.parentElement;
            while (cur && cur !== document.documentElement) {
              const pcs = getComputedStyle(cur);
              if (pcs.display === 'none' || pcs.visibility === 'hidden') return false;
              cur = cur.parentElement;
            }
            return true;
          }

          const bodyText = document.body ? (document.body.innerText || '') : '';

          // 1. Sniper Deal Card / Decision Card
          const dealCards = [...document.querySelectorAll('article.card, .deal-card, .sniper-card, .decision-banner')].filter(isVis);

          // 2. ROI %
          const hasRoi = /ROI\s*[:\s]?\s*[+-]?\d+(?:[.,]\d+)?%|[+-]?\d+(?:[.,]\d+)?%\s*ROI/i.test(bodyText);

          // 3. Anti-Fake badge
          const afNodes = [...document.querySelectorAll('[class*="tag-af"], [class*="tag-SAFE"], [class*="tag-CAUTION"], [class*="tag-HIGH_RISK"], [class*="tag-LIKELY_FAKE"], [data-antifake], #antiFakeBox, #antiFakePanel')].filter(isVis);
          const afVerdicts = [...new Set((bodyText.match(/\b(SAFE|CAUTION|HIGH_RISK|LIKELY_FAKE)\b/g) || []))];

          // 4. Hold-vs-Flip
          const holdMatch = /(Hold[\s-]*vs[\s-]*Flip|QUICK\s*FLIP\s*TERAZ|SHORT\s*HOLD|LONG\s*HOLD|Annualized\s*ROI|Roczny\s*ROI|Rekomendacja\s*Hold)/i.test(bodyText);
          const holdNodes = [...document.querySelectorAll('[id*="hold" i], [class*="hold-vs-flip" i], [data-widget*="hold" i]')].filter(isVis);

          // 5. Mapa rozmiarów EU/US/CM (wymagane wszystkie 3 jednostki: EU, US i CM!)
          const hasEu = /\bEU\s*\d{2}/i.test(bodyText) || /\bEU\b/.test(bodyText);
          const hasUs = /\bUS\s*[MW]?\s*\d{1,2}/i.test(bodyText) || /\bUS\b/.test(bodyText);
          const hasCm = /\b\d{2}(?:[.,]\d)?\s*cm\b/i.test(bodyText) || /\bCM\b[\s\S]{0,40}\b\d{2}(?:[.,]\d)?\b/i.test(bodyText);
          const sizeMapNodes = [...document.querySelectorAll('[id*="size" i], [class*="size-map" i], [class*="size-matrix" i], [data-widget*="size" i]')].filter(isVis);

          // 6. Watchlista Top 150 SKU (widoczna sekcja/tabela/lista, nie sam ukryty <datalist>!)
          const watchlistContainers = [...document.querySelectorAll('[id*="watch" i], [id*="top150" i], [id*="bench" i], [class*="watchlist" i], [data-widget*="watch" i], section, .panel, .panel-box')].filter(el => {
            if (!isVis(el)) return false;
            const txt = (el.innerText || '');
            return /(Watchlist|Top\s*150|150\s*SKU|Baza\s*150)/i.test(txt);
          });
          // Policz widoczne wiersze / karty z SKU (nie opcje datalist)
          const skuPattern = /\b(?:DD1391-100|FV4921-600|DH6927-111|U9060MAC|B75806|L47450600|1201A019-108|CW2288-111|M2002RDA)\b/;
          let watchlistItemCount = 0;
          let watchlistSearchSelector = null;
          for (const c of watchlistContainers) {
            const rows = [...c.querySelectorAll('tbody tr, .watchlist-row, .sku-row, .sku-card, .wl-row, [data-sku]')].filter(isVis);
            if (rows.length > watchlistItemCount) {
              watchlistItemCount = rows.length;
              const inp = c.querySelector('input[type="search"], input[type="text"]');
              if (inp && isVis(inp)) {
                watchlistSearchSelector = inp.id ? `#${inp.id}` : null;
              }
            }
          }

          // 7. Alokator Kapitału 0-1 + przycisk budżetu 10 000 zł
          const allocatorContainers = [...document.querySelectorAll('[id*="alloc" i], [id*="knapsack" i], [class*="alloc" i], [data-widget*="alloc" i], section, .panel, .panel-box')].filter(el => {
            if (!isVis(el)) return false;
            return /(Alokator\s*Kapitału|Knapsack|Plecak\s*0[-–]1|Alokacja\s*kapitału|Optymalizator\s*budżetu)/i.test(el.innerText || '');
          });
          let budget10kBtnId = null;
          let budget10kBtnText = null;
          for (const btn of document.querySelectorAll('button, [role="button"]')) {
            if (!isVis(btn)) continue;
            const t = (btn.innerText || '').replace(/\u00a0/g, ' ').trim();
            if (/10[\s.,]?000\s*(zł|pln)?/i.test(t) || btn.getAttribute('data-budget') === '10000') {
              budget10kBtnId = btn.id || null;
              budget10kBtnText = t;
              break;
            }
          }

          // 8. Pasek limitu NDG 2026
          const ndgBar = document.querySelector('#finNdgBar, .ndg-bar-fill, [data-ndg-bar]');
          const ndgVisible = isVis(ndgBar) || (ndgBar && isVis(ndgBar.parentElement));
          const ndgWidthStyle = ndgBar ? (ndgBar.style.width || '') : '';
          const ndgWidthPx = ndgBar ? Math.round(ndgBar.getBoundingClientRect().width) : 0;
          const hasNdg2026Text = /NDG/i.test(bodyText) && /(10[\s\u00a0]?813[,.]50|2026)/i.test(bodyText);

          // 9. Tabela 43 sklepów + filtr Tier 1
          const storeMatrixContainers = [...document.querySelectorAll('[id*="store" i], [id*="matrix" i], [id*="smoke" i], [class*="store-matrix" i], [data-widget*="store" i], section, .panel, .panel-box')].filter(el => {
            if (!isVis(el)) return false;
            return /(43\s*sklep|Matryca\s*(?:43|Sklep|Anti-Bot)|Rollout\s*43|Tier\s*1)/i.test(el.innerText || '');
          });
          let storeTableRowCount = 0;
          let tier1ControlFound = false;
          for (const c of storeMatrixContainers) {
            const rows = [...c.querySelectorAll('tbody tr, .store-matrix-row, [data-tier]')].filter(isVis);
            if (rows.length > storeTableRowCount) storeTableRowCount = rows.length;
          }
          for (const el of document.querySelectorAll('button, [role="button"], select option')) {
            const t = (el.innerText || el.textContent || '').trim();
            if (/^Tier\s*1\b/i.test(t) || el.getAttribute('data-tier') === '1' || el.getAttribute('value') === '1') {
              const owner = el.tagName === 'OPTION' ? el.closest('select') : el;
              if (owner && isVis(owner)) {
                tier1ControlFound = true;
                break;
              }
            }
          }

          // Brand filter Nike
          let nikeBrandBtnFound = false;
          for (const btn of document.querySelectorAll('button, [role="button"]')) {
            if (!isVis(btn)) continue;
            if ((btn.getAttribute('data-brand') || '').toLowerCase() === 'nike' || (btn.innerText || '').trim() === 'Nike') {
              nikeBrandBtnFound = true;
              break;
            }
          }

          return {
            dealCardCount: dealCards.length,
            hasRoi,
            antiFakeFound: afNodes.length > 0 && afVerdicts.length > 0,
            antiFakeVerdicts: afVerdicts,
            holdVsFlipFound: holdMatch || holdNodes.length > 0,
            sizeMapEuUsCmFound: hasEu && hasUs && hasCm,
            sizeMapDetails: { hasEu, hasUs, hasCm, widgetNodes: sizeMapNodes.length },
            watchlistFound: watchlistContainers.length > 0 && watchlistItemCount >= 5,
            watchlistItemCount,
            watchlistSearchSelector,
            allocatorFound: allocatorContainers.length > 0,
            budget10kBtnFound: Boolean(budget10kBtnText),
            budget10kBtnId,
            budget10kBtnText,
            ndg2026Found: Boolean(ndgVisible && hasNdg2026Text && (ndgWidthPx > 2 || (ndgWidthStyle && ndgWidthStyle !== '0%'))),
            ndgDetails: { ndgVisible: Boolean(ndgVisible), ndgWidthStyle, ndgWidthPx, hasNdg2026Text },
            storeMatrix43Found: storeTableRowCount >= 35 && tier1ControlFound,
            storeTableRowCount,
            tier1ControlFound,
            nikeBrandBtnFound,
          };
        }"""
    )


def _test_watchlist_search(page: Any) -> dict[str, Any]:
    """Interaktywnie wpisuje 'Kobe' w wyszukiwarkę Watchlisty Top 150 SKU i weryfikuje filtrowanie."""
    return page.evaluate(
        r"""() => {
          function isVis(el) {
            if (!el) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 1 && r.height > 1;
          }
          const containers = [...document.querySelectorAll('[id*="watch" i], [id*="top150" i], [id*="bench" i], [class*="watchlist" i], [data-widget*="watch" i], section, .panel, .panel-box')].filter(el =>
            isVis(el) && /(Watchlist|Top\s*150|150\s*SKU|Baza\s*150)/i.test(el.innerText || '')
          );
          let best = null;
          let maxRows = 0;
          for (const c of containers) {
            const rows = [...c.querySelectorAll('tbody tr, .watchlist-row, .sku-row, .sku-card, .wl-row, [data-sku]')].filter(isVis);
            const inp = [...c.querySelectorAll('input[type="search"], input[type="text"]')].find(isVis);
            if (rows.length > maxRows && inp) {
              maxRows = rows.length;
              best = { c, inp, beforeCount: rows.length };
            }
          }
          if (!best) return { tested: false, passed: false, reason: 'Nie znaleziono widocznej Watchlisty Top 150 SKU z polem wyszukiwania' };

          best.inp.value = 'Kobe';
          best.inp.dispatchEvent(new Event('input', { bubbles: true }));
          best.inp.dispatchEvent(new Event('change', { bubbles: true }));

          const afterRows = [...best.c.querySelectorAll('tbody tr, .watchlist-row, .sku-row, .sku-card, .wl-row, [data-sku]')].filter(isVis);
          const hasKobe = afterRows.some(r => /Kobe|FV4921-600/i.test(r.innerText || ''));

          // Reset wyszukiwania
          best.inp.value = '';
          best.inp.dispatchEvent(new Event('input', { bubbles: true }));
          best.inp.dispatchEvent(new Event('change', { bubbles: true }));

          const passed = best.beforeCount >= 5 && afterRows.length >= 1 && afterRows.length < best.beforeCount && hasKobe;
          return {
            tested: true,
            passed,
            beforeCount: best.beforeCount,
            afterCount: afterRows.length,
            hasKobe,
          };
        }"""
    )


def _test_capital_allocator_10k(page: Any) -> dict[str, Any]:
    """Interaktywnie klika budżet `10 000 zł` w Alokatorze Kapitału 0-1 i weryfikuje wynik."""
    btn_info = page.evaluate(
        r"""() => {
          function isVis(el) {
            if (!el) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 1 && r.height > 1;
          }
          const containers = [...document.querySelectorAll('[id*="alloc" i], [id*="knapsack" i], [class*="alloc" i], [data-widget*="alloc" i], section, .panel, .panel-box')].filter(el =>
            isVis(el) && /(Alokator\s*Kapitału|Knapsack|Plecak\s*0[-–]1|Alokacja\s*kapitału|Optymalizator\s*budżetu)/i.test(el.innerText || '')
          );
          if (!containers.length) return { found: false };
          // Preferuj najmniejszy (najbardziej konkretny) kontener
          containers.sort((a, b) => (a.innerText || '').length - (b.innerText || '').length);
          const box = containers[0];
          const btn = [...box.querySelectorAll('button, [role="button"]')].find(b => {
            if (!isVis(b)) return false;
            const t = (b.innerText || '').replace(/\u00a0/g, ' ').trim();
            return /10[\s.,]?000\s*(zł|pln)?/i.test(t) || b.getAttribute('data-budget') === '10000';
          });
          if (!btn) return { found: true, btnFound: false };
          btn.setAttribute('data-audit-target', 'alloc-10k');
          box.setAttribute('data-audit-target', 'alloc-box');
          return { found: true, btnFound: true, label: (btn.innerText || '').trim() };
        }"""
    )
    if not btn_info.get("found"):
        return {"tested": False, "passed": False, "reason": "Brak widocznego Alokatora Kapitału 0-1"}
    if not btn_info.get("btnFound"):
        return {"tested": False, "passed": False, "reason": "Brak przycisku budżetu 10 000 zł w Alokatorze Kapitału"}

    page.locator("[data-audit-target='alloc-10k']").first.click()
    page.wait_for_timeout(150)

    after = page.evaluate(
        r"""() => {
          const box = document.querySelector("[data-audit-target='alloc-box']");
          if (!box) return { ok: false };
          const txt = (box.innerText || '').replace(/\u00a0/g, ' ');
          const has10k = /10[\s.,]?000/i.test(txt);
          const hasProfitOrRoi = /(zysk|profit|ROI|par|koszyk|wybrane)/i.test(txt) && /\d+\s*zł/i.test(txt);
          const hasNumbers = (txt.match(/\d+\s*zł/gi) || []).length >= 2;
          return { ok: has10k && hasProfitOrRoi && hasNumbers, has10k, hasProfitOrRoi, hasNumbers, excerpt: txt.slice(0, 180) };
        }"""
    )
    return {"tested": True, "passed": bool(after.get("ok")), **after}


def _test_store_matrix_tier1(page: Any) -> dict[str, Any]:
    """Interaktywnie klika/wybiera filtr `Tier 1` w tabeli 43 sklepów i sprawdza zawężenie do ~20 sklepów."""
    info = page.evaluate(
        r"""() => {
          function isVis(el) {
            if (!el) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 1 && r.height > 1;
          }
          const containers = [...document.querySelectorAll('[id*="store" i], [id*="matrix" i], [id*="smoke" i], [class*="store-matrix" i], [data-widget*="store" i], section, .panel, .panel-box')].filter(el =>
            isVis(el) && /(43\s*sklep|Matryca\s*(?:43|Sklep|Anti-Bot)|Rollout\s*43|Tier\s*1)/i.test(el.innerText || '')
          );
          function countStoreRows(el) {
            const tierRows = [...el.querySelectorAll('[data-tier-row]')].filter(isVis);
            if (tierRows.length > 0) return tierRows.length;
            return [...el.querySelectorAll('tbody tr, .store-matrix-row')].filter(isVis).length;
          }
          let best = null;
          let bestRows = 0;
          for (const c of containers) {
            const n = countStoreRows(c);
            if (n >= 35) {
              if (!best || (n <= bestRows && best.contains(c)) || (n < bestRows && n >= 40)) {
                bestRows = n;
                best = c;
              }
            } else if (!best && n > bestRows) {
              bestRows = n;
              best = c;
            }
          }
          if (!best || bestRows < 35) {
            return { found: false, beforeRows: bestRows };
          }
          best.setAttribute('data-audit-target', 'store43-box');
          // Szukaj przycisku Tier 1 albo <select> z opcją Tier 1
          const btn = [...best.querySelectorAll('button, [role="button"]')].find(b =>
            isVis(b) && (/^Tier\s*1\b/i.test((b.innerText || '').trim()) || b.getAttribute('data-tier') === '1')
          );
          if (btn) {
            btn.setAttribute('data-audit-target', 'store43-tier1-btn');
            return { found: true, mode: 'button', beforeRows: bestRows, label: (btn.innerText || '').trim() };
          }
          const sel = [...best.querySelectorAll('select')].find(s =>
            isVis(s) && [...s.options].some(o => /^Tier\s*1\b/i.test((o.textContent || '').trim()) || o.value === '1')
          );
          if (sel) {
            sel.setAttribute('data-audit-target', 'store43-tier1-sel');
            const opt = [...sel.options].find(o => /^Tier\s*1\b/i.test((o.textContent || '').trim()) || o.value === '1');
            return { found: true, mode: 'select', beforeRows: bestRows, value: opt ? opt.value : '1' };
          }
          return { found: true, mode: 'none', beforeRows: bestRows };
        }"""
    )
    if not info.get("found"):
        return {"tested": False, "passed": False, "reason": f"Brak tabeli 43 sklepów (widocznych wierszy: {info.get('beforeRows', 0)})"}
    if info.get("mode") == "none":
        return {"tested": False, "passed": False, "reason": "Brak kontrolki filtra Tier 1 w tabeli 43 sklepów", "beforeRows": info.get("beforeRows")}

    if info["mode"] == "button":
        page.locator("[data-audit-target='store43-tier1-btn']").first.click()
    else:
        page.locator("[data-audit-target='store43-tier1-sel']").first.select_option(info["value"])
    page.wait_for_timeout(150)

    after_rows = page.evaluate(
        r"""() => {
          function isVis(el) {
            if (!el) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 1 && r.height > 1;
          }
          const box = document.querySelector("[data-audit-target='store43-box']");
          const scope = box || document;
          const tierRows = [...scope.querySelectorAll('[data-tier-row]')].filter(isVis);
          if (tierRows.length > 0) return tierRows.length;
          if (!box) return 0;
          return [...box.querySelectorAll('tbody tr, .store-matrix-row')].filter(isVis).length;
        }"""
    )
    before_rows = int(info["beforeRows"])
    passed = before_rows >= 40 and 15 <= after_rows <= 25 and after_rows < before_rows
    return {
        "tested": True,
        "passed": passed,
        "beforeRows": before_rows,
        "afterTier1Rows": after_rows,
    }


def _test_brand_nike_filter(page: Any) -> dict[str, Any]:
    """Klika filtr marki `Nike` na Dashboardzie i sprawdza, czy zostają wyłącznie karty Nike."""
    btn = page.locator("#brandPills button[data-brand='Nike'], button[data-brand='Nike']").first
    if btn.count() == 0 or not btn.is_visible():
        return {"tested": False, "passed": False, "reason": "Brak widocznego przycisku filtra marki Nike"}

    before_cards = page.locator("article.card:visible").count()
    btn.click()
    page.wait_for_timeout(150)
    after_texts = page.evaluate(
        r"""() => [...document.querySelectorAll('article.card')]
            .filter(el => getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().height > 1)
            .map(el => (el.innerText || '').trim())"""
    )
    # Reset do "Wszystkie marki"
    all_btn = page.locator("#brandPills button[data-brand=''], button[data-brand='']").first
    if all_btn.count() > 0 and all_btn.is_visible():
        all_btn.click()
        page.wait_for_timeout(100)

    only_nike = len(after_texts) >= 1 and all("nike" in t.lower() or "kobe" in t.lower() for t in after_texts)
    passed = before_cards >= 2 and only_nike and len(after_texts) < before_cards
    return {
        "tested": True,
        "passed": passed,
        "beforeCards": before_cards,
        "afterNikeCards": len(after_texts),
        "onlyNike": only_nike,
    }


def audit_quick_flip(
    browser: Any,
    base_url: str,
    viewport: dict[str, Any],
    screenshots_dir: Path | None,
) -> dict[str, Any]:
    vp_name = viewport["name"]
    context = browser.new_context(
        viewport={"width": viewport["width"], "height": viewport["height"]},
        is_mobile=viewport["is_mobile"],
        device_scale_factor=2 if viewport["is_mobile"] else 1,
    )
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    url = f"{base_url}/quick_flip.html"
    page.goto(url, wait_until="networkidle", timeout=20000)
    page.evaluate("() => { try { localStorage.clear(); } catch {} }")
    page.reload(wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(200)

    dom_initial = page.evaluate(DOM_AUDIT_JS)
    features_initial = _probe_current_view_features(page)
    shot = _safe_screenshot(page, screenshots_dir, f"quick_flip_{vp_name}.png")

    # Interaktywny test presetów (fake OLX trap + Footpatrol UK DDU trap + powrót do vinted_ok)
    preset_results: dict[str, Any] = {}
    fake_btn = page.locator("[data-preset='fake_trap']").first
    if fake_btn.count() > 0 and fake_btn.is_visible():
        fake_btn.click()
        page.wait_for_timeout(150)
        fake_txt = page.locator("#decisionCard, #kpiCards, #antiFakeBox").all_inner_texts()
        joined_fake = " ".join(fake_txt)
        preset_results["fake_trap"] = {
            "clicked": True,
            "showsFakeVerdict": bool(re.search(r"\b(LIKELY_FAKE|HIGH_RISK)\b", joined_fake)),
            "showsSkipDecision": "OMIŃ" in joined_fake.upper(),
            "overflowAfter": page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
        }
    else:
        preset_results["fake_trap"] = {"clicked": False, "showsFakeVerdict": False, "showsSkipDecision": False}

    uk_btn = page.locator("[data-preset='uk_trap']").first
    if uk_btn.count() > 0 and uk_btn.is_visible():
        uk_btn.click()
        page.wait_for_timeout(150)
        joined_uk = " ".join(page.locator("#decisionCard, #kpiCards, #antiFakeBox").all_inner_texts())
        preset_results["uk_trap"] = {
            "clicked": True,
            "showsCustomsOrDdu": bool(re.search(r"(cło|VAT|DDU|150\s*EUR|import)", joined_uk, re.I)),
            "overflowAfter": page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
        }

    vinted_btn = page.locator("[data-preset='vinted_ok']").first
    if vinted_btn.count() > 0 and vinted_btn.is_visible():
        vinted_btn.click()
        page.wait_for_timeout(120)

    # Sprawdź dodatkowe zakładki na quick_flip.html (jeśli Subagent A/B dodał taby)
    tabs = _discover_tabs(page)
    extra_views: list[dict[str, Any]] = []
    agg_features = dict(features_initial)
    watchlist_search = _test_watchlist_search(page) if features_initial.get("watchlistFound") else {"tested": False, "passed": False}
    alloc_10k = _test_capital_allocator_10k(page) if features_initial.get("allocatorFound") else {"tested": False, "passed": False}
    store_tier1 = _test_store_matrix_tier1(page) if features_initial.get("storeMatrix43Found") else {"tested": False, "passed": False}

    for idx, tab in enumerate(tabs):
        if _activate_tab(page, tab):
            td = page.evaluate(DOM_AUDIT_JS)
            tf = _probe_current_view_features(page)
            extra_views.append({"tab": tab, "dom": td, "features": tf})
            for k in ("holdVsFlipFound", "sizeMapEuUsCmFound", "watchlistFound", "allocatorFound", "ndg2026Found", "storeMatrix43Found", "hasRoi", "antiFakeFound"):
                if tf.get(k):
                    agg_features[k] = True
            if tf.get("watchlistFound") and not watchlist_search.get("passed"):
                watchlist_search = _test_watchlist_search(page)
            if tf.get("allocatorFound") and not alloc_10k.get("passed"):
                alloc_10k = _test_capital_allocator_10k(page)
            if tf.get("storeMatrix43Found") and not store_tier1.get("passed"):
                store_tier1 = _test_store_matrix_tier1(page)

    # Zbierz zbiorcze metryki DOM ze wszystkich widoków quick_flip
    all_doms = [dom_initial, *[v["dom"] for v in extra_views]]
    context.close()

    return {
        "app": "quick_flip",
        "url": url,
        "viewport": vp_name,
        "screenshot": shot,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
        "dom": dom_initial,
        "extraTabViews": extra_views,
        "horizontalOverflowPass": all(d["horizontalOverflowPass"] for d in all_doms)
        and all(v.get("overflowAfter", True) for v in preset_results.values()),
        "contrastPass": all(d["contrastPass"] for d in all_doms),
        "buttonsPass": all(d["buttonsPass"] for d in all_doms),
        "headersPass": all(d["headersPass"] for d in all_doms),
        "features": agg_features,
        "interactions": {
            "presets": preset_results,
            "watchlistSearch": watchlist_search,
            "capitalAllocator10k": alloc_10k,
            "storeMatrixTier1": store_tier1,
        },
    }


def audit_dashboard(
    browser: Any,
    base_url: str,
    viewport: dict[str, Any],
    screenshots_dir: Path | None,
) -> dict[str, Any]:
    vp_name = viewport["name"]
    context = browser.new_context(
        viewport={"width": viewport["width"], "height": viewport["height"]},
        is_mobile=viewport["is_mobile"],
        device_scale_factor=2 if viewport["is_mobile"] else 1,
    )
    page = context.new_page()
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    url = f"{base_url}/index.html"
    page.goto(url, wait_until="networkidle", timeout=20000)
    page.evaluate("() => { try { localStorage.clear(); } catch {} }")
    page.reload(wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(250)

    # Widok 1 (Feed) — sprawdź DOM, deal cards, filtr Nike, oraz przełącznik Anti-Trap/Risky (fake OLX + UK DDU)
    dom_feed = page.evaluate(DOM_AUDIT_JS)
    feat_feed = _probe_current_view_features(page)
    shots: dict[str, str] = {}
    s0 = _safe_screenshot(page, screenshots_dir, f"dashboard_feed_{vp_name}.png")
    if s0:
        shots["feed"] = s0

    nike_filter = _test_brand_nike_filter(page)

    # Sprawdź pojawienie się badge LIKELY_FAKE po wyłączeniu #btnHideRisky i ustawieniu minProfit=0
    risky_toggle_result: dict[str, Any] = {"tested": False, "showsLikelyFake": False, "showsUkTrap": False}
    hide_risky_btn = page.locator("#btnHideRisky").first
    min_prof_sel = page.locator("#fMinProfit").first
    if hide_risky_btn.count() > 0 and hide_risky_btn.is_visible():
        if min_prof_sel.count() > 0:
            min_prof_sel.select_option("0")
        hide_risky_btn.click()
        page.wait_for_timeout(150)
        feed_txt = page.locator("#feedGrid").inner_text()
        risky_toggle_result = {
            "tested": True,
            "showsLikelyFake": "LIKELY_FAKE" in feed_txt,
            "showsUkTrap": bool(re.search(r"(Footpatrol|UK_DDU|DDU)", feed_txt, re.I)),
            "cardsWhenRiskyShown": page.locator("article.card:visible").count(),
        }
        # Przywróć filtr Hide Risky
        hide_risky_btn.click()
        page.wait_for_timeout(100)

    # Przejdź przez wszystkie zakładki Dashboardu (Feed, Portfolio, Finance + ewentualne nowe taby Pro Widgets!)
    tabs = _discover_tabs(page)
    tab_reports: list[dict[str, Any]] = []
    agg_features = dict(feat_feed)
    watchlist_search = _test_watchlist_search(page) if feat_feed.get("watchlistFound") else {"tested": False, "passed": False}
    alloc_10k = _test_capital_allocator_10k(page) if feat_feed.get("allocatorFound") else {"tested": False, "passed": False}
    store_tier1 = _test_store_matrix_tier1(page) if feat_feed.get("storeMatrix43Found") else {"tested": False, "passed": False}

    for idx, tab in enumerate(tabs):
        tab_key = tab.get("dataTab") or tab.get("id") or f"tab{idx}"
        if tab_key == "feed":
            tab_reports.append({"tab": tab, "dom": dom_feed, "features": feat_feed})
            continue
        if not _activate_tab(page, tab):
            continue
        td = page.evaluate(DOM_AUDIT_JS)
        tf = _probe_current_view_features(page)
        tab_reports.append({"tab": tab, "dom": td, "features": tf})

        safe_key = re.sub(r"[^a-zA-Z0-9_-]+", "_", tab_key).strip("_") or f"tab{idx}"
        if safe_key in ("watchlist", "allocator", "finance", "portfolio") or idx >= 3:
            st_shot = _safe_screenshot(page, screenshots_dir, f"dashboard_{safe_key}_{vp_name}.png")
            if st_shot:
                shots[safe_key] = st_shot

        for k in (
            "hasRoi",
            "antiFakeFound",
            "holdVsFlipFound",
            "sizeMapEuUsCmFound",
            "watchlistFound",
            "allocatorFound",
            "ndg2026Found",
            "storeMatrix43Found",
            "nikeBrandBtnFound",
        ):
            if tf.get(k):
                agg_features[k] = True
        if tf.get("ndg2026Found"):
            agg_features["ndgDetails"] = tf.get("ndgDetails")
        if tf.get("sizeMapEuUsCmFound"):
            agg_features["sizeMapDetails"] = tf.get("sizeMapDetails")
        if tf.get("watchlistFound") and not watchlist_search.get("passed"):
            watchlist_search = _test_watchlist_search(page)
        if tf.get("allocatorFound") and not alloc_10k.get("passed"):
            alloc_10k = _test_capital_allocator_10k(page)
        if tf.get("storeMatrix43Found") and not store_tier1.get("passed"):
            store_tier1 = _test_store_matrix_tier1(page)

    all_doms = [r["dom"] for r in tab_reports] or [dom_feed]
    context.close()

    return {
        "app": "dashboard",
        "url": url,
        "viewport": vp_name,
        "screenshots": shots,
        "consoleErrors": console_errors,
        "pageErrors": page_errors,
        "tabsVisited": [t["tab"] for t in tab_reports],
        "domByTab": {
            (t["tab"].get("dataTab") or t["tab"].get("id") or f"tab{i}"): t["dom"]
            for i, t in enumerate(tab_reports)
        },
        "horizontalOverflowPass": all(d["horizontalOverflowPass"] for d in all_doms),
        "contrastPass": all(d["contrastPass"] for d in all_doms),
        "buttonsPass": all(d["buttonsPass"] for d in all_doms),
        "headersPass": all(d["headersPass"] for d in all_doms),
        "features": agg_features,
        "interactions": {
            "brandNikeFilter": nike_filter,
            "riskyAndAntiFakeToggle": risky_toggle_result,
            "watchlistSearch": watchlist_search,
            "capitalAllocator10k": alloc_10k,
            "storeMatrixTier1": store_tier1,
        },
    }


def collect_defects(results_by_vp: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Wyznacza precyzyjną listę defektów do naprawy dla obu aplikacji i obu viewportów."""
    defects: list[dict[str, Any]] = []

    def add(scope: str, viewport: str, check: str, detail: Any) -> None:
        defects.append({"scope": scope, "viewport": viewport, "check": check, "detail": detail})

    for vp_name, pair in results_by_vp.items():
        qf = pair["quick_flip"]
        db = pair["dashboard"]

        # 1. Wspólne wymagania techniczne na obu aplikacjach
        for app_res in (qf, db):
            app = app_res["app"]
            if app_res["consoleErrors"]:
                add(app, vp_name, "console_error", app_res["consoleErrors"][:5])
            if app_res["pageErrors"]:
                add(app, vp_name, "pageerror", app_res["pageErrors"][:5])
            if not app_res["horizontalOverflowPass"]:
                offending = []
                if app == "quick_flip":
                    offending = app_res["dom"].get("overflowOffenders", [])
                else:
                    for tname, tdom in app_res["domByTab"].items():
                        if not tdom["horizontalOverflowPass"]:
                            offending.append({"tab": tname, "overflowPx": tdom["horizontalOverflowPx"], "offenders": tdom["overflowOffenders"]})
                add(app, vp_name, "horizontal_overflow", offending)
            if not app_res["buttonsPass"]:
                bad_btns = []
                if app == "quick_flip":
                    bad_btns = {"small": app_res["dom"]["smallButtons"], "invisible": app_res["dom"]["invisibleButtons"]}
                else:
                    for tname, tdom in app_res["domByTab"].items():
                        if not tdom["buttonsPass"]:
                            bad_btns.append({"tab": tname, "small": tdom["smallButtons"], "invisible": tdom["invisibleButtons"]})
                add(app, vp_name, "button_height_or_visibility", bad_btns)
            if not app_res["headersPass"]:
                overlaps = []
                if app == "quick_flip":
                    overlaps = app_res["dom"]["overlappingHeaders"]
                else:
                    for tname, tdom in app_res["domByTab"].items():
                        if not tdom["headersPass"]:
                            overlaps.append({"tab": tname, "overlaps": tdom["overlappingHeaders"]})
                add(app, vp_name, "overlapping_headers", overlaps)
            if not app_res["contrastPass"]:
                fails = []
                if app == "quick_flip":
                    fails = app_res["dom"]["contrastFailures"]
                else:
                    for tname, tdom in app_res["domByTab"].items():
                        if not tdom["contrastPass"]:
                            fails.append({"tab": tname, "failures": tdom["contrastFailures"]})
                add(app, vp_name, "text_contrast_wcag_aa", fails)

            if not app_res["features"].get("hasRoi"):
                add(app, vp_name, "roi_pct_visible", "Brak widocznego wskaźnika ROI %")
            if not app_res["features"].get("antiFakeFound"):
                add(app, vp_name, "antifake_badge_visible", "Brak widocznego badge Anti-Fake (SAFE/CAUTION/LIKELY_FAKE)")

        # 2. Wymagania specyficzne dla Quick-Flip
        if qf["features"].get("dealCardCount", 0) < 1:
            add("quick_flip", vp_name, "decision_card_visible", "Brak widocznej karty decyzji Quick-Flip")
        fake_p = qf["interactions"]["presets"].get("fake_trap", {})
        if not (fake_p.get("showsFakeVerdict") and fake_p.get("showsSkipDecision")):
            add("quick_flip", vp_name, "antifake_preset_interaction", fake_p)

        # 3. Wymagania specyficzne dla Dashboardu
        if db["features"].get("dealCardCount", 0) < 4:
            add("dashboard", vp_name, "sniper_deal_cards", f"Oczekiwano >=4 widocznych Sniper Deal Cards, wykryto: {db['features'].get('dealCardCount', 0)}")
        if not db["interactions"]["brandNikeFilter"].get("passed"):
            add("dashboard", vp_name, "brand_filter_nike", db["interactions"]["brandNikeFilter"])
        if not db["interactions"]["riskyAndAntiFakeToggle"].get("showsLikelyFake"):
            add("dashboard", vp_name, "antifake_likely_fake_card", db["interactions"]["riskyAndAntiFakeToggle"])
        if not db["features"].get("ndg2026Found"):
            add("dashboard", vp_name, "ndg_2026_limit_bar", db["features"].get("ndgDetails", "Brak paska limitu NDG 2026"))

        # 4. Kluczowe komponenty Pro UI (weryfikowane across suite per viewport — muszą działać na 1440px i 390px!)
        if not (qf["features"].get("holdVsFlipFound") or db["features"].get("holdVsFlipFound")):
            add("suite", vp_name, "hold_vs_flip_widget", "Brak widocznego komponentu/rekomendacji Hold-vs-Flip (Quick Flip / Short Hold / Long Hold)")
        if not (qf["features"].get("sizeMapEuUsCmFound") or db["features"].get("sizeMapEuUsCmFound")):
            add(
                "suite",
                vp_name,
                "size_map_eu_us_cm",
                {
                    "quick_flip": qf["features"].get("sizeMapDetails"),
                    "dashboard": db["features"].get("sizeMapDetails"),
                    "reason": "Mapa rozmiarów musi wyświetlać wszystkie 3 systemy: EU, US oraz CM",
                },
            )
        if not (qf["interactions"]["watchlistSearch"].get("passed") or db["interactions"]["watchlistSearch"].get("passed")):
            add(
                "suite",
                vp_name,
                "watchlist_top150_search",
                {
                    "quick_flip": qf["interactions"]["watchlistSearch"],
                    "dashboard": db["interactions"]["watchlistSearch"],
                },
            )
        if not (qf["interactions"]["capitalAllocator10k"].get("passed") or db["interactions"]["capitalAllocator10k"].get("passed")):
            add(
                "suite",
                vp_name,
                "capital_allocator_0_1_budget_10000",
                {
                    "quick_flip": qf["interactions"]["capitalAllocator10k"],
                    "dashboard": db["interactions"]["capitalAllocator10k"],
                },
            )
        if not (qf["interactions"]["storeMatrixTier1"].get("passed") or db["interactions"]["storeMatrixTier1"].get("passed")):
            add(
                "suite",
                vp_name,
                "store_matrix_43_tier1_filter",
                {
                    "quick_flip": qf["interactions"]["storeMatrixTier1"],
                    "dashboard": db["interactions"]["storeMatrixTier1"],
                },
            )

    return defects


def run_audit(screenshots_dir: Path | None = None) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    t0 = time.monotonic()
    snapshot, portfolio = build_realistic_audit_snapshot()

    with tempfile.TemporaryDirectory(prefix="perelki-ui-audit-") as tmp:
        tmp_path = Path(tmp)
        pf_path = tmp_path / "flip_portfolio.json"
        pf_path.write_text(json.dumps(portfolio, ensure_ascii=False, indent=2), encoding="utf-8")

        site_dir = tmp_path / "site"
        render_dashboard(snapshot, site_dir, portfolio_path=pf_path)

        # Upewnij się, że quick_flip.html z scanner/quick_flip.html jest dostępny w katalogu serwera
        qf_src = REPO_ROOT / "scanner" / "quick_flip.html"
        qf_dst = site_dir / "quick_flip.html"
        if qf_src.exists() and not qf_dst.exists():
            shutil.copy2(qf_src, qf_dst)

        server, base_url = start_local_server(site_dir)
        try:
            with sync_playwright() as pw:
                browser, browser_exe = launch_browser(pw)
                try:
                    results_by_vp: dict[str, dict[str, Any]] = {}
                    for vp in VIEWPORTS:
                        qf_res = audit_quick_flip(browser, base_url, vp, screenshots_dir)
                        db_res = audit_dashboard(browser, base_url, vp, screenshots_dir)
                        results_by_vp[vp["name"]] = {
                            "quick_flip": qf_res,
                            "dashboard": db_res,
                        }
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()

    defects = collect_defects(results_by_vp)
    elapsed_s = round(time.monotonic() - t0, 2)
    return {
        "audit": "perelki_playwright_ui_audit",
        "overall_pass": len(defects) == 0,
        "defect_count": len(defects),
        "elapsed_seconds": elapsed_s,
        "browser_executable": browser_exe,
        "viewports": [v["name"] for v in VIEWPORTS],
        "snapshot_summary": {
            "deals_count": len(snapshot["arbitrage"]),
            "portfolio_2026_sales": len(portfolio["items"]),
            "portfolio_2026_revenue_pln": sum(i["sellPricePLN"] for i in portfolio["items"]),
        },
        "defects": defects,
        "results": results_by_vp,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Audyt wizualny i funkcjonalny Playwright (1440x900 + 390x844) dla Quick-Flip i Dashboardu Perełki."
    )
    ap.add_argument(
        "--screenshots-dir",
        type=Path,
        default=None,
        help="Opcjonalny katalog poza repozytorium na zrzuty ekranu PNG.",
    )
    ap.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Opcjonalna ścieżka do zapisu raportu JSON (poza stdout).",
    )
    args = ap.parse_args(argv)

    # Strażnik: nie zapisuj przypadkiem PNG do wnętrza repozytorium git
    if args.screenshots_dir is not None:
        resolved_shots = args.screenshots_dir.resolve()
        try:
            resolved_shots.relative_to(REPO_ROOT.resolve())
            print(
                json.dumps(
                    {
                        "audit": "perelki_playwright_ui_audit",
                        "overall_pass": False,
                        "error": f"Refusing to write screenshots inside git repo: {resolved_shots}. Use a scratch/tmp directory.",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                file=sys.stderr,
            )
            return 2
        except ValueError:
            pass

    report = run_audit(screenshots_dir=args.screenshots_dir)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

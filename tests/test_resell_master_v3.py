"""Comprehensive Wave 3 tests — Unified Resell Master, Flip Portfolio Tracker & CI/CD Hardening.

Verifies full cross-branch unification:
  - 23 store adapters + 6-brand SKU + Cross-Store Arbitrage + Resell Profit & Liquidity Engine
  - Size Curve (HOT / MID / BRICK) + Anti-Trap Filter (hidden GS SKU prefixes, trusted EU boutiques)
  - SkuPriceCache single-store arbitrage rescue & realized flip closed-loop ingestion
  - Multi-platform profit comparison across all 7 platforms (Vinted, OLX, Allegro Lokalnie, Allegro, StockX, GOAT, Klekt)
  - Flip Portfolio & Profit Tracker (`scripts/flip_tracker.js` library + CLI + analytics + CSV)
  - Unified Sniper Alerts anti-trap/BRICK/Resell Score gating
  - Unified Dashboard HTML embedding Flip Portfolio + XSS safety
  - GitHub Actions CI/CD hardening & public-repo secret leak audit
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from scanner import resell_engine, sku_cache
from scrapers.arbitrage import find_cross_store_arbitrage
from scrapers.base import NormalizedOffer
from scrapers.dashboard import render_dashboard
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.runner import run_scan


def _offer(
    *,
    source: str,
    source_name: str,
    layer: str,
    sku: str,
    brand: str,
    model: str,
    title: str,
    price: float,
    ship: float = 0.0,
    orig: float = 700.0,
    sizes: list[str] | None = None,
    url: str = "",
    currency: str = "PLN",
) -> NormalizedOffer:
    sz = sizes if sizes is not None else ["42", "43", "44"]
    hot = [s for s in sz if s in ("41", "41.5", "42", "42.5", "43", "43.5", "44", "44.5", "45")]
    return NormalizedOffer(
        sku=sku,
        styleCode=sku,
        brand=brand,
        model=model,
        colorway="Black / White",
        pricePLN=price,
        originalPricePLN=orig,
        discountPct=round((1.0 - price / orig) * 100.0, 1) if orig > price else 0.0,
        sizesEU=sz,
        condition="new",
        source=source,
        url=url or f"https://{source.replace('_', '.')}.com/p/{sku.lower()}",
        imageUrl=f"https://img.example.com/{sku}.jpg",
        fetchedAt="2026-12-25T00:00:00Z",
        title=title,
        sourceName=source_name,
        layer=layer,
        currency=currency,
        rawPrice=price,
        shippingPLN=ship,
        totalCostPLN=round(price + ship, 2),
        hotSizes=hot,
    )


def _run_node(code: str, *args: str) -> str:
    proc = subprocess.run(
        ["node", "-e", code, *args],
        cwd=str(BASE),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node failed ({proc.returncode}):\nSTDERR:\n{proc.stderr}\nSTDOUT:\n{proc.stdout}")
    return proc.stdout


class UnifiedArbitrageResellEngineTest(unittest.TestCase):
    def test_01_arbitrage_enriched_with_resell_score_size_curve_and_7_platforms(self):
        offers = [
            _offer(
                source="bstn_eu", source_name="BSTN", layer="eu_retail",
                sku="M2002RDA", brand="New Balance", model="2002R",
                title="New Balance 2002R Protection Pack Rain Cloud M2002RDA",
                price=277.0, ship=43.0, orig=720.0, sizes=["42", "43", "44"],
                url="https://www.bstn.com/eu_en/p/new-balance-2002r-m2002rda", currency="EUR",
            ),
            _offer(
                source="eobuwie_pl", source_name="eobuwie.pl", layer="pl_retail",
                sku="M2002RDA", brand="New Balance", model="2002R",
                title="New Balance 2002R M2002RDA", price=689.0, orig=720.0,
                url="https://eobuwie.com.pl/p/m2002rda",
            ),
            _offer(
                source="vinted_pl", source_name="Vinted.pl", layer="pl_resale",
                sku="M2002RDA", brand="New Balance", model="2002R",
                title="New Balance 2002R M2002RDA DS", price=650.0, orig=720.0,
                url="https://www.vinted.pl/items/12345",
            ),
        ]
        arbs = find_cross_store_arbitrage(offers, min_net_profit_pln=80, min_roi_pct=20)
        self.assertEqual(len(arbs), 1)
        d = arbs[0]
        self.assertEqual(d.grade, "S")
        self.assertEqual(d.sizeTier, "HOT")
        self.assertGreaterEqual(d.resellScore, 75)
        self.assertFalse(d.isRisky)
        self.assertEqual(d.conditionGrade, "DS")
        self.assertIn("Kup za", d.resellLabel)
        self.assertIn("Rozmiar HOT", d.resellLabel)
        # All 7 platforms must be computed for footwear
        for plat in ("vinted", "allegro_lokalnie", "allegro", "olx", "stockx", "goat", "klekt"):
            self.assertIn(plat, d.platformProfits)
            self.assertIn("net_profit_pln", d.platformProfits[plat])

    def test_02_brick_size_only_arbitrage_is_capped_by_guardrails(self):
        offers = [
            _offer(
                source="bstn_eu", source_name="BSTN", layer="eu_retail",
                sku="DD1391-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low Retro Panda DD1391-100",
                price=210.0, ship=40.0, orig=549.0, sizes=["48", "49"],
                url="https://www.bstn.com/eu_en/p/nike-dunk-low-dd1391-100", currency="EUR",
            ),
            _offer(
                source="sizeer_pl", source_name="Sizeer", layer="pl_retail",
                sku="DD1391-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low Retro Panda DD1391-100",
                price=549.0, orig=549.0, sizes=["42", "43"],
                url="https://sklep.sizeer.com/nike-dunk-low-dd1391-100",
            ),
        ]
        arbs = find_cross_store_arbitrage(offers, min_net_profit_pln=80, min_roi_pct=20)
        self.assertEqual(len(arbs), 1)
        self.assertEqual(arbs[0].sizeTier, "BRICK")
        self.assertEqual(arbs[0].grade, "C")
        self.assertLessEqual(arbs[0].resellScore, 42)

    def test_03_hidden_gs_sku_prefix_caught_by_anti_trap_filter(self):
        # CW1590-100 is Nike Dunk Low (GS) even if the store omitted "(GS)" from the title!
        offers = [
            _offer(
                source="ws2_pl", source_name="WS2", layer="pl_retail",
                sku="CW1590-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low Retro White Black CW1590-100",
                price=199.0, orig=499.0, sizes=["38", "39"],
                url="https://ws2.pl/pl/nike-dunk-cw1590-100",
            ),
            _offer(
                source="sizeer_pl", source_name="Sizeer", layer="pl_retail",
                sku="CW1590-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low White Black CW1590-100",
                price=499.0, orig=499.0, sizes=["38", "39"],
                url="https://sklep.sizeer.com/nike-dunk-cw1590-100",
            ),
        ]
        all_arbs = find_cross_store_arbitrage(offers, exclude_risky=False)
        self.assertEqual(len(all_arbs), 1)
        self.assertTrue(all_arbs[0].isRisky)
        self.assertIn("KIDS_GS_TRAP", all_arbs[0].trapCodes)
        self.assertEqual(all_arbs[0].grade, "C")
        self.assertLessEqual(all_arbs[0].resellScore, 22)

        # With exclude_risky=True it is completely filtered out
        clean_arbs = find_cross_store_arbitrage(offers, exclude_risky=True)
        self.assertEqual(len(clean_arbs), 0)

    def test_04_trusted_eu_boutique_deep_discount_not_flagged_as_fake(self):
        for dom in ("bstn.com", "endclothing.com", "sivasdescalzo.com", "solebox.com", "ws2.pl", "worldbox.pl", "asos.com", "eobuwie.pl"):
            self.assertIn(dom, resell_engine.TRUSTED_RETAIL_DOMAINS)
        res = resell_engine.evaluate_offer({
            "brand": "Jordan",
            "title": "Air Jordan 4 Retro Military Blue FV5029-141",
            "sku": "FV5029141",
            "url": "https://www.bstn.com/eu_en/p/air-jordan-4-fv5029-141",
            "domain": "bstn.com",
            "price": 260.0,
            "original": 950.0,
            "fee": 40.0,
            "currency": "EUR",
            "shoe": True,
            "sizes": ["42.5", "43", "44"],
            "source_type": "store",
            "proof": "code",
            "exact_n": 2,
            "est_resale_pln": 780.0,
        })
        self.assertFalse(res["is_risky"])
        self.assertNotIn("SUSPICIOUS_LOW_PRICE", res["trap_codes"])

    def test_05_single_store_offer_rescued_by_sku_price_cache(self):
        cache = sku_cache.SkuPriceCache()
        now = 1798160000
        cache.record_observation("Asics", "1201A019-001", 680.0, source="exact_store", store="prm.com", kind="retail_pl", ts=now - 3600)
        cache.record_observation("Asics", "1201A019-001", 640.0, source="vinted_new", store="vinted.pl", kind="resale_pl", ts=now - 1800)
        cache.record_observation("Asics", "1201A019-001", 660.0, source="sold_real", store="Vinted", kind="resale_pl", ts=now - 900)

        only_one_store = [
            _offer(
                source="svd_eu", source_name="SVD", layer="eu_retail",
                sku="1201A019-001", brand="Asics", model="Gel-Kayano 14",
                title="Asics Gel-Kayano 14 Cream Metallic 1201A019-001",
                price=290.0, ship=45.0, orig=699.0, sizes=["42.5", "43.5"],
                url="https://www.sivasdescalzo.com/en/p/asics-1201a019-001", currency="EUR",
            )
        ]
        # Without cache -> 0 arbitrage (needs peer store)
        self.assertEqual(len(find_cross_store_arbitrage(only_one_store, sku_cache=None, now=now)), 0)
        # With SkuPriceCache -> rescued!
        arbs = find_cross_store_arbitrage(only_one_store, sku_cache=cache, now=now)
        self.assertEqual(len(arbs), 1)
        self.assertEqual(arbs[0].matchType, "sku_cache")
        self.assertTrue(arbs[0].skuCacheUsed)
        self.assertGreater(arbs[0].netProfitPLN, 100.0)

    def test_06_goat_and_klekt_platform_profit_and_ds_box_requirement(self):
        goat_ds = resell_engine.calculate_profit(300.0, 650.0, is_shoe=True, platform="goat", condition_grade="DS")
        klekt_ds = resell_engine.calculate_profit(300.0, 650.0, is_shoe=True, platform="klekt", condition_grade="DS")
        goat_nobox = resell_engine.calculate_profit(300.0, 650.0, is_shoe=True, platform="goat", condition_grade="NO_BOX")
        klekt_nobox = resell_engine.calculate_profit(300.0, 650.0, is_shoe=True, platform="klekt", condition_grade="NO_BOX")
        self.assertTrue(goat_ds["platform_eligible"])
        self.assertTrue(klekt_ds["platform_eligible"])
        self.assertFalse(goat_nobox["platform_eligible"])
        self.assertFalse(klekt_nobox["platform_eligible"])
        self.assertGreater(goat_ds["net_profit_pln"], 100.0)
        self.assertGreater(klekt_ds["net_profit_pln"], 100.0)

    def test_07_sku_cache_ingest_flip_portfolio_closed_loop(self):
        cache = sku_cache.SkuPriceCache()
        pf_data = {
            "items": [
                {"status": "sold", "brand": "Salomon", "sku": "L41086600", "model": "XT-6", "platform": "Vinted", "sellPricePLN": 690.0},
                {"status": "sold", "brand": "Salomon", "sku": "L41086600", "model": "XT-6", "platform": "StockX", "sellPricePLN": 730.0},
                {"status": "in_stock", "brand": "Salomon", "sku": "L41086600", "model": "XT-6", "sellPricePLN": None},
            ]
        }
        added = cache.ingest_flip_portfolio(pf_data, now=1766620800)
        self.assertEqual(added, 2)
        hit = cache.lookup("Salomon", "L41086600", now=1766620800)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["match_type"], "exact_sku")
        self.assertGreaterEqual(hit["est_resale_pln"], 680.0)


class FlipPortfolioTrackerTest(unittest.TestCase):
    def test_08_platform_fee_presets_all_7_platforms(self):
        out = _run_node("""
            const ft = require('./scripts/flip_tracker.js');
            const out = {
              vinted: ft.estimatePlatformFee('Vinted', 600),
              olx: ft.estimatePlatformFee('OLX', 600),
              allegro: ft.estimatePlatformFee('Allegro', 600),
              allegro_lok_low: ft.estimatePlatformFee('Allegro Lokalnie', 300),
              allegro_lok_cap: ft.estimatePlatformFee('Allegro Lokalnie', 1000),
              stockx: ft.estimatePlatformFee('StockX', 600),
              goat: ft.estimatePlatformFee('GOAT', 600),
              klekt: ft.estimatePlatformFee('Klekt', 600),
            };
            process.stdout.write(JSON.stringify(out));
        """)
        fees = json.loads(out)
        self.assertEqual(fees["vinted"], 0)
        self.assertEqual(fees["olx"], 0)
        self.assertAlmostEqual(fees["allegro"], round(600 * 0.105 + 4.99, 2))
        self.assertAlmostEqual(fees["allegro_lok_low"], round(300 * 0.079 + 3.0, 2))
        self.assertAlmostEqual(fees["allegro_lok_cap"], 53.0)  # capped at 50 + 3
        self.assertAlmostEqual(fees["stockx"], 75.0)  # 12.5% of 600
        self.assertAlmostEqual(fees["goat"], round(600 * 0.124 + 22.0, 2))
        self.assertAlmostEqual(fees["klekt"], 84.0)  # 14% of 600

    def test_09_full_lifecycle_analytics_monthly_rankings_and_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            pf_file = str(Path(tmp) / "flip_portfolio.json")
            out = _run_node(
                """
                const ft = require('./scripts/flip_tracker.js');
                const pf = new ft.FlipPortfolio(process.argv[1]);

                const p1 = pf.addPurchase({
                  purchaseDate: '2026-11-02', sku: 'm2002rda', brand: 'New Balance', model: '2002R',
                  sizeEU: '43', sourceStore: 'BSTN', buyPricePLN: 280, buyShippingPLN: 40, notes: 'Rain Cloud, EU drop'
                });
                const s1 = pf.recordSale(p1.id, {
                  platform: 'Vinted', sellPricePLN: 620, sellShippingPLN: 8, soldDate: '2026-11-10'
                });

                const p2 = pf.addPurchase({
                  purchaseDate: '2026-11-15', sku: 'M2002RDA', brand: 'New Balance', model: '2002R',
                  sizeEU: '42.5', sourceStore: 'BSTN', buyPricePLN: 290, buyShippingPLN: 30
                });
                const s2 = pf.recordSale(p2.id, {
                  platform: 'StockX', sellPricePLN: 720, soldDate: '2026-11-20'
                });

                const p3 = pf.addPurchase({
                  purchaseDate: '2026-12-01', sku: '1201a019-001', brand: 'Asics', model: 'Gel-Kayano 14',
                  sizeEU: '43.5', sourceStore: 'eobuwie.pl', buyPricePLN: 350, buyShippingPLN: 0
                });
                const s3 = pf.recordSale(p3.id, {
                  platform: 'Allegro Lokalnie', sellPricePLN: 650, sellShippingPLN: 8, soldDate: '2026-12-06'
                });

                const p4 = pf.addPurchase({
                  purchaseDate: '2026-12-10', sku: 'L41086600', brand: 'Salomon', model: 'XT-6',
                  sizeEU: '44', sourceStore: 'PRM.com', buyPricePLN: 420, buyShippingPLN: 0
                });

                const p5 = pf.addPurchase({
                  purchaseDate: '2026-12-02', sku: 'DD1391-100', brand: 'Nike', model: 'Dunk Low',
                  sizeEU: '42', sourceStore: 'Sizeer', buyPricePLN: 300, buyShippingPLN: 15
                });
                pf.markReturned(p5.id, { returnShippingPLN: 12, soldDate: '2026-12-05' });

                pf.save();
                const pf2 = new ft.FlipPortfolio(process.argv[1]);
                process.stdout.write(JSON.stringify({
                  s1, s2, s3,
                  stats: pf2.stats(),
                  csv: pf2.exportCsv(),
                  soldObs: pf2.toSoldObservations(),
                }));
                """,
                pf_file,
            )
            res = json.loads(out)
            # s1: 620 - 0 fee - 8 ship - 320 buy = 292 PLN, 8 hold days
            self.assertEqual(res["s1"]["sku"], "M2002RDA")
            self.assertAlmostEqual(res["s1"]["netProfitPLN"], 292.0)
            self.assertEqual(res["s1"]["holdDays"], 8)
            # s2 (StockX): 720 - 90 (12.5%) - 35 default ship - 320 buy = 275 PLN, 5 hold days
            self.assertAlmostEqual(res["s2"]["feePLN"], 90.0)
            self.assertAlmostEqual(res["s2"]["sellShippingPLN"], 35.0)
            self.assertAlmostEqual(res["s2"]["netProfitPLN"], 275.0)
            self.assertEqual(res["s2"]["holdDays"], 5)
            # s3 (Allegro Lokalnie): 650 * 0.079 = 51.35 -> capped 50 + 3 = 53 fee; 650 - 53 - 8 - 350 = 239 PLN
            self.assertAlmostEqual(res["s3"]["feePLN"], 53.0)
            self.assertAlmostEqual(res["s3"]["netProfitPLN"], 239.0)

            st = res["stats"]
            self.assertEqual(st["totalPairs"], 5)
            self.assertEqual(st["soldCount"], 3)
            self.assertEqual(st["inStockCount"], 1)
            self.assertEqual(st["returnedCount"], 1)
            self.assertAlmostEqual(st["capitalInvestedActivePLN"], 420.0)
            self.assertAlmostEqual(st["totalNetProfitPLN"], 806.0)
            self.assertAlmostEqual(st["netProfitAfterReturnsPLN"], 779.0)  # -15 -12 return shipping
            self.assertEqual(st["winRatePct"], 100.0)
            self.assertAlmostEqual(st["avgHoldDays"], 6.0)  # (8 + 5 + 5) / 3
            # Monthly summary sorted newest first: 2026-12 then 2026-11
            self.assertEqual([m["month"] for m in st["monthlySummary"]], ["2026-12", "2026-11"])
            self.assertAlmostEqual(st["monthlySummary"][0]["netProfitPLN"], 239.0)
            self.assertAlmostEqual(st["monthlySummary"][1]["netProfitPLN"], 567.0)
            # Top model is New Balance 2002R (+567 PLN), top store is BSTN (+567 PLN)
            self.assertEqual(st["topModels"][0]["modelKey"], "New Balance 2002R")
            self.assertEqual(st["topStores"][0]["store"], "BSTN")
            self.assertEqual(len(res["soldObs"]), 3)
            # RFC-4180 quoting on notes with comma
            self.assertIn('"Rain Cloud, EU drop"', res["csv"])

    def test_10_flip_tracker_cli_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            pf_file = str(Path(tmp) / "cli_pf.json")
            csv_file = str(Path(tmp) / "flips.csv")
            add_out = subprocess.check_output(
                [
                    "node", "scripts/flip_tracker.js", "add",
                    "--file", pf_file, "--date", "2026-12-01", "--sku", "U9060ECA",
                    "--brand", "New Balance", "--model", "9060", "--size", "43",
                    "--store", "eobuwie.pl", "--buy", "399", "--buy-shipping", "0",
                ],
                cwd=str(BASE), text=True,
            )
            added = json.loads(add_out)
            self.assertEqual(added["status"], "in_stock")
            sell_out = subprocess.check_output(
                [
                    "node", "scripts/flip_tracker.js", "sell",
                    "--file", pf_file, "--id", added["id"], "--platform", "GOAT",
                    "--sell", "780", "--date", "2026-12-08",
                ],
                cwd=str(BASE), text=True,
            )
            sold = json.loads(sell_out)
            self.assertEqual(sold["status"], "sold")
            self.assertEqual(sold["holdDays"], 7)
            self.assertGreater(sold["netProfitPLN"], 200.0)

            stats_out = subprocess.check_output(
                ["node", "scripts/flip_tracker.js", "stats", "--file", pf_file],
                cwd=str(BASE), text=True,
            )
            self.assertEqual(json.loads(stats_out)["soldCount"], 1)

            subprocess.check_call(
                ["node", "scripts/flip_tracker.js", "export-csv", "--file", pf_file, "--out", csv_file],
                cwd=str(BASE), stdout=subprocess.DEVNULL,
            )
            self.assertIn("U9060ECA", Path(csv_file).read_text(encoding="utf-8"))

    def test_11_explicit_zero_fee_override_and_remove(self):
        out = _run_node("""
            const ft = require('./scripts/flip_tracker.js');
            const pf = new ft.FlipPortfolio('');
            const a = pf.addPurchase({ purchaseDate: '2026-12-01', sku: 'B75806', brand: 'adidas', model: 'Samba OG', sizeEU: '42', sourceStore: 'adidas.pl', buyPricePLN: 280 });
            const s = pf.recordSale(a.id, { platform: 'StockX', sellPricePLN: 480, feePLN: 0, sellShippingPLN: 10, soldDate: '2026-12-01' });
            const removed = pf.remove(a.id);
            process.stdout.write(JSON.stringify({ s, removed, left: pf.items.length }));
        """)
        data = json.loads(out)
        self.assertEqual(data["s"]["feePLN"], 0)
        self.assertEqual(data["s"]["netProfitPLN"], 190)
        self.assertEqual(data["s"]["holdDays"], 0)
        self.assertTrue(data["removed"])
        self.assertEqual(data["left"], 0)


class UnifiedSniperAndDashboardTest(unittest.TestCase):
    def test_12_sniper_alerts_blocks_risky_brick_and_low_resell_score(self):
        out = _run_node("""
            const sniper = require('./scripts/sniper_alerts.js');
            const deals = [
              { sku: 'M2002RDA', brand: 'New Balance', model: '2002R', source: 'bstn_eu', netProfitPLN: 240, roiPct: 75, resellScore: 88, sizeTier: 'HOT', hotSizes: ['43'], isRisky: false },
              { sku: 'CW1590-100', brand: 'Nike', model: 'Dunk Low', source: 'ws2_pl', netProfitPLN: 220, roiPct: 90, resellScore: 22, sizeTier: 'HOT', hotSizes: ['42'], isRisky: true },
              { sku: 'DD1391-100', brand: 'Nike', model: 'Dunk Low', source: 'sizeer_pl', netProfitPLN: 210, roiPct: 80, resellScore: 42, sizeTier: 'BRICK', hotSizes: [], isRisky: false },
              { sku: 'GZ1234', brand: 'adidas', model: 'Gazelle', source: 'solebox_eu', netProfitPLN: 150, roiPct: 50, resellScore: 55, sizeTier: 'HOT', hotSizes: ['42 2/3'], isRisky: false },
            ];
            const filtered = sniper.filterAlertableDeals(deals, { minProfitPLN: 100, minRoiPct: 25, minResellScore: 65, requireHotSize: true, allowRisky: false });
            const tg = sniper.formatTelegramMessage(filtered[0]);
            const dc = sniper.formatDiscordPayload(filtered[0]);
            process.stdout.write(JSON.stringify({ count: filtered.length, sku: filtered[0].sku, tg, dcTitle: dc.embeds[0].title }));
        """)
        res = json.loads(out)
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["sku"], "M2002RDA")
        self.assertIn("88/100", res["tg"])
        self.assertIn("[HOT]", res["tg"])
        self.assertIn("[88/100]", res["dcTitle"])

    def test_13_unified_dashboard_embeds_portfolio_and_resell_engine_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            pf_path = Path(tmp) / "flip_portfolio.json"
            pf_path.write_text(
                json.dumps({"items": [{"id": "flip_1", "purchaseDate": "2026-12-01", "sku": "M2002RDA", "brand": "New Balance", "model": "2002R", "sizeEU": "43", "sourceStore": "BSTN", "buyPricePLN": 320, "status": "sold", "platform": "Vinted", "sellPricePLN": 620, "soldDate": "2026-12-06"}]}),
                encoding="utf-8",
            )
            snapshot = {
                "version": "3.0.0",
                "generatedAt": "2026-12-25T00:00:00Z",
                "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
                "arbitrage": [],
                "offers": [],
                "resellStats": {"topGems": 1, "hotSizes": 1, "brickOnly": 0, "riskyBlocked": 0, "skuCacheHits": 0},
                "health": {"green": 1, "yellow": 0, "red": 0, "totalStores": 1, "stores": []},
            }
            out_html = render_dashboard(snapshot, Path(tmp) / "site", portfolio_path=pf_path)
            txt = out_html.read_text(encoding="utf-8")
            self.assertIn("Flip Portfolio", txt)
            self.assertIn("tabBtnPortfolio", txt)
            self.assertIn("btnHideRisky", txt)
            self.assertIn("fPlatform", txt)
            self.assertIn("M2002RDA", txt)
            self.assertIn("pfMonthlyTable", txt)
            self.assertIn("pfRankingsTable", txt)


class CiCdHardeningTest(unittest.TestCase):
    def test_14_all_workflows_valid_yaml_with_concurrency_and_node22(self):
        wf_dir = BASE / ".github" / "workflows"
        expected = {"ci.yml", "scan.yml", "deploy-site.yml"}
        found = {p.name for p in wf_dir.glob("*.yml")}
        self.assertTrue(expected.issubset(found))
        for name in expected:
            doc = yaml.safe_load((wf_dir / name).read_text(encoding="utf-8"))
            self.assertIn("permissions", doc, name)
            self.assertIn("concurrency", doc, name)
            raw = (wf_dir / name).read_text(encoding="utf-8")
            self.assertIn("setup-python", raw, name)
            self.assertIn("setup-node", raw, name)
            self.assertIn("unittest discover -s tests", raw, name)
            self.assertIn("test_js_tools.test.js", raw, name)

    def test_15_deploy_site_watches_v3_paths_and_scan_uses_plumbing_push(self):
        deploy_raw = (BASE / ".github" / "workflows" / "deploy-site.yml").read_text(encoding="utf-8")
        self.assertIn("data/sku_price_cache.json", deploy_raw)
        self.assertIn("scrapers/**", deploy_raw)
        self.assertIn("config/stores.json", deploy_raw)

        scan_raw = (BASE / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8")
        self.assertIn("push_prices.py --feed", scan_raw)
        self.assertIn("merge_data_json.py --verify", scan_raw)

    def test_16_zero_real_secrets_in_tracked_codebase(self):
        patterns = [
            re.compile(r"bot\d{8,12}:[A-Za-z0-9_-]{30,}"),
            re.compile(r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d{15,}/[A-Za-z0-9_-]{30,}"),
            re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        ]
        tracked = subprocess.check_output(["git", "ls-files"], cwd=str(BASE), text=True).splitlines()
        for rel in tracked:
            p = BASE / rel
            if not p.is_file() or p.suffix in (".png", ".jpg", ".webp", ".ico", ".db"):
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for rx in patterns:
                self.assertIsNone(rx.search(txt), f"Secret match in {rel}")


class ExtendedEdgeCaseCoverageTest(unittest.TestCase):
    """Additional edge-case matrix tests covering SKU, sizes, FX, platform fee boundaries & arbitrage."""

    def test_17_sku_brand_config_toggling_disables_specific_brands(self):
        from scrapers.sku import extract_sku
        # Only Nike enabled -> New Balance SKU ignored
        res = extract_sku(title="New Balance 2002R M2002RDA", brand="New Balance", enabled_brands=["Nike"])
        self.assertEqual(res["sku"], "")
        # New Balance enabled -> extracted cleanly
        res2 = extract_sku(title="New Balance 2002R M2002RDA", brand="New Balance", enabled_brands=["New Balance"])
        self.assertEqual(res2["sku"], "M2002RDA")

    def test_18_adidas_1_3_and_2_3_size_curve_and_unicode_fractions(self):
        from scrapers.sizes import normalize_size_to_eu
        self.assertEqual(normalize_size_to_eu("42⅔", brand="adidas"), "42 2/3")
        self.assertEqual(normalize_size_to_eu("43⅓", brand="adidas"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("42½"), "42.5")
        curve = resell_engine.score_size_curve(["42 2/3", "43 1/3", "44"], is_shoe=True, gender="m")
        self.assertEqual(curve["size_tier"], "HOT")
        self.assertEqual(len(curve["hot_sizes"]), 3)

    def test_19_currency_symbols_and_invalid_currency_guard(self):
        from scrapers.currency import convert_to_pln
        rates = {"PLN": 1.0, "EUR": 4.30, "GBP": 5.05, "USD": 4.00}
        self.assertAlmostEqual(convert_to_pln(100, "€", rates), 430.0)
        self.assertAlmostEqual(convert_to_pln(100, "£", rates), 505.0)
        self.assertAlmostEqual(convert_to_pln(100, "$", rates), 400.0)
        self.assertAlmostEqual(convert_to_pln(100, "zł", rates), 100.0)
        with self.assertRaises(ValueError):
            convert_to_pln(100, "XYZ", rates)

    def test_20_arbitrage_respects_shipping_cost_in_profit_threshold(self):
        # Price is 320 PLN, peer is 500 PLN, but with 100 PLN shipping -> total 420 -> NOT profitable
        offers = [
            _offer(
                source="svd_eu", source_name="SVD", layer="eu_retail",
                sku="B75806", brand="adidas", model="Samba OG",
                title="adidas Samba OG B75806", price=320.0, ship=100.0, orig=500.0,
            ),
            _offer(
                source="adidas_pl", source_name="adidas.pl", layer="pl_retail",
                sku="B75806", brand="adidas", model="Samba OG",
                title="adidas Samba OG B75806", price=500.0, orig=500.0,
            ),
        ]
        self.assertEqual(len(find_cross_store_arbitrage(offers, min_net_profit_pln=80, min_roi_pct=20)), 0)

    def test_21_runner_unified_snapshot_contains_v3_resell_stats(self):
        bstn = json.dumps({
            "hits": [{
                "name": "Asics Gel-Kayano 14 1201A019-001",
                "manufacturer": "Asics",
                "manufacturer_sku": "1201A019-001",
                "url": "https://www.bstn.com/eu_en/p/asics-1201a019-001",
                "price": {"EUR": {"default": 68.0, "original": 165.0}},
                "eu_sizes": ["42.5", "43.5"],
            }]
        })
        prm = json.dumps({
            "items": [{
                "name": "Asics Gel-Kayano 14 1201A019-001",
                "brandName": "Asics",
                "productCode": "1201A019-001",
                "url": "/pl/p/asics-1201a019-001",
                "price": 719.0,
                "priceRegular": 719.0,
                "sizes": ["42.5", "43.5"],
            }]
        })

        def mock_transport(url, headers, timeout):
            if "bstn.com" in url:
                return FetchResult(url=url, status=200, text=bstn, latency_ms=80)
            if "prm.com" in url:
                return FetchResult(url=url, status=200, text=prm, latency_ms=95)
            return FetchResult(url=url, status=404, error_type="http_404")

        client = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, transport=mock_transport)
        snap = run_scan(
            config_path=BASE / "config" / "stores.json",
            store_ids=["bstn_eu", "prm_com"],
            client=client,
            use_sku_cache=False,
        )
        self.assertTrue(snap["version"].startswith(("3.", "4.", "5.", "6.")))
        self.assertEqual(snap["arbitrageCount"], 1)
        self.assertEqual(snap["resellStats"]["topGems"], 1)
        self.assertEqual(snap["resellStats"]["hotSizes"], 1)
        self.assertEqual(snap["resellStats"]["riskyBlocked"], 0)
        arb = snap["arbitrage"][0]
        self.assertGreaterEqual(arb["resellScore"], 70)
        self.assertEqual(arb["sizeTier"], "HOT")

    def test_22_resell_engine_womens_hot_vs_brick_sizes(self):
        hot = resell_engine.score_size_curve(["38", "39", "40"], is_shoe=True, gender="w")
        brick = resell_engine.score_size_curve(["35", "44"], is_shoe=True, gender="w")
        self.assertEqual(hot["size_tier"], "HOT")
        self.assertEqual(brick["size_tier"], "BRICK")

    def test_23_resell_engine_apparel_hot_mid_brick_tiers(self):
        hot = resell_engine.score_size_curve(["M", "L", "XL"], is_shoe=False, gender="m")
        mid = resell_engine.score_size_curve(["S", "XXL"], is_shoe=False, gender="m")
        brick = resell_engine.score_size_curve(["XXS", "4XL"], is_shoe=False, gender="m")
        self.assertEqual(hot["size_tier"], "HOT")
        self.assertEqual(mid["size_tier"], "MID")
        self.assertEqual(brick["size_tier"], "BRICK")

    def test_24_anti_trap_detects_b_grade_and_no_box_conditions(self):
        r_b = resell_engine.evaluate_offer({
            "brand": "Nike", "title": "Nike Dunk Low DD1391-100 B-grade defekt",
            "sku": "DD1391100", "price": 180.0, "original": 499.0, "shoe": True,
            "sizes": ["42", "43"], "est_resale_pln": 420.0, "proof": "code", "exact_n": 2,
        })
        r_nb = resell_engine.evaluate_offer({
            "brand": "Nike", "title": "Nike Dunk Low DD1391-100 bez pudełka no box",
            "sku": "DD1391100", "price": 180.0, "original": 499.0, "shoe": True,
            "sizes": ["42", "43"], "est_resale_pln": 420.0, "proof": "code", "exact_n": 2,
        })
        self.assertEqual(r_b["condition_grade"], "B_GRADE")
        self.assertTrue(r_b["is_risky"])
        self.assertEqual(r_nb["condition_grade"], "NO_BOX")
        self.assertFalse(r_nb["platform_profits"]["stockx"]["eligible"])

    def test_25_anti_trap_detects_court_vision_vs_af1_lens_mismatch(self):
        r = resell_engine.evaluate_offer({
            "brand": "Nike", "title": "Nike Court Vision Low White DH2987-100",
            "sku": "DH2987100", "price": 170.0, "original": 329.0, "shoe": True,
            "sizes": ["42", "43"], "proof": "lens", "lens_confidence": "high",
            "lens_resale": 390.0, "lens_anchor": 489.0,
            "lens_live": {"matched_urls": [{"title": "Nike Air Force 1 '07 White CW2288-111", "store": "sizeer.com", "price": 499}]},
        })
        self.assertTrue(r["is_risky"])
        self.assertIn("LENS_LOOKALIKE_MODEL", r["trap_codes"])

    def test_26_anti_trap_detects_jordan_1_mid_vs_high_og_lens_mismatch(self):
        r = resell_engine.evaluate_offer({
            "brand": "Jordan", "title": "Air Jordan 1 Mid Black Red DQ8426-060",
            "sku": "DQ8426060", "price": 299.0, "original": 599.0, "shoe": True,
            "sizes": ["42", "43"], "proof": "lens", "lens_confidence": "high",
            "lens_resale": 650.0, "lens_anchor": 820.0,
            "lens_live": {"matched_urls": [{"title": "Air Jordan 1 Retro High OG Chicago DZ5485-612", "store": "ws2.pl", "price": 849}]},
        })
        self.assertTrue(r["is_risky"])
        self.assertIn("LENS_CUT_MISMATCH", r["trap_codes"])

    def test_27_flip_portfolio_empty_stats_are_zero_safe(self):
        out = _run_node("""
            const ft = require('./scripts/flip_tracker.js');
            const st = ft.computePortfolioStats([]);
            process.stdout.write(JSON.stringify(st));
        """)
        st = json.loads(out)
        self.assertEqual(st["totalPairs"], 0)
        self.assertEqual(st["totalNetProfitPLN"], 0)
        self.assertEqual(st["weightedRoiPct"], 0)
        self.assertEqual(st["avgHoldDays"], 0)
        self.assertEqual(st["monthlySummary"], [])
        self.assertEqual(st["topModels"], [])
        self.assertEqual(st["topStores"], [])

    def test_28_flip_portfolio_negative_profit_loss_and_win_rate(self):
        out = _run_node("""
            const ft = require('./scripts/flip_tracker.js');
            const pf = new ft.FlipPortfolio('');
            const a = pf.addPurchase({ purchaseDate: '2026-12-01', sku: 'DD1391-100', brand: 'Nike', model: 'Dunk Low', sizeEU: '43', sourceStore: 'Sizeer', buyPricePLN: 400 });
            pf.recordSale(a.id, { platform: 'Vinted', sellPricePLN: 550, sellShippingPLN: 8, soldDate: '2026-12-03' });
            const b = pf.addPurchase({ purchaseDate: '2026-12-02', sku: 'B75806', brand: 'adidas', model: 'Samba OG', sizeEU: '42', sourceStore: 'adidas.pl', buyPricePLN: 450 });
            pf.recordSale(b.id, { platform: 'Allegro', sellPricePLN: 420, sellShippingPLN: 8, soldDate: '2026-12-12' });
            process.stdout.write(JSON.stringify(pf.stats()));
        """)
        st = json.loads(out)
        self.assertEqual(st["soldCount"], 2)
        self.assertAlmostEqual(st["winRatePct"], 50.0)
        self.assertAlmostEqual(st["avgHoldDays"], 6.0)  # (2 + 10) / 2

    def test_29_flip_portfolio_platform_aliases_normalized(self):
        out = _run_node("""
            const ft = require('./scripts/flip_tracker.js');
            process.stdout.write(JSON.stringify([
              ft.normalizePlatform('vinted pl'),
              ft.normalizePlatform('allegro_lokalnie'),
              ft.normalizePlatform('stockx'),
              ft.normalizePlatform('goat'),
              ft.normalizePlatform('klekt'),
              ft.normalizePlatform('olx'),
            ]));
        """)
        self.assertEqual(json.loads(out), ["Vinted", "Allegro Lokalnie", "StockX", "GOAT", "Klekt", "OLX"])

    def test_30_flip_portfolio_invalid_date_rejected(self):
        proc = subprocess.run(
            ["node", "-e", "const ft = require('./scripts/flip_tracker.js'); ft.normalizeIsoDate('not-a-date');"],
            cwd=str(BASE), capture_output=True, text=True,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_31_flip_portfolio_invalid_sell_price_rejected(self):
        proc = subprocess.run(
            ["node", "-e", "const ft = require('./scripts/flip_tracker.js'); const pf = new ft.FlipPortfolio(''); const a = pf.addPurchase({buyPricePLN: 200}); pf.recordSale(a.id, {platform:'Vinted', sellPricePLN: 0});"],
            cwd=str(BASE), capture_output=True, text=True,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_32_flip_portfolio_missing_id_rejected(self):
        proc = subprocess.run(
            ["node", "-e", "const ft = require('./scripts/flip_tracker.js'); const pf = new ft.FlipPortfolio(''); pf.recordSale('nonexistent', {platform:'Vinted', sellPricePLN: 300});"],
            cwd=str(BASE), capture_output=True, text=True,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_33_sniper_alerts_env_min_resell_score_and_allow_risky_parsing(self):
        out = _run_node("""
            const sniper = require('./scripts/sniper_alerts.js');
            const cfg = sniper.resolveAlertConfig({
              SNIPER_MIN_PROFIT_PLN: '150',
              SNIPER_MIN_ROI_PCT: '40',
              SNIPER_MIN_RESELL_SCORE: '72',
              SNIPER_ALLOW_RISKY: 'false',
            });
            process.stdout.write(JSON.stringify(cfg));
        """)
        cfg = json.loads(out)
        self.assertEqual(cfg["minProfitPLN"], 150)
        self.assertEqual(cfg["minRoiPct"], 40)
        self.assertEqual(cfg["minResellScore"], 72)
        self.assertFalse(cfg["allowRisky"])

    def test_34_unified_dashboard_inline_js_passes_node_check(self):
        for p in ("scanner/board7.html", "scanner/flip_dashboard.html"):
            html = (BASE / p).read_text(encoding="utf-8")
            scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
            self.assertTrue(scripts, f"No script block in {p}")
            for s in scripts:
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                    tf.write(s)
                    tmp = Path(tf.name)
                try:
                    subprocess.run(["node", "--check", str(tmp)], check=True)
                finally:
                    tmp.unlink(missing_ok=True)

    def test_35_json_ld_fallback_in_adapters_works_when_html_changes(self):
        from scrapers.adapters import create_adapter, load_stores_config
        cfg = load_stores_config(BASE / "config" / "stores.json")
        ws2_cfg = next(s for s in cfg["stores"] if s["id"] == "ws2_pl")
        ad = create_adapter(ws2_cfg, config=cfg)
        html = """
        <script type="application/ld+json">
        {"@context":"https://schema.org","@type":"Product","name":"Salomon XT-6 Black Phantom",
         "brand":{"@type":"Brand","name":"Salomon"},"sku":"L41086600","size":["42","43 1/3"],
         "offers":{"@type":"Offer","price":"429.00","priceCurrency":"PLN","url":"https://ws2.pl/pl/xt6","availability":"https://schema.org/InStock"}}
        </script>
        """
        offers = ad.parse(html, "https://ws2.pl/pl/wyprzedaz")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "L41086600")
        self.assertEqual(offers[0].brand, "Salomon")

    def test_36_resell_engine_detects_new_balance_asics_salomon_hype_no_rrp_clamp(self):
        res = resell_engine.evaluate_offer({
            "brand": "New Balance",
            "title": "New Balance 2002R Protection Pack Rain Cloud M2002RDA",
            "sku": "M2002RDA",
            "url": "https://www.bstn.com/eu_en/p/m2002rda",
            "domain": "bstn.com",
            "price": 320.0,
            "original": 699.0,
            "fee": 40.0,
            "currency": "EUR",
            "shoe": True,
            "sizes": ["42.5", "43", "44"],
            "proof": "code",
            "exact_n": 3,
            "est_resale_pln": 780.0,
        })
        # Protection Pack is exempt from the 0.90*RRP GR cap!
        self.assertAlmostEqual(res["resell_base_pln"], 780.0)
        self.assertGreaterEqual(res["resell_score"], 85)


if __name__ == "__main__":
    unittest.main()

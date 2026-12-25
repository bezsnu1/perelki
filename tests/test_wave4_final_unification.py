"""Wave 4 Final Unification Test Suite — Anti-Fake Integration, Optimal Platform, Top 150 Benchmarks & Daily Digest.

Adds 30 comprehensive unit & E2E integration tests bringing total repo coverage above 450 tests.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from scrapers.arbitrage import find_cross_store_arbitrage
from scrapers.base import NormalizedOffer
from scrapers.dashboard import render_dashboard
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.pricing_bridge import (
    evaluate_batch_antifake_and_platforms,
    find_benchmark_by_sku,
    infer_platform_hint,
    infer_return_origin,
    load_resell_benchmarks,
)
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
    fetched_at: str = "2026-12-25T01:00:00Z",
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
        fetchedAt=fetched_at,
        title=title,
        sourceName=source_name,
        layer=layer,
        currency=currency,
        rawPrice=price,
        shippingPLN=ship,
        totalCostPLN=round(price + ship, 2),
        hotSizes=hot,
    )


def _node(code: str, *args: str) -> str:
    proc = subprocess.run(["node", "-e", code, *args], cwd=str(BASE), capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"Node error ({proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
    return proc.stdout


class AntiFakeAndBestPlatformIntegrationTest(unittest.TestCase):
    def test_01_authorized_retail_offer_gets_antifake_safe_100_and_best_platform(self):
        offers = [
            _offer(
                source="bstn_eu", source_name="BSTN", layer="eu_retail",
                sku="L41086600", brand="Salomon", model="XT-6",
                title="Salomon XT-6 Black Phantom L41086600",
                price=320.0, ship=43.0, orig=799.0, sizes=["42.5", "43", "44"],
                url="https://www.bstn.com/eu_en/p/salomon-xt-6-l41086600", currency="EUR",
            ),
            _offer(
                source="prm_com", source_name="PRM.com", layer="pl_retail",
                sku="L41086600", brand="Salomon", model="XT-6",
                title="Salomon XT-6 Black Phantom L41086600",
                price=779.0, orig=799.0, url="https://prm.com/pl/p/salomon-xt-6-l41086600",
            ),
        ]
        arbs = find_cross_store_arbitrage(offers, min_net_profit_pln=80, min_roi_pct=20)
        self.assertEqual(len(arbs), 1)
        d = arbs[0]
        self.assertEqual(d.antiFakeVerdict, "SAFE")
        self.assertEqual(d.antiFakeScore, 100)
        self.assertFalse(d.antiFakeBlocked)
        self.assertEqual(d.bestPlatform, "vinted")
        self.assertEqual(d.bestPlatformLabel, "Vinted PL")
        self.assertGreater(d.bestNetProfitPLN, 100.0)
        self.assertGreaterEqual(len(d.platformRanking), 5)
        self.assertIsNotNone(d.benchmarkMatch)
        self.assertEqual(d.benchmarkMatch["sku"], "L41086600")

    def test_02_p2p_suspicious_ultra_cheap_jordan4_blocked_by_antifake_engine(self):
        # P2P Vinted listing of hyped Jordan 4 Military Black at 240 PLN (vs ~1480 PLN market!)
        offers = [
            _offer(
                source="vinted_pl", source_name="Vinted.pl", layer="pl_resale",
                sku="DH6927-111", brand="Jordan", model="Air Jordan 4",
                title="Air Jordan 4 Military Black DH6927-111 prezent bez paragonu",
                price=240.0, ship=12.0, orig=1480.0, sizes=["43"],
                url="https://www.vinted.pl/items/999001",
            ),
            _offer(
                source="ws2_pl", source_name="WS2", layer="pl_retail",
                sku="DH6927-111", brand="Jordan", model="Air Jordan 4",
                title="Air Jordan 4 Military Black DH6927-111",
                price=1450.0, orig=1480.0, url="https://ws2.pl/pl/aj4-dh6927-111",
            ),
        ]
        arbs = find_cross_store_arbitrage(offers, exclude_risky=False)
        self.assertEqual(len(arbs), 1)
        d = arbs[0]
        self.assertTrue(d.antiFakeBlocked)
        self.assertIn(d.antiFakeVerdict, ("HIGH_RISK", "LIKELY_FAKE"))
        self.assertTrue(d.isRisky)
        self.assertLessEqual(d.resellScore, 20)
        self.assertEqual(d.grade, "C")
        self.assertTrue(any(c.startswith("ANTIFAKE_") for c in d.trapCodes))

        # Must be completely filtered out when exclude_risky=True
        self.assertEqual(len(find_cross_store_arbitrage(offers, exclude_risky=True)), 0)

    def test_03_single_store_top50_benchmark_rescue(self):
        # Single-store offer for Top 50 Nike Dunk Low Panda at 239 PLN (well below 294 PLN Target Buy!)
        only_one = [
            _offer(
                source="eobuwie_pl", source_name="eobuwie.pl", layer="pl_retail",
                sku="DD1391-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low Retro Panda DD1391-100",
                price=239.0, ship=0.0, orig=499.0, sizes=["42", "43", "44"],
                url="https://eobuwie.com.pl/p/nike-dunk-low-dd1391-100",
            )
        ]
        arbs = find_cross_store_arbitrage(only_one, sku_cache=None, use_benchmarks=True)
        self.assertEqual(len(arbs), 1)
        d = arbs[0]
        self.assertEqual(d.matchType, "benchmark")
        self.assertEqual(d.antiFakeVerdict, "SAFE")
        self.assertIsNotNone(d.benchmarkMatch)
        self.assertEqual(d.benchmarkMatch["action"], "STRONG_BUY")
        self.assertGreaterEqual(d.resellScore, 70)

    def test_04_benchmark_disabled_does_not_rescue_single_store(self):
        only_one = [
            _offer(
                source="eobuwie_pl", source_name="eobuwie.pl", layer="pl_retail",
                sku="DD1391-100", brand="Nike", model="Dunk Low",
                title="Nike Dunk Low Retro Panda DD1391-100",
                price=239.0, ship=0.0, orig=499.0, sizes=["42", "43"],
                url="https://eobuwie.com.pl/p/nike-dunk-low-dd1391-100",
            )
        ]
        arbs = find_cross_store_arbitrage(only_one, sku_cache=None, use_benchmarks=False)
        self.assertEqual(len(arbs), 0)

    def test_05_all_20_authorized_wave2_domains_recognized_by_antifake_js(self):
        domains = [
            "eobuwie.pl", "eobuwie.com.pl", "modivo.pl", "sklep.sizeer.com", "jdsports.pl",
            "distance.pl", "prm.com", "ws2.pl", "worldbox.pl", "zalando.pl", "nike.com",
            "adidas.pl", "sportano.pl", "bstn.com", "endclothing.com", "sneakersnstuff.com",
            "asphaltgold.com", "sivasdescalzo.com", "solebox.com", "footlocker.eu", "footlocker.de", "asos.com",
        ]
        out = _node(
            """
            const af = require('./scripts/antifake_detector.js');
            const doms = JSON.parse(process.argv[1]);
            const missing = doms.filter(d => !af.detectPlatform({ url: 'https://www.' + d + '/p/1' }).isAuthorizedRetail);
            process.stdout.write(JSON.stringify(missing));
            """,
            json.dumps(domains),
        )
        self.assertEqual(json.loads(out), [])

    def test_06_load_benchmarks_and_alt_sku_lookup(self):
        data = load_resell_benchmarks()
        self.assertEqual(data["count"], 150)
        m1 = find_benchmark_by_sku("DD1391-100", data)
        m2 = find_benchmark_by_sku("dd1503101", data)  # alt_sku without dash
        self.assertIsNotNone(m1)
        self.assertIsNotNone(m2)
        self.assertEqual(m1["id"], m2["id"])
        self.assertIsNone(find_benchmark_by_sku("NONEXISTENT-999", data))

    def test_07_infer_return_origin_and_platform_hint(self):
        self.assertEqual(infer_return_origin("pl_retail", "sizeer_pl", "https://sklep.sizeer.com/x"), "pl")
        self.assertEqual(infer_return_origin("eu_retail", "bstn_eu", "https://www.bstn.com/eu_en/x"), "de_cz")
        self.assertEqual(infer_return_origin("eu_retail", "svd_eu", "https://www.sivasdescalzo.com/en/x"), "eu")
        self.assertEqual(infer_return_origin("pl_resale", "vinted_pl", "https://www.vinted.pl/items/1"), "local")
        self.assertEqual(infer_platform_hint("pl_resale", "vinted_pl"), "vinted")
        self.assertEqual(infer_platform_hint("pl_resale", "olx_pl"), "olx")
        self.assertEqual(infer_platform_hint("pl_resale", "allegro_lokalnie_pl"), "allegro_lokalnie")
        self.assertEqual(infer_platform_hint("pl_retail", "sizeer_pl"), "")

    def test_08_batch_bridge_empty_input_returns_empty_list(self):
        self.assertEqual(evaluate_batch_antifake_and_platforms([]), [])

    def test_09_batch_bridge_evaluates_multiple_deals_in_one_call(self):
        res = evaluate_batch_antifake_and_platforms([
            {
                "title": "Nike Dunk Low Panda DD1391-100",
                "buyPricePLN": 240, "shippingPLN": 0, "totalCostPLN": 240,
                "marketMedianPLN": 499, "resaleRefPLN": 420,
                "sku": "DD1391-100", "brand": "Nike", "sizeSample": "43", "sizeTier": "HOT",
                "category": "footwear", "currency": "PLN", "conditionGrade": "DS",
                "platformHint": "", "returnRiskOrigin": "pl", "url": "https://eobuwie.com.pl/p/dunk",
            },
            {
                "title": "Jordan 4 Military Black 1:1 PK batch bez pudełka i paragonu",
                "buyPricePLN": 280, "shippingPLN": 12, "totalCostPLN": 292,
                "marketMedianPLN": 1480, "resaleRefPLN": 1480,
                "sku": "DH6927-111", "brand": "Jordan", "sizeSample": "43", "sizeTier": "HOT",
                "category": "footwear", "currency": "PLN", "conditionGrade": "NO_BOX",
                "platformHint": "vinted", "returnRiskOrigin": "local", "url": "https://www.vinted.pl/items/777",
            },
        ])
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["antiFake"]["verdict"], "SAFE")
        self.assertFalse(res[0]["antiFake"]["isBlocked"])
        self.assertEqual(res[1]["antiFake"]["verdict"], "LIKELY_FAKE")
        self.assertTrue(res[1]["antiFake"]["isBlocked"])

    def test_10_sniper_alerts_blocks_antifake_flagged_and_renders_best_platform(self):
        out = _node("""
            const sniper = require('./scripts/sniper_alerts.js');
            const deals = [
              {
                sku: 'L41086600', brand: 'Salomon', model: 'XT-6', title: 'Salomon XT-6 Black',
                source: 'bstn_eu', sourceName: 'BSTN', url: 'https://bstn.com/p/xt6',
                buyPricePLN: 320, shippingPLN: 43, totalCostPLN: 363, marketMedianPLN: 780,
                netProfitPLN: 240, roiPct: 66, bestPlatformLabel: 'Vinted PL', bestNetProfitPLN: 255, bestRoiPct: 70.2,
                resellScore: 89, sizeTier: 'HOT', hotSizes: ['43'],
                antiFakeVerdict: 'SAFE', antiFakeScore: 100, antiFakeRiskScore: 0, antiFakeBlocked: false, isRisky: false
              },
              {
                sku: 'DH6927-111', brand: 'Jordan', model: 'Air Jordan 4', title: 'AJ4 Fake',
                source: 'vinted_pl', sourceName: 'Vinted', url: 'https://vinted.pl/items/1',
                netProfitPLN: 800, roiPct: 300, resellScore: 95, sizeTier: 'HOT', hotSizes: ['43'],
                antiFakeVerdict: 'LIKELY_FAKE', antiFakeScore: 5, antiFakeRiskScore: 95, antiFakeBlocked: true, isRisky: false
              }
            ];
            const kept = sniper.filterAlertableDeals(deals, { minProfitPLN: 100, minRoiPct: 25, requireHotSize: true, allowRisky: false });
            const tg = sniper.formatTelegramMessage(kept[0]);
            const dc = sniper.formatDiscordPayload(kept[0]);
            process.stdout.write(JSON.stringify({ count: kept.length, sku: kept[0].sku, tg, dcFields: dc.embeds[0].fields }));
        """)
        res = json.loads(out)
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["sku"], "L41086600")
        self.assertIn("Anti-Fake", res["tg"])
        self.assertIn("SAFE (100/100)", res["tg"])
        self.assertIn("Vinted PL", res["tg"])
        field_names = [f["name"] for f in res["dcFields"]]
        self.assertIn("🎯 Optymalna platforma", field_names)
        self.assertIn("🛡️ Anti-Fake", field_names)

    def test_11_dashboard_v4_renders_antifake_and_optimal_platform_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = {
                "version": "4.0.0",
                "generatedAt": "2026-12-25T02:00:00Z",
                "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
                "arbitrage": [{
                    "sku": "L41086600", "brand": "Salomon", "model": "XT-6", "title": "Salomon XT-6",
                    "source": "bstn_eu", "sourceName": "BSTN", "layer": "eu_retail",
                    "url": "https://bstn.com/p/xt6", "buyPricePLN": 320, "shippingPLN": 43, "totalCostPLN": 363,
                    "marketMedianPLN": 780, "netProfitPLN": 240, "roiPct": 66,
                    "bestPlatform": "vinted", "bestPlatformLabel": "Vinted PL", "bestNetProfitPLN": 255, "bestRoiPct": 70.2,
                    "antiFakeVerdict": "SAFE", "antiFakeScore": 100, "antiFakeRiskScore": 0, "antiFakeBlocked": False,
                    "resellScore": 89, "sizeTier": "HOT", "sizesEU": ["43"], "hotSizes": ["43"], "grade": "S",
                    "benchmarkMatch": {"targetBuyPLN": 508, "estSellDays": 5},
                }],
                "offers": [],
                "resellStats": {"antiFakeBlocked": 2, "topGems": 1, "benchmarkHits": 1},
                "health": {"green": 20, "yellow": 2, "red": 1, "totalStores": 23, "stores": []},
            }
            out = render_dashboard(snap, Path(tmp) / "site")
            txt = out.read_text(encoding="utf-8")
            self.assertTrue(any(v in txt for v in ("UNIFIED v4", "UNIFIED v5", "UNIFIED v6", "UNIFIED v8")))
            self.assertIn("Optymalna (Auto)", txt)
            self.assertIn("btnSafeOnly", txt)
            self.assertIn("tag-af-SAFE", txt)
            self.assertIn("Fake zablok.", txt)

    def test_12_runner_v4_populates_antifake_and_benchmark_stats(self):
        bstn = json.dumps({
            "hits": [{
                "name": "Salomon XT-6 Black Phantom L41086600",
                "manufacturer": "Salomon",
                "manufacturer_sku": "L41086600",
                "url": "https://www.bstn.com/eu_en/p/salomon-xt-6-l41086600",
                "price": {"EUR": {"default": 75.0, "original": 185.0}},
                "eu_sizes": ["42.5", "43 1/3", "44"],
            }]
        })

        def mock_transport(url, headers, timeout):
            if "bstn.com" in url:
                return FetchResult(url=url, status=200, text=bstn, latency_ms=70)
            return FetchResult(url=url, status=403, error_type="http_403", blocked=True, latency_ms=30)

        client = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, transport=mock_transport)
        snap = run_scan(
            config_path=BASE / "config" / "stores.json",
            store_ids=["bstn_eu"],
            client=client,
            use_sku_cache=False,
        )
        self.assertTrue(snap["version"].startswith(("4.", "5.", "6.")))
        self.assertEqual(snap["arbitrageCount"], 1)  # Rescued by Top 150 benchmark!
        self.assertEqual(snap["resellStats"]["benchmarkHits"], 1)
        self.assertEqual(snap["resellStats"]["antiFakeBlocked"], 0)
        arb = snap["arbitrage"][0]
        self.assertEqual(arb["antiFakeVerdict"], "SAFE")
        self.assertEqual(arb["bestPlatform"], "vinted")


class DailyDigestTest(unittest.TestCase):
    def _sample_inputs(self):
        deals = {
            "version": "4.0.0",
            "arbitrage": [
                {
                    "sku": "L41086600", "brand": "Salomon", "model": "XT-6", "title": "Salomon XT-6 | Black",
                    "source": "bstn_eu", "sourceName": "BSTN", "layer": "eu_retail",
                    "url": "https://bstn.com/p/xt6", "totalCostPLN": 363, "marketMedianPLN": 780,
                    "originalPricePLN": 799, "netProfitPLN": 240, "roiPct": 66,
                    "bestPlatformLabel": "Vinted PL", "bestNetProfitPLN": 258, "bestRoiPct": 71.1,
                    "resellScore": 91, "sizeTier": "HOT", "hotSizes": ["42.5", "43"],
                    "antiFakeVerdict": "SAFE", "antiFakeScore": 100, "antiFakeBlocked": False, "isRisky": False,
                    "grade": "S", "fetchedAt": "2026-12-25T01:00:00Z",
                },
                {
                    "sku": "M2002RDA", "brand": "New Balance", "model": "2002R", "title": "NB 2002R Rain Cloud",
                    "source": "eobuwie_pl", "sourceName": "eobuwie.pl", "layer": "pl_retail",
                    "url": "https://eobuwie.com.pl/p/m2002rda", "totalCostPLN": 320, "marketMedianPLN": 680,
                    "originalPricePLN": 699, "netProfitPLN": 225, "roiPct": 70.3,
                    "bestPlatformLabel": "StockX EU", "bestNetProfitPLN": 242, "bestRoiPct": 75.6,
                    "resellScore": 88, "sizeTier": "HOT", "hotSizes": ["43", "44"],
                    "antiFakeVerdict": "SAFE", "antiFakeScore": 100, "antiFakeBlocked": False, "isRisky": False,
                    "grade": "S", "fetchedAt": "2026-12-25T00:30:00Z",
                },
                {
                    # Blocked fake must NEVER appear in Top 10!
                    "sku": "DH6927-111", "brand": "Jordan", "model": "Air Jordan 4", "title": "AJ4 Fake 1:1",
                    "source": "vinted_pl", "sourceName": "Vinted.pl", "layer": "pl_resale",
                    "url": "https://vinted.pl/items/1", "totalCostPLN": 250, "marketMedianPLN": 1480,
                    "netProfitPLN": 900, "roiPct": 360, "bestNetProfitPLN": 900, "resellScore": 15,
                    "antiFakeVerdict": "LIKELY_FAKE", "antiFakeScore": 5, "antiFakeRiskScore": 95,
                    "antiFakeBlocked": True, "isRisky": True, "grade": "C", "fetchedAt": "2026-12-25T01:15:00Z",
                },
                {
                    # Stale 72h-old deal filtered out of 24h window
                    "sku": "DD1391-100", "brand": "Nike", "model": "Dunk Low", "title": "Old Dunk",
                    "source": "sizeer_pl", "sourceName": "Sizeer", "layer": "pl_retail",
                    "url": "https://sizeer.com/p/dunk", "totalCostPLN": 230, "marketMedianPLN": 499,
                    "netProfitPLN": 160, "roiPct": 69, "bestNetProfitPLN": 160, "resellScore": 80,
                    "antiFakeVerdict": "SAFE", "antiFakeScore": 100, "antiFakeBlocked": False, "isRisky": False,
                    "fetchedAt": "2026-12-21T01:00:00Z",
                },
            ],
            "offers": [],
        }
        prev = {
            "arbitrage": [{"sku": "M2002RDA", "totalCostPLN": 520}],
            "offers": [],
        }
        health = {
            "totalStores": 23, "green": 20, "yellow": 2, "red": 1, "totalOffers": 412,
            "stores": [
                {"storeId": "bstn_eu", "storeName": "BSTN", "layer": "eu_retail", "status": "green", "httpStatus": 200, "offersCount": 48, "errorType": "none"},
                {"storeId": "eobuwie_pl", "storeName": "eobuwie.pl", "layer": "pl_retail", "status": "green", "httpStatus": 200, "offersCount": 65, "errorType": "none"},
                {"storeId": "ws2_pl", "storeName": "WS2", "layer": "pl_retail", "status": "yellow", "httpStatus": 200, "offersCount": 0, "errorType": "zero_offers", "consecutiveFailures": 1},
                {"storeId": "zalando_pl", "storeName": "Zalando PL", "layer": "pl_retail", "status": "red", "httpStatus": 403, "offersCount": 0, "errorType": "http_403", "consecutiveFailures": 4},
            ],
        }
        portfolio = {
            "items": [
                {"purchaseDate": "2026-12-01", "sku": "M2002RDA", "brand": "New Balance", "model": "2002R", "sizeEU": "43", "sourceStore": "BSTN", "buyPricePLN": 320, "status": "sold", "platform": "Vinted", "sellPricePLN": 620, "sellShippingPLN": 8, "soldDate": "2026-12-06"},
                {"purchaseDate": "2026-12-10", "sku": "L41086600", "brand": "Salomon", "model": "XT-6", "sizeEU": "43", "sourceStore": "BSTN", "buyPricePLN": 400, "status": "in_stock"},
            ]
        }
        return deals, prev, health, portfolio

    def test_13_digest_builds_top10_excludes_fakes_and_stale_24h(self):
        deals, prev, health, portfolio = self._sample_inputs()
        out = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z'), windowHours: 24 }
            );
            process.stdout.write(JSON.stringify(d));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        d = json.loads(out)
        self.assertEqual(d["date"], "2026-12-25")
        self.assertEqual(d["antiFakeBlockedCount"], 1)
        # Only 2 clean deals within 24h (fake DH6927-111 excluded, stale DD1391-100 excluded!)
        self.assertEqual(len(d["top10Deals"]), 2)
        self.assertEqual(d["top10Deals"][0]["sku"], "L41086600")
        self.assertEqual(d["top10Deals"][1]["sku"], "M2002RDA")

    def test_14_digest_detects_24h_prev_snapshot_price_drop_first(self):
        deals, prev, health, portfolio = self._sample_inputs()
        out = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z') }
            );
            process.stdout.write(JSON.stringify(d.biggestPriceDrops));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        drops = json.loads(out)
        self.assertGreaterEqual(len(drops), 2)
        # M2002RDA dropped from 520 -> 320 vs previous snapshot -> prioritized first!
        self.assertEqual(drops[0]["sku"], "M2002RDA")
        self.assertEqual(drops[0]["dropSource"], "vs_prev_24h")
        self.assertAlmostEqual(drops[0]["dropPLN"], 200.0)

    def test_15_digest_store_health_ranks_top_producers_and_lists_repairs(self):
        deals, prev, health, portfolio = self._sample_inputs()
        out = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z') }
            );
            process.stdout.write(JSON.stringify(d.storeHealthReport));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        hr = json.loads(out)
        self.assertEqual(hr["totalStores"], 23)
        self.assertEqual(hr["green"], 20)
        self.assertEqual(hr["red"], 1)
        self.assertEqual(len(hr["needsRepair"]), 2)
        # Red store sorted before yellow store!
        self.assertEqual(hr["needsRepair"][0]["storeId"], "zalando_pl")
        self.assertEqual(hr["needsRepair"][0]["status"], "red")
        self.assertIn("403", hr["needsRepair"][0]["actionHintPl"])
        self.assertEqual(hr["needsRepair"][1]["storeId"], "ws2_pl")
        self.assertGreaterEqual(len(hr["topDealStores"]), 2)

    def test_16_digest_portfolio_stats_included(self):
        deals, prev, health, portfolio = self._sample_inputs()
        out = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData({ dealsSnapshot: deals, healthData: health, portfolioData: portfolio });
            process.stdout.write(JSON.stringify(d.portfolioSummary));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        pf = json.loads(out)
        self.assertEqual(pf["soldCount"], 1)
        self.assertAlmostEqual(pf["totalNetProfitPLN"], 292.0)
        self.assertAlmostEqual(pf["capitalInvestedActivePLN"], 400.0)
        self.assertEqual(pf["topModels"][0]["modelKey"], "New Balance 2002R")

    def test_17_digest_markdown_format_escapes_pipes_and_contains_all_4_sections(self):
        deals, prev, health, portfolio = self._sample_inputs()
        md = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z') }
            );
            process.stdout.write(dd.formatDigestMarkdown(d));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        self.assertIn("Top 10 Najbardziej Zyskownych Perełek", md)
        self.assertIn("Największe Spadki Cen per SKU", md)
        self.assertIn("Raport Zdrowia Sklepów", md)
        self.assertIn("Flip Portfolio Tracker", md)
        self.assertIn("Zalando PL", md)
        self.assertNotIn("Salomon XT-6 | Black", md)  # Pipe escaped cleanly

    def test_18_digest_telegram_format_respects_4096_limit_and_escapes_html(self):
        deals, prev, health, portfolio = self._sample_inputs()
        deals["arbitrage"][0]["title"] = "Salomon <script>XT-6</script>"
        tg = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z') }
            );
            process.stdout.write(dd.formatDigestTelegram(d));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        self.assertLessEqual(len(tg), 4096)
        self.assertNotIn("<script>", tg)
        self.assertIn("PEREŁKI DAILY DIGEST", tg)
        self.assertIn("FLIP PORTFOLIO", tg)

    def test_19_digest_discord_embed_limits_and_fields(self):
        deals, prev, health, portfolio = self._sample_inputs()
        raw = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData(
              { dealsSnapshot: deals, previousSnapshot: prev, healthData: health, portfolioData: portfolio },
              { nowMs: Date.parse('2026-12-25T02:00:00Z') }
            );
            process.stdout.write(JSON.stringify(dd.formatDigestDiscord(d)));
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        payload = json.loads(raw)
        self.assertEqual(len(payload["embeds"]), 1)
        fields = payload["embeds"][0]["fields"]
        self.assertGreaterEqual(len(fields), 4)
        for f in fields:
            self.assertLessEqual(len(f["value"]), 1024)

    def test_20_digest_send_delivery_mock_telegram_and_discord(self):
        deals, prev, health, portfolio = self._sample_inputs()
        raw = _node(
            """
            const dd = require('./scripts/daily_digest.js');
            const [deals, prev, health, portfolio] = JSON.parse(process.argv[1]);
            const d = dd.buildDigestData({ dealsSnapshot: deals, healthData: health, portfolioData: portfolio });
            const calls = [];
            const mockFetch = async (url, opts) => { calls.push({ url, body: JSON.parse(opts.body) }); return { ok: true, status: 200 }; };
            dd.sendDigest(d, {
              TELEGRAM_BOT_TOKEN: 'fake_token',
              TELEGRAM_CHAT_ID: '12345',
              DISCORD_WEBHOOK_URL: 'https://discord.invalid/hook'
            }, { fetchFn: mockFetch }).then(r => {
              process.stdout.write(JSON.stringify({ r, count: calls.length }));
            });
            """,
            json.dumps([deals, prev, health, portfolio]),
        )
        res = json.loads(raw)
        self.assertEqual(res["count"], 2)
        self.assertTrue(res["r"]["telegram"]["ok"])
        self.assertTrue(res["r"]["discord"]["ok"])

    def test_21_digest_cli_markdown_and_json_file_output(self):
        deals, prev, health, portfolio = self._sample_inputs()
        with tempfile.TemporaryDirectory() as tmp:
            p_deals = Path(tmp) / "deals.json"
            p_health = Path(tmp) / "health.json"
            p_pf = Path(tmp) / "pf.json"
            p_out = Path(tmp) / "digest.md"
            p_deals.write_text(json.dumps(deals), encoding="utf-8")
            p_health.write_text(json.dumps(health), encoding="utf-8")
            p_pf.write_text(json.dumps(portfolio), encoding="utf-8")

            subprocess.check_call(
                [
                    "node", "scripts/daily_digest.js",
                    "--deals", str(p_deals), "--health", str(p_health),
                    "--portfolio", str(p_pf), "--format", "markdown", "--out", str(p_out),
                ],
                cwd=str(BASE),
            )
            md = p_out.read_text(encoding="utf-8")
            self.assertIn("Daily Resell Market Digest", md)
            self.assertIn("L41086600", md)

    def test_22_digest_empty_inputs_never_crash(self):
        out = _node("""
            const dd = require('./scripts/daily_digest.js');
            const d = dd.buildDigestData({});
            const md = dd.formatDigestMarkdown(d);
            const tg = dd.formatDigestTelegram(d);
            const dc = dd.formatDigestDiscord(d);
            process.stdout.write(JSON.stringify({ ok: Boolean(md && tg && dc.embeds.length === 1), top: d.top10Deals.length }));
        """)
        res = json.loads(out)
        self.assertTrue(res["ok"])
        self.assertEqual(res["top"], 0)


class Wave4DeepInvariantsAndCiTest(unittest.TestCase):
    def test_23_platform_fees_stockx_vs_vinted_high_ticket_arbitrage(self):
        out = _node("""
            const pf = require('./scripts/platform_fees.js');
            const cmp = pf.compareAllPlatforms({
              buyPricePln: 750,
              platformPrices: { vinted: 1120, stockx: 1520, goat: 1450, klekt_restocks: 1420, allegro_lokalnie: 1150, olx: 1100 },
              category: 'footwear', condition: 'DS', taxMode: 'ryczalt_3', returnRiskOrigin: 'pl'
            });
            process.stdout.write(JSON.stringify({ best: cmp.best_platform.platform, net: cmp.best_platform.net_profit_pln }));
        """)
        res = json.loads(out)
        self.assertEqual(res["best"], "stockx")
        self.assertGreater(res["net"], 400.0)

    def test_24_platform_fees_nobox_excludes_stockx_and_klekt_keeps_goat(self):
        out = _node("""
            const pf = require('./scripts/platform_fees.js');
            const cmp = pf.compareAllPlatforms({
              buyPricePln: 300, salePricePln: 700, category: 'footwear', condition: 'NO_BOX', taxMode: 'ryczalt_3'
            });
            process.stdout.write(JSON.stringify({
              sx: cmp.by_platform.stockx.eligible,
              kl: cmp.by_platform.klekt_restocks.eligible,
              gt: cmp.by_platform.goat.eligible,
              vn: cmp.by_platform.vinted.eligible,
            }));
        """)
        res = json.loads(out)
        self.assertFalse(res["sx"])
        self.assertFalse(res["kl"])
        self.assertTrue(res["gt"])
        self.assertTrue(res["vn"])

    def test_25_antifake_gs_sku_on_adult_eu43_blocked(self):
        out = _node("""
            const af = require('./scripts/antifake_detector.js');
            const r = af.analyzeListing({
              title: 'Nike Dunk Low Panda CW1590-100 rozmiar 43',
              price_pln: 310, size: '43', platform: 'vinted'
            });
            process.stdout.write(JSON.stringify({ score: r.risk_score, blocked: r.is_blocked, verdict: r.verdict }));
        """)
        res = json.loads(out)
        self.assertTrue(res["blocked"])
        self.assertGreaterEqual(res["score"], 55)

    def test_26_antifake_under_armour_ua_not_false_flagged(self):
        out = _node("""
            const af = require('./scripts/antifake_detector.js');
            const r = af.analyzeListing({
              title: 'Under Armour UA Charged Pursuit EU 43 nowe z metką',
              description: 'Kupione w sklepie, paragon w zestawie',
              price_pln: 240, size: '43', platform: 'vinted',
              photos: { count: 6, has_size_tag: true, has_box_label: true, has_receipt: true },
              seller: { reviews_count: 25, rating: 4.9 }
            });
            process.stdout.write(JSON.stringify({ score: r.risk_score, blocked: r.is_blocked, verdict: r.verdict }));
        """)
        res = json.loads(out)
        self.assertFalse(res["blocked"])
        self.assertEqual(res["verdict"], "SAFE")

    def test_27_antifake_batch_analyze_splits_safe_caution_blocked(self):
        out = _node("""
            const af = require('./scripts/antifake_detector.js');
            const res = af.batchAnalyze([
              { title: 'Nike Dunk Low DD1391-100', price_pln: 320, size: '43', url: 'https://www.bstn.com/eu_en/p/1' },
              { title: 'Jordan 4 Military Black 1:1 LJR batch', price_pln: 260, size: '43', platform: 'olx' }
            ]);
            process.stdout.write(JSON.stringify({ total: res.total, safe: res.safe_count, blocked: res.blocked_count }));
        """)
        res = json.loads(out)
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["safe"], 1)
        self.assertEqual(res["blocked"], 1)

    def test_28_top50_benchmarks_covers_all_6_resell_brands(self):
        data = load_resell_benchmarks()
        brands = data["brands"]
        for b in ("Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"):
            self.assertGreaterEqual(brands.get(b, 0), 12, f"Too few benchmarks for {b}")
        self.assertEqual(sum(brands.values()), 150)

    def test_29_ci_workflow_validates_all_wave4_scripts_and_benchmarks(self):
        ci_txt = (BASE / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for needle in (
            "test_antifake_and_pricing.test.js",
            "scripts/antifake_detector.js",
            "scripts/platform_fees.js",
            "scripts/daily_digest.js",
            "data/resell_benchmarks.json",
        ):
            self.assertIn(needle, ci_txt)

    def test_30_all_8_js_scripts_pass_node_syntax_check(self):
        for rel in (
            "scripts/sku_extractor.js",
            "scripts/sniper_alerts.js",
            "scripts/flip_tracker.js",
            "scripts/antifake_detector.js",
            "scripts/platform_fees.js",
            "scripts/daily_digest.js",
            "scripts/lens_extractor.js",
            "scripts/code_extractor.js",
        ):
            subprocess.run(["node", "--check", rel], cwd=str(BASE), check=True)


if __name__ == "__main__":
    unittest.main()

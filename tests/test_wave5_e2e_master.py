"""Wave 5 End-to-End Integration & Master Unification Test Suite.

Covers the complete 33-store unified platform on `ag-resell-master`:
  Mock 33-store HTTP scan (14 PL retail + 16 EU retail + 3 PL resale)
  -> Deduplication
  -> 6-brand SKU extraction (Nike, Jordan, adidas, New Balance, Asics, Salomon)
  -> 5-pillar Anti-Fake Detector (all 30 retail domains whitelisted, P2P stealth fakes blocked)
  -> 6-platform Net Profit & Optimal Sell Platform + Top 150 Benchmarks
  -> 2-scan Price-Drop (>=25% & >=45% PRICE_ERROR) & HOT Size Restock diff engine
  -> Sniper Alerts (dry-run + Telegram/Discord badges + Anti-Fake guard + restock re-alert)
  -> Daily Resell Market Digest (Markdown, Telegram HTML, Discord Embed, JSON)
  -> Mobile-First Fast Flip Feed & Portfolio Dashboard HTML build (v5)
  -> 1-command CLI / npm scripts (`scan:all`, `scan:health`, `digest:daily`, `alerts:dry-run`, `test:all`)
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from scanner import resell_engine
from scrapers.adapters import ADAPTER_REGISTRY, build_adapters, load_stores_config
from scrapers.dashboard import render_dashboard
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.pricing_bridge import infer_return_origin, run_price_diff
from scrapers.runner import run_scan
from scrapers.sizes import normalize_size_to_eu

ROOT = Path(__file__).resolve().parents[1]


def _make_jsonld_page(products: list[dict[str, Any]]) -> str:
    items = []
    for idx, p in enumerate(products, start=1):
        offer_obj: dict[str, Any] = {
            "@type": "Offer",
            "price": str(p["price"]),
            "priceCurrency": p.get("currency", "PLN"),
            "availability": "https://schema.org/InStock",
        }
        if p.get("orig"):
            offer_obj["highPrice"] = str(p["orig"])
        if p.get("condition"):
            offer_obj["itemCondition"] = p["condition"]
        prod_obj: dict[str, Any] = {
            "@type": "Product",
            "name": p["name"],
            "sku": p.get("sku", ""),
            "mpn": p.get("sku", ""),
            "brand": {"@type": "Brand", "name": p["brand"]},
            "url": p["url"],
            "image": p.get("image", "https://cdn.example.com/shoe.jpg"),
            "description": p.get("description", ""),
            "offers": offer_obj,
        }
        if p.get("sizes") is not None:
            prod_obj["size"] = list(p["sizes"])
        items.append({"@type": "ListItem", "position": idx, "item": prod_obj})

    doc = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": items,
    }
    return f'<!doctype html><html><head><script type="application/ld+json">{json.dumps(doc)}</script></head><body>ok</body></html>'


def _make_shopify_json(products: list[dict[str, Any]]) -> str:
    out = []
    for p in products:
        variants = []
        for idx, sz in enumerate(p.get("sizes") or []):
            variants.append({
                "id": 1000 + idx,
                "title": sz,
                "option1": sz,
                "sku": p.get("sku", ""),
                "price": str(p["price"]),
                "compare_at_price": str(p["orig"]) if p.get("orig") else None,
                "available": True,
            })
        if not variants:
            # Sold-out offer with 0 available variants (so scan 1 tracks OOS or BRICK)
            variants.append({
                "id": 9999,
                "title": "EU 48",
                "option1": "EU 48",
                "sku": p.get("sku", ""),
                "price": str(p["price"]),
                "compare_at_price": str(p["orig"]) if p.get("orig") else None,
                "available": True,
            })
        out.append({
            "id": abs(hash(p["name"])) % 10_000_000,
            "title": p["name"],
            "vendor": p["brand"],
            "handle": p.get("handle", "product"),
            "body_html": p.get("description", ""),
            "images": [{"src": "https://cdn.example.com/shopify.jpg"}],
            "variants": variants,
        })
    return json.dumps({"products": out})


def _build_33_store_transport(cfg: dict[str, Any], *, scan_phase: int = 1):
    """Build deterministic mock HTTP transport covering ALL 33 configured stores.

    - Scan 1: Baseline prices & OOS/BRICK sizes on restock target + normal prices on drop targets.
    - Scan 2:
        * `halfprice_pl` drops New Balance 2002R Protection Pack `M2002RDA` from 620 -> 260 PLN (-58% PRICE_ERROR!)
        * `footpatrol_uk` drops Nike Dunk Low Panda `DD1391-100` from £95 -> £54 (-43% SHARP_DROP_24H!)
        * `afew_eu` restocks HOT sizes `42`, `43`, `44` for Jordan 4 Military Black `DH6927-111` (was BRICK-only `48`)
        * `naked_cph_eu` restocks women's HOT adidas sizes `EU 38 2/3`, `EU 39 1/3` for Samba OG `B75806` (was BRICK `35.5`)
        * `vinted_pl` lists both an explicit replica (dropped at scraper layer) AND a stealth scam/fake
          Jordan 4 `DH6927-111` at 195 PLN ("prezent bez pudełka i paragonu, BLIK, 14-21 dni, wszystkie rozmiary")
          that MUST be blocked by the 5-pillar Anti-Fake engine!
        * `sportano_pl` returns HTTP 403 (tests RED HealthMonitor status)
        * `worldbox_pl` returns empty HTML (tests YELLOW 0-offers HealthMonitor status)
        * All other 31 stores return GREEN healthy offers spanning all 6 resell brands (with duplicates to test dedup).
    """
    stores_by_host: dict[str, dict[str, Any]] = {}
    for st in cfg["stores"]:
        for u in st.get("urls") or []:
            host = urlparse(u).netloc.lower().removeprefix("www.")
            stores_by_host[host] = st

    # 6-brand catalog spread across all 33 stores for realistic cross-store arbitrage
    catalog = [
        {"sku": "DD1391-100", "brand": "Nike", "name": "Nike Dunk Low Retro White Black Panda DD1391-100", "pln": 530, "eur": 122, "gbp": 105, "sizes": ["42", "43", "44"]},
        {"sku": "DH6927-111", "brand": "Jordan", "name": "Air Jordan 4 Retro Military Black DH6927-111", "pln": 1050, "eur": 245, "gbp": 210, "sizes": ["42.5", "43", "44"]},
        {"sku": "B75806", "brand": "adidas", "name": "adidas Originals Samba OG Cloud White Core Black B75806", "pln": 499, "eur": 118, "gbp": 98, "sizes": ["EU 42 2/3", "EU 43 1/3"]},
        {"sku": "M2002RDA", "brand": "New Balance", "name": "New Balance 2002R Protection Pack Rain Cloud M2002RDA", "pln": 740, "eur": 172, "gbp": 148, "sizes": ["42.5", "43", "44"]},
        {"sku": "1201A019-108", "brand": "Asics", "name": "Asics Gel-Kayano 14 Cream Black Metallic Plum 1201A019-108", "pln": 760, "eur": 175, "gbp": 152, "sizes": ["42", "43.5", "44"]},
        {"sku": "L41086600", "brand": "Salomon", "name": "Salomon XT-6 Black Phantom L41086600", "pln": 790, "eur": 182, "gbp": 158, "sizes": ["42 2/3", "43 1/3", "44"]},
    ]
    store_ids = [s["id"] for s in cfg["stores"]]
    idx_map = {sid: i for i, sid in enumerate(store_ids)}

    def transport(req_url: str, headers: dict[str, str], timeout: float) -> FetchResult:
        host = urlparse(req_url).netloc.lower().removeprefix("www.")
        st = stores_by_host.get(host)
        if not st:
            return FetchResult(url=req_url, status=404, error_type="http_404")

        sid = st["id"]
        cur = st["currency"]
        base = f"https://{host}"

        # Deterministic Health Monitor test cases (1 RED, 1 YELLOW)
        if sid == "sportano_pl":
            return FetchResult(url=req_url, status=403, text="Access Denied", error_type="http_403", blocked=True, latency_ms=25)
        if sid == "worldbox_pl":
            return FetchResult(url=req_url, status=200, text="<html><body>No sale products</body></html>", latency_ms=15)

        # Special Wave 5 scenario stores
        if sid == "halfprice_pl":
            # Scan 1: 620 PLN -> Scan 2: 260 PLN (-58% PRICE_ERROR!) + duplicate URL to verify dedup
            p_now = 620 if scan_phase == 1 else 260
            item = {
                "name": "New Balance 2002R Protection Pack Rain Cloud M2002RDA",
                "brand": "New Balance",
                "sku": "M2002RDA",
                "price": p_now,
                "orig": 799,
                "currency": "PLN",
                "sizes": ["42.5", "43", "44"],
                "url": f"{base}/p/nb-m2002rda",
            }
            return FetchResult(url=req_url, status=200, text=_make_jsonld_page([item, dict(item)]), latency_ms=18)

        if sid == "footpatrol_uk":
            # Scan 1: £75 -> Scan 2: £46 (-38.7% SHARP_DROP_24H, >100 PLN net profit after UK shipping!)
            gbp_now = 75 if scan_phase == 1 else 46
            item = {
                "name": "Nike Dunk Low Retro White Black Panda DD1391-100",
                "brand": "Nike",
                "sku": "DD1391-100",
                "price": gbp_now,
                "orig": 115,
                "currency": "GBP",
                "sizes": ["UK 8", "UK 8.5", "UK 9"],
                "url": f"{base}/product/dd1391-100",
            }
            return FetchResult(url=req_url, status=200, text=_make_jsonld_page([item]), latency_ms=22)

        if sid == "afew_eu":
            # Shopify store: Scan 1 BRICK-only 48 -> Scan 2 HOT restock 42, 43, 44 below target!
            sizes = ["EU 48"] if scan_phase == 1 else ["EU 42", "EU 43", "EU 44", "EU 48"]
            body = _make_shopify_json([{
                "name": "Air Jordan 4 Retro Military Black DH6927-111",
                "brand": "Jordan",
                "sku": "DH6927-111",
                "handle": "air-jordan-4-military-black-dh6927-111",
                "price": 170,
                "orig": 240,
                "sizes": sizes,
            }])
            return FetchResult(url=req_url, status=200, text=body, latency_ms=19)

        if sid == "naked_cph_eu":
            # Women's Shopify store: Scan 1 adult BRICK EU 36 -> Scan 2 Women's HOT adidas fractional 38 2/3, 39 1/3
            sizes = ["EU 36"] if scan_phase == 1 else ["EU 36", "EU 38 2/3", "EU 39 1/3"]
            body = _make_shopify_json([{
                "name": "adidas Originals Samba OG Women Cloud White B75806",
                "brand": "adidas",
                "sku": "B75806",
                "handle": "adidas-samba-og-b75806",
                "price": 52,
                "orig": 120,
                "sizes": sizes,
            }])
            return FetchResult(url=req_url, status=200, text=body, latency_ms=20)

        if sid == "einhalb43_eu":
            # Deep EU retail sale on Asics Gel-Kayano 14 (must remain Anti-Fake SAFE!)
            item = {
                "name": "Asics Gel-Kayano 14 Cream Black 1201A019-108",
                "brand": "Asics",
                "sku": "1201A019-108",
                "price": 92,
                "orig": 180,
                "currency": "EUR",
                "sizes": ["42", "43.5", "44"],
                "url": f"{base}/p/asics-1201a019-108",
            }
            return FetchResult(url=req_url, status=200, text=_make_jsonld_page([item]), latency_ms=16)

        if sid == "kith_eu":
            # Deep EU retail sale on Salomon XT-6 (must remain Anti-Fake SAFE!)
            body = _make_shopify_json([{
                "name": "Salomon XT-6 Black Phantom L41086600",
                "brand": "Salomon",
                "sku": "L41086600",
                "handle": "salomon-xt-6-l41086600",
                "price": 98,
                "orig": 190,
                "sizes": ["EU 42 2/3", "EU 43 1/3"],
            }])
            return FetchResult(url=req_url, status=200, text=body, latency_ms=17)

        if sid == "vinted_pl":
            # Contains: (1) explicit replica dropped by scraper, (2) stealth fake blocked by Anti-Fake 5-pillar engine,
            # (3) BRICK-only pair, (4) clean legit Salomon deal
            p_fake = 390 if scan_phase == 1 else 195
            items = [
                {
                    "name": "Jordan 4 Military Black DH6927-111 PK batch 1:1 replika",
                    "brand": "Jordan",
                    "sku": "DH6927-111",
                    "price": 220,
                    "currency": "PLN",
                    "sizes": ["43"],
                    "url": f"{base}/items/fake-explicit-1",
                },
                {
                    "name": "Air Jordan 4 Military Black DH6927-111 prezent bez pudełka i paragonu",
                    "brand": "Jordan",
                    "sku": "DH6927-111",
                    "price": p_fake,
                    "currency": "PLN",
                    "sizes": ["43"],
                    "description": "Prezent bez paragonu i bez pudelka, płatność tylko BLIK na WhatsApp, wysyłka 14-21 dni, wszystkie rozmiary dostępne",
                    "url": f"{base}/items/stealth-fake-2",
                },
                {
                    "name": "Nike Dunk Low Panda DD1391-100 nowe z metką",
                    "brand": "Nike",
                    "sku": "DD1391-100",
                    "price": 290,
                    "currency": "PLN",
                    "sizes": ["48.5"],
                    "description": "Nowe z paragonem Nike i pudełkiem",
                    "url": f"{base}/items/brick-only-3",
                },
            ]
            return FetchResult(url=req_url, status=200, text=_make_jsonld_page(items), latency_ms=21)

        # Remaining 24 stores serve peer benchmark prices across all 6 brands
        item_tpl = catalog[idx_map[sid] % len(catalog)]
        raw_p = item_tpl["pln"] if cur == "PLN" else (item_tpl["gbp"] if cur == "GBP" else item_tpl["eur"])
        orig_p = round(raw_p * 1.15, 2)
        if sid == "overkill_eu":
            body = _make_shopify_json([{
                "name": item_tpl["name"],
                "brand": item_tpl["brand"],
                "sku": item_tpl["sku"],
                "handle": item_tpl["sku"].lower(),
                "price": raw_p,
                "orig": orig_p,
                "sizes": item_tpl["sizes"],
            }])
            return FetchResult(url=req_url, status=200, text=body, latency_ms=14)

        page = _make_jsonld_page([{
            "name": item_tpl["name"],
            "brand": item_tpl["brand"],
            "sku": item_tpl["sku"],
            "price": raw_p,
            "orig": orig_p,
            "currency": cur,
            "sizes": item_tpl["sizes"],
            "url": f"{base}/p/{item_tpl['sku'].lower()}",
        }])
        return FetchResult(url=req_url, status=200, text=page, latency_ms=12)

    return transport


class Wave5UnifiedMasterE2ETest(unittest.TestCase):
    """Comprehensive Wave 5 End-to-End & Integration Suite (30 tests)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_stores_config(ROOT / "config" / "stores.json")
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)
        cls.snap_file = cls.tmp / "price_snapshots.json"
        cls.health_file = cls.tmp / "store_health.json"
        cls.deals_scan1_file = cls.tmp / "deals_scan1.json"
        cls.deals_scan2_file = cls.tmp / "deals_scan2.json"

        t0_ms = 1798100000000  # Dec 2026 baseline
        t1_ms = t0_ms + 3 * 3600 * 1000  # +3h (inside 24h sharp-drop window)

        client1 = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            max_retries=0,
            sleep_fn=lambda _: None,
            transport=_build_33_store_transport(cls.cfg, scan_phase=1),
        )
        cls.scan1 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=client1,
            health_path=cls.health_file,
            output_path=cls.deals_scan1_file,
            use_sku_cache=False,
            snapshots_path=cls.snap_file,
            save_snapshots=True,
            mark_missing_oos=True,
            diff_now_ms=t0_ms,
        )

        client2 = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            max_retries=0,
            sleep_fn=lambda _: None,
            transport=_build_33_store_transport(cls.cfg, scan_phase=2),
        )
        cls.scan2 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=client2,
            health_path=cls.health_file,
            output_path=cls.deals_scan2_file,
            use_sku_cache=False,
            snapshots_path=cls.snap_file,
            save_snapshots=True,
            mark_missing_oos=True,
            diff_now_ms=t1_ms,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_all_43_stores_configured_and_registered_across_3_layers(self):
        stores = self.cfg["stores"]
        self.assertEqual(len(stores), 43)
        self.assertEqual(len(ADAPTER_REGISTRY), 43)
        layers = {"pl_retail": 0, "eu_retail": 0, "pl_resale": 0}
        for s in stores:
            self.assertIn(s["adapter"], ADAPTER_REGISTRY)
            layers[s["layer"]] += 1
        self.assertEqual(layers, {"pl_retail": 19, "eu_retail": 21, "pl_resale": 3})

    def test_02_all_40_retail_store_domains_whitelisted_in_both_engines(self):
        retail_urls = []
        for s in self.cfg["stores"]:
            if s["layer"] != "pl_resale":
                retail_urls.append((s["id"], s["urls"][0]))
        self.assertEqual(len(retail_urls), 40)

        # Python resell_engine subdomain-aware check
        for sid, url in retail_urls:
            host = urlparse(url).netloc.lower().removeprefix("www.")
            self.assertTrue(
                resell_engine._is_trusted_retail_domain(host),
                f"{sid} ({host}) missing from resell_engine TRUSTED_RETAIL_DOMAINS",
            )

        # Node antifake_detector.js authorized retail check
        js = (
            "const af = require('./scripts/antifake_detector.js');"
            "const urls = JSON.parse(process.argv[1]);"
            "const bad = urls.filter(([id, u]) => !af.detectPlatform({ url: u }).isAuthorizedRetail);"
            "console.log(JSON.stringify(bad));"
        )
        r = subprocess.run(
            ["node", "-e", js, json.dumps(retail_urls)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(json.loads(r.stdout), [], f"Retail stores not whitelisted in antifake_detector.js: {r.stdout}")

    def test_03_e2e_scan1_runs_all_43_stores_with_health_green_yellow_red(self):
        self.assertTrue(self.scan1["version"].startswith(("5.", "6.", "8.")))
        self.assertEqual(self.scan1["storesConfigured"], 43)
        self.assertEqual(self.scan1["storesScanned"], 43)
        h = self.scan1["health"]
        self.assertEqual(h["totalStores"], 43)
        self.assertEqual(h["green"], 41)
        self.assertEqual(h["yellow"], 1)
        self.assertEqual(h["red"], 1)
        red_ids = [s["storeId"] for s in h["stores"] if s["status"] == "red"]
        yellow_ids = [s["storeId"] for s in h["stores"] if s["status"] == "yellow"]
        self.assertEqual(red_ids, ["sportano_pl"])
        self.assertEqual(yellow_ids, ["worldbox_pl"])

    def test_04_e2e_deduplication_and_6_brand_sku_extraction(self):
        # HalfPrice returned duplicate URL twice — must deduplicate to 1 offer
        hp_offers = [o for o in self.scan2["offers"] if o["source"] == "halfprice_pl"]
        self.assertEqual(len(hp_offers), 1)
        self.assertEqual(hp_offers[0]["sku"], "M2002RDA")

        # All 6 resell brands & canonical SKUs extracted cleanly across the 33 stores
        found_brands = {o["brand"] for o in self.scan2["offers"]}
        found_skus = {o["sku"] for o in self.scan2["offers"]}
        self.assertEqual(found_brands, {"Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"})
        for expected_sku in ("DD1391-100", "DH6927-111", "B75806", "M2002RDA", "1201A019-108", "L41086600"):
            self.assertIn(expected_sku, found_skus)

    def test_05_e2e_antifake_blocks_vinted_stealth_fake_and_allows_wave5_retail_sales(self):
        # Explicit "PK batch 1:1 replika" dropped at scraper layer
        urls = {o["url"] for o in self.scan2["offers"]}
        self.assertNotIn("https://vinted.pl/items/fake-explicit-1", urls)

        # Stealth Vinted fake caught & blocked by 5-pillar Anti-Fake engine
        vinted_arb = [a for a in self.scan2["arbitrage"] if a["source"] == "vinted_pl" and a["sku"] == "DH6927-111"]
        self.assertEqual(len(vinted_arb), 1)
        self.assertTrue(vinted_arb[0]["antiFakeBlocked"])
        self.assertIn(vinted_arb[0]["antiFakeVerdict"], ("HIGH_RISK", "LIKELY_FAKE"))
        self.assertLessEqual(vinted_arb[0]["resellScore"], 20)
        self.assertGreaterEqual(self.scan2["resellStats"]["antiFakeBlocked"], 1)

        # Wave 5 deep retail sales MUST be SAFE (not falsely blocked)
        for sid in ("halfprice_pl", "footpatrol_uk", "einhalb43_eu", "kith_eu", "naked_cph_eu"):
            matching = [a for a in self.scan2["arbitrage"] if a["source"] == sid]
            self.assertTrue(matching, f"Expected arbitrage deal from {sid}")
            self.assertFalse(matching[0]["antiFakeBlocked"], f"{sid} should not be Anti-Fake blocked")
            self.assertEqual(matching[0]["antiFakeVerdict"], "SAFE")

    def test_06_e2e_6_platform_optimal_net_profit_and_benchmarks(self):
        hp = next(a for a in self.scan2["arbitrage"] if a["source"] == "halfprice_pl" and a["sku"] == "M2002RDA")
        self.assertTrue(hp["bestPlatformLabel"])
        self.assertGreater(hp["bestNetProfitPLN"], 250)
        self.assertGreater(hp["bestRoiPct"], 80)
        self.assertGreaterEqual(len(hp["platformRanking"]), 4)
        self.assertIsNotNone(hp["benchmarkMatch"])
        self.assertEqual(hp["benchmarkMatch"]["sku"], "M2002RDA")

    def test_07_e2e_2scan_price_error_and_sharp_drop_24h_detected_and_attached(self):
        pd = self.scan2["priceDiff"]
        self.assertGreaterEqual(pd["summary"]["priceErrors"], 1)
        self.assertGreaterEqual(pd["summary"]["sharpDrops24h"], 1)

        # HalfPrice M2002RDA dropped 620 -> 260 (-58%) => PRICE_ERROR attached to arbitrage deal
        hp = next(a for a in self.scan2["arbitrage"] if a["source"] == "halfprice_pl" and a["sku"] == "M2002RDA")
        self.assertEqual(hp["diffEventType"], "PRICE_ERROR")
        self.assertGreaterEqual(hp["priceDrop24hPct"], 55.0)
        self.assertEqual(hp["sniperPriority"], "P0_CRITICAL")

        # Footpatrol UK DD1391-100 dropped £75 -> £46 (-38.7%) => SHARP_DROP_24H attached
        fp = next(a for a in self.scan2["arbitrage"] if a["source"] == "footpatrol_uk" and a["sku"] == "DD1391-100")
        self.assertIn(fp["diffEventType"], ("SHARP_DROP_24H", "PRICE_ERROR"))
        self.assertGreaterEqual(fp["priceDrop24hPct"], 35.0)
        self.assertGreaterEqual(self.scan2["resellStats"]["priceErrors"], 1)

    def test_08_e2e_2scan_hot_size_restock_men_and_women_adidas_fractions(self):
        pd = self.scan2["priceDiff"]
        self.assertGreaterEqual(pd["summary"]["hotSizeRestocks"], 2)
        restock_events = [e for e in pd["events"] if e["eventType"] == "HOT_SIZE_RESTOCK"]
        sources = {e["source"] for e in restock_events}
        self.assertIn("afew_eu", sources)
        self.assertIn("naked_cph_eu", sources)

        afew_ev = next(e for e in restock_events if e["source"] == "afew_eu")
        self.assertEqual(set(afew_ev["restockedHotSizes"]), {"42", "43", "44"})

        naked_ev = next(e for e in restock_events if e["source"] == "naked_cph_eu")
        self.assertIn("38 2/3", naked_ev["restockedHotSizes"])
        self.assertIn("39 1/3", naked_ev["restockedHotSizes"])

        # Attached directly onto arbitrage deal for UI & Sniper Alerts
        afew_arb = next(a for a in self.scan2["arbitrage"] if a["source"] == "afew_eu")
        self.assertIn("43", afew_arb["restockedHotSizes"])

    def test_09_e2e_antifake_block_preserved_inside_price_diff_sniper_queue(self):
        # Vinted stealth fake dropped 390 -> 195 (-50%) in Scan 2!
        # Even if price_diff_tracker sees a 50% drop, runner MUST propagate antiFakeBlocked=True!
        sq_vinted = [q for q in self.scan2["priceDiff"]["sniperQueue"] if q["source"] == "vinted_pl" and q["sku"] == "DH6927-111"]
        if sq_vinted:
            self.assertTrue(sq_vinted[0]["antiFakeBlocked"])
            self.assertTrue(sq_vinted[0]["isRisky"])

    def test_10_e2e_sniper_alerts_dry_run_on_scan2_blocks_fake_and_formats_diff_badges(self):
        hist = self.tmp / "alert_hist_e2e.json"
        js = (
            "const fs = require('node:fs');"
            "const sniper = require('./scripts/sniper_alerts.js');"
            "const snap = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));"
            "sniper.dispatchAlerts(snap.arbitrage, {"
            "  minProfitPLN: 100, minRoiPct: 25, requireHotSize: true, allowRisky: false, historyFile: process.argv[2]"
            "}, { dryRun: true, priceDiff: snap.priceDiff }).then(res => console.log(JSON.stringify(res)));"
        )
        r = subprocess.run(
            ["node", "-e", js, str(self.deals_scan2_file), str(hist)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        res = json.loads(r.stdout)
        self.assertGreaterEqual(res["sentCount"], 3)
        sent_keys = {s["key"] for s in res["sent"]}
        # Fake Vinted DH6927-111 MUST NOT pass Sniper Alerts!
        self.assertNotIn("DH6927-111|vinted_pl", sent_keys)
        # HalfPrice M2002RDA PRICE_ERROR MUST pass with 24h drop badge in Telegram & Discord
        hp_alert = next(s for s in res["sent"] if s["key"] == "M2002RDA|halfprice_pl")
        self.assertIn("Spadek 24h", hp_alert["telegramPreview"])
        self.assertIn("PRICE_ERROR", hp_alert["telegramPreview"])
        discord_fields = [f["name"] for f in hp_alert["discordPreview"]["embeds"][0]["fields"]]
        self.assertIn("🚨 Price-Drop / Restock", discord_fields)

    def test_11_e2e_daily_digest_on_scan2_all_4_formats_and_33_stores(self):
        pf_file = self.tmp / "portfolio_e2e.json"
        pf_file.write_text(json.dumps({
            "items": [{
                "id": "pf_e2e_1",
                "purchaseDate": "2026-12-10",
                "sku": "M2002RDA",
                "brand": "New Balance",
                "model": "2002R",
                "sizeEU": "43",
                "sourceStore": "HalfPrice.eu",
                "buyPricePLN": 260,
                "buyShippingPLN": 0,
                "status": "sold",
                "platform": "Vinted",
                "sellPricePLN": 650,
                "feePLN": 0,
                "sellShippingPLN": 8,
                "soldDate": "2026-12-15",
            }]
        }), encoding="utf-8")

        for fmt in ("json", "markdown", "telegram", "discord"):
            r = subprocess.run(
                [
                    "node", "scripts/daily_digest.js",
                    "--deals", str(self.deals_scan2_file),
                    "--prev", str(self.deals_scan1_file),
                    "--health", str(self.health_file),
                    "--portfolio", str(pf_file),
                    "--format", fmt,
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            if fmt == "json":
                d = json.loads(r.stdout)
                self.assertEqual(d["storeHealthReport"]["totalStores"], 43)
                self.assertEqual(d["storeHealthReport"]["green"], 41)
                self.assertEqual(d["storeHealthReport"]["red"], 1)
                self.assertEqual(d["storeHealthReport"]["yellow"], 1)
                self.assertGreaterEqual(d["priceDiffSummary"]["priceErrors"], 1)
                self.assertGreater(d["priceErrorAlerts"][0]["previousPeak24hPLN"], 0)
                self.assertGreaterEqual(d["priceDiffSummary"]["hotSizeRestocks"], 2)
                self.assertGreaterEqual(d["antiFakeBlockedCount"], 1)
                self.assertEqual(d["portfolioSummary"]["totalNetProfitPLN"], 382)
                # Ensure fake Vinted listing did not sneak into top10Deals or priceErrorAlerts
                self.assertFalse(any(x["source"] == "vinted_pl" for x in d["top10Deals"]))
                self.assertFalse(any(x["sourceName"] == "Vinted.pl" for x in d["priceErrorAlerts"]))
            elif fmt == "markdown":
                self.assertIn("43", r.stdout)
                self.assertIn("Błędy Cenowe", r.stdout)
                self.assertIn("Restocki rozmiarów HOT", r.stdout)
                self.assertIn("M2002RDA", r.stdout)
                self.assertIn("Sportano", r.stdout)
            elif fmt == "telegram":
                self.assertLessEqual(len(r.stdout), 4096)
                self.assertIn("RESTOCKI ROZMIARÓW HOT", r.stdout)
                self.assertIn("Sklepy (43)", r.stdout)
            elif fmt == "discord":
                emb = json.loads(r.stdout)["embeds"][0]
                self.assertIn("43 Sklepy", emb["footer"]["text"])
                for f in emb["fields"]:
                    self.assertLessEqual(len(f["value"]), 1024)

    def test_12_e2e_dashboard_v5_html_build_and_inline_js_syntax(self):
        out_dir = self.tmp / "dashboard_e2e"
        idx_path = render_dashboard(self.scan2, out_dir)
        self.assertTrue(idx_path.exists())
        self.assertTrue((out_dir / "data.json").exists())
        html = idx_path.read_text(encoding="utf-8")
        self.assertTrue("UNIFIED v8 · 43 SKLEPY" in html or "UNIFIED v6 · 33 SKLEPY" in html)
        self.assertIn("btnDiffOnly", html)
        self.assertIn("PRICE_ERROR", html)
        self.assertIn("restockedHotSizes", html)
        self.assertIn("M2002RDA", html)

        # Verify generated inline JS (including injected JSON data!) passes `node --check`
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_tmp = self.tmp / "rendered_inline.js"
        js_tmp.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_tmp)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Rendered dashboard JS syntax error: {chk.stderr}")

    def test_13_e2e_full_9_stage_chain_data_consistency(self):
        # Single consistency check verifying all 9 pipeline artifacts agree on SKU & counts
        data_json = json.loads((self.tmp / "deals_scan2.json").read_text(encoding="utf-8"))
        self.assertEqual(data_json["storesScanned"], 43)
        self.assertGreaterEqual(data_json["offersCount"], 41)
        self.assertGreaterEqual(data_json["arbitrageCount"], 5)
        self.assertGreaterEqual(data_json["resellStats"]["topGems"], 3)
        self.assertGreaterEqual(data_json["resellStats"]["benchmarkHits"], 5)
        self.assertGreaterEqual(data_json["resellStats"]["priceErrors"], 1)
        self.assertGreaterEqual(data_json["resellStats"]["hotSizeRestocks"], 2)

    def test_14_package_json_zero_deps_and_all_required_1_command_scripts(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg.get("dependencies", {}), {})
        self.assertEqual(pkg.get("devDependencies", {}), {})
        scripts = pkg.get("scripts") or {}
        for req in ("scan:all", "scan:health", "digest:daily", "alerts:dry-run", "test:all"):
            self.assertIn(req, scripts, f"Missing required npm script: {req}")

    def test_15_npm_scan_health_command_works_with_43_store_health_file(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "scan:health", "--", "--health", str(self.health_file), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        rep = json.loads(r.stdout)
        self.assertEqual(rep["configuredStores"], 43)
        self.assertEqual(rep["green"], 41)
        self.assertEqual(rep["yellow"], 1)
        self.assertEqual(rep["red"], 1)
        self.assertEqual(len(rep["storesNeedingAttention"]), 2)

    def test_16_npm_digest_daily_command_works_with_scan2_fixture(self):
        r = subprocess.run(
            [
                "npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "digest:daily", "--",
                "--deals", str(self.deals_scan2_file),
                "--health", str(self.health_file),
                "--format", "json",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        # Skip the `==> Generating...` header line before JSON
        json_start = r.stdout.index("{")
        rep = json.loads(r.stdout[json_start:])
        self.assertEqual(rep["storeHealthReport"]["totalStores"], 43)
        self.assertGreaterEqual(rep["priceDiffSummary"]["hotSizeRestocks"], 2)

    def test_17_npm_alerts_dry_run_command_works_with_scan2_fixture(self):
        r = subprocess.run(
            [
                "npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "alerts:dry-run", "--",
                "--input", str(self.deals_scan2_file),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        json_start = r.stdout.index("{")
        rep = json.loads(r.stdout[json_start:])
        self.assertTrue(rep["dryRun"])
        self.assertGreaterEqual(rep["matchedThresholds"], 3)

    def test_18_npm_lint_js_passes_all_21_scripts_and_configs(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "lint:js"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("43 stores, 150 benchmarks", r.stdout)

    def test_19_infer_return_origin_for_wave5_de_uk_pl_stores(self):
        self.assertEqual(infer_return_origin("eu_retail", "afew_eu", "https://en.afew-store.com/p/1"), "de_cz")
        self.assertEqual(infer_return_origin("eu_retail", "einhalb43_eu", "https://www.43einhalb.com/p/1"), "de_cz")
        self.assertEqual(infer_return_origin("eu_retail", "overkill_eu", "https://www.overkillshop.com/p/1"), "de_cz")
        self.assertEqual(infer_return_origin("eu_retail", "footpatrol_uk", "https://www.footpatrol.com/p/1"), "eu")
        self.assertEqual(infer_return_origin("pl_retail", "halfprice_pl", "https://www.halfprice.eu/p/1"), "pl")
        self.assertEqual(infer_return_origin("pl_retail", "intersport_pl", "https://www.intersport.pl/p/1"), "pl")

    def test_20_run_price_diff_bridge_empty_and_stateless(self):
        empty = run_price_diff([])
        self.assertEqual(empty["summary"]["totalEvents"], 0)

        prev_state = {
            "version": 1,
            "updatedMs": 1798100000000,
            "offers": {
                "bstn_eu|M2002RDA": {
                    "key": "bstn_eu|M2002RDA",
                    "sku": "M2002RDA",
                    "source": "bstn_eu",
                    "lastPricePLN": 600,
                    "lastTotalCostPLN": 600,
                    "lastSizesEU": [],
                    "hadDiscountBefore": False,
                    "priceHistory": [{"tsMs": 1798100000000, "pricePLN": 600, "totalCostPLN": 600}],
                }
            },
        }
        res = run_price_diff(
            [{
                "sku": "M2002RDA",
                "brand": "New Balance",
                "model": "2002R Protection Pack",
                "title": "New Balance 2002R Protection Pack M2002RDA",
                "source": "bstn_eu",
                "pricePLN": 310,
                "totalCostPLN": 310,
                "sizesEU": ["42.5", "43"],
            }],
            previous_state=prev_state,
            now_ms=1798107200000,
        )
        self.assertGreaterEqual(res["summary"]["priceErrors"], 1)
        self.assertGreaterEqual(res["summary"]["hotSizeRestocks"], 1)

    def test_21_sniper_alerts_cli_help_and_diff_flag(self):
        r_help = subprocess.run(["node", "scripts/sniper_alerts.js", "--help"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("--diff", r_help.stdout)
        self.assertIn("--dry-run", r_help.stdout)

        diff_file = self.tmp / "standalone_diff.json"
        diff_file.write_text(json.dumps(self.scan2["priceDiff"]), encoding="utf-8")
        empty_deals = self.tmp / "empty_deals.json"
        empty_deals.write_text("[]", encoding="utf-8")
        r_diff = subprocess.run(
            ["node", "scripts/sniper_alerts.js", "--input", str(empty_deals), "--diff", str(diff_file), "--dry-run"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(r_diff.stdout)
        self.assertGreater(parsed["checked"], 0)

    def test_22_daily_digest_cli_diff_flag_blocks_fake_diff_events(self):
        fake_diff = self.tmp / "fake_diff.json"
        fake_diff.write_text(json.dumps({
            "events": [
                {
                    "eventType": "PRICE_ERROR",
                    "priority": "P0_CRITICAL",
                    "sku": "DH6927-111",
                    "brand": "Jordan",
                    "model": "Jordan 4",
                    "source": "vinted_pl",
                    "sourceName": "Vinted.pl",
                    "currentPricePLN": 195,
                    "previousPeak24hPLN": 400,
                    "dropPln24h": 205,
                    "dropPct24h": 51.3,
                    "antiFakeBlocked": True,
                },
                {
                    "eventType": "HOT_SIZE_RESTOCK",
                    "priority": "P0_CRITICAL",
                    "sku": "M2002RDA",
                    "brand": "New Balance",
                    "model": "2002R",
                    "source": "halfprice_pl",
                    "sourceName": "HalfPrice.eu",
                    "totalCostPLN": 260,
                    "restockedHotSizes": ["43"],
                    "belowTargetBuy": True,
                },
            ]
        }), encoding="utf-8")
        r = subprocess.run(
            ["node", "scripts/daily_digest.js", "--deals", str(self.deals_scan2_file), "--diff", str(fake_diff), "--format", "json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        d = json.loads(r.stdout)
        self.assertEqual(len(d["priceErrorAlerts"]), 0)
        self.assertEqual(len(d["hotSizeRestocks"]), 1)
        self.assertEqual(d["hotSizeRestocks"][0]["sku"], "M2002RDA")

    def test_23_perelki_cli_help_and_graceful_missing_deals_dry_run(self):
        r_help = subprocess.run(["node", "scripts/perelki_cli.js", "--help"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("scan-all", r_help.stdout)
        self.assertIn("test-all", r_help.stdout)

        r_miss = subprocess.run(
            ["node", "scripts/perelki_cli.js", "alerts-dry-run", "--input", str(self.tmp / "does_not_exist.json")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(r_miss.stdout)
        self.assertTrue(parsed["dryRun"])
        self.assertEqual(parsed["checked"], 0)

    def test_24_config_stores_fx_and_shipping_integrity_for_all_33_stores(self):
        fx = self.cfg["fxRates"]
        self.assertIn("EUR", fx)
        self.assertIn("GBP", fx)
        for st in self.cfg["stores"]:
            self.assertIn(st["currency"], ("PLN", "EUR", "GBP"))
            self.assertGreaterEqual(float(st.get("shippingCost", 0)), 0.0)
            self.assertGreater(len(st.get("urls") or []), 0)
            self.assertGreaterEqual(int(st.get("rateLimitMs", 0)), 500)

    def test_25_adidas_fractional_sizes_with_eu_eur_fr_prefix_globally_fixed(self):
        self.assertEqual(normalize_size_to_eu("EU 38 2/3", brand="adidas"), "38 2/3")
        self.assertEqual(normalize_size_to_eu("EUR 42 2/3", brand="adidas"), "42 2/3")
        self.assertEqual(normalize_size_to_eu("FR 43 1/3", brand="adidas"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("UK 8.5", brand="Nike", gender="m"), "43")

    def test_26_sniper_alerts_instant_realert_on_hot_restock_and_price_error(self):
        hist_file = self.tmp / "restock_realert_hist.json"
        js = (
            "const sniper = require('./scripts/sniper_alerts.js');"
            "const store = new sniper.AlertHistoryStore(process.argv[1]);"
            "const t0 = 1798100000000;"
            "const base = { sku: 'DH6927-111', source: 'afew_eu', totalCostPLN: 730, netProfitPLN: 200 };"
            "store.markAlerted(base, { nowMs: t0, channels: ['telegram'] });"
            "const dBlocked = store.shouldAlert(base, { nowMs: t0 + 600000, cooldownMinutes: 360 });"
            "const dRestock = store.shouldAlert({ ...base, restockedHotSizes: ['43'] }, { nowMs: t0 + 600000, cooldownMinutes: 360 });"
            "const dErr = store.shouldAlert({ ...base, diffEventType: 'PRICE_ERROR', priceDrop24hPct: 48 }, { nowMs: t0 + 600000, cooldownMinutes: 360 });"
            "console.log(JSON.stringify({ dBlocked, dRestock, dErr }));"
        )
        r = subprocess.run(["node", "-e", js, str(hist_file)], cwd=str(ROOT), capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        self.assertFalse(out["dBlocked"]["allow"])
        self.assertTrue(out["dRestock"]["allow"])
        self.assertEqual(out["dRestock"]["reason"], "hot_size_restock")
        self.assertTrue(out["dErr"]["allow"])
        self.assertEqual(out["dErr"]["reason"], "price_error")

    def test_27_ci_workflow_validates_all_wave5_tests_scripts_and_43_stores(self):
        ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("test_price_diff_tracker.test.js", ci_text)
        self.assertIn("scripts/price_diff_tracker.js", ci_text)
        self.assertIn("scripts/perelki_cli.js", ci_text)
        self.assertIn("== 43", ci_text)
        self.assertIn("== 150", ci_text)

    def test_28_gitignore_protects_wave5_runtime_snapshots_and_digests(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in (".env", "data/price_snapshots.json", "data/multistore_deals_prev.json", "data/daily_digest.md", "build_master/"):
            self.assertIn(entry, gi)

    def test_29_all_43_adapters_instantiate_cleanly_via_build_adapters(self):
        adapters = build_adapters(self.cfg, only_enabled=True)
        self.assertEqual(len(adapters), 43)
        self.assertEqual(len({a.store_id for a in adapters}), 43)

    def test_30_wave5_new_files_contain_zero_hardcoded_secrets(self):
        secret_patterns = [
            re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b"),
            re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+"),
            re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        ]
        wave5_files = [
            "package.json",
            "scripts/perelki_cli.js",
            "scripts/price_diff_tracker.js",
            "scripts/sniper_alerts.js",
            "scripts/daily_digest.js",
            "scrapers/adapters/extra_stores.py",
            "scrapers/pricing_bridge.py",
            "scrapers/runner.py",
            "scanner/flip_dashboard.html",
        ]
        for rel in wave5_files:
            content = (ROOT / rel).read_text(encoding="utf-8")
            for rx in secret_patterns:
                self.assertIsNone(rx.search(content), f"Potential secret found in {rel}")


if __name__ == "__main__":
    unittest.main()

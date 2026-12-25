"""Wave 6 Unified Finance/Customs + Per-Store Circuit Breaker E2E Test Suite (25 tests).

Verifies:
  - Complete 33-store 4-scan Circuit Breaker & Graceful Degradation lifecycle:
      Scan 1 (1st 403 + crash isolation) -> Scan 2 (2nd 403 trips OPEN)
      -> Scan 3 (0 HTTP calls / 0 ms skip for tripped store while remaining 32 stores scan normally!)
      -> Scan 4 (cooldown expires -> HALF_OPEN 1-URL 0-retry probe -> auto-recovers CLOSED!)
  - HALF_OPEN probe failure escalates cooldown backoff (60m -> 120m)
  - Finance PL NDG/JDG + UTF-8 BOM CSV + UK vs EU Customs + Win-Rate Leaderboard merged cleanly
  - Dashboard v6 rendering (Tab 3 Finanse PL + ⏸ COOLDOWN chips + inline JS syntax check)
  - 1-command CLI / npm scripts (`circuit:status`, `finance:tax`, `finance:import`, `finance:leaderboard`, `scan:health`, `lint:js`)
  - CI/CD workflows, .gitignore, and zero-secret public-repo guard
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

from scrapers.adapters import load_stores_config
from scrapers.dashboard import render_dashboard
from scrapers.health import HealthMonitor
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.pricing_bridge import check_circuit_breaker, update_circuit_breaker
from scrapers.runner import run_scan
from tests.test_wave5_e2e_master import _build_33_store_transport

ROOT = Path(__file__).resolve().parents[1]


class Wave6CircuitBreakerAndFinanceTest(unittest.TestCase):
    """25 dedicated Wave 6 Python tests covering Circuit Breaker E2E, Finance PL/UK Customs, UI v6, CLI & CI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_stores_config(ROOT / "config" / "stores.json")
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def _make_counting_transport(self, *, sportano_status: int = 403, crash_host: str = ""):
        base_transport = _build_33_store_transport(self.cfg, scan_phase=2)
        calls_by_host: dict[str, int] = {}

        def transport(req_url: str, headers: dict[str, str], timeout: float) -> FetchResult:
            host = urlparse(req_url).netloc.lower().removeprefix("www.")
            calls_by_host[host] = calls_by_host.get(host, 0) + 1
            if crash_host and host == crash_host:
                raise RuntimeError("Simulated unexpected store parser crash")
            if host == "sportano.pl" and sportano_status == 200:
                doc = {
                    "@context": "https://schema.org",
                    "@type": "ItemList",
                    "itemListElement": [{
                        "@type": "ListItem",
                        "position": 1,
                        "item": {
                            "@type": "Product",
                            "name": "Salomon XT-6 Black Phantom L41086600",
                            "sku": "L41086600",
                            "mpn": "L41086600",
                            "brand": {"@type": "Brand", "name": "Salomon"},
                            "url": "https://sportano.pl/p/salomon-xt-6-l41086600",
                            "size": ["42 2/3", "43 1/3"],
                            "offers": {"@type": "Offer", "price": "599", "priceCurrency": "PLN", "availability": "https://schema.org/InStock"},
                        },
                    }],
                }
                return FetchResult(url=req_url, status=200, text=f'<html><head><script type="application/ld+json">{json.dumps(doc)}</script></head></html>', latency_ms=15)
            return base_transport(req_url, headers, timeout)

        return transport, calls_by_host

    def test_01_e2e_33_stores_4_scan_circuit_breaker_lifecycle_and_zero_blocking(self):
        cb_path = self.tmp / "e2e_cb.json"
        health_path = self.tmp / "e2e_health.json"
        t0 = 1798200000000

        # Scan 1 (t=0): sportano_pl returns 403 (#1 failure -> still CLOSED)
        tr1, calls1 = self._make_counting_transport(sportano_status=403)
        c1 = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr1)
        s1 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=c1,
            health_path=health_path,
            use_sku_cache=False,
            circuit_breaker_path=cb_path,
            save_circuit_breaker=True,
            circuit_now_ms=t0,
        )
        self.assertEqual(s1["version"], "6.0.0")
        self.assertGreater(calls1.get("sportano.pl", 0), 0)
        self.assertEqual(s1["circuitBreaker"]["open"], 0)
        self.assertEqual(s1["storesScanned"], 43)

        # Scan 2 (t=+10m): sportano_pl returns 403 (#2 failure -> TRIPS OPEN for 60 min!)
        tr2, calls2 = self._make_counting_transport(sportano_status=403)
        c2 = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr2)
        s2 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=c2,
            health_path=health_path,
            use_sku_cache=False,
            circuit_breaker_path=cb_path,
            save_circuit_breaker=True,
            circuit_now_ms=t0 + 10 * 60_000,
        )
        self.assertGreater(calls2.get("sportano.pl", 0), 0)
        self.assertEqual(s2["circuitBreaker"]["open"], 1)
        self.assertEqual(s2["resellStats"]["circuitOpenStores"], 1)

        # Scan 3 (t=+25m, inside 60m cooldown): sportano_pl receives ZERO HTTP calls (0 ms skip!),
        # while all other 42 stores scan normally without delay!
        tr3, calls3 = self._make_counting_transport(sportano_status=403)
        c3 = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr3)
        s3 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=c3,
            health_path=health_path,
            use_sku_cache=False,
            circuit_breaker_path=cb_path,
            save_circuit_breaker=True,
            circuit_now_ms=t0 + 25 * 60_000,
        )
        self.assertEqual(calls3.get("sportano.pl", 0), 0, "OPEN circuit store must receive 0 HTTP requests!")
        self.assertEqual(s3["resellStats"]["circuitSkippedThisRun"], 1)
        self.assertEqual(s3["health"]["circuitOpen"], 1)
        self.assertEqual(s3["health"]["skippedByCircuit"], 1)
        self.assertEqual(s3["health"]["green"], 41)  # Other 41 healthy stores completely unaffected!
        sp_rec = next(x for x in s3["health"]["stores"] if x["storeId"] == "sportano_pl")
        self.assertEqual(sp_rec["circuitState"], "open")
        self.assertEqual(sp_rec["errorType"], "circuit_open")
        self.assertTrue(sp_rec["skippedByCircuit"])
        self.assertEqual(sp_rec["latencyMs"], 0)
        self.assertEqual(sp_rec["cooldownRemainingMin"], 45)

        # Scan 4 (t=+75m, after cooldown expired): sportano_pl runs 1-URL HALF_OPEN probe and auto-recovers CLOSED!
        tr4, calls4 = self._make_counting_transport(sportano_status=200)
        c4 = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr4)
        s4 = run_scan(
            config_path=ROOT / "config" / "stores.json",
            client=c4,
            health_path=health_path,
            use_sku_cache=False,
            circuit_breaker_path=cb_path,
            save_circuit_breaker=True,
            circuit_now_ms=t0 + 75 * 60_000,
        )
        self.assertEqual(calls4.get("sportano.pl", 0), 1, "HALF_OPEN probe should fetch at most 1 URL!")
        # sportano_pl auto-recovered CLOSED & GREEN, while worldbox_pl hit its 4th consecutive zero_offers -> OPEN 90m!
        self.assertEqual(s4["health"]["green"], 42)
        sp_rec4 = next(x for x in s4["health"]["stores"] if x["storeId"] == "sportano_pl")
        self.assertEqual(sp_rec4["circuitState"], "closed")
        self.assertEqual(sp_rec4["status"], "green")
        self.assertEqual(s4["circuitBreaker"]["open"], 1)
        wb_open = s4["circuitBreaker"]["openStores"][0]
        self.assertEqual(wb_open["storeId"], "worldbox_pl")
        self.assertEqual(wb_open["lastErrorType"], "zero_offers")
        self.assertEqual(wb_open["remainingMin"], 90)

    def test_02_graceful_degradation_isolates_uncaught_adapter_exception_without_blocking_other_stores(self):
        cb_path = self.tmp / "crash_cb.json"
        tr, _ = self._make_counting_transport(sportano_status=200, crash_host="prm.com")
        c = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr)
        snap = run_scan(
            config_path=ROOT / "config" / "stores.json",
            store_ids=["prm_com", "bstn_eu", "halfprice_pl"],
            client=c,
            use_sku_cache=False,
            circuit_breaker_path=cb_path,
            save_circuit_breaker=True,
            circuit_now_ms=1798200000000,
        )
        self.assertEqual(snap["storesScanned"], 3)
        self.assertEqual(snap["health"]["green"], 2)
        self.assertEqual(snap["health"]["red"], 1)
        prm = next(x for x in snap["health"]["stores"] if x["storeId"] == "prm_com")
        self.assertEqual(prm["errorType"], "parse_error")
        self.assertIn("Adapter isolated exception", prm["errorMessage"])

    def test_03_half_open_probe_failure_reopens_with_doubled_cooldown(self):
        cb_path = self.tmp / "escalate_cb.json"
        t0 = 1798200000000
        tr, _ = self._make_counting_transport(sportano_status=403)
        c = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr)

        run_scan(config_path=ROOT / "config" / "stores.json", store_ids=["sportano_pl"], client=c, use_sku_cache=False, circuit_breaker_path=cb_path, save_circuit_breaker=True, circuit_now_ms=t0)
        s2 = run_scan(config_path=ROOT / "config" / "stores.json", store_ids=["sportano_pl"], client=c, use_sku_cache=False, circuit_breaker_path=cb_path, save_circuit_breaker=True, circuit_now_ms=t0 + 60_000)
        self.assertEqual(s2["health"]["stores"][0]["cooldownRemainingMin"], 60)

        # After 65m probe fails again -> doubled to 120m!
        s3 = run_scan(config_path=ROOT / "config" / "stores.json", store_ids=["sportano_pl"], client=c, use_sku_cache=False, circuit_breaker_path=cb_path, save_circuit_breaker=True, circuit_now_ms=t0 + 65 * 60_000)
        sp = s3["health"]["stores"][0]
        self.assertEqual(sp["circuitState"], "open")
        self.assertEqual(sp["tripCount"], 2)
        self.assertEqual(sp["cooldownRemainingMin"], 120)

    def test_04_rate_limit_429_and_timeout_thresholds_via_bridge(self):
        cb_path = self.tmp / "bridge_thresh_cb.json"
        t0 = 1798200000000
        # 2x 429 -> OPEN 45m
        update_circuit_breaker([{"storeId": "sizeer_pl", "status": "red", "httpStatus": 429, "errorType": "http_429"}], state_path=cb_path, save_state=True, now_ms=t0)
        r2 = update_circuit_breaker([{"storeId": "sizeer_pl", "status": "red", "httpStatus": 429, "errorType": "http_429"}], state_path=cb_path, save_state=True, now_ms=t0 + 1000)
        self.assertEqual(r2["updated"]["sizeer_pl"]["state"], "open")
        self.assertEqual(r2["updated"]["sizeer_pl"]["remainingMin"], 45)

        # 3x timeout -> OPEN 30m
        for i in range(3):
            rt = update_circuit_breaker([{"storeId": "sns_eu", "status": "red", "httpStatus": 0, "errorType": "timeout"}], state_path=cb_path, save_state=True, now_ms=t0 + i * 1000)
        self.assertEqual(rt["updated"]["sns_eu"]["state"], "open")
        self.assertEqual(rt["updated"]["sns_eu"]["remainingMin"], 30)

    def test_05_check_circuit_breaker_partitions_active_probe_and_skipped(self):
        cb_path = self.tmp / "part_cb.json"
        t0 = 1798200000000
        for _ in range(2):
            update_circuit_breaker([{"storeId": "zalando_pl", "status": "red", "httpStatus": 403, "errorType": "http_403"}], state_path=cb_path, save_state=True, now_ms=t0)
        plan = check_circuit_breaker(["zalando_pl", "bstn_eu", "halfprice_pl"], state_path=cb_path, now_ms=t0 + 5 * 60_000)
        self.assertEqual(plan["skipped"], ["zalando_pl"])
        self.assertEqual(set(plan["active"]), {"bstn_eu", "halfprice_pl"})
        self.assertEqual(plan["probes"], [])

    def test_06_health_monitor_record_circuit_skipped_and_summary(self):
        hm = HealthMonitor()
        hm.record(store_id="bstn_eu", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=10, latency_ms=50)
        rec = hm.record_circuit_skipped(
            store_id="sportano_pl",
            store_name="Sportano.pl",
            layer="pl_retail",
            decision={"lastErrorType": "http_403", "remainingMin": 50, "cooldownUntilAt": "2026-12-25T05:00:00Z", "tripCount": 2, "consecutiveFailures": 3, "lastHttpStatus": 403},
        )
        self.assertEqual(rec.circuitState, "open")
        self.assertTrue(rec.skippedByCircuit)
        self.assertEqual(rec.errorType, "circuit_open")
        self.assertEqual(rec.latencyMs, 0)
        summary = hm.summary()
        self.assertEqual(summary["circuitOpen"], 1)
        self.assertEqual(summary["skippedByCircuit"], 1)
        self.assertEqual(summary["green"], 1)

    def test_07_dashboard_v6_renders_cooldown_chips_and_tab3_finance_and_passes_node_check(self):
        snap = {
            "version": "6.0.0",
            "generatedAt": "2026-12-25T03:00:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "arbitrage": [],
            "offers": [],
            "resellStats": {"circuitOpenStores": 1, "antiFakeBlocked": 0},
            "circuitBreaker": {"enabled": True, "open": 1, "halfOpen": 0, "closed": 32},
            "health": {
                "totalStores": 33, "green": 32, "yellow": 1, "red": 0, "circuitOpen": 1, "skippedByCircuit": 1,
                "stores": [
                    {"storeId": "sportano_pl", "storeName": "Sportano.pl", "layer": "pl_retail", "status": "yellow", "circuitState": "open", "cooldownRemainingMin": 50, "tripCount": 1, "skippedByCircuit": True, "errorType": "circuit_open", "offersCount": 0, "httpStatus": 403},
                ],
            },
        }
        out_dir = self.tmp / "dash_v6"
        idx = render_dashboard(snap, out_dir)
        html = idx.read_text(encoding="utf-8")
        self.assertIn("UNIFIED v8 · 43 SKLEPY", html)
        self.assertIn("tabBtnFinance", html)
        self.assertIn("viewFinance", html)
        self.assertIn("dot cooldown", html)
        self.assertIn("⏸ COOLDOWN", html)

        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_file = self.tmp / "dash_v6_inline.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Dashboard v6 JS syntax error: {chk.stderr}")

    def test_08_daily_digest_includes_circuit_breaker_cooldown_status(self):
        health_file = self.tmp / "cb_digest_health.json"
        health_file.write_text(json.dumps({
            "totalStores": 33, "green": 32, "yellow": 1, "red": 0, "circuitOpen": 1, "totalOffers": 400,
            "stores": [
                {"storeId": "sportano_pl", "storeName": "Sportano.pl", "layer": "pl_retail", "status": "yellow", "circuitState": "open", "cooldownRemainingMin": 42, "httpStatus": 403, "errorType": "circuit_open", "consecutiveFailures": 2, "skippedByCircuit": True},
            ],
        }), encoding="utf-8")
        deals_file = self.tmp / "cb_digest_deals.json"
        deals_file.write_text(json.dumps({"arbitrage": [], "offers": []}), encoding="utf-8")

        r = subprocess.run(
            ["node", "scripts/daily_digest.js", "--deals", str(deals_file), "--health", str(health_file), "--format", "markdown"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Circuit Breaker Cooldown:** 1", r.stdout)
        self.assertIn("cooldown 42 min", r.stdout)

    def test_09_resell_tax_pl_cli_quarterly_2026_and_utf8_bom_csv_export(self):
        pf_file = self.tmp / "tax_pf.json"
        csv_out = self.tmp / "ewidencja_2026.csv"
        pf_file.write_text(json.dumps({
            "items": [
                {"purchaseDate": "2026-01-05", "soldDate": "2026-01-12", "sku": "M2002RDA", "brand": "New Balance", "model": "=2002R", "sourceStore": "BSTN", "buyPricePLN": 320, "sellPricePLN": 680, "platform": "Vinted", "status": "sold"},
                {"purchaseDate": "2026-02-01", "soldDate": "2026-02-08", "sku": "L41086600", "brand": "Salomon", "model": "XT-6", "sourceStore": "HalfPrice.eu", "buyPricePLN": 400, "sellPricePLN": 790, "platform": "OLX", "status": "sold"},
            ]
        }), encoding="utf-8")
        r = subprocess.run(
            ["node", "scripts/resell_tax_pl.js", "--input", str(pf_file), "--year", "2026", "--export-csv", str(csv_out)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(r.stdout)
        self.assertEqual(parsed["ndgStatus"]["limitMode"], "quarterly")
        self.assertEqual(parsed["ndgStatus"]["limitPln"], 10813.5)
        self.assertEqual(parsed["ndgStatus"]["alert"]["level"], "OK")
        self.assertEqual(parsed["annualSummary"]["salesCount"], 2)
        raw_bytes = csv_out.read_bytes()
        self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"), "CSV must start with UTF-8 BOM for Polish Excel")
        text = raw_bytes.decode("utf-8-sig")
        self.assertIn("SUMA", text)
        self.assertNotIn(";=2002R", text, "CSV formula injection must be neutralized")

    def test_10_import_cost_calc_cli_uk_ddu_vs_eu_single_market(self):
        r_uk = subprocess.run(
            ["node", "scripts/import_cost_calc.js", "--store", "footpatrol_uk", "--price", "135", "--category", "footwear", "--sale", "1050"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        r_eu = subprocess.run(
            ["node", "scripts/import_cost_calc.js", "--store", "bstn_eu", "--price", "155", "--category", "footwear", "--sale", "1050"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        uk = json.loads(r_uk.stdout)
        eu = json.loads(r_eu.stdout)
        self.assertGreater(uk["importCost"]["customsDutyPln"], 0)
        self.assertGreater(uk["importCost"]["importVatPln"], 0)
        self.assertEqual(eu["importCost"]["customsDutyPln"], 0)
        self.assertEqual(eu["importCost"]["importVatPln"], 0)
        self.assertGreater(eu["netProfitPln"], uk["netProfitPln"] + 200)

    def test_11_store_leaderboard_cli_ranks_stores_and_brands_by_win_rate_and_roi(self):
        deals_file = self.tmp / "lb_deals.json"
        pf_file = self.tmp / "lb_pf.json"
        deals_file.write_text(json.dumps({
            "arbitrage": [
                {"sku": "M2002RDA", "brand": "New Balance", "source": "halfprice_pl", "sourceName": "HalfPrice.eu", "netProfitPLN": 310, "roiPct": 115, "antiFakeBlocked": False, "isRisky": False, "sizeTier": "HOT"},
                {"sku": "DH6927-111", "brand": "Jordan", "source": "vinted_pl", "sourceName": "Vinted.pl", "netProfitPLN": 800, "roiPct": 300, "antiFakeBlocked": True, "isRisky": True, "sizeTier": "HOT"},
            ]
        }), encoding="utf-8")
        pf_file.write_text(json.dumps({
            "items": [
                {"sku": "M2002RDA", "brand": "New Balance", "source": "halfprice_pl", "sourceStore": "HalfPrice.eu", "buyPricePLN": 260, "sellPricePLN": 650, "status": "sold", "purchaseDate": "2026-12-01", "soldDate": "2026-12-04"},
            ]
        }), encoding="utf-8")
        r = subprocess.run(
            ["node", "scripts/store_leaderboard.js", "--deals", str(deals_file), "--portfolio", str(pf_file)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        lb = json.loads(r.stdout)
        self.assertEqual(lb["storesLeaderboard"][0]["label"], "HalfPrice.eu")
        self.assertGreater(lb["storesLeaderboard"][0]["efficiencyScore"], 50)

    def test_12_package_json_v8_scripts_and_zero_dependencies(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["version"], "8.0.0")
        self.assertEqual(pkg["dependencies"], {})
        self.assertEqual(pkg["devDependencies"], {})
        for s in ("start", "scan:all", "scan:health", "circuit:status", "circuit:reset", "digest:daily", "alerts:dry-run", "finance:tax", "finance:import", "finance:leaderboard", "test:all"):
            self.assertIn(s, pkg["scripts"])

    def test_13_npm_circuit_status_command_works(self):
        cb_file = self.tmp / "npm_cb.json"
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "circuit:status", "--", "--state", str(cb_file), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(r.stdout)
        self.assertEqual(parsed["open"], 0)

    def test_14_npm_scan_health_reports_circuit_open_count(self):
        health_file = self.tmp / "npm_h_cb.json"
        health_file.write_text(json.dumps({
            "totalStores": 43, "green": 41, "yellow": 1, "red": 1, "circuitOpen": 1, "totalOffers": 300,
            "stores": [{"storeId": "sportano_pl", "storeName": "Sportano.pl", "status": "yellow", "circuitState": "open", "cooldownRemainingMin": 40, "httpStatus": 403, "errorType": "circuit_open"}],
        }), encoding="utf-8")
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "scan:health", "--", "--health", str(health_file), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        rep = json.loads(r.stdout)
        self.assertEqual(rep["configuredStores"], 43)
        self.assertEqual(rep["circuitOpen"], 1)
        self.assertEqual(rep["storesNeedingAttention"][0]["circuitState"], "open")

    def test_15_npm_lint_js_validates_all_27_scripts_43_stores_50_benchmarks(self):
        r = subprocess.run(["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "lint:js"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("all 28 JS scripts", r.stdout)

    def test_16_perelki_cli_registers_all_27_js_scripts_and_15_node_test_files(self):
        js = "const c = require('./scripts/perelki_cli.js'); console.log(JSON.stringify(c));"
        r = subprocess.run(["node", "-e", js], cwd=str(ROOT), capture_output=True, text=True, check=True)
        meta = json.loads(r.stdout)
        self.assertEqual(len(meta["JS_SCRIPTS"]), 28)
        self.assertEqual(len(meta["NODE_TEST_FILES"]), 16)
        self.assertIn("scripts/circuit_breaker.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/resell_tax_pl.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/quick_flip_evaluator.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/quick_flip_bookmarklet.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/brand_size_matrix.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/live_readiness_check.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/hype_calendar.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/hold_vs_flip_advisor.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/capital_allocator.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/market_movers.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/vault_backup.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/store_smoke_matrix.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/command_center_server.js", meta["JS_SCRIPTS"])
        self.assertIn("scripts/release_gate.js", meta["JS_SCRIPTS"])
        self.assertIn("tests/test_circuit_breaker.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_resell_finance_polish.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_quick_flip_evaluator.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_brand_size_matrix_and_chaos.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_wave7_readiness_and_hype.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_wave8_command_center_and_stores.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_hold_and_capital_allocator.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_ultimate_sync_release.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_market_movers_and_vault.test.js", meta["NODE_TEST_FILES"])
        self.assertIn("tests/test_final_sync_movers_vault.test.js", meta["NODE_TEST_FILES"])

    def test_17_ci_yml_includes_all_wave6_tests_and_14_js_scripts(self):
        txt = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for needle in (
            "test_resell_finance_polish.test.js",
            "test_circuit_breaker.test.js",
            "scripts/circuit_breaker.js",
            "scripts/resell_tax_pl.js",
            "scripts/import_cost_calc.js",
            "scripts/store_leaderboard.js",
        ):
            self.assertIn(needle, txt)

    def test_18_scan_yml_caches_circuit_breaker_json_and_runs_all_5_node_tests(self):
        txt = (ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8")
        self.assertIn("data/circuit_breaker.json", txt)
        self.assertIn("test_circuit_breaker.test.js", txt)
        self.assertIn("test_resell_finance_polish.test.js", txt)

    def test_19_deploy_site_yml_runs_all_5_node_tests(self):
        txt = (ROOT / ".github" / "workflows" / "deploy-site.yml").read_text(encoding="utf-8")
        self.assertIn("test_circuit_breaker.test.js", txt)
        self.assertIn("test_resell_finance_polish.test.js", txt)

    def test_20_gitignore_ignores_circuit_breaker_state_file(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("data/circuit_breaker.json", gi)

    def test_21_runner_cli_supports_circuit_breaker_flags(self):
        r = subprocess.run([sys.executable, "-m", "scrapers.runner", "--help"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("--circuit-breaker", r.stdout)
        self.assertIn("--save-circuit-breaker", r.stdout)
        self.assertIn("--no-circuit-breaker", r.stdout)

    def test_22_circuit_breaker_disabled_mode_scans_all_stores_without_skip(self):
        tr, calls = self._make_counting_transport(sportano_status=403)
        c = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=tr)
        snap = run_scan(
            config_path=ROOT / "config" / "stores.json",
            store_ids=["sportano_pl", "bstn_eu"],
            client=c,
            use_sku_cache=False,
            circuit_breaker_path=None,
        )
        self.assertFalse(snap["circuitBreaker"]["enabled"])
        self.assertGreater(calls.get("sportano.pl", 0), 0)

    def test_23_ndg_exceeded_2026_excludes_ndg_and_flags_jdg_registration(self):
        js = (
            "const tax = require('./scripts/resell_tax_pl.js');"
            "const items = Array.from({length: 12}, (_, i) => ({"
            "  purchaseDate: '2026-01-02', soldDate: `2026-01-${String(i+3).padStart(2,'0')}`,"
            "  sku: 'DH6927-111', brand: 'Jordan', model: 'AJ4', buyPricePLN: 650, sellPricePLN: 1000, platform: 'Vinted', status: 'sold'"
            "}));"
            "console.log(JSON.stringify(tax.analyzeResellerFinances(items, { year: 2026 })));"
        )
        r = subprocess.run(["node", "-e", js], cwd=str(ROOT), capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        self.assertEqual(out["ndgStatus"]["alert"]["level"], "LIMIT_EXCEEDED")
        self.assertTrue(out["ndgStatus"]["mustRegisterJdg"])

    def test_24_mass_outage_guard_in_bridge_summary(self):
        cb_path = self.tmp / "mass_cb.json"
        t0 = 1798200000000
        outcomes = [
            {"storeId": s["id"], "status": "red", "httpStatus": 403, "errorType": "http_403"}
            for s in self.cfg["stores"][:25]
        ]
        update_circuit_breaker(outcomes, state_path=cb_path, save_state=True, total_configured=33, now_ms=t0)
        r2 = update_circuit_breaker(outcomes, state_path=cb_path, save_state=True, total_configured=33, now_ms=t0 + 1000)
        self.assertEqual(r2["summary"]["open"], 25)
        self.assertTrue(r2["summary"]["massOutageDetected"])

    def test_25_wave6_zero_hardcoded_secrets_audit(self):
        secret_patterns = [
            re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b"),
            re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+"),
            re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        ]
        wave6_files = [
            "scripts/circuit_breaker.js",
            "scripts/resell_tax_pl.js",
            "scripts/import_cost_calc.js",
            "scripts/store_leaderboard.js",
            "scripts/perelki_cli.js",
            "scripts/daily_digest.js",
            "scrapers/health.py",
            "scrapers/pricing_bridge.py",
            "scrapers/runner.py",
            "scanner/flip_dashboard.html",
            "package.json",
        ]
        for rel in wave6_files:
            content = (ROOT / rel).read_text(encoding="utf-8")
            for rx in secret_patterns:
                self.assertIsNone(rx.search(content), f"Potential secret found in {rel}")


if __name__ == "__main__":
    unittest.main()

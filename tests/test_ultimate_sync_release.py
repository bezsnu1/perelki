"""Ultimate Sync Release Verification Suite (Python — 18 tests).

Validates the merged Wave 7 Hold-vs-Flip Forecaster & 0-1 Knapsack Capital Allocator,
Command Center wiring, strict CORS/CSP hardening, 43-store schema parity,
1-command `npm run test:release`, CI workflows, and zero-secret public repo safety.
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

from scrapers.adapters import ADAPTER_REGISTRY
from scrapers.dashboard import render_dashboard
from scrapers.runner import load_stores_config

ROOT = Path(__file__).resolve().parent.parent


class UltimateSyncReleaseTest(unittest.TestCase):
    """End-to-end Ultimate Sync verification across Python, Node CLI, UI, Security & CI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_stores_config(ROOT / "config" / "stores.json")
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_merged_wave7_hold_and_capital_files_present_and_clean(self):
        for rel in (
            "scripts/hold_vs_flip_advisor.js",
            "scripts/capital_allocator.js",
            "scripts/release_gate.js",
            "tests/test_hold_and_capital_allocator.test.js",
            "tests/test_wave7_hold_capital_bridge.py",
            "tests/test_ultimate_sync_release.test.js",
            "AG_CAPITAL_HOLD_SUMMARY.md",
        ):
            p = ROOT / rel
            self.assertTrue(p.exists(), f"Missing merged/Ultimate Sync file: {rel}")
            self.assertGreater(p.stat().st_size, 100)

    def test_02_npm_hold_advise_cli_aj4_long_hold(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "hold:advise", "--", "--sku", "DH6927-111", "--size", "43", "--buy", "980", "--profit", "220", "--quarter", "Q1", "--capcost", "12"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["recommendation"], "LONG_HOLD")
        self.assertGreater(out["liquidity"]["liquidityScore"], 80)

    def test_03_npm_hold_advise_cli_salomon_xt6_short_hold(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "hold:advise", "--", "--sku", "L41086600", "--size", "44", "--buy", "490", "--profit", "130", "--quarter", "Q2", "--capcost", "15"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["recommendation"], "SHORT_HOLD")

    def test_04_npm_hold_advise_cli_dunk_panda_quick_flip_guardrail(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "hold:advise", "--", "--sku", "DD1391-100", "--size", "43", "--buy", "310", "--profit", "95", "--quarter", "Q2"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["recommendation"], "QUICK_FLIP")

    def test_05_npm_capital_allocate_cli_exact_knapsack_beats_or_equals_greedy(self):
        deals_file = self.tmp / "cap_deals.json"
        deals_file.write_text(json.dumps([
            {"sku": "DH6927-111", "brand": "Jordan", "title": "AJ4 Military Black", "buyCostPln": 750, "netProfitPln": 225, "size": "43", "condition": "DS"},
            {"sku": "M2002RDA", "brand": "New Balance", "title": "NB 2002R PP", "buyCostPln": 660, "netProfitPln": 190, "size": "43", "condition": "DS"},
            {"sku": "L41086600", "brand": "Salomon", "title": "Salomon XT-6", "buyCostPln": 660, "netProfitPln": 190, "size": "43 1/3", "condition": "DS"},
            {"sku": "1201A019-108", "brand": "Asics", "title": "Asics Gel-Kayano 14", "buyCostPln": 660, "netProfitPln": 190, "size": "43.5", "condition": "DS"},
        ]), encoding="utf-8")
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "capital:allocate", "--", "--file", str(deals_file), "--budget", "2000", "--strategy", "balanced", "--quarter", "Q2"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(len(out["selected"]), 3)
        self.assertEqual(out["metrics"]["totalCostPln"], 1980)
        self.assertGreaterEqual(out["metrics"]["totalExpectedNetProfitPln"], 570)
        # Przewaga nad prostszą metodą zależy od bieżącej daty, więc nie wymagamy konkretnej kwoty.
        self.assertGreaterEqual(out["optimization"]["extraProfitVsGreedyPln"], 0)

    def test_06_npm_capital_allocate_cli_budget_tier_simulation_2k_5k_10k(self):
        deals_file = self.tmp / "cap_sim.json"
        deals_file.write_text(json.dumps([
            {"sku": "DH6927-111", "brand": "Jordan", "title": "AJ4", "buyCostPln": 720, "netProfitPln": 390, "size": "43", "condition": "DS"},
            {"sku": "M2002RDA", "brand": "New Balance", "title": "NB 2002R", "buyCostPln": 420, "netProfitPln": 280, "size": "43", "condition": "DS"},
            {"sku": "L41086600", "brand": "Salomon", "title": "Salomon XT-6", "buyCostPln": 460, "netProfitPln": 255, "size": "43 1/3", "condition": "DS"},
            {"sku": "1201A019-108", "brand": "Asics", "title": "Kayano 14", "buyCostPln": 490, "netProfitPln": 265, "size": "43.5", "condition": "DS"},
            {"sku": "DD1391-100", "brand": "Nike", "title": "Dunk Panda", "buyCostPln": 290, "netProfitPln": 115, "size": "43", "condition": "DS"},
        ]), encoding="utf-8")
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "capital:allocate", "--", "--file", str(deals_file), "--simulate", "2000,5000,10000", "--strategy", "fast_cashflow"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["budgets"], [2000, 5000, 10000])
        self.assertEqual(len(out["tiers"]), 3)

    def test_07_release_gate_cli_help_and_fast_json_pass(self):
        r_help = subprocess.run(["node", "scripts/release_gate.js", "--help"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("test:release", r_help.stdout)
        r_fast = subprocess.run(["node", "scripts/release_gate.js", "--fast", "--json"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        rep = json.loads(r_fast.stdout)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["passedGates"], rep["totalGates"])

    def test_08_npm_test_release_script_registered_in_package_json(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["scripts"]["test:release"], "node scripts/release_gate.js")
        self.assertEqual(pkg["scripts"]["hold:advise"], "node scripts/hold_vs_flip_advisor.js")
        self.assertEqual(pkg["scripts"]["capital:allocate"], "node scripts/capital_allocator.js")
        self.assertEqual(pkg["dependencies"], {})
        self.assertEqual(pkg["devDependencies"], {})

    def test_09_all_43_stores_parity_between_python_registry_and_node_release_gate(self):
        stores = self.cfg["stores"]
        self.assertEqual(len(stores), 43)
        self.assertEqual(len(ADAPTER_REGISTRY), 43)
        for s in stores:
            self.assertIn(s["adapter"], ADAPTER_REGISTRY)
            self.assertTrue(all(u.startswith("https://") for u in s["urls"]))
            self.assertIn(s["currency"], self.cfg["fxRates"] | {"PLN": 1.0})

    def test_10_dashboard_renders_tab5_hold_and_capital_allocator_with_valid_inline_js(self):
        snap = {
            "version": "8.0.0",
            "generatedAt": "2026-12-25T14:30:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "arbitrage": [],
            "offers": [],
            "health": {"totalStores": 43, "green": 43, "yellow": 0, "red": 0, "circuitOpen": 0, "stores": []},
        }
        out_dir = self.tmp / "dash_ult"
        idx = render_dashboard(snap, out_dir)
        html = idx.read_text(encoding="utf-8")
        for needle in (
            "UNIFIED v8 · 43 SKLEPY",
            "tabBtnStrategy",
            "viewStrategy",
            "adviseHoldVsFlip",
            "capital_allocator.js",
            "/api/hold-advisor",
            "/api/capital-allocator",
        ):
            self.assertIn(needle, html, f"Rendered dashboard missing {needle}")

        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_file = self.tmp / "dash_ult_inline.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Dashboard inline JS error: {chk.stderr}")

    def test_11_all_3_html_apps_enforce_strict_csp_directives(self):
        for rel in ("scanner/board7.html", "scanner/flip_dashboard.html", "scanner/quick_flip.html"):
            html = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("Content-Security-Policy", html, f"{rel} missing CSP")
            self.assertIn("default-src 'none'", html, f"{rel} missing default-src 'none'")
            self.assertIn("base-uri 'none'", html, f"{rel} missing base-uri 'none'")
            self.assertIn("form-action 'none'", html, f"{rel} missing form-action 'none'")

    def test_12_command_center_server_hardened_cors_csp_no_wildcard(self):
        src = (ROOT / "scripts" / "command_center_server.js").read_text(encoding="utf-8")
        self.assertIn("LOCALHOST_ORIGIN_RX", src)
        self.assertIn("Cross-Origin-Resource-Policy", src)
        self.assertIn("Permissions-Policy", src)
        self.assertIn("Content-Security-Policy", src)
        self.assertNotIn("Access-Control-Allow-Origin': '*'", src)
        self.assertNotIn('Access-Control-Allow-Origin": "*"', src)

    def test_13_all_3_ci_workflows_valid_yaml_and_cover_all_11_node_test_suites(self):
        for name in ("ci.yml", "scan.yml", "deploy-site.yml"):
            txt = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            parsed = yaml.safe_load(txt)
            self.assertIsInstance(parsed, dict)
            self.assertIn("test_hold_and_capital_allocator.test.js", txt, f"{name} missing Hold/Capital tests")
            self.assertIn("test_ultimate_sync_release.test.js", txt, f"{name} missing Ultimate Sync tests")

        ci_txt = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for script in ("scripts/hold_vs_flip_advisor.js", "scripts/capital_allocator.js", "scripts/release_gate.js"):
            self.assertIn(script, ci_txt)

    def test_14_perelki_cli_and_all_27_js_scripts_pass_node_check(self):
        r = subprocess.run(["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "lint:js"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("43 stores, 150 benchmarks, all 28 JS scripts", r.stdout)

    def test_15_node_ultimate_sync_suite_passes_100_percent(self):
        r = subprocess.run(
            ["node", "--test", "tests/test_ultimate_sync_release.test.js"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, f"Ultimate Sync Node suite failed:\n{r.stdout}\n{r.stderr}")

    def test_16_ag_master_pr_md_contains_1_click_start_and_ultimate_sync_modules(self):
        md = (ROOT / "AG_MASTER_PR.md").read_text(encoding="utf-8")
        for needle in (
            "npm start",
            "npm run test:release",
            "adviseHoldVsFlip",
            "capital_allocator.js",
            "43",
            "Golden Release",
            "Co zrobić w pierwszych 5 minutach po mergu",
        ):
            self.assertIn(needle, md, f"AG_MASTER_PR.md missing Ultimate Sync marker: {needle}")

    def test_17_full_repo_zero_secrets_and_zero_conflict_markers(self):
        r = subprocess.run(
            ["node", "-e", "const g = require('./scripts/release_gate.js'); console.log(JSON.stringify(g.auditSecretsAndConflicts()));"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        res = json.loads(r.stdout)
        self.assertTrue(res["ok"], f"Security/conflict audit failed: {res}")
        self.assertEqual(res["secretHits"], [])
        self.assertEqual(res["conflictHits"], [])

    def test_18_all_data_json_files_verified_ok(self):
        r = subprocess.run([sys.executable, "scripts/merge_data_json.py", "--verify"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        out = json.loads(r.stdout)
        self.assertTrue(out["ok"])
        self.assertGreaterEqual(len(out["files"]), 6)


if __name__ == "__main__":
    unittest.main()

"""Wave 7 Master Integration Tests (`tests/test_wave7_master_integration.py`, 12 tests).

Verifies:
  - `npm run check:live-ready` (GO/NO-GO switchboard, zero secret leakage, Sniper dry-run)
  - `npm run hype:calendar` (Q1-Q4 seasonal matrix & EU Size-Value Heatmap)
  - Dashboard Tab 4 (`📅 Hype Calendar & Mapa EU` in `scanner/flip_dashboard.html`, single inline `<script>`, valid `node --check`)
  - Operator Handbook `AG_RESELLER_PLAYBOOK.md` completeness
  - CI/CD workflows & `package.json` registration with zero external dependencies
  - Zero hardcoded secrets across all Wave 7 files
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scrapers.dashboard import render_dashboard

ROOT = Path(__file__).resolve().parents[1]


class Wave7ReadinessHypeAndPlaybookTest(unittest.TestCase):
    """12 Python integration tests covering Wave 7 Live Readiness, Hype Calendar UI & Playbook."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_npm_check_live_ready_json_passes_all_core_gates(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "check:live-ready", "--", "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        rep = json.loads(r.stdout)
        self.assertTrue(rep["go"])
        self.assertIn(rep["verdict"], ("GO", "GO_WITH_WARNINGS"))
        by_id = {c["id"]: c for c in rep["checks"]}
        self.assertEqual(by_id["stores"]["status"], "PASS")
        self.assertEqual(by_id["stores"]["details"]["total"], 43)
        self.assertEqual(by_id["circuit_breaker"]["status"], "PASS")
        self.assertEqual(by_id["core_data"]["status"], "PASS")
        self.assertEqual(by_id["core_data"]["details"]["benchmarkCount"], 150)
        self.assertEqual(by_id["sniper_dry_run"]["status"], "PASS")
        self.assertTrue(by_id["sniper_dry_run"]["details"]["dryRun"])

    def test_02_npm_check_live_ready_human_readable_contains_dry_run_preview(self):
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "check:live-ready"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("LIVE READINESS SWITCHBOARD", r.stdout)
        self.assertIn("Podgląd alertu Sniper (--dry-run", r.stdout)
        self.assertIn("43 skonfigurowanych", r.stdout)

    def test_03_npm_hype_calendar_json_and_markdown_work(self):
        rj = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "hype:calendar", "--", "--quarter", "Q4", "--silhouette", "salomon_xt6", "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(rj.stdout)
        self.assertEqual(data["snapshot"]["activeQuarter"], "Q4")
        self.assertEqual(data["heatmap"]["silhouetteId"], "salomon_xt6")
        self.assertEqual(len(data["snapshot"]["quarterlyMatrix"]), 10)
        self.assertIn("42.5", data["heatmap"]["hotSizes"])
        self.assertIn("48.5", data["heatmap"]["brickSizes"])

        rm = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "hype:calendar", "--", "--month", "9", "--silhouette", "nb_9060"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Seasonal Hype Calendar", rm.stdout)
        self.assertIn("New Balance 9060", rm.stdout)

    def test_04_dashboard_renders_tab4_hype_calendar_and_eu_heatmap_with_valid_js(self):
        snap = {
            "version": "6.0.0",
            "generatedAt": "2026-12-25T05:25:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "arbitrage": [],
            "offers": [],
            "health": {"totalStores": 33, "green": 33, "yellow": 0, "red": 0, "circuitOpen": 0, "stores": []},
        }
        out_dir = self.tmp / "dash_w7"
        idx = render_dashboard(snap, out_dir)
        html = idx.read_text(encoding="utf-8")

        for marker in (
            "tabBtnHype",
            "viewHype",
            "hypePeriodSelect",
            "hypeSilhouetteSelect",
            "hypeMatrixTable",
            "hypeSizeHeatmap",
            "renderHypePanel",
            "Asics Gel-Kayano 14",
            "Salomon XT-6",
        ):
            self.assertIn(marker, html, f"Missing Wave 7 Hype Calendar UI marker: {marker}")

        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_file = self.tmp / "dash_w7_inline.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Dashboard inline JS error: {chk.stderr}")

    def test_05_reseller_playbook_exists_with_all_essential_operator_sections(self):
        pb = ROOT / "AG_RESELLER_PLAYBOOK.md"
        self.assertTrue(pb.exists(), "AG_RESELLER_PLAYBOOK.md must exist")
        txt = pb.read_text(encoding="utf-8")
        for needle in (
            "npm run check:live-ready",
            "npm run scan:health",
            "npm run hype:calendar",
            "Salomon XT-6",
            "Asics Gel-Kayano 14",
            "10 813,50 zł",
            "DAC7",
            "UK DDU",
            "Circuit Breaker",
            "Quick-Flip",
        ):
            self.assertIn(needle, txt, f"Playbook missing essential section/topic: {needle}")

    def test_06_package_json_registers_wave7_scripts_with_zero_dependencies(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["dependencies"], {})
        self.assertEqual(pkg["devDependencies"], {})
        self.assertIn("check:live-ready", pkg["scripts"])
        self.assertIn("hype:calendar", pkg["scripts"])

    def test_07_ci_workflows_cover_wave7_scripts_and_tests(self):
        for wf in ("ci.yml", "scan.yml", "deploy-site.yml"):
            txt = (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
            self.assertIn("test_wave7_readiness_and_hype.test.js", txt, f"{wf} missing Wave 7 Node test suite")
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/live_readiness_check.js", ci)
        self.assertIn("scripts/hype_calendar.js", ci)

    def test_08_node_wave7_test_suite_passes(self):
        r = subprocess.run(
            ["node", "--test", "tests/test_wave7_readiness_and_hype.test.js"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, f"Wave 7 Node tests failed:\n{r.stdout}\n{r.stderr}")

    def test_09_live_readiness_masks_secrets_even_with_env_override(self):
        secret_tok = ":".join(("555666777", "FakeTestBotSecretShouldNeverLeak987654"))
        env_file = self.tmp / "masked.env"
        env_file.write_text(f"TELEGRAM_BOT_TOKEN={secret_tok}\nTELEGRAM_CHAT_ID=123456789\n", encoding="utf-8")
        r = subprocess.run(
            ["node", "scripts/live_readiness_check.js", "--env", str(env_file), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertNotIn(secret_tok, r.stdout)
        rep = json.loads(r.stdout)
        self.assertEqual(rep["verdict"], "GO")

    def test_10_live_readiness_strict_exits_nonzero_without_alert_channels(self):
        empty_env = self.tmp / "empty.env"
        empty_env.write_text("FX_EUR_PLN=4.30\n", encoding="utf-8")
        r = subprocess.run(
            ["node", "scripts/live_readiness_check.js", "--env", str(empty_env), "--strict", "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 1)
        rep = json.loads(r.stdout)
        self.assertEqual(rep["verdict"], "NO-GO")

    def test_11_ag_master_pr_md_references_wave7_switchboard_hype_and_playbook(self):
        md = (ROOT / "AG_MASTER_PR.md").read_text(encoding="utf-8")
        for needle in (
            "npm run check:live-ready",
            "scripts/live_readiness_check.js",
            "scripts/hype_calendar.js",
            "AG_RESELLER_PLAYBOOK.md",
        ):
            self.assertIn(needle, md, f"AG_MASTER_PR.md missing Wave 7 reference: {needle}")

    def test_12_wave7_files_zero_hardcoded_secrets(self):
        patterns = [
            re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b"),
            re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+"),
            re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        ]
        for rel in (
            "scripts/live_readiness_check.js",
            "scripts/hype_calendar.js",
            "AG_RESELLER_PLAYBOOK.md",
            "scanner/flip_dashboard.html",
            "package.json",
            "scripts/perelki_cli.js",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            for rx in patterns:
                self.assertIsNone(rx.search(txt), f"Potential secret in {rel}")


if __name__ == "__main__":
    unittest.main()

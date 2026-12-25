"""Wave 4 Python Bridge Tests: Dashboard Tab 3 UI + Node.js Finance/Customs/Leaderboard Suite."""
from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from scrapers.dashboard import render_dashboard

BASE = pathlib.Path(__file__).resolve().parents[1]
DASHBOARD_TEMPLATE = BASE / "scanner" / "flip_dashboard.html"
JS_TEST_FILE = BASE / "tests" / "test_resell_finance_polish.test.js"


class Wave4FinanceDashboardAndBridgeTest(unittest.TestCase):
    def test_dashboard_renders_finance_customs_and_leaderboard_tab_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            idx_path = render_dashboard(
                {
                    "offers": [],
                    "arbitrage": [],
                    "health": {"stores": [], "green": 0, "yellow": 0, "red": 0, "totalOffers": 0},
                    "generatedAt": "2026-12-25T00:00:00Z",
                },
                tmp,
            )
            html = idx_path.read_text(encoding="utf-8")
            # Preserve existing tabs and verify new Wave 4 tab elements
            for marker in (
                "tabBtnFeed",
                "tabBtnPortfolio",
                "tabBtnFinance",
                "viewFinance",
                "finTaxYear",
                "btnTaxExportCsv",
                "impStore",
                "impOutput",
                "lbStoresTable",
                "lbBrandsTable",
            ):
                self.assertIn(marker, html, f"Missing UI marker {marker} in rendered dashboard")

            # Verify quick_flip.html is deployed alongside index.html and linked from dashboard
            self.assertIn("linkQuickFlip", html)
            qf_path = pathlib.Path(tmp) / "quick_flip.html"
            self.assertTrue(qf_path.exists(), "render_dashboard should deploy quick_flip.html alongside index.html")
            qf_html = qf_path.read_text(encoding="utf-8")
            self.assertIn("bookmarkletLink", qf_html)
            self.assertIn("EMBEDDED_BENCHMARKS", qf_html)

            # Verify inline JS syntax with Node.js --check
            node_bin = shutil.which("node")
            if node_bin:
                scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", html, re.S | re.I)
                self.assertTrue(scripts, "No inline <script> found in dashboard HTML")
                js_tmp = pathlib.Path(tmp) / "dashboard_inline.js"
                js_tmp.write_text(scripts[-1], encoding="utf-8")
                chk = subprocess.run([node_bin, "--check", str(js_tmp)], capture_output=True, text=True, check=False)
                self.assertEqual(chk.returncode, 0, f"Dashboard JS syntax error:\n{chk.stderr}")

    def test_node_wave4_and_wave5_tests_pass(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        qf_test = BASE / "tests" / "test_quick_flip_evaluator.test.js"
        proc = subprocess.run(
            [node_bin, "--test", str(JS_TEST_FILE), str(qf_test)],
            cwd=str(BASE),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Wave 4/5 tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()

"""Wave 7 Python Bridge Tests: Hold-vs-Flip Forecaster & Capital Allocator CLI + Node suite."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestWave7HoldAndCapitalBridge(unittest.TestCase):
    """Verifies JS syntax, full Node.js Wave 7 unit tests, and end-to-end CLI execution."""

    def test_wave7_js_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        for script in ("scripts/hold_vs_flip_advisor.js", "scripts/capital_allocator.js"):
            proc = subprocess.run(
                [node_bin, "--check", str(REPO_ROOT / script)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Syntax check failed for {script}:\n{proc.stderr}")

    def test_node_wave7_unit_tests_pass(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        proc = subprocess.run(
            [node_bin, "--test", "tests/test_hold_and_capital_allocator.test.js"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Wave 7 tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_cli_hold_vs_flip_and_capital_allocator_e2e(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")

        # 1. CLI hold_vs_flip_advisor.js
        hvf_proc = subprocess.run(
            [
                node_bin,
                "scripts/hold_vs_flip_advisor.js",
                "--sku",
                "L41086600",
                "--size",
                "44",
                "--buy",
                "490",
                "--profit",
                "130",
                "--quarter",
                "Q2",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(hvf_proc.returncode, 0, msg=hvf_proc.stderr)
        hvf_data = json.loads(hvf_proc.stdout)
        self.assertEqual(hvf_data["recommendation"], "SHORT_HOLD")
        self.assertIn("QUICK_FLIP", hvf_data["annualizedRoiComparison"])

        # 2. CLI capital_allocator.js --simulate 2000,5000,10000
        deals = [
            {"id": "c1", "sku": "DD1391-100", "brand": "Nike", "size": "43", "buyCostPln": 270, "netProfitPln": 95},
            {"id": "c2", "sku": "U9060MAC", "brand": "New Balance", "size": "UK 9", "buyCostPln": 490, "netProfitPln": 165},
            {"id": "c3", "sku": "1201A019-108", "brand": "Asics", "size": "43.5", "buyCostPln": 550, "netProfitPln": 210},
            {"id": "c4", "sku": "L41086600", "brand": "Salomon", "size": "44", "buyCostPln": 480, "netProfitPln": 155},
            {"id": "c5", "sku": "DH6927-111", "brand": "Jordan", "size": "43", "buyCostPln": 980, "netProfitPln": 290},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            deals_path = Path(tmp) / "deals.json"
            deals_path.write_text(json.dumps(deals), encoding="utf-8")
            ca_proc = subprocess.run(
                [
                    node_bin,
                    "scripts/capital_allocator.js",
                    "--file",
                    str(deals_path),
                    "--simulate",
                    "2000,5000,10000",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ca_proc.returncode, 0, msg=ca_proc.stderr)
            sim_data = json.loads(ca_proc.stdout)
            self.assertEqual(sim_data["budgets"], [2000, 5000, 10000])
            self.assertEqual(len(sim_data["tiers"]), 3)
            self.assertGreater(sim_data["tiers"][1]["totalExpectedNetProfitPln"], sim_data["tiers"][0]["totalExpectedNetProfitPln"])


if __name__ == "__main__":
    unittest.main()

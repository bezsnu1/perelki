"""Wave 9 Python Bridge Tests: Anti-Bot Rollout Matrix (43 stores) & Store Smoke Diagnostics CLI."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestWave9StoreSmokeMatrixBridge(unittest.TestCase):
    """Validates Wave 9 JS syntax, full Node.js unit suite, CLI --dry-run/--tier=1 workflows, and guide integrity."""

    def test_wave9_js_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        proc = subprocess.run(
            [node_bin, "--check", str(REPO_ROOT / "scripts/store_smoke_matrix.js")],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Syntax check failed:\n{proc.stderr}")

    def test_node_wave9_unit_tests_pass(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        proc = subprocess.run(
            [node_bin, "--test", "tests/test_store_smoke_matrix.test.js"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Wave 9 tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_cli_dry_run_tier1_and_one_liner_e2e(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")

        # 1. JSON full matrix dry-run (all 43 stores)
        full_proc = subprocess.run(
            [node_bin, "scripts/store_smoke_matrix.js", "--dry-run", "--format=json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(full_proc.returncode, 0, msg=full_proc.stderr)
        data = json.loads(full_proc.stdout)
        self.assertEqual(data["mode"], "dry-run")
        self.assertEqual(data["summary"]["totalCatalogStores"], 43)
        self.assertEqual(data["summary"]["byTier"]["1"], 20)
        self.assertEqual(data["summary"]["byTier"]["2"], 13)
        self.assertEqual(data["summary"]["byTier"]["3"], 10)
        self.assertEqual(len(data["results"]), 43)

        # 2. --tier=1 --print-cmd generates immediate 1-line runner command for all 20 Tier 1 stores
        cmd_proc = subprocess.run(
            [node_bin, "scripts/store_smoke_matrix.js", "--dry-run", "--tier=1", "--print-cmd"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cmd_proc.returncode, 0, msg=cmd_proc.stderr)
        cmd_line = cmd_proc.stdout.strip()
        self.assertTrue(cmd_line.startswith("python3 -m scrapers.runner --stores "))
        self.assertIn("asphaltgold_eu", cmd_line)
        self.assertIn("distance_pl", cmd_line)
        self.assertNotIn("zalando_pl", cmd_line)
        self.assertNotIn("allegro_lokalnie_pl", cmd_line)

        # 3. --tier=1 --print-ids outputs exactly 20 comma-separated store IDs
        ids_proc = subprocess.run(
            [node_bin, "scripts/store_smoke_matrix.js", "--tier=1", "--print-ids"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ids_proc.returncode, 0, msg=ids_proc.stderr)
        ids = [s for s in ids_proc.stdout.strip().split(",") if s]
        self.assertEqual(len(ids), 20)
        self.assertEqual(len(set(ids)), 20)

    def test_cli_local_only_and_guide_contains_all_43_stores(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")

        local_stores = json.loads((REPO_ROOT / "config" / "stores.json").read_text(encoding="utf-8"))["stores"]
        local_proc = subprocess.run(
            [node_bin, "scripts/store_smoke_matrix.js", "--dry-run", "--local-only", "--format=json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(local_proc.returncode, 0, msg=local_proc.stderr)
        local_data = json.loads(local_proc.stdout)
        self.assertEqual(len(local_data["results"]), len(local_stores))
        self.assertTrue(all(r["configuredInLocalJson"] for r in local_data["results"]))

        # Verify AG_ANTIBOT_PROXY_GUIDE.md exists and documents every single one of the 43 stores
        guide = (REPO_ROOT / "AG_ANTIBOT_PROXY_GUIDE.md").read_text(encoding="utf-8")
        full_proc = subprocess.run(
            [node_bin, "scripts/store_smoke_matrix.js", "--dry-run", "--format=json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        all_ids = [r["id"] for r in json.loads(full_proc.stdout)["results"]]
        self.assertEqual(len(all_ids), 43)
        for sid in all_ids:
            self.assertIn(f"`{sid}`", guide, msg=f"Store {sid} missing from AG_ANTIBOT_PROXY_GUIDE.md")


if __name__ == "__main__":
    unittest.main()

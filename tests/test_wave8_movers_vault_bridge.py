"""Wave 8 Python Bridge Tests: Time-Series Market Movers & SHA-256 Vault Backup/Restore CLI."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestWave8MarketMoversAndVaultBridge(unittest.TestCase):
    """Validates JS syntax, full Node.js Wave 8 suite, and end-to-end CLI workflows."""

    def test_wave8_js_syntax_check(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        for script in ("scripts/market_movers.js", "scripts/vault_backup.js"):
            proc = subprocess.run(
                [node_bin, "--check", str(REPO_ROOT / script)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Syntax check failed for {script}:\n{proc.stderr}")

    def test_node_wave8_unit_tests_pass(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        proc = subprocess.run(
            [node_bin, "--test", "tests/test_market_movers_and_vault.test.js"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Wave 8 tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_cli_market_movers_all_formats_e2e(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")

        sample_series = {
            "series": {
                "DH6927-111": [
                    {"ts": "2026-10-01T10:00:00Z", "price": 1150},
                    {"ts": "2026-11-25T10:00:00Z", "price": 1280},
                    {"ts": "2026-12-18T10:00:00Z", "price": 1350},
                    {"ts": "2026-12-25T10:00:00Z", "price": 1490},
                ],
                "DD1391-100": [
                    {"ts": "2026-10-01T10:00:00Z", "price": 510},
                    {"ts": "2026-11-25T10:00:00Z", "price": 460},
                    {"ts": "2026-12-18T10:00:00Z", "price": 420},
                    {"ts": "2026-12-25T10:00:00Z", "price": 370},
                ],
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "history.json"
            in_path.write_text(json.dumps(sample_series), encoding="utf-8")

            for fmt in ("markdown", "telegram", "discord", "json"):
                proc = subprocess.run(
                    [node_bin, "scripts/market_movers.js", "--input", str(in_path), "--format", fmt],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=f"CLI failed for format={fmt}: {proc.stderr}")
                if fmt == "markdown":
                    self.assertIn("Weekly Market Movers", proc.stdout)
                    self.assertIn("DH6927-111", proc.stdout)
                elif fmt == "telegram":
                    self.assertIn("<b>", proc.stdout)
                    self.assertLessEqual(len(proc.stdout), 4096)
                elif fmt == "discord":
                    payload = json.loads(proc.stdout)
                    self.assertIn("embeds", payload)
                    self.assertEqual(len(payload["embeds"]), 1)
                elif fmt == "json":
                    data = json.loads(proc.stdout)
                    self.assertEqual(data["totalSkusAnalyzed"], 2)
                    self.assertEqual(data["topGainers7d"][0]["sku"], "DH6927-111")
                    self.assertEqual(data["topLosers7d"][0]["sku"], "DD1391-100")

    def test_cli_vault_backup_verify_tamper_and_restore_dry_run_e2e(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace"
            data_dir = root / "data"
            backups_dir = root / "backups"
            data_dir.mkdir(parents=True)

            files = {
                "sku_resell_cache.json": {"version": 1, "skus": {"Nike|DD1391100": {"price": 420}}},
                "flip_portfolio.json": {"version": "1.0.0", "items": [{"id": "p1", "sku": "DH6927-111"}]},
                "alert_history.json": {"version": 1, "alerts": [{"id": "a1"}]},
                "store_prices.json": {"DD1391-100": {"price": 299}},
                "lens_live.json": {"id1": {"price": 499}},
            }
            for fname, payload in files.items():
                (data_dir / fname).write_text(json.dumps(payload, indent=2), encoding="utf-8")

            # 1. backup
            bk = subprocess.run(
                [node_bin, "scripts/vault_backup.js", "backup", "--root", str(root), "--out-dir", str(backups_dir), "--label", "e2e"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bk.returncode, 0, msg=bk.stderr)
            bk_json = json.loads(bk.stdout)
            self.assertTrue(bk_json["ok"])
            self.assertEqual(bk_json["fileCount"], 5)
            snap_dir = bk_json["snapshotDir"]

            # 2. verify (PASS)
            ver = subprocess.run(
                [node_bin, "scripts/vault_backup.js", "verify", snap_dir],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ver.returncode, 0, msg=ver.stderr)
            self.assertEqual(json.loads(ver.stdout)["verifiedCount"], 5)

            # 3. Mutate live file + delete another -> restore --dry-run (must NOT touch live disk)
            (data_dir / "flip_portfolio.json").write_text('{"items":[]}', encoding="utf-8")
            (data_dir / "lens_live.json").unlink()

            dry = subprocess.run(
                [node_bin, "scripts/vault_backup.js", "restore", snap_dir, "--root", str(root), "--dry-run"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, msg=dry.stderr)
            dry_json = json.loads(dry.stdout)
            self.assertEqual(dry_json["wouldCreateCount"], 1)
            self.assertEqual(dry_json["wouldOverwriteCount"], 1)
            self.assertEqual(dry_json["unchangedCount"], 3)
            self.assertFalse((data_dir / "lens_live.json").exists())

            # 4. Real restore -> recovers both files cleanly
            rest = subprocess.run(
                [node_bin, "scripts/vault_backup.js", "restore", snap_dir, "--root", str(root)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rest.returncode, 0, msg=rest.stderr)
            rest_json = json.loads(rest.stdout)
            self.assertEqual(rest_json["restoredCount"], 2)
            self.assertTrue((data_dir / "lens_live.json").exists())
            self.assertEqual(json.loads((data_dir / "flip_portfolio.json").read_text(encoding="utf-8"))["items"][0]["sku"], "DH6927-111")

            # 5. Tamper backup -> verify MUST exit with code 1
            backed_up_pf = Path(snap_dir) / "files" / "data" / "flip_portfolio.json"
            backed_up_pf.write_text('{"tampered":true}', encoding="utf-8")
            bad_ver = subprocess.run(
                [node_bin, "scripts/vault_backup.js", "verify", snap_dir],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad_ver.returncode, 1)
            self.assertFalse(json.loads(bad_ver.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()

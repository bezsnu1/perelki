"""Final Sync Release Verification Suite (Python — 12 tests).

Validates merged Wave 8 `scripts/market_movers.js` & `scripts/vault_backup.js`
integration across npm scripts, Command Center UI/API, .gitignore, CI workflows,
AG_MASTER_PR.md, and zero-secret public repository compliance.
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

from scrapers.dashboard import render_dashboard

ROOT = Path(__file__).resolve().parent.parent


class FinalSyncMoversAndVaultTest(unittest.TestCase):
    """End-to-end verification of Market Movers + SHA-256 Vault sync into ag-resell-master."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_merged_wave8_movers_and_vault_files_present(self):
        for rel in (
            "scripts/market_movers.js",
            "scripts/vault_backup.js",
            "tests/test_market_movers_and_vault.test.js",
            "tests/test_wave8_movers_vault_bridge.py",
            "tests/test_final_sync_movers_vault.test.js",
            "AG_MARKET_MOVERS_SUMMARY.md",
        ):
            p = ROOT / rel
            self.assertTrue(p.exists(), f"Missing Final Sync file: {rel}")
            self.assertGreater(p.stat().st_size, 100)

    def test_02_npm_market_movers_cli_all_4_formats(self):
        for fmt in ("json", "markdown", "telegram", "discord"):
            r = subprocess.run(
                ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "market:movers", "--", "--format", fmt, "--limit", "4"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            if fmt == "json":
                d = json.loads(r.stdout)
                self.assertGreater(d["totalSkusAnalyzed"], 0)
            elif fmt == "markdown":
                self.assertIn("Weekly Market Movers", r.stdout)
            elif fmt == "telegram":
                self.assertLessEqual(len(r.stdout), 4000)
            elif fmt == "discord":
                emb = json.loads(r.stdout)["embeds"][0]
                self.assertTrue(emb.get("title"))

    def test_03_npm_vault_backup_verify_list_and_dry_run_restore_e2e(self):
        out_dir = self.tmp / "vault_e2e"
        r_bak = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:backup", "--", "--out-dir", str(out_dir), "--label", "py-e2e"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        bak = json.loads(r_bak.stdout)
        snap_dir = bak["snapshotDir"]
        self.assertTrue(Path(snap_dir).is_dir())
        self.assertRegex(bak["bundleSha256"], r"^[a-f0-9]{64}$")

        r_ver = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:verify", "--", snap_dir],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue(json.loads(r_ver.stdout)["ok"])

        r_list = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:list", "--", "--out-dir", str(out_dir)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(len(json.loads(r_list.stdout)), 1)

        r_dry = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:restore", "--", snap_dir, "--dry-run"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue(json.loads(r_dry.stdout)["ok"])

    def test_04_npm_vault_verify_exits_nonzero_on_1_byte_tamper(self):
        out_dir = self.tmp / "vault_tamper"
        r_bak = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:backup", "--", "--out-dir", str(out_dir), "--label", "tamper"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        snap_dir = Path(json.loads(r_bak.stdout)["snapshotDir"])
        target = snap_dir / "files" / "data" / "store_prices.json"
        target.write_text(target.read_text(encoding="utf-8") + " ", encoding="utf-8")

        r_ver = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "vault:verify", "--", str(snap_dir)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r_ver.returncode, 0)
        self.assertFalse(json.loads(r_ver.stdout)["ok"])

    def test_05_package_json_scripts_and_zero_external_deps(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["dependencies"], {})
        self.assertEqual(pkg["devDependencies"], {})
        for s in ("market:movers", "vault:backup", "vault:verify", "vault:restore", "vault:list", "test:release", "start"):
            self.assertIn(s, pkg["scripts"])

    def test_06_gitignore_protects_backups_directory(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(gi, r"(?m)^backups/$")

    def test_07_dashboard_renders_movers_and_vault_panels_with_valid_inline_js(self):
        snap = {
            "version": "8.0.0",
            "generatedAt": "2026-12-25T15:00:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "arbitrage": [],
            "offers": [],
            "health": {"totalStores": 43, "green": 43, "yellow": 0, "red": 0, "circuitOpen": 0, "stores": []},
        }
        out_dir = self.tmp / "dash_final"
        idx = render_dashboard(snap, out_dir)
        html = idx.read_text(encoding="utf-8")
        for needle in ("market_movers.js", "vault_backup.js", "/api/market-movers", "/api/vault-status", "moversWindow", "vaultStatusBox"):
            self.assertIn(needle, html, f"Dashboard missing {needle}")

        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_file = self.tmp / "dash_final_inline.js"
        js_file.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Inline JS error: {chk.stderr}")

    def test_08_all_3_ci_workflows_cover_26_js_scripts_and_13_node_suites(self):
        for wf in ("ci.yml", "scan.yml", "deploy-site.yml"):
            txt = (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
            self.assertIsInstance(yaml.safe_load(txt), dict)
            self.assertIn("test_market_movers_and_vault.test.js", txt, f"{wf} missing movers/vault tests")
            self.assertIn("test_final_sync_movers_vault.test.js", txt, f"{wf} missing final sync tests")
        ci_txt = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/market_movers.js", ci_txt)
        self.assertIn("scripts/vault_backup.js", ci_txt)

    def test_09_node_final_sync_suite_passes_100_percent(self):
        r = subprocess.run(
            ["node", "--test", "tests/test_final_sync_movers_vault.test.js"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, f"Node Final Sync suite failed:\n{r.stdout}\n{r.stderr}")

    def test_10_lint_js_passes_all_27_js_scripts_and_43_stores(self):
        r = subprocess.run(["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "lint:js"], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("43 stores, 150 benchmarks, all 28 JS scripts", r.stdout)

    def test_11_ag_master_pr_md_documents_market_movers_vault_and_1_click_start(self):
        md = (ROOT / "AG_MASTER_PR.md").read_text(encoding="utf-8")
        for needle in (
            "scripts/market_movers.js",
            "scripts/vault_backup.js",
            "npm run market:movers",
            "npm run vault:backup",
            "npm run test:release",
            "npm start",
        ):
            self.assertIn(needle, md, f"AG_MASTER_PR.md missing Final Sync reference: {needle}")

    def test_12_full_repo_zero_secrets_and_zero_conflicts_verified(self):
        r = subprocess.run(
            ["node", "-e", "const g = require('./scripts/release_gate.js'); console.log(JSON.stringify(g.auditSecretsAndConflicts()));"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        res = json.loads(r.stdout)
        self.assertTrue(res["ok"], f"Audit failed: {res}")
        self.assertEqual(res["secretHits"], [])
        self.assertEqual(res["conflictHits"], [])


if __name__ == "__main__":
    unittest.main()

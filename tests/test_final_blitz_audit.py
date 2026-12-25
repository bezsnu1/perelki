"""Final Blitz 3-Auditor Regression Suite (Python):
Covers Security & 43-Store Hardening, Data Merge/Push Integrity,
Circuit Breaker & Runner Resilience, and GitHub Actions CI/CD Guards.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scrapers.base import NormalizedOffer, StoreAdapter
from scrapers.health import HealthMonitor
from scrapers.http_client import RateLimitedHttpClient, _parse_retry_after_seconds
from scripts import merge_data_json, push_prices


class _DummyAdapter(StoreAdapter):
    adapter_name = "dummy_pl"

    def parse(self, response, url: str) -> list[NormalizedOffer]:
        return []


class TestFinalBlitzAudit(unittest.TestCase):
    def test_01_base_adapter_blocks_javascript_and_data_urls(self) -> None:
        adapter = _DummyAdapter({
            "id": "dummy_pl",
            "name": "Dummy",
            "layer": "pl_retail",
            "urls": ["https://dummy.example/sale"],
            "currency": "PLN",
        })
        # Non-http/https offer URLs must be rejected (returns None)
        self.assertIsNone(adapter.build_offer(
            title="Nike Dunk Low DD1391-100",
            url="javascript:alert(1)",
            price=399.0,
            base_url="https://dummy.example",
        ))
        self.assertIsNone(adapter.build_offer(
            title="Nike Dunk Low DD1391-100",
            url="data:text/html,<b>x</b>",
            price=399.0,
            base_url="https://dummy.example",
        ))
        # Valid offer URL succeeds, while javascript: imageUrl is stripped to ""
        offer = adapter.build_offer(
            title="Nike Dunk Low DD1391-100",
            url="/p/nike-dunk",
            price=399.0,
            image_url="javascript:evil()",
            base_url="https://dummy.example",
        )
        self.assertIsNotNone(offer)
        assert offer is not None
        self.assertEqual(offer.url, "https://dummy.example/p/nike-dunk")
        self.assertEqual(offer.imageUrl, "")

    def test_02_http_client_blocks_non_http_schemes_and_parses_http_date_retry_after(self) -> None:
        client = RateLimitedHttpClient(timeout_sec=5.0, max_retries=0)
        res = client.get("file:///etc/passwd")
        self.assertFalse(res.ok)
        self.assertEqual(res.status, 0)
        self.assertIn("scheme", res.error_message.lower())

        # RFC 9110 Retry-After (delta-seconds & HTTP-date)
        self.assertEqual(_parse_retry_after_seconds("12"), 12.0)
        wait_date = _parse_retry_after_seconds("Wed, 21 Oct 2037 07:28:00 GMT")
        self.assertIsNotNone(wait_date)
        self.assertGreater(wait_date, 0.0)

    def test_03_health_monitor_syncs_consecutive_failures_and_atomic_0644(self) -> None:
        with tempfile.TemporaryDirectory(prefix="perelki-health-") as tmp:
            hp = Path(tmp) / "store_health.json"
            hm = HealthMonitor()
            hm.record_circuit_skipped(
                store_id="bstn_eu",
                store_name="BSTN",
                layer="eu_retail",
                decision={"lastErrorType": "http_403", "remainingMin": 45, "tripCount": 2, "consecutiveFailures": 3},
            )
            hm.save(hp)
            mode = stat.S_IMODE(os.stat(hp).st_mode)
            # Windows exposes only the read-only attribute through chmod/stat.
            self.assertEqual(mode, 0o666 if os.name == 'nt' else 0o644)
            data = json.loads(hp.read_text(encoding="utf-8"))
            self.assertEqual(data["stores"][0]["consecutiveFailures"], 3)

    def test_04_merge_data_json_verify_fails_on_missing_file_and_handles_iso_timestamps(self) -> None:
        # Missing explicit path MUST fail (never empty-list all([]) == True!)
        proc = subprocess.run(
            [sys.executable, "scripts/merge_data_json.py", "--verify", "data/definitely_missing_xyz.json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        parsed = json.loads(proc.stdout)
        self.assertFalse(parsed["ok"])

        # ISO-8601 parsing & bool rejection in _int
        self.assertGreater(merge_data_json._int("2026-03-01T12:00:00Z"), 1_700_000_000)
        self.assertEqual(merge_data_json._int(True), 0)
        self.assertEqual(merge_data_json._int(float("nan")), 0)

        # Commutative feed snapshot tie-break on equal stamp
        f_a = {"format": 7, "stamp": 1000, "items": [{"id": 1}]}
        f_b = {"format": 7, "stamp": 1000, "items": [{"id": 1}, {"id": 2}]}
        w1, _ = merge_data_json.merge_feed_snapshot(f_a, f_b)
        w2, _ = merge_data_json.merge_feed_snapshot(f_b, f_a)
        self.assertEqual(w1, w2)
        self.assertEqual(len(w1["items"]), 2)

    def test_05_push_prices_iso_timestamp_and_strict_remote_corrupt_abort(self) -> None:
        self.assertGreater(push_prices._ts_int("2026-03-01T12:00:00Z"), 1_700_000_000)
        self.assertEqual(push_prices._ts_int(False), 0)
        self.assertEqual(push_prices._ts_int("not-a-timestamp"), 0)

        # Create a temp git repo with a corrupt remote JSON file -> _read_remote_json_strict MUST raise
        with tempfile.TemporaryDirectory(prefix="perelki-git-push-") as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            (repo / "data").mkdir()
            (repo / "data" / "lens_live.json").write_text("{CORRUPT JSON", encoding="utf-8")
            subprocess.run(["git", "add", "data/lens_live.json"], cwd=repo, check=True)
            subprocess.run(
                ["git", "-c", "user.name=T", "-c", "user.email=t@t.local", "commit", "-q", "-m", "corrupt"],
                cwd=repo,
                check=True,
            )
            head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
            with self.assertRaises(RuntimeError):
                push_prices._read_remote_json_strict(repo, head, "data/lens_live.json")
            # Truly missing blob still returns None cleanly
            self.assertIsNone(push_prices._read_remote_json_strict(repo, head, "data/store_prices.json"))

    def test_06_sync_tandem_no_inverted_rebase_theirs_and_aborts_on_failure(self) -> None:
        src = (ROOT / "scripts" / "sync_tandem.py").read_text(encoding="utf-8")
        self.assertNotIn('"-X", "theirs"', src)
        self.assertIn('"rebase", "--abort"', src)
        self.assertIn("os.fsync", src)

    def test_07_github_workflows_guards_and_wave9_wiring(self) -> None:
        ci_txt = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        scan_txt = (ROOT / ".github" / "workflows" / "scan.yml").read_text(encoding="utf-8")
        deploy_txt = (ROOT / ".github" / "workflows" / "deploy-site.yml").read_text(encoding="utf-8")

        for name, txt in (("ci.yml", ci_txt), ("scan.yml", scan_txt), ("deploy-site.yml", deploy_txt)):
            parsed = yaml.safe_load(txt)
            self.assertIsInstance(parsed, dict, f"{name} invalid YAML")
            self.assertIn("tests/test_store_smoke_matrix.test.js", txt, f"{name} missing Wave 9 test")
            self.assertIn("tests/test_final_blitz_audit.test.js", txt, f"{name} missing Blitz test")

        self.assertIn("scripts/store_smoke_matrix.js", ci_txt)
        self.assertIn("github_pat_", ci_txt)

        # scan.yml: main-only push/publish guards + always() cache save
        self.assertIn("if: always()", scan_txt)
        self.assertGreaterEqual(scan_txt.count("if: github.ref == 'refs/heads/main'"), 3)

        # deploy-site.yml: timeout on deploy job
        deploy_yaml = yaml.safe_load(deploy_txt)
        self.assertIn("timeout-minutes", deploy_yaml["jobs"]["deploy"])

    def test_08_package_json_has_wave9_smoke_scripts_and_zero_deps(self) -> None:
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        for key in ("smoke:matrix", "smoke:tier1", "smoke:tier1:cmd", "smoke:live:tier1"):
            self.assertIn(key, pkg["scripts"])
        self.assertEqual(pkg.get("dependencies"), {})
        self.assertEqual(pkg.get("devDependencies"), {})

    def test_09_node_final_blitz_audit_suite_passes_100_percent(self) -> None:
        proc = subprocess.run(
            ["node", "--test", "tests/test_final_blitz_audit.test.js"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Final Blitz suite failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()

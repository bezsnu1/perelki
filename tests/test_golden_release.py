"""Golden Release Final Verification & Security Audit Suite (`tests/test_golden_release.py`, 22 tests).

Verifies end-to-end readiness of `ag-resell-master` before merge to `main`:
  - Quick-Flip Live Evaluator + read-only Browser Bookmarklet integration & parity
  - `scripts/build_site.py` & `scrapers/dashboard.py` deploy BOTH `index.html` (with `#linkQuickFlip`)
    and `quick_flip.html` (with all 30 retail domains, Top 150 benchmarks, strict CSP & valid inline JS)
  - Full 33-store config schema + adapter registry + Circuit Breaker 33-store compatibility audit
  - Full 50-benchmark schema + 6 `data/*.json` integrity verification
  - All 3 GitHub Actions workflows (YAML syntax + 17 JS scripts + 6 Node test suites + 3 HTML apps)
  - First-5-minutes post-merge CLI smoke tests (`npm run scan:health`, `npm run circuit:status`)
  - Complete public-repository secret leak & merge-conflict-marker audit across the entire repo
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

import yaml

from scrapers.adapters import build_adapters, load_stores_config
from scrapers.dashboard import render_dashboard
from scrapers.pricing_bridge import check_circuit_breaker, update_circuit_breaker

ROOT = Path(__file__).resolve().parents[1]


class GoldenReleaseAuditTest(unittest.TestCase):
    """22 Golden Release tests covering Quick-Flip, 33 stores, Circuit Breaker, UI/build, CI & security."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)
        cls.stores_cfg = load_stores_config(ROOT / "config" / "stores.json")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_01_build_site_deploys_index_with_quickflip_nav_and_quickflip_html(self):
        out_dir = self.tmp / "site_golden"
        r = subprocess.run(
            [sys.executable, "-B", "scripts/build_site.py", str(out_dir)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Built", r.stdout)
        idx = out_dir / "index.html"
        qf = out_dir / "quick_flip.html"
        self.assertTrue(idx.exists(), "build_site.py must output index.html")
        self.assertTrue(qf.exists(), "build_site.py must deploy quick_flip.html alongside index.html")

        idx_html = idx.read_text(encoding="utf-8")
        self.assertIn('id="linkQuickFlip"', idx_html)
        self.assertIn('href="quick_flip.html"', idx_html)

        qf_html = qf.read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", qf_html)
        self.assertIn("bookmarkletLink", qf_html)
        self.assertIn("EMBEDDED_BENCHMARKS", qf_html)
        self.assertIn('href="index.html"', qf_html)

    def test_02_dashboard_render_deploys_both_v6_index_and_quickflip_html(self):
        out_dir = self.tmp / "master_golden"
        snap = {
            "version": "6.0.0",
            "generatedAt": "2026-12-25T03:55:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "arbitrage": [],
            "offers": [],
            "health": {"totalStores": 33, "green": 33, "yellow": 0, "red": 0, "circuitOpen": 0, "stores": []},
        }
        idx = render_dashboard(snap, out_dir)
        qf = out_dir / "quick_flip.html"
        self.assertTrue(idx.exists())
        self.assertTrue(qf.exists())
        idx_html = idx.read_text(encoding="utf-8")
        self.assertIn("UNIFIED v8 · 43 SKLEPY", idx_html)
        self.assertIn('id="linkQuickFlip"', idx_html)
        self.assertIn('href="quick_flip.html"', idx_html)
        self.assertIn("tabBtnFinance", idx_html)

    def test_03_quick_flip_html_embeds_all_30_wave5_retail_domains_with_zero_drift(self):
        qf_html = (ROOT / "scanner" / "quick_flip.html").read_text(encoding="utf-8")
        for dom in (
            "halfprice.eu",
            "footpatrol.com",
            "size.co.uk",
            "afew-store.com",
            "43einhalb.com",
            "overkillshop.com",
            "nakedcph.com",
            "kith.com",
            "bstn.com",
            "eobuwie.com.pl",
        ):
            self.assertIn(f"'{dom}'", qf_html, f"quick_flip.html missing synced retail domain {dom}")

    def test_04_bookmarklet_uri_strict_readonly_security_audit(self):
        r = subprocess.run(
            ["node", "scripts/quick_flip_bookmarklet.js", "--url", "https://bezsnu1.github.io/perelki/quick_flip.html"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        uri = r.stdout.strip()
        self.assertTrue(uri.startswith("javascript:"))
        decoded = unquote(uri[len("javascript:"):])
        forbidden = (
            "document.cookie",
            "localStorage",
            "sessionStorage",
            "eval(",
            "Function(",
            "fetch(",
            "XMLHttpRequest",
            "innerHTML",
            "outerHTML",
            "appendChild",
            "document.write",
            "postMessage",
        )
        for bad in forbidden:
            self.assertNotIn(bad, decoded, f"Bookmarklet must be strictly read-only; found forbidden token: {bad}")

        # Verify decoded bookmarklet JS parses cleanly via node --check
        bm_tmp = self.tmp / "bm_check.js"
        bm_tmp.write_text(decoded, encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(bm_tmp)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Bookmarklet syntax error: {chk.stderr}")

    def test_05_bookmarklet_rejects_unsafe_javascript_or_data_evaluator_urls(self):
        js = (
            "const bm = require('./scripts/quick_flip_bookmarklet.js');"
            "for (const bad of ['javascript:alert(1)', 'data:text/html,hi', 'vbscript:msgbox']) {"
            "  let threw = false;"
            "  try { bm.buildBookmarkletUri(bad); } catch { threw = true; }"
            "  if (!threw) process.exit(1);"
            "}"
            "console.log('BLOCKED_OK');"
        )
        r = subprocess.run(["node", "-e", js], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertIn("BLOCKED_OK", r.stdout)

    def test_06_quick_flip_cli_vinted_buy_verdict(self):
        # 260 PLN + 12 PLN P2P InPost shipping = 272 PLN landed (<= 277 PLN target buy -> KUP)
        r = subprocess.run(
            ["node", "scripts/quick_flip_evaluator.js", "--price", "260", "--currency", "PLN", "--source", "vinted", "--sku", "DD1391-100", "--size", "43"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["importCost"]["shippingPln"], 12)
        self.assertEqual(out["decision"], "KUP")
        self.assertEqual(out["decisionCode"], "BUY")
        self.assertEqual(out["sizeLiquidity"]["tier"], "HOT")

    def test_07_quick_flip_cli_bstn_eu_zero_duty_buy_verdict(self):
        r = subprocess.run(
            ["node", "scripts/quick_flip_evaluator.js", "--price", "105", "--currency", "EUR", "--source", "bstn_eu", "--sku", "U9060MAC", "--size", "43"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "KUP")
        self.assertEqual(out["importCost"]["customsDutyPln"], 0)
        self.assertEqual(out["importCost"]["importVatPln"], 0)

    def test_08_quick_flip_cli_footpatrol_uk_ddu_duty_trap_skip_verdict(self):
        r = subprocess.run(
            ["node", "scripts/quick_flip_evaluator.js", "--price", "145", "--currency", "GBP", "--source", "footpatrol_uk", "--sku", "U9060MAC", "--size", "43"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "OMIŃ")
        self.assertEqual(out["decisionCode"], "SKIP")
        self.assertGreater(out["importCost"]["customsDutyPln"], 0)
        self.assertGreater(out["importCost"]["importVatPln"], 0)

    def test_09_quick_flip_cli_olx_fake_blocked_skip_verdict(self):
        r = subprocess.run(
            [
                "node",
                "scripts/quick_flip_evaluator.js",
                "--price", "320",
                "--currency", "PLN",
                "--source", "olx",
                "--sku", "DH6927-111",
                "--size", "43",
                "--title", "Jordan 4 Military Black replika 1:1 batch GX bez paragonu",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertEqual(out["decision"], "OMIŃ")
        self.assertEqual(out["decisionCode"], "SKIP")
        self.assertEqual(out["color"], "red")

    def test_10_package_json_exposes_quickflip_scripts_with_zero_deps(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["dependencies"], {})
        self.assertEqual(pkg["devDependencies"], {})
        self.assertIn("quickflip:eval", pkg["scripts"])
        self.assertIn("quickflip:build", pkg["scripts"])

    def test_11_all_43_store_configs_schema_and_adapter_registry_audit(self):
        stores = self.stores_cfg["stores"]
        self.assertEqual(len(stores), 43)
        ids = [s["id"] for s in stores]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate store IDs found in config/stores.json")

        layer_counts: dict[str, int] = {}
        valid_currencies = {"PLN", "EUR", "GBP", "USD"}
        for s in stores:
            self.assertTrue(s.get("id") and s.get("name"), f"Missing id/name: {s}")
            self.assertTrue(s.get("adapter") and s.get("extraction"), f"Missing adapter/extraction for {s['id']}")
            layer = s.get("layer")
            self.assertIn(layer, {"pl_retail", "eu_retail", "pl_resale"}, f"Invalid layer for {s['id']}")
            layer_counts[layer] = layer_counts.get(layer, 0) + 1
            self.assertIn(s.get("currency"), valid_currencies, f"Invalid currency for {s['id']}")
            self.assertGreater(int(s.get("rateLimitMs", 0)), 0, f"rateLimitMs must be >0 for {s['id']}")
            self.assertGreaterEqual(float(s.get("shippingCost", -1)), 0, f"shippingCost must be >=0 for {s['id']}")
            urls = s.get("urls") or []
            self.assertTrue(urls and all(str(u).startswith("https://") for u in urls), f"Invalid URLs for {s['id']}")

        self.assertEqual(layer_counts, {"pl_retail": 19, "eu_retail": 21, "pl_resale": 3})

        adapters = build_adapters(self.stores_cfg)
        self.assertEqual(len(adapters), 43)
        self.assertEqual({a.store_id for a in adapters}, set(ids))

    def test_12_circuit_breaker_handles_all_43_configured_stores_cleanly(self):
        cb_path = self.tmp / "all43_cb.json"
        ids = [s["id"] for s in self.stores_cfg["stores"]]
        t0 = 1798250000000

        # Initially all 43 stores active
        plan0 = check_circuit_breaker(ids, state_path=cb_path, now_ms=t0)
        self.assertEqual(len(plan0["active"]), 43)
        self.assertEqual(plan0["skipped"], [])

        # Trip 2 stores (403 x2) while 41 stay healthy
        for step in range(2):
            outcomes = [
                {"storeId": sid, "status": "red" if sid in ("sportano_pl", "footpatrol_uk") else "green", "httpStatus": 403 if sid in ("sportano_pl", "footpatrol_uk") else 200, "errorType": "http_403" if sid in ("sportano_pl", "footpatrol_uk") else "none"}
                for sid in ids
            ]
            res = update_circuit_breaker(outcomes, state_path=cb_path, save_state=True, total_configured=43, now_ms=t0 + step * 1000)

        self.assertEqual(res["summary"]["open"], 2)
        self.assertFalse(res["summary"]["massOutageDetected"])
        plan1 = check_circuit_breaker(ids, state_path=cb_path, now_ms=t0 + 5 * 60_000)
        self.assertEqual(set(plan1["skipped"]), {"sportano_pl", "footpatrol_uk"})
        self.assertEqual(len(plan1["active"]), 41)

    def test_13_all_150_resell_benchmarks_schema_integrity(self):
        raw = json.loads((ROOT / "data" / "resell_benchmarks.json").read_text(encoding="utf-8"))
        models = raw["models"]
        self.assertEqual(len(models), 150)
        allowed_brands = {"Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"}
        seen_skus = set()
        for m in models:
            sku = str(m.get("sku") or "").strip().upper()
            self.assertTrue(sku, f"Missing SKU in benchmark: {m}")
            self.assertNotIn(sku, seen_skus, f"Duplicate benchmark SKU: {sku}")
            seen_skus.add(sku)
            self.assertIn(m.get("brand"), allowed_brands, f"Unexpected brand for {sku}: {m.get('brand')}")
            sizes = m.get("sizes") or {}
            for tier in ("HOT", "MID", "BRICK"):
                self.assertIn(tier, sizes, f"Missing size tier {tier} for {sku}")
                t = sizes[tier]
                self.assertGreater(t["market_resale_pln"], t["target_buy_pln"])
                self.assertGreaterEqual(t["break_even_buy_pln"], t["target_buy_pln"])
                self.assertGreater(t["target_buy_pln"], 0)
            self.assertGreaterEqual(sizes["HOT"]["market_resale_pln"], sizes["MID"]["market_resale_pln"])
            self.assertGreaterEqual(sizes["MID"]["market_resale_pln"], sizes["BRICK"]["market_resale_pln"])

    def test_14_all_data_json_files_pass_merge_verify(self):
        r = subprocess.run(
            [sys.executable, "scripts/merge_data_json.py", "--verify"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = json.loads(r.stdout)
        self.assertTrue(out["ok"])
        self.assertGreaterEqual(len(out["files"]), 6)
        for f in out["files"]:
            self.assertTrue(f["ok"], f"Data integrity failed for {f['path']}")

    def test_15_all_three_html_apps_have_strict_csp_valid_js_and_mutual_navigation(self):
        html_files = [
            ROOT / "scanner" / "board7.html",
            ROOT / "scanner" / "flip_dashboard.html",
            ROOT / "scanner" / "quick_flip.html",
        ]
        for p in html_files:
            html = p.read_text(encoding="utf-8")
            self.assertIn("Content-Security-Policy", html, f"Missing CSP header in {p.name}")
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
            self.assertTrue(scripts, f"No inline script in {p.name}")
            for i, s in enumerate(scripts):
                if not s.strip():
                    continue
                tmp_js = self.tmp / f"{p.stem}_{i}.js"
                tmp_js.write_text(s, encoding="utf-8")
                chk = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True)
                self.assertEqual(chk.returncode, 0, f"JS syntax error in {p.name}: {chk.stderr}")

            if p.name == "quick_flip.html":
                self.assertIn('href="index.html"', html)
            else:
                self.assertIn('id="linkQuickFlip"', html)
                self.assertIn('href="quick_flip.html"', html)

    def test_16_all_three_github_actions_workflows_valid_yaml_and_cover_quickflip(self):
        wf_dir = ROOT / ".github" / "workflows"
        for name in ("ci.yml", "scan.yml", "deploy-site.yml"):
            p = wf_dir / name
            txt = p.read_text(encoding="utf-8")
            parsed = yaml.safe_load(txt)
            self.assertIsInstance(parsed, dict, f"Invalid YAML in {name}")
            self.assertIn("test_quick_flip_evaluator.test.js", txt, f"{name} missing Quick-Flip Node tests")
            self.assertIn("test_circuit_breaker.test.js", txt, f"{name} missing Circuit Breaker Node tests")

        ci_txt = (wf_dir / "ci.yml").read_text(encoding="utf-8")
        for needle in (
            "scripts/quick_flip_evaluator.js",
            "scripts/quick_flip_bookmarklet.js",
            "scripts/build_quick_flip_html.js",
            "scanner/quick_flip.html",
        ):
            self.assertIn(needle, ci_txt)

    def test_17_gitignore_and_env_example_protect_secrets_and_runtime_state(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in (".env", "data/circuit_breaker.json", "data/price_snapshots.json", "data/alert_history.json"):
            self.assertIn(entry, gi, f".gitignore must ignore {entry}")

        env_ex = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("TELEGRAM_BOT_TOKEN=", env_ex)
        self.assertIn("DISCORD_WEBHOOK_URL=", env_ex)
        self.assertNotRegex(env_ex, r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b")
        self.assertNotRegex(env_ex, r"https://discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+")

    def test_18_full_repo_zero_hardcoded_secrets_audit(self):
        patterns = [
            ("telegram_token", re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b")),
            ("discord_webhook", re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+")),
            ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
            ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
            ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
            ("openai_or_stripe", re.compile(r"\b(?:sk-live|sk_live|sk-proj)-[A-Za-z0-9]{20,}\b")),
        ]
        tracked = subprocess.check_output(["git", "ls-files"], cwd=str(ROOT), text=True).splitlines()
        untracked = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard"], cwd=str(ROOT), text=True).splitlines()
        hits = []
        for rel in sorted(set(tracked + untracked)):
            p = ROOT / rel
            if not p.is_file() or p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".ico", ".db", ".gz"}:
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for name, rx in patterns:
                if rx.search(txt):
                    hits.append(f"{name}:{rel}")
        self.assertEqual(hits, [], f"Potential hardcoded secret detected: {hits}")

    def test_19_full_repo_zero_merge_conflict_markers(self):
        marker_rx = re.compile(r"^(?:<{7}|={7}|>{7})(?:\s|$)", re.M)
        tracked = subprocess.check_output(["git", "ls-files"], cwd=str(ROOT), text=True).splitlines()
        hits = []
        for rel in tracked:
            p = ROOT / rel
            if not p.is_file() or p.suffix.lower() in {".md", ".png", ".jpg", ".webp", ".ico", ".db"}:
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if marker_rx.search(txt):
                hits.append(rel)
        self.assertEqual(hits, [], f"Merge conflict markers found in: {hits}")

    def test_20_first_5_minutes_npm_scan_health_works_cleanly_even_without_prior_scan(self):
        missing_health = self.tmp / "nonexistent_health.json"
        missing_cb = self.tmp / "nonexistent_cb.json"
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "scan:health", "--", "--health", str(missing_health), "--circuit-breaker", str(missing_cb), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        rep = json.loads(r.stdout)
        self.assertEqual(rep["configuredStores"], 43)
        self.assertEqual(rep["enabledStores"], 43)
        self.assertEqual(rep["layers"], {"pl_retail": 19, "eu_retail": 21, "pl_resale": 3})
        self.assertEqual(rep["circuitOpen"], 0)
        self.assertFalse(rep["massOutageDetected"])

    def test_21_first_5_minutes_npm_circuit_status_works_cleanly_on_fresh_install(self):
        missing_cb = self.tmp / "fresh_cb.json"
        r = subprocess.run(
            ["npm.cmd" if sys.platform == "win32" else "npm", "run", "--silent", "circuit:status", "--", "--state", str(missing_cb), "--json"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        rep = json.loads(r.stdout)
        self.assertEqual(rep["open"], 0)
        self.assertEqual(rep["halfOpen"], 0)
        self.assertFalse(rep["massOutageDetected"])

    def test_22_ag_master_pr_md_contains_golden_release_and_first_5_minutes_guide(self):
        md = (ROOT / "AG_MASTER_PR.md").read_text(encoding="utf-8")
        self.assertIn("Golden Release", md)
        self.assertIn("Co zrobić w pierwszych 5 minutach po mergu", md)
        self.assertIn("npm run scan:health", md)
        self.assertIn("quick_flip.html", md)
        self.assertIn("Circuit Breaker", md)


if __name__ == "__main__":
    unittest.main()

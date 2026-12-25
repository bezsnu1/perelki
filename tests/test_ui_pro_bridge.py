"""Pro UI Python Bridge Tests: Dashboard Pro Widgets, Quick-Flip Top 150, Playwright Audit Smoke & Zero-Secrets Guard."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scrapers.dashboard import render_dashboard

REPO_ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GitHub Classic Token", re.compile(r"gh[po]_[A-Za-z0-9]{20,}")),
    ("GitHub Fine-Grained PAT", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Google API Key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("Slack Token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{15,}")),
    ("OpenAI / Secret Key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("PEM Private Key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("Discord Webhook", re.compile(r"discord\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}")),
    ("Telegram Bot Token", re.compile(r"bot\d{8,}:[A-Za-z0-9_-]{25,}")),
]


class TestProUiAndSecurityBridge(unittest.TestCase):
    """Validates rendered dashboard Pro UI embedding, Node Pro UI unit suite, and zero secrets across tracked files."""

    def test_render_dashboard_embeds_top150_and_pro_widgets_cleanly(self) -> None:
        snapshot = {
            "version": "4.0.0",
            "generatedAt": "2026-12-25T12:00:00Z",
            "enabledBrands": ["Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"],
            "offers": [
                {
                    "id": "demo-1",
                    "source": "bstn_eu",
                    "sourceName": "BSTN (DE -> PL)",
                    "layer": "eu_retail",
                    "brand": "New Balance",
                    "model": "9060",
                    "title": "New Balance 9060 Sea Salt U9060MAC",
                    "sku": "U9060MAC",
                    "url": "https://www.bstn.com/eu_en/p/u9060mac",
                    "currency": "EUR",
                    "rawPrice": 105.0,
                    "buyPricePLN": 451.5,
                    "shippingPLN": 42.96,
                    "totalCostPLN": 494.46,
                    "marketMedianPLN": 740.0,
                    "bestNetProfitPLN": 190.0,
                    "bestRoiPct": 38.4,
                    "bestPlatformLabel": "Vinted PL",
                    "resellScore": 86,
                    "grade": "S",
                    "sizeTier": "HOT",
                    "sizesEU": ["42.5", "43", "44"],
                    "hotSizes": ["42.5", "43", "44"],
                    "antiFakeVerdict": "SAFE",
                    "antiFakeScore": 100,
                    "isRisky": False,
                    "antiFakeBlocked": False,
                }
            ],
            "arbitrage": [],
            "resellStats": {"topGems": 1, "antiFakeBlocked": 0},
            "health": {"green": 1, "yellow": 0, "red": 0, "totalStores": 1, "stores": []},
        }
        with tempfile.TemporaryDirectory() as tmp:
            idx_path = render_dashboard(snapshot, tmp)
            html = idx_path.read_text(encoding="utf-8")
            self.assertIn("PerelkiUiProWidgets", html)
            self.assertIn("PerelkiCapitalAllocator", html)
            self.assertIn("PerelkiHoldVsFlip", html)
            self.assertIn("PerelkiStoreSmokeMatrix", html)
            self.assertIn('"count":150', html)
            self.assertIn("id=\"tabBtnWatchlist\"", html)
            self.assertIn("id=\"tabBtnAllocator\"", html)
            self.assertIn("computeSniperCardEnrichment", html)
            self.assertNotIn("/*BENCHMARKS_DATA*/null", html)
            self.assertNotIn("/*PRO_ENGINES_JS*/", html)
            self.assertTrue((Path(tmp) / "quick_flip.html").exists())
            self.assertTrue((Path(tmp) / "data.json").exists())

    def test_node_ui_pro_widgets_suite_passes(self) -> None:
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        proc = subprocess.run(
            [node_bin, "--test", "tests/test_ui_pro_widgets.test.js"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node Pro UI tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )

    def test_zero_secrets_across_all_tracked_public_repo_files(self) -> None:
        git_bin = shutil.which("git")
        if not git_bin:
            self.skipTest("git not available")
        tracked = subprocess.check_output(
            [git_bin, "ls-files"],
            cwd=str(REPO_ROOT),
            text=True,
        ).splitlines()
        self.assertGreater(len(tracked), 50)
        findings: list[str] = []
        skip_suffixes = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".db", ".sqlite", ".woff", ".woff2"}
        for rel in tracked:
            p = REPO_ROOT / rel
            if not p.is_file() or p.suffix.lower() in skip_suffixes:
                continue
            if rel.startswith(".env") and rel != ".env.example":
                findings.append(f"Tracked .env file: {rel}")
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            for label, rx in SECRET_PATTERNS:
                if rx.search(text):
                    findings.append(f"{label} in {rel}")
        self.assertEqual(findings, [], msg="Secret leaks detected:\n" + "\n".join(findings))


if __name__ == "__main__":
    unittest.main()

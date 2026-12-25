"""Tests for Top 150 SKU Benchmarks (data/resell_benchmarks.json) and AG_RESELL_MARKET_BIBLE_2026.md."""
from __future__ import annotations

import json
import unittest
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS_PATH = REPO_ROOT / "data" / "resell_benchmarks.json"
BIBLE_PATH = REPO_ROOT / "AG_RESELL_MARKET_BIBLE_2026.md"
QUICK_FLIP_HTML_PATH = REPO_ROOT / "scanner" / "quick_flip.html"


class TestTop150BenchmarksAndBible2026(unittest.TestCase):
    """Verifies completeness, brand/silhouette coverage, SKU uniqueness, and Bible 2026 integrity."""

    def test_top150_brand_distribution_and_silhouette_coverage(self) -> None:
        data = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["count"], 150)
        models = data["models"]
        self.assertEqual(len(models), 150)

        expected_brands = {
            "Nike": 40,
            "Jordan": 32,
            "adidas": 30,
            "New Balance": 22,
            "Asics": 14,
            "Salomon": 12,
        }
        actual_counts = dict(Counter(m["brand"] for m in models))
        self.assertEqual(actual_counts, expected_brands)
        self.assertEqual(data["brands"], expected_brands)

        # Verify all requested key silhouettes across all 6 brands are covered
        model_names = [f"{m['brand']} {m['model']} {m['colorway']}".lower() for m in models]
        required_silhouettes = [
            "dunk low",
            "sb dunk low",
            "air force 1",
            "air max 95",
            "air max 97",
            "air max plus",
            "air max dn",
            "kobe",
            "vomero 5",
            "air jordan 1",
            "air jordan 3",
            "air jordan 4",
            "air jordan 5",
            "air jordan 11",
            "samba",
            "gazelle",
            "spezial",
            "campus 00s",
            "sl 72",
            "yeezy",
            "2002r",
            "9060",
            "1906",
            "990v6",
            "gel-kayano 14",
            "gel-nyc",
            "gt-2160",
            "xt-6",
            "acs pro",
        ]
        for sil in required_silhouettes:
            self.assertTrue(
                any(sil in name for name in model_names),
                msg=f"Missing required silhouette '{sil}' in Top 150 benchmarks",
            )

    def test_all_150_skus_and_alt_skus_are_globally_unique(self) -> None:
        data = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
        seen: dict[str, str] = {}
        for m in data["models"]:
            for raw in [m["sku"], *(m.get("alt_skus") or [])]:
                norm = "".join(ch for ch in raw.upper() if ch.isalnum())
                self.assertNotIn(
                    norm,
                    seen,
                    msg=f"Duplicate/colliding SKU {raw} in {m['id']} (already used in {seen.get(norm)})",
                )
                seen[norm] = m["id"]
        self.assertGreaterEqual(len(seen), 150)

    def test_bible_2026_contains_all_150_skus_and_all_6_brand_legit_check_checklists(self) -> None:
        self.assertTrue(BIBLE_PATH.exists(), "AG_RESELL_MARKET_BIBLE_2026.md must exist")
        bible = BIBLE_PATH.read_text(encoding="utf-8")
        data = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))

        # Every single one of the 150 SKUs must be documented in the Bible tables
        for m in data["models"]:
            self.assertIn(
                f"`{m['sku']}`",
                bible,
                msg=f"SKU {m['sku']} ({m['id']}) missing from AG_RESELL_MARKET_BIBLE_2026.md",
            )

        # Verify all 6 brand-specific Legit-Check checklist sections exist
        for heading in (
            "Checklista Legit-Check — Nike",
            "Checklista Legit-Check — Air Jordan",
            "Checklista Legit-Check — adidas & Yeezy",
            "Checklista Legit-Check — New Balance",
            "Checklista Legit-Check — Asics",
            "Checklista Legit-Check — Salomon",
        ):
            self.assertIn(heading, bible, msg=f"Missing section '{heading}' in AG_RESELL_MARKET_BIBLE_2026.md")

    def test_quick_flip_html_embeds_updated_top150_skus(self) -> None:
        self.assertTrue(QUICK_FLIP_HTML_PATH.exists(), "scanner/quick_flip.html must exist")
        html = QUICK_FLIP_HTML_PATH.read_text(encoding="utf-8")
        self.assertIn('"count":150', html)
        for sample_sku in ("FV4921-600", "DM7866-162", "B75571", "M990GL6", "1201A457-100", "L47450600"):
            self.assertIn(sample_sku, html, msg=f"New Top 150 SKU {sample_sku} missing from scanner/quick_flip.html")


if __name__ == "__main__":
    unittest.main()

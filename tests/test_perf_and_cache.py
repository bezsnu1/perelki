"""Testy optymalizacji wydajnosciowych: cache HTTP (304 / fresh_ttl),
podzial duzych domen w _fetch_all oraz ograniczenie zbednych zapytan do Vinted.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner import http as http_mod
from scanner import pipeline
from scanner.core.vinted import VintedChecker


class TestHttpCache(unittest.TestCase):
    def tearDown(self):
        http_mod.configure_cache(None)
        http_mod.reset_cache_stats()

    def test_fresh_ttl_and_304_revalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "http_cache.db")
            http_mod.configure_cache(db)
            http_mod.reset_cache_stats()

            calls = []
            def fake_once(url, timeout, accept_json, extra_headers=None):
                calls.append(dict(extra_headers or {}))
                if len(calls) == 1:
                    return 200, "<html>v1</html>", {"etag": '"abc123"', "last-modified": ""}
                return 304, "", {}

            with mock.patch.object(http_mod, "_get_curl_session", return_value=None),                  mock.patch.object(http_mod, "_fetch_once", side_effect=fake_once):
                st1, b1 = http_mod.fetch("https://shop.example/sale", fresh_ttl=3600.0)
                self.assertEqual((st1, b1), (200, "<html>v1</html>"))
                self.assertEqual(len(calls), 1)

                # Swiezy wpis w fresh_ttl -> zero zapytan sieciowych
                st2, b2 = http_mod.fetch("https://shop.example/sale", fresh_ttl=3600.0)
                self.assertEqual((st2, b2), (200, "<html>v1</html>"))
                self.assertEqual(len(calls), 1)

                # Rewalidacja warunkowa (fresh_ttl=0) -> If-None-Match + 304 -> cached body
                st3, b3 = http_mod.fetch("https://shop.example/sale", fresh_ttl=0.0)
                self.assertEqual((st3, b3), (200, "<html>v1</html>"))
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[1].get("If-None-Match"), '"abc123"')

            stats = http_mod.cache_stats()
            http_mod.configure_cache(None)
            self.assertEqual(stats["fresh_hits"], 1)
            self.assertEqual(stats["revalidated_304"], 1)


class TestDomainSplitAndVintedLimits(unittest.TestCase):
    def test_fetch_all_splits_large_domain_and_preserves_coverage(self):
        stores = [
            {"id": f"big_{i}", "url": f"https://bigshop.pl/sale-{i}", "connector": "html"}
            for i in range(6)
        ]
        with mock.patch.object(pipeline, "_fetch_store", side_effect=lambda s, fx: ([s["id"]], None)):
            res = pipeline._fetch_all(stores, {"PLN": 1.0}, interval=0.0, workers=4, domain_concurrency=2)
        self.assertEqual(len(res), 6)
        for i, (offers, prob, _secs) in enumerate(res):
            self.assertIsNone(prob)
            self.assertEqual(offers, [f"big_{i}"])

    def test_vinted_memory_first_skips_live_sku_when_model_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            vc = VintedChecker(os.path.join(tmp, "v.db"), max_queries=20, min_offers=3)
            try:
                vc._store("Nike Air Force 1 Low [shoes]", 240.0, 12)
                live_calls = []
                def fake_fetch(url, **kw):
                    live_calls.append(url)
                    return 200, ""
                with mock.patch("scanner.core.vinted.fetch", side_effect=fake_fetch):
                    res = vc.lookup("Nike", "Air Force 1 Low White", kind="shoes", style_code="CW2288-111")
                self.assertEqual(res, (240.0, 12))
                self.assertEqual(live_calls, [])
            finally:
                vc.close()

    def test_vinted_caps_live_attempts_per_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            vc = VintedChecker(os.path.join(tmp, "v.db"), max_queries=20, min_interval=0.0, min_offers=3)
            try:
                live_calls = []
                def fake_fetch(url, **kw):
                    live_calls.append(url)
                    return 200, "<html>brak ofert</html>"
                with mock.patch("scanner.core.vinted.fetch", side_effect=fake_fetch):
                    res = vc.lookup(
                        "Nike",
                        "Super Rare Obscure Model 9999 Edition",
                        kind="shoes",
                        extra=("Nike Rare Fallback",),
                        style_code="AB1234-999",
                    )
                self.assertIsNone(res)
                self.assertLessEqual(len(live_calls), 2)
            finally:
                vc.close()


if __name__ == "__main__":
    unittest.main()

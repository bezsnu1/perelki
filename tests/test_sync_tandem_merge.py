"""Testy bezpiecznego laczenia plikow danych w trybie mieszanym (serwer + laptop)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import sync_tandem as st


class SyncTandemMergeTests(unittest.TestCase):
    def test_vinted_prices_keeps_newer_and_unions_models(self):
        remote = {
            "version": 7,
            "updated_at": "2026-12-20T22:00:00Z",
            "count": 2,
            "entries": {
                "Nike Dunk [shoes]": {"price": 200.0, "offers": 20, "ts": 1000.0},
                "Sizeer Model [shoes]": {"price": 150.0, "offers": 10, "ts": 2000.0},
            },
        }
        local = {
            "version": 7,
            "updated_at": "2026-12-20T21:00:00Z",
            "count": 2,
            "entries": {
                "Nike Dunk [shoes]": {"price": 210.0, "offers": 25, "ts": 3000.0},
                "Server Only [top]": {"price": 80.0, "offers": 5, "ts": 1500.0},
            },
        }
        merged = st._merge_vinted_prices(local, remote)
        self.assertEqual(merged["count"], 3)
        self.assertEqual(merged["entries"]["Nike Dunk [shoes]"]["price"], 210.0)
        self.assertEqual(merged["entries"]["Sizeer Model [shoes]"]["price"], 150.0)
        self.assertEqual(merged["entries"]["Server Only [top]"]["price"], 80.0)

    def test_local_picks_keeps_fresh_remote_and_drops_expired(self):
        now = 100_000.0
        remote = {
            "generated_at": "2026-12-20T23:00:00+00:00",
            "active": [
                {"store_id": "sizeer", "url": "https://sizeer.pl/a", "profit_pln": 120, "_seen_at": now - 1800},
                {"store_id": "50style", "url": "https://50style.pl/old", "profit_pln": 200, "_seen_at": now - 30000},
            ],
            "code_deals": [],
            "bundles": [],
            "near_miss": [],
        }
        local = {
            "generated_at": "2026-12-20T23:25:00+00:00",
            "active": [
                {"store_id": "eu_shop", "url": "https://eu.shop/b", "profit_pln": 90},
            ],
            "code_deals": [],
            "bundles": [],
            "near_miss": [],
        }
        merged = st._merge_local_picks(local, remote, now=now)
        urls = [d["url"] for d in merged["active"]]
        self.assertEqual(urls, ["https://sizeer.pl/a", "https://eu.shop/b"])

    def test_sent_alerts_unions_and_prunes_old(self):
        now = 2_000_000.0
        remote = {"a": now - 100, "expired": now - 8 * 86400}
        local = {"b": now - 50, "a": now - 200}
        merged = st._merge_sent_alerts(local, remote, now=now)
        self.assertEqual(set(merged.keys()), {"a", "b"})
        self.assertEqual(merged["a"], now - 100)

    def test_scanner_brain_keeps_richer_remote(self):
        remote = {"summary": {"tracked_stores": 300, "gold_stores": 46}}
        local = {"summary": {"tracked_stores": 114, "gold_stores": 12}}
        self.assertEqual(st._merge_scanner_brain(local, remote), remote)

    def test_merge_sync_file_writes_merged_json(self):
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, "src.json")
            dp = os.path.join(td, "dep.json")
            with open(sp, "w", encoding="utf-8") as f:
                json.dump({"a": 2_000_000.0}, f)
            with open(dp, "w", encoding="utf-8") as f:
                json.dump({"b": 2_000_000.0}, f)
            ok = st.merge_sync_file("sent_alerts.json", sp, dp, now=2_000_010.0)
            self.assertTrue(ok)
            with open(dp, encoding="utf-8") as f:
                res = json.load(f)
            self.assertEqual(set(res.keys()), {"a", "b"})


if __name__ == "__main__":
    unittest.main()

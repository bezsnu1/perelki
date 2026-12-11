"""Regresja po bledzie FX z rozbudowy listy: sklep w walucie spoza
fallback_rates byl liczony jak PLN (fx.get(waluta, 1.0)). Kazda waluta
wystepujaca w stores.yaml / stores_local.yaml MUSI miec kurs zapasowy
w rules.yaml. Test nie wymaga sieci."""
import os
import sys
import unittest

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(rel: str):
    with open(os.path.join(BASE, rel), encoding="utf-8") as f:
        return yaml.safe_load(f)


class TestFxCoverage(unittest.TestCase):
    def test_every_store_currency_has_fallback_rate(self):
        fallback = _load("config/rules.yaml").get("fallback_rates", {})
        missing = []
        for fname in ("config/stores.yaml", "config/stores_local.yaml"):
            for s in _load(fname)["stores"]:
                cur = s.get("currency", "PLN")
                if cur not in fallback:
                    missing.append((fname, s.get("id"), cur))
        self.assertEqual(missing, [], f"waluty bez kursu zapasowego: {missing}")

    def test_fallback_rates_positive(self):
        for cur, rate in _load("config/rules.yaml")["fallback_rates"].items():
            self.assertGreater(rate, 0, f"kurs {cur} musi byc > 0")


if __name__ == "__main__":
    unittest.main()

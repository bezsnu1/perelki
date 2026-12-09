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


class TestFxCoverage(unittest.TestCase):
    def test_every_store_currency_has_fallback_rate(self):
        rules = yaml.safe_load(open(os.path.join(BASE, "config", "rules.yaml"), encoding="utf-8"))
        fallback = rules.get("fallback_rates", {})
        missing = []
        for fname in ("config/stores.yaml", "config/stores_local.yaml"):
            data = yaml.safe_load(open(os.path.join(BASE, fname), encoding="utf-8"))
            for s in data["stores"]:
                cur = s.get("currency", "PLN")
                if cur not in fallback:
                    missing.append((fname, s.get("id"), cur))
        self.assertEqual(missing, [], f"waluty bez kursu zapasowego: {missing}")

    def test_fallback_rates_positive(self):
        rules = yaml.safe_load(open(os.path.join(BASE, "config", "rules.yaml"), encoding="utf-8"))
        for cur, rate in rules["fallback_rates"].items():
            self.assertGreater(rate, 0, f"kurs {cur} musi byc > 0")


if __name__ == "__main__":
    unittest.main()

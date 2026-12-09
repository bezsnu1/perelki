"""Testy filtrów v3 - unittest (stdlib), bez pytest."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner.core.filters import classify, profit_pln
from scanner.models import Offer

RULES = {
    "min_profit_pln": 50.0, "min_resale_multiplier": 1.5,
    "max_price_pln": {"apparel": 150.0, "footwear": 200.0},
    "max_total_cost_pln": 250.0,
    "mega_deal_discount_pct": 60.0, "price_error_discount_pct": 65.0,
    "min_vinted_offers": 3,
}


def offer(price=100.0, orig=200.0, ship=10.0, cat="apparel", title="Nike Air Force 1"):
    return Offer(store_id="s1", store_name="S", title=title, brand="Nike",
                 url="https://example.com/x", price_pln=price,
                 original_price_pln=orig, shipping_pln=ship, category=cat)


class TestProfit(unittest.TestCase):
    def test_profit_after_costs(self):
        # Mediana Vinted 200 -> netto 180, koszt 110 -> zysk 70.
        self.assertEqual(profit_pln(offer(), 200.0), 70.0)

    def test_profit_too_small(self):
        self.assertEqual(profit_pln(offer(price=140.0, orig=200.0, ship=10.0), 200.0), 30.0)


class TestClassify(unittest.TestCase):
    def test_verified_resale(self):
        tier, profit, mult, ver, _ = classify(offer(), 200.0, 12, None, 0, "Nike Air Force 1", RULES, "local")
        self.assertEqual(tier, "VERIFIED")
        self.assertTrue(ver)
        self.assertEqual(profit, 70.0)

    def test_no_demand_no_alert(self):
        # Obscure model: 0 ofert na Vinted -> brak alertu mimo dobrej ceny.
        tier, _, _, _, note = classify(offer(), 200.0, 0, None, 0, "", RULES, "local")
        self.assertEqual(tier, "")
        self.assertIn("popyt", note)

    def test_two_vinted_offers_not_enough(self):
        tier, _, _, _, _ = classify(offer(), 200.0, 2, None, 0, "", RULES, "local")
        self.assertEqual(tier, "")

    def test_price_cap_rejects_expensive(self):
        tier, _, _, _, _ = classify(offer(price=300.0, orig=600.0), 500.0, 10, None, 0, "", RULES, "local")
        self.assertEqual(tier, "")

    def test_price_error_without_vinted(self):
        # -75% z popularnym modelem z watchlisty = PRICE_ERROR do sprawdzenia.
        o = offer(price=50.0, orig=200.0)  # -75%
        tier, _, _, ver, _ = classify(o, None, 0, None, 0, "Nike Air Force 1", RULES, "cloud")
        self.assertEqual(tier, "PRICE_ERROR")
        self.assertFalse(ver)  # do sprawdzenia

    def test_price_error_without_demand_rejected(self):
        # -75% na niepopularnym modelu bez popytu (brak Vinted, brak rynku)
        # to nie okazja, tylko wyprzedaz martwego towaru - test na zywo
        # 9.12.2026: 8 z 9 deali to byly takie "bledy" -80-88%.
        o = offer(price=50.0, orig=200.0, title="Nike Goalkeeper Jersey")
        tier, _, _, _, _ = classify(o, None, 0, None, 0, "", RULES, "cloud")
        self.assertEqual(tier, "")

    def test_price_error_with_market_median(self):
        # -75% + ten sam produkt drozszy w >=2 innych sklepach = PRICE_ERROR.
        o = offer(price=50.0, orig=200.0)
        tier, _, _, _, _ = classify(o, None, 0, 180.0, 2, "", RULES, "cloud")
        self.assertEqual(tier, "PRICE_ERROR")

    def test_market_tier_only_local_without_vinted(self):
        # Chmura wysyla tylko bledy cenowe i mega okazje (zasada wlasciciela).
        tier, _, _, _, _ = classify(offer(), None, 0, 220.0, 4, "", RULES, "cloud")
        self.assertEqual(tier, "")
        tier, profit, _, ver, _ = classify(offer(), None, 0, 220.0, 4, "", RULES, "local")
        self.assertEqual(tier, "MARKET")
        self.assertFalse(ver)

    def test_no_verification_no_alert(self):
        tier, _, _, _, _ = classify(offer(), None, 0, None, 0, "", RULES, "cloud")
        self.assertEqual(tier, "")


if __name__ == "__main__":
    unittest.main()

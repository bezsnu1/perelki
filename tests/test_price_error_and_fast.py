"""Testy obejscia limitu ceny dla duzych bledow cenowych i trybu --fast."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner.core.filters import (
    classify,
    classify_silent_anomaly,
    is_high_ticket_price_error,
    is_silent_price_anomaly_candidate,
)
from scanner.models import Offer

RULES = {
    "min_profit_pln": 50.0,
    "min_resale_multiplier": 1.5,
    "max_price_pln": {"apparel": 150.0, "footwear": 200.0},
    "max_total_cost_pln": 250.0,
    "mega_deal_discount_pct": 60.0,
    "price_error_discount_pct": 80.0,
    "price_error_bypass_min_discount_pct": 75.0,
    "price_error_max_price_pln": {"apparel": 450.0, "footwear": 500.0},
    "price_error_max_total_cost_pln": 550.0,
    "min_vinted_offers": 3,
    "silent_error_min_market_discount_pct": 50.0,
    "silent_error_price_error_discount_pct": 65.0,
    "silent_error_min_vinted_multiplier": 1.8,
}


class TestHighTicketPriceError(unittest.TestCase):
    def test_high_ticket_80pct_jacket_passes(self):
        # Kurtka 1400 zl -> 260 zl (-81.4%) z Vinted 750 zl -> VERIFIED
        o = Offer(
            store_id="s1", store_name="S", title="The North Face Nuptse 1996",
            brand="The North Face", url="https://example.com/nuptse",
            price_pln=260.0, original_price_pln=1400.0, shipping_pln=20.0,
            category="apparel",
        )
        self.assertTrue(is_high_ticket_price_error(o, RULES))
        tier, profit, mult, ver, _ = classify(
            o, 750.0, 12, None, 0, "The North Face Nuptse", RULES, "local"
        )
        self.assertEqual(tier, "VERIFIED")
        self.assertTrue(ver)
        self.assertGreater(profit, 350.0)

    def test_high_ticket_82pct_cloud_price_error_passes(self):
        o = Offer(
            store_id="s1", store_name="S", title="Air Jordan 4 Retro",
            brand="Jordan", url="https://example.com/aj4",
            price_pln=240.0, original_price_pln=1300.0, shipping_pln=30.0,
            category="footwear",
        )
        tier, _, _, ver, _ = classify(
            o, None, 0, 950.0, 3, "Air Jordan 4", RULES, "cloud"
        )
        self.assertEqual(tier, "PRICE_ERROR")
        self.assertFalse(ver)

    def test_normal_50pct_expensive_still_rejected(self):
        # Zwykla przecena -50% (300 zl z 600 zl) nadal odrzucona przez limit ceny
        o = Offer(
            store_id="s1", store_name="S", title="Nike Dunk Low",
            brand="Nike", url="https://example.com/dunk",
            price_pln=300.0, original_price_pln=600.0, shipping_pln=15.0,
            category="footwear",
        )
        self.assertFalse(is_high_ticket_price_error(o, RULES))
        tier, _, _, _, note = classify(o, 550.0, 10, None, 0, "Nike Dunk Low", RULES, "local")
        self.assertEqual(tier, "")
        self.assertIn("limitu", note)

    def test_silent_high_ticket_anomaly_passes(self):
        # 0% metki przeceny, ale cena 280 zl vs mediana 3 sklepow 980 zl (-71.4%)
        o = Offer(
            store_id="s1", store_name="S", title="Carhartt WIP Detroit Jacket",
            brand="Carhartt WIP", url="https://example.com/detroit",
            price_pln=280.0, original_price_pln=280.0, shipping_pln=20.0,
            category="apparel",
        )
        self.assertTrue(is_silent_price_anomaly_candidate(o, 980.0, 3, "Carhartt WIP", RULES))
        tier, profit, mult, ver, _ = classify_silent_anomaly(
            o, None, 0, 980.0, 3, "Carhartt WIP", RULES, "cloud"
        )
        self.assertEqual(tier, "PRICE_ERROR")
        self.assertGreater(profit, 500.0)


if __name__ == "__main__":
    unittest.main()

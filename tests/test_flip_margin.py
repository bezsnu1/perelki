import unittest

from scanner.flip_margin import margin
from scanner.resell_engine import calculate_profit


class SingleMarginTests(unittest.TestCase):
    def test_full_delivery_and_threshold(self):
        d = dict(price=100, fee=20, free=200, basket_fee=0, resell_gross_pln=200, domain="outlet.pl")
        self.assertEqual(margin(d), dict(cost=120, net=61, stress_net=32.8, stress_roi=27.3,
                                        stress_sell=170, break_even=135.11))
        self.assertEqual(margin(dict(d, price=200))["cost"], 200)
        self.assertEqual(margin(dict(d, price=199.99))["cost"], 219.99)

    def test_condition_once_and_foreign_cost(self):
        d = dict(price=100, fee=20, currency="EUR", domain="outlet.de", shoe=True,
                 condition_grade="NO_BOX", resell_base_pln=200)
        m = margin(d)
        self.assertEqual(m, margin(dict(d, resell_gross_pln=170)))
        self.assertEqual(m["stress_sell"], 144.50)
        self.assertEqual(m["cost"], 121.50)
        self.assertEqual(m["stress_net"], 1.33)
        for diff in (0, -0.01):
            pnl = calculate_profit(100, m["break_even"] + diff, inbound_shipping_pln=20,
                                   currency="EUR", domain="outlet.de", is_shoe=True)
            self.assertEqual(pnl["net_profit_pln"], diff)

    def test_no_phantom_profit(self):
        for value in (None, 0, -10, float("nan"), float("inf"), "abc", True):
            with self.subTest(value=value):
                self.assertEqual(margin(dict(price=value, resell_gross_pln=500))["stress_net"], 0)
                self.assertLessEqual(margin(dict(price=100, resell_gross_pln=value))["net"], 0)
        self.assertEqual(margin(dict(price=100, shipping_unknown=True))["cost"], 114)
        self.assertEqual(margin(dict(price=100, source_type="rss"))["cost"], 115)

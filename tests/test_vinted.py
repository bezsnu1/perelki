"""Testy parsowania cen Vinted + dedup alertow."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner.core.vinted import VintedChecker, parse_catalog_pln_prices
from scanner.models import Deal, Offer
from scanner.storage.db import Store


class TestVintedParse(unittest.TestCase):
    def test_prices_extracted(self):
        html = "".join(
            f'<span data-testid="product-item-id-{i}--price-text">{p} zł</span>'
            for i, p in enumerate(["38,99", "49,00", "179,00"]))
        self.assertEqual(parse_catalog_pln_prices(html), [38.99, 49.0, 179.0])

    def test_same_price_kept_per_listing(self):
        html = "".join(
            f'<span data-testid="product-item-id-{i}--price-text">38,99 zł</span>'
            for i in range(3))
        self.assertEqual(len(parse_catalog_pln_prices(html)), 3)

    def test_no_prices(self):
        self.assertEqual(parse_catalog_pln_prices("<html>nic tu nie ma</html>"), [])


class TestDedup(unittest.TestCase):
    def test_dedup_7_days(self):
        with tempfile.TemporaryDirectory() as d:
            db = Store(os.path.join(d, "t.db"))
            key = Store.key("s1", "Nike Air Force 1", 99.0)
            self.assertFalse(db.already_sent(key, 7))
            db.mark_sent(key)
            self.assertTrue(db.already_sent(key, 7))
            self.assertFalse(db.already_sent(Store.key("s1", "Inny model", 99.0), 7))
            db.close()

    def test_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            db = Store(os.path.join(d, "t.db"))
            self.assertFalse(db.in_cooldown("s1"))
            db.set_cooldown("s1", 12.0)
            self.assertTrue(db.in_cooldown("s1"))
            db.close()


class TestEnrich(unittest.TestCase):
    """enrich() ma pytać Vinted po marce + tytule (nie po wewnętrznym SKU
    sklepu) i najpierw sprawdzać watchlistę / największe zniżki."""

    def _deal(self, title, brand, price, orig, wl="", sku="XYZ-123-INTERNAL"):
        o = Offer(store_id="s1", store_name="Test", title=title, brand=brand,
                  url="https://example.com/x", price_pln=price,
                  original_price_pln=orig, sku=sku)
        return Deal(offer=o, watchlist_match=wl)

    def test_queries_use_brand_and_title_not_sku(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=10)
            seen = []
            vc.get_prices = lambda q: seen.append(q) or (150.0, 5)
            cands = [self._deal("Air Force 1 Low White", "Nike", 99.0, 199.0, wl="Nike Air Force 1")]
            self.assertEqual(vc.enrich(cands), 1)
            self.assertEqual(seen, ["Nike Air Force 1 Low White"])
            self.assertNotIn("XYZ-123-INTERNAL", seen[0])
            vc.close()

    def test_watchlist_first_despite_lower_price(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=1)
            seen = []
            vc.get_prices = lambda q: seen.append(q) or (150.0, 5)
            cheap = self._deal("Nike Random Runner", "Nike", 50.0, 200.0)
            wl = self._deal("Air Force 1 Low", "Nike", 120.0, 200.0, wl="Nike Air Force 1")
            try:
                vc.enrich([cheap, wl])
                # Limit zapytan pilnuje teraz get_prices (tu podmienione),
                # wiec sprawdzamy kolejnosc: watchlista idzie pierwsza.
                self.assertEqual(seen[0], "Nike Air Force 1 Low")
            finally:
                vc.close()

    def test_limit_stops_network_but_cache_still_used(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=0)
            try:
                vc._store("Nike Air Force 1 Low", 210.0, 12)
                a = self._deal("Nike Random Runner", "Nike", 50.0, 200.0)
                b = self._deal("Air Force 1 Low", "Nike", 120.0, 200.0)
                self.assertEqual(vc.enrich([a, b]), 1)  # bez sieci, tylko cache
                self.assertEqual((b.vinted_median_pln, b.vinted_offers), (210.0, 12))
                self.assertIsNone(a.vinted_median_pln)
            finally:
                vc.close()


if __name__ == "__main__":
    unittest.main()

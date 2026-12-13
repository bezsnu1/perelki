"""Testy radaru cichych bledow cenowych (0% znizki) oraz parsera Foot Locker PL."""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import yaml
from scanner.connectors import html as html_conn
from scanner.core import filters as F
from scanner.models import Offer


def _rules():
    with open(os.path.join(BASE, "config", "rules.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _offer(title="adidas Firebird Track Top", brand="adidas", price=89.0, orig=None,
           shipping=20.0, category="apparel"):
    return Offer(
        store_id="footlocker_pl_m_clothing",
        store_name="Foot Locker PL",
        title=title,
        brand=brand,
        url="https://www.footlocker.pl/en/product/adidas-firebird/317373058363.html",
        price_pln=price,
        original_price_pln=orig,
        currency="PLN",
        raw_price=price,
        shipping_pln=shipping,
        category=category,
    )


class SilentPriceErrorTest(unittest.TestCase):
    def setUp(self):
        self.rules = _rules()

    def test_silent_error_caught_by_vinted(self):
        # Bluza za 89 zl (0% znizki, wysylka 20 zl -> 109 zl) przy Vinted P25 = 220 zl
        o = _offer(price=89.0, orig=None, shipping=20.0)
        self.assertEqual(o.discount_pct, 0.0)
        self.assertTrue(F.is_silent_price_anomaly_candidate(o, None, 0, "adidas Firebird", self.rules))
        tier, prof, mult, ver, note = F.classify_silent_anomaly(
            o, vinted_median=220.0, vinted_offers=12,
            market_median=349.0, market_stores=3,
            watchlist_match="adidas Firebird", rules=self.rules, mode="local",
        )
        self.assertEqual(tier, "VERIFIED")
        self.assertTrue(ver)
        self.assertGreaterEqual(prof, 50.0)
        self.assertGreaterEqual(mult, 1.8)
        self.assertIn("0% znizki", note)

    def test_silent_error_caught_by_market_without_vinted(self):
        # 85 zl + 20 zl = 105 zl, inne sklepy maja mediane 350 zl (-75.7%)
        o = _offer(price=85.0, orig=None, shipping=20.0)
        self.assertTrue(F.is_silent_price_anomaly_candidate(o, 350.0, 2, "", self.rules))
        tier, prof, mult, ver, note = F.classify_silent_anomaly(
            o, vinted_median=None, vinted_offers=0,
            market_median=350.0, market_stores=2,
            watchlist_match="", rules=self.rules, mode="cloud",
        )
        self.assertEqual(tier, "PRICE_ERROR")
        self.assertFalse(ver)
        self.assertGreaterEqual(prof, 200.0)
        self.assertIn("0% znizki", note)

    def test_normal_zero_discount_product_is_rejected(self):
        # Zwykla koszulka za 99 zl (0% znizki), rynek 119 zl, Vinted 115 zl -> ODRZUCIC
        o = _offer(title="adidas Essentials T-Shirt", price=99.0, orig=None, shipping=20.0)
        self.assertFalse(F.is_silent_price_anomaly_candidate(o, 119.0, 3, "", self.rules))
        tier, _, _, _, _ = F.classify_silent_anomaly(
            o, vinted_median=115.0, vinted_offers=10,
            market_median=119.0, market_stores=3,
            watchlist_match="", rules=self.rules, mode="local",
        )
        self.assertEqual(tier, "")

    def test_zero_discount_without_external_proof_is_rejected(self):
        # Nawet model z Watchlisty bez potwierdzenia Vinted ani >=2 sklepow nie przechodzi
        o = _offer(price=89.0, orig=None, shipping=20.0)
        tier, _, _, _, _ = F.classify_silent_anomaly(
            o, vinted_median=None, vinted_offers=0,
            market_median=None, market_stores=0,
            watchlist_match="adidas Firebird", rules=self.rules, mode="cloud",
        )
        self.assertEqual(tier, "")


class FootLockerParserTest(unittest.TestCase):
    def test_parses_regular_and_sale_cards(self):
        html_snippet = """
        <a href="/en/product/adidas-firebird-suede-track-top-men-track-tops/317373058363.html">
          <span class="font-body-medium text-woodsmoke">adidas Firebird Suede Track Top</span>
          <span class="font-label-xs mt-2 text-emperor">Men Track Tops</span>
          <div class="ProductPrice" data-testid="ProductPrice">
            <span class="font-medium">zł 89,00</span>
          </div>
        </a>
        <a href="/en/product/nike-club-men-t-shirts/317660288621.html">
          <span class="font-body-medium text-woodsmoke">Nike Club</span>
          <span class="font-label-xs mt-2 text-emperor">Men T-Shirts</span>
          <div class="ProductPrice" data-testid="ProductPrice">
            <span data-testid="Sale">
              <span class="sr-only">This item is on sale. Price dropped from zł 149,00 to zł 60,00</span>
            </span>
          </div>
        </a>
        """
        store = {
            "id": "footlocker_pl_m_clothing",
            "name": "Foot Locker PL",
            "url": "https://www.footlocker.pl/en/category/men/clothing.html",
            "currency": "PLN",
            "shipping_to_pl": 20.0,
        }
        offers = html_conn.parse_page(html_snippet, store, {"PLN": 1.0})
        self.assertEqual(len(offers), 2)
        fb = [o for o in offers if "Firebird" in o.title][0]
        self.assertEqual(fb.price_pln, 89.0)
        self.assertIsNone(fb.original_price_pln)
        self.assertEqual(fb.discount_pct, 0.0)
        self.assertEqual(fb.sku, "317373058363")
        nk = [o for o in offers if "Nike" in o.title][0]
        self.assertEqual(nk.price_pln, 60.0)
        self.assertEqual(nk.original_price_pln, 149.0)
        self.assertGreater(nk.discount_pct, 55.0)


if __name__ == "__main__":
    unittest.main()

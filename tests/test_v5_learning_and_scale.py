"""Testy v5: Samouczacy sie Mozg Skanera (ScannerBrain), skalowanie do 200+ zrodel,
ochrona waluty Shopify Markets (/cart.js), wyszukiwanie Vinted po SKU z title_hint,
deduplikacja ofert i paczek 2x UE na poziomie domeny oraz nowe funkcje Kokpitu.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner import pipeline as P
from scanner import sitegen as S
from scanner.connectors import html as html_conn
from scanner.connectors import shopify as shopify_conn
from scanner.core.learning import ScannerBrain
from scanner.core.vinted import VintedChecker, match_score, query_variants
from scanner.models import Deal, Offer


class ScannerBrainLearningTest(unittest.TestCase):
    def test_store_scoring_tiers_depth_and_cloud_throttling(self):
        with tempfile.TemporaryDirectory() as tmp:
            bp = os.path.join(tmp, "scanner_brain.json")
            brain = ScannerBrain(bp, persist=True)
            # 1. Sklep, ktory dal okazje -> awansuje do 'gold' i dostaje glebsze stronicowanie
            brain.record_store_run(
                "asphalt_nike", status="ok", offers=120, discounted=120,
                candidates=15, deals=2, bundles=1, near_miss=3, seconds=1.2, now=1000.0,
            )
            self.assertEqual(brain.store_entry("asphalt_nike")["tier"], "gold")
            prep = brain.prepare_store({"id": "asphalt_nike", "connector": "shopify", "url": "https://a.de", "max_pages": 2})
            self.assertEqual(prep["max_pages"], 3)

            # 2. Sklep trwale pusty (6x empty po probie auto-naprawy) -> 'cold', max_pages=1, w chmurze co 6h
            brain.mark_heal_tried("dead_shop", now=1000.0)
            for i in range(6):
                brain.record_store_run(
                    "dead_shop", status="empty", offers=0, discounted=0,
                    candidates=0, deals=0, bundles=0, near_miss=0, seconds=0.5, now=1000.0 + i * 60,
                )
            self.assertEqual(brain.store_entry("dead_shop")["tier"], "cold")
            prep_cold = brain.prepare_store({"id": "dead_shop", "connector": "shopify", "url": "https://d.de", "max_pages": 3})
            self.assertEqual(prep_cold["max_pages"], 1)
            self.assertFalse(brain.should_scan({"id": "dead_shop"}, mode="cloud", now=2000.0))
            self.assertTrue(brain.should_scan({"id": "dead_shop"}, mode="cloud", now=1000.0 + 7 * 3600))
            self.assertTrue(brain.should_scan({"id": "dead_shop"}, mode="local", now=2000.0))

            brain.save()
            reloaded = ScannerBrain(bp, persist=False)
            self.assertEqual(reloaded.summary()["gold_stores"], 1)
            self.assertEqual(reloaded.summary()["cold_throttled"], 1)

    def test_auto_heal_shopify_discovers_renamed_sale_collection(self):
        brain = ScannerBrain(None, persist=False)
        store = {
            "id": "tenue_sale", "name": "Tenue", "url": "https://tenuedenimes.com",
            "connector": "shopify", "currency": "EUR", "shipping_to_pl": 15.0,
        }
        collections_payload = json.dumps({
            "collections": [
                {"handle": "new-arrivals", "title": "New Arrivals", "products_count": 120},
                {"handle": "end-of-season-sale-1", "title": "End of Season Sale", "products_count": 70},
            ]
        })
        products_payload = json.dumps({
            "products": [{
                "title": "Nike Air Max 90", "vendor": "Nike", "handle": "am90", "product_type": "Shoes",
                "variants": [{"title": "42", "price": "79.00", "compare_at_price": "159.00", "available": True}],
            }]
        })

        def fake_fetch(url, *a, **k):
            if "collections.json" in url:
                return 200, collections_payload
            if "end-of-season-sale-1/products.json" in url:
                return 200, products_payload
            return 200, '{"products":[]}'

        with mock.patch("scanner.core.learning.fetch", fake_fetch):
            offs, healed_url = brain.auto_heal_shopify(store, {"EUR": 4.3, "PLN": 1.0}, shopify_conn)
        self.assertEqual(len(offs), 1)
        self.assertEqual(healed_url, "https://tenuedenimes.com/collections/end-of-season-sale-1")

    def test_rising_model_learning_and_matching(self):
        brain = ScannerBrain(None, persist=False)
        brain.learn_rising_model(
            brand="Salomon", query="Salomon ACS Pro [shoes]", category="footwear",
            median_pln=420.0, offers=19, already_on_watchlist=False,
        )
        self.assertEqual(
            brain.match_rising_model("Buty Salomon ACS Pro Gore-Tex Black", "Salomon", "footwear"),
            "Salomon ACS Pro",
        )
        # Nie dopasowuje innej marki ani odziezy
        self.assertEqual(brain.match_rising_model("Koszulka Salomon ACS Pro", "Salomon", "apparel"), "")


class VintedSkuAndMemoryPrecisionTest(unittest.TestCase):
    def test_sku_query_matches_description_indexed_listings_via_title_hint(self):
        # Vinted znalazl ogloszenie po kodzie B75806 w opisie, ale tytul ogloszenia to samo 'adidas Samba OG'
        item_ok = {"title": "Nowe buty adidas Samba OG r 42", "brand": "adidas",
                   "condition": "Nowy z metką", "size": "42", "price": 280.0}
        item_wrong_model = {"title": "Nowe buty adidas Gazelle Indoor r 42", "brand": "adidas",
                            "condition": "Nowy z metką", "size": "42", "price": 280.0}
        item_used = {"title": "Buty adidas Samba OG B75806", "brand": "adidas",
                     "condition": "Bardzo dobry", "size": "42", "price": 150.0}

        self.assertIsNone(match_score(item_ok, "adidas B75806", "shoes", only_new=True))
        self.assertIsNotNone(match_score(item_ok, "adidas B75806", "shoes", only_new=True,
                                         title_hint="adidas Samba OG"))
        self.assertIsNone(match_score(item_wrong_model, "adidas B75806", "shoes", only_new=True,
                                      title_hint="adidas Samba OG"))
        self.assertIsNone(match_score(item_used, "adidas B75806", "shoes", only_new=True,
                                      title_hint="adidas Samba OG"))

    def test_enrich_passes_style_code_and_deduplicates_identical_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = ScannerBrain(None, persist=False)
            vc = VintedChecker(os.path.join(tmp, "v.db"), mode="local", max_queries=10, brain=brain)
            called = []

            def fake_gp(q, kind=""):
                called.append(q)
                if q == "Nike CW2288-111":
                    return (310.0, 14)
                return (None, 0)

            vc.get_prices = fake_gp
            try:
                c1 = Deal(offer=Offer("s1", "A", "Nike Air Force 1 '07", "Nike", "https://a/1",
                                      180.0, 499.0, category="footwear", sku="CW2288-111"))
                c2 = Deal(offer=Offer("s2", "B", "Nike Air Force 1 '07", "Nike", "https://b/1",
                                      185.0, 499.0, category="footwear", sku="CW2288-111"))
                self.assertEqual(vc.enrich([c1, c2]), 2)
                self.assertEqual(called, ["Nike CW2288-111"])  # tylko 1 zapytanie dla obu sklepow!
                self.assertEqual(c1.vinted_median_pln, 310.0)
                self.assertEqual(c2.vinted_median_pln, 310.0)
                self.assertEqual(vc.stats["sku_hits"], 1)
                self.assertIn("nike cw2288 111", brain.rising_models)
            finally:
                vc.close()

    def test_numeric_model_variant_rescues_long_workwear_titles(self):
        v = query_variants("Dickies", "Dickies 874 Original Flex Work Pant Black")
        self.assertIn("Dickies 874", v)


class ShopifyMarketsCurrencyAndNewParsersTest(unittest.TestCase):
    def test_shopify_cart_currency_protects_against_eur_pln_mismatch(self):
        store = {"id": "urb", "name": "Urbanstar (IT/UE)", "url": "https://urbanstaroma.com/collections/sale",
                 "currency": "EUR", "shipping_to_pl": 13.0}
        prods = [{
            "title": "Nike Air Max 1", "vendor": "Nike", "handle": "am1", "product_type": "Shoes",
            "variants": [{"title": "43", "price": "430.00", "compare_at_price": "690.00", "available": True}],
        }]
        fx = {"PLN": 1.0, "EUR": 4.30}
        # Polski IP: /products.json zwrocil juz przeliczone 430 PLN, ale wysylka w configu jest w EUR (13 EUR = 55.90 zl)
        offs_pl = shopify_conn.parse_products(prods, store, fx, "https://urbanstaroma.com", price_currency="PLN")
        self.assertEqual(offs_pl[0].price_pln, 430.0)
        self.assertEqual(offs_pl[0].shipping_pln, 55.9)
        # Chmura (IP zagraniczne): /products.json zwraca 100 EUR -> 430 PLN
        prods[0]["variants"][0]["price"] = "100.00"
        prods[0]["variants"][0]["compare_at_price"] = "160.00"
        offs_eu = shopify_conn.parse_products(prods, store, fx, "https://urbanstaroma.com", price_currency="EUR")
        self.assertEqual(offs_eu[0].price_pln, 430.0)
        self.assertEqual(offs_eu[0].shipping_pln, 55.9)

    def test_streetstyle24_data_qa_and_shoper_tile_parsers(self):
        qa_html = """
        <div data-qa-product_id="3245" class="listItem">
          <a href="/buty-meskie-nike-air-force-1-07-cw2288-111">
            <img src="data:image/svg+xml,..." />
            <img src="https://streetstyle24.pl/pic/af1.jpg" />
            <h3 data-qa-product_name="Buty męskie Nike Air Force 1 '07 CW2288-111">Buty męskie Nike Air Force 1 '07</h3>
          </a>
          <div data-qa-product_price="299.99"><del data-qa-product_base_gross_price="549.99"></del></div>
        </div>
        """
        st = {"id": "ss24", "name": "StreetStyle24", "url": "https://streetstyle24.pl/outlet", "currency": "PLN", "shipping_to_pl": 11.99}
        offs = html_conn.parse_page(qa_html, st, {"PLN": 1.0})
        self.assertEqual(len(offs), 1)
        self.assertEqual((offs[0].brand, offs[0].price_pln, offs[0].original_price_pln), ("Nike", 299.99, 549.99))

        tile_html = """
        <product-tile product-id="99" name="Sneakersy męskie New Balance ML574EVG"
                      price="249" producer="New Balance" category="buty męskie" currency="PLN">
          <a href="/pl/p/New-Balance-574/99"><img src="/img/nb574.jpg"></a>
          <div class="product-tile__price">
            <span class="price__value price__value_special">249,00 zł</span>
          </div>
          <div class="product-tile__regular-price">
            <span class="price__value price__value_inactive">449,90 zł</span>
          </div>
        </product-tile>
        """
        st2 = {"id": "rs", "name": "Royal", "url": "https://royal-shop.pl/pl/promotions", "currency": "PLN", "shipping_to_pl": 12.99}
        offs2 = html_conn.parse_page(tile_html, st2, {"PLN": 1.0})
        self.assertEqual(len(offs2), 1)
        self.assertEqual((offs2[0].brand, offs2[0].price_pln, offs2[0].original_price_pln), ("New Balance", 249.0, 449.9))


class DomainDedupAndCockpitV5Test(unittest.TestCase):
    def test_domain_dedup_prevents_multi_feed_duplicates_but_keeps_colorways(self):
        o_feed1 = Offer("sizeer_wyp", "Sizeer", "Nike Dunk Low", "Nike",
                        "https://sklep.sizeer.com/nike-dunk-low-dd1391-100?utm=1", 239.99, 499.99)
        o_feed2 = Offer("sizeer_nike", "Sizeer Nike", "Nike Dunk Low", "Nike",
                        "https://sklep.sizeer.com/nike-dunk-low-dd1391-100", 239.99, 499.99)
        o_color2 = Offer("sizeer_nike", "Sizeer Nike", "Nike Dunk Low", "Nike",
                         "https://sklep.sizeer.com/nike-dunk-low-cw1590-100", 239.99, 499.99)
        self.assertEqual(P._offer_dedup_key(o_feed1), P._offer_dedup_key(o_feed2))
        self.assertNotEqual(P._offer_dedup_key(o_feed1), P._offer_dedup_key(o_color2))

    def test_cockpit_renders_brain_bar_top3_calc_attrs_import_and_rising_badge(self):
        d = {
            "tier": "VERIFIED", "verified": True, "store": "Asphaltgold (DE/UE)", "store_id": "asphaltgold_nike_sale",
            "title": "Salomon ACS Pro", "brand": "Salomon", "category": "footwear",
            "url": "https://www.asphaltgold.com/products/acs-pro", "price_pln": 195.0, "original_price_pln": 650.0,
            "discount_pct": 70.0, "shipping_pln": 38.0, "total_cost_pln": 233.0,
            "vinted_median_pln": 410.0, "vinted_offers": 18, "vinted_source": "live_sku",
            "profit_pln": 136.0, "multiplier": 1.76, "sizes": ["42", "43"],
            "size_status": "good", "return_risk": "srednie (DE/CZ)",
            "fresh_drop": True, "prev_price_pln": 260.0, "sku": "L47179800",
            "rising_match": "Salomon ACS Pro",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = S.render(
                [d], tmp, "2026-12-11T23:50:00Z",
                price_book={"count": 110, "updated_at": "2026-12-11T23:45:00Z"},
                brain_summary={"gold_stores": 5, "healed_stores": 2, "rising_models": 4, "learned_aliases": 9},
                store_scores={"asphaltgold_nike_sale": {"tier": "gold", "deals_total": 3, "yield_score": 88.0}},
            )
            with open(path, encoding="utf-8") as fh:
                html_out = fh.read()
        self.assertIn("Mózg skanera (uczenie 24/7):", html_out)
        self.assertIn("Trend Vinted: Salomon ACS Pro", html_out)
        self.assertIn('id="tr-import"', html_out)
        self.assertIn('id="f-drop"', html_out)
        self.assertIn('data-shop-filter="gold"', html_out)
        self.assertIn("★ Top źródło", html_out)
        # Top 3 karta .feat ma teraz atrybuty kalkulatora i odznaki
        self.assertIn('class="feat" data-price="195.00"', html_out)


    def test_hidden_kids_url_slug_and_us5_extreme_size_filtered(self):
        from scanner.core import matching as M
        bl = M.compile_blacklist(["dziec", "niemowl", "maluch"], ["gs", "td"])
        self.assertEqual(
            M.junk_reason("NIKE FORCE 1 LOW EASYON", "", bl,
                          "https://50style.pl/nike-force-1-low-easyon-dla-malych-dzieci-buty-fn0237"),
            "dziec",
        )
        self.assertEqual(
            M.junk_reason("CONVERSE CHUCK TAYLOR", "", bl,
                          "https://50style.pl/converse-dla-maluchow-i-niemowlat-7j256c"),
            "niemowl",
        )
        self.assertEqual(
            M.junk_reason("Nike Air Force 1 Low", "", bl,
                          "https://50style.pl/nike-air-force-1-07-meskie-buty-cw2288-111"),
            "",
        )
        self.assertEqual(M.size_liquidity(["Sail/White / US 5"], "footwear"), "extreme")


if __name__ == "__main__":
    unittest.main()

"""Testy regresyjne na realne falszywe okazje z sent_alerts.json i scanner_brain.json."""
import json
import os
import tempfile
import unittest
import yaml

from scanner.connectors import html as html_conn
from scanner.core import learning as L
from scanner.core import matching as M
from scanner.core import vinted as V
from scanner.models import Offer

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(BASE, "config", "rules.yaml"), encoding="utf-8") as _f:
    RULES = yaml.safe_load(_f)
BLACKLIST = M.compile_blacklist(
    RULES.get("blacklist_substrings", []),
    RULES.get("blacklist_words", []),
    RULES.get("blacklist_exceptions", []),
)


class KidsAndSizesRegressionTest(unittest.TestCase):
    def test_kids_bp_and_url_slugs_rejected(self):
        # Realny przypadek ze scanner_brain.json: "Nike DUNK LOW BP [shoes]" -> "Nike Dunk Low"
        self.assertTrue(M.junk_reason("Nike DUNK LOW BP", "", BLACKLIST))
        self.assertTrue(M.junk_reason("Nike Air Force 1 BT", "", BLACKLIST))
        self.assertTrue(M.junk_reason("Nike Sportswear Club YTH Hoodie", "", BLACKLIST))
        self.assertTrue(M.junk_reason("Nike Dunk Low", "", BLACKLIST, "https://shop.eu/products/nike-dunk-low-gs-cw1590-100"))
        self.assertTrue(M.junk_reason("Nike Dunk Low", "", BLACKLIST, "https://shop.eu/products/nike-dunk-low-bp-314193"))
        # Prawdziwe perelki dorosle musza przejsc
        self.assertEqual(M.junk_reason("Nike Dunk Low Black Toe", "", BLACKLIST, "https://shop.eu/products/nike-dunk-low-hq3483-104"), "")

    def test_kids_sizes_extended_without_cutting_adult_women(self):
        self.assertTrue(M.only_kids_sizes(["US 4.5Y / EU 36.5", "US 5Y / EU 37.5"], "footwear"))
        self.assertTrue(M.only_kids_sizes(["EU 31", "EU 33.5", "34"], "footwear"))
        self.assertTrue(M.only_kids_sizes(["128/134", "140-146"], "apparel"))
        self.assertTrue(M.only_kids_sizes(["2T", "3T", "4T"], "apparel"))
        # Dorosle rozmiary (w tym damskie EU 35.5-39) nie sa dzieciece
        self.assertFalse(M.only_kids_sizes(["35.5", "36", "38"], "footwear"))
        self.assertFalse(M.only_kids_sizes(["40", "42", "44"], "footwear"))
        self.assertFalse(M.only_kids_sizes(["S", "M", "L"], "apparel"))

    def test_vinted_rejects_kids_bp_and_kids_eu_shoe_size(self):
        adult_item = {"title": "Nike Dunk Low Panda", "brand": "Nike", "condition": "Nowy z metką", "size": "42", "price": 320.0}
        kids_bp_item = {"title": "Nike Dunk Low BP Panda", "brand": "Nike", "condition": "Nowy z metką", "size": "32", "price": 180.0}
        kids_size_item = {"title": "Nike Dunk Low Panda", "brand": "Nike", "condition": "Nowy z metką", "size": "EU 33", "price": 190.0}
        self.assertIsNotNone(V.match_score(adult_item, "Nike Dunk Low", kind="shoes", only_new=True))
        self.assertIsNone(V.match_score(kids_bp_item, "Nike Dunk Low", kind="shoes", only_new=True))
        self.assertIsNone(V.match_score(kids_size_item, "Nike Dunk Low", kind="shoes", only_new=True))


class VintedMatchingRegressionTest(unittest.TestCase):
    def test_strict_vinted_brand_rejects_spam_tagged_other_brand(self):
        spam = {"title": "Bluza jak Nike Tech Fleece czarna", "brand": "Zara", "condition": "Nowy z metką", "size": "M", "price": 120.0}
        unbranded = {"title": "Nike Tech Fleece Bluza", "brand": "Bez marki", "condition": "Nowy z metką", "size": "M", "price": 260.0}
        real = {"title": "Nike Tech Fleece Bluza", "brand": "Nike", "condition": "Nowy z metką", "size": "M", "price": 280.0}
        self.assertIsNone(V.match_score(spam, "Nike Tech Fleece", kind="sweat", only_new=True))
        self.assertIsNotNone(V.match_score(unbranded, "Nike Tech Fleece", kind="sweat", only_new=True))
        self.assertIsNotNone(V.match_score(real, "Nike Tech Fleece", kind="sweat", only_new=True))

    def test_version_and_edition_mismatch_rejected(self):
        # Low vs Hi/High i odwrotnie
        hi = {"title": "Nike Dunk Hi Panda", "brand": "Nike", "condition": "Nowy z metką", "size": "42", "price": 450.0}
        low = {"title": "Nike Dunk Low Panda", "brand": "Nike", "condition": "Nowy z metką", "size": "42", "price": 320.0}
        self.assertIsNone(V.match_score(hi, "Nike Dunk Low", kind="shoes", only_new=True))
        self.assertIsNone(V.match_score(low, "Nike Dunk High", kind="shoes", only_new=True))
        # Zwykle Converse Chuck 70 nie biora cen z wersji Platform / Wedge / Run Star
        wedge = {"title": "Converse Chuck 70 De Luxe Wedge", "brand": "Converse", "condition": "Nowy z metką", "size": "38", "price": 260.0}
        plain = {"title": "Converse Chuck 70 Low", "brand": "Converse", "condition": "Nowy z metką", "size": "38", "price": 150.0}
        self.assertIsNone(V.match_score(wedge, "Converse Chuck 70", kind="shoes", only_new=True))
        self.assertIsNotNone(V.match_score(plain, "Converse Chuck 70", kind="shoes", only_new=True))
        # Hype kolaboracja bez "x" w tytule
        travis = {"title": "Nike Dunk Low Travis Scott", "brand": "Nike", "condition": "Nowy z metką", "size": "42", "price": 1500.0}
        self.assertIsNone(V.match_score(travis, "Nike Dunk Low", kind="shoes", only_new=True))

    def test_footwear_jogger_and_singular_short_pant_kinds(self):
        # Realny przypadek: "Converse x Golf le Fleur 1908 Jogger OX" dostawal [pants]
        self.assertEqual(V.store_kind("Converse x Golf le Fleur 1908 Jogger OX", "footwear"), "shoes")
        self.assertEqual(V.product_kind("adidas Adicolor Firebird Short"), "shorts")
        self.assertEqual(V.product_kind("adidas Firebird Adicolor Woven Track Pant"), "pants")
        # Realny przypadek: "BB550PWT - Sea Salt/Angora" gubil numer 550
        self.assertEqual(V.build_query("New Balance", "BB550PWT - Sea Salt/Angora"), "New Balance 550")


class HtmlQuantityAndStockRegressionTest(unittest.TestCase):
    def test_sportspar_quantity_dropdown_not_treated_as_shoe_sizes(self):
        qty_opts = "".join(f'<option value="{i}">{i}</option>' for i in range(1, 31))
        body = f"""<html><body>
        <select name="quantity" id="qty">{qty_opts}</select>
        </body></html>"""
        sizes, _sku, _omni = html_conn.parse_product_page_details(body, "PUMA SUEDE Classic XXI", "", category="footwear")
        self.assertEqual(sizes, [])
        # Nawet gdyby 10..29 trafily bezposrednio do size_liquidity, nie moga dac 'good'
        self.assertEqual(M.size_liquidity([str(i) for i in range(10, 30)], "footwear"), "unknown")

    def test_out_of_stock_detected_for_jsonld_and_disabled_select(self):
        oos_jsonld = """<html><script type="application/ld+json">
        {"@type":"Product","offers":{"@type":"Offer","availability":"https://schema.org/OutOfStock"}}
        </script></html>"""
        self.assertTrue(html_conn.is_out_of_stock(oos_jsonld, "footwear"))

        oos_select = """<html><select name="size">
        <option disabled>40 (Ausverkauft)</option>
        <option disabled>41 (Ausverkauft)</option>
        <option disabled>42 (Ausverkauft)</option>
        </select></html>"""
        self.assertTrue(html_conn.is_out_of_stock(oos_select, "footwear"))

        instock_select = """<html><select name="size">
        <option>41</option>
        <option>42</option>
        <option disabled>43 (Ausverkauft)</option>
        </select></html>"""
        self.assertFalse(html_conn.is_out_of_stock(instock_select, "footwear"))
        sizes, _, _ = html_conn.parse_product_page_details(instock_select, "Nike Dunk Low", "", category="footwear")
        self.assertEqual(sizes, ["41", "42"])


class BrainHygieneRegressionTest(unittest.TestCase):
    def test_brain_blocks_and_prunes_poisoned_aliases_and_rising_models(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "brain.json")
            poisoned = {
                "version": 1,
                "stores": {},
                "dead_queries": {},
                "query_aliases": {
                    "Converse Old Money Weapon OX Vintage [shoes]": {"query": "Converse A/S Ox", "offers": 13, "ts": 100.0},
                    "Nike DUNK LOW BP [shoes]": {"query": "Nike Dunk Low", "offers": 84, "ts": 100.0},
                    "Nike Sunset T-Shirt [top]": {"query": "Nike Sunset", "offers": 45, "ts": 100.0},
                    "Puma Speedcat OG SNS [shoes]": {"query": "Puma Speedcat", "offers": 66, "ts": 100.0},
                },
                "rising_models": {
                    "converse a s ox": {"label": "Converse A/S Ox", "brand": "Converse", "category": "footwear", "price_p25": 202.85, "offers": 15, "hits": 73, "ts": 100.0},
                    "nike sunset": {"label": "Nike Sunset", "brand": "Nike", "category": "apparel", "price_p25": 349.0, "offers": 45, "hits": 5, "ts": 100.0},
                    "adidas taekwondo mei": {"label": "adidas Taekwondo Mei", "brand": "adidas", "category": "footwear", "price_p25": 220.0, "offers": 82, "hits": 71, "ts": 100.0},
                },
            }
            with open(p, "w", encoding="utf-8") as f:
                json.dump(poisoned, f)

            brain = L.ScannerBrain(p, persist=False)
            self.assertNotIn("Converse Old Money Weapon OX Vintage [shoes]", brain.query_aliases)
            self.assertNotIn("Nike DUNK LOW BP [shoes]", brain.query_aliases)
            self.assertNotIn("Nike Sunset T-Shirt [top]", brain.query_aliases)
            self.assertIn("Puma Speedcat OG SNS [shoes]", brain.query_aliases)

            self.assertNotIn("converse a s ox", brain.rising_models)
            self.assertNotIn("nike sunset", brain.rising_models)
            self.assertIn("adidas taekwondo mei", brain.rising_models)

            # Proba ponownego nauczenia zatrutego aliasu lub modelu musi zostac odrzucona
            brain.remember_query_alias("Converse Old Money Weapon OX Vintage [shoes]", "Converse A/S Ox", 13)
            self.assertEqual(brain.learned_alias("Converse Old Money Weapon OX Vintage [shoes]"), "")
            brain.learn_rising_model(brand="Nike", query="Nike Sunset", category="apparel", median_pln=349.0, offers=45)
            self.assertNotIn("nike sunset", brain.rising_models)
            self.assertEqual(brain.match_rising_model("Converse Old Money Weapon OX Vintage", "Converse", "footwear"), "")
            self.assertEqual(brain.match_rising_model("adidas Taekwondo Mei Black", "adidas", "footwear"), "adidas Taekwondo Mei")


if __name__ == "__main__":
    unittest.main()

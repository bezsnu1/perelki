"""Testy poprawek audytu strony Kokpitu Resellera (v4):
- czyszczenie rozmiarow Shopify i formatow US/EU/UK,
- poprawna polska odmiana ofert i polskie znaki w ryzyku zwrotu,
- odrzucanie wewnetrznych ID sklepow udajacych SKU producenta,
- poprawne kraje sklepow (w tym polskie sklepy .com i kraje UE z konfiguracji),
- spojna matematyka kosztow i zyskow dla 1 szt. i paczek 2 szt. UE,
- auto-otwieranie pierwszej niepustej zakladki, gdy brak okazji 1 szt.
"""
import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner import sitegen as S
from scanner.core import matching as M


class SiteAuditFixesTest(unittest.TestCase):
    def test_clean_size_token_strips_colorways_and_multi_region_labels(self):
        self.assertEqual(
            M.clean_size_token("36 2/3 / Icy Pink / Black / Alloy"),
            "36 2/3",
        )
        self.assertEqual(M.clean_size_token("US4.0,EU36.0,UK3.5"), "EU 36")
        self.assertEqual(M.clean_size_token("US9.0,EU42.5,UK8.0"), "EU 42.5")
        self.assertEqual(M.clean_size_token("Black / L"), "L")
        self.assertEqual(M.size_liquidity(["US4.0,EU36.0,UK3.5"], "footwear"), "extreme")
        self.assertEqual(
            M.size_liquidity(["US8.5,EU42.0,UK7.5", "US9.5,EU43.0,UK8.5"], "footwear"),
            "good",
        )

    def test_polish_pluralization_and_return_risk_diacritics(self):
        self.assertEqual(S._pl_offers(1), "1 oferta")
        self.assertEqual(S._pl_offers(3), "3 oferty")
        self.assertEqual(S._pl_offers(7), "7 ofert")
        self.assertEqual(S._pl_offers(12), "12 ofert")
        self.assertEqual(S._pl_offers(84), "84 oferty")
        self.assertEqual(S._pl_return_risk("srednie (DE/CZ)"), "średnie (DE/CZ)")

    def test_shops_country_detection_for_polish_com_and_eu_codes(self):
        shops, _, _ = S.load_shops()
        by_dom = {s["domain"]: s for s in shops}
        for pl_dom in ("r-gol.com", "bludshop.com", "warsawsneakerstore.com"):
            if pl_dom in by_dom:
                self.assertEqual(by_dom[pl_dom]["country"], "Polska", pl_dom)
        if "distance-store.com" in by_dom:
            self.assertEqual(by_dom["distance-store.com"]["country"], "Francja")
        if "asphaltgold.com" in by_dom:
            self.assertEqual(by_dom["asphaltgold.com"]["country"], "Niemcy")
        if "footdistrict.com" in by_dom:
            self.assertEqual(by_dom["footdistrict.com"]["country"], "Hiszpania")
        if "maha-amsterdam.com" in by_dom:
            self.assertEqual(by_dom["maha-amsterdam.com"]["country"], "Holandia")
        for s in shops:
            self.assertNotIn("Shopify", s["category"])
            self.assertNotIn("((", s["off_reason"])

    def test_bundle_and_near_miss_consistent_math_and_auto_tab(self):
        bundle = {
            "tier": "BUNDLE_2X", "verified": True,
            "store": "Overkill — Sale (DE/UE)", "store_id": "overkill_sale",
            "title": "Samba LT W", "brand": "adidas", "category": "footwear",
            "url": "https://www.overkillshop.com/products/samba",
            "price_pln": 150.53, "original_price_pln": 486.0, "discount_pct": 69.0,
            "shipping_pln": 62.70, "total_cost_pln": 213.23,
            "vinted_median_pln": 294.72, "vinted_offers": 84, "vinted_source": "price_book",
            "profit_pln": 83.37, "multiplier": 1.62,
            "sizes": ["37 1/3", "38", "38 2/3"], "size_status": "good",
            "return_risk": "srednie (DE/CZ)", "sku": "JS3938",
        }
        near = {
            "tier": "NEAR_MISS", "verified": True,
            "store": "Asphaltgold — Sale (DE/UE)", "store_id": "asphaltgold_sale",
            "title": "Salomon RX Marie-Jeanne", "brand": "Salomon", "category": "footwear",
            "url": "https://www.asphaltgold.com/products/salomon",
            "price_pln": 192.59, "original_price_pln": 578.0, "discount_pct": 66.7,
            "shipping_pln": 22.17, "total_cost_pln": 214.76,
            "vinted_median_pln": 285.0, "vinted_offers": 3, "vinted_source": "price_book",
            "profit_pln": 42.0, "multiplier": 1.33,
            "sizes": [
                "36 2/3 / Icy Pink / Black / Alloy",
                "37 1/3 / Icy Pink / Black / Alloy",
                "38 / Icy Pink / Black / Alloy",
                "42 / Icy Pink / Black / Alloy",
            ],
            "size_status": "good",
            "return_risk": "srednie (DE/CZ)",
            "sku": "salomon260034-36-2/3",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = S.render([], tmp, "2026-12-11T22:10:00Z", bundles=[bundle], near_miss=[near],
                            price_book={"count": 89, "updated_at": "2026-12-11T22:08:00Z"})
            with open(path, encoding="utf-8") as fh:
                html_out = fh.read()

        # Auto-otwiera zakladke Paczki UE, gdy brak okazji 1 szt.
        self.assertIn('id="tab-bundles" role="tabpanel" aria-labelledby="tab-btn-bundles" class="tab-panel active"', html_out)
        # Koszt paczki 2 szt. = 150.53 + 31.35 = 182 zl (nie 213 zl!) i zysk +83 zl
        self.assertIn('<b class="js-cost">182</b> zł', html_out)
        self.assertIn("84 oferty", html_out)
        self.assertIn("3 oferty", html_out)
        # Czyste rozmiary bez kolorow Shopify
        self.assertIn("36 2/3, 37 1/3, 38, 42", html_out)
        self.assertNotIn("Icy Pink", html_out)
        # Prawdziwe SKU zostaje, wewnetrzny identyfikator sklepu znika z odznaki
        self.assertIn("SKU: JS3938", html_out)
        self.assertNotIn("salomon260034", html_out)
        # Polskie znaki w zwrocie
        self.assertIn("Zwrot: średnie (DE/CZ)", html_out)


    def test_mobile_filters_margin_store_size_and_checked_marking(self):
        deal = {
            "tier": "VERIFIED", "verified": True,
            "store": "Sizeer — Wyprzedaż (PL)", "store_id": "sizeer_wyp",
            "title": "Nike Dunk Low Retro", "brand": "Nike", "category": "footwear",
            "url": "https://sklep.sizeer.com/nike-dunk",
            "price_pln": 180.0, "original_price_pln": 499.0, "discount_pct": 63.9,
            "shipping_pln": 0.0, "total_cost_pln": 180.0,
            "vinted_median_pln": 360.0, "vinted_offers": 12, "vinted_source": "live",
            "profit_pln": 144.0, "multiplier": 2.0,
            "sizes": ["42", "42.5", "43"], "size_status": "good",
            "return_risk": "niskie (PL)", "sku": "DD1391-100",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = S.render([deal], tmp, "2026-12-13T01:00:00Z")
            with open(path, encoding="utf-8") as fh:
                html_out = fh.read()
            with open(os.path.join(tmp, "style.css"), encoding="utf-8") as fh:
                css_out = fh.read()

        self.assertIn('id="f-store"', html_out)
        self.assertIn('id="f-size"', html_out)
        self.assertIn('id="f-margin"', html_out)
        self.assertIn('id="f-unchecked"', html_out)
        self.assertIn('data-margin="80"', html_out)
        self.assertIn('data-sizes="|42|42.5|43|"', html_out)
        self.assertIn('class="act-btn check-btn js-check"', html_out)
        self.assertIn('id="tr-checked"', html_out)
        self.assertIn('id="calc-toggle"', html_out)
        self.assertIn('data-qfilter="unchecked"', html_out)
        self.assertIn('data-qfilter="margin50"', html_out)
        self.assertIn('content-visibility:auto', css_out)


if __name__ == "__main__":
    unittest.main()

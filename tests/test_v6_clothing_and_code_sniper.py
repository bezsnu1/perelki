"""Testy v6: polskie sklepy odziezowe (Nike PL, JD Sports, ButySportowe, Sportano)
oraz automatyczny modul 'Strzal z kodem' + most lokalnych okazji PL -> Chmura."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner import pipeline as P
from scanner import sitegen as S
from scanner.connectors import html as html_conn
from scanner.core import filters as F
from scanner.core import matching as M
from scanner.core import vinted as V
from scanner.models import Offer

RULES = P.load_rules(BASE)
BLACKLIST = M.compile_blacklist(
    RULES.get("blacklist_substrings", []),
    RULES.get("blacklist_words", []),
    RULES.get("blacklist_exceptions", []),
)
FX = {"PLN": 1.0, "EUR": 4.30}


class NewPolishClothingParsersTest(unittest.TestCase):
    def test_nike_next_ssr_extracts_apparel_sku_and_banner_promo(self):
        nd = {
            "props": {
                "pageProps": {
                    "initialState": {
                        "banner": {"text": "Dodatkowe -20% z kodem SPRINT20 na wyprzedaz"},
                        "Wall": {
                            "productGroupings": [
                                {
                                    "products": [
                                        {
                                            "productCode": "BV2654-010",
                                            "productType": "APPAREL",
                                            "copy": {
                                                "title": "Nike Sportswear Club Fleece",
                                                "subTitle": "Męska bluza z kapturem",
                                            },
                                            "prices": {
                                                "currency": "PLN",
                                                "currentPrice": 169.99,
                                                "initialPrice": 269.99,
                                            },
                                            "pdpUrl": {"url": "https://www.nike.com/pl/t/bluza-bv2654-010"},
                                            "colorwayImages": {"squarishURL": "https://static.nike.com/img.png"},
                                        }
                                    ]
                                }
                            ]
                        },
                    }
                }
            }
        }
        body = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script></body></html>'
        store = {"id": "nike_pl_bluzy", "name": "Nike PL (PL)", "url": "https://www.nike.com/pl/w/sale", "currency": "PLN", "shipping_to_pl": 0.0}
        offers = html_conn.parse_page(body, store, FX, store["url"])
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.brand, "Nike")
        self.assertEqual(o.category, "apparel")
        self.assertEqual(o.sku, "BV2654-010")
        self.assertAlmostEqual(o.price_pln, 169.99)
        self.assertEqual(o.promo_code, "SPRINT20")
        self.assertAlmostEqual(o.promo_price_pln, 135.99)

    def test_jdsports_parser_extracts_mpn_sku_and_gift15_code(self):
        body = """
        <div>Extra -15% od 200 zł|kod:GIFT15</div>
        <div data-offer-id="5660343" data-mpn="LH2943" data-name="ADIDAS BLUZA Z KAPTUREM"
             data-price="169.99" data-brand="adidas" data-gender="Męskie" data-category="Bluzy" class="offer">
          <a href="/meskie/odziez/bluzy/adidas-lh2943" class="title spark-link">ADIDAS BLUZA</a>
          <div class="main-price"><span class="price">169,99 zł</span></div>
          <div class="old-price"><span class="old-price-span">279,99 zł</span></div>
          <div class="omnibus-price"><span class="price">199,99 zł</span></div>
        </div>
        """
        store = {"id": "jd_odz", "name": "JD Sports (PL)", "url": "https://jdsports.pl/wyprzedaz", "currency": "PLN", "shipping_to_pl": 14.99}
        offers = html_conn.parse_page(body, store, FX, store["url"])
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.brand, "adidas")
        self.assertEqual(o.category, "apparel")
        self.assertEqual(o.sku, "LH2943")
        self.assertEqual(o.promo_code, "GIFT15")
        self.assertAlmostEqual(o.promo_price_pln, 144.49)
        self.assertAlmostEqual(o.promo_min_cart_pln, 200.0)
        self.assertTrue(o.promo_needs_2x)

    def test_butysportowe_parser_extracts_sku_and_basket_emblem(self):
        body = """
        <div data-ga-category="Odzież" data-ga-erp-id="522024" data-offer-id="35993"
             data-name="ADIDAS SPODNIE ESS WOVEN CARGO" data-currency="PLN" data-price="159.99"
             data-brand="adidas" data-category="Spodnie">
          <div class="sizeer-emblem-productList"><p>-10% za min. 250 zł</p></div>
          <a class="b-itemList_photoLink" href="/adidas-spodnie-ess-woven-cargo-jd2454" title="ADIDAS SPODNIE">
            <img data-org="/img/jd2454.jpg">
          </a>
          <a data-offer-price="159,99 zł" data-offer-oldprice="299,99 zł" data-offer-omnibusprice="189,99 zł"></a>
        </div>
        """
        store = {"id": "bs_odz", "name": "ButySportowe (PL)", "url": "https://butysportowe.pl/odziez", "currency": "PLN", "shipping_to_pl": 9.99}
        offers = html_conn.parse_page(body, store, FX, store["url"])
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.sku, "JD2454")
        self.assertEqual(o.category, "apparel")
        self.assertIn("KOSZYK -10%", o.promo_code)
        self.assertAlmostEqual(o.promo_price_pln, 143.99)

    def test_sportano_parser_keeps_regular_price_and_extracts_live_code(self):
        dp = '{"attributes":{"name":"Bluza męska Nike Tech Fleece","brand":"Nike","kat_1":"Odzież"},"price":"499.99","finalPrice":"179.99"}'
        dp_attr = dp.replace('"', '&quot;')
        body = f"""
        <div data-product="{dp_attr}">
          <span>Dodatkowe -20% z kodem XMAS26</span>
          <a href="https://sportano.pl/p/1/bluza-nike" class="product-card__name">Bluza męska Nike Tech Fleece</a>
          <div class="c-price__current">179,99 zł</div>
          <div class="c-price__current c-price__current--has-discount">143,99 zł <span>cena z kodem</span></div>
          <div class="c-price__omnibus">Najniższa cena: 249,99 zł</div>
        </div>
        """
        store = {"id": "spt", "name": "Sportano (PL)", "url": "https://sportano.pl/wyp", "currency": "PLN", "shipping_to_pl": 12.99}
        offers = html_conn.parse_page(body, store, FX, store["url"])
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertAlmostEqual(o.price_pln, 179.99)
        self.assertEqual(o.promo_code, "XMAS26")
        self.assertAlmostEqual(o.promo_price_pln, 143.99)



    def test_eastend_prestashop_bem_and_strefatenisa_shopware6(self):
        ee_html = """
        <article class="product-miniature js-product-miniature">
          <div class="product-miniature__bottom">
            <a class="product-miniature__title" href="https://eastend.pl/kurtki/123-kurtka-carhartt.html">Kurtka przejściowa męska Carhartt WIP Detroit</a>
            <div class="product-miniature__prices">
              <div class="product-miniature__price">499,99 zł</div>
              <span class="product-miniature__regular-price">899,99 zł</span>
            </div>
          </div>
        </article>
        """
        ee_store = {"id": "eastend_carhartt", "name": "Eastend (PL)", "url": "https://eastend.pl/brand/5-carhartt", "currency": "PLN", "shipping_to_pl": 12.99}
        ee_offs = html_conn.parse_page(ee_html, ee_store, FX, ee_store["url"])
        self.assertEqual(len(ee_offs), 1)
        self.assertEqual(ee_offs[0].brand, "Carhartt WIP")
        self.assertEqual(ee_offs[0].category, "apparel")
        self.assertAlmostEqual(ee_offs[0].price_pln, 499.99)
        self.assertAlmostEqual(ee_offs[0].original_price_pln, 899.99)

        sw_html = """
        <div class="card product-box box-standard">
          <div class="product-info">
            <div class="product-type">Męskie polo tenisowe</div>
            <a href="https://strefatenisa.com.pl/lacoste-polo" class="product-name" title="Lacoste SPORT Breathable Polo"><h3>Lacoste SPORT Breathable Polo</h3></a>
            <span class="product-price with-list-price">269,90 zł</span>
            <span class="list-price-price">449,00 zł</span>
          </div>
        </div>
        """
        sw_store = {"id": "strefatenisa_odziez", "name": "Strefa Tenisa (PL)", "url": "https://strefatenisa.com.pl/wyprzedaz", "currency": "PLN", "shipping_to_pl": 14.99}
        sw_offs = html_conn.parse_page(sw_html, sw_store, FX, sw_store["url"])
        self.assertEqual(len(sw_offs), 1)
        self.assertEqual(sw_offs[0].brand, "Lacoste")
        self.assertEqual(sw_offs[0].category, "apparel")
        self.assertAlmostEqual(sw_offs[0].price_pln, 269.90)
        self.assertAlmostEqual(sw_offs[0].original_price_pln, 449.00)


class CodeDealAndClothingFixesTest(unittest.TestCase):
    def test_converse_chuck_70_without_shoe_word_is_footwear_and_youth_is_junk(self):
        self.assertEqual(M.category_of("CONVERSE X GOLF WANG CHUCK 70 SNAKE BLUE"), "footwear")
        self.assertTrue(M.junk_reason("Nierozpinana bluza z kapturem dla młodzieży Nike", "odziez", BLACKLIST))

    def test_classify_code_deal_unlocks_above_150_apparel_only_with_live_code(self):
        o = Offer(
            store_id="sportano_nike", store_name="Sportano (PL)",
            title="Bluza męska Nike Tech Fleece Full-Zip", brand="Nike",
            url="https://sportano.pl/p/123", price_pln=169.99, original_price_pln=399.99,
            shipping_pln=12.99, category="apparel",
            promo_code="XMAS26", promo_price_pln=135.99, promo_min_cart_pln=0.0,
        )
        tier, _, _, _, _ = F.classify(o, 260.0, 18, None, 0, "Nike Tech Fleece", RULES, "local")
        self.assertEqual(tier, "")
        cp, cm, ver, note = F.classify_code_deal(o, 260.0, 18, None, 0, "Nike Tech Fleece", RULES)
        self.assertTrue(ver)
        self.assertAlmostEqual(cp, 85.02)
        self.assertGreaterEqual(cm, 1.5)
        self.assertIn("XMAS26", note)

    def test_clothing_query_variants_adds_clean_core_model_and_sitegen_renders_code_tab(self):
        qs = V.query_variants("adidas", "Bluza rozpinana dresowa adidas Adicolor Firebird Track")
        self.assertTrue(any("Firebird" in q for q in qs))
        code_item = {
            "tier": "CODE_DEAL", "verified": True,
            "store": "Sportano — Wyprzedaż Nike (PL)", "store_id": "sportano_nike_wyp",
            "title": "Bluza Nike Tech Fleece", "brand": "Nike", "category": "apparel",
            "url": "https://sportano.pl/p/1",
            "price_pln": 169.99, "original_price_pln": 399.99, "discount_pct": 57.5,
            "promo_code": "XMAS26", "promo_price_pln": 135.99, "promo_min_cart_pln": 0.0, "promo_discount_pct": 66.0,
            "shipping_pln": 12.99, "total_cost_pln": 182.98,
            "vinted_median_pln": 260.0, "vinted_offers": 18, "vinted_source": "price_book",
            "profit_pln": 85.02, "code_profit_pln": 85.02, "multiplier": 1.75,
            "sizes": ["S", "M", "L"], "size_status": "good", "return_risk": "niskie (PL)", "sku": "FB7921-010",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = S.render([], tmp, datetime.now(timezone.utc).isoformat(), code_deals=[code_item])
            with open(path, encoding="utf-8") as fh:
                html_out = fh.read()
        self.assertIn('id="tab-code" role="tabpanel" aria-labelledby="tab-btn-code" class="tab-panel active"', html_out)
        self.assertIn("KOD: XMAS26", html_out)
        self.assertIn("+85 zł", html_out)


if __name__ == "__main__":
    unittest.main()


class TestAuditFixes(unittest.TestCase):
    def test_hyphenated_brand_model_query_variants(self):
        from scanner.core import vinted as V
        q_vert = V.query_variants("Nike", "Nike SB - Vertebrae - white/violet - Online Only!")
        q_chron = V.query_variants("Nike", "Nike SB - Chron 2 - black/white - Online Only!")
        q_tee = V.query_variants("Nike", "Nike - Męska bluza z kapturem Tech Fleece Windrunner")
        self.assertTrue(any("Vertebrae" in q for q in q_vert), q_vert)
        self.assertTrue(any("Chron 2" in q for q in q_chron), q_chron)
        self.assertNotEqual(q_vert[0], q_chron[0])
        self.assertTrue(any("Tech Fleece" in q for q in q_tee), q_tee)

    def test_featured_prefers_verified_and_renders_quick_chips(self):
        import tempfile
        from scanner import sitegen
        deals = [
            {"tier": "PRICE_ERROR", "verified": False, "store": "Eastend (PL)", "title": "Vans Old Skool", "brand": "Vans", "category": "footwear", "url": "https://eastend.pl/1", "price_pln": 55.0, "original_price_pln": 339.0, "discount_pct": 84.0, "shipping_pln": 13.0, "total_cost_pln": 68.0, "profit_pln": 181.0, "multiplier": 4.0, "size_status": "bad", "return_risk": "niskie (PL)"},
            {"tier": "VERIFIED", "verified": True, "store": "Eastend (PL)", "title": "Kurtka Vans Sholes", "brand": "Vans", "category": "apparel", "url": "https://eastend.pl/2", "price_pln": 135.0, "original_price_pln": 819.0, "discount_pct": 84.0, "shipping_pln": 13.0, "total_cost_pln": 148.0, "vinted_median_pln": 354.0, "vinted_offers": 3, "profit_pln": 171.0, "multiplier": 2.39, "size_status": "good", "return_risk": "niskie (PL)"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            sitegen.render(deals, tmp, "2026-12-12T19:00:00+00:00")
            with open(os.path.join(tmp, "index.html"), encoding="utf-8") as fh:
                html = fh.read()
            self.assertIn('data-qfilter="apparel"', html)
            feat_part = html.split('aria-label="Wyróżnione oferty"')[1].split('id="oferty"')[0]
            self.assertLess(feat_part.index("Kurtka Vans Sholes"), feat_part.index("Vans Old Skool"))

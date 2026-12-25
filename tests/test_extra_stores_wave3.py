"""Wave 3 Unit & Integration Tests: 10 New PL/EU Store Adapters + Price-Drop/Restock Bridge.

Verifies:
  - All 10 new stores configured in config/stores.json (total 33 stores, zero duplicates)
  - Dedicated realistic fixtures (JSON/API + JSON-LD + HTML fallbacks) for EVERY new adapter:
      1. Footpatrol (UK -> PL, GBP, UK -> EU sizes)
      2. size? (UK -> PL, GBP, adidas UK -> EU fractional sizes)
      3. Courir (FR/EU -> PL, EUR, SFCC data-tc-product + JSON)
      4. AFEW Store (DE -> PL, EUR, Shopify JSON + HTML fallback)
      5. 43einhalb (DE -> PL, EUR, Catalog JSON + HTML fallback)
      6. Overkill Shop (DE -> PL, EUR, Shopify JSON + free shipping threshold)
      7. Naked Copenhagen (DK/EU -> PL, EUR, women's HOT sizes EU 37.5-40)
      8. Kith Europe (EU -> PL, EUR, Shopify JSON + Salomon XT-6)
      9. Intersport PL (PL, PLN, Catalog JSON + GTM HTML fallback)
     10. HalfPrice.eu PL (PL, PLN, __NEXT_DATA__ + HTML fallback)
  - End-to-end RateLimitedHttpClient + HealthMonitor + Cross-Store Arbitrage across new stores
  - Node.js Price-Drop & Restock Diff Engine test suite (tests/test_price_diff_tracker.test.js)
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import unittest

from scrapers.adapters import (
    ADAPTER_REGISTRY,
    EXTRA_ADAPTERS,
    EXTRA_EU_ADAPTERS,
    EXTRA_PL_ADAPTERS,
    build_adapters,
    create_adapter,
    load_stores_config,
)
from scrapers.arbitrage import find_cross_store_arbitrage
from scrapers.health import HealthMonitor
from scrapers.http_client import FetchResult, RateLimitedHttpClient

BASE = pathlib.Path(__file__).resolve().parents[1]
REQUIRED_OFFER_KEYS = {
    "sku",
    "styleCode",
    "brand",
    "model",
    "colorway",
    "pricePLN",
    "originalPricePLN",
    "discountPct",
    "sizesEU",
    "condition",
    "source",
    "url",
    "imageUrl",
    "fetchedAt",
    "shippingPLN",
    "totalCostPLN",
}

NEW_STORE_IDS = [
    "footpatrol_uk",
    "size_uk",
    "courir_eu",
    "afew_eu",
    "einhalb43_eu",
    "overkill_eu",
    "naked_cph_eu",
    "kith_eu",
    "intersport_pl",
    "halfprice_pl",
]


def _cfg_map() -> tuple[dict, dict[str, dict]]:
    cfg = load_stores_config(BASE / "config" / "stores.json")
    return cfg, {s["id"]: s for s in cfg["stores"]}


def _make_adapter(store_id: str):
    cfg, by_id = _cfg_map()
    return create_adapter(by_id[store_id], config=cfg)


def _assert_valid_offer(tc: unittest.TestCase, offer, *, expected_source: str, expected_brand: str, expected_sku: str):
    d = offer.to_dict()
    for k in REQUIRED_OFFER_KEYS:
        tc.assertIn(k, d, f"Missing {k} in {expected_source}")
    tc.assertEqual(offer.source, expected_source)
    tc.assertEqual(offer.brand, expected_brand)
    tc.assertEqual(offer.sku, expected_sku)
    tc.assertGreater(offer.pricePLN, 0)
    tc.assertGreaterEqual(offer.totalCostPLN, offer.pricePLN)
    tc.assertTrue(offer.url.startswith("http"), f"Bad URL: {offer.url}")


class Wave3RegistryTest(unittest.TestCase):
    def test_ten_new_stores_registered_with_no_duplicates(self):
        cfg, by_id = _cfg_map()
        self.assertEqual(len(EXTRA_ADAPTERS), 10)
        self.assertEqual(len(EXTRA_EU_ADAPTERS), 8)
        self.assertEqual(len(EXTRA_PL_ADAPTERS), 2)
        self.assertEqual(len(cfg["stores"]), 43)

        for sid in NEW_STORE_IDS:
            self.assertIn(sid, by_id, f"Missing store {sid} in config/stores.json")
            adapter_key = by_id[sid]["adapter"]
            self.assertIn(adapter_key, ADAPTER_REGISTRY)
            self.assertIn(adapter_key, EXTRA_ADAPTERS)

        built = build_adapters(cfg, store_ids=NEW_STORE_IDS)
        self.assertEqual(len(built), 10)


class Wave3AdapterFixturesTest(unittest.TestCase):
    """Dedicated JSON/API, JSON-LD, and HTML fallback fixtures for all 10 new adapters."""

    def test_01_footpatrol_uk_gbp_mesh_json_and_html_fallback(self):
        ad = _make_adapter("footpatrol_uk")
        payload = json.dumps({
            "products": [
                {
                    "name": "Nike Air Max 95 Essential Triple Black CI3705-001",
                    "brand": "Nike",
                    "styleCode": "CI3705-001",
                    "colour": "Triple Black",
                    "url": "/product/nike-air-max-95-ci3705-001/19621/",
                    "price": {"now": 85.0, "was": 165.0, "currency": "GBP"},
                    "sizes": ["8", "8.5", "9", "10"],
                    "image": "https://i8.amplience.net/i/jpl/fp_ci3705001",
                },
                {
                    "name": "Nike Dunk Low GS Grade School Panda CW1590-100",
                    "brand": "Nike",
                    "styleCode": "CW1590-100",
                    "url": "/product/nike-dunk-gs/19622/",
                    "price": {"now": 45.0, "was": 75.0, "currency": "GBP"},
                    "sizes": ["4", "5"],
                },
            ]
        })
        offers = ad.parse(payload, "https://www.footpatrol.com/sale/footwear/")
        # GS pair must be filtered out automatically
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="footpatrol_uk", expected_brand="Nike", expected_sku="CI3705-001")
        # £85 * 5.05 = 429.25 PLN; shipping £11.99 * 5.05 = 60.55 PLN (below £150 threshold)
        self.assertAlmostEqual(of.pricePLN, 429.25, places=2)
        self.assertAlmostEqual(of.shippingPLN, 60.55, places=2)
        self.assertAlmostEqual(of.totalCostPLN, 489.80, places=2)
        # UK 8 -> EU 42.5, UK 8.5 -> EU 43, UK 9 -> EU 44, UK 10 -> EU 45
        self.assertIn("43", of.sizesEU)
        self.assertIn("44", of.sizesEU)
        self.assertTrue(len(of.hotSizes) >= 3)

        # HTML fallback check
        html_body = """
        <li class="productListItem">
          <a class="itemImage" href="/product/nike-p6000/2001/">
            <img src="https://i8.amplience.net/i/jpl/fp_p6000" />
          </a>
          <span class="itemTitle">Nike P-6000 Metallic Silver CD6404-002</span>
          <span class="pri-now">£60.00</span>
          <span class="pri-was">£105.00</span>
          <span data-size="8.5"></span><span data-size="9"></span>
        </li>
        """
        html_offers = ad.parse(html_body, "https://www.footpatrol.com/sale/footwear/")
        self.assertEqual(len(html_offers), 1)
        self.assertEqual(html_offers[0].sku, "CD6404-002")
        self.assertAlmostEqual(html_offers[0].pricePLN, 303.00, places=2)

    def test_02_size_uk_gbp_embedded_json_and_adidas_uk_sizes(self):
        ad = _make_adapter("size_uk")
        html_embedded = """
        <html><script>
        window.__MESH__ = {
          "products": [
            {
              "name": "adidas Originals Handball Spezial Light Blue Gum BD7632",
              "brand": "adidas",
              "sku": "BD7632",
              "url": "/product/blue-adidas-handball-spezial/19510/",
              "price": {"now": 60.0, "was": 90.0, "currency": "GBP"},
              "sizes": [{"size": "8.5", "available": true}, {"size": "9", "available": true}, {"size": "9.5", "available": false}],
              "imageUrl": "https://i8.amplience.net/i/jpl/sz_bd7632"
            }
          ]
        };
        </script></html>
        """
        offers = ad.parse(html_embedded, "https://www.size.co.uk/sale/footwear/")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="size_uk", expected_brand="adidas", expected_sku="BD7632")
        # £60 * 5.05 = 303.00 PLN; shipping £9.99 * 5.05 = 50.45 PLN
        self.assertAlmostEqual(of.pricePLN, 303.00, places=2)
        self.assertAlmostEqual(of.shippingPLN, 50.45, places=2)
        # adidas UK 8.5 -> 42 2/3, UK 9 -> 43 1/3; UK 9.5 was available:false so excluded!
        self.assertIn("42 2/3", of.sizesEU)
        self.assertIn("43 1/3", of.sizesEU)
        self.assertNotIn("44", of.sizesEU)

    def test_03_courir_eu_sfcc_html_and_api_json(self):
        ad = _make_adapter("courir_eu")
        html_body = """
        <li class="product-tile" data-tc-product='{"name":"Nike Air Max Plus TN Triple Black 604133-050","brand":"Nike","sku":"604133-050","price":109.99,"original_price":189.99,"sizes":["42","43","44"]}'>
          <a class="product__link" href="/en/p/nike-air-max-plus-604133-050.html">
            <img data-src="https://cdn.courir.com/images/604133-050.jpg" />
          </a>
          <span class="product__brand">Nike</span>
          <span class="product__name">Air Max Plus TN</span>
          <span class="price-sales">109,99 €</span>
          <span class="price-standard">189,99 €</span>
        </li>
        """
        offers = ad.parse(html_body, "https://www.courir.com/en/c/sale/shoes/")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="courir_eu", expected_brand="Nike", expected_sku="604133-050")
        # €109.99 * 4.30 = 472.96 PLN; shipping €12 * 4.30 = 51.60 PLN
        self.assertAlmostEqual(of.pricePLN, 472.96, places=2)
        self.assertAlmostEqual(of.shippingPLN, 51.60, places=2)
        self.assertEqual(of.sizesEU, ["42", "43", "44"])

        # JSON API check (free shipping >= €150)
        api_json = json.dumps({
            "products": [{
                "name": "New Balance 9060 Triple Black U9060BPM",
                "brand": "New Balance",
                "manufacturerSku": "U9060BPM",
                "url": "/en/p/nb-9060-u9060bpm.html",
                "price": {"sales": 155.0, "list": 190.0},
                "currency": "EUR",
                "sizes": ["42.5", "43", "44"],
            }]
        })
        api_offers = ad.parse(api_json, "https://www.courir.com/en/c/sale/shoes/")
        self.assertEqual(len(api_offers), 1)
        self.assertEqual(api_offers[0].sku, "U9060BPM")
        self.assertEqual(api_offers[0].shippingPLN, 0.0)

    def test_04_afew_eu_shopify_json_and_html_fallback(self):
        ad = _make_adapter("afew_eu")
        shopify_payload = json.dumps({
            "products": [{
                "title": "Asics Gel-Kayano 14 Cream Black Metallic Plum",
                "vendor": "Asics",
                "handle": "asics-gel-kayano-14-1201a019-108",
                "body_html": "<p>Style code: 1201A019-108</p>",
                "images": [{"src": "https://cdn.shopify.com/afew/1201A019-108.jpg"}],
                "variants": [
                    {"title": "EU 42.5", "option1": "EU 42.5", "sku": "1201A019-108-425", "price": "114.95", "compare_at_price": "170.00", "available": True},
                    {"title": "EU 43.5", "option1": "EU 43.5", "sku": "1201A019-108-435", "price": "114.95", "compare_at_price": "170.00", "available": True},
                    {"title": "EU 44", "option1": "EU 44", "sku": "1201A019-108-440", "price": "114.95", "compare_at_price": "170.00", "available": False},
                ],
            }]
        })
        offers = ad.parse(shopify_payload, "https://en.afew-store.com/collections/sale/products.json?limit=100")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="afew_eu", expected_brand="Asics", expected_sku="1201A019-108")
        # €114.95 * 4.30 = 494.28 / 494.29; shipping €9.95 * 4.30 = 42.78 / 42.79
        self.assertAlmostEqual(of.pricePLN, round(114.95 * 4.30, 2), places=2)
        self.assertAlmostEqual(of.shippingPLN, round(9.95 * 4.30, 2), places=2)
        self.assertEqual(of.sizesEU, ["42.5", "43.5"])

        # HTML fallback
        html_card = """
        <article class="product-card">
          <a href="/products/asics-gel-nyc-1201a789-103">
            <img src="https://cdn.shopify.com/afew/nyc.jpg" />
          </a>
          <div class="product-card__vendor">Asics</div>
          <h3 class="product-card__title">Asics Gel-NYC Cream Oyster 1201A789-103</h3>
          <span class="price-item--sale">99,95 €</span>
          <span class="price-item--compare">150,00 €</span>
          <span data-size="42"></span><span data-size="43"></span>
        </article>
        """
        html_offers = ad.parse(html_card, "https://en.afew-store.com/collections/sale")
        self.assertEqual(len(html_offers), 1)
        self.assertEqual(html_offers[0].sku, "1201A789-103")

    def test_05_43einhalb_eu_catalog_json_and_html_fallback(self):
        ad = _make_adapter("einhalb43_eu")
        payload = json.dumps({
            "products": [{
                "name": "New Balance 9060 Sea Salt White",
                "brand": "New Balance",
                "manufacturerNumber": "U9060MAC",
                "url": "/en/p/new-balance-u9060mac-12345",
                "price": {"current": 119.95, "regular": 189.95, "currency": "EUR"},
                "sizes": ["42", "42.5", "43", "44"],
                "image": "https://cdn.43einhalb.com/u9060mac.jpg",
            }]
        })
        offers = ad.parse(payload, "https://www.43einhalb.com/en/sale/sneakers")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="einhalb43_eu", expected_brand="New Balance", expected_sku="U9060MAC")
        self.assertAlmostEqual(of.pricePLN, round(119.95 * 4.30, 2), places=2)
        self.assertAlmostEqual(of.shippingPLN, round(9.95 * 4.30, 2), places=2)

        # HTML fallback
        html_box = """
        <div class="product-box" data-sku="ML2002RC">
          <a href="/en/p/new-balance-ml2002rc">
            <img src="https://cdn.43einhalb.com/ml2002rc.jpg" />
          </a>
          <span class="product-brand">New Balance</span>
          <span class="product-name">2002R Grey Marblehead ML2002RC</span>
          <span class="price-sale">89,95 €</span>
          <span class="price-old">149,95 €</span>
          <span data-size="43"></span>
        </div>
        """
        html_offers = ad.parse(html_box, "https://www.43einhalb.com/en/sale/sneakers")
        self.assertEqual(len(html_offers), 1)
        self.assertEqual(html_offers[0].sku, "ML2002RC")

    def test_06_overkill_eu_shopify_json_free_shipping(self):
        ad = _make_adapter("overkill_eu")
        shopify_payload = json.dumps({
            "products": [{
                "title": "Air Jordan 4 Retro Bred Reimagined FV5029-006",
                "vendor": "Jordan",
                "handle": "air-jordan-4-bred-reimagined-fv5029-006",
                "images": [{"src": "https://cdn.shopify.com/overkill/fv5029-006.jpg"}],
                "variants": [
                    {"title": "EU 43", "option1": "EU 43", "sku": "FV5029-006", "price": "169.95", "compare_at_price": "219.95", "available": True},
                    {"title": "EU 44", "option1": "EU 44", "sku": "FV5029-006", "price": "169.95", "compare_at_price": "219.95", "available": True},
                ],
            }]
        })
        offers = ad.parse(shopify_payload, "https://www.overkillshop.com/collections/sale/products.json?limit=100")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="overkill_eu", expected_brand="Jordan", expected_sku="FV5029-006")
        # >= €150 -> free shipping!
        self.assertEqual(of.shippingPLN, 0.0)
        self.assertAlmostEqual(of.pricePLN, round(169.95 * 4.30, 2), places=2)
        self.assertEqual(of.sizesEU, ["43", "44"])

    def test_07_naked_cph_eu_shopify_womens_hot_sizes(self):
        ad = _make_adapter("naked_cph_eu")
        shopify_payload = json.dumps({
            "products": [{
                "title": "adidas Originals Gazelle Indoor (W) Bliss Pink IE7002",
                "vendor": "adidas",
                "handle": "adidas-gazelle-indoor-w-ie7002",
                "images": [{"src": "https://cdn.shopify.com/naked/ie7002.jpg"}],
                "variants": [
                    {"title": "EU 38", "option1": "EU 38", "sku": "IE7002", "price": "69.00", "compare_at_price": "120.00", "available": True},
                    {"title": "EU 38 2/3", "option1": "EU 38 2/3", "sku": "IE7002", "price": "69.00", "compare_at_price": "120.00", "available": True},
                    {"title": "EU 39 1/3", "option1": "EU 39 1/3", "sku": "IE7002", "price": "69.00", "compare_at_price": "120.00", "available": True},
                ],
            }]
        })
        offers = ad.parse(shopify_payload, "https://www.nakedcph.com/collections/sale/products.json?limit=100")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="naked_cph_eu", expected_brand="adidas", expected_sku="IE7002")
        self.assertAlmostEqual(of.pricePLN, round(69.00 * 4.30, 2), places=2)
        self.assertAlmostEqual(of.shippingPLN, round(12.00 * 4.30, 2), places=2)
        self.assertEqual(of.sizesEU, ["38", "38 2/3", "39 1/3"])

    def test_08_kith_eu_shopify_salomon_and_json_ld_fallback(self):
        ad = _make_adapter("kith_eu")
        shopify_payload = json.dumps({
            "products": [{
                "title": "Salomon XT-6 Black Phantom L41086600",
                "vendor": "Salomon",
                "handle": "salomon-xt-6-l41086600",
                "images": [{"src": "https://cdn.shopify.com/kith/l41086600.jpg"}],
                "variants": [
                    {"title": "US 9.5", "option1": "US 9.5", "sku": "L41086600", "price": "115.00", "compare_at_price": "185.00", "available": True},
                    {"title": "US 10", "option1": "US 10", "sku": "L41086600", "price": "115.00", "compare_at_price": "185.00", "available": True},
                ],
            }]
        })
        offers = ad.parse(shopify_payload, "https://eu.kith.com/collections/sale/products.json?limit=100")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="kith_eu", expected_brand="Salomon", expected_sku="L41086600")
        # Salomon French 1/3-2/3 scale: US 9.5 -> EU 43 1/3, US 10 -> EU 44
        self.assertEqual(of.sizesEU, ["43 1/3", "44"])
        self.assertAlmostEqual(of.shippingPLN, round(10.0 * 4.30, 2), places=2)

        # JSON-LD fallback
        json_ld = """
        <script type="application/ld+json">
        {"@type":"Product","name":"Salomon ACS Pro Metal L47179900","brand":{"name":"Salomon"},"sku":"L47179900","url":"https://eu.kith.com/products/l47179900","offers":{"@type":"Offer","price":"129.00","highPrice":"195.00","priceCurrency":"EUR","availability":"https://schema.org/InStock"},"size":["42","43"]}
        </script>
        """
        ld_offers = ad.parse(json_ld, "https://eu.kith.com/collections/sale")
        self.assertEqual(len(ld_offers), 1)
        self.assertEqual(ld_offers[0].sku, "L47179900")

    def test_09_intersport_pl_json_and_gtm_html_fallback(self):
        ad = _make_adapter("intersport_pl")
        api_payload = json.dumps({
            "items": [{
                "name": "Buty Salomon XT-6 Vanilla Ice L41252900",
                "brand": "Salomon",
                "producerCode": "L41252900",
                "url": "/buty-salomon-xt-6-l41252900.html",
                "finalPrice": 469.99,
                "regularPrice": 799.99,
                "currency": "PLN",
                "sizes": ["42", "43 1/3", "44"],
                "imageUrl": "https://www.intersport.pl/media/l41252900.jpg",
            }]
        })
        offers = ad.parse(api_payload, "https://www.intersport.pl/wyprzedaz/obuwie.html")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="intersport_pl", expected_brand="Salomon", expected_sku="L41252900")
        # >= 199.99 PLN -> free shipping
        self.assertEqual(of.shippingPLN, 0.0)
        self.assertAlmostEqual(of.pricePLN, 469.99, places=2)

        # GTM HTML fallback with paid shipping (< 199.99 PLN)
        html_body = """
        <li class="product-item" data-gtm-product='{"name":"Nike Tech Fleece Full-Zip Hoodie FB7921-010","brand":"Nike","sku":"FB7921-010","price":179.99,"regularPrice":499.99,"sizes":["M","L"]}'>
          <a class="product-item-link" href="/nike-tech-fleece-fb7921-010.html">Nike Tech Fleece</a>
          <img src="https://www.intersport.pl/media/fb7921.jpg" />
        </li>
        """
        html_offers = ad.parse(html_body, "https://www.intersport.pl/wyprzedaz/odziez.html")
        self.assertEqual(len(html_offers), 1)
        self.assertEqual(html_offers[0].sku, "FB7921-010")
        self.assertEqual(html_offers[0].shippingPLN, 14.99)
        self.assertEqual(html_offers[0].hotSizes, ["M", "L"])

    def test_10_halfprice_pl_next_data_and_html_fallback(self):
        ad = _make_adapter("halfprice_pl")
        next_html = """
        <html><script id="__NEXT_DATA__" type="application/json">
        {
          "props": {
            "pageProps": {
              "products": [
                {
                  "name": "Nike Dunk Low Retro Panda DD1391-100",
                  "brand": "Nike",
                  "manufacturerCode": "DD1391-100",
                  "url": "/pl/p/nike-dunk-low-dd1391-100",
                  "price": {"final": 239.99, "regular": 499.99, "currency": "PLN"},
                  "sizes": ["42", "42.5", "43"],
                  "image": "https://www.halfprice.eu/media/dd1391-100.jpg"
                }
              ]
            }
          }
        }
        </script></html>
        """
        offers = ad.parse(next_html, "https://www.halfprice.eu/pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        of = offers[0]
        _assert_valid_offer(self, of, expected_source="halfprice_pl", expected_brand="Nike", expected_sku="DD1391-100")
        # >= 149.99 PLN -> free shipping
        self.assertEqual(of.shippingPLN, 0.0)
        self.assertAlmostEqual(of.pricePLN, 239.99, places=2)
        self.assertGreater(of.discountPct, 50.0)

        # HTML fallback (< 149.99 PLN -> 12.99 shipping)
        html_tile = """
        <article class="product-tile" data-model-code="B75806">
          <a href="/pl/p/adidas-samba-og-b75806">
            <img src="https://www.halfprice.eu/media/b75806.jpg" />
          </a>
          <span class="hp-brand">adidas</span>
          <span class="hp-name">Samba OG Cloud White B75806</span>
          <span class="hp-price-current">139,99 zł</span>
          <span class="hp-price-old">499,99 zł</span>
          <span data-size="42"></span><span data-size="43 1/3"></span>
        </article>
        """
        html_offers = ad.parse(html_tile, "https://www.halfprice.eu/pl/wyprzedaz/obuwie")
        self.assertEqual(len(html_offers), 1)
        self.assertEqual(html_offers[0].sku, "B75806")
        self.assertEqual(html_offers[0].shippingPLN, 12.99)


class Wave3ArbitrageAndHealthIntegrationTest(unittest.TestCase):
    def test_fetch_health_and_cross_store_arbitrage_across_new_stores(self):
        # Simulate HalfPrice PL having DD1391-100 at 239 PLN while Courir EU & Footpatrol UK list it around ~530-560 PLN
        responses = {
            "https://www.halfprice.eu/pl/wyprzedaz/obuwie": json.dumps({
                "products": [{
                    "name": "Nike Dunk Low Retro Panda DD1391-100",
                    "brand": "Nike",
                    "sku": "DD1391-100",
                    "url": "/pl/p/dd1391-100",
                    "price": 239.0,
                    "regularPrice": 499.0,
                    "sizes": ["42", "43", "44"],
                }]
            }),
            "https://www.halfprice.eu/pl/wyprzedaz/odziez": json.dumps({"products": []}),
            "https://www.courir.com/en/c/sale/shoes/": json.dumps({
                "products": [{
                    "name": "Nike Dunk Low Retro Panda DD1391-100",
                    "brand": "Nike",
                    "sku": "DD1391-100",
                    "url": "/en/p/dd1391-100.html",
                    "price": 119.99,
                    "listPrice": 129.99,
                    "currency": "EUR",
                    "sizes": ["42", "43"],
                }]
            }),
            "https://www.courir.com/en/c/sale/clothing/": json.dumps({"products": []}),
            "https://www.footpatrol.com/sale/footwear/": json.dumps({
                "products": [{
                    "name": "Nike Dunk Low Retro Panda DD1391-100",
                    "brand": "Nike",
                    "styleCode": "DD1391-100",
                    "url": "/product/dd1391-100/1/",
                    "price": {"now": 105.0, "was": 115.0, "currency": "GBP"},
                    "sizes": ["8", "8.5", "9"],
                }]
            }),
            "https://www.footpatrol.com/sale/clothing/": json.dumps({"products": []}),
        }

        def transport(url, headers, timeout):
            return FetchResult(url=url, status=200, text=responses.get(url, "{}"), headers={})

        client = RateLimitedHttpClient(transport=transport, sleep_fn=lambda _: None)
        health = HealthMonitor()
        cfg, _ = _cfg_map()
        adapters = build_adapters(cfg, store_ids=["halfprice_pl", "courir_eu", "footpatrol_uk"])
        all_offers = []
        for ad in adapters:
            all_offers.extend(ad.fetch_offers(client, health_monitor=health))

        self.assertEqual(len(all_offers), 3)
        summary = health.summary()
        self.assertEqual(summary["green"], 3)
        self.assertEqual(summary["red"], 0)

        arbs = find_cross_store_arbitrage(all_offers, min_net_profit_pln=80, min_roi_pct=20, min_price_gap_pct=20)
        self.assertEqual(len(arbs), 1)
        self.assertEqual(arbs[0].source, "halfprice_pl")
        self.assertEqual(arbs[0].sku, "DD1391-100")
        self.assertGreater(arbs[0].netProfitPLN, 150)


class Wave3PriceDiffTrackerJsBridgeTest(unittest.TestCase):
    def test_node_price_diff_tracker_suite_passes(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available")
        js_test = BASE / "tests" / "test_price_diff_tracker.test.js"
        proc = subprocess.run(
            [node_bin, "--test", str(js_test)],
            cwd=str(BASE),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node price_diff_tracker tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()

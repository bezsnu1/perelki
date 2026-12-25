"""Wave 8 — 43-Store Expansion (+10 PL/EU Boutiques), Chaos Resilience & Command Center Suite."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlparse

from scanner import resell_engine
from scrapers.adapters import ADAPTER_REGISTRY, WAVE8_ADAPTERS, WAVE8_EU_ADAPTERS, WAVE8_PL_ADAPTERS
from scrapers.adapters.extra_stores import EXTRA_ADAPTERS
from scrapers.arbitrage import find_cross_store_arbitrage
from scrapers.base import FetchResult, RateLimitedHttpClient, parse_price
from scrapers.sizes import normalize_size_to_eu
from scrapers.pricing_bridge import check_circuit_breaker, update_circuit_breaker
from scrapers.runner import build_adapters, load_stores_config, run_scan

ROOT = Path(__file__).resolve().parent.parent

WAVE8_PL_IDS = ("skstore_pl", "ataf_pl", "chmielna20_pl", "runcolors_pl", "basketzone_pl")
WAVE8_EU_IDS = ("footshop_eu", "queens_eu", "sneakerbaas_eu", "shinzo_eu", "slamjam_eu")
WAVE8_ALL_IDS = WAVE8_PL_IDS + WAVE8_EU_IDS


def _make_jsonld_html(products: list[dict]) -> str:
    graph = []
    for p in products:
        graph.append({
            "@type": "Product",
            "name": p["name"],
            "brand": {"@type": "Brand", "name": p["brand"]},
            "sku": p["sku"],
            "mpn": p["sku"],
            "url": p["url"],
            "image": p.get("image", "https://cdn.example.com/shoe.jpg"),
            "size": p.get("sizes", []),
            "offers": {
                "@type": "Offer",
                "price": p["price"],
                "highPrice": p.get("orig"),
                "priceCurrency": p["currency"],
                "availability": "https://schema.org/InStock",
            },
        })
    size_tags = "".join(f'<button data-size="{s}">{s}</button>' for s in products[0].get("sizes", []))
    return (
        '<html><head><script type="application/ld+json">'
        + json.dumps({"@context": "https://schema.org", "@graph": graph})
        + "</script></head><body>"
        + size_tags
        + "</body></html>"
    )


def _make_next_data_html(items: list[dict]) -> str:
    payload = {"props": {"pageProps": {"catalog": {"products": items}}}}
    return (
        '<html><head><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(payload)
        + "</script></head><body></body></html>"
    )


class Wave8FortyThreeStoresSuite(unittest.TestCase):
    """Comprehensive Wave 8 suite (38 tests) covering +10 PL/EU adapters, chaos safety, sizing & Command Center."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_stores_config(ROOT / "config" / "stores.json")
        cls.stores_by_id = {s["id"]: s for s in cls.cfg["stores"]}
        cls.fx = cls.cfg["fxRates"]
        cls.brands = set(cls.cfg["enabledBrands"])
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls.tmpdir.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def _adapter(self, store_id: str):
        st = self.stores_by_id[store_id]
        return ADAPTER_REGISTRY[st["adapter"]](st, fx_rates=self.fx, enabled_brands=self.brands)

    # ------------------------------------------------------------------
    # 1. Registry & Config integrity (43 stores total)
    # ------------------------------------------------------------------
    def test_listing_sale_cards(self):
        for sid in ("skstore_pl", "chmielna20_pl"):
            with self.subTest(sid=sid):
                ad = self._adapter(sid)
                card = """<div class="listing-product ">
                    <a href="/shoes" class="listing-product__link" data-ga='{&quot;item_id&quot;:"DD1391-100",
                    "item_brand":"Nike","item_name":"Dunk Low","price":299,"currency":"PLN","discount":100}'></a>
                    <li class="listing-product__size">42.5</li>
                    <a class="listing-product__version-link" href="/other"></a></div>"""
                (offer,) = ad.parse(card, ad.urls[0])
                self.assertEqual((offer.sku, offer.pricePLN, offer.originalPricePLN), ("DD1391-100", 299, 399))
                self.assertIn("42.5", offer.sizesEU)
                self.assertTrue(offer.url.endswith("/shoes"))
                self.assertEqual(ad.parse(card.replace("PLN", "EUR"), ad.urls[0]), [])

    def test_sportano_nested_offer_ignores_coupon(self):
        ad = self._adapter("sportano_pl")
        card = """<div data-product='{"attributes":{"brand":"Nike","name":"Nike Dunk Low DD1391-100"},
            "finalPrice":325.50,"price":470,"stockStatus":true}'>
            <a href="/shoe" class="product-card__name">Nike</a><div class="c-price__current">240</div></div>"""
        (offer,) = ad.parse(card, ad.urls[0])
        self.assertEqual((offer.pricePLN, offer.originalPricePLN), (325.50, 470))
        self.assertEqual(ad.parse(card.replace("true", "false"), ad.urls[0]), [])

    def test_queens_microdata_requires_stock(self):
        ad = self._adapter("queens_eu")
        card = """<div itemType="http://schema.org/Product http://schema.org/ListItem">
          <meta itemProp="name" content="Nike Dunk Low"/><meta itemProp="sku" content="DD1391-100"/>
          <meta itemProp="url" content="/dunk"/><meta itemProp="price" content="79.90"/>
          <link itemProp="availability" href="https://schema.org/InStock"/></div>"""
        (offer,) = ad.parse(card, ad.urls[0])
        self.assertEqual((offer.sku, offer.rawPrice, offer.currency), ("DD1391-100", 79.9, "EUR"))
        self.assertEqual(ad.parse(card.replace("InStock", "OutOfStock"), ad.urls[0]), [])

    def test_eu_discount_not_regular_price(self):
        for sid, body in (
            ("sneakerbaas_eu", """<div class="product-overview__product">
                <a class="thumbnail__anchor" href="/shoe" title="adidas Samba OG"></a>
                <span class="thumbnail__price">€110</span><span class="thumbnail__special-price">€72</span></div>"""),
            ("shinzo_eu", """<div class="product-item">
                <a class="product_img_link" href="/shoe" title="adidas Samba OG"></a>
                <span class="price product-price reduce-price">72,00 €</span>
                <span class="old-price product-price">110 €</span></div>"""),
        ):
            with self.subTest(sid=sid):
                ad = self._adapter(sid)
                (offer,) = ad.parse(body, ad.urls[0])
                self.assertEqual(offer.rawPrice, 72)
                self.assertGreater(offer.originalPricePLN, offer.pricePLN)

    def test_ataf_excludes_children_and_coupon(self):
        ad = self._adapter("ataf_pl")
        card = """<div data-producer="adidas" class="product product-main-wrap">
            <a class="prodimage f-row" href="/shoe" title="adidas Stan Smith"></a>
            <span>140 zł z kodem</span><div class="price f-row"><p><em>249,00 zł</em></p></div></div>"""
        (offer,) = ad.parse(card, ad.urls[0])
        self.assertEqual(offer.pricePLN, 249)
        self.assertEqual(ad.parse(card.replace('Smith', 'Smith Children'), ad.urls[0]), [])

    def test_store_alias_cannot_be_its_own_comparison(self):
        def sample(sid, price):
            return self._adapter(sid).build_offer(title="Nike Dunk Low DD1391-100", url="https://warsawsneakerstore.com/dunk",
                                                  price=price, sizes=["43"])
        def compare(sid):
            return find_cross_store_arbitrage([sample("chmielna20_pl", 190), sample(sid, 680)],
                                              use_benchmarks=False, use_antifake_and_fees=False)
        self.assertTrue(compare("skstore_pl"))
        self.assertFalse(compare("ws2_pl"))

    def test_stop_after_block_or_unresolved_rate_limit(self):
        ad = self._adapter("sportano_pl")
        for code, headers in [(403, {}), (429, {}), (429, {"Retry-After": "7200"})]:
            with self.subTest(code=code, headers=headers):
                calls = []
                def transport(url, _headers, timeout):
                    calls.append(url)
                    return FetchResult(url=url, status=code, headers=headers, error_type=f"http_{code}")
                client = RateLimitedHttpClient(transport=transport, sleep_fn=lambda _: None, max_retries=2)
                self.assertEqual(ad.fetch_offers(client), [])
                self.assertEqual(calls, [ad.urls[0]])

    def test_01_registry_has_43_adapters_and_10_wave8_adapters(self):
        self.assertEqual(len(ADAPTER_REGISTRY), 43)
        self.assertEqual(len(WAVE8_PL_ADAPTERS), 5)
        self.assertEqual(len(WAVE8_EU_ADAPTERS), 5)
        self.assertEqual(len(WAVE8_ADAPTERS), 10)
        for sid in WAVE8_ALL_IDS:
            self.assertIn(sid, ADAPTER_REGISTRY)
            self.assertIn(sid, self.stores_by_id)

    def test_02_config_layers_exact_counts_19_pl_21_eu_3_resale(self):
        stores = self.cfg["stores"]
        self.assertEqual(len(stores), 43)
        self.assertEqual(len({s["id"] for s in stores}), 43)
        counts = {"pl_retail": 0, "eu_retail": 0, "pl_resale": 0}
        for s in stores:
            counts[s["layer"]] += 1
        self.assertEqual(counts, {"pl_retail": 19, "eu_retail": 21, "pl_resale": 3})

    def test_03_wave8_pl_stores_are_pln_and_eu_stores_are_eur(self):
        for sid in WAVE8_PL_IDS:
            st = self.stores_by_id[sid]
            self.assertEqual(st["layer"], "pl_retail")
            self.assertEqual(st["currency"], "PLN")
            self.assertEqual(st["country"], "PL")
            self.assertTrue(all(u.startswith("https://") for u in st["urls"]))
        for sid in WAVE8_EU_IDS:
            st = self.stores_by_id[sid]
            self.assertEqual(st["layer"], "eu_retail")
            self.assertEqual(st["currency"], "EUR")
            self.assertIn(st["country"], ("CZ", "NL", "FR", "IT"))
            self.assertTrue(all(u.startswith("https://") for u in st["urls"]))

    def test_04_build_adapters_instantiates_all_43_unique_adapters(self):
        adapters = build_adapters(self.cfg, only_enabled=True)
        self.assertEqual(len(adapters), 43)
        self.assertEqual(len({a.store_id for a in adapters}), 43)

    # ------------------------------------------------------------------
    # 2. Dedicated fixtures for all 5 new PL Retail adapters
    # ------------------------------------------------------------------
    def test_05_skstore_pl_jsonld_jordan_and_kids_gs_rejection(self):
        ad = self._adapter("skstore_pl")
        html = _make_jsonld_html([
            {
                "name": "Air Jordan 4 Retro Military Black DH6927-111",
                "brand": "Jordan",
                "sku": "DH6927-111",
                "price": 699,
                "orig": 949,
                "currency": "PLN",
                "url": "https://skstore.eu/pl/p/jordan-4-dh6927-111",
                "sizes": ["42.5", "43", "44"],
            },
            {
                "name": "Air Jordan 4 Retro GS Youth 408452-111",
                "brand": "Jordan",
                "sku": "408452-111",
                "price": 399,
                "orig": 549,
                "currency": "PLN",
                "url": "https://skstore.eu/pl/p/jordan-4-gs",
                "sizes": ["36.5", "37.5"],
            },
        ])
        offers = ad.parse(html, "https://skstore.eu/pl/wyprzedaz/buty")
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.source, "skstore_pl")
        self.assertEqual(o.sku, "DH6927-111")
        self.assertEqual(o.brand, "Jordan")
        self.assertEqual(o.pricePLN, 699.0)
        self.assertEqual(o.shippingPLN, 0.0)  # >= 299 PLN free shipping
        self.assertAlmostEqual(o.discountPct, 26.3, places=1)
        self.assertIn("43", o.sizesEU)

    def test_06_skstore_pl_html_card_fallback_and_shipping_below_299(self):
        ad = self._adapter("skstore_pl")
        html = (
            '<div class="product-card" data-sku="DD1391-100">'
            '<a href="/pl/p/dunk-dd1391-100">'
            '<span class="product-brand">Nike</span>'
            '<h3 class="product-name">Dunk Low Retro DD1391-100</h3>'
            '<span class="promo-price">279,00 zł</span>'
            '<span class="regular-price">549,00 zł</span>'
            '<span data-size="42"></span><span data-size="43"></span>'
            "</a></div>"
        )
        offers = ad.parse(html, "https://skstore.eu/pl/wyprzedaz/buty")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "DD1391-100")
        self.assertEqual(offers[0].pricePLN, 279.0)
        self.assertEqual(offers[0].shippingPLN, 14.99)
        self.assertAlmostEqual(offers[0].totalCostPLN, 293.99, places=2)

    def test_07_ataf_pl_catalog_json_nb_uk_to_eu_sizing_fix(self):
        ad = self._adapter("ataf_pl")
        payload = json.dumps({
            "products": [
                {
                    "name": "New Balance 2002R Protection Pack Rain Cloud M2002RDA",
                    "brand": {"name": "New Balance"},
                    "styleCode": "M2002RDA",
                    "url": "/p/new-balance-m2002rda",
                    "price": {"final": 449, "regular": 699, "currency": "PLN"},
                    "sizes": [
                        {"label": "UK 8.5", "available": True},
                        {"label": "UK 9", "available": True},
                        {"label": "UK 10", "available": False},
                    ],
                }
            ]
        })
        offers = ad.parse(payload, "https://www.ataf.pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.sku, "M2002RDA")
        self.assertEqual(o.brand, "New Balance")
        self.assertEqual(o.pricePLN, 449.0)
        self.assertEqual(o.shippingPLN, 0.0)  # >= 350 PLN free shipping
        # Wave 6 NB UK -> EU fix: UK 8.5 = EU 42.5, UK 9 = EU 43 (NOT 44!)
        self.assertIn("42.5", o.sizesEU)
        self.assertIn("43", o.sizesEU)
        self.assertNotIn("44.5", o.sizesEU)

    def test_08_ataf_pl_html_gtm_card_fallback_and_shipping_below_350(self):
        ad = self._adapter("ataf_pl")
        gtm = json.dumps({
            "name": "Nike Dunk Low Panda DD1391-100",
            "brand": "Nike",
            "sku": "DD1391-100",
            "price": 329,
            "oldPrice": 549,
            "sizes": ["42", "43"],
        }).replace('"', "&quot;")
        html = (
            f'<div class="product-card" data-gtm="{gtm}">'
            '<a href="/p/dunk-panda"><img data-src="https://www.ataf.pl/img/dunk.jpg"/></a>'
            '<span class="price--sale">329,00 zł</span>'
            "</div>"
        )
        offers = ad.parse(html, "https://www.ataf.pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "DD1391-100")
        self.assertEqual(offers[0].pricePLN, 329.0)
        self.assertEqual(offers[0].shippingPLN, 14.99)  # below 350 PLN threshold
        self.assertAlmostEqual(offers[0].totalCostPLN, 343.99, places=2)

    def test_09_chmielna20_pl_next_data_adidas_fractions_and_shipping(self):
        ad = self._adapter("chmielna20_pl")
        html_nd = _make_next_data_html([
            {
                "name": "adidas Handball Spezial Earth Strata IF6490",
                "brand": "adidas",
                "manufacturerCode": "IF6490",
                "url": "https://chmielna20.pl/p/spezial-if6490",
                "salePrice": 339,
                "regularPrice": 499,
                "currency": "PLN",
                "sizes": ["EU 42 2/3", "EU 43 1/3"],
            }
        ])
        offers = ad.parse(html_nd, "https://chmielna20.pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "IF6490")
        self.assertEqual(offers[0].brand, "adidas")
        self.assertIn("42 2/3", offers[0].sizesEU)
        self.assertIn("43 1/3", offers[0].sizesEU)
        self.assertEqual(offers[0].shippingPLN, 15.0)  # below 350 PLN

    def test_10_chmielna20_pl_html_card_fallback_above_free_shipping(self):
        ad = self._adapter("chmielna20_pl")
        html_card = (
            '<article class="product-item" data-sku="DD1391-100">'
            '<a href="/p/dunk-dd1391-100">'
            '<span class="product-brand">Nike</span>'
            '<h3 class="product-title">Dunk Low Retro DD1391-100</h3>'
            '<span class="sale-price">369,00 zł</span>'
            '<span class="old-price">549,00 zł</span>'
            '<span data-size="42.5"></span><span data-size="43"></span>'
            "</a></article>"
        )
        offers_html = ad.parse(html_card, "https://chmielna20.pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers_html), 1)
        self.assertEqual(offers_html[0].sku, "DD1391-100")
        self.assertEqual(offers_html[0].shippingPLN, 0.0)  # >= 350 PLN

    def test_11_runcolors_pl_embedded_json_asics_kayano(self):
        ad = self._adapter("runcolors_pl")
        body = (
            '<script>window.__CATALOG__ = {"products": ['
            '{"name":"Asics Gel-Kayano 14 Cream Black 1201A019-108","brand":"Asics",'
            '"mpn":"1201A019-108","url":"/p/kayano-14","price":{"final":499,"regular":749,"currency":"PLN"},'
            '"availableSizes":["42.5","43.5","44"]}'
            "]};</script>"
        )
        offers = ad.parse(body, "https://runcolors.pl/wyprzedaz/buty")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "1201A019-108")
        self.assertEqual(offers[0].brand, "Asics")
        self.assertEqual(offers[0].pricePLN, 499.0)
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 300 PLN

    def test_12_runcolors_pl_html_card_fallback_below_300_shipping(self):
        ad = self._adapter("runcolors_pl")
        html = (
            '<div class="product-box" data-product-code="B75806">'
            '<a href="/p/samba-b75806">'
            '<span class="brand">adidas</span>'
            '<h2 class="name">adidas Originals Samba OG B75806</h2>'
            '<span class="special-price">269,00 zł</span>'
            '<span class="was-price">499,00 zł</span>'
            '<span data-size="EU 42 2/3"></span>'
            "</a></div>"
        )
        offers = ad.parse(html, "https://runcolors.pl/wyprzedaz/buty")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "B75806")
        self.assertEqual(offers[0].shippingPLN, 14.99)
        self.assertIn("42 2/3", offers[0].sizesEU)

    def test_13_basketzone_pl_jsonld_jordan1_free_shipping(self):
        ad = self._adapter("basketzone_pl")
        html = _make_jsonld_html([
            {
                "name": "Air Jordan 1 Retro High OG Lost & Found DZ5485-612",
                "brand": "Jordan",
                "sku": "DZ5485-612",
                "price": 599,
                "orig": 849,
                "currency": "PLN",
                "url": "https://basketzone.pl/p/aj1-dz5485-612",
                "sizes": ["42.5", "43", "44"],
            }
        ])
        offers = ad.parse(html, "https://basketzone.pl/wyprzedaz/jordan")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "DZ5485-612")
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 400 PLN

    def test_14_basketzone_pl_html_card_below_400_adds_15pln_shipping(self):
        ad = self._adapter("basketzone_pl")
        html = (
            '<article class="product-tile" data-sku="553558-066">'
            '<a href="/p/aj1-low">'
            '<span class="product-brand">Jordan</span>'
            '<h3 class="product-name">Air Jordan 1 Low Bred Toe 553558-066</h3>'
            '<span class="final-price">349,00 zł</span>'
            '<span class="old-price">569,00 zł</span>'
            '<span data-size="43"></span>'
            "</a></article>"
        )
        offers = ad.parse(html, "https://basketzone.pl/wyprzedaz/jordan")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "553558-066")
        self.assertEqual(offers[0].shippingPLN, 15.0)
        self.assertEqual(offers[0].totalCostPLN, 364.0)

    # ------------------------------------------------------------------
    # 3. Dedicated fixtures for all 5 new EU -> PL Retail adapters
    # ------------------------------------------------------------------
    def test_15_footshop_eu_json_eur_conversion_and_140eur_free_shipping(self):
        ad = self._adapter("footshop_eu")
        self.assertTrue(ad.accept_json)
        payload = json.dumps({
            "data": {
                "products": [
                    {
                        "name": "adidas Samba OG Cloud White B75806",
                        "brand": "adidas",
                        "sku": "B75806",
                        "url": "https://www.footshop.eu/en/p/samba-b75806",
                        "price": {"sale": 75.0, "regular": 120.0, "currency": "EUR"},
                        "sizes": ["EU 38 2/3", "EU 39 1/3", "EU 42 2/3"],
                    },
                    {
                        "name": "Air Jordan 4 Retro Bred Reimagined FV5029-006",
                        "brand": "Jordan",
                        "sku": "FV5029-006",
                        "url": "https://www.footshop.eu/en/p/aj4-fv5029-006",
                        "price": {"sale": 165.0, "regular": 230.0, "currency": "EUR"},
                        "sizes": ["42.5", "43"],
                    },
                ]
            }
        })
        offers = ad.parse(payload, "https://www.footshop.eu/en/10-sale/sneakers")
        self.assertEqual(len(offers), 2)
        samba = next(o for o in offers if o.sku == "B75806")
        aj4 = next(o for o in offers if o.sku == "FV5029-006")
        self.assertEqual(samba.currency, "EUR")
        self.assertAlmostEqual(samba.pricePLN, round(75.0 * self.fx["EUR"], 2), places=2)
        self.assertAlmostEqual(samba.shippingPLN, round(9.0 * self.fx["EUR"], 2), places=2)  # < 140 EUR
        self.assertEqual(aj4.shippingPLN, 0.0)  # >= 140 EUR free shipping
        self.assertIn("38 2/3", samba.sizesEU)
        self.assertIn("42 2/3", samba.sizesEU)

    def test_16_footshop_eu_html_fallback_extracts_salomon(self):
        ad = self._adapter("footshop_eu")
        html = (
            '<div class="grid-product" data-mpn="L41086600">'
            '<a href="/en/p/salomon-xt6">'
            '<span class="vendor">Salomon</span>'
            '<h3 class="product__title">Salomon XT-6 Black Phantom L41086600</h3>'
            '<span class="price-current">119,00 €</span>'
            '<span class="price-regular">185,00 €</span>'
            '<span data-size="EU 43 1/3"></span>'
            "</a></div>"
        )
        offers = ad.parse(html, "https://www.footshop.eu/en/10-sale/sneakers")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "L41086600")
        self.assertEqual(offers[0].brand, "Salomon")
        self.assertIn("43 1/3", offers[0].sizesEU)

    def test_17_queens_eu_next_data_nb_9060_and_140eur_free_shipping(self):
        ad = self._adapter("queens_eu")
        html = _make_next_data_html([
            {
                "name": "New Balance 9060 Sea Salt U9060MAC",
                "brand": "New Balance",
                "styleCode": "U9060MAC",
                "url": "/p/nb-9060-u9060mac",
                "price": {"final": 109.0, "regular": 190.0, "currency": "EUR"},
                "sizes": ["42.5", "43", "44"],
            },
            {
                "name": "New Balance 990v6 Grey M990GL6",
                "brand": "New Balance",
                "styleCode": "M990GL6",
                "url": "/p/nb-990v6-m990gl6",
                "price": {"final": 155.0, "regular": 250.0, "currency": "EUR"},
                "sizes": ["43"],
            },
        ])
        offers = ad.parse(html, "https://www.queens.global/en/sale/sneakers")
        self.assertEqual(len(offers), 2)
        nb9060 = next(o for o in offers if o.sku == "U9060MAC")
        nb990 = next(o for o in offers if o.sku == "M990GL6")
        self.assertAlmostEqual(nb9060.shippingPLN, round(9.0 * self.fx["EUR"], 2), places=2)  # < 140 EUR
        self.assertEqual(nb990.shippingPLN, 0.0)  # >= 140 EUR free shipping

    def test_18_queens_eu_catalog_json_filters_zero_stock_sizes(self):
        ad = self._adapter("queens_eu")
        payload = json.dumps({
            "items": [{
                "name": "Nike Air Max 95 Neon HM4740-001",
                "brand": "Nike",
                "sku": "HM4740-001",
                "url": "/en/p/am95",
                "price": {"final": 125, "regular": 190, "currency": "EUR"},
                "sizes": [
                    {"eu": "42.5", "stock": 3},
                    {"eu": "43", "stock": 0},
                    {"eu": "44", "quantity": 0},
                ],
            }]
        })
        offers = ad.parse(payload, "https://www.queens.global/en/sale/sneakers")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sizesEU, ["42.5"])

    def test_19_sneakerbaas_eu_shopify_products_json_filters_oos_variants(self):
        ad = self._adapter("sneakerbaas_eu")
        shopify_body = json.dumps({
            "products": [
                {
                    "title": "Nike Dunk Low Grey Fog DD1391-103",
                    "vendor": "Nike",
                    "handle": "nike-dunk-low-grey-fog-dd1391-103",
                    "images": [{"src": "https://cdn.sneakerbaas.com/dunk-grey-fog.jpg"}],
                    "variants": [
                        {"title": "EU 42.5", "sku": "DD1391-103-425", "price": "79.00", "compare_at_price": "120.00", "available": True},
                        {"title": "EU 43", "sku": "DD1391-103-430", "price": "79.00", "compare_at_price": "120.00", "available": True},
                        {"title": "EU 44", "sku": "DD1391-103-440", "price": "79.00", "compare_at_price": "120.00", "available": False},
                    ],
                }
            ]
        })
        offers = ad.parse(shopify_body, "https://www.sneakerbaas.com/collections/sale/products.json")
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.source, "sneakerbaas_eu")
        self.assertEqual(o.sku, "DD1391-103")
        self.assertEqual(o.brand, "Nike")
        self.assertAlmostEqual(o.pricePLN, round(79.0 * self.fx["EUR"], 2), places=2)
        self.assertAlmostEqual(o.shippingPLN, round(12.95 * self.fx["EUR"], 2), places=2)  # < 150 EUR
        self.assertIn("42.5", o.sizesEU)
        self.assertIn("43", o.sizesEU)
        self.assertNotIn("44", o.sizesEU)

    def test_20_sneakerbaas_eu_jsonld_fallback_and_150eur_free_shipping(self):
        ad = self._adapter("sneakerbaas_eu")
        html = _make_jsonld_html([{
            "name": "New Balance 1906R Silver Metallic M1906RA",
            "brand": "New Balance",
            "sku": "M1906RA",
            "price": 155,
            "orig": 200,
            "currency": "EUR",
            "url": "https://www.sneakerbaas.com/products/m1906ra",
            "sizes": ["42.5", "43"],
        }])
        offers = ad.parse(html, "https://www.sneakerbaas.com/collections/sale")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "M1906RA")
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 150 EUR free shipping

    def test_21_shinzo_eu_prestashop_product_miniature_html_and_shipping(self):
        ad = self._adapter("shinzo_eu")
        html = (
            '<article class="product-miniature" data-sku="DZ5485-052">'
            '<a href="/en/p/jordan-1-dz5485-052">'
            '<span class="manufacturer">Jordan</span>'
            '<h3 class="product-title">Air Jordan 1 Retro High OG Washed Black DZ5485-052</h3>'
            '<span class="price-current">119,00 €</span>'
            '<span class="regular-price">189,99 €</span>'
            '<span data-size="42.5"></span><span data-size="43"></span><span data-size="44"></span>'
            "</a></article>"
        )
        offers = ad.parse(html, "https://www.shinzo.paris/en/33-sale-basketball")
        self.assertEqual(len(offers), 1)
        o = offers[0]
        self.assertEqual(o.sku, "DZ5485-052")
        self.assertEqual(o.brand, "Jordan")
        self.assertAlmostEqual(o.pricePLN, round(119.0 * self.fx["EUR"], 2), places=2)
        self.assertAlmostEqual(o.shippingPLN, round(15.0 * self.fx["EUR"], 2), places=2)  # < 200 EUR

    def test_22_shinzo_eu_jsonld_above_200eur_free_shipping(self):
        ad = self._adapter("shinzo_eu")
        html = _make_jsonld_html([{
            "name": "Air Jordan 4 Retro Military Black DH6927-111",
            "brand": "Jordan",
            "sku": "DH6927-111",
            "price": 205,
            "orig": 240,
            "currency": "EUR",
            "url": "https://www.shinzo.paris/en/p/aj4",
            "sizes": ["43"],
        }])
        offers = ad.parse(html, "https://www.shinzo.paris/en/33-sale-basketball")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 200 EUR free shipping

    def test_23_slamjam_eu_shopify_salomon_xt6_and_asics_gt2160(self):
        ad = self._adapter("slamjam_eu")
        shopify_body = json.dumps({
            "products": [
                {
                    "title": "Salomon XT-6 Black Phantom L41086600",
                    "vendor": "Salomon",
                    "handle": "salomon-xt-6-black-l41086600",
                    "images": [{"src": "https://cdn.slamjam.com/xt6.jpg"}],
                    "variants": [
                        {"title": "EU 42 2/3", "sku": "L41086600-42", "price": "115.00", "compare_at_price": "185.00", "available": True},
                        {"title": "EU 43 1/3", "sku": "L41086600-43", "price": "115.00", "compare_at_price": "185.00", "available": True},
                    ],
                },
                {
                    "title": "Asics GT-2160 White Pure Silver 1203A275-101",
                    "vendor": "Asics",
                    "handle": "asics-gt-2160-1203a275-101",
                    "images": [{"src": "https://cdn.slamjam.com/gt2160.jpg"}],
                    "variants": [
                        {"title": "EU 43.5", "sku": "1203A275-101-435", "price": "85.00", "compare_at_price": "135.00", "available": True},
                    ],
                },
            ]
        })
        offers = ad.parse(shopify_body, "https://www.slamjam.com/collections/sale-footwear/products.json")
        self.assertEqual(len(offers), 2)
        xt6 = next(o for o in offers if o.sku == "L41086600")
        gt = next(o for o in offers if o.sku == "1203A275-101")
        self.assertEqual(xt6.brand, "Salomon")
        self.assertIn("42 2/3", xt6.sizesEU)
        self.assertIn("43 1/3", xt6.sizesEU)
        self.assertEqual(gt.brand, "Asics")
        self.assertIn("43.5", gt.sizesEU)
        self.assertAlmostEqual(xt6.shippingPLN, round(15.0 * self.fx["EUR"], 2), places=2)  # < 250 EUR

    def test_24_slamjam_eu_next_data_above_250eur_free_shipping(self):
        ad = self._adapter("slamjam_eu")
        html = _make_next_data_html([{
            "name": "New Balance 991v2 Made in UK U991GL2",
            "brand": "New Balance",
            "styleCode": "U991GL2",
            "url": "/p/nb-u991gl2",
            "price": {"final": 260, "regular": 310, "currency": "EUR"},
            "sizes": ["42.5", "43"],
        }])
        offers = ad.parse(html, "https://www.slamjam.com/collections/sale-footwear")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 250 EUR

    # ------------------------------------------------------------------
    # 4. Chaos / Fuzz Resilience (ALL 10 Wave 8 + ALL 10 Wave 5 adapters!)
    # ------------------------------------------------------------------
    def test_25_chaos_fuzz_all_10_wave8_adapters_never_crash_on_hostile_payloads(self):
        hostile_payloads = [
            "",
            "\x00\x00\x00",
            "\ufeff   {{{not json",
            '{"products": null, "items": "str", "data": ["list"]}',
            '{"products": [null, 123, "bad", {"name": null, "brand": ["bad"], "price": "broken", "sizes": [null, {"size": "43", "available": false}]}]}',
            '<script id="__NEXT_DATA__">{invalid json</script>',
            '<script id="__NEXT_DATA__">{"props": "not-a-dict"}</script>',
            '<script type="application/ld+json">[{"@type": "Product", "brand": 999, "offers": "oops"}]</script>',
            '<div class="product-card" data-gtm="{broken"><a href=""></a></div>',
            "\ufeff" + ("<div>noise</div>" * 200),
        ]
        for sid in WAVE8_ALL_IDS:
            ad = self._adapter(sid)
            url = self.stores_by_id[sid]["urls"][0]
            for payload in hostile_payloads:
                res = ad.parse(payload, url)
                self.assertIsInstance(res, list, f"Wave 8 adapter {sid} crashed or returned non-list")

    def test_26_chaos_fuzz_all_10_wave5_extra_stores_hardened_against_nondict_and_nulls(self):
        hostile_payloads = [
            "",
            "\x00\ufeff{\"products\": [{\"brand\": [\"x\"], \"price\": \"not-dict\", \"data\": 42}]}",
            '<div class="product-item" data-tc-product="[]" data-gtm-product="123" data-gtm="null"><a href="/x"></a></div>',
            '<script id="__NEXT_DATA__">{"props": {"pageProps": {"catalog": "str"}}}</script>',
            '{"data": "not-a-dict", "items": [null, "bad"]}',
        ]
        extra_stores = [s for s in self.cfg["stores"] if s["adapter"] in EXTRA_ADAPTERS]
        self.assertEqual(len(extra_stores), 10)
        for st in extra_stores:
            ad = self._adapter(st["id"])
            url = st["urls"][0]
            for payload in hostile_payloads:
                res = ad.parse(payload, url)
                self.assertIsInstance(res, list, f"Wave 5 adapter {st['id']} crashed or returned non-list")

    # ------------------------------------------------------------------
    # 5. Wave 6 Sizing & Price Parsing Sync Verification
    # ------------------------------------------------------------------
    def test_27_synced_wave6_nb_mens_and_womens_uk_to_eu_sizing(self):
        self.assertEqual(normalize_size_to_eu("UK 8.5", brand="New Balance", gender="m"), "42.5")
        self.assertEqual(normalize_size_to_eu("UK 9", brand="New Balance", gender="m"), "43")
        self.assertEqual(normalize_size_to_eu("US 9.5", brand="New Balance", gender="m"), "43")
        self.assertEqual(normalize_size_to_eu("UK 5.5", brand="New Balance", gender="w"), "38.5")

    def test_28_synced_wave6_adidas_salomon_asics_nike_sizing_and_parse_price(self):
        self.assertEqual(normalize_size_to_eu("EU 42 2/3", brand="adidas"), "42 2/3")
        self.assertEqual(normalize_size_to_eu("EU 43 1/3", brand="Salomon"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("UK 8.5", brand="Nike", gender="m"), "43")
        self.assertEqual(normalize_size_to_eu("US 9.5", brand="Asics", gender="m"), "43.5")
        self.assertEqual(parse_price("1 299,00 zł"), 1299.0)
        self.assertEqual(parse_price("1.299,99 €"), 1299.99)
        self.assertEqual(parse_price("1,299.50 USD"), 1299.5)
        self.assertEqual(parse_price("189,50\xa0PLN"), 189.5)
        self.assertEqual(parse_price(None), 0.0)
        self.assertEqual(parse_price("NaN"), 0.0)

    # ------------------------------------------------------------------
    # 6. Cross-Store Arbitrage & Above-Retail Hype Valuation
    # ------------------------------------------------------------------
    def test_29_cross_store_arbitrage_detects_wave8_slamjam_below_pl_market(self):
        sj = self._adapter("slamjam_eu")
        rc = self._adapter("runcolors_pl")
        ch = self._adapter("chmielna20_pl")

        o_sj = sj.parse(json.dumps({
            "products": [{
                "name": "Salomon XT-6 Black L41086600",
                "brand": "Salomon",
                "sku": "L41086600",
                "url": "https://www.slamjam.com/p/xt6",
                "price": {"final": 95, "regular": 185, "currency": "EUR"},
                "sizes": ["42 2/3", "43 1/3"],
            }]
        }), "https://www.slamjam.com/collections/sale-footwear")
        o_rc = rc.parse(json.dumps({
            "products": [{
                "name": "Salomon XT-6 Black L41086600",
                "brand": "Salomon",
                "sku": "L41086600",
                "url": "https://runcolors.pl/p/xt6",
                "price": {"final": 799, "regular": 849, "currency": "PLN"},
                "sizes": ["42 2/3", "43 1/3"],
            }]
        }), "https://runcolors.pl/wyprzedaz/buty")
        o_ch = ch.parse(json.dumps({
            "products": [{
                "name": "Salomon XT-6 Black L41086600",
                "brand": "Salomon",
                "sku": "L41086600",
                "url": "https://chmielna20.pl/p/xt6",
                "price": {"final": 829, "regular": 869, "currency": "PLN"},
                "sizes": ["43 1/3"],
            }]
        }), "https://chmielna20.pl/wyprzedaz/obuwie")

        arbs = find_cross_store_arbitrage(o_sj + o_rc + o_ch, min_net_profit_pln=80, min_roi_pct=15)
        self.assertEqual(len(arbs), 1)
        self.assertEqual(arbs[0].sku, "L41086600")
        self.assertEqual(arbs[0].source, "slamjam_eu")
        self.assertGreater(arbs[0].netProfitPLN, 120)

    def test_30_arbitrage_above_retail_hype_benchmark_rescues_aj4_without_p2p_comp(self):
        sk = self._adapter("skstore_pl")
        bz = self._adapter("basketzone_pl")
        fs = self._adapter("footshop_eu")

        o_sk = sk.parse(_make_jsonld_html([{
            "name": "Air Jordan 4 Retro Military Black DH6927-111",
            "brand": "Jordan",
            "sku": "DH6927-111",
            "price": 730,
            "orig": 999,
            "currency": "PLN",
            "url": "https://skstore.eu/p/aj4",
            "sizes": ["42.5", "43"],
        }]), "https://skstore.eu/pl/wyprzedaz/buty")
        o_bz = bz.parse(_make_jsonld_html([{
            "name": "Air Jordan 4 Retro Military Black DH6927-111",
            "brand": "Jordan",
            "sku": "DH6927-111",
            "price": 1050,
            "orig": 1050,
            "currency": "PLN",
            "url": "https://basketzone.pl/p/aj4",
            "sizes": ["43"],
        }]), "https://basketzone.pl/wyprzedaz/jordan")
        o_fs = fs.parse(json.dumps({
            "products": [{
                "name": "Air Jordan 4 Retro Military Black DH6927-111",
                "brand": "Jordan",
                "sku": "DH6927-111",
                "url": "https://www.footshop.eu/en/p/aj4",
                "price": {"final": 245, "regular": 245, "currency": "EUR"},
                "sizes": ["43"],
            }]
        }), "https://www.footshop.eu/en/10-sale/sneakers")

        arbs = find_cross_store_arbitrage(o_sk + o_bz + o_fs, min_net_profit_pln=100, min_roi_pct=20)
        self.assertEqual(len(arbs), 1)
        self.assertEqual(arbs[0].source, "skstore_pl")
        self.assertGreaterEqual(arbs[0].resaleReferencePLN, 1400)
        self.assertGreater(arbs[0].netProfitPLN, 400)

    # ------------------------------------------------------------------
    # 7. All 40 Retail Domains Whitelisted in Python + Node Anti-Fake
    # ------------------------------------------------------------------
    def test_31_all_10_wave8_retail_domains_whitelisted_in_python_and_js(self):
        wave8_urls = [(sid, self.stores_by_id[sid]["urls"][0]) for sid in WAVE8_ALL_IDS]
        for sid, url in wave8_urls:
            host = urlparse(url).netloc.lower().removeprefix("www.")
            self.assertTrue(
                resell_engine._is_trusted_retail_domain(host),
                f"Wave 8 store {sid} ({host}) missing from resell_engine TRUSTED_RETAIL_DOMAINS",
            )

        js = (
            "const af = require('./scripts/antifake_detector.js');"
            "const pairs = JSON.parse(process.argv[1]);"
            "console.log(JSON.stringify(pairs.filter(([, u]) => !af.detectPlatform({ url: u }).isAuthorizedRetail)));"
        )
        r = subprocess.run(["node", "-e", js, json.dumps(wave8_urls)], cwd=str(ROOT), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout), [])

    # ------------------------------------------------------------------
    # 8. Circuit Breaker Isolation & Runner Live Scan on Wave 8 Stores
    # ------------------------------------------------------------------
    def test_32_circuit_breaker_isolates_tripped_wave8_store_without_blocking_others(self):
        cb_path = self.tmp / "wave8_cb.json"
        t0 = 1798300000000
        all_ids = [s["id"] for s in self.cfg["stores"]]
        self.assertEqual(len(all_ids), 43)

        for step in range(2):
            outcomes = [
                {
                    "storeId": sid,
                    "status": "red" if sid == "slamjam_eu" else "green",
                    "httpStatus": 403 if sid == "slamjam_eu" else 200,
                    "errorType": "http_403" if sid == "slamjam_eu" else "none",
                }
                for sid in all_ids
            ]
            update_circuit_breaker(outcomes, state_path=cb_path, save_state=True, total_configured=43, now_ms=t0 + step * 1000)

        plan = check_circuit_breaker(all_ids, state_path=cb_path, now_ms=t0 + 60_000)
        self.assertEqual(plan["skipped"], ["slamjam_eu"])
        self.assertEqual(len(plan["active"]), 42)
        self.assertIn("footshop_eu", plan["active"])
        self.assertIn("skstore_pl", plan["active"])

    def test_33_runner_live_scan_on_wave8_subset_with_mock_transport(self):
        def transport(url: str, headers: dict, timeout: float = 15.0) -> FetchResult:
            host = urlparse(url).netloc.lower()
            if "skstore.eu" in host:
                body = _make_jsonld_html([{
                    "name": "Air Jordan 4 Military Black DH6927-111",
                    "brand": "Jordan",
                    "sku": "DH6927-111",
                    "price": 620,
                    "orig": 949,
                    "currency": "PLN",
                    "url": "https://skstore.eu/p/aj4",
                    "sizes": ["42.5", "43"],
                }])
                return FetchResult(url=url, status=200, text=body, latency_ms=10)
            if "footshop.eu" in host:
                body = json.dumps({
                    "products": [{
                        "name": "Air Jordan 4 Military Black DH6927-111",
                        "brand": "Jordan",
                        "sku": "DH6927-111",
                        "url": "https://www.footshop.eu/en/p/aj4",
                        "price": {"final": 220, "regular": 240, "currency": "EUR"},
                        "sizes": ["42.5", "43"],
                    }]
                })
                return FetchResult(url=url, status=200, text=body, latency_ms=12)
            return FetchResult(url=url, status=200, text="<html></html>", latency_ms=5)

        client = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, sleep_fn=lambda _: None, transport=transport)
        snap = run_scan(
            config_path=ROOT / "config" / "stores.json",
            store_ids=["skstore_pl", "footshop_eu"],
            client=client,
            use_sku_cache=False,
        )
        self.assertEqual(snap["storesScanned"], 2)
        self.assertEqual(snap["health"]["green"], 2)
        self.assertEqual(snap["offersCount"], 2)
        self.assertGreaterEqual(snap["arbitrageCount"], 1)

    # ------------------------------------------------------------------
    # 9. Command Center Build-Only, UI Sync, CI Workflows & Security
    # ------------------------------------------------------------------
    def test_34_command_center_build_only_cli_generates_valid_v8_ui(self):
        out_dir = self.tmp / "cc_build_only"
        r = subprocess.run(
            ["node", "scripts/command_center_server.js", "--build-only", "--out", str(out_dir)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(r.stdout)
        self.assertTrue(info["ok"])
        self.assertEqual(info["storesConfigured"], 43)

        idx = out_dir / "index.html"
        data_json = out_dir / "data.json"
        qf = out_dir / "quick_flip.html"
        self.assertTrue(idx.exists())
        self.assertTrue(data_json.exists())
        self.assertTrue(qf.exists())

        html = idx.read_text(encoding="utf-8")
        self.assertIn("UNIFIED v8 · 43 SKLEPY", html)
        self.assertIn("footshop_eu", html)
        self.assertIn("slamjam_eu", html)

        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S | re.I)
        self.assertEqual(len(scripts), 1)
        js_tmp = self.tmp / "cc_inline.js"
        js_tmp.write_text(scripts[0], encoding="utf-8")
        chk = subprocess.run(["node", "--check", str(js_tmp)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"Command Center inline JS syntax error: {chk.stderr}")

        parsed_data = json.loads(data_json.read_text(encoding="utf-8"))
        self.assertEqual(parsed_data["version"], "8.0.0")
        self.assertEqual(parsed_data["storesConfigured"], 43)
        self.assertEqual(parsed_data["health"]["totalStores"], 43)

    def test_35_quick_flip_html_synced_with_all_10_wave8_stores(self):
        qf_html = (ROOT / "scanner" / "quick_flip.html").read_text(encoding="utf-8")
        for sid in WAVE8_EU_IDS:
            self.assertIn(sid, qf_html, f"quick_flip.html missing Wave 8 EU store {sid}")
        for dom in ("skstore.eu", "ataf.pl", "chmielna20.pl", "runcolors.pl", "basketzone.pl", "footshop.eu", "queens.global", "sneakerbaas.com", "shinzo.paris", "slamjam.com"):
            self.assertIn(dom, qf_html, f"quick_flip.html missing Wave 8 retail domain {dom}")

    def test_36_flip_dashboard_html_contains_all_5_wave8_eu_import_options(self):
        dash = (ROOT / "scanner" / "flip_dashboard.html").read_text(encoding="utf-8")
        self.assertIn("UNIFIED v8 · 43 SKLEPY", dash)
        for sid in WAVE8_EU_IDS:
            self.assertIn(f'value="{sid}"', dash, f"flip_dashboard.html missing #impStore option {sid}")

    def test_37_workflows_cover_43_stores_and_wave8_tests(self):
        for wf_name in ("ci.yml", "scan.yml", "deploy-site.yml"):
            txt = (ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8")
            self.assertIn("test_wave8_command_center_and_stores.test.js", txt, f"{wf_name} missing Wave 8 Node test")
        ci_txt = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/command_center_server.js", ci_txt)
        self.assertIn("== 43", ci_txt)

    def test_38_wave8_files_zero_hardcoded_secrets(self):
        secret_patterns = [
            re.compile(r"\b\d{8,11}:[A-Za-z0-9_-]{30,}\b"),
            re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+"),
            re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
            re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        ]
        files = [
            "scrapers/adapters/wave8_stores.py",
            "scrapers/adapters/extra_stores.py",
            "scrapers/adapters/__init__.py",
            "scripts/command_center_server.js",
            "scripts/import_cost_calc.js",
            "scripts/antifake_detector.js",
            "scripts/quick_flip_bookmarklet.js",
            "scripts/build_quick_flip_html.js",
            "scanner/flip_dashboard.html",
            "config/stores.json",
            "package.json",
        ]
        for rel in files:
            txt = (ROOT / rel).read_text(encoding="utf-8")
            for rx in secret_patterns:
                self.assertIsNone(rx.search(txt), f"Hardcoded secret pattern found in {rel}")


if __name__ == "__main__":
    unittest.main()

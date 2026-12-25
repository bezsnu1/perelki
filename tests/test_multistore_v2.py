"""Comprehensive unit & integration test suite for Multi-Store Resell Scanner v2.

Covers:
  - Master config/stores.json integrity & plugin registry (all 23 stores across 3 layers)
  - Dedicated realistic fixtures for EVERY SINGLE ONE of the 23 store adapters (12 PL, 8 EU, 3 Resale)
  - 6-Brand SKU extractor (scrapers/sku.py AND scripts/sku_extractor.js parity via Node.js) + false-positive guards
  - US / UK / CM / JP -> EU size mapping, HOT size tagging, kids (GS/TD/PS) & fake/used guards
  - EUR / GBP / USD -> PLN currency conversion, EU shipping & free-shipping thresholds, env overrides
  - RateLimitedHttpClient (rate limiting, header rotation, retry/backoff on 429/503/timeout, 403 block)
  - HealthMonitor (green / yellow / red transitions, consecutive failures, atomic save)
  - Cross-Store SKU Arbitrage (320 PLN vs 650+ PLN across stores without Google Lens)
  - Real-Time Sniper Alerts (scripts/sniper_alerts.js via Node.js: .env, gating, Telegram/Discord, cooldown & price-drop re-alert)
  - Mobile-First Fast Flip & Health Dashboard rendering + XSS safety
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from scrapers.adapters import (
    ADAPTER_REGISTRY,
    build_adapters,
    create_adapter,
    load_stores_config,
)
from scrapers.arbitrage import build_lookup_links, find_cross_store_arbitrage
from scrapers.base import NormalizedOffer
from scrapers.currency import calculate_shipping_pln, convert_to_pln, resolve_fx_rates
from scrapers.dashboard import render_dashboard
from scrapers.health import HealthMonitor
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.runner import run_scan
from scrapers.sizes import (
    detect_condition_and_authenticity,
    extract_hot_sizes,
    is_kids_or_youth,
    normalize_size_to_eu,
    normalize_sizes_list,
)
from scrapers.sku import detect_model, extract_sku

REQUIRED_OFFER_FIELDS = {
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
}


class ConfigAndRegistryTest(unittest.TestCase):
    def test_all_23_stores_configured_and_registered(self):
        cfg = load_stores_config(BASE / "config" / "stores.json")
        stores = cfg["stores"]
        self.assertEqual(len(stores), 43)
        by_layer = {"pl_retail": 0, "eu_retail": 0, "pl_resale": 0}
        ids = set()
        for st in stores:
            self.assertIn(st["adapter"], ADAPTER_REGISTRY)
            self.assertNotIn(st["id"], ids)
            ids.add(st["id"])
            by_layer[st["layer"]] += 1
        self.assertEqual(by_layer["pl_retail"], 19)
        self.assertEqual(by_layer["eu_retail"], 21)
        self.assertEqual(by_layer["pl_resale"], 3)

    def test_enable_disable_toggle_and_brand_filtering(self):
        cfg = load_stores_config(BASE / "config" / "stores.json")
        cfg_copy = json.loads(json.dumps(cfg))
        cfg_copy["stores"][0]["enabled"] = False
        adapters = build_adapters(cfg_copy, only_enabled=True)
        self.assertEqual(len(adapters), 42)
        self.assertNotIn(cfg_copy["stores"][0]["id"], {a.store_id for a in adapters})

        eu_only = build_adapters(cfg, layers=["eu_retail"])
        self.assertEqual(len(eu_only), 21)
        self.assertTrue(all(a.layer == "eu_retail" for a in eu_only))

    def test_env_example_contains_no_real_secrets(self):
        env_example = (BASE / ".env.example").read_text(encoding="utf-8")
        for key in ("TELEGRAM_BOT_TOKEN=", "TELEGRAM_CHAT_ID=", "DISCORD_WEBHOOK_URL=", "FX_EUR_PLN=", "ENABLED_BRANDS="):
            self.assertIn(key, env_example)
        self.assertNotRegex(env_example, r"TELEGRAM_BOT_TOKEN=\d{6,}:[A-Za-z0-9_-]{20,}")
        self.assertNotRegex(env_example, r"https://discord\.com/api/webhooks/\d+/")


class SixBrandSkuExtractorTest(unittest.TestCase):
    VECTORS = [
        # (brand_hint, text, expected_sku, expected_brand, expected_model)
        ("Nike", "Nike Dunk Low Retro Panda DD1391-100 Black White", "DD1391-100", "Nike", "Dunk Low"),
        ("Nike", "Nike Air Force 1 '07 CW2288 111 White", "CW2288-111", "Nike", "Air Force 1"),
        ("Jordan", "Air Jordan 1 Retro High OG Lost & Found DZ5485-612", "DZ5485-612", "Jordan", "Air Jordan 1"),
        ("Jordan", "Air Jordan 1 Mid 554724-074 Black Red", "554724-074", "Jordan", "Air Jordan 1"),
        ("adidas", "adidas Samba OG Core Black B75807", "B75807", "adidas", "Samba OG"),
        ("adidas", "adidas Handball Spezial IG6194 Earth Strata", "IG6194", "adidas", "Handball Spezial"),
        ("adidas", "adidas Campus 00s HQ8708 Grey", "HQ8708", "adidas", "Campus 00s"),
        ("adidas", "adidas Gazelle Indoor GZ1234 Blue", "GZ1234", "adidas", "Gazelle"),
        ("adidas", "adidas SL 72 RS ID1234 / JI1234", "ID1234", "adidas", "SL 72"),
        ("adidas", "adidas Samba OG JI1234 Cream", "JI1234", "adidas", "Samba OG"),
        ("New Balance", "New Balance 2002R Protection Pack Rain Cloud M2002RDA", "M2002RDA", "New Balance", "2002R"),
        ("New Balance", "New Balance 9060 Sea Salt U9060ECA", "U9060ECA", "New Balance", "9060"),
        ("New Balance", "New Balance 1906R Metallic Silver M1906RA", "M1906RA", "New Balance", "1906R"),
        ("New Balance", "New Balance 550 White Green BB550WT1", "BB550WT1", "New Balance", "550"),
        ("New Balance", "New Balance 990v6 Made in USA Grey U990GL6", "U990GL6", "New Balance", "990v6"),
        ("Asics", "Asics Gel-Kayano 14 Cream Black Metallic 1201A019-001", "1201A019-001", "Asics", "Gel-Kayano 14"),
        ("Asics", "Asics Gel-NYC Graphite Grey 1203A383-100", "1203A383-100", "Asics", "Gel-NYC"),
        ("Asics", "Asics GT-2160 White Pure Silver 1203A275-100", "1203A275-100", "Asics", "GT-2160"),
        ("Salomon", "Salomon XT-6 Black Phantom L41086600", "L41086600", "Salomon", "XT-6"),
        ("Salomon", "Salomon ACS Pro Lunar Rock L47445300", "L47445300", "Salomon", "ACS Pro"),
    ]

    FALSE_POSITIVE_TRAPS = [
        ("adidas", "adidas bluza antyelektrostatyczne SS2025 FW2026 EU2025 PL1234 XL2025"),
        ("adidas", "adidas Originals GT2160 EAN 5901234567890 ?srsltid=GZ9999"),
        ("New Balance", "New Balance 2002R Grey 9060 550 without style code"),
        ("Nike", "Nike Dunk Low SS2025-100 EU2025-001"),
        ("Salomon", "Salomon XT-6 L40000000 EAN 0195751234567"),
        ("Asics", "Asics Gel-Kayano 14 model 2025"),
    ]

    def test_python_and_js_sku_extractor_parity_all_6_brands(self):
        js_script = """
        const ext = require('./scripts/sku_extractor.js');
        const vectors = JSON.parse(process.argv[1]);
        const out = vectors.map(([brand, text]) => ext.extractSku(text, { brand }));
        process.stdout.write(JSON.stringify(out));
        """
        proc = subprocess.run(
            ["node", "-e", js_script, json.dumps([[b, t] for b, t, *_ in self.VECTORS])],
            cwd=str(BASE),
            capture_output=True,
            text=True,
            check=True,
        )
        js_results = json.loads(proc.stdout)

        for idx, (brand, text, exp_sku, exp_brand, exp_model) in enumerate(self.VECTORS):
            py_res = extract_sku(title=text, brand=brand)
            js_res = js_results[idx]
            self.assertEqual(py_res["sku"], exp_sku, f"Python SKU mismatch for {text}")
            self.assertEqual(js_res["sku"], exp_sku, f"JS SKU mismatch for {text}")
            self.assertEqual(py_res["brand"], exp_brand)
            self.assertEqual(js_res["brand"], exp_brand)
            self.assertEqual(py_res["model"], exp_model)
            self.assertEqual(js_res["model"], exp_model)

    def test_false_positive_traps_rejected_in_both_python_and_js(self):
        js_script = """
        const ext = require('./scripts/sku_extractor.js');
        const traps = JSON.parse(process.argv[1]);
        const out = traps.map(([brand, text]) => ext.extractSku(text, { brand }));
        process.stdout.write(JSON.stringify(out));
        """
        proc = subprocess.run(
            ["node", "-e", js_script, json.dumps(self.FALSE_POSITIVE_TRAPS)],
            cwd=str(BASE),
            capture_output=True,
            text=True,
            check=True,
        )
        js_results = json.loads(proc.stdout)

        for idx, (brand, text) in enumerate(self.FALSE_POSITIVE_TRAPS):
            py_res = extract_sku(title=text, brand=brand)
            js_res = js_results[idx]
            self.assertEqual(py_res["sku"], "", f"Python FP on: {text} -> {py_res}")
            self.assertEqual(js_res["sku"], "", f"JS FP on: {text} -> {js_res}")

        # Also verify adidas Z.N.E. does NOT match "antyelektrostatyczne"
        self.assertEqual(detect_model("adidas", "adidas koszulka antyelektrostatyczne"), "")
        self.assertEqual(detect_model("adidas", "adidas Z.N.E. Full-Zip Hoodie"), "Z.N.E.")


class SizesAndCurrencyTest(unittest.TestCase):
    def test_us_uk_cm_jp_to_eu_conversion(self):
        self.assertEqual(normalize_size_to_eu("US 9"), "42.5")
        self.assertEqual(normalize_size_to_eu("US 9.5"), "43")
        self.assertEqual(normalize_size_to_eu("UK 8.5"), "43")
        self.assertEqual(normalize_size_to_eu("27.5 CM"), "43")
        self.assertEqual(normalize_size_to_eu("JP 275"), "43")
        self.assertEqual(normalize_size_to_eu("US W 8.5", gender="w"), "40")
        self.assertEqual(normalize_size_to_eu("US 9", brand="adidas"), "42 2/3")
        self.assertEqual(normalize_size_to_eu("UK 8.5", brand="adidas"), "42 2/3")
        self.assertEqual(normalize_size_to_eu("US9.0,EU42.5,UK8.0"), "42.5")
        self.assertEqual(normalize_size_to_eu("42 / Black / White"), "42")

        normalized = normalize_sizes_list(["US 10", "UK 8", "42", "27.5 CM", "42.5"])
        self.assertEqual(normalized, ["42", "42.5", "43", "44"])
        self.assertEqual(extract_hot_sizes(normalized), ["42", "42.5", "43", "44"])

    def test_kids_and_fake_used_guards(self):
        self.assertTrue(is_kids_or_youth("Nike Dunk Low (GS) Panda")[0])
        self.assertTrue(is_kids_or_youth("Air Jordan 1 Retro TD")[0])
        self.assertTrue(is_kids_or_youth("adidas Samba Junior Dziecięce")[0])
        self.assertTrue(is_kids_or_youth("Nike Air Force 1", raw_sizes=["3.5Y", "4Y", "5Y"])[0])
        self.assertFalse(is_kids_or_youth("Nike Dunk Low Retro Panda", raw_sizes=["42", "43"])[0])

        cond, fake, _ = detect_condition_and_authenticity("Nike Dunk Low LJR Batch 1:1 replika", is_resale=True)
        self.assertTrue(fake)
        self.assertEqual(cond, "rejected_fake")

        cond2, fake2, _ = detect_condition_and_authenticity("Nike Dunk Low używane raz założone", is_resale=True)
        self.assertFalse(fake2)
        self.assertEqual(cond2, "used")

        cond3, fake3, _ = detect_condition_and_authenticity("Nike Dunk Low DD1391-100 DS", condition_raw="Nowe z metką", is_resale=True)
        self.assertFalse(fake3)
        self.assertEqual(cond3, "new_with_tags")

    def test_eur_gbp_to_pln_and_shipping_thresholds(self):
        rates = resolve_fx_rates({"EUR": 4.30, "GBP": 5.05}, env={"FX_EUR_PLN": "4.40"})
        self.assertAlmostEqual(rates["EUR"], 4.40)
        self.assertAlmostEqual(convert_to_pln(70.0, "EUR", rates), 308.0)
        self.assertAlmostEqual(convert_to_pln(100.0, "GBP", rates), 505.0)
        # Below free shipping threshold (150 EUR) -> pays 10 EUR shipping = 44 PLN
        self.assertAlmostEqual(calculate_shipping_pln(70.0, "EUR", 10.0, 150.0, rates), 44.0)
        # Above free shipping threshold -> 0 PLN shipping
        self.assertAlmostEqual(calculate_shipping_pln(160.0, "EUR", 10.0, 150.0, rates), 0.0)


class All23StoreAdaptersFixtureTest(unittest.TestCase):
    """Dedicated fixture verification for EVERY SINGLE ONE of the 23 store adapters."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = load_stores_config(BASE / "config" / "stores.json")
        cls.store_by_id = {s["id"]: s for s in cls.cfg["stores"]}

    def _adapter(self, store_id: str):
        return create_adapter(self.store_by_id[store_id], config=self.cfg)

    def _assert_valid_offer(self, offer: NormalizedOffer, *, source: str, brand: str, sku: str, min_pln: float = 50.0):
        d = offer.to_dict()
        self.assertTrue(REQUIRED_OFFER_FIELDS.issubset(d.keys()))
        self.assertEqual(offer.source, source)
        self.assertEqual(offer.brand, brand)
        self.assertEqual(offer.sku, sku)
        self.assertEqual(offer.styleCode, sku)
        self.assertGreaterEqual(offer.pricePLN, min_pln)
        self.assertTrue(offer.url.startswith("https://"))
        self.assertTrue(offer.fetchedAt.endswith("Z"))

    # --- Layer 1: 12 PL Retail / Outlet Stores ---
    def test_01_eobuwie_adapter(self):
        ad = self._adapter("eobuwie_pl")
        payload = json.dumps({
            "products": [{
                "name": "New Balance 2002R M2002RDA Rain Cloud",
                "brand": "New Balance",
                "sku": "M2002RDA",
                "url": "/p/new-balance-2002r-m2002rda",
                "price": {"final": 319.99, "regular": 699.99},
                "sizes": [{"label": "42", "available": True}, {"label": "43", "available": True}, {"label": "44", "available": False}],
                "image": "https://img.eobuwie.pl/m2002rda.jpg",
            }]
        })
        offers = ad.parse(payload, "https://eobuwie.com.pl/c/wyprzedaz/sneakersy")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="eobuwie_pl", brand="New Balance", sku="M2002RDA")
        self.assertEqual(offers[0].sizesEU, ["42", "43"])
        self.assertGreater(offers[0].discountPct, 50.0)

    def test_02_modivo_adapter(self):
        ad = self._adapter("modivo_pl")
        html = """
        <ul>
          <li data-product-card data-sku="1201A019-001">
            <a href="/p/asics-gel-kayano-14-1201a019-001">
              <img data-src="https://img.modivo.pl/kayano.jpg" />
              <span class="brand">Asics</span>
              <span class="product-name">Sneakersy Gel-Kayano 14 Black Metallic</span>
            </a>
            <span class="final-price">389,00 zł</span>
            <span class="regular-price">699,99 zł</span>
            <span class="size">42.5</span><span class="size">43.5</span>
          </li>
        </ul>
        """
        offers = ad.parse(html, "https://modivo.pl/c/mezczyzni/wyprzedaz")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="modivo_pl", brand="Asics", sku="1201A019-001")
        self.assertEqual(offers[0].model, "Gel-Kayano 14")

    def test_03_sizeer_adapter(self):
        ad = self._adapter("sizeer_pl")
        html = """
        <div class="b-itemList_item" data-ga-offer='{"name":"Nike Dunk Low Retro DD1391-100","brand":"Nike","price":299.99,"oldPrice":549.99,"mpn":"DD1391-100"}'>
          <a href="/nike-dunk-low-dd1391-100"><img src="https://sklep.sizeer.com/img/dunk.jpg"/></a>
          <span data-size="42">42</span><span data-size="44">44</span>
        </div>
        """
        offers = ad.parse(html, "https://sklep.sizeer.com/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="sizeer_pl", brand="Nike", sku="DD1391-100")
        self.assertEqual(offers[0].sizesEU, ["42", "44"])

    def test_04_jdsports_pl_adapter(self):
        ad = self._adapter("jdsports_pl")
        html = """
        <li class="productListItem" data-offer-id="8891" data-mpn="U9060ECA">
          <a href="/new-balance-9060-u9060eca"><img data-src="https://jdsports.pl/img/9060.jpg"/></a>
          <span class="itemTitle">New Balance 9060 Cream</span>
          <span class="now">419,99 zł</span>
          <span class="was">849,99 zł</span>
          <span data-size="42.5">42.5</span><span data-size="43">43</span>
        </li>
        """
        offers = ad.parse(html, "https://jdsports.pl/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="jdsports_pl", brand="New Balance", sku="U9060ECA")
        self.assertEqual(offers[0].model, "9060")

    def test_05_distance_pl_adapter(self):
        ad = self._adapter("distance_pl")
        html = """
        <li class="product-item-info" data-product-sku="DZ5485-612">
          <a class="product-item-link" href="/air-jordan-1-retro-high-dz5485-612.html">Air Jordan 1 Retro High OG Red Black</a>
          <span data-price-type="finalPrice" data-price-amount="499.00"></span>
          <span data-price-type="oldPrice" data-price-amount="849.99"></span>
          <span class="size-option">42</span><span class="size-option">43</span>
          <img src="https://distance.pl/media/aj1.jpg"/>
        </li>
        """
        offers = ad.parse(html, "https://distance.pl/wyprzedaz")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="distance_pl", brand="Jordan", sku="DZ5485-612")
        self.assertEqual(offers[0].shippingPLN, 0.0)  # >= 300 PLN free shipping

    def test_06_prm_adapter(self):
        ad = self._adapter("prm_com")
        payload = json.dumps({
            "items": [{
                "name": "Salomon XT-6 Black Phantom",
                "brandName": "Salomon",
                "productCode": "L41086600",
                "url": "/pl/p/salomon-xt-6-l41086600",
                "price": 449.90,
                "priceRegular": 799.90,
                "sizes": [{"name": "42 2/3", "available": True}, {"name": "44", "available": True}],
                "image": "https://img.prm.com/xt6.jpg",
            }]
        })
        offers = ad.parse(payload, "https://prm.com/pl/k/on/wyprzedaz/obuwie")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="prm_com", brand="Salomon", sku="L41086600")
        self.assertEqual(offers[0].model, "XT-6")

    def test_07_ws2_adapter(self):
        ad = self._adapter("ws2_pl")
        html = """
        <script id="__NEXT_DATA__" type="application/json">
        {"props":{"pageProps":{"products":[{
          "name":"Asics Gel-NYC Graphite Grey",
          "brand":"Asics",
          "sku":"1203A383-100",
          "url":"/pl/asics-gel-nyc-1203a383-100",
          "salePrice":359.0,
          "regularPrice":679.0,
          "sizes":["42","42.5","44"],
          "image":"https://ws2.pl/img/gelnyc.jpg"
        }]}}}
        </script>
        """
        offers = ad.parse(html, "https://ws2.pl/pl/wyprzedaz")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="ws2_pl", brand="Asics", sku="1203A383-100")
        self.assertEqual(offers[0].model, "Gel-NYC")

    def test_08_worldbox_adapter(self):
        ad = self._adapter("worldbox_pl")
        html = """
        <o-product-box data-sku="BB550WT1">
          <a href="/buty-new-balance-550-bb550wt1">
            <img data-src="https://worldbox.pl/img/550.jpg"/>
            <span class="c-offerBox_title">New Balance 550 White Green</span>
          </a>
          <span class="a-price_new">279,99 zł</span>
          <span class="a-price_old">549,99 zł</span>
          <span class="size-item">42</span><span class="size-item">43</span>
        </o-product-box>
        """
        offers = ad.parse(html, "https://worldbox.pl/wyprzedaz/buty")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="worldbox_pl", brand="New Balance", sku="BB550WT1")

    def test_09_zalando_pl_and_lounge_adapter(self):
        ad = self._adapter("zalando_pl")
        payload = json.dumps({
            "articles": [{
                "name": "adidas Originals Handball Spezial IG6194",
                "brand_name": "adidas Originals",
                "supplier_sku": "IG6194",
                "url": "/adidas-originals-handball-spezial-ig6194.html",
                "price": {"promotional": "269,00 zł", "original": "499,00 zł"},
                "sizes": [{"size": "42", "available": True}, {"size": "43 1/3", "available": True}],
                "media_url": "https://img01.ztat.net/ig6194.jpg",
            }]
        })
        offers = ad.parse(payload, "https://www.zalando-lounge.pl/campaigns")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="zalando_pl", brand="adidas", sku="IG6194")
        self.assertEqual(offers[0].model, "Handball Spezial")

    def test_10_nike_pl_adapter(self):
        ad = self._adapter("nike_pl")
        html = """
        <script id="__NEXT_DATA__" type="application/json">
        {"props":{"pageProps":{"initialState":{"Wall":{"productGroupings":[{
          "products":[{
            "copy":{"title":"Nike Dunk Low Retro","subTitle":"Buty męskie"},
            "productCode":"DD1391-100",
            "colorDescription":"White/Black",
            "prices":{"currentPrice":319.99,"initialPrice":549.99,"currency":"PLN"},
            "pdpUrl":{"url":"https://www.nike.com/pl/t/dunk-low-retro/DD1391-100"},
            "colorwayImages":{"squarishURL":"https://static.nike.com/dd1391.png"},
            "sizes":["42","42.5","43"]
          }]
        }]}}}}}
        </script>
        """
        offers = ad.parse(html, "https://www.nike.com/pl/w/wyprzedaz")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="nike_pl", brand="Nike", sku="DD1391-100")

    def test_11_adidas_pl_adapter(self):
        ad = self._adapter("adidas_pl")
        payload = json.dumps({
            "raw": {"itemList": {"items": [{
                "displayName": "Buty Samba OG",
                "productId": "B75806",
                "link": "/buty-samba-og/B75806.html",
                "salePrice": 289.0,
                "price": 499.0,
                "color": "Cloud White / Core Black",
                "sizes": ["42", "42 2/3", "44"],
                "image": {"src": "https://assets.adidas.com/b75806.jpg"},
            }]}}
        })
        offers = ad.parse(payload, "https://www.adidas.pl/mezczyzni-obuwie-outlet")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="adidas_pl", brand="adidas", sku="B75806")
        self.assertEqual(offers[0].model, "Samba OG")

    def test_12_sportano_pl_adapter(self):
        ad = self._adapter("sportano_pl")
        html = """
        <div class="product-card" data-product='{"name":"Buty Salomon ACS Pro L47445300","brand":"Salomon","sku":"L47445300","price":479.99,"regularPrice":849.99,"stockStatus":true}'>
          <a class="product-card__name" href="/p/salomon-acs-pro-l47445300">Salomon ACS Pro</a>
          <img src="https://sportano.pl/img/acs.jpg"/>
          <span class="c-price__current">479,99 zł</span>
          <span class="c-price__old">849,99 zł</span>
          <span data-size="42 2/3">42 2/3</span><span data-size="44">44</span>
        </div>
        """
        offers = ad.parse(html, "https://sportano.pl/wyprzedaz/buty-sportowe")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="sportano_pl", brand="Salomon", sku="L47445300")
        self.assertEqual(offers[0].model, "ACS Pro")

    # --- Layer 2: 8 EU Stores Shipping to PL (EUR -> PLN + Shipping) ---
    def test_13_bstn_adapter(self):
        ad = self._adapter("bstn_eu")
        payload = json.dumps({
            "hits": [{
                "name": "Nike Dunk Low Retro Panda",
                "manufacturer": "Nike",
                "manufacturer_sku": "DD1391-100",
                "url": "https://www.bstn.com/eu_en/p/nike-dunk-low-dd1391-100",
                "price": {"EUR": {"default": 64.99, "original": 119.99}},
                "eu_sizes": ["42", "43", "44"],
                "image_url": "https://www.bstn.com/media/dd1391.jpg",
            }]
        })
        offers = ad.parse(payload, "https://www.bstn.com/eu_en/sale/footwear.html")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="bstn_eu", brand="Nike", sku="DD1391-100")
        # 64.99 EUR * 4.30 = 279.46 PLN + 9.99 EUR * 4.30 (42.96 PLN) shipping = 322.42 PLN
        self.assertAlmostEqual(offers[0].pricePLN, round(64.99 * 4.30, 2))
        self.assertAlmostEqual(offers[0].shippingPLN, round(9.99 * 4.30, 2))
        self.assertAlmostEqual(offers[0].totalCostPLN, round(offers[0].pricePLN + offers[0].shippingPLN, 2))

    def test_14_end_clothing_adapter(self):
        ad = self._adapter("end_clothing_eu")
        html = """
        <script id="__NEXT_DATA__" type="application/json">
        {"props":{"pageProps":{"hits":[{
          "name":"New Balance 1906R Silver Metallic",
          "brand":"New Balance",
          "sku":"M1906RA",
          "url_key":"new-balance-m1906ra-silver",
          "final_price_eur":79.0,
          "full_price_eur":160.0,
          "size_options":["UK 8","UK 8.5","UK 9"],
          "small_image":"https://media.endclothing.com/m1906ra.jpg"
        }]}}}
        </script>
        """
        offers = ad.parse(html, "https://www.endclothing.com/eu/sale/footwear")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="end_clothing_eu", brand="New Balance", sku="M1906RA")
        # Official New Balance UK -> EU (UK = US - 0.5): UK 8, 8.5, 9 -> EU 42, 42.5, 43
        self.assertEqual(offers[0].sizesEU, ["42", "42.5", "43"])
        self.assertGreater(offers[0].shippingPLN, 0.0)

    def test_15_sns_adapter(self):
        ad = self._adapter("sns_eu")
        payload = json.dumps({
            "products": [{
                "title": "Asics GT-2160 White Pure Silver",
                "vendor": "Asics",
                "handle": "asics-gt-2160-1203a275-100",
                "images": [{"src": "https://cdn.sns.com/gt2160.jpg"}],
                "variants": [
                    {"option1": "US 9", "price": "69.00", "compare_at_price": "130.00", "sku": "1203A275-100-9", "available": True},
                    {"option1": "US 10", "price": "69.00", "compare_at_price": "130.00", "sku": "1203A275-100-10", "available": True},
                ],
            }]
        })
        offers = ad.parse(payload, "https://www.sneakersnstuff.com/collections/sale/products.json")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="sns_eu", brand="Asics", sku="1203A275-100")
        self.assertEqual(offers[0].sizesEU, ["42.5", "44"])

    def test_16_asphaltgold_adapter(self):
        ad = self._adapter("asphaltgold_eu")
        payload = json.dumps({
            "products": [{
                "title": "New Balance U990GL6 Made in USA Grey",
                "vendor": "New Balance",
                "handle": "new-balance-u990gl6-grey",
                "images": [{"src": "https://cdn.asphaltgold.com/u990gl6.jpg"}],
                "variants": [
                    {"option1": "42.5 / Grey / Silver", "price": "155.00", "compare_at_price": "250.00", "sku": "U990GL6", "available": True},
                    {"option1": "44 / Grey / Silver", "price": "155.00", "compare_at_price": "250.00", "sku": "U990GL6", "available": True},
                ],
            }]
        })
        offers = ad.parse(payload, "https://www.asphaltgold.com/collections/sale/products.json")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="asphaltgold_eu", brand="New Balance", sku="U990GL6")
        self.assertEqual(offers[0].sizesEU, ["42.5", "44"])
        self.assertEqual(offers[0].shippingPLN, 0.0)  # 155 EUR >= 150 EUR free shipping

    def test_17_svd_adapter(self):
        ad = self._adapter("svd_eu")
        payload = json.dumps({
            "products": [{
                "name": "Salomon XT-6 Black Phantom",
                "brand": "Salomon",
                "sku": "L41086600",
                "url": "/en/p/salomon-xt-6-l41086600",
                "price": {"final": 95.0, "regular": 185.0, "currency": "EUR"},
                "sizes": ["42", "43 1/3", "44"],
                "image": "https://svd.com/img/xt6.jpg",
            }]
        })
        offers = ad.parse(payload, "https://www.sivasdescalzo.com/en/sale/footwear")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="svd_eu", brand="Salomon", sku="L41086600")

    def test_18_solebox_adapter(self):
        ad = self._adapter("solebox_eu")
        html = """
        <div class="b-product-tile" data-pid="GZ1234" data-gtm='{"name":"adidas Gazelle Indoor Blue","brand":"adidas","price":65.0,"originalPrice":120.0,"variant":"GZ1234"}'>
          <a href="/en_EU/p/adidas-gazelle-indoor-gz1234.html"><img src="https://solebox.com/img/gz1234.jpg"/></a>
          <span data-size="42">42</span><span data-size="43 1/3">43 1/3</span>
        </div>
        """
        offers = ad.parse(html, "https://www.solebox.com/en_EU/c/sale/footwear")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="solebox_eu", brand="adidas", sku="GZ1234")

    def test_19_footlocker_eu_adapter(self):
        ad = self._adapter("footlocker_eu")
        payload = json.dumps({
            "products": [{
                "name": "Nike Air Max Plus TN Black",
                "brand": "Nike",
                "sku": "DM0032-004",
                "url": "/en/product/nike-air-max-plus-dm0032-004.html",
                "price": {"value": 109.99, "currencyIso": "EUR"},
                "originalPrice": {"value": 189.99, "currencyIso": "EUR"},
                "sizes": ["42", "43", "44"],
                "image": "https://images.footlocker.com/dm0032.jpg",
            }]
        })
        offers = ad.parse(payload, "https://www.footlocker.eu/en/category/sale/shoes.html")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="footlocker_eu", brand="Nike", sku="DM0032-004")

    def test_20_asos_adapter(self):
        ad = self._adapter("asos_eu")
        payload = json.dumps({
            "products": [{
                "name": "New Balance 2002R trainers in grey M2002RDA",
                "brandName": "New Balance",
                "productCode": "M2002RDA",
                "colour": "Grey",
                "url": "new-balance/new-balance-2002r-m2002rda/prd/123456",
                "imageUrl": "images.asos-media.com/products/m2002rda.jpg",
                "price": {"currency": "EUR", "current": {"value": 84.0}, "previous": {"value": 150.0}},
                "sizes": ["UK 8", "UK 9"],
            }]
        })
        offers = ad.parse(payload, "https://www.asos.com/men/sale/shoes-boots-trainers/cat/?cid=1935")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="asos_eu", brand="New Balance", sku="M2002RDA")
        # Official New Balance UK -> EU: UK 8, 9 -> EU 42, 43
        self.assertEqual(offers[0].sizesEU, ["42", "43"])
        self.assertEqual(offers[0].shippingPLN, 0.0)  # 84 EUR >= 60 EUR free shipping

    # --- Layer 3: 3 PL Secondary Market / Classifieds Adapters (dedup + anti-fake/used/kids) ---
    def test_21_vinted_pl_adapter_filters_fakes_used_kids_and_dupes(self):
        ad = self._adapter("vinted_pl")
        payload = json.dumps({
            "items": [
                {
                    "id": 1001, "title": "Nike Dunk Low Panda DD1391-100 DS", "brand_title": "Nike",
                    "price": {"amount": "350.0", "currency_code": "PLN"}, "size_title": "42.5",
                    "status": "Nowe z metką", "url": "https://www.vinted.pl/items/1001",
                },
                {   # Duplicate listing (same sku/price/size on different url)
                    "id": 1002, "title": "Nike Dunk Low Panda DD1391-100 DS", "brand_title": "Nike",
                    "price": {"amount": "350.0", "currency_code": "PLN"}, "size_title": "42.5",
                    "status": "Nowe z metką", "url": "https://www.vinted.pl/items/1002",
                },
                {   # Fake / replica -> REJECT
                    "id": 1003, "title": "Nike Dunk Low DD1391-100 1:1 best batch pandabuy", "brand_title": "Nike",
                    "price": {"amount": "180.0", "currency_code": "PLN"}, "size_title": "42",
                    "status": "Nowe z metką", "url": "https://www.vinted.pl/items/1003",
                },
                {   # Used -> REJECT
                    "id": 1004, "title": "Nike Dunk Low DD1391-100 używane", "brand_title": "Nike",
                    "price": {"amount": "220.0", "currency_code": "PLN"}, "size_title": "42",
                    "status": "Bardzo dobry", "url": "https://www.vinted.pl/items/1004",
                },
                {   # Kids GS -> REJECT
                    "id": 1005, "title": "Nike Dunk Low (GS) DD1391-100", "brand_title": "Nike",
                    "price": {"amount": "250.0", "currency_code": "PLN"}, "size_title": "38",
                    "status": "Nowe z metką", "url": "https://www.vinted.pl/items/1005",
                },
            ]
        })
        offers = ad.parse(payload, "https://www.vinted.pl/api/v2/catalog/items")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="vinted_pl", brand="Nike", sku="DD1391-100")
        self.assertEqual(offers[0].condition, "new_with_tags")

    def test_22_olx_pl_adapter_filters_fakes_used_kids_and_promoted_dupes(self):
        ad = self._adapter("olx_pl")
        payload = json.dumps({
            "data": [
                {
                    "title": "New Balance 2002R M2002RDA nowe rozmiar 43",
                    "url": "https://www.olx.pl/d/oferta/nb-2002r-CID87-ID1.html?isPreviewActive=0",
                    "price": {"regularPrice": {"value": 420, "currencyCode": "PLN"}},
                    "params": [{"key": "state", "value": {"label": "Nowe"}}, {"key": "size", "value": {"label": "43"}}],
                    "photos": [{"link": "https://ireland.apollo.olxcdn.com/nb.jpg"}],
                },
                {   # Promoted duplicate of exact same listing URL with query string
                    "title": "New Balance 2002R M2002RDA nowe rozmiar 43",
                    "url": "https://www.olx.pl/d/oferta/nb-2002r-CID87-ID1.html?reason=extended_search_promoted",
                    "price": {"regularPrice": {"value": 420, "currencyCode": "PLN"}},
                    "params": [{"key": "state", "value": {"label": "Nowe"}}, {"key": "size", "value": {"label": "43"}}],
                },
                {   # Fake -> REJECT
                    "title": "New Balance 2002R M2002RDA replika UA quality",
                    "url": "https://www.olx.pl/d/oferta/nb-fake-ID2.html",
                    "price": {"regularPrice": {"value": 199, "currencyCode": "PLN"}},
                    "params": [{"key": "state", "value": {"label": "Nowe"}}],
                },
                {   # Used -> REJECT
                    "title": "New Balance 2002R M2002RDA noszone 2 razy",
                    "url": "https://www.olx.pl/d/oferta/nb-used-ID3.html",
                    "price": {"regularPrice": {"value": 260, "currencyCode": "PLN"}},
                    "params": [{"key": "state", "value": {"label": "Używane"}}],
                },
                {   # Kids TD -> REJECT
                    "title": "New Balance 2002R M2002RDA dziecięce TD",
                    "url": "https://www.olx.pl/d/oferta/nb-td-ID4.html",
                    "price": {"regularPrice": {"value": 150, "currencyCode": "PLN"}},
                    "params": [{"key": "state", "value": {"label": "Nowe"}}],
                },
            ]
        })
        offers = ad.parse(payload, "https://www.olx.pl/moda/buty/")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="olx_pl", brand="New Balance", sku="M2002RDA")

    def test_23_allegro_lokalnie_adapter_filters_fakes_used_kids_and_dupes(self):
        ad = self._adapter("allegro_lokalnie_pl")
        html = """
        <article data-testid="offer-card">
          <a href="/oferta/salomon-xt-6-l41086600-nowe">
            <h3>Salomon XT-6 L41086600 Black nowe z metką</h3>
          </a>
          <span class="ml-offer-price__dollars">490,00 zł</span>
          <span data-condition="Nowe z metką"></span>
          <span>Rozmiar: 43</span>
          <img src="https://a.allegroimg.com/xt6.jpg"/>
        </article>
        <article data-testid="offer-card">
          <a href="/oferta/salomon-xt-6-l41086600-nowe?bi_s=promoted">
            <h3>Salomon XT-6 L41086600 Black nowe z metką</h3>
          </a>
          <span class="ml-offer-price__dollars">490,00 zł</span>
          <span data-condition="Nowe z metką"></span>
          <span>Rozmiar: 43</span>
        </article>
        <article data-testid="offer-card">
          <a href="/oferta/salomon-xt-6-box-only">
            <h3>Salomon XT-6 L41086600 samo pudełko box only</h3>
          </a>
          <span class="ml-offer-price__dollars">60,00 zł</span>
          <span data-condition="Nowe"></span>
        </article>
        <article data-testid="offer-card">
          <a href="/oferta/salomon-xt-6-ps">
            <h3>Salomon XT-6 L41086600 PS Junior</h3>
          </a>
          <span class="ml-offer-price__dollars">240,00 zł</span>
          <span data-condition="Nowe"></span>
        </article>
        """
        offers = ad.parse(html, "https://allegrolokalnie.pl/oferty/obuwie")
        self.assertEqual(len(offers), 1)
        self._assert_valid_offer(offers[0], source="allegro_lokalnie_pl", brand="Salomon", sku="L41086600")


class HttpClientAndHealthMonitorTest(unittest.TestCase):
    def test_retry_backoff_header_rotation_and_403_stop(self):
        calls = []
        sleeps = []

        def fake_transport(url, headers, timeout):
            calls.append((url, headers["User-Agent"]))
            if "retry-ok" in url:
                if len(calls) < 3:
                    return FetchResult(url=url, status=429, headers={"retry-after": "0.1"}, error_type="http_429", latency_ms=50)
                return FetchResult(url=url, status=200, text='{"ok":true}', latency_ms=40)
            if "forbidden" in url:
                return FetchResult(url=url, status=403, error_type="http_403", blocked=True, latency_ms=25)
            return FetchResult(url=url, status=0, error_type="timeout", error_message="timed out", latency_ms=1000)

        client = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            max_retries=3,
            backoff_base_sec=0.05,
            transport=fake_transport,
            sleep_fn=sleeps.append,
        )
        r1 = client.get("https://example.com/retry-ok")
        self.assertTrue(r1.ok)
        self.assertEqual(r1.retries, 2)
        self.assertEqual(len(sleeps), 2)
        # User-Agent rotated across retries
        self.assertNotEqual(calls[0][1], calls[1][1])

        calls.clear()
        r2 = client.get("https://example.com/forbidden")
        self.assertFalse(r2.ok)
        self.assertEqual(r2.error_type, "http_403")
        self.assertEqual(len(calls), 1)  # Must NOT burn retries on hard 403

    def test_health_monitor_green_yellow_red_and_persistence(self):
        hm = HealthMonitor()
        g = hm.record(store_id="bstn_eu", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=18, latency_ms=220)
        y = hm.record(store_id="ws2_pl", store_name="WS2", layer="pl_retail", http_status=200, offers_count=0, latency_ms=310)
        r = hm.record(store_id="zalando_pl", store_name="Zalando", layer="pl_retail", http_status=403, offers_count=0, urls_ok=0, error_type="http_403")
        self.assertEqual(g.status, "green")
        self.assertEqual(y.status, "yellow")
        self.assertEqual(y.errorType, "zero_offers")
        self.assertEqual(r.status, "red")
        self.assertEqual(r.errorType, "http_403")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "store_health.json"
            hm.save(p)
            hm2 = HealthMonitor.from_file(p)
            # 3rd consecutive zero-offer run escalates yellow -> red
            hm2.record(store_id="ws2_pl", store_name="WS2", layer="pl_retail", http_status=200, offers_count=0)
            hm2.save(p)
            hm3 = HealthMonitor.from_file(p)
            escalated = hm3.record(store_id="ws2_pl", store_name="WS2", layer="pl_retail", http_status=200, offers_count=0)
            self.assertEqual(escalated.status, "red")
            self.assertEqual(escalated.consecutiveFailures, 3)


class CrossStoreArbitrageAndDashboardTest(unittest.TestCase):
    def _make_offer(self, source: str, name: str, layer: str, sku: str, brand: str, price: float, ship: float = 0.0, sizes=None):
        return NormalizedOffer(
            sku=sku, styleCode=sku, brand=brand, model="2002R", colorway="Rain Cloud",
            pricePLN=price, originalPricePLN=700.0, discountPct=round((1 - price / 700.0) * 100, 1),
            sizesEU=sizes or ["42", "43"], condition="new", source=source,
            url=f"https://{source}.example.com/{sku}", imageUrl=f"https://img.example.com/{sku}.jpg",
            fetchedAt="2026-12-25T00:00:00Z", title=f"{brand} 2002R {sku}",
            sourceName=name, layer=layer, currency="PLN", rawPrice=price,
            shippingPLN=ship, totalCostPLN=round(price + ship, 2),
            hotSizes=[s for s in (sizes or ["42", "43"]) if s in ("42", "43", "44")],
        )

    def test_cross_store_arbitrage_320_vs_680_without_google_lens(self):
        offers = [
            self._make_offer("bstn_eu", "BSTN (DE -> PL)", "eu_retail", "M2002RDA", "New Balance", 277.0, ship=43.0),  # 320 PLN total!
            self._make_offer("eobuwie_pl", "eobuwie.pl", "pl_retail", "M2002RDA", "New Balance", 679.0),
            self._make_offer("prm_com", "PRM.com", "pl_retail", "M2002RDA", "New Balance", 699.0),
            self._make_offer("vinted_pl", "Vinted.pl", "pl_resale", "M2002RDA", "New Balance", 650.0),
            # Non-arbitrage pair (same price everywhere)
            self._make_offer("sizeer_pl", "Sizeer", "pl_retail", "DD1391-100", "Nike", 450.0),
            self._make_offer("nike_pl", "Nike.com PL", "pl_retail", "DD1391-100", "Nike", 470.0),
        ]
        arbs = find_cross_store_arbitrage(offers, min_net_profit_pln=80, min_roi_pct=20)
        self.assertEqual(len(arbs), 1)
        deal = arbs[0]
        self.assertEqual(deal.sku, "M2002RDA")
        self.assertEqual(deal.source, "bstn_eu")
        self.assertEqual(deal.totalCostPLN, 320.0)
        self.assertEqual(deal.peerStoresCount, 3)
        self.assertEqual(deal.resaleCompsCount, 1)
        # Resale ref 650 PLN - 12% fee (78 PLN) - 320 PLN = 252 PLN net profit, 78.8% ROI -> Grade S!
        self.assertAlmostEqual(deal.netProfitPLN, 252.0)
        self.assertGreater(deal.roiPct, 75.0)
        self.assertEqual(deal.grade, "S")
        self.assertIn("stockx.com", deal.lookupLinks["stockx"])
        self.assertIn("vinted.pl", deal.lookupLinks["vinted"])
        self.assertIn("goat.com", deal.lookupLinks["goat"])
        self.assertIn("klekt.com", deal.lookupLinks["klekt"])

    def test_runner_and_dashboard_render_and_xss_safety(self):
        bstn_json = json.dumps({
            "hits": [{
                "name": "New Balance 2002R </script><img onerror=alert(1)>",
                "manufacturer": "New Balance",
                "manufacturer_sku": "M2002RDA",
                "url": "https://www.bstn.com/eu_en/p/m2002rda",
                "price": {"EUR": {"default": 65.0, "original": 160.0}},
                "eu_sizes": ["42", "43"],
            }]
        })
        eobuwie_json = json.dumps({
            "products": [{
                "name": "New Balance 2002R M2002RDA",
                "brand": "New Balance",
                "sku": "M2002RDA",
                "url": "/p/m2002rda",
                "price": {"final": 689.0, "regular": 689.0},
                "sizes": ["42", "43"],
            }]
        })

        def mock_transport(url, headers, timeout):
            if "bstn.com" in url:
                return FetchResult(url=url, status=200, text=bstn_json, latency_ms=90)
            if "eobuwie.com.pl" in url:
                return FetchResult(url=url, status=200, text=eobuwie_json, latency_ms=110)
            return FetchResult(url=url, status=403, error_type="http_403", blocked=True, latency_ms=40)

        client = RateLimitedHttpClient(default_rate_limit_ms=0, max_retries=0, transport=mock_transport)
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "multistore_deals.json"
            health_json = Path(tmp) / "store_health.json"
            snapshot = run_scan(
                config_path=BASE / "config" / "stores.json",
                store_ids=["bstn_eu", "eobuwie_pl", "zalando_pl"],
                client=client,
                health_path=health_json,
                output_path=out_json,
            )
            self.assertEqual(snapshot["storesScanned"], 3)
            self.assertEqual(snapshot["arbitrageCount"], 1)
            self.assertEqual(snapshot["health"]["green"], 2)
            self.assertEqual(snapshot["health"]["red"], 1)

            # Inject raw </script> payload into snapshot to explicitly test safe_inline_json escaping
            snapshot["health"]["stores"][0]["errorMessage"] = "test </script><img onerror=alert(1)>"
            html_path = render_dashboard(snapshot, Path(tmp) / "site")
            html_out = html_path.read_text(encoding="utf-8")
            self.assertIn("Health Dashboard", html_out)
            self.assertIn("js-copy-sku", html_out)
            self.assertIn("btnHotOnly", html_out)
            self.assertIn("fMinProfit", html_out)
            # Raw </script> injection MUST never appear unescaped inside HTML
            self.assertNotIn("</script><img onerror=alert(1)>", html_out)
            self.assertIn(r"\u003c/script\u003e", html_out)


class SniperAlertsNodeTest(unittest.TestCase):
    def test_sniper_alerts_filtering_formatting_and_cooldown_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            history_path = str(Path(tmp) / "alert_history.json")
            env_path = str(Path(tmp) / ".env")
            Path(env_path).write_text(
                "TELEGRAM_BOT_TOKEN=fake_test_token_only\n"
                "TELEGRAM_CHAT_ID=123456789\n"
                "DISCORD_WEBHOOK_URL=https://discord.example.invalid/webhook/test\n"
                "SNIPER_MIN_PROFIT_PLN=120\n"
                "SNIPER_MIN_ROI_PCT=30\n"
                "SNIPER_REQUIRE_HOT_SIZE=true\n"
                "SNIPER_COOLDOWN_MINUTES=360\n"
                "SNIPER_PRICE_DROP_REALERT_PCT=10\n",
                encoding="utf-8",
            )
            js = f"""
            const assert = require('node:assert/strict');
            const sniper = require('./scripts/sniper_alerts.js');

            const envObj = {{}};
            sniper.loadEnvFile({json.dumps(env_path)}, envObj);
            const cfg = sniper.resolveAlertConfig(envObj, {{ historyFile: {json.dumps(history_path)} }});
            assert.equal(cfg.minProfitPLN, 120);
            assert.equal(cfg.minRoiPct, 30);
            assert.equal(cfg.requireHotSize, true);

            const deals = [
              {{
                sku: 'M2002RDA', brand: 'New Balance', model: '2002R', title: 'New Balance 2002R Rain Cloud',
                source: 'bstn_eu', sourceName: 'BSTN', url: 'https://bstn.com/p/m2002rda',
                buyPricePLN: 277, shippingPLN: 43, totalCostPLN: 320, marketMedianPLN: 680,
                netProfitPLN: 252, roiPct: 78.8, peerStoresCount: 3, grade: 'S',
                sizesEU: ['42', '43'], hotSizes: ['42', '43']
              }},
              {{
                sku: 'DD1391-100', brand: 'Nike', model: 'Dunk Low', title: 'Nike Dunk Low low profit',
                source: 'sizeer_pl', sourceName: 'Sizeer', url: 'https://sizeer.com/p/dunk',
                buyPricePLN: 350, shippingPLN: 0, totalCostPLN: 350, marketMedianPLN: 460,
                netProfitPLN: 60, roiPct: 17.1, peerStoresCount: 2, grade: 'C',
                sizesEU: ['42'], hotSizes: ['42']
              }},
              {{
                sku: 'L41086600', brand: 'Salomon', model: 'XT-6', title: 'Salomon XT-6 extreme size only',
                source: 'svd_eu', sourceName: 'SVD', url: 'https://svd.com/p/xt6',
                buyPricePLN: 380, shippingPLN: 40, totalCostPLN: 420, marketMedianPLN: 750,
                netProfitPLN: 210, roiPct: 50.0, peerStoresCount: 2, grade: 'A',
                sizesEU: ['36', '48'], hotSizes: []
              }}
            ];

            const calls = [];
            const mockFetch = async (url, opts) => {{
              calls.push({{ url, body: JSON.parse(opts.body) }});
              return {{ ok: true, status: 200 }};
            }};

            (async () => {{
              const t0 = 1766620800000;
              // 1st run: only M2002RDA passes profit + ROI + HOT size
              const r1 = await sniper.dispatchAlerts(deals, cfg, {{ dryRun: false, nowMs: t0, fetchFn: mockFetch }});
              assert.equal(r1.matchedThresholds, 1);
              assert.equal(r1.sentCount, 1);
              assert.equal(calls.length, 2); // Telegram + Discord
              assert.ok(calls[0].body.text.includes('M2002RDA'));
              assert.ok(calls[0].body.text.includes('stockx.com'));
              assert.ok(calls[0].body.text.includes('vinted.pl'));
              assert.ok(calls[0].body.text.includes('goat.com'));
              assert.ok(calls[0].body.text.includes('klekt.com'));
              assert.equal(calls[1].body.embeds.length, 1);

              // 2nd run 30 min later at same price -> deduplicated by cooldown!
              const r2 = await sniper.dispatchAlerts(deals, cfg, {{ dryRun: false, nowMs: t0 + 30 * 60000, fetchFn: mockFetch }});
              assert.equal(r2.sentCount, 0);
              assert.equal(r2.skippedCount, 1);
              assert.equal(r2.skipped[0].reason, 'cooldown_active');

              // 3rd run 45 min later with 15% price drop (320 -> 270) -> fires PRICE DROP re-alert!
              const droppedDeals = [{{ ...deals[0], totalCostPLN: 270, buyPricePLN: 227, netProfitPLN: 302, roiPct: 111.9 }}];
              const r3 = await sniper.dispatchAlerts(droppedDeals, cfg, {{ dryRun: false, nowMs: t0 + 45 * 60000, fetchFn: mockFetch }});
              assert.equal(r3.sentCount, 1);
              assert.equal(r3.sent[0].reason, 'price_drop');
              assert.ok(calls[2].body.text.includes('PRICE DROP'));

              // 4th run after cooldown expires (7 hours later) -> allowed again!
              const r4 = await sniper.dispatchAlerts(droppedDeals, cfg, {{ dryRun: false, nowMs: t0 + 7 * 3600000, fetchFn: mockFetch }});
              assert.equal(r4.sentCount, 1);
              assert.equal(r4.sent[0].reason, 'cooldown_expired');

              process.stdout.write('OK');
            }})().catch(e => {{ console.error(e); process.exit(1); }});
            """
            proc = subprocess.run(["node", "-e", js], cwd=str(BASE), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"Node sniper test failed:\n{proc.stderr}\n{proc.stdout}")
            self.assertEqual(proc.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main()

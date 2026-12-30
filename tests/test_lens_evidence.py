import unittest
from unittest.mock import Mock, patch

from scanner import engine7, valuation7
from scripts import auto_prices, lens_merchants, price_recheck
from tests.test_v17 import LENS, NOW, deal, page

URL = "https://www.intersport.pl/nike-bluza-dd1234-010.html"
JOB = dict(deal(), mode="lens")


class MerchantEvidence(unittest.TestCase):
    def enrich(self, html, job=JOB, **kwargs):
        raw = dict(matched_urls=[dict(url=URL, lens_price=250)], sku="DD1234010")
        with patch("scripts.lens_merchants.time.time", return_value=NOW):
            return lens_merchants.enrich(job, raw, dict(LENS, **kwargs), set(), lambda u: html)

    def test_allowed_routes_only(self):
        self.assertEqual(lens_merchants.merchant(URL), "intersport.pl")
        for u in (URL+"?sku=1", URL+"#login", URL.replace("https", "http"),
                  URL.replace("www.", "user@"), URL.replace(".pl/", ".pl.invalid/"),
                  "https://127.0.0.1/a.html", "https://www.intersport.pl/login"):
            self.assertFalse(lens_merchants.merchant(u), u)

    def test_redirect_not_followed(self):
        with patch.object(lens_merchants.http, "refusal", return_value=(False, 0)), \
                patch.object(lens_merchants.http, "_record_refusal"), \
                patch.object(lens_merchants.client, "HTTPSConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 302
            self.assertEqual(lens_merchants.get_page(URL), "")
            conn.return_value.request.assert_called_once()
            response.read.assert_not_called()

    def test_visit_once_and_skip_own_seller(self):
        fetch = Mock(return_value="")
        visited = set()
        raw = dict(matched_urls=[dict(url=URL)]*2)
        lens_merchants.enrich(dict(JOB, domain="intersport.pl"), raw, {}, visited, fetch)
        fetch.assert_not_called()
        lens_merchants.enrich(JOB, raw, {}, visited, fetch)
        fetch.assert_called_once_with(URL)

    def test_fresh_price_from_page_overrides_preview(self):
        rec = self.enrich(page("Nike Bluza", 129.99, sku="DD1234-010"))
        x, = rec["live_stores"]
        self.assertEqual((x["match"], x["live"], x["price"]), ("exact", True, 129.99))
        self.assertFalse(price_recheck.targets({"a":rec}, [deal()], {}, NOW+999, 0))

    def test_no_original_sku_no_exact(self):
        rec = self.enrich(page("Nike Bluza", 129, sku="DD1234-010"), dict(JOB, sku="", title="Nike Bluza"))
        self.assertNotEqual(rec["live_stores"][0]["match"], "exact")

    def test_wrong_colour_overrides_matching_url(self):
        rec = self.enrich(page("Nike Bluza", 250, sku="DD1234-657"))
        v = valuation7.value(deal(), rec, NOW)
        self.assertEqual(v["shops"][0]["mismatch"], "colour")
        self.assertEqual(v["exact_n"], 0)
        self.assertIsNone(v["lens_profit"])
        self.assertFalse(v["sure"])

    def test_out_of_stock_removes_old_observation(self):
        rec = self.enrich(page("Nike Bluza", 129, sku="DD1234-010", avail="OutOfStock"))
        records = {"a":dict(LENS, live_stores=[dict(url=URL, price=210, live=True)])}
        engine7.merge_previews(records, {"a":rec}, NOW)
        self.assertFalse(records["a"]["live_stores"])

    def test_new_page_supersedes_old_but_snippet_does_not(self):
        def rec(at, price, live):
            return dict(LENS, stamp=at, live_stores=[dict(url=URL, price=price, live=live)])
        records = {"a":rec(NOW-300, 240, True)}
        for incoming in (rec(NOW-200, 180, True), rec(NOW-250, 230, True), rec(NOW, 270, False)):
            engine7.merge_previews(records, {"a":incoming}, NOW)
        q, = records["a"]["live_stores"]
        self.assertEqual((q["price"], q["at"]), (180, NOW-200))

    def test_queue_reserves_photo_without_adding_requests(self):
        code = dict(JOB, mode="code", url="https://www.google.com/search?q=nike")
        photo = dict(JOB, url="https://lens.google.com/uploadbyurl?url=https://example.pl/1.jpg")
        queue = [code] * 4 + [photo]
        self.assertEqual(auto_prices.batch(queue, 3), [code, code, photo])
        self.assertEqual(auto_prices.batch(queue, 1), [code])
        self.assertEqual(auto_prices.batch(queue, 0), [])

    def test_block_stops_before_browser_or_candidate_selection(self):
        with patch.object(auto_prices.bridge, "captcha_until", return_value=NOW+60), \
                patch.object(auto_prices.helper, "pick_candidates") as choose:
            self.assertEqual(auto_prices.scan()["status"], "cooldown")
            choose.assert_not_called()


class LensHardeningAuditTests(unittest.TestCase):
    def test_merkandi_b2b_and_ended_listing_rejected(self):
        from scanner import match7
        from scripts import lens_store_checker
        self.assertTrue(match7.second_hand("merkandi.pl"))
        self.assertTrue(match7.second_hand("www.merkandi.pl"))
        res = lens_store_checker.parse_store_page(
            page("Bluza damska Nike CZ8336-063", 50, sku="CZ8336-063"),
            "https://merkandi.pl/products/bluza-damska-nike-cz8336-063/1",
            brand="Nike", sku="CZ8336063", title="Nike Sportswear bluza damska CZ8336-063", garment="hoodie",
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "second_hand")
        ended_html = (
            "<html><head><title>Bluza Nike CZ8336-063</title></head><body>"
            "<h1>Bluza Nike CZ8336-063</h1><span itemprop=\"price\">50.00</span>"
            "<span itemprop=\"priceCurrency\" content=\"PLN\">PLN</span>"
            "<div>Oferta zakończona</div></body></html>"
        )
        ended = lens_store_checker.parse_store_page(
            ended_html, "https://sklep.pl/bluza-cz8336-063",
            brand="Nike", sku="CZ8336063", title="Nike bluza CZ8336-063", garment="hoodie",
        )
        self.assertFalse(ended["ok"])
        self.assertEqual(ended["reason"], "out_of_stock_text")

    def test_exact_sku_still_rejects_kids_and_wrong_garment(self):
        from scripts import lens_store_checker
        kids_html = page("spodenki adidas Parma 16 junior AJ5882", 33, sku="AJ5882")
        got_kids = lens_store_checker.parse_store_page(
            kids_html, "https://footballworld.com.pl/pl/dzieciece-spodenki-pilkarskie/8586-spodenki-adidas-parma-16-aj5882",
            brand="adidas", sku="AJ5882", title="ADIDAS MĘSKIE SPODENKI PARMA 16 SHO (AJ5882)", garment="shorts",
        )
        self.assertFalse(got_kids["ok"])
        self.assertEqual(got_kids["reason"], "noise_title")

        shoe_html = page("adidas buty do biegania Adistar 5 KS5414", 420, sku="KS5414")
        got_shoe = lens_store_checker.parse_store_page(
            shoe_html, "https://answear.com/p/adidas-buty-do-biegania-ks5414",
            brand="adidas", sku="KS5414", title="ADIDAS DAMSKIE SZORTY W ALL SZN SL SH (KS5414)", garment="shorts",
        )
        self.assertFalse(got_shoe["ok"])
        self.assertEqual(got_shoe["reason"], "misfit_garment")

    def test_unverified_code_preview_rejects_conflicting_url_sku_and_garment(self):
        from scripts import lens_store_checker
        rec = {
            "source": "code",
            "brand": "adidas",
            "garment": "shorts",
            "matched_urls": [
                {"url": "https://www.adidas.pl/szorty-soft-lux-loose/KS5414.html", "store": "adidas.pl", "lens_price": 120, "trusted": True},
                {"url": "https://answear.com/p/adidas-performance-buty-do-biegania-meskie-adistar-5-dreamstrike-szare-kk4212-1729892", "store": "answear.com", "lens_price": 420, "trusted": True},
            ],
        }
        own = dict(brand="adidas", sku="KS5414", title="ADIDAS DAMSKIE SZORTY (KS5414)", garment="shorts", gender="w", domain="picksport.de")
        fake_pacer = Mock()
        fake_pacer.get.return_value = (403, "")
        out = lens_store_checker.check_urls_for_item(rec, own=own, pacer=fake_pacer)
        stores = [x["store"] for x in out.get("live_stores") or []]
        self.assertEqual(stores, ["adidas.pl"])
        self.assertEqual(out["live_stores"][0]["match"], "exact")
        # Valuation also strips legacy corrupted exact link if already in lens_live.json
        d = deal(brand="adidas", sku="KS5414", title="ADIDAS DAMSKIE SZORTY (KS5414)", garment="shorts", price=31.03, basket_cost=37.68)
        legacy = dict(source="code", stamp=NOW, live_stores=[
            dict(store="adidas.pl", price=120, url="https://www.adidas.pl/szorty-soft-lux-loose/KS5414.html", match="exact", live=False, at=NOW),
            dict(store="answear.com", price=420, url="https://answear.com/p/adidas-performance-buty-do-biegania-meskie-adistar-5-kk4212-1729892", match="exact", live=False, at=NOW),
        ])
        v = valuation7.value(d, legacy, NOW)
        self.assertEqual([s["store"] for s in v["shops"]], ["adidas.pl"])
        self.assertEqual(v["tier"], "thin")

    def test_cross_tld_same_seller_and_poland_check(self):
        self.assertEqual(valuation7.seller("https://www.otrium.com/product/x"), valuation7.seller("https://www.otrium.pl/product/x"))
        self.assertFalse(valuation7.sells_in_poland("https://www.zalando.de/nike"))
        self.assertTrue(valuation7.sells_in_poland("https://www.zalando.pl/nike"))

    def test_auto_prices_consent_does_not_trigger_captcha_cooldown(self):
        self.assertTrue(auto_prices.is_consent("https://consent.google.com/m", ""))
        self.assertTrue(auto_prices.is_consent("https://www.google.com/", "Zanim przejdziesz do Google"))
        self.assertFalse(auto_prices.is_consent("https://www.google.com/sorry/index", "Unusual traffic"))

    def test_eastend_dickies_jsonld_sku_normalized(self):
        from scanner.connectors import html as html_conn
        body = '<script type="application/ld+json">{"@type":"Product","name":"Kurtka zimowa Dickies Alatna","sku":"K0A4XP3BLK"}</script>'
        self.assertEqual(html_conn.page_code(body, "Dickies"), "DK0A4XP3BLK")

    def test_expanded_merchant_routes_stay_strict(self):
        self.assertEqual(lens_merchants.merchant("https://www.adidas.pl/szorty-soft-lux-loose/KS5414.html"), "adidas.pl")
        self.assertEqual(lens_merchants.merchant("https://eastend.pl/kurtki-damskie/899-4979-kurtka-dickies.html"), "eastend.pl")
        self.assertEqual(lens_merchants.merchant("https://www.r-gol.com/bluza-adidas-tiro,p-12345"), "r-gol.com")
        self.assertFalse(lens_merchants.merchant("https://www.adidas.pl/szorty/KS5414.html?foo=1"))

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

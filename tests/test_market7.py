import json
import unittest
from unittest.mock import patch

from scanner import engine7, http, market7, valuation7
from scanner.connectors import cards
from scripts import lens_live_helper, merge_data_json, price_recheck
from scrapers.adapters.extra_stores import IntersportPlAdapter

NOW = 1_798_000_000


class MarketTests(unittest.TestCase):
    def test_only_one_preview_per_merchant_no_invented_links(self):
        rec = dict(stamp=NOW, stores=[
            dict(store="Test", price=231), dict(store="www.test.pl", price=208),
            dict(store="Seller", price=111), dict(store="Home", price=1),
            dict(store="Other", price=float("nan")), dict(store="<img>", price=99)])
        d = dict(domain="home.pl", shops=[dict(store="seller.pl")], lens_live=rec)
        self.assertEqual(market7.visual_prices(d, NOW), [dict(store="www.test.pl", price=208, at=NOW)])
        self.assertEqual(market7.visual_prices(d, NOW+259200), [])

    def test_code_beats_lens_without_losing_merchant_list(self):
        lens = dict(source="lens", stamp=NOW-30, low=200, stores=[dict(store="Aaa", price=230)])
        code = dict(source="code", stamp=NOW, low=150, live_stores=[dict(price=160)])
        for old, new in ((lens, code), (code, lens)):
            for out in (lens_live_helper.merge_record(old, new, NOW), merge_data_json.merge_lens_record(old,new,NOW)):
                self.assertEqual(out["source"], "code")
                self.assertEqual(out["visual"]["stores"], lens["stores"])
                self.assertEqual(out["low"], 150)

    def test_reuse_requires_readable_code_and_different_seller(self):
        url = "https://sklep.pl/nike-dunk-DD1391-100"
        item = dict(brand="Nike", sku="DD1391100", title="Nike Dunk", garment="shoe", url="https://outlet.pl/x")
        q = dict(at=NOW, price=350, code="DD1391-100", currency="PLN", ok=True, m={"a": "exact"})
        idx = market7.index_prices({url:q}, NOW)
        for diff in [dict(sku="DD1391-101"), dict(sku="DD1391"), dict(url=url), dict(brand="Puma")]:
            d = dict(item, **diff)
            market7.attach_prices(d, idx)
            self.assertNotIn("lens_live", d)
        market7.attach_prices(item, idx)
        self.assertEqual(item["lens_live"]["live_stores"][0]["price"],350)
        for diff in [dict(currency="EUR"),dict(m={"a":"similar"}),dict(at=NOW-86401),dict(ok=False),dict(in_stock=False)]:
            self.assertFalse(market7.index_prices({url:dict(q, **diff)}, NOW))

    def test_previous_distinct_price_never_crosses_variants(self):
        current = dict(code="DD1391-100", currency="PLN", price=220, match="exact", name="Nike")
        initial = price_recheck.update_quote({}, current, "a", NOW-60)
        lower = price_recheck.update_quote(initial, dict(current, price=180), "a", NOW-30)
        same = price_recheck.update_quote(lower, dict(current, price=180), "a", NOW)
        self.assertEqual((same["previous_price"], same["previous_at"]),(220,NOW-60))
        url="https://shop.pl/variant"
        rec=engine7.overlay(dict(stamp=NOW-60,live_stores=[dict(url=url,price=220)]),"a",{url:same})
        rows=valuation7.shop_links(dict(sku="DD1391100",brand="Nike",url="https://outlet.pl/x"),rec,NOW)
        self.assertEqual((rows[0]["price"],rows[0]["previous_price"]),(180,220))
        newer = price_recheck.update_quote(same, dict(current, code="DD1391-101"), "b", NOW+20)
        self.assertNotIn("previous_price",newer)
        self.assertEqual(merge_data_json.merge_store_record(same,newer)["m"],{"b":"exact"})

    def test_intersport_structured_cards_and_half_sizes(self):
        store=dict(id="intersport_pl",name="Intersport",currency="PLN", shipping_to_pl=12.99,
                   adapter="intersport_pl",layer="pl_retail",country="PL")
        url="https://www.intersport.pl/obuwie/_nike/wyprzedaz/"
        row=dict(product_id="123",name="Buty męskie Nike Dunk Low DD1391-100",price="529.9900",
                 price_promo="219.9900",sizes_str="41 1/2 42",url_path="nike-dunk.html",manufacturer_name="Nike")
        body="<div data-row='"+json.dumps(row)+"'></div>"
        o=cards.parse_intersport(body,store,{"PLN":1},url)[0]
        self.assertEqual((o.price_pln,o.sizes),(219.99,["41.5","42"]))
        self.assertEqual(IntersportPlAdapter(store).parse(body,url)[0].pricePLN,219.99)

    def test_retry_after_and_group_health(self):
        url="https://outlet.pl/sale"
        with patch.object(http,"_REFUSALS",{}),patch.object(http.time,"time",return_value=NOW):
            http._record_refusal(url,429,"8500")
            http._record_refusal(url,429,"60")
            self.assertEqual(http.refusal(url),(429,NOW+8500))
            with patch.object(http,"_get_curl_session",side_effect=AssertionError):
                self.assertEqual(http.fetch(url,use_cache=False),(429,""))
        report=[dict(id="s",status="blocked",offers=0,http=429,retry_at=NOW+8500)]
        result=engine7.store_coverage(report,{"s":dict(url=url)},NOW)
        self.assertEqual(result["outlet.pl"]["http"],429)

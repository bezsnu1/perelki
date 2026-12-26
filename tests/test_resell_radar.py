import unittest

from scanner import resell_radar, valuation7
from scanner.connectors import cards
from scanner.flip_margin import margin
from scanner.resell_engine import calculate_profit

NOW = 1_798_000_000


def deal(**fields):
    d = dict(price=100, fee=20, free=200, url="https://outlet.pl/item", source_type="store",
             brand="Nike", sku="DD1391-100", proof="code", exact_n=1, resell_source="code",
             sizes=["42"], check="confirmed", size_tier="HOT", liquidity=55, condition_grade="DS",
             stamp=NOW, read=NOW, lens_live=dict(stamp=NOW), resell_gross_pln=310, sure=True, confidence_score=80,
             shops=[dict(kind="exact", live=True, url="https://inny.pl/item", price=400, at=NOW)])
    return dict(d, **fields)


def assess(**fields):
    return resell_radar.assess(deal(**fields), NOW)


class RadarTest(unittest.TestCase):
    def test_exact_is_a_comparison_not_a_sale(self):
        f = assess()
        self.assertEqual((f["level"], f["cost"], f["stress_net"]), ("exact", 120, 120.69))
        self.assertEqual(f["reference"]["store"], "inny.pl")
        self.assertEqual(f["expires"], NOW + 21600)
        self.assertEqual(assess(shops=[], peers=[dict(url="https://inny.pl/x", price=400, direct=True,
                                                     at=NOW)])["level"], "exact")

    def test_no_inflated_confidence(self):
        ref = deal()["shops"][0]
        for diff in (dict(at=NOW-86401), dict(live=False), dict(url="https://outlet.pl/y"),
                     dict(url="https://ceneo.pl/1"), dict(url="https://inny.de/y"),
                     dict(url="https://vinted.pl/item"), dict(kind="similar"), dict(price=0)):
            with self.subTest(diff=diff):
                self.assertEqual(assess(shops=[dict(ref, **diff)])["level"], "verify")
        self.assertEqual(assess(sku="DD1391")["level"], "verify")
        self.assertEqual(assess(sku="", sku_hint="DD1391-100", resell_source="lens")["level"], "verify")
        self.assertEqual(assess(shops=[], peers=[ref])["level"], "verify")

    def test_lens_expiry_is_independent_of_stock_refresh(self):
        for stamp in (NOW-259200, NOW-86400, NOW+3600, None):
            self.assertIsNone(assess(resell_source="lens", lens_live=dict(stamp=stamp)))
        f = assess(resell_source="lens", lens_live=dict(stamp=NOW-86300))
        self.assertEqual(f["expires"], NOW+100)
        self.assertEqual(f["priced_at"], NOW-86300)

    def test_own_asking_price_matches_vinted_engine(self):
        f = assess()
        for price in (99, 150, 203):
            self.assertEqual(round(price - round(price*f["negotiation_pct"], 2) - f["fixed_cost"], 2),
                             calculate_profit(100, price, inbound_shipping_pln=20, domain="outlet.pl")["net_profit_pln"])

    def test_sku_research_has_no_invented_profit(self):
        f = assess(resell_source="guess")
        self.assertEqual(f["level"], "research")
        self.assertTrue({"stress_net", "net", "stress_roi", "stress_sell"}.isdisjoint(f))
        self.assertGreater(f["target_sell"], f["break_even"])
        self.assertIsNone(assess(resell_source="guess", sku="", sku_hint="DD1391-100"))

    def test_required_listing_meets_both_targets_to_one_cent(self):
        for price in (100, 300):
            f = margin(deal(price=price), min_net=100, min_roi=30)
            target = max(100, f["cost"] * .30)
            def profit(sale):
                return calculate_profit(price, sale, inbound_shipping_pln=f["cost"]-price,
                                        domain="outlet.pl")["net_profit_pln"]
            self.assertGreaterEqual(profit(f["target_sell"]), target)
            self.assertLess(profit(f["target_sell"]-.01), target)

    def test_blocked_or_too_weak(self):
        for diff in (dict(stamp=NOW-21601), dict(read=NOW-21601), dict(read=NOW+500),
                     dict(fee=None), dict(fee=-1), dict(fee=""), dict(shipping_unknown=True),
                     dict(resell_gross_pln=180), dict(price=300, resell_gross_pln=440),
                     dict(check="unknown"), dict(size_tier="BRICK"), dict(sizes=[]),
                     dict(liquidity=44), dict(source_type="local"), dict(is_risky=True),
                     dict(condition_grade="USED"), dict(clash="other"), dict(tier="trap"),
                     dict(url="javascript:void(0)"), dict(kit=True), dict(confidence_score=49)):
            with self.subTest(diff=diff):
                self.assertIsNone(assess(**diff))

    def test_reject_old_threshold_and_small_roi(self):
        self.assertIsNone(assess(resell_gross_pln=200))
        self.assertIsNone(assess(price=500, resell_gross_pln=780))
        self.assertIsNotNone(assess(price=500, resell_gross_pln=860, shops=[]))

    def test_discovery_does_not_claim_profit(self):
        d = dict(price=50, original=350, resell_gross_pln=180, sku="", resell_source="guess",
                 image="https://example.pl/a.jpg")
        found = assess(**d)
        self.assertEqual(found["level"], "research")
        self.assertNotIn("stress_net", found)
        self.assertIsNone(assess(**dict(d, original=150)))
        self.assertIsNone(assess(**dict(d, image="")))

    def test_expired_data_is_cleared_on_refresh(self):
        item = deal()
        resell_radar.enrich([item], NOW)
        self.assertIn("flip", item)
        resell_radar.enrich([item], NOW+21601)
        self.assertNotIn("flip", item)

    def test_query_parameter_is_not_a_product_variant(self):
        url = "https://inny.pl/DD1391-101?ref=DD1391-100"
        self.assertFalse(valuation7._same_code(deal(), {"url": url}))
        self.assertTrue(valuation7._same_code(deal(), {"url": "https://inny.pl/dd1391-100"}))

    def test_instalment_and_coupon_are_not_cash_prices(self):
        store = dict(id="outlet", name="Outlet", currency="PLN", shipping_to_pl=10, url="https://outlet.pl")
        ido = '<div data-product_id="123"><a class="product__name" href="/nike">Buty Nike Air Max 90</a>'
        ps = '<article class="product-miniature"><h2 class="product-title"><a href="/nike">Buty Nike Air Max 90</a></h2>'
        for parser, prefix, bad, good in [
                (cards.parse_idosell, ido, '<strong class="price price--installment">Rata od 24,99 zł/mies.</strong>',
                 '<strong class="price">249,90 zł</strong>'),
                (cards.parse_prestashop, ps, '<span class="price" content="94.99">z kodem TEST 94,99 zł</span>',
                 '<span class="price">249,90 zł</span>')]:
            with self.subTest(prefix=prefix):
                self.assertEqual(parser(prefix+bad, store, {"PLN": 1}, store["url"]), [])
                offers = parser(prefix+bad+good, store, {"PLN": 1}, store["url"])
                self.assertEqual([x.price_pln for x in offers], [249.90])

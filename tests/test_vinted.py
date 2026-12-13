"""Testy parsowania cen Vinted + dedup alertow."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner.core.vinted import (VintedChecker, build_query, comparable, match_score,
                                 median_of_listings, parse_catalog_pln_prices, product_kind,
                                 store_kind, watchlist_query)
from scanner.models import Deal, Offer
from scanner.storage.db import Store


class TestVintedParse(unittest.TestCase):
    def test_prices_extracted(self):
        html = "".join(
            f'<span data-testid="product-item-id-{i}--price-text">{p} zł</span>'
            for i, p in enumerate(["38,99", "49,00", "179,00"]))
        self.assertEqual(parse_catalog_pln_prices(html), [38.99, 49.0, 179.0])

    def test_same_price_kept_per_listing(self):
        html = "".join(
            f'<span data-testid="product-item-id-{i}--price-text">38,99 zł</span>'
            for i in range(3))
        self.assertEqual(len(parse_catalog_pln_prices(html)), 3)

    def test_no_prices(self):
        self.assertEqual(parse_catalog_pln_prices("<html>nic tu nie ma</html>"), [])

    def test_thousands_with_hard_spaces(self):
        # Vinted rozdziela tysiace twarda spacja (U+00A0 albo U+202F) lub &nbsp;.
        prices = ["1\u00a0234,00\u00a0zł", "2\u202f050,50 zł", "1&nbsp;100,00&nbsp;zł", "58.60 zł"]
        html = "".join(
            f'<span data-testid="product-item-id-{i}--price-text">{p}</span>'
            for i, p in enumerate(prices))
        self.assertEqual(parse_catalog_pln_prices(html), [1234.0, 2050.5, 1100.0, 58.6])


class TestDedup(unittest.TestCase):
    def test_dedup_7_days(self):
        with tempfile.TemporaryDirectory() as d:
            db = Store(os.path.join(d, "t.db"))
            key = Store.key("s1", "Nike Air Force 1", 99.0)
            self.assertFalse(db.already_sent(key, 7))
            db.mark_sent(key)
            self.assertTrue(db.already_sent(key, 7))
            self.assertFalse(db.already_sent(Store.key("s1", "Inny model", 99.0), 7))
            db.close()

    def test_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            db = Store(os.path.join(d, "t.db"))
            self.assertFalse(db.in_cooldown("s1"))
            db.set_cooldown("s1", 12.0)
            self.assertTrue(db.in_cooldown("s1"))
            db.close()


class TestEnrich(unittest.TestCase):
    """enrich() ma pytać Vinted po marce + tytule (nie po wewnętrznym SKU
    sklepu) i najpierw sprawdzać watchlistę / największe zniżki."""

    def _deal(self, title, brand, price, orig, wl="", sku="XYZ-123-INTERNAL"):
        o = Offer(store_id="s1", store_name="Test", title=title, brand=brand,
                  url="https://example.com/x", price_pln=price,
                  original_price_pln=orig, sku=sku)
        return Deal(offer=o, watchlist_match=wl)

    def test_queries_use_brand_and_title_not_sku(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=10)
            seen = []
            vc.get_prices = lambda q, kind="": seen.append(q) or (150.0, 5)
            cands = [self._deal("Air Force 1 Low White", "Nike", 99.0, 199.0, wl="Nike Air Force 1")]
            self.assertEqual(vc.enrich(cands), 1)
            self.assertEqual(seen, ["Nike Air Force 1 Low White"])
            self.assertNotIn("XYZ-123-INTERNAL", seen[0])
            vc.close()

    def test_watchlist_first_despite_lower_price(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=1)
            seen = []
            vc.get_prices = lambda q, kind="": seen.append(q) or (150.0, 5)
            cheap = self._deal("Nike Random Runner", "Nike", 50.0, 200.0)
            wl = self._deal("Air Force 1 Low", "Nike", 120.0, 200.0, wl="Nike Air Force 1")
            try:
                vc.enrich([cheap, wl])
                # Limit zapytan pilnuje teraz get_prices (tu podmienione),
                # wiec sprawdzamy kolejnosc: watchlista idzie pierwsza.
                self.assertEqual(seen[0], "Nike Air Force 1 Low")
            finally:
                vc.close()

    def test_limit_stops_network_but_cache_still_used(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=0)
            try:
                vc._store("Nike Air Force 1 Low", 210.0, 12)
                a = self._deal("Nike Random Runner", "Nike", 50.0, 200.0)
                b = self._deal("Air Force 1 Low", "Nike", 120.0, 200.0)
                self.assertEqual(vc.enrich([a, b]), 1)  # bez sieci, tylko cache
                self.assertEqual((b.vinted_median_pln, b.vinted_offers), (210.0, 12))
                self.assertIsNone(a.vinted_median_pln)
            finally:
                vc.close()


def _catalog(items):
    """Strona katalogu Vinted: opis ogloszenia w alt zdjecia."""
    return "".join(
        f'<img class="web_ui__Image" data-testid="product-item-id-{i}--image--img" '
        f'alt="{t}, marka: Nike, stan: Dobry, rozmiar: {s}, {p} zł, {p} zł">'
        for i, (t, s, p) in enumerate(items))


class TestProductKind(unittest.TestCase):
    def test_kinds(self):
        cases = {
            "Koszulka Nike NFL Baltimore Ravens Nike SS Club Crew Tee Dark Grey Heather": "top",
            "T-shirt Nike": "top",
            "Nike NFL Baltimore Ravens Game Jersey Lamar Jackson": "jersey",
            "Koszulka meczowa Borussia Dortmund domowa": "jersey",
            "Nike Club Jersey Shorts": "shorts",
            "adidas Superstar Damen Sneaker Low Top Sneaker": "shoes",
            "Polo Ralph Lauren Cable Knit Sweater": "sweat",
            "Polo Ralph Lauren czapka": "headwear",
            "Nike Tech Fleece Joggers": "pants",
            "adidas Firebird Track Top": "jacket",
            "NIKE Summerized Destroyer Herren Jacke": "jacket",
            "Bluza z kapturem Nike": "sweat",
            "Nike Tech Fleece": "",
            "Puma AC Mailand TECH Winter-Trainingshose": "pants",
            "adidas Frankreich Rugby Z.N.E Quarter-Zip": "sweat",
            "adidas Copa Fußballschuhe": "shoes",
            "Nike Herren Laufjacke": "jacket",
            "Nike Full-Zip Jacket": "jacket",
            # ogloszenia z innych krajow na vinted.pl
            "Sportovní boty Adidas PW HU Holi NMD MC": "shoes",
            "Lyžařská bunda Adidas (Stella Mc Cartney)": "jacket",
            "Cizme iarna ski adidas by Stella Mc Cartney": "shoes",
            "Mikina Nike Tech Fleece": "sweat",
            "Tričko Nike NFL Ravens": "top",
            "Maillot PSG Nike 2023": "jersey",
            # sukienki / spodnice i niemieckie zlozenia
            "adidas FIGC SUKIENKA NIEBIESKA": "dress",
            "Sukienka koszulowa Ralph Lauren": "dress",
            "Nike Tennis Spódniczka": "skirt",
            "adidas Own The Run Laufshorts": "shorts",
            "Nike Dri-FIT Funktionsshirt": "top",
            "Puma Kapuzensweatshirt": "sweat",
            "Puma BVB Heimtrikot 2024": "jersey",
            "Nike Lauftights": "pants",
        }
        for title, kind in cases.items():
            with self.subTest(title=title):
                self.assertEqual(product_kind(title), kind)

    def test_store_kind_uses_category_for_shoes(self):
        self.assertEqual(store_kind("Nike Wmns Total 90 Shox Magia QS", "footwear"), "shoes")
        self.assertEqual(store_kind("Nike Wmns Total 90 Shox Magia QS", "apparel"), "")

    def test_watchlist_query(self):
        self.assertEqual(watchlist_query("Nike Air Max Plus (TN)"), "Nike Air Max Plus")
        self.assertEqual(watchlist_query("Patagonia Synchilla / Retro-X"), "Patagonia Synchilla")
        self.assertEqual(watchlist_query("adidas Superstar"), "adidas Superstar")


class TestComparableKind(unittest.TestCase):
    """Mediana tylko z tego samego rodzaju rzeczy (test 9.12.2026: T-shirt
    Ravens dostal mediane 180 zl z koszulek meczowych i bluz)."""
    Q = "Nike NFL Baltimore Ravens"

    @staticmethod
    def _it(title, size="L"):
        return {"title": title, "brand": "Nike", "size": size, "price": 100.0}

    def test_tee_does_not_take_jerseys_hoodies_or_caps(self):
        self.assertTrue(comparable(self._it("Koszulka Nike NFL Baltimore Ravens"), self.Q, "top"))
        self.assertTrue(comparable(self._it("Nike NFL Baltimore Ravens"), self.Q, "top"))  # nie wiadomo
        self.assertFalse(comparable(self._it("Jersey Nike NFL Baltimore Ravens Lamar Jackson"), self.Q, "top"))
        self.assertFalse(comparable(self._it("Bluza Nike NFL Baltimore Ravens"), self.Q, "top"))
        self.assertFalse(comparable(self._it("Czapka Nike NFL Baltimore Ravens", "Uniwersalny"), self.Q, "top"))

    def test_jersey_accepts_plain_tees(self):  # ostroznie: nizsza mediana, nie wyzsza
        self.assertTrue(comparable(self._it("Koszulka Nike NFL Baltimore Ravens"), self.Q, "jersey"))

    def test_without_kind_behaves_as_before(self):
        self.assertTrue(comparable(self._it("Bluza Nike NFL Baltimore Ravens"), self.Q, ""))

    def test_shoes_reject_clothes_and_letter_sizes(self):
        q = "Nike Total 90 Shox Magia"
        self.assertTrue(comparable(self._it("Nike Total 90 Shox Magia", "38"), q, "shoes"))
        self.assertFalse(comparable(self._it("Nike Total 90 Shox Magia", "M / 38 / 10"), q, "shoes"))
        self.assertFalse(comparable(self._it("Koszulka Nike Total 90", "38"), q, "shoes"))

    def test_median_only_from_same_kind(self):
        body = _catalog([("Koszulka Nike NFL Baltimore Ravens", "L", "50,00"),
                         ("T-shirt Nike NFL Baltimore Ravens", "M", "55,00"),
                         ("Koszulka Nike NFL Baltimore Ravens logo", "XL", "60,00"),
                         ("Jersey Nike NFL Baltimore Ravens Lamar Jackson", "L", "300,00"),
                         ("Koszulka meczowa Nike NFL Baltimore Ravens", "L", "320,00"),
                         ("Bluza Nike NFL Baltimore Ravens", "L", "150,00")])
        self.assertEqual(VintedChecker.summarize(body, self.Q, "top"), (55.0, 3, 6))
        self.assertEqual(VintedChecker.summarize(body, self.Q, ""), (105.0, 6, 6))

    def test_same_listing_counts_once(self):
        # test 9.12.2026: 3 z 4 "ofert" kurtki Destroyer = ta sama kurtka L za 289 zl
        q = "Nike Summerized Destroyer"
        items = [{"title": "Nike Summerized Destroyer Bomber Jacket", "brand": "Nike",
                  "size": "L", "price": 289.0} for _ in range(3)]
        items.append({"title": "Nike Summerized Destroyer Bomber Jacket", "brand": "Nike",
                      "size": "L", "price": 129.0})
        self.assertEqual(median_of_listings(items, q, "jacket"), (209.0, 2))

    def test_closest_listings_first(self):
        # "Nike Air Force 1" nie bierze ceny z "Nike Air Max 1", gdy AF1 jest dosc
        q = "Nike Air Force 1"

        def it(t, p):
            return {"title": t, "brand": "Nike", "size": "42", "price": p}
        af1 = [it("Nike Air Force 1 Low", 200.0), it("Air Force 1 07 Nike", 220.0),
               it("Nike Air Force 1 białe", 240.0)]
        am1 = [it("Nike Air Max 1", 400.0), it("Nike Air Max 1 Patta", 900.0)]
        self.assertEqual(median_of_listings(af1 + am1, q, "shoes"), (220.0, 3))
        # za malo dokladnych -> szersze dopasowanie (jak wczesniej)
        self.assertEqual(median_of_listings(af1[:2] + am1, q, "shoes"), (310.0, 4))

    def test_collab_x_is_not_a_query_word(self):
        # "Puma Speedcat OG x" na Vinted = same kolaboracje (Fenty, Sparco, ROSÉ)
        self.assertEqual(build_query("Puma", "Speedcat OG x SNS"), "Puma Speedcat OG SNS")
        self.assertEqual(build_query("Puma", "Puma × Fenty Creeper Phatty"), "Puma Fenty Creeper Phatty")
        self.assertEqual(build_query("adidas", "adidas X Crazyfast.3 FG"), "adidas Crazyfast.3 FG")
        self.assertEqual(build_query("Puma", "Puma X-Ray 2 Square"), "Puma X-Ray 2 Square")

    def test_other_collabs_do_not_count(self):
        # Vinted 9.12.2026, zapytanie "Puma Speedcat OG x": 5 kolaboracji = 368 zl
        def it(t, p):
            return {"title": t, "brand": "Puma", "size": "42", "price": p}
        collabs = [it("PUMA x sparco Speedcat OG Driving Shoes", 368.24),
                   it("Puma speedcat x Fenty", 603.2),
                   it("ÚJ Limitált atmos pink x Puma Speedcat Denim (38.5)", 611.5),
                   it("Speedcat VTG Burgundy x ROSÉ", 299.99)]
        plain = [it("Puma speedcat", 240.68), it("Buty Puma Speedcat skórzane retro", 149.0),
                 it("Puma Speedcat OG czarne", 260.0)]
        self.assertEqual(median_of_listings(collabs + plain, "Puma Speedcat OG", "shoes"), (240.68, 3))
        # kolaboracja ze sklepu: ta sama zostaje, inne odpadaja
        self.assertIsNotNone(match_score(it("Puma x SNS Speedcat", 400.0), "Puma Speedcat OG SNS", "shoes"))
        self.assertIsNone(match_score(it("Puma speedcat x Fenty", 603.2), "Puma Speedcat OG SNS", "shoes"))
        nike = {"title": "Nike Air Force 1 x Supreme", "brand": "Nike", "size": "44", "price": 500.0}
        self.assertIsNone(match_score(nike, "Nike Air Force 1 07", "shoes"))

    def test_x_that_is_not_a_collab(self):
        x_line = {"title": "adidas X Crazyfast.3 FG", "brand": "adidas", "size": "43", "price": 150.0}
        self.assertEqual(match_score(x_line, "adidas Crazyfast.3 FG", "shoes"), 1.0)
        jeans = {"title": "Spodnie Carhartt Klondike 32 x 34", "brand": "Carhartt WIP",
                 "size": "W32", "price": 120.0}
        self.assertEqual(match_score(jeans, "Carhartt WIP Klondike", "pants"), 1.0)

    def test_cache_is_per_kind(self):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=0)
            try:
                vc._store(vc._key(self.Q, "top"), 55.0, 3)
                self.assertEqual(vc.get_prices(self.Q, "top"), (55.0, 3))
                self.assertIsNone(vc.get_prices(self.Q, "sweat"))  # brak w cache, limit 0
            finally:
                vc.close()


class TestWatchlistFallback(unittest.TestCase):
    def test_watchlist_name_is_last_query(self):
        title = ("adidas Superstar Damen Sneaker mit ikonischem Shell Toe Design "
                 "Echtleder-Schuhe Low Top Sneaker EG4957 Schwarz")
        o = Offer(store_id="s1", store_name="T", title=title, brand="adidas", url="https://x",
                  price_pln=100.0, original_price_pln=400.0, category="footwear")
        deal = Deal(offer=o, watchlist_match="adidas Superstar")
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=10)
            seen = []

            def gp(q, kind=""):
                seen.append((q, kind))
                return (180.0, 12) if q == "adidas Superstar" else (None, 0)
            vc.get_prices = gp
            try:
                self.assertEqual(vc.enrich([deal]), 1)
                self.assertEqual(seen[-1], ("adidas Superstar", "shoes"))
                self.assertTrue(all(k == "shoes" for _, k in seen))
                self.assertEqual((deal.vinted_median_pln, deal.vinted_offers, deal.vinted_query),
                                 (180.0, 12, "adidas Superstar"))
            finally:
                vc.close()


class TestLookupMinOffers(unittest.TestCase):
    """Mediana z 1-2 ogloszen nie konczy szukania (test 9.12.2026: Superstar
    = 2 oferty z pelnego tytulu, 12 ofert z samej nazwy modelu)."""
    TITLE = "Buty Nike Air Force 1 07 LV8"

    def _run(self, answers):
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=10)
            seen = []

            def gp(q, kind=""):
                seen.append(q)
                return answers[len(seen) - 1] if len(seen) <= len(answers) else (None, 0)
            vc.get_prices = gp
            try:
                return vc.lookup("Nike", self.TITLE), vc.last_query, seen
            finally:
                vc.close()

    def test_goes_on_until_enough_offers(self):
        res, q, seen = self._run([(72.83, 2), (None, 0), (180.0, 12)])
        self.assertEqual(res, (180.0, 12))
        self.assertEqual(q, seen[2])
        self.assertEqual(len(seen), 3)

    def test_stops_at_first_query_with_enough_offers(self):
        res, _, seen = self._run([(150.0, 5), (999.0, 50)])
        self.assertEqual((res, len(seen)), ((150.0, 5), 1))

    def test_keeps_best_thin_result(self):
        res, q, seen = self._run([(150.0, 1), (160.0, 2), (None, 0)])
        self.assertEqual((res, q), ((160.0, 2), seen[1]))

    def test_thin_result_kept_when_limit_hit(self):
        res, q, seen = self._run([(150.0, 2), None])
        self.assertEqual((res, q, len(seen)), ((150.0, 2), seen[0], 2))


if __name__ == "__main__":
    unittest.main()

class TestVintedV7PricingFixes(unittest.TestCase):
    def test_multisize_reseller_spam_counts_once(self):
        # 10 rozmiarow tego samego handlarza po 542 zl nie moze zagluszyc tanich ofert
        q = "adidas Campus 00s Better Scarlet"
        spam = [
            {"title": "Adidas Campus 00s Better Scarlet Clear Pink", "brand": "adidas",
             "condition": "Nowy z metką", "size": sz, "price": 542.26}
            for sz in ("35.5", "36.5", "38", "38.5", "39", "40", "41", "42", "43", "44")
        ]
        cheap = [
            {"title": "Adidas Campus 00s czerwone", "brand": "adidas",
             "condition": "Nowy z metką", "size": "42", "price": 199.99},
            {"title": "Adidas Campus 00s crvene", "brand": "adidas",
             "condition": "Nowy z metką", "size": "44", "price": 225.94},
            {"title": "Adidas Campus 00s Better Scarlet Cloud White", "brand": "adidas",
             "condition": "Nowy bez metki", "size": "38", "price": 249.99},
        ]
        ref, n = median_of_listings(spam + cheap, q, "shoes", only_new=True, quantile=0.25)
        self.assertEqual(n, 4)
        self.assertLess(ref, 240.0)

    def test_special_editions_and_accessories_rejected(self):
        q = "Nike Air Force 1 Low 07"
        items = [
            {"title": "Limitowana sitovka Nike Air Force 1 07", "brand": "Nike",
             "condition": "Nowy z metką", "size": "", "price": 49.65},
            {"title": "Sznurówki Nike Air Force 1 07", "brand": "Nike",
             "condition": "Nowy z metką", "size": "42", "price": 15.0},
            {"title": "Nike Air Force 1 mid 07 gore-tex vibram", "brand": "Nike",
             "condition": "Nowy z metką", "size": "45", "price": 830.0},
            {"title": "Nike Air Force 1 07 LV8", "brand": "Nike",
             "condition": "Nowy z metką", "size": "43", "price": 499.0},
            {"title": "Nike Air Force 1 Low 07 białe", "brand": "Nike",
             "condition": "Nowy z metką", "size": "42", "price": 240.0},
            {"title": "Nike Air Force 1 07", "brand": "Nike",
             "condition": "Nowy bez metki", "size": "41", "price": 220.0},
            {"title": "Nike Air Force 1 Low 07", "brand": "Nike",
             "condition": "Nowy z metką", "size": "43", "price": 260.0},
        ]
        ref, n = median_of_listings(items, q, "shoes", only_new=True, quantile=0.25)
        self.assertEqual(n, 3)
        self.assertEqual(ref, 230.0)

    def test_get_prices_uses_price_low_to_high_and_catalog_ids(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=5, min_interval=0.0)
            captured = []

            def fake_fetch(url, timeout=16.0):
                captured.append(url)
                return 200, _catalog([
                    ("Adidas Arsenal FC Shorts", "M", "110.00"),
                    ("Adidas Arsenal FC Shorts", "L", "120.00"),
                    ("Adidas Arsenal FC Shorts", "XL", "130.00"),
                ])

            try:
                with patch("scanner.core.vinted.fetch", side_effect=fake_fetch):
                    vc.get_prices("adidas Arsenal FC", "shorts")
                self.assertEqual(len(captured), 1)
                self.assertIn("order=price_low_to_high", captured[0])
                self.assertIn("catalog_ids[]=80", captured[0])
                self.assertIn("catalog_ids[]=15", captured[0])
            finally:
                vc.close()

    def test_price_book_skips_v6_and_thin_offers(self):
        import json, time
        with tempfile.TemporaryDirectory() as d:
            pb = os.path.join(d, "vinted_prices.json")
            with open(pb, "w", encoding="utf-8") as f:
                json.dump({
                    "version": 6,
                    "entries": {"adidas Arsenal FC [shorts]": {"price": 610.0, "offers": 11, "ts": time.time()}},
                }, f)
            vc = VintedChecker(os.path.join(d, "t.db"), price_book_path=pb, min_offers=3)
            try:
                self.assertEqual(vc.price_book, {})  # stary v6 musi byc zignorowany
                vc._store("Nike Test Thin [shoes]", 500.0, 1)
                self.assertNotIn("Nike Test Thin [shoes]", vc.price_book)  # 1 oferta nie wchodzi do cennika
                vc._store("Nike Test Good [shoes]", 220.0, 5)
                self.assertIn("Nike Test Good [shoes]", vc.price_book)
            finally:
                vc.close()


class TestVintedQueryPrecisionAndCaseCache(unittest.TestCase):
    def test_footwear_with_jogger_in_name_stays_shoes_and_pant_is_pants(self):
        self.assertEqual(store_kind("Converse x Golf le Fleur 1908 Jogger OX", "footwear"), "shoes")
        self.assertEqual(store_kind("adidas Nite Jogger", "footwear"), "shoes")
        self.assertEqual(store_kind("Dickies Original Fit Straight Leg 874 Recycled Work Pant", "apparel"), "pants")
        self.assertEqual(store_kind("Carhartt WIP Pierce Pant Straight", "apparel"), "pants")

    def test_new_balance_sku_as_title_recovers_model_and_style_code(self):
        from scanner.core.vinted import extract_style_code, query_variants
        self.assertEqual(extract_style_code("BB550PWT", "BB550PWT - Sea Salt/Angora"), "BB550PWT")
        self.assertEqual(query_variants("New Balance", "BB550PWT - Sea Salt/Angora"), ["New Balance 550"])
        self.assertEqual(query_variants("New Balance", "M2002RDA - Rain Cloud"), ["New Balance 2002R"])
        self.assertEqual(query_variants("New Balance", "U9060ECA - White"), ["New Balance 9060"])

    def test_clean_first_variants_and_mid_title_numeric_model(self):
        from scanner.core.vinted import query_variants
        v_dickies = query_variants("Dickies", "Dickies Original Fit Straight Leg 874 Recycled Work Pant Dark Navy")
        self.assertIn("Dickies 874", v_dickies)
        v_puma = query_variants("Puma", "PUMA SUEDE Classic XXI Unisex Leder Sneaker 374915-02")
        self.assertEqual(v_puma[0], "Puma SUEDE Classic XXI")
        v_carhartt = query_variants("Carhartt WIP", "Spodnie damskie białe Carhartt WIP Pierce Pant Straight")
        self.assertEqual(v_carhartt[0], "Carhartt WIP Pierce Straight")
        v_vans = query_variants("Vans", "Trampki damskie białe Vans ComfyCush Old Skool")
        self.assertEqual(v_vans[0], "Vans ComfyCush Old Skool")
        v_dunk = query_variants("Nike", "Nike Dunk Low Reverse Curry 2024")
        self.assertNotIn("Nike 2024", v_dunk)

    def test_cache_and_price_book_are_case_insensitive_and_dedup_on_save(self):
        with tempfile.TemporaryDirectory() as d:
            pb_path = os.path.join(d, "vinted_prices.json")
            vc = VintedChecker(os.path.join(d, "t.db"), max_queries=0, price_book_path=pb_path)
            try:
                vc._store(vc._key("Puma Palermo", "shoes"), 97.64, 73)
                self.assertEqual(vc.get_prices("Puma PALERMO", "shoes"), (97.64, 73))
                vc.price_book["Puma PALERMO [shoes]"] = {"price": 95.0, "offers": 70, "ts": 1.0}
                vc._price_book_dirty = True
                vc.save_price_book()
            finally:
                vc.close()
            vc2 = VintedChecker(os.path.join(d, "t2.db"), max_queries=0, price_book_path=pb_path)
            try:
                self.assertEqual(len(vc2.price_book), 1)
                self.assertEqual(vc2.get_prices("PUMA palermo", "shoes"), (97.64, 73))
            finally:
                vc2.close()

"""Testy na prawdziwym kodzie strony sklepu (wycinek 8a.pl, Magento, 9.12.2026)
i na liczniku sklepow w pipeline. Zmiana szablonu sklepu = czerwony test,
a nie ciche 0 ofert."""
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner.connectors import html as html_conn  # noqa: E402
from scanner.core.vinted import VintedChecker, build_query, query_variants  # noqa: E402
from scanner.core import filters as F  # noqa: E402
from scanner.models import Offer  # noqa: E402

FIXTURE = os.path.join(BASE, "tests", "fixtures", "magento_8a_outlet.html")
STORE = {"id": "t8a", "name": "8a.pl test", "url": "https://8a.pl/kurtki/outlet",
         "connector": "html", "currency": "PLN", "shipping_to_pl": 12.0}


def _fixture():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


class MagentoParserTest(unittest.TestCase):
    def test_parses_whitelisted_brands_only(self):
        offers = html_conn.parse_page(_fixture(), STORE, {"PLN": 1.0})
        brands = sorted({o.brand for o in offers})
        self.assertEqual(brands, ["Patagonia", "The North Face", "adidas"])
        # Arcteryx nie jest na whiteliscie marek - nie moze przejsc.
        self.assertFalse(any("Arcteryx" in o.title for o in offers))

    def test_prices_and_links_are_real(self):
        offers = html_conn.parse_page(_fixture(), STORE, {"PLN": 1.0})
        self.assertEqual(len(offers), 3)
        for o in offers:
            self.assertGreater(o.price_pln, 0)
            self.assertTrue(o.url.startswith("https://8a.pl/"))
            if o.original_price_pln is not None:
                self.assertGreater(o.original_price_pln, o.price_pln)
            self.assertEqual(o.category, "apparel")

    def test_next_page_from_magento_button(self):
        self.assertEqual(html_conn.next_page_url(_fixture(), STORE["url"]),
                         "https://8a.pl/kurtki/outlet?p=2")

    def test_next_page_rel_next_and_ignores_hash(self):
        body = '<link rel="next" href="/sale?page=3">'
        self.assertEqual(html_conn.next_page_url(body, "https://x.pl/sale?page=2"),
                         "https://x.pl/sale?page=3")
        self.assertIsNone(html_conn.next_page_url('<a class="action next" href="#">', "https://x.pl/a"))
        self.assertIsNone(html_conn.next_page_url("<p>brak</p>", "https://x.pl/a"))

    def test_fetch_store_follows_pages_up_to_limit(self):
        body = _fixture()
        calls = []

        def fake_fetch(url, *a, **k):
            calls.append(url)
            return 200, body.replace("?p=2", "?p=%d" % (len(calls) + 1))

        with mock.patch.object(html_conn, "fetch", fake_fetch), mock.patch.object(html_conn.time, "sleep"):
            offers, problem = html_conn.fetch_store(STORE, {"PLN": 1.0}, max_pages=3)
        self.assertIsNone(problem)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(offers), 9)

    def test_fetch_store_reports_http_error(self):
        with mock.patch.object(html_conn, "fetch", lambda *a, **k: (500, "")):
            offers, problem = html_conn.fetch_store(STORE, {"PLN": 1.0})
        self.assertEqual(offers, [])
        self.assertIn("500", problem)

    def test_fetch_store_reports_block(self):
        with mock.patch.object(html_conn, "fetch", lambda *a, **k: (403, "")):
            _, problem = html_conn.fetch_store(STORE, {"PLN": 1.0})
        self.assertEqual(problem, "403")


class VintedQueryTest(unittest.TestCase):
    def test_strips_color_sku_and_filler(self):
        self.assertEqual(build_query("Nike", "Buty męskie Nike Air Force 1 07 - białe (CW2288-111)"),
                         "Nike Buty Air Force 1 07")
        self.assertEqual(build_query("adidas", "adidas Originals Samba OG B75806"),
                         "adidas Originals Samba OG")
        self.assertEqual(
            build_query("The North Face", "Kurtka The North Face 1996 Retro Nuptse Jacket NF0A3C8D-LE4"),
            "The North Face Kurtka 1996 Retro Nuptse Jacket")


    def test_strips_numeric_codes_and_german_words(self):
        self.assertEqual(build_query("Puma", "Puma Borussia Dortmund TECH Jacke 778793-10"),
                         "Puma Borussia Dortmund TECH")
        self.assertEqual(build_query("Asics", "Asics Wrestling Singlet Ringeranzug 157518-0043"),
                         "Asics Wrestling Singlet")

    def test_drops_german_descriptions_and_release_tags(self):
        # test 9.12.2026: takie slowa dawaly na Vinted 0 ofert (3 zmarnowane zapytania)
        self.assertEqual(build_query("adidas", "adidas sportliche NMD_V3 Sneaker nachhaltige Lauf-Schuhe"),
                         "adidas NMD_V3 Sneaker")
        self.assertEqual(build_query("Nike", "Nike Wmns Total 90 Shox Magia QS"),
                         "Nike Total 90 Shox Magia")
        self.assertEqual(build_query("adidas", "Bluza rozpinana adidas Firebird"),
                         "adidas Bluza Firebird")
        # tytul caly z malych liter zostaje bez zmian
        self.assertEqual(build_query("nike", "nike air max 90 essential"),
                         "nike air max 90 essential")

    def test_german_colors_compounds_and_names(self):
        # test 9.12.2026: kazde z tych zapytan dalo na Vinted 0 ofert
        cases = {
            ("adidas", "adidas Mc80 Schwarz Weiß/Braun"): "adidas Mc80",
            ("adidas", "adidas ZG23 Cleats Schwarz/Grün"): "adidas ZG23 Cleats",
            ("adidas", "adidas NMD_V3 Sneaker und BOOST Dämpfung"): "adidas NMD_V3 Sneaker BOOST",
            ("adidas", "adidas D.O.N Issue 4 Basketballschuhe ab Schuh-Größe"): "adidas D.O.N Issue 4",
            ("Puma", "Puma AC Mailand TECH Winter-Trainingshose"): "Puma AC Milan TECH",
            ("adidas", "adidas Frankreich Rugby Z.N.E Quarter-Zip"): "adidas Francja Rugby Z.N.E Quarter-Zip",
            ("Nike", "Nike SZORTY Dri-FIT SZORTY"): "Nike SZORTY Dri-FIT",
            ("Puma", "Puma Speedcat *Mixed Feel*"): "Puma Speedcat Mixed Feel",
            ("Nike", "Nike Air Max 90 White/Black"): "Nike Air Max 90",
        }
        for (brand, title), query in cases.items():
            with self.subTest(title=title):
                self.assertEqual(build_query(brand, title), query)
        # sam opis bez modelu -> nie pytamy Vinted (wczesniej 3 puste zapytania)
        self.assertEqual(query_variants("Nike", "Nike Cargo-Hose Alltags-Hose Baumwoll-Hose in Hellgrau"), [])
        # angielskie kolory w tytule zostaja (polscy sprzedajacy tez je pisza)
        self.assertEqual(build_query("Nike", "Air Force 1 Low White"), "Nike Air Force 1 Low White")

    def test_vague_queries_are_not_sent(self):
        # test 9.12.2026: "adidas Mc" (buty golfowe) = mediana 450 zl z kolaboracji
        # Stella McCartney -> falszywy alert. Sama marka + kolor/rodzaj to nie model.
        golf = ("adidas Mc Damen Golf-Schuhe Echtleder-Schuhe mit Boost-Zwischensohle "
                "Sport-Schuhe ID0226 Schwarz oder IG0910 Weiß/Braun")
        self.assertEqual(query_variants("adidas", golf), [])
        self.assertEqual(query_variants("Nike", "Nike Woven Cargo-Hose Taschen Freizeit-Hose in Beige"), [])
        # technologia (Dri-FIT) to nie model
        self.assertEqual(query_variants("Nike", "Nike SZORTY Dri-FIT SZORTY"), [])
        self.assertEqual(query_variants("Nike", "Nike SZORTY Challenger Dri-FIT SZORTY"),
                         ["Nike SZORTY Challenger Dri-FIT", "Nike Challenger Dri-FIT"])
        self.assertEqual(query_variants("adidas", "adidas Mc80 Schwarz"), ["adidas Mc80"])
        self.assertEqual(query_variants("adidas", "adidas Firebird"), ["adidas Firebird"])
        with tempfile.TemporaryDirectory() as tmp:
            vc = VintedChecker(os.path.join(tmp, "v.db"), min_interval=0)
            with mock.patch.object(vc, "get_prices") as gp:
                self.assertIsNone(vc.lookup("adidas", golf, "shoes"))
                gp.assert_not_called()
            self.assertEqual(vc.stats["skipped_vague"], 1)
            vc.close()

    def test_variants_get_shorter_but_keep_model(self):
        v = query_variants("Nike", "Buty męskie Nike Air Force 1 07 LV8 Premium - białe (CW2288-111)")
        self.assertEqual(v, ["Nike Buty Air Force 1 07",
                             "Nike Air Force 1 07",
                             "Nike Air Force 1"])

    def test_lookup_falls_back_only_when_longer_query_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            vc = VintedChecker(os.path.join(tmp, "v.db"), min_interval=0)
            answers = {"Nike Buty Air Force 1 07": (None, 0),"Nike Air Force 1 07": (180.0, 40)}
            with mock.patch.object(vc, "get_prices",
                                   side_effect=lambda q, kind="": answers.get(q, (None, 0))) as gp:
                self.assertEqual(vc.lookup("Nike", "Buty Nike Air Force 1 07 LV8"), (180.0, 40))
                self.assertEqual(gp.call_count, 2)
            # blokada / limit = brak danych, bez skracania zapytania
            with mock.patch.object(vc, "get_prices", return_value=None) as gp:
                self.assertIsNone(vc.lookup("Nike", "Buty Nike Air Force 1 07 LV8"))
                self.assertEqual(gp.call_count, 1)
            vc.close()


class ClassifyOrderTest(unittest.TestCase):
    """Dane z Vinted rozstrzygaja tez przy znizkach 60-80%+ (zysk min. 50 zl)."""
    RULES = {"max_price_pln": {"apparel": 150, "footwear": 200}, "max_total_cost_pln": 250,
             "min_profit_pln": 50, "min_resale_multiplier": 1.5, "min_vinted_offers": 3,
             "price_error_discount_pct": 80, "mega_deal_discount_pct": 60}

    def _offer(self, price, orig):
        return Offer(store_id="s", store_name="S", title="adidas Sambae", brand="adidas",
                     url="https://x", price_pln=price, original_price_pln=orig,
                     shipping_pln=15, category="footwear")

    def test_mega_deal_rejected_when_vinted_shows_no_profit(self):
        o = self._offer(136, 400)  # -66%, koszt 151, mediana 163 -> zysk ujemny
        tier, *_ , note = F.classify(o, 163.0, 30, None, 0, "adidas Samba", self.RULES, "local")
        self.assertEqual(tier, "")
        self.assertIn("za maly zysk", note)

    def test_price_error_rejected_without_vinted_demand(self):
        o = self._offer(60, 400)  # -85%, ale 1 oferta na Vinted
        tier, *_ = F.classify(o, 300.0, 1, None, 0, "adidas Samba", self.RULES, "local")
        self.assertEqual(tier, "")

    def test_verified_when_vinted_confirms(self):
        o = self._offer(60, 400)
        tier, profit, mult, verified, _ = F.classify(o, 300.0, 20, None, 0, "", self.RULES, "local")
        self.assertEqual((tier, verified), ("VERIFIED", True))
        self.assertGreaterEqual(profit, 50)

    def test_cloud_without_vinted_keeps_price_error_and_mega_deal(self):
        self.assertEqual(F.classify(self._offer(60, 400), None, 0, None, 0, "adidas Samba",
                                    self.RULES, "cloud")[0], "PRICE_ERROR")
        self.assertEqual(F.classify(self._offer(136, 400), None, 0, None, 0, "adidas Samba",
                                    self.RULES, "cloud")[0], "MEGA_DEAL")

    def test_cloud_never_sends_market_tier(self):
        o = self._offer(100, 150)  # -33%, mediana z 4 sklepow 300 zl
        self.assertEqual(F.classify(o, None, 0, 300.0, 4, "", self.RULES, "cloud")[0], "")
        self.assertEqual(F.classify(o, None, 0, 300.0, 4, "", self.RULES, "local")[0], "MARKET")


class StoreCounterTest(unittest.TestCase):
    """Sklep, ktory nic nie dal, nie moze sie liczyc jako OK."""

    def test_counts_ok_empty_error_blocked(self):
        from scanner import pipeline
        from scanner.models import Offer
        stores = [
            {"id": "ok", "name": "OK", "url": "https://a", "connector": "html", "currency": "PLN"},
            {"id": "empty", "name": "E", "url": "https://b", "connector": "html", "currency": "PLN"},
            {"id": "err", "name": "R", "url": "https://c", "connector": "html", "currency": "PLN"},
            {"id": "blk", "name": "B", "url": "https://d", "connector": "html", "currency": "PLN"},
            {"id": "boom", "name": "X", "url": "https://e", "connector": "html", "currency": "PLN"},
        ]
        offer = Offer(store_id="ok", store_name="OK", title="Nike Air Max 90", brand="Nike",
                      url="https://a/1", price_pln=500.0, currency="PLN", raw_price=500.0)

        def fake_fetch_store(store, fx, max_pages=1):
            return {"ok": ([offer], None), "empty": ([], None), "err": ([], "HTTP 500 (strona 1)"),
                    "blk": ([], "403")}[store["id"]] if store["id"] != "boom" else 1 / 0

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(pipeline, "load_stores", lambda b, m: stores), \
                mock.patch.object(pipeline, "fetch_rates", lambda: {}), \
                mock.patch.object(pipeline.html_conn, "fetch_store", fake_fetch_store), \
                mock.patch.object(pipeline, "VintedChecker",
                                  **{"return_value.enrich.return_value": 0,
                                     "return_value.stats": {}}) as vc, \
                mock.patch.object(pipeline.time, "sleep"):
            res = pipeline.run(BASE, mode="cloud", dry_run=True,
                               out_dir=os.path.join(tmp, "data"), site_dir=os.path.join(tmp, "site"))
            vc.assert_not_called()  # Vinted TYLKO lokalnie
        s = res["summary"]
        self.assertEqual((s["stores_ok"], s["stores_empty"], s["stores_error"], s["stores_blocked"]),
                         (1, 1, 2, 1))
        by_id = {r["id"]: r["status"] for r in res["stores"]}
        self.assertEqual(by_id, {"ok": "ok", "empty": "empty", "err": "error",
                                 "blk": "blocked", "boom": "error"})


class LocalStoresTest(unittest.TestCase):
    def test_local_mode_includes_all_european_cloud_stores(self):
        from scanner.pipeline import load_stores
        cloud = load_stores(BASE, "cloud")
        local = load_stores(BASE, "local")
        cloud_ids = {s["id"] for s in cloud}
        self.assertTrue(cloud_ids.issubset({s["id"] for s in local}))
        self.assertEqual(len(local), len({s["id"] for s in local}))  # bez duplikatow
        allowed = {"PLN", "EUR", "DKK", "SEK", "NOK"}
        self.assertTrue(all(s["currency"] in allowed for s in local))


class SiteShopsTest(unittest.TestCase):
    def test_site_hides_disabled_non_european_shops(self):
        from scanner.sitegen import load_shops
        shops, n_cloud, n_local = load_shops()
        self.assertFalse(any(s["domain"].endswith(".co.uk") for s in shops))
        self.assertNotIn("undefeated.com", {s["domain"] for s in shops})
        self.assertEqual(n_cloud, 80)


if __name__ == "__main__":
    unittest.main()

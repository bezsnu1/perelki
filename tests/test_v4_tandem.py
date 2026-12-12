"""Testy v4 (Darmowy Tandem + Kokpit Resellera):
- Vinted tylko Nowe + prog szybkiej sprzedazy P25 + szukanie po kodzie SKU
- Wspolny cennik vinted_prices.json (PC -> Chmura 24/7 bez sieci)
- Plynnosc rozmiarow, ryzyko zwrotu, dociaganie podstron HTML
- Paczki 2 szt. UE (BUNDLE_2X), Prawie okazje (NEAR_MISS)
- Wykrywacz spadkow cen (FRESH DROP), wspolna deduplikacja PC+Chmura, Kokpit HTML.
"""
import json
import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner.connectors import html as html_conn
from scanner.core import filters as F
from scanner.core import matching as M
from scanner.core.vinted import (
    VintedChecker,
    extract_style_code,
    is_new_condition,
    median_of_listings,
)
from scanner.models import Deal, Offer, vinted_search_url
from scanner.notifiers import telegram as TG
from scanner import pipeline as P
from scanner import sitegen as S
from scanner.storage.db import Store


RULES = {
    "min_profit_pln": 50.0,
    "min_resale_multiplier": 1.5,
    "max_price_pln": {"apparel": 150.0, "footwear": 200.0},
    "max_total_cost_pln": 250.0,
    "mega_deal_discount_pct": 60.0,
    "price_error_discount_pct": 80.0,
    "min_vinted_offers": 3,
    "max_alerts_per_store_per_run": 5,
    "max_footwear_alert_share": 0.30,
    "dedup_days": 7,
    "bundle_min_shipping_pln": 25.0,
    "near_miss_min_profit_pln": 25.0,
    "near_miss_watchlist_max_price_pln": 360.0,
}


class VintedNewAndP25Test(unittest.TestCase):
    def test_new_condition_detection(self):
        self.assertTrue(is_new_condition("Nowy z metką"))
        self.assertTrue(is_new_condition("Nowy bez metki"))
        self.assertFalse(is_new_condition("Bardzo dobry"))
        self.assertFalse(is_new_condition("Dobry"))

    def test_only_new_and_p25_quantile(self):
        items = [
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Dobry", "size": "L", "price": 50.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Bardzo dobry", "size": "M", "price": 60.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Bardzo dobry", "size": "XL", "price": 65.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Nowy z metką", "size": "M", "price": 120.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Nowy z metką", "size": "L", "price": 150.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Nowy bez metki", "size": "XL", "price": 180.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Nowy z metką", "size": "S", "price": 220.0},
            {"title": "Bluza Nike Club Fleece", "brand": "Nike", "condition": "Nowy z metką", "size": "L", "price": 300.0},
        ]
        # Stare zachowanie (wszystkie + mediana) daje zaniżone 135 zl
        all_med, n_all = median_of_listings(items, "Nike Club Fleece", "sweat", only_new=False, quantile=0.5)
        self.assertEqual(n_all, 8)
        self.assertLess(all_med, 140.0)
        # Nowe v4 (tylko Nowe + P25) daje dokladnie 150.0 zl z 5 nowych ofert!
        new_p25, n_new = median_of_listings(items, "Nike Club Fleece", "sweat", only_new=True, quantile=0.25)
        self.assertEqual((new_p25, n_new), (150.0, 5))


    def test_eva_foam_never_matches_suede_boston(self):
        from scanner.core.vinted import comparable
        suede_item = {"title": "Birkenstock Boston Suede Taupe", "brand": "Birkenstock", "condition": "Nowy z metką", "size": "42", "price": 520.0}
        eva_item = {"title": "Birkenstock Boston EVA Black", "brand": "Birkenstock", "condition": "Nowy z metką", "size": "42", "price": 180.0}
        self.assertFalse(comparable(suede_item, "Birkenstock Boston EVA", "shoes", only_new=True))
        self.assertTrue(comparable(eva_item, "Birkenstock Boston EVA", "shoes", only_new=True))
        self.assertFalse(comparable(eva_item, "Birkenstock Boston", "shoes", only_new=True))

    def test_vinted_search_url_filters_new(self):
        u = vinted_search_url("Nike Club Fleece")
        self.assertIn("status_ids[]=6", u)
        self.assertIn("status_ids[]=1", u)

    def test_extract_style_code(self):
        self.assertEqual(extract_style_code("CW2288-111"), "CW2288-111")
        self.assertEqual(extract_style_code("", "adidas Superstar EG4957"), "EG4957")
        self.assertEqual(extract_style_code("", "", "https://shop.eu/puma-speedcat-403475-02"), "403475-02")
        self.assertEqual(extract_style_code("", "", "https://picksport.de/tnf-nf0a7zin-black"), "NF0A7ZIN")
        self.assertEqual(extract_style_code("XYZ-123-INTERNAL"), "")
        self.assertEqual(extract_style_code("2000220056"), "")

    def test_shared_price_book_local_to_cloud(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb_path = os.path.join(tmp, "vinted_prices.json")
            # 1. Lokalny skan zapisuje wynik do cennika
            loc = VintedChecker(os.path.join(tmp, "loc.db"), mode="local", max_queries=5,
                                price_book_path=pb_path, persist_price_book=True)
            loc._store("adidas Handball Spezial [shoes]", 340.0, 12)
            loc.close()
            self.assertTrue(os.path.exists(pb_path))

            # 2. Chmura (max_queries=0 = ZERO sieci!) czyta cennik i wycenia oferte
            cld = VintedChecker(os.path.join(tmp, "cld.db"), mode="cloud", max_queries=0,
                                price_book_path=pb_path, persist_price_book=False)
            try:
                o = Offer("s1", "Sklep", "adidas Originals Handball Spezial", "adidas",
                          "https://example.com/1", 160.0, 450.0, shipping_pln=15.0, category="footwear")
                d = Deal(offer=o, watchlist_match="adidas Handball Spezial")
                enriched = cld.enrich([d])
                self.assertEqual(enriched, 1)
                self.assertEqual(d.vinted_median_pln, 340.0)
                self.assertEqual(d.vinted_offers, 12)
                self.assertEqual(d.vinted_source, "price_book")
                self.assertEqual(cld.stats["queries"], 0)
            finally:
                cld.close()



    def test_mega_deal_in_budget_checked_before_expensive_watchlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            vc = VintedChecker(os.path.join(tmp, "q.db"), mode="local", max_queries=5)
            seen = []
            vc.get_prices = lambda q, kind="": seen.append(q) or (260.0, 8)
            try:
                expensive_wl = Deal(
                    offer=Offer("s1", "EU", "Air Jordan 1 Retro High OG", "Jordan",
                                "https://x/1", 338.0, 846.0, shipping_pln=67.0, category="footwear"),
                    watchlist_match="Nike Air Jordan 1",
                )
                main_mega = Deal(
                    offer=Offer("s2", "DE", "Salomon RX Marie-Jeanne", "Salomon",
                                "https://x/2", 193.0, 578.0, shipping_pln=22.0, category="footwear"),
                    watchlist_match="", market_stores=3, market_median_pln=325.0,
                )
                vc.enrich([expensive_wl, main_mega])
                self.assertTrue(seen[0].startswith("Salomon RX Marie-Jeanne"))
            finally:
                vc.close()


class SizeLiquidityAndHtmlEnrichTest(unittest.TestCase):
    def test_size_liquidity(self):
        self.assertEqual(M.size_liquidity(["41", "42", "43"], "footwear"), "good")
        self.assertEqual(M.size_liquidity(["42"], "footwear"), "single")
        self.assertEqual(M.size_liquidity(["35.5", "36"], "footwear"), "extreme")
        self.assertEqual(M.size_liquidity(["S", "M", "L"], "apparel"), "good")
        self.assertEqual(M.size_liquidity(["XXS", "3XL"], "apparel"), "extreme")
        self.assertEqual(M.size_liquidity([], "footwear"), "unknown")
        self.assertEqual(M.size_liquidity(["38 2/3 / Icy Pink", "40 / Icy Pink"], "footwear"), "good")
        self.assertEqual(M.size_liquidity(["7", "8", "9"], "footwear"), "good")

    def test_return_risk(self):
        self.assertEqual(M.return_risk_for_store("8a.pl", "https://8a.pl/x", "PLN"), "niskie (PL)")
        self.assertEqual(M.return_risk_for_store("Asphaltgold (DE/UE)", "https://asphaltgold.com/x", "EUR"), "srednie (DE/CZ)")
        self.assertEqual(M.return_risk_for_store("Foot District (ES/UE)", "https://footdistrict.com/x", "EUR"), "wysokie (UE)")

    def test_parse_product_page_details(self):
        html = """
        <html><body>
        <script type="application/ld+json">{"@type":"Product","sku":"IH1519"}</script>
        <select name="qty"><option>1</option><option>2</option><option>3</option></select>
        <select name="size">
          <option>Wybierz rozmiar</option>
          <option disabled>S (Niedostępne)</option>
          <option>M (Niedostępne)</option>
          <option>L</option>
          <option>XL</option>
        </select>
        <p>Najniższa cena z 30 dni przed obniżką: 299,00 zł</p>
        </body></html>
        """
        sizes, sku, omni = html_conn.parse_product_page_details(html, "Bluza adidas", "https://shop.pl/p")
        self.assertEqual(sizes, ["L", "XL"])
        self.assertEqual(sku, "IH1519")
        self.assertEqual(omni, 299.0)


class BundlesNearMissDropsAndDedupTest(unittest.TestCase):
    def test_bundle_2x_unlocks_eu_deal(self):
        # 191 + 67 = 258 zl (>250 zl limit dla 1 szt.), ale przy 2 szt. = 191 + 33.5 = 224.5 zl!
        o = Offer("fd", "Foot District (ES/UE)", "Nike Air Force 1 LX", "Nike",
                  "https://footdistrict.com/af1", 191.0, 637.0, currency="EUR",
                  shipping_pln=67.0, category="footwear", sizes=["41", "42", "43"])
        self.assertFalse(F.passes_price_caps(o, RULES))
        bp, bm, bver, bnote = F.classify_bundle_2x(o, 380.0, 10, None, 0, "Nike Air Force 1", RULES)
        self.assertTrue(bver)
        self.assertGreater(bp, 100.0)
        self.assertGreater(bm, 1.6)
        self.assertIn("paczka 2 szt.", bnote)

    def test_near_miss_catches_code_and_watchlist_candidates(self):
        o = Offer("pl1", "Sklep PL", "Nike Club Hoodie", "Nike",
                  "https://sklep.pl/1", 120.0, 260.0, shipping_pln=15.0, category="apparel")
        # Zysk przy 195 zl * 0.9 - 135 = 40.5 zl (ponizej 50 zl, ale z kodem -10% wejdzie!)
        np, nm, nver, nnote = F.classify_near_miss(o, 195.0, 8, None, 0, "Nike Sportswear Club Hoodie", RULES)
        self.assertTrue(nver)
        self.assertAlmostEqual(np, 40.5)
        self.assertIn("blisko progu", nnote)

    def test_fresh_drop_and_shared_sent_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = os.path.join(tmp, "sent_alerts.json")
            db_pc = Store(os.path.join(tmp, "pc.db"))
            db_cloud = Store(os.path.join(tmp, "cloud.db"))
            try:
                fresh1, prev1 = db_pc.record_price("s1", "Nike AF1", 290.0)
                self.assertEqual((fresh1, prev1), (False, None))
                fresh2, prev2 = db_pc.record_price("s1", "Nike AF1", 199.0)
                self.assertEqual((fresh2, prev2), (True, 290.0))

                k = Store.key("s1", "Nike AF1", 199.0)
                db_pc.mark_sent(k)
                db_pc.save_shared_sent(shared, 7)

                imported = db_cloud.load_shared_sent(shared, 7)
                self.assertEqual(imported, 1)
                self.assertTrue(db_cloud.already_sent(k, 7))
            finally:
                db_pc.close()
                db_cloud.close()

    def test_extreme_sizes_skipped_for_telegram_except_price_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Store(os.path.join(tmp, "t.db"))
            try:
                o1 = Offer("s1", "Sklep", "Buty A", "Nike", "https://x/1", 150.0, 400.0, category="footwear")
                o2 = Offer("s2", "Sklep", "Buty Blad", "Nike", "https://x/2", 80.0, 500.0, category="footwear")
                d1 = Deal(offer=o1, tier="VERIFIED", size_status="extreme")
                d2 = Deal(offer=o2, tier="PRICE_ERROR", size_status="extreme")
                out = P._select_alerts([d1, d2], db, RULES)
                self.assertEqual([d.offer.title for d in out], ["Buty Blad"])
            finally:
                db.close()


class CockpitAndTelegramTest(unittest.TestCase):
    def test_cockpit_renders_calculator_tabs_and_badges(self):
        d = {
            "tier": "VERIFIED", "verified": True, "store": "8a.pl", "store_id": "8a",
            "title": "Kurtka TNF", "brand": "The North Face", "category": "apparel",
            "url": "https://8a.pl/k", "price_pln": 140.0, "original_price_pln": 420.0,
            "discount_pct": 66.7, "shipping_pln": 12.0, "total_cost_pln": 152.0,
            "vinted_median_pln": 290.0, "vinted_offers": 8, "vinted_source": "live_sku",
            "profit_pln": 109.0, "multiplier": 1.91, "sizes": ["M", "L"],
            "size_status": "good", "return_risk": "niskie (PL)",
            "fresh_drop": True, "prev_price_pln": 220.0, "sku": "NF0A7ZIN",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = S.render([d], tmp, "2026-12-11T18:00:00+00:00",
                            bundles=[d], near_miss=[d],
                            price_book={"count": 42, "updated_at": "2026-12-11T17:55:00Z"})
            with open(path, encoding="utf-8") as fh:
                html_out = fh.read()
            self.assertTrue(os.path.exists(os.path.join(tmp, "cockpit.json")))
        self.assertIn("calc-qty", html_out)
        self.assertIn("calc-code", html_out)
        self.assertIn("perelki_flips_v1", html_out)
        self.assertIn("FRESH DROP (z 220 zł)", html_out)
        self.assertIn("Rozmiary OK (2+)", html_out)
        self.assertIn("Zwrot: niskie (PL)", html_out)
        self.assertIn("cennik Vinted 24/7: 42 modeli", html_out)
        msg = TG.format_deal(d)
        self.assertIn("FRESH DROP", msg)
        self.assertIn("Ryzyko zwrotu: niskie (PL)", msg)


if __name__ == "__main__":
    unittest.main()

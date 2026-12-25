"""Rozbudowane testy Resell Profit & Liquidity Engine, SKU Price Cache, Fast Alerts i UI.

Testuje realistyczne scenariusze ofert:
- prawdziwe perełki (Nike Dunk Low Panda, adidas Samba OG damskie, Nike Tech Fleece, AJ1 High OG)
- pułapki GS / TD / PS / Youth / Jr (jawne i ukryte za kodem SKU lub rozmiarami)
- pułapki fake / podejrzanie niska cena na OLX vs legalna głęboka przecena w autoryzowanym sklepie
- pułapki stanu (używane, B-grade/defekt, brak pudełka, brak metki vs DS)
- błędne dopasowania Google Lens (Court Vision jako AF1, Jordan 1 Mid jako High OG,
  Grand Court jako Samba, Club Fleece jako Tech Fleece, inna kolorystyka tego samego modelu)
- skrajne rozmiary BRICK (EU 48, męskie XS) vs HOT (męskie EU 42–45, damskie EU 37.5–40)
- trwały cache historycznych cen per SKU (uczenie rynku, TTL, fallback stylu, integracja z combine)
- szybkie alerty perełek (progi zysku netto + ROI + pewność + HOT, deduplikacja, re-trigger po spadku ceny)
- prezentacja wyników i filtry resell w board7.html / page7.py.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from scanner import engine7, match7, page7, radar7, resell_alerts, resell_engine, sku_cache

NOW = int(time.time())


def make_deal(**kw) -> dict:
    base = {
        "id": "deal_1",
        "store_id": "sizeer_wyp",
        "brand": "Nike",
        "title": "Nike Dunk Low Retro White Black Panda (DD1391-100)",
        "sku": "DD1391100",
        "url": "https://sklep.sizeer.com/nike-dunk-low-retro-dd1391-100",
        "domain": "sklep.sizeer.com",
        "price": 219.0,
        "original": 499.0,
        "discount": 56.1,
        "fee": 0.0,
        "basket_fee": 0.0,
        "basket_cost": 219.0,
        "cost": 219.0,
        "currency": "PLN",
        "shoe": True,
        "garment": "shoe",
        "gender": "m",
        "sizes": ["42.5", "43", "44"],
        "source_type": "store",
        "proof": "code",
        "exact_n": 2,
        "seen_n": 0,
        "lens_confidence": "high",
        "lens_anchor": 489,
        "lens_med": 499,
        "lens_resale": 391,
        "lens_resale_max": 391,
        "lens_profit": 132.9,
        "lens_profit_max": 132.9,
        "tier": "verified",
        "buy_grade": "A",
        "est_grade": "A",
        "liquidity": 86,
        "score": 90,
        "radar": True,
        "goal": 80,
        "target_ok": True,
        "shipping_unknown": False,
        "hype_line": "Nike Hype Sneakers",
        "stamp": NOW,
        "shops": [
            {"store": "jdsports.pl", "price": 489, "url": "https://jdsports.pl/nike-dunk-dd1391-100", "kind": "exact", "match": "exact", "live": True, "in_stock": True, "at": NOW},
            {"store": "eobuwie.com.pl", "price": 499, "url": "https://eobuwie.com.pl/nike-dunk-dd1391-100", "kind": "exact", "match": "exact", "live": True, "in_stock": True, "at": NOW},
        ],
    }
    base.update(kw)
    return base


class ProfitCalculatorTest(unittest.TestCase):
    def test_platform_fees_shipping_fx_and_return_risk(self):
        # Nike Dunk Low kupione za 229 zł w polskim sklepie, szacowany resell 420 zł.
        vinted = resell_engine.calculate_profit(229.0, 420.0, is_shoe=True, domain="sklep.sizeer.com", platform="vinted")
        allegro_lok = resell_engine.calculate_profit(229.0, 420.0, is_shoe=True, domain="sklep.sizeer.com", platform="allegro_lokalnie")
        allegro = resell_engine.calculate_profit(229.0, 420.0, is_shoe=True, domain="sklep.sizeer.com", platform="allegro")
        stockx = resell_engine.calculate_profit(229.0, 420.0, is_shoe=True, domain="sklep.sizeer.com", platform="stockx")

        # Vinted ma najniższe koszty sprzedaży -> najwyższy zysk netto i ROI %.
        self.assertGreater(vinted["net_profit_pln"], allegro_lok["net_profit_pln"])
        self.assertGreater(allegro_lok["net_profit_pln"], allegro["net_profit_pln"])
        self.assertGreater(allegro["net_profit_pln"], stockx["net_profit_pln"])
        self.assertEqual(vinted["platform_fee_pln"], 0.0)
        self.assertGreater(vinted["negotiation_buffer_pln"], 0.0)
        self.assertEqual(vinted["packaging_pln"], 8.0)
        self.assertGreater(vinted["return_risk_pln"], 0.0)
        self.assertAlmostEqual(vinted["roi_pct"], round(100.0 * vinted["net_profit_pln"] / vinted["total_buy_cost_pln"], 1))

        # Allegro Lokalnie ma twardy limit prowizji 50 zł (przy 1000 zł 7.9% = 79 -> cap 50 + 3 zł = 53 zł).
        high_ticket = resell_engine.calculate_profit(450.0, 1000.0, is_shoe=True, domain="nike.com", platform="allegro_lokalnie")
        self.assertEqual(high_ticket["platform_fee_pln"], 53.0)

        # StockX wymaga DS + pudełko; bez pudełka albo używane -> platform_eligible = False.
        self.assertTrue(stockx["platform_eligible"])
        no_box_sx = resell_engine.calculate_profit(229.0, 420.0, is_shoe=True, platform="stockx", condition_grade="NO_BOX")
        self.assertFalse(no_box_sx["platform_eligible"])

    def test_return_risk_buffer_scales_with_store_origin_and_fx(self):
        pl = resell_engine.calculate_profit(200.0, 350.0, domain="sklep.sizeer.com", currency="PLN")
        de = resell_engine.calculate_profit(200.0, 350.0, domain="sportspar.de", currency="EUR")
        fr = resell_engine.calculate_profit(200.0, 350.0, domain="slamjam.it", currency="EUR")
        local = resell_engine.calculate_profit(200.0, 350.0, domain="olx.pl", source_type="local", currency="PLN")

        self.assertLess(pl["return_risk_pln"], de["return_risk_pln"])
        self.assertLess(de["return_risk_pln"], fr["return_risk_pln"])
        self.assertLess(fr["return_risk_pln"], local["return_risk_pln"])
        self.assertEqual(pl["fx_spread_pln"], 0.0)
        self.assertEqual(de["fx_spread_pln"], 3.0)  # 1.5% od 200 zł

    def test_condition_discounts_resale_value(self):
        ds = resell_engine.calculate_profit(150.0, 400.0, is_shoe=True, condition_grade="DS")
        no_box = resell_engine.calculate_profit(150.0, 400.0, is_shoe=True, condition_grade="NO_BOX")
        b_grade = resell_engine.calculate_profit(150.0, 400.0, is_shoe=True, condition_grade="B_GRADE")
        used = resell_engine.calculate_profit(150.0, 400.0, is_shoe=True, condition_grade="USED")

        self.assertGreater(ds["net_profit_pln"], no_box["net_profit_pln"])
        self.assertGreater(no_box["net_profit_pln"], b_grade["net_profit_pln"])
        self.assertGreater(b_grade["net_profit_pln"], used["net_profit_pln"])


class SizeCurveTest(unittest.TestCase):
    def test_mens_footwear_hot_mid_brick_curve(self):
        hot = resell_engine.score_size_curve(["42", "43", "44.5"], is_shoe=True, gender="m")
        mid = resell_engine.score_size_curve(["41", "46"], is_shoe=True, gender="m")
        brick_big = resell_engine.score_size_curve(["47.5", "48", "49"], is_shoe=True, gender="m")
        brick_small = resell_engine.score_size_curve(["38.5", "39"], is_shoe=True, gender="m")

        self.assertEqual(hot["size_tier"], "HOT")
        self.assertGreaterEqual(hot["size_score"], 90)
        self.assertEqual(mid["size_tier"], "MID")
        self.assertEqual(brick_big["size_tier"], "BRICK")
        self.assertEqual(brick_small["size_tier"], "BRICK")
        self.assertLessEqual(brick_big["size_score"], 20)

    def test_womens_footwear_hot_curve_is_37_5_to_40(self):
        hot_w = resell_engine.score_size_curve(["37.5", "38", "38 2/3", "39 1/3", "40"], is_shoe=True, gender="w")
        mid_w = resell_engine.score_size_curve(["36.5", "41"], is_shoe=True, gender="w")
        brick_w = resell_engine.score_size_curve(["35.5", "43"], is_shoe=True, gender="w")

        self.assertEqual(hot_w["size_tier"], "HOT")
        self.assertEqual(len(hot_w["hot_sizes"]), 5)
        self.assertEqual(mid_w["size_tier"], "MID")
        self.assertEqual(brick_w["size_tier"], "BRICK")

    def test_uk_us_and_adidas_fraction_normalization(self):
        # MandM podaje gołe rozmiary UK (8.5 UK męskie = EU 43 = HOT!).
        mandm = resell_engine.score_size_curve(["8.5", "9"], is_shoe=True, gender="m", domain="mandm.com")
        self.assertEqual(mandm["size_tier"], "HOT")
        self.assertIn("EU 43", mandm["hot_sizes"])

        # US 7.5 damskie = EU 38.5 = HOT!
        us_w = resell_engine.score_size_curve(["US 7.5", "US 8"], is_shoe=True, gender="w")
        self.assertEqual(us_w["size_tier"], "HOT")

        # adidas 42 2/3 i 43 1/3 = HOT męskie!
        adi = resell_engine.score_size_curve(["42 2/3", "43 1/3"], is_shoe=True, gender="m")
        self.assertEqual(adi["size_tier"], "HOT")

    def test_apparel_hot_mid_brick_by_gender(self):
        men_hot = resell_engine.score_size_curve(["M", "L", "XL"], is_shoe=False, gender="m")
        men_brick = resell_engine.score_size_curve(["XS", "3XL"], is_shoe=False, gender="m")
        women_hot = resell_engine.score_size_curve(["S", "M"], is_shoe=False, gender="w")
        women_brick = resell_engine.score_size_curve(["XXS", "XXL"], is_shoe=False, gender="w")

        self.assertEqual(men_hot["size_tier"], "HOT")
        self.assertEqual(men_brick["size_tier"], "BRICK")
        self.assertEqual(women_hot["size_tier"], "HOT")
        self.assertEqual(women_brick["size_tier"], "BRICK")


class AntiTrapTest(unittest.TestCase):
    def test_gs_td_ps_youth_jr_and_hidden_gs_sku_traps(self):
        cases = [
            make_deal(title="Nike Dunk Low (GS) White Black", sizes=["36.5", "38"]),
            make_deal(title="Air Jordan 1 Mid TD Toddler", sizes=["22", "25"]),
            make_deal(title="Air Jordan 4 Retro PS Pre-School", sizes=["31", "33"]),
            make_deal(title="Nike Tech Fleece Youth Hoodie", shoe=False, garment="hoodie", sizes=["152"]),
            make_deal(title="adidas Samba Jr", sizes=["36", "37"]),
            # Ukryty GS: dorosły tytuł, ale kod CW1590-100 to Dunk Low GS!
            make_deal(title="Nike Dunk Low Retro White Black", sku="CW1590100", sizes=["38", "38.5", "39"]),
            # Rozmiary z sufiksem Y (Grade School)
            make_deal(title="Air Jordan 1 Retro High", sku="555088101", sizes=["5Y", "5.5Y", "6Y"]),
        ]
        for d in cases:
            with self.subTest(title=d["title"], sku=d["sku"]):
                res = resell_engine.evaluate_offer(d)
                self.assertIn("KIDS_GS_TRAP", res["trap_codes"])
                self.assertTrue(res["is_risky"])
                self.assertEqual(res["risk_level"], "critical")
                self.assertLessEqual(res["resell_score"], 22)

    def test_fake_price_too_low_on_olx_vs_legit_retail_clearance(self):
        # OLX: podejrzanie tanie "nowe" Dunk Low Panda za 99 zł (rynek ~489 zł) -> FAKE_PRICE_TOO_LOW!
        olx_fake = make_deal(
            title="Nike Dunk Low Panda nowe z metką",
            sku="",
            domain="olx.pl",
            url="https://www.olx.pl/d/oferta/nike-dunk-low-panda",
            source_type="local",
            price=99.0,
            basket_cost=110.0,
            fee=11.0,
            proof="lens",
            lens_anchor=460,
            lens_resale=380,
        )
        res_fake = resell_engine.evaluate_offer(olx_fake)
        self.assertIn("FAKE_PRICE_TOO_LOW", res_fake["trap_codes"])
        self.assertTrue(res_fake["is_risky"])
        self.assertLessEqual(res_fake["resell_score"], 22)

        # Jawna replika / batch w opisie -> FAKE_KEYWORD.
        rep = make_deal(title="Jordan 4 Black Cat 1:1 GX Batch nowe", source_type="local", domain="olx.pl", price=280.0)
        res_rep = resell_engine.evaluate_offer(rep)
        self.assertIn("FAKE_KEYWORD", res_rep["trap_codes"])
        self.assertLessEqual(res_rep["resell_score"], 22)

        # Legalny, autoryzowany sklep (Sizeer) z głęboką wyprzedażą -72% NIE może dostać fałszywego alarmu FAKE!
        legit_steal = make_deal(price=139.0, basket_cost=139.0, domain="sklep.sizeer.com", source_type="store")
        res_legit = resell_engine.evaluate_offer(legit_steal)
        self.assertNotIn("FAKE_PRICE_TOO_LOW", res_legit["trap_codes"])
        self.assertNotIn("FAKE_KEYWORD", res_legit["trap_codes"])
        self.assertFalse(res_legit["is_risky"])
        self.assertGreaterEqual(res_legit["resell_score"], 85)

    def test_condition_traps_used_bgrade_nobox_vs_ds(self):
        used = resell_engine.evaluate_offer(make_deal(title="Nike Dunk Low Retro DD1391-100 raz założone stan bdb"))
        self.assertEqual(used["condition_grade"], "USED")
        self.assertIn("USED_ITEM", used["trap_codes"])
        self.assertTrue(used["is_risky"])
        self.assertLessEqual(used["resell_score"], 22)

        bgrade = resell_engine.evaluate_offer(make_deal(title="Nike Air Force 1 '07 B-grade z wadą fabryczną"))
        self.assertEqual(bgrade["condition_grade"], "B_GRADE")
        self.assertIn("B_GRADE_DEFECT", bgrade["trap_codes"])
        self.assertTrue(bgrade["is_risky"])
        self.assertLessEqual(bgrade["resell_score"], 45)

        nobox = resell_engine.evaluate_offer(make_deal(title="Nike Dunk Low Retro bez pudełka no box"))
        self.assertEqual(nobox["condition_grade"], "NO_BOX")
        self.assertIn("NO_BOX", nobox["trap_codes"])
        self.assertFalse(nobox["platform_profits"]["stockx"]["eligible"])

        ds = resell_engine.evaluate_offer(make_deal())
        self.assertEqual(ds["condition_grade"], "DS")
        self.assertEqual(ds["traps"], [])

    def test_google_lens_wrong_match_court_vision_as_af1(self):
        # Klasyczna pułapka Lens: budżetowe Nike Court Vision Low za 159 zł dopasowane jako Air Force 1 '07 (499 zł)!
        court_vision = make_deal(
            title="Nike Court Vision Low Next Nature White",
            sku="DH2987100",
            price=159.0,
            original=329.0,
            basket_cost=159.0,
            proof="lens",
            exact_n=0,
            shops=[{"store": "sizeer.pl", "price": 499, "url": "https://sizeer.pl/nike-air-force-1-07", "kind": "similar", "live": True, "name": "Nike Air Force 1 '07 White", "at": NOW}],
            lens_live={
                "source": "lens",
                "matched_title": "Nike Air Force 1 '07 White CW2288-111",
                "low": 469, "p25": 489, "median": 519, "count": 10, "trusted_count": 5,
                "confidence": "high", "stamp": NOW,
                "live_stores": [
                    {"store": "sizeer.pl", "price": 499, "url": "https://sizeer.pl/nike-air-force-1-07", "name": "Nike Air Force 1 '07 White", "match": "similar"},
                    {"store": "zalando.pl", "price": 329, "url": "https://zalando.pl/nike-court-vision-low", "name": "Nike Court Vision Low", "match": "similar"},
                ],
            },
        )
        res = resell_engine.evaluate_offer(court_vision)
        self.assertIn("LENS_LOOKALIKE_MODEL", res["trap_codes"])
        self.assertTrue(res["is_risky"])
        self.assertLessEqual(res["resell_score"], 22)
        self.assertLess(res["confidence_score"], 35)

    def test_google_lens_wrong_match_jordan_mid_as_high_retro_og(self):
        # Pułapka Lens: Air Jordan 1 Mid dopasowany jako Air Jordan 1 Retro High OG!
        j1_mid = make_deal(
            brand="Jordan",
            title="Air Jordan 1 Mid Chicago Black Toe",
            sku="554724069",
            price=329.0,
            original=599.0,
            basket_cost=329.0,
            proof="lens",
            exact_n=0,
            shops=[],
            lens_resale=680,
            lens_anchor=850,
            lens_live={
                "source": "lens",
                "low": 820, "p25": 850, "median": 940, "count": 8, "trusted_count": 4,
                "confidence": "high", "stamp": NOW,
                "live_stores": [
                    {"store": "prm.com", "price": 899, "url": "https://prm.com/air-jordan-1-retro-high-og-chicago", "name": "Air Jordan 1 Retro High OG Chicago", "match": "similar"},
                ],
            },
        )
        res = resell_engine.evaluate_offer(j1_mid)
        self.assertIn("LENS_CUT_MISMATCH", res["trap_codes"])
        self.assertTrue(res["is_risky"])
        self.assertLessEqual(res["resell_score"], 22)

    def test_google_lens_wrong_match_adidas_grand_court_as_samba_and_colorway_mismatch(self):
        # 1. adidas Grand Court dopasowany jako Samba OG
        grand_court = make_deal(
            brand="adidas",
            title="adidas Grand Court 2.0 White Black",
            sku="GW9195",
            price=139.0,
            original=319.0,
            basket_cost=139.0,
            proof="lens",
            exact_n=0,
            shops=[],
            lens_resale=360,
            lens_anchor=450,
            lens_live={
                "source": "lens", "low": 440, "p25": 450, "median": 489, "count": 9, "trusted_count": 4, "confidence": "high", "stamp": NOW,
                "live_stores": [{"store": "sizeer.pl", "price": 479, "url": "https://sizeer.pl/adidas-samba-og", "name": "adidas Samba OG White Black", "match": "similar"}],
            },
        )
        res_gc = resell_engine.evaluate_offer(grand_court)
        self.assertIn("LENS_LOOKALIKE_MODEL", res_gc["trap_codes"])
        self.assertLessEqual(res_gc["resell_score"], 22)

        # 2. Inna kolorystyka tego samego modelu (kod Nike DD1391-600 vs DD1391-100 Panda w Lens!)
        wrong_cw = make_deal(
            title="Nike Dunk Low Retro Pink Neon (DD1391-600)",
            sku="DD1391600",
            price=249.0,
            basket_cost=249.0,
            proof="lens",
            exact_n=0,
            shops=[],
            lens_resale=420,
            lens_anchor=520,
            lens_live={
                "source": "lens", "sku": "DD1391100", "sku_votes": 4,
                "low": 499, "p25": 520, "median": 550, "count": 10, "trusted_count": 5, "confidence": "high", "stamp": NOW,
                "live_stores": [{"store": "jdsports.pl", "price": 520, "url": "https://jdsports.pl/nike-dunk-low-black-white", "name": "Nike Dunk Low Retro Black White", "match": "similar"}],
            },
        )
        res_cw = resell_engine.evaluate_offer(wrong_cw)
        self.assertIn("LENS_COLORWAY_MISMATCH", res_cw["trap_codes"])
        self.assertTrue(res_cw["is_risky"])
        self.assertLessEqual(res_cw["resell_score"], 45)


class CompositeResellScoreTest(unittest.TestCase):
    def test_true_gems_outrank_brick_sizes_guesses_and_traps(self):
        gem_dunk = resell_engine.evaluate_offer(make_deal())
        gem_samba_w = resell_engine.evaluate_offer(make_deal(
            brand="adidas",
            title="adidas Samba OG Cloud White Core Black (B75806)",
            sku="B75806",
            gender="w",
            sizes=["38", "38 2/3", "39 1/3", "40"],
            price=199.0,
            basket_cost=199.0,
            original=499.0,
            lens_anchor=479,
            lens_resale=383,
            hype_line="adidas Classics Sneakers",
        ))
        gem_tech_fleece = resell_engine.evaluate_offer(make_deal(
            brand="Nike",
            title="Nike Sportswear Tech Fleece Full-Zip Hoodie Black (FB7921-010)",
            sku="FB7921010",
            shoe=False,
            garment="hoodie",
            gender="m",
            sizes=["M", "L", "XL"],
            price=139.0,
            basket_cost=144.0,
            fee=20.0,
            basket_fee=5.0,
            original=499.0,
            lens_anchor=429,
            lens_resale=343,
            hype_line="Nike Tech Fleece",
        ))
        brick_dunk = resell_engine.evaluate_offer(make_deal(sizes=["48", "49"]))
        guess_only = resell_engine.evaluate_offer(make_deal(proof="", exact_n=0, lens_resale=None, lens_anchor=0, tier="guess", band=[250, 340, 420]))
        gs_trap = resell_engine.evaluate_offer(make_deal(title="Nike Dunk Low (GS) White Black", sku="CW1590100", sizes=["37.5", "38"]))

        for gem in (gem_dunk, gem_samba_w, gem_tech_fleece):
            self.assertGreaterEqual(gem["resell_score"], 78)
            self.assertEqual(gem["size_tier"], "HOT")
            self.assertEqual(gem["risk_level"], "low")
            self.assertIn("Kup za ", gem["resell_label"])
            self.assertIn("Szac. resell ", gem["resell_label"])
            self.assertIn("Zysk netto +", gem["resell_label"])
            self.assertIn("Rozmiar HOT", gem["resell_label"])
            self.assertIn("Pewność: Wysoka", gem["resell_label"])

        # Skrajny rozmiar BRICK nigdy nie udaje super-perełki i zawsze jest daleko poniżej HOT!
        self.assertEqual(brick_dunk["size_tier"], "BRICK")
        self.assertLessEqual(brick_dunk["resell_score"], 42)
        self.assertGreater(gem_dunk["resell_score"], brick_dunk["resell_score"] + 35)

        # Niesprawdzony guess nigdy nie wyprzedza potwierdzonej perełki.
        self.assertLessEqual(guess_only["resell_score"], 58)
        self.assertGreater(gem_dunk["resell_score"], guess_only["resell_score"] + 20)

        # Pułapka GS ląduje na samym dnie.
        self.assertLessEqual(gs_trap["resell_score"], 22)

    def test_radar7_blocks_french_backpack_and_referee_shirt(self):
        self.assertTrue(radar7.unwanted(radar7.M.norm("Sac à dos Nike Heritage Air Max - 25 L, Noir")))
        self.assertTrue(radar7.unwanted(radar7.M.norm("ADIDAS KOSZULKA SĘDZIOWSKA 24 Z DŁUGIM RĘKAWEM CZARNA")))
        self.assertTrue(bool(match7.KIDS_RE.search(radar7.M.norm("Nike Dunk Low (GS) White Black"))))
        self.assertTrue(bool(match7.USED_RE.search(radar7.M.norm("Nike Air Force 1 B-grade bez pudełka"))))


class SkuPriceCacheTest(unittest.TestCase):
    def test_cache_persists_deduplicates_tracks_trend_and_falls_back_by_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sku_price_cache.json"
            cache = sku_cache.SkuPriceCache(p)
            # Starsze obserwacje (~10 dni temu) i nowsze (dzisiaj) dla Nike DD1391-100
            cache.record_observation("Nike", "DD1391-100", 460.0, source="exact_store", store="sizeer.com", ts=NOW - 10 * 86400)
            cache.record_observation("Nike", "DD1391-100", 470.0, source="exact_store", store="jdsports.pl", ts=NOW - 8 * 86400)
            cache.record_observation("Nike", "DD1391-100", 510.0, source="exact_store", store="50style.pl", ts=NOW - 2 * 86400)
            cache.record_observation("Nike", "DD1391-100", 430.0, source="vinted_new", store="vinted.pl", kind="resale_pl", ts=NOW - 3600)
            # Duplikat z tego samego sklepu w oknie 12h aktualizuje cenę, nie nabija licznika!
            cache.record_observation("Nike", "DD1391-100", 435.0, source="vinted_new", store="vinted.pl", kind="resale_pl", ts=NOW)
            cache.save(now=NOW)

            reloaded = sku_cache.SkuPriceCache(p)
            hit = reloaded.lookup("Nike", "DD1391100", now=NOW)
            self.assertIsNotNone(hit)
            self.assertEqual(hit["match_type"], "exact_sku")
            self.assertEqual(hit["obs_count"], 4)
            self.assertEqual(hit["confidence"], "high")
            self.assertGreater(hit["est_resale_pln"], 340.0)
            self.assertEqual(hit["resale_p25"], 435.0)

            # Inna kolorystyka tej samej sylwetki (DD1391-600) dostaje ostrożny style_fallback (confidence='low').
            fb = reloaded.lookup("Nike", "DD1391-600", now=NOW)
            self.assertIsNotNone(fb)
            self.assertEqual(fb["match_type"], "style_fallback")
            self.assertEqual(fb["confidence"], "low")
            self.assertLess(fb["est_resale_pln"], hit["est_resale_pln"])

            # TTL 45 dni: po 60 dniach obserwacje wygasają.
            self.assertIsNone(reloaded.lookup("Nike", "DD1391100", now=NOW + 60 * 86400))

    def test_combine_uses_sku_cache_when_lens_expired_and_rejects_bad_ingestion(self):
        cache = sku_cache.SkuPriceCache()
        cache.record_observation("Nike", "FB7921-010", 429.0, source="exact_store", store="sizeer.com", ts=NOW - 5 * 86400)
        cache.record_observation("Nike", "FB7921-010", 449.0, source="exact_store", store="jdsports.pl", ts=NOW - 4 * 86400)
        cache.record_observation("Nike", "FB7921-010", 335.0, source="vinted_new", store="vinted.pl", kind="resale_pl", ts=NOW - 3600)

        # Oferta z nowym ID (brak w lens_live), ale znany kod FB7921-010 -> silnik od razu korzysta z SKU cache!
        feed = {
            "format": 7, "node": "laptop", "fast": False, "stamp": NOW, "removed": {},
            "items": [{
                "id": "fresh_id_no_lens", "store_id": "s", "brand": "Nike",
                "title": "Nike Tech Fleece Bluza czarna (FB7921-010)", "sku": "FB7921010",
                "url": "https://eastend.pl/nike-tech-fleece-fb7921-010", "domain": "eastend.pl",
                "price": 135.0, "original": 499.0, "fee": 12.99, "free": 250.0, "cost": 147.99,
                "shoe": False, "garment": "hoodie", "gender": "m", "sizes": ["M", "L"],
                "radar": True, "score": 80, "goal": 50, "stamp": NOW, "target_ok": False, "shipping_unknown": False,
                "history": {}, "quotes": {}, "signals": [],
            }],
        }
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            items = engine7.combine([feed], NOW, sku_cache=cache)
        self.assertEqual(len(items), 1)
        d = items[0]
        self.assertTrue(d["sku_cache_used"])
        self.assertGreaterEqual(d["confidence_score"], 75)
        self.assertGreater(d["net_profit_pln"], 130.0)
        self.assertGreaterEqual(d["resell_score"], 80)

        # Regresja: pojedynczy nieodczytany snippet (exact_seen) zawyżony ponad RRP (np. T-shirt 479 zł przy RRP 139 zł)
        # NIE może zatruć SKU cache!
        bad_deal = make_deal(
            brand="adidas", title="Koszulka adidas Adicolor (KA5058)", sku="KA5058",
            shoe=False, garment="tee", price=69.99, original=139.0, exact_n=0, seen_n=1,
            shops=[{"store": "adidas.pl", "price": 479, "url": "https://adidas.pl/ka5058", "kind": "exact", "live": False, "at": NOW}],
            peers=[], ref=None, proof="code", lens_confidence="low",
        )
        added = cache.ingest_deals([bad_deal], now=NOW)
        self.assertEqual(added, 0)
        self.assertIsNone(cache.lookup("adidas", "KA5058", now=NOW))


class ResellAlertsTest(unittest.TestCase):
    def test_select_filters_traps_bricks_and_deduplicates_with_price_drop_retrigger(self):
        gem = resell_engine.enrich_deal(make_deal(id="gem1", sku="DD1391100", price=219.0, basket_cost=219.0))
        mid_gem = resell_engine.enrich_deal(make_deal(id="gem2", sku="B75806", brand="adidas", title="adidas Samba OG (B75806)", sizes=["41"], price=199.0, basket_cost=199.0, lens_resale=360))
        brick = resell_engine.enrich_deal(make_deal(id="brick1", sku="DD1391101", sizes=["48", "49"]))
        gs = resell_engine.enrich_deal(make_deal(id="gs1", title="Nike Dunk Low (GS)", sku="CW1590100", sizes=["37.5"]))
        olx_fake = resell_engine.enrich_deal(make_deal(id="fake1", source_type="local", domain="olx.pl", price=89.0, basket_cost=100.0))

        policy = resell_alerts.AlertPolicy(min_net_profit_pln=60.0, min_roi_pct=35.0, min_confidence_score=65, min_resell_score=68)
        selected, state = resell_alerts.select_top_alerts([brick, gs, olx_fake, mid_gem, gem], policy=policy, now=NOW)
        self.assertEqual([d["id"] for d in selected], ["gem1", "gem2"])

        # Tryb strict HOT-only: przechodzi wyłącznie gem1 (HOT), mid_gem (MID) jest pominięty.
        hot_policy = resell_alerts.AlertPolicy(min_net_profit_pln=60.0, min_roi_pct=35.0, min_confidence_score=65, min_resell_score=68, require_hot_size=True)
        hot_sel, _ = resell_alerts.select_top_alerts([mid_gem, gem], policy=hot_policy, now=NOW)
        self.assertEqual([d["id"] for d in hot_sel], ["gem1"])

        # Deduplikacja: ten sam deal w tej samej cenie nie wysyła się ponownie.
        again, _ = resell_alerts.select_top_alerts([gem], policy=policy, seen_state=state, now=NOW + 3600)
        self.assertEqual(again, [])

        # Spadek ceny o >= 10% wyzwala alert ponownie!
        cheaper_gem = resell_engine.enrich_deal(make_deal(id="gem1", sku="DD1391100", price=189.0, basket_cost=189.0))
        retriggered, _ = resell_alerts.select_top_alerts([cheaper_gem], policy=policy, seen_state=state, now=NOW + 3600)
        self.assertEqual([d["id"] for d in retriggered], ["gem1"])

        # Format wiadomości zawiera wszystkie kluczowe informacje.
        msg = resell_alerts.format_alert_message(gem)
        self.assertIn("PEREŁKA RESELL", msg)
        self.assertIn("Kup za ", msg)
        self.assertIn("Rozmiar HOT", msg)
        self.assertIn("Vinted:", msg)
        self.assertIn("StockX:", msg)

    def test_dispatch_alerts_persists_state_only_after_successful_send(self):
        gem = resell_engine.enrich_deal(make_deal())
        with tempfile.TemporaryDirectory() as tmp:
            store = resell_alerts.AlertStateStore(Path(tmp) / "alerts_state.json")
            # Dry-run nie zapisuje stanu i nie wysyła.
            dry = resell_alerts.dispatch_alerts([gem], state_store=store, dry_run=True, now=NOW)
            self.assertEqual((dry["selected"], dry["sent"]), (1, 0))
            self.assertEqual(store.load(), {})

            # Błąd wysyłki nie blokuje ponownej próby.
            fail = resell_alerts.dispatch_alerts([gem], state_store=store, sender=lambda _: (False, "HTTP 500"), now=NOW)
            self.assertEqual((fail["sent"], fail["failed"]), (0, 1))
            self.assertEqual(store.load(), {})

            # Udana wysyłka zapisuje deduplikację.
            sent_msgs: list[str] = []
            ok = resell_alerts.dispatch_alerts([gem], state_store=store, sender=lambda m: (sent_msgs.append(m) or True, ""), now=NOW)
            self.assertEqual((ok["sent"], len(sent_msgs)), (1, 1))
            self.assertEqual(len(store.load()), 1)


class ResellUiIntegrationTest(unittest.TestCase):
    def test_page7_renders_resell_metrics_and_filters(self):
        gem = make_deal()
        feed = {"format": 7, "reader": engine7.READER, "node": "laptop", "fast": False, "stamp": NOW, "items": [gem], "summary": {}, "removed": {}}
        lens = {"deal_1": {"source": "code", "stamp": NOW, "live_stores": gem["shops"]}}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(engine7, "_load_lens_live", return_value=lens), \
                patch.object(engine7, "_load_store_prices", return_value={}), \
                patch.object(engine7, "_load_sku_cache", return_value=sku_cache.SkuPriceCache()):
            page7.render([feed], {"buffer": 0.1, "manual": {}}, tmp, NOW)
            html_out = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            data_out = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))

        item = data_out["items"][0]
        self.assertGreaterEqual(item["resell_score"], 80)
        self.assertEqual(item["size_tier"], "HOT")
        self.assertGreater(item["net_profit_pln"], 100.0)
        self.assertGreater(item["roi_pct"], 50.0)
        self.assertIn("Kup za ", item["resell_label"])
        self.assertIn("resell_stats", data_out)

        # Kluczowe elementy nowego UI resell są obecne w wygenerowanym HTML.
        for marker in (
            'id="sellPlatform"',
            'id="minProfit"',
            'Tylko HOT rozmiary',
            'Ukryj ryzykowne / GS / używane',
            'Top Resell',
            'Composite Resell Score',
            'Content-Security-Policy',
        ):
            self.assertIn(marker, html_out, marker)


if __name__ == "__main__":
    unittest.main()

"""Dopasowanie marek, kategorii, smieci i watchlisty - na prawdziwych
tytulach ze sklepow (9.12.2026) i na prawdziwym config/rules.yaml oraz
config/models.yaml. Zmiana listy slow, ktora zepsuje dobre oferty albo
przepusci smieci, konczy sie czerwonym testem."""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner import pipeline as P  # noqa: E402
from scanner.core import matching as M  # noqa: E402

RULES = P.load_rules(BASE)
BLACKLIST = M.compile_blacklist(RULES.get("blacklist_substrings", []),
                                RULES.get("blacklist_words", []),
                                RULES.get("blacklist_exceptions", []))
WATCHLIST = M.compile_watchlist(P.load_models(BASE))


def _watch(title: str, vendor: str = "") -> str:
    brand = M.brand_of(title, vendor)
    return M.match_watchlist(title, brand, WATCHLIST, M.category_of(title))[0]


class NormTest(unittest.TestCase):
    def test_diacritics_and_punctuation(self):
        self.assertEqual(M.norm("Air Force 1 '07 – Biały/Weiß"), " air force 1 07 bialy weiss ")
        self.assertEqual(M.norm("Mütze Łódź"), " mutze lodz ")
        self.assertEqual(M.norm(""), " ")


class BrandTest(unittest.TestCase):
    def test_vendor_decides(self):
        self.assertEqual(M.brand_of("Air Max 90", "Nike"), "Nike")
        self.assertEqual(M.brand_of("Jordan 1 Mid", "Jordan"), "Jordan")

    def test_foreign_vendor_needs_brand_at_start(self):
        # Kappa z "Nike" w opisie to nadal Kappa.
        self.assertEqual(M.brand_of("Kappa Banda x Nike Air look", "Kappa"), "Kappa")
        self.assertEqual(M.brand_of("Nike Dunk Low Retro", "Sklep XYZ"), "Nike")

    def test_whole_words_only(self):
        self.assertEqual(M.brand_of("Pumatech shorts"), "")
        self.assertEqual(M.brand_of("The North Face Nuptse 1996"), "The North Face")


class CategoryTest(unittest.TestCase):
    def test_model_names_are_footwear(self):
        self.assertEqual(M.category_of("Nike Air Max 90"), "footwear")
        self.assertEqual(M.category_of("New Balance 2002R Protection Pack"), "footwear")
        self.assertEqual(M.category_of("Asics Gel-1130"), "footwear")

    def test_apparel_words_win_over_model_names(self):
        self.assertEqual(M.category_of("Nike Air Force 1 T-Shirt"), "apparel")
        self.assertEqual(M.category_of("adidas Samba Track Jacket"), "apparel")

    def test_product_type_first(self):
        self.assertEqual(M.category_of("Nike Club", "Sneakers"), "footwear")


class JunkTest(unittest.TestCase):
    def assertJunk(self, title, ptype=""):
        self.assertTrue(M.junk_reason(title, ptype, BLACKLIST), f"powinno odpasc: {title}")

    def assertClean(self, title, ptype=""):
        self.assertEqual(M.junk_reason(title, ptype, BLACKLIST), "", f"nie powinno odpasc: {title}")

    def test_kids(self):
        self.assertJunk("Air Jordan 4 Retro GS 'Rare Air'")
        self.assertJunk("Air Jordan 6 Retro Low TD 'China Rose'")
        self.assertJunk("adidas Originals Campus 00s Teens")
        self.assertJunk("ADIDAS DZIECIĘCA KOSZULKA BRAMKARSKA T25")
        self.assertJunk("New Balance 2002R Toddler Shoes")
        self.assertJunk("Puma X Pokemon Relaxed Graphic Tee Jr")

    def test_teamwear_and_accessories(self):
        self.assertJunk("adidas Bluza męska Entrada 22 Hoody H57512")
        self.assertJunk("PUMA teamLIGA Training Herren Sweatshirt 657238-05")
        self.assertJunk("adidas Tiro Club Unisex Schienbeinschoner JM4203")
        self.assertJunk("Carhartt WIP Canvas Cap Raven Stone Washed")
        self.assertJunk("Patagonia Torba BLACK HOLE DUFFEL 40L")
        self.assertJunk("Knockout Deflated Basket Ball Pink")
        self.assertJunk("Nike FIFA Quality PRO Futsal Ball DH1992-100")

    def test_diacritics_do_not_hide_junk(self):
        self.assertJunk("Rękawiczki do biegania Nike Pacer")
        self.assertJunk("Sandały Nike Air Rift")

    def test_good_items_are_not_junk(self):
        # Kolory, kolaboracje i modele, w ktorych jest "zakazane" slowo.
        self.assertClean("Air Jordan 4 Retro Toro Bambino")
        self.assertClean("Buty Nike SB Air Max Ishod Premium TENNIS BALL")
        self.assertClean("Puma LaMelo Ball LaFrancé Cool Light Grey")
        self.assertClean("Track Jacket x Free The Youth")
        self.assertClean("Carhartt WIP Chase Swim Trunks Black / Gold")
        self.assertClean("Adizero Running Singlet")
        self.assertClean("adidas Tiro 24 Track Pants")
        self.assertClean("Carhartt WIP Detroit Jacket")
        self.assertClean("Nike Sportswear Club Fleece Capri Pants")  # "cap" to nie "capri"
        self.assertClean("Levi's Baggy Jeans")  # "bag" to nie "baggy"

    def test_exceptions(self):
        self.assertClean("x Bape Baby Milo Tee White")
        self.assertJunk("Baby SS Tee")  # bez wyjatku nadal odpada
        bl = M.compile_blacklist(["baby"], ["cap"], ["baby milo", "ball cap"])
        self.assertEqual(M.junk_reason("Baby Milo Ball Cap", "", bl), "")
        self.assertEqual(M.junk_reason("Logo Cap", "", bl), "cap")

    def test_kids_sizes(self):
        self.assertTrue(M.only_kids_sizes(["5Y", "6Y", "US 7Y"]))
        self.assertTrue(M.only_kids_sizes(["128", "140 cm"]))
        self.assertTrue(M.only_kids_sizes(["8-10 years"]))
        self.assertFalse(M.only_kids_sizes(["40", "41", "42.5"]))
        self.assertFalse(M.only_kids_sizes(["6Y", "42"]))
        self.assertFalse(M.only_kids_sizes([]))


class WatchlistTest(unittest.TestCase):
    def test_footwear_models(self):
        self.assertEqual(_watch("Nike Air Force 1 '07 White"), "Nike Air Force 1")
        self.assertEqual(_watch("Nike Wmns Air Force 1 Low"), "Nike Air Force 1")
        self.assertEqual(_watch("adidas Originals Handball Spezial"), "adidas Handball Spezial")
        self.assertEqual(_watch("New Balance U9060 Grey"), "New Balance 9060")  # kod sklepu
        self.assertEqual(_watch("New Balance 9060 Grey"), "New Balance 9060")
        self.assertEqual(_watch("New Balance M2002RDA"), "New Balance 2002R")
        self.assertEqual(_watch("Asics Gel-1130 White Pure Silver"), "Asics Gel-1130")
        self.assertEqual(_watch("Nike Air Jordan 1 Low"), "Nike Air Jordan 1")

    def test_numbers_need_exact_model(self):
        self.assertEqual(_watch("New Balance 5500 Runner"), "")
        self.assertEqual(_watch("Air Jordan 11 Retro"), "")
        self.assertEqual(_watch("New Balance 550 White Green"), "New Balance 550")

    def test_apparel_models(self):
        self.assertEqual(_watch("Nike Sportswear Club Fleece Hoodie"), "Nike Sportswear Club Hoodie")
        self.assertEqual(_watch("Carhartt WIP Hooded Chase Sweatshirt"), "Carhartt WIP Chase Hoodie")
        self.assertEqual(_watch("The North Face 1996 Retro Nuptse Jacket"), "The North Face Nuptse Jacket")
        self.assertEqual(_watch("Polo Ralph Lauren Cable-Knit Cotton Sweater"),
                         "Ralph Lauren Cable Knit Sweater")

    def test_footwear_model_does_not_match_apparel(self):
        self.assertEqual(_watch("Nike Air Force 1 T-Shirt"), "")
        self.assertEqual(_watch("adidas Samba Track Jacket"), "")

    def test_brand_must_match(self):
        self.assertEqual(_watch("Kappa Campus Shorts", "Kappa"), "")


if __name__ == "__main__":
    unittest.main()

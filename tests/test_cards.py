"""Parsery kart produktow na wycinkach prawdziwych stron sklepow (9.12.2026):
IdoSell, Shoper, basketzone, Magento, Outlet46 (plentymarkets), R-GOL,
Selectshop i Sportano. Kazdy wycinek ma 2 karty z ofertami i zwykle 1 karte
marki spoza listy, ktora musi odpasc. Zmiana szablonu sklepu = czerwony
test, a nie ciche 0 ofert w nocnym przebiegu."""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from scanner.connectors import html as html_conn  # noqa: E402

FX = {"PLN": 1.0, "EUR": 4.25}

# id -> (sklep, [(tytul, link, waluta, cena w walucie sklepu, cena przed obnizka PLN,
#                 najnizsza cena 30 dni PLN, kategoria, rozmiary)])
CASES = {
    "adrenaline_przecena": (
        {"id": "adrenaline_przecena", "name": "Adrenaline", "currency": "PLN", "shipping_to_pl": 15.0,
         "url": "https://adrenaline.pl/Przecena-sdiscount-pol.html"},
        [("Buty męskie Nike Vomero 18 IM8333-200",
          "https://adrenaline.pl/product-pol-60896-Buty-meskie-Nike-Vomero-18-IM8333-200.html",
          "PLN", 549.99, 579.99, 579.99, "footwear", []),
         ("Buty męskie Nike Air Force 1 '07 FJ4146-303",
          "https://adrenaline.pl/product-pol-60894-Buty-meskie-Nike-Air-Force-1-07-FJ4146-303.html",
          "PLN", 419.99, 519.99, 519.99, "footwear", [])]),
    "miniramp_outlet": (
        {"id": "miniramp_outlet", "name": "Miniramp", "currency": "PLN", "shipping_to_pl": 12.0,
         "url": "https://miniramp.pl/pol_m_Sale_Outlet-50-70-1227.html"},
        [("Buty Nike SB Zoom Janoski OG+ Canvas",
          "https://miniramp.pl/product-pol-34152-Buty-Nike-SB-Zoom-Janoski-OG-Canvas.html",
          "PLN", 185.0, 369.0, 258.0, "footwear", ["42", "42.5", "43", "44", "44.5", "45.5", "46"]),
         ("Buty Nike SB Zoom Janoski OG+ Canvas",
          "https://miniramp.pl/product-pol-34151-Buty-Nike-SB-Zoom-Janoski-OG-Canvas.html",
          "PLN", 185.0, 369.0, 258.0, "footwear", ["42", "42.5", "45"]),
         ("buty Vans Skate SK8-Hi (Black/White)",
          "https://miniramp.pl/product-pol-33878-buty-Vans-Skate-SK8-Hi-Black-White.html",
          "PLN", 200.0, 399.0, 259.0, "footwear", ["40.5"])]),
    "ataf_odziez": (
        {"id": "ataf_odziez", "name": "ATAF", "currency": "PLN", "shipping_to_pl": 15.0,
         "url": "https://www.ataf.pl/pl/c/Odziez/82"},
        [("Nike NFL Men's SS Recycled Legend Tee Pittsburgh Steelers",
          "https://www.ataf.pl/pl/p/Nike-NFL-Mens-SS-Recycled-Legend-Tee-Pittsburgh-Steelers/9878",
          "PLN", 199.0, None, None, "apparel", []),
         ("Nike NFL Men's SS Recycled Legend Tee New England Patriots",
          "https://www.ataf.pl/pl/p/Nike-NFL-Mens-SS-Recycled-Legend-Tee-New-England-Patriots/9877",
          "PLN", 199.0, None, None, "apparel", [])]),
    "basketzone_wyprzedaz": (
        {"id": "basketzone_wyprzedaz", "name": "Basketzone", "currency": "PLN", "shipping_to_pl": 9.9,
         "url": "https://basketzone.pl/wyprzedaz"},
        [("NIKE KYRIE LOW 3 COURT PURPLE",
          "https://basketzone.pl/product.11546.nike.kyrie.low.3.court.purple.html",
          "PLN", 379.0, 579.0, None, "footwear", ["41", "42", "42.5", "44"]),
         ("NIKE LEBRON 17 LOW PARTICLE GREY",
          "https://basketzone.pl/product.11181.nike.lebron.17.low.particle.grey.html",
          "PLN", 449.0, 749.0, None, "footwear",
          ["40.5", "41", "42", "42.5", "43", "44", "44.5", "45", "45.5"])]),
    "desportivo_outlet": (
        {"id": "desportivo_outlet", "name": "Desportivo", "currency": "PLN", "shipping_to_pl": 12.0,
         "url": "https://desportivo.pl/outlet"},
        [("Nike Spodnie damskie Dry Acd21 Trk Suit DC2096 010 EUR XL",
          "https://desportivo.pl/nike-spodnie-damskie-dry-acd21-trk-suit-dc2096-010-eur-xl",
          "PLN", 140.0, None, None, "apparel", []),
         ("Nike Spodnie dla dzieci Park 20 Fleece Pant CW6909 063 EUR XS OUTLET",
          "https://desportivo.pl/nike-spodnie-dla-dzieci-park-20-fleece-pant-cw6909-063-eur-xs-outlet",
          "PLN", 110.0, None, None, "apparel", []),
         ("Kappa Buty dla dzieci halowe Kickoff K Junior 260509K 1522 EUR 33",
          "https://desportivo.pl/kappa-buty-dla-dzieci-halowe-kickoff-k-junior-260509k-1522-eur-33",
          "PLN", 99.0, None, None, "footwear", [])]),
    "outlet46_adidas": (
        {"id": "outlet46_adidas", "name": "Outlet46", "currency": "EUR", "shipping_to_pl": 16.99,
         "url": "https://www.outlet46.de/marken-online-outlet/adidas-im-outlet/"},
        [("adidas Herren T-Shirt Sport-Shirt mit AEROREADY-Technologie Kurzarm-Shirt "
          "Sport-Bekleidung 9885396 Dunkelblau",
          "https://www.outlet46.de/adidas-herren-t-shirt-sport-shirt-mit-aeroready-technologie-kurzarm-"
          "shirt-sport-bekleidung-9885396-dunkelblau/a-2351296/",
          "EUR", 11.11, 127.46, None, "apparel", ["M"]),
         ("adidas Herren Sport-Shorts mit AEROREADY-Technologie kurze Hose Sport-Bekleidung Schwarz",
          "https://www.outlet46.de/adidas-herren-sport-shorts-mit-aeroready-technologie-kurze-hose-"
          "sport-bekleidung-schwarz/a-2351285/",
          "EUR", 11.11, 127.46, None, "apparel", ["L", "XL"])]),
    "rgol_odziez_lifestyle": (
        {"id": "rgol_odziez_lifestyle", "name": "R-GOL", "currency": "PLN", "shipping_to_pl": 12.99,
         "url": "https://www.r-gol.com/wyprzedaz-odziezy-lifestyle"},
        [("Bluza adidas Tiro Winterized - Czarny",
          "https://www.r-gol.com/bluza-adidas-tiro-winterized-czarny,p-156097",
          "PLN", 139.99, 279.0, None, "apparel", []),
         ("Spodnie Puma teamGoal Slim Training - Granatowy",
          "https://www.r-gol.com/spodnie-puma-teamgoal-slim-training-granatowy,p-213531",
          "PLN", 149.99, 249.0, None, "apparel", [])]),
    "selectshop_wyprzedaz": (
        {"id": "selectshop_wyprzedaz", "name": "Selectshop", "currency": "PLN", "shipping_to_pl": 10.0,
         "url": "https://selectshop.pl/products/promoted"},
        [("Kurtka Zimowa The North Face 1996 Retro Nuptse",
          "https://selectshop.pl/kurtka-zimowa-the-north-face-1996-retro-nuptse-burgundy-nf0a3c8drh11",
          "PLN", 1259.9, 1599.9, None, "apparel", ["S", "M", "L", "XL"]),
         ("Kurtka Zimowa The North Face NSE Hooded Mask",
          "https://selectshop.pl/kurtka-zimowa-the-north-face-nse-hooded-mask-black-nf0a8j6cjk31",
          "PLN", 799.9, 999.9, None, "apparel", ["S", "M", "L", "XL", "XXL"])]),
    "sportano_wyprzedaz": (
        {"id": "sportano_wyprzedaz", "name": "Sportano", "currency": "PLN", "shipping_to_pl": 14.99,
         "url": "https://sportano.pl/sport?wyprzedaze=1"},
        [("Kurtka puchowa damska The North Face Hydrenalite Down Hoodie tnf black",
          "https://sportano.pl/p/1013335/kurtka-puchowa-damska-the-north-face-hydrenalite-down-hoodie-tnf-black",
          "PLN", 829.99, 1109.0, 739.49, "apparel", []),
         ("Plecak miejski The North Face Borealis Classic Patch 29 l tnf black/asphalt grey/patch",
          "https://sportano.pl/p/972786/plecak-miejski-the-north-face-borealis-classic-patch-29-l-tnf-"
          "black-asphalt-grey-patch",
          "PLN", 469.99, 549.99, 366.59, "apparel", []),
         ("Buty do biegania męskie HOKA Clifton 11 neon tangerine/frost",
          "https://sportano.pl/p/1097397/buty-do-biegania-meskie-hoka-clifton-11-neon-tangerine-frost",
          "PLN", 499.99, 729.99, 414.99, "footwear", [])]),
}


def _parse(store_id):
    store, _ = CASES[store_id]
    path = os.path.join(BASE, "tests", "fixtures", f"cards_{store_id}.html")
    with open(path, encoding="utf-8") as f:
        body = f.read()
    return html_conn.parse_page(body, store, FX, store["url"])


class CardParsersTest(unittest.TestCase):
    def test_all_platforms(self):
        for store_id, (store, expected) in CASES.items():
            with self.subTest(sklep=store_id):
                offers = _parse(store_id)
                got = [(o.title, o.url, o.currency, o.raw_price, o.original_price_pln, o.omnibus_pln,
                        o.category, o.sizes) for o in offers]
                self.assertEqual(got, expected)

    def test_prices_converted_and_shipping_added(self):
        o = _parse("outlet46_adidas")[0]
        self.assertAlmostEqual(o.price_pln, round(11.11 * 4.25, 2))
        self.assertAlmostEqual(o.shipping_pln, round(16.99 * 4.25, 2))
        self.assertAlmostEqual(o.discount_pct, (1 - o.price_pln / o.original_price_pln) * 100, places=0)

    def test_omnibus_gives_real_discount(self):
        o = _parse("miniramp_outlet")[0]
        self.assertGreater(o.discount_pct, 49)       # 185 zl zamiast 369 zl
        self.assertLess(o.real_discount_pct, 29)     # najnizsza z 30 dni: 258 zl

    def test_brands_outside_whitelist_are_dropped(self):
        # Kazdy wycinek z 3 kartami ma jedna karte marki spoza listy.
        for store_id in ("ataf_odziez", "basketzone_wyprzedaz", "rgol_odziez_lifestyle",
                         "selectshop_wyprzedaz"):
            with self.subTest(sklep=store_id):
                path = os.path.join(BASE, "tests", "fixtures", f"cards_{store_id}.html")
                with open(path, encoding="utf-8") as f:
                    self.assertIn("3 karty", f.readline())
                self.assertEqual(len(_parse(store_id)), 2)


if __name__ == "__main__":
    unittest.main()

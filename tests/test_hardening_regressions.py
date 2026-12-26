"""Bateria testow regresyjnych (audyt regexow, marek, SKU, cen, laczenia 3 maszyn i wyscigow Git/CI)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import yaml

from scanner import engine7, match7, radar7, value7
from scanner.core import vinted as vinted_core
from scripts import lens_store_checker, merge_data_json, push_prices, run_v7

ROOT = Path(__file__).resolve().parents[1]
HAS_NODE = shutil.which("node") is not None
NOW = int(time.time())


def _run_js_extractor(script_name: str, fn_call: str, body_text: str, links: list[dict]) -> dict:
    """Uruchamia prawdziwy plik JS ekstraktora w Node.js z lekkim mockiem DOM."""
    js_src = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
    harness = r"""
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const makeBox = (card) => {
  const linkObj = {
    href: card.href,
    innerText: card.anchorText ?? card.text ?? '',
    getAttribute: (k) => (k === 'aria-label' ? (card.ariaLabel || '') : ''),
    closest: () => ({ innerText: card.text || '' }),
  };
  const box = {
    innerText: card.boxText ?? card.text ?? '',
    parentElement: null,
    querySelectorAll: () => (card.siblingHrefs || []).map(h => ({ href: h })).concat([linkObj]),
  };
  linkObj.parentElement = box;
  return linkObj;
};
const anchors = payload.links.map(makeBox);
global.document = {
  body: { innerText: payload.bodyText },
  querySelectorAll: (sel) => {
    if (sel === 'a[href]' || sel === 'a[href^="https://"]') {
      return anchors.filter(a => sel === 'a[href]' || (a.href || '').startsWith('https://'));
    }
    return [];
  },
};
""" + "\n" + js_src + "\n" + f"const out = {fn_call};\nprocess.stdout.write(JSON.stringify(out));\n"
    proc = subprocess.run(
        ["node", "-e", harness],
        input=json.dumps({"bodyText": body_text, "links": links}, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Node error in {script_name}: {proc.stderr}")
    return json.loads(proc.stdout)


@unittest.skipUnless(HAS_NODE, "Node.js not installed")
class LensExtractorJsRegressionTests(unittest.TestCase):
    def test_adidas_zne_traps_and_variants(self):
        # Pulapki (m.in. antyelektrostatyczne, klasyczne, elastyczne, rozne, polzne, retiro, Jack & Jones Originals)
        traps = [
            ("https://sklep.pl/spodnie-antyelektrostatyczne", "Spodnie antyelektrostatyczne robocze 189,00 zł"),
            ("https://sklep2.pl/spodnie-klasyczne", "Spodnie bawełniane klasyczne elastyczne 199,00 zł"),
            ("https://sklep3.pl/kurtka-termiczne", "Kurtka robocza termiczne 219,00 zł"),
            ("https://sklep4.pl/buty-rozne", "Spodnie różne kolory i luźne fasony 179,00 zł"),
            ("https://sklep5.pl/spodnie-polzne", "Spodnie półzne i półZNE oraz zneł 169,00 zł"),
            ("https://sklep6.pl/bluza-z-ne", "Bluza z ne lub zn e 159,00 zł"),
            ("https://sklep7.pl/kurtka-retiro", "Kurtka Retiro Tirol 249,00 zł"),
            ("https://sklep8.pl/originals", "Jack & Jones Originals Hoodie 229,00 zł"),
            ("https://sklep9.pl/adidasy", "Białe adidasy damskie modne 149,00 zł"),
        ]
        valid = [
            ("https://zalando.pl/adidas-bluza-z-n-e-jf2443", "Bluza Z.N.E. Full-Zip Hoodie 299,00 zł"),
            ("https://modivo.pl/p/bluza-zne-czarna", "Bluza zne męska 279,00 zł"),
            ("https://answear.com/p/spodnie-z-n-e", "Bluza Z N E Premium 319,00 zł"),
            ("https://boozt.com/pl/pl/adidas/tiro-24", "adidas Tiro 24 Bluza 249,00 zł"),
        ]
        links = [{"href": u, "text": t} for u, t in traps + valid]
        lines = ["Dopasowania wizualne"]
        for _, t in traps:
            lines += [t.rsplit(" ", 2)[0], "199,00 zł", "RoboczeSklep"]
        for store_name, (_, t) in zip(("Zalando", "Modivo", "Answear", "Boozt"), valid):
            lines += [t.rsplit(" ", 2)[0], "299,00 zł", store_name]
        res = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('adidas', 'picksport.de', false, 'hoodie', 'JF2443')",
            "\n".join(lines),
            links,
        )
        got_hosts = [u["store"] for u in res["matched_urls"]]
        self.assertEqual(set(got_hosts), {"zalando.pl", "modivo.pl", "answear.com", "boozt.com"})
        for bad in ("sklep.pl", "sklep2.pl", "sklep3.pl", "sklep4.pl", "sklep5.pl", "sklep6.pl", "sklep7.pl", "sklep8.pl", "sklep9.pl"):
            self.assertNotIn(bad, got_hosts)
        # Tylko poprawne trafienia adidasa w statystykach (299 zl, bez 199 zl z pulapek)
        self.assertEqual(res["low"], 299)
        self.assertEqual(res["median"], 299)

    def test_nike_and_jordan_false_positives_and_spelling_variants(self):
        # Nike: Dri FIT ze spacja i tech-fleece w URL przechodza; tunike/technike/unsw odrzucone
        nike_links = [
            {"href": "https://zalando.pl/nike-tech-fleece-hoodie", "text": "Bluza męska 349,00 zł"},
            {"href": "https://modivo.pl/p/bluza-dri-fit-1", "text": "Bluza Dri FIT Academy 229,00 zł"},
            {"href": "https://sklep1.pl/damska-tunike", "text": "Damska tunike czarna 129,00 zł"},
            {"href": "https://sklep2.pl/mechanike-bluza", "text": "Bluza mechanike UNSW 149,00 zł"},
            {"href": "https://sklep3.pl/obca-bluza?srsltid=AfmBOo_nsw_zne_tiro", "text": "Zwykła bluza bawełniana 99,00 zł"},
        ]
        res_nike = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('Nike', 'outlet46.de', false, 'hoodie', '')",
            "Dopasowania wizualne",
            nike_links,
        )
        self.assertEqual({u["store"] for u in res_nike["matched_urls"]}, {"zalando.pl", "modivo.pl"})

        # Jordan: zwykle Nike Club Fleece i Jordania NIE przechodza; Jordan / Jumpman / Nike M J przechodza
        jordan_links = [
            {"href": "https://zalando.pl/jordan-essentials-hoodie", "text": "Jordan Essentials Hoodie 299,00 zł"},
            {"href": "https://50style.pl/nike-m-j-flt-mvp", "text": "Nike M J FLT MVP Bluza 269,00 zł"},
            {"href": "https://modivo.pl/p/nike-club-fleece", "text": "Nike Sportswear Club Fleece Hoodie 159,00 zł"},
            {"href": "https://sklep.pl/jordania-bluza", "text": "Bluza Jordania pamiątka 119,00 zł"},
        ]
        res_j = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('Jordan', 'picksport.de', false, 'hoodie', '')",
            "Dopasowania wizualne",
            jordan_links,
        )
        self.assertEqual({u["store"] for u in res_j["matched_urls"]}, {"zalando.pl", "50style.pl"})

    def test_polish_diacritics_garment_reject_and_noise_exceptions(self):
        # 'bluzę' musi byc odrzucone dla garment='pants'; '3 dni temu', 'Bright Mango', 'Red Pepper', '178 cm' NIE sa szumem!
        links = [
            {"href": "https://zalando.pl/nike-spodnie-tech", "text": "3 dni temu · Nike Tech Fleece Spodnie Bright Mango (model 178 cm) 289,00 zł"},
            {"href": "https://modivo.pl/p/nike-spodnie-pepper", "text": "Nike Spodnie Red Pepper 259,00 zł"},
            {"href": "https://answear.com/p/nike-bluza-1", "text": "Kup Nike bluzę z kapturem 299,00 zł"},
            {"href": "https://sklep.pl/nike-spodnie-chlopiece-123", "text": "Nike Spodnie 139,00 zł"},
            {"href": "https://sklep2.pl/nike-spodnie-158cm", "text": "Nike Spodnie 158 cm 129,00 zł"},
        ]
        body = "\n".join([
            "Dopasowania wizualne",
            "3 dni temu · Nike Spodnie Bright Mango",
            "289,00 zł",
            "Zalando",
            "Nike Spodnie Red Pepper",
            "259,00 PLN",
            "Modivo",
            "Nike Spodnie czarne",
            "199,00 zł",
            "Temu",
            "Nike Spodnie czarne",
            "189,00 zł",
            "House",
        ])
        res = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('Nike', 'outlet46.de', false, 'pants', '')",
            body,
            links,
        )
        self.assertEqual({u["store"] for u in res["matched_urls"]}, {"zalando.pl", "modivo.pl"})
        self.assertEqual([s["store"] for s in res["stores"]], ["Modivo", "Zalando"])
        self.assertEqual(res["low"], 259)

    def test_self_domain_sizeer_does_not_exclude_sklep_martes_or_supersklep(self):
        body = "\n".join([
            "Dopasowania wizualne",
            "adidas Bluza Tiro 24",
            "199,00 zł",
            "Sklep Martes",
            "adidas Bluza Tiro 24",
            "219,00 zł",
            "Supersklep",
            "adidas Bluza Tiro 24",
            "149,00 zł",
            "Sizeer",
            "adidas Bluza Tiro 24",
            "159,00 zł",
            "50 style",
        ])
        links = [
            {"href": "https://sklepmartes.pl/adidas-tiro-24", "text": "adidas Bluza Tiro 24 199,00 zł"},
            {"href": "https://supersklep.pl/adidas-tiro-24", "text": "adidas Bluza Tiro 24 219,00 zł"},
            {"href": "https://sklep.sizeer.com/adidas-tiro-24", "text": "adidas Bluza Tiro 24 149,00 zł"},
            {"href": "https://50style.pl/adidas-tiro-24", "text": "adidas Bluza Tiro 24 159,00 zł"},
        ]
        res = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('adidas', 'sklep.sizeer.com', false, 'hoodie', '')",
            body,
            links,
        )
        self.assertEqual({u["store"] for u in res["matched_urls"]}, {"sklepmartes.pl", "supersklep.pl"})
        self.assertEqual({s["store"] for s in res["stores"]}, {"Sklep Martes", "Supersklep"})

    def test_price_parsing_prevents_model_number_fusion_and_old_prices(self):
        links = [
            {"href": "https://zalando.pl/jordan-1-low", "text": "Jordan 1 399,00 zł"},
            {"href": "https://modivo.pl/p/air-force-1", "text": "Air Force 1 299,00 zł"},
            {"href": "https://answear.com/p/nike-air-max-90", "text": "Nike Air Max 90 349,00 zł"},
            {"href": "https://aboutyou.pl/p/nike-kurtka", "text": "Nike Kurtka 1\u202f199,00 zł"},
            {"href": "https://sportano.pl/p/nike-old-price", "text": "Nike Bluza Najniższa cena z 30 dni przed obniżką: 299,00 zł · 189,00 zł"},
        ]
        res = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('Nike', 'outlet46.de', false, '', '')",
            "Dopasowania wizualne",
            links,
        )
        by_store = {u["store"]: u for u in res["matched_urls"]}
        self.assertEqual(by_store["modivo.pl"]["lens_price"], 299)
        self.assertEqual(by_store["answear.com"]["lens_price"], 349)
        self.assertEqual(by_store["aboutyou.pl"]["lens_price"], 1199)
        self.assertTrue(by_store["aboutyou.pl"]["trusted"])
        self.assertEqual(by_store["sportano.pl"]["lens_price"], 189)

        # Jordan 1 399,00 zl nie moze dac 1399 zl!
        res_j = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('Jordan', 'outlet46.de', false, 'shoe', '')",
            "Dopasowania wizualne",
            [links[0]],
        )
        self.assertEqual(res_j["matched_urls"][0]["lens_price"], 399)

    def test_never_join_colour_code_and_price(self):
        links = [{"href": "https://www.intersport.pl/nike-fz3615-570.html",
                  "text": "Nike Pro FZ3615-570 120,49 zł"}]
        for script, call in (("lens_extractor.js", "extractPerelkiMarket('Nike','outlet.pl',false,'','FZ3615570')"),
                             ("code_extractor.js", "perelkiByCode('FZ3615570')")):
            result = _run_js_extractor(script, call, "Dopasowania wizualne", links)
            self.assertEqual(result["matched_urls"][0]["lens_price"], 120.49)

    def test_lens_merchants_get_one_vote_each(self):
        body = "Dopasowania wizualne\n" + "".join(
            f"adidas Bluza IN8145\n{price} zł\n{store}\n"
            for price, store in [(195,"Sizeer"),(199,"Sizeer"),(230,"Sportano"),(240,"Zalando")])
        r = _run_js_extractor("lens_extractor.js", "extractPerelkiMarket('adidas','outlet.pl',false,'hoodie','IN8145')",
                              body, [])
        self.assertEqual(r["count"], 3)
        self.assertEqual([x["price"] for x in r["stores"] if x["store"] == "Sizeer"], [195])
        self.assertNotEqual(r["confidence"], "high")

    def test_trusted_and_brand_sku_voting_in_lens_extractor(self):
        # Prawdziwe adidas IN8145 musi przejsc; SS2025/EU2025/221226 odrzucone; shop8abc.pl nie jest trusted
        body = "Dopasowania wizualne\nSS2025 SS2025 SS2025 EU2025 221226 221226\nadidas Koszulka IN8145\nadidas Koszulka IN8145\n"
        links = [
            {"href": "https://shop8abc.pl/adidas-in8145", "text": "adidas Koszulka IN8145 119,00 zł"},
            {"href": "https://8a.pl/adidas-in8145", "text": "adidas Koszulka IN8145 129,00 zł"},
            {"href": "https://televisions.pl/adidas-in8145", "text": "adidas Koszulka IN8145 139,00 zł"},
        ]
        res = _run_js_extractor(
            "lens_extractor.js",
            "extractPerelkiMarket('adidas', 'picksport.de', false, 'tee', 'IN8145')",
            body,
            links,
        )
        self.assertEqual((res["sku"], res["sku_votes"]), ("IN8145", 2))
        by_store = {u["store"]: u for u in res["matched_urls"]}
        self.assertTrue(by_store["8a.pl"]["trusted"])
        self.assertFalse(by_store["shop8abc.pl"]["trusted"])
        self.assertFalse(by_store["televisions.pl"]["trusted"])


@unittest.skipUnless(HAS_NODE, "Node.js not installed")
class CodeExtractorJsRegressionTests(unittest.TestCase):
    def test_code_boundaries_and_price_parsing_in_code_extractor(self):
        links = [
            # Prawdziwe trafienie z mylaca dluga etykieta Omnibus i cenami model-number
            {
                "href": "https://zalando.pl/jordan-1-low-cw2288-111?srsltid=abc123",
                "boxText": "Jordan 1 Low CW2288-111 · Najniższa cena z 30 dni przed obniżką: 499,00 zł · Jordan 1 399,00 zł",
            },
            # Cena w PLN + darmowa dostawa od 200 zl (nie wolno wziac 200 zl!)
            {
                "href": "https://sklep.sizeer.com/nike-cw2288-111",
                "boxText": "Nike Air Force 1 CW2288-111 · Bezpłatna dostawa przy zamówieniu od 200 zł · 429,00 PLN",
            },
            # Falszywy kod z dodatkowa cyfra CW2288-1110 musi odpasc!
            {
                "href": "https://fake-match.pl/nike-cw2288-1110",
                "boxText": "Nike Inny Model CW2288-1110 · 199,00 zł",
            },
            # Second-hand z EU (willhaben) musi odpasc!
            {
                "href": "https://www.willhaben.at/nike-cw2288-111",
                "boxText": "Nike CW2288-111 · 150,00 zł",
            },
        ]
        res = _run_js_extractor("code_extractor.js", "perelkiByCode('CW2288111')", "", links)
        by_store = {u["store"]: u for u in res["matched_urls"]}
        self.assertEqual(set(by_store), {"zalando.pl", "sklep.sizeer.com"})
        self.assertEqual(by_store["zalando.pl"]["lens_price"], 399)
        self.assertEqual(by_store["sklep.sizeer.com"]["lens_price"], 429)
        self.assertEqual(res["low"], 399)

    def test_champion_numeric_sku_does_not_match_inside_modivo_product_id(self):
        links = [
            {
                "href": "https://modivo.pl/p/inna-bluza-0000302207269",
                "boxText": "Inna bluza bez kodu · 99,00 zł",
            },
            {
                "href": "https://modivo.pl/p/champion-bluza-220726-granatowy-0000305355560",
                "boxText": "Champion Bluza 220726 · 179,00 zł",
            },
        ]
        res = _run_js_extractor("code_extractor.js", "perelkiByCode('220726')", "", links)
        self.assertEqual(len(res["matched_urls"]), 1)
        self.assertIn("champion-bluza-220726", res["matched_urls"][0]["url"])


class PythonFilterAndSkuHardeningTests(unittest.TestCase):
    def test_value7_codes_rejects_bare_url_ids_and_season_codes_but_keeps_real_skus(self):
        # Boozt 9-cyfrowy ID w URL NIE jest kodem Nike ani Levi's
        self.assertEqual(value7.codes("Nike", "https://www.boozt.com/pl/pl/nike/bluza_32620711/230689779"), set())
        self.assertEqual(value7.codes("Levi's", "https://www.boozt.com/pl/pl/levis/jeans_32620711/230689779"), set())
        # Prawdziwe kody z myslnikiem lub literami przechodza
        self.assertEqual(value7.codes("Nike", "Męska kurtka NIKE Destroyer 432943-101"), {"432943101"})
        self.assertEqual(value7.codes("Nike", "Nike Tech Fleece CW2288-111"), {"CW2288111"})
        self.assertEqual(value7.codes("Levi's", "Levi's 501 00501-0114"), {"005010114"})
        # Kody sezonow i krajow/rozmiarow odrzucone
        for bad in ("SS2025", "FW2026", "AW2025", "SP2025", "EU2025", "PL2025", "XL2025", "PL1234"):
            self.assertEqual(value7.codes("adidas", f"adidas Bluza {bad}"), set(), bad)
        # Prawdziwe prefiksy adidas (IN, IT, ID, JW, B75806) zachowane
        for good in ("IN8145", "IT2749", "ID1481", "JW4751", "B75806"):
            self.assertEqual(value7.codes("adidas", f"adidas Produkt {good}"), {good}, good)

    def test_vinted_extract_style_code_hardening(self):
        self.assertEqual(vinted_core.extract_style_code("", "Nike Destroyer 432943-101"), "432943-101")
        self.assertEqual(vinted_core.extract_style_code("", "adidas Kolekcja SS2025 Bluza"), "")
        self.assertEqual(vinted_core.extract_style_code("", "adidas Kolekcja FW2026 JW4751"), "JW4751")
        self.assertEqual(vinted_core.extract_style_code("XYZ-123-INTERNAL"), "")

    def test_hype_subline_whitelist_and_garment_of_regressions(self):
        # Z.N.E. i XT-6 po M.norm maja spacje -> HYPE_SUBLINE_RE musi je lapac
        self.assertTrue(value7.HYPE_SUBLINE_RE.search(radar7.M.norm("Koszulka adidas Z.N.E. Tee - Zielony")))
        self.assertTrue(value7.HYPE_SUBLINE_RE.search(radar7.M.norm("Salomon XT-6 GTX")))
        self.assertFalse(value7.HYPE_SUBLINE_RE.search(radar7.M.norm("Spodnie antyelektrostatyczne")))
        # Jordan Essentials (liczba mnoga!) musi wpasc w whiteliste
        self.assertEqual(value7.match_whitelist("Jordan", "Jordan Essentials Hoodie Black", "hoodie")[0], "Jordan Essentials / Flight")
        # adidas Z.N.E. nie lapie "z ne" ani "klasyczne"
        self.assertEqual(value7.match_whitelist("adidas", "adidas Z.N.E. Hoodie", "hoodie")[0], "adidas Z.N.E.")
        self.assertEqual(value7.match_whitelist("adidas", "adidas bluza z ne", "hoodie")[0], "")
        self.assertEqual(value7.match_whitelist("adidas", "adidas spodnie klasyczne", "pants")[0], "")
        # Track Top i Polo Ralph Lauren Hoodie to hoodie, NIE tee!
        self.assertEqual(value7.garment_of("Bluza damska adidas Adicolor Classics Track Top magic grey"), "hoodie")
        self.assertEqual(value7.garment_of("Champion bluza damska Premium Reverse Weave track top"), "hoodie")
        self.assertEqual(value7.garment_of("Polo Ralph Lauren Fleece Hoodie"), "hoodie")
        self.assertEqual(value7.garment_of("Polo Ralph Lauren Cable Knit Sweater"), "hoodie")
        self.assertEqual(value7.garment_of("Polo Ralph Lauren Polo Shirt"), "tee")

    def test_match7_own_code_rx_boundaries(self):
        self.assertTrue(match7.has_code("adidas", "JW4751", "Bluza JW4751 czarna"))
        self.assertTrue(match7.has_code("adidas", "JW4751", "SKU: JW4751XL"))
        self.assertFalse(match7.has_code("adidas", "JW4751", "SKU: JW47510"))
        self.assertFalse(match7.has_code("adidas", "JW4751", "SKU: JW4751B"))
        self.assertFalse(match7.has_code("adidas", "JW4751", "SKU: AJW4751"))
        self.assertFalse(match7.has_code("New Balance", "U9060EC", "New Balance U9060ECA"))
        self.assertFalse(match7.has_code("The North Face", "NF0A7ZIN", "TNF NF0A7ZINJK3"))

    def test_radar7_kids_size_cm_and_kit_masculine(self):
        # Dlugosc wkladki buta (27 cm) NIE jest rozmiarem dzieciecym
        self.assertIsNone(radar7.KIDS_SZ_RE.search("EU 42 (27 cm)"))
        self.assertIsNone(radar7.KIDS_SZ_RE.search("43 / 27.5 cm"))
        # Wzrost dziecka (158 cm, 128, JR, YTH) JEST rozmiarem dzieciecym
        for s in ("128", "158 cm", "164cm", "JR", "YTH"):
            self.assertIsNotNone(radar7.KIDS_SZ_RE.search(s), s)
        self.assertTrue(radar7.is_kit(radar7.M.norm("adidas Strój domowy Polska")))
        self.assertTrue(radar7.is_kit(radar7.M.norm("Nike Komplet wyjazdowy")))

    def test_lens_store_checker_names_brand_word_boundaries(self):
        nb = lens_store_checker._names_brand
        self.assertTrue(nb("Nike", "Nike Dri-FIT Academy Bluza"))
        self.assertFalse(nb("Nike", "Damska tunike czarna"))
        self.assertFalse(nb("Gant", "Elegancka kurtka elegant"))
        self.assertFalse(nb("Fila", "Bluza profilaktyczna"))
        self.assertFalse(nb("Vans", "Bluza Evans czarna"))
        self.assertFalse(nb("adidas", "Jack & Jones Originals Bluza"))
        self.assertFalse(nb("adidas", "Puma Tiro Bluza"))
        self.assertTrue(nb("adidas", "adidas Z.N.E. Full-Zip"))
        self.assertFalse(nb("Jordan", "Nike Sportswear Club Fleece Hoodie"))
        self.assertTrue(nb("Jordan", "Nike M J FLT MVP Crew"))
        self.assertTrue(nb("Jordan", "Nike Bluza", allow_family=True))


class ThreeMachineMergeRegressionTests(unittest.TestCase):
    def _item(self, **kw):
        base = dict(
            id="item1", store_id="s1", brand="adidas", title="adidas Bluza Z.N.E. JW4751",
            sku="JW4751", price=120.0, original=360.0, url="https://sklep.pl/adidas-jw4751",
            domain="sklep.pl", garment="hoodie", gender="m", sizes=["M", "L"],
            source_type="store", basket_cost=125.0, cost=135.0, est_mid=50.0,
            liquidity=70, est_grade="B", stamp=NOW, shoe=False, score=50.0,
            radar=False, goal=35, shipping_unknown=False, check="unknown",
        )
        return dict(base, **kw)

    def test_three_machines_confirmed_sizes_and_sold_out_precedence(self):
        # Scenariusz 1: server-full oznaczyl towar jako wyprzedany (removed), a server-fast widzi stary listing z rozmiarami i check='unknown'
        srv_full = dict(format=7, reader=3, node="server", fast=False, stamp=NOW - 600, items=[], removed={"item1": NOW - 600})
        srv_fast = dict(format=7, reader=3, node="server", fast=True, stamp=NOW, items=[self._item(check="unknown", sizes=["S", "M", "L"])])
        cloud = dict(format=7, reader=3, node="cloud", fast=False, stamp=NOW - 1200, items=[self._item(check="unknown", sizes=["M"])])
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            self.assertEqual(engine7.combine([srv_full, srv_fast, cloud], NOW), [])

        # Scenariusz 2: laptop-full potwierdzil na podstronie tylko rozmiar ['M'], a nowszy server-fast z listingu ma ['S','M','L'] (check='unknown')
        lap_full = dict(format=7, reader=3, node="laptop", fast=False, stamp=NOW - 300,
                        items=[self._item(stamp=NOW - 300, check="confirmed", read=NOW - 300, sizes=["M"], price=120.0)])
        srv_fast2 = dict(format=7, reader=3, node="server", fast=True, stamp=NOW,
                         items=[self._item(stamp=NOW, check="unknown", sizes=["S", "M", "L"], price=115.0)])
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            rows = engine7.combine([lap_full, srv_fast2], NOW)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["price"], 115.0)
            self.assertEqual(rows[0]["sizes"], ["M"])
            self.assertEqual(rows[0]["check"], "confirmed")

    def test_equal_stamp_is_deterministic_and_clock_skew_removed_works(self):
        a = dict(format=7, reader=3, items=[self._item(stamp=NOW, check="unknown", sizes=[])])
        b = dict(format=7, reader=3, items=[self._item(stamp=NOW, check="confirmed", read=NOW, sizes=["L"])])
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            r1 = engine7.combine([a, b], NOW)
            r2 = engine7.combine([b, a], NOW)
            self.assertEqual(r1[0]["sizes"], ["L"])
            self.assertEqual(r2[0]["sizes"], ["L"])

        # Niewielkie przesuniecie zegara (+30s) w removed z innej maszyny nie moze byc ignorowane
        skew_gone = dict(format=7, reader=3, items=[], removed={"item1": NOW + 30})
        live_feed = dict(format=7, reader=3, items=[self._item(stamp=NOW)])
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            self.assertEqual(engine7.combine([skew_gone, live_feed], NOW), [])

    def test_picksport_drop_twins_ignores_generic_color_tails(self):
        rows = {
            "pl": self._item(id="pl", url="https://www.picksport.de/pl/nike-hoodie-black"),
            "de": self._item(id="de", url="https://www.picksport.de/adidas-pants-black"),
        }
        kept = engine7.drop_twins(rows)
        self.assertEqual(set(kept), {"pl", "de"})

    def test_overlay_keeps_store_link_when_rechecked_for_other_item(self):
        url = "https://sklep.pl/p/1"
        rec = dict(source="lens", stamp=NOW - 1000, live_stores=[dict(store="sklep.pl", price=200, url=url, match="similar", live=True, at=NOW - 1000)])
        prices = {url: dict(at=NOW, ok=True, price=210, m={"other_item": "similar"})}
        out = engine7.overlay(rec, "my_item", prices)
        self.assertEqual(len(out["live_stores"]), 1)

    def test_stale_drop_not_copied_when_price_rebounded(self):
        old_drop = dict(format=7, reader=3, items=[self._item(stamp=NOW - 3600, price=60.0, history={"drop": 40, "prev": 100.0, "low30": 60.0, "first_seen": NOW - 7200})])
        new_high = dict(format=7, reader=3, items=[self._item(stamp=NOW, price=110.0, history={})])
        with patch.object(engine7, "_load_lens_live", return_value={}), patch.object(engine7, "_load_store_prices", return_value={}):
            row = engine7.combine([old_drop, new_high], NOW)[0]
            self.assertNotIn("drop", row["history"])
            self.assertEqual(row["history"]["low30"], 60.0)
            self.assertEqual(row["first_seen"], NOW - 7200)


class DeterministicMergeAndWorkflowTests(unittest.TestCase):
    def test_merge_data_json_is_lossless_and_order_independent(self):
        priced_lens = {"source": "lens", "stamp": NOW - 500, "low": 200, "median": 250, "count": 8, "lens_try": NOW - 500}
        empty_newer = {"source": "code", "stamp": NOW - 100, "count": 0, "code_try": NOW - 100}
        code_ok = {"source": "code", "stamp": NOW - 300, "low": 210, "live_stores": [{"url": "https://a.pl/1", "price": 210, "match": "exact", "live": True, "at": NOW - 300}], "code_try": NOW - 300}
        ours = {"k1": priced_lens, "k2": priced_lens, "only_o": priced_lens}
        theirs = {"k1": empty_newer, "k2": code_ok, "only_t": code_ok}

        m1, _ = merge_data_json.merge_lens_maps(ours, theirs, now=NOW)
        m2, _ = merge_data_json.merge_lens_maps(theirs, ours, now=NOW)
        self.assertEqual(m1, m2)
        self.assertEqual(set(m1), {"k1", "k2", "only_o", "only_t"})
        # Pusta proba NIE kasuje ceny, ale zachowuje code_try!
        self.assertEqual(m1["k1"]["low"], 200)
        self.assertEqual(m1["k1"]["code_try"], NOW - 100)
        # Swiezy code z cena wygrywa z lens i zachowuje lens_try!
        self.assertEqual(m1["k2"]["source"], "code")
        self.assertEqual(m1["k2"]["lens_try"], NOW - 500)

        # store_prices.json: laczy mapy m z obu maszyn gdy ok=True
        so = {"https://a.pl/1": {"at": NOW - 100, "ok": True, "price": 199, "m": {"itemA": "exact"}}}
        st = {"https://a.pl/1": {"at": NOW, "ok": True, "price": 189, "m": {"itemB": "exact"}}}
        ms, _ = merge_data_json.merge_store_prices(so, st, now=NOW)
        self.assertEqual(ms["https://a.pl/1"]["price"], 189)
        self.assertEqual(ms["https://a.pl/1"]["m"], {"itemA": "exact", "itemB": "exact"})

    def test_push_prices_merge_protects_priced_records_and_merges_m(self):
        # Determinizm wzgledem parametru now (nie time.time()) i ochrona przed pustym nowszym rekordem
        fixed_now = 1_700_000_000
        priced = {"source": "lens", "stamp": fixed_now - 200, "low": 180, "median": 220, "lens_try": fixed_now - 200}
        empty = {"source": "code", "stamp": fixed_now - 50, "count": 0, "code_try": fixed_now - 50}
        merged = push_prices.merge(push_prices.LENS, {"a": priced}, {"a": empty}, now=fixed_now)
        self.assertEqual(merged["a"]["low"], 180)
        self.assertEqual(merged["a"]["code_try"], fixed_now - 50)

        code_rec = {"source": "code", "stamp": fixed_now - 300, "code_try": fixed_now - 300, "live_stores": [{"url": "https://x.pl/1", "price": 200}]}
        merged2 = push_prices.merge(push_prices.LENS, {"a": priced}, {"a": code_rec}, now=fixed_now)
        self.assertEqual(merged2["a"]["source"], "code")

        s_merged = push_prices.merge(
            push_prices.SHOPS,
            {"https://x.pl/1": {"at": fixed_now - 100, "ok": True, "price": 200, "m": {"id1": "exact"}}},
            {"https://x.pl/1": {"at": fixed_now, "ok": True, "price": 190, "m": {"id2": "exact"}}},
            now=fixed_now,
        )
        self.assertEqual(s_merged["https://x.pl/1"]["m"], {"id1": "exact", "id2": "exact"})

    def test_atomic_push_feed_and_run_v7_publish_without_rebase_conflicts(self):
        def git(where, *args):
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                cwd=where, capture_output=True, text=True, encoding="utf-8", check=True,
            ).stdout

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            tmp = Path(td)
            git(tmp, "init", "-q", "--bare", "-b", "main", "origin.git")
            git(tmp, "clone", "-q", "origin.git", "a")
            a = tmp / "a"
            (a / "data" / "feeds7").mkdir(parents=True)
            engine7.write_json(a / "data" / "feeds7" / "cloud-full.json", {"format": 7, "stamp": 100, "items": []})
            engine7.write_json(a / "data" / "feeds7" / "server-fast.json", {"format": 7, "stamp": 100, "items": []})
            git(a, "add", ".")
            git(a, "commit", "-qm", "init")
            git(a, "push", "-q", "origin", "HEAD:main")
            git(tmp, "clone", "-q", "origin.git", "b")
            b = tmp / "b"

            # Maszyna B wysyla server-fast.json z nowszym stampem (symulacja wyscigu z GitHub Actions)
            srv_src = tmp / "server-fast.json"
            engine7.write_json(srv_src, {"format": 7, "stamp": 200, "items": [{"id": "s"}]})
            self.assertTrue(run_v7.publish(srv_src, repo=str(tmp / "origin.git")))
            # Starszy stamp NIE nadpisze nowszego!
            engine7.write_json(srv_src, {"format": 7, "stamp": 150, "items": []})
            self.assertFalse(run_v7.publish(srv_src, repo=str(tmp / "origin.git")))

            # Maszyna A ma nieaktualny HEAD i brudny katalog roboczy, ale push_feed wysyla cloud-full.json bez konfliktu!
            (a / "brudny.txt").write_text("niezapisany", encoding="utf-8")
            engine7.write_json(a / "data" / "feeds7" / "cloud-full.json", {"format": 7, "stamp": 250, "items": [{"id": "c"}]})
            self.assertTrue(push_prices.push_feed("data/feeds7/cloud-full.json", root=a))
            # Ponowna proba z tym samym lub starszym stampem zwraca False
            self.assertFalse(push_prices.push_feed("data/feeds7/cloud-full.json", root=a))

            # Oba feedy sa zachowane w origin/main!
            c_rem = json.loads(git(tmp / "origin.git", "show", "main:data/feeds7/cloud-full.json"))
            s_rem = json.loads(git(tmp / "origin.git", "show", "main:data/feeds7/server-fast.json"))
            self.assertEqual((c_rem["stamp"], s_rem["stamp"]), (250, 200))

    def test_github_workflows_are_valid_yaml_and_race_hardened(self):
        scan_path = ROOT / ".github" / "workflows" / "scan.yml"
        deploy_path = ROOT / ".github" / "workflows" / "deploy-site.yml"
        scan_raw = scan_path.read_text(encoding="utf-8")
        scan_cfg = yaml.safe_load(scan_raw)
        deploy_cfg = yaml.safe_load(deploy_path.read_text(encoding="utf-8"))

        self.assertEqual(scan_cfg["concurrency"]["cancel-in-progress"], False)
        self.assertEqual(deploy_cfg["concurrency"]["cancel-in-progress"], False)
        # Brak kruchego `git pull --rebase` w scan.yml; uzywamy atomowego --feed oraz odswiezania przed price_recheck
        self.assertNotIn("git pull --rebase", scan_raw)
        self.assertIn("push_prices.py --feed data/feeds7/cloud-full.json", scan_raw)
        self.assertIn("git restore --source=FETCH_HEAD --worktree", scan_raw)
        self.assertIn("price_recheck.py", scan_raw)

    def test_git_resolve_merges_conflicted_data_files_losslessly(self):
        def git(where, *args, check=True):
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                cwd=where, capture_output=True, text=True, encoding="utf-8", check=check,
            )

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            repo = Path(td)
            git(repo, "init", "-q", "-b", "main")
            (repo / "data" / "feeds7").mkdir(parents=True)
            merge_data_json.write_canonical_json(repo / "data/lens_live.json", {"base": {"source": "lens", "stamp": NOW - 900, "low": 150}})
            merge_data_json.write_canonical_json(repo / "data/store_prices.json", {"https://a.pl/1": {"at": NOW - 900, "ok": True, "price": 150, "m": {"x": "exact"}}})
            merge_data_json.write_canonical_json(repo / "data/feeds7/server-fast.json", {"format": 7, "stamp": NOW - 900, "items": [], "removed": {}})
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "base")

            git(repo, "checkout", "-qb", "feature")
            merge_data_json.write_canonical_json(repo / "data/lens_live.json", {
                "base": {"source": "lens", "stamp": NOW - 900, "low": 150},
                "from_feat": {"source": "lens", "stamp": NOW - 200, "low": 220},
            })
            merge_data_json.write_canonical_json(repo / "data/store_prices.json", {
                "https://a.pl/1": {"at": NOW - 100, "ok": True, "price": 140, "m": {"x": "exact"}},
            })
            merge_data_json.write_canonical_json(repo / "data/feeds7/server-fast.json", {"format": 7, "stamp": NOW - 500, "items": [{"id": "old"}], "removed": {}})
            git(repo, "commit", "-qam", "feat")

            git(repo, "checkout", "-q", "main")
            merge_data_json.write_canonical_json(repo / "data/lens_live.json", {
                "base": {"source": "lens", "stamp": NOW - 900, "low": 150},
                "from_main": {"source": "code", "stamp": NOW - 100, "low": 260, "live_stores": [{"url": "https://b.pl/1", "price": 260}]},
            })
            merge_data_json.write_canonical_json(repo / "data/store_prices.json", {
                "https://a.pl/1": {"at": NOW - 50, "ok": True, "price": 145, "m": {"y": "exact"}},
                "https://b.pl/1": {"at": NOW - 50, "ok": True, "price": 260, "m": {"z": "exact"}},
            })
            merge_data_json.write_canonical_json(repo / "data/feeds7/server-fast.json", {"format": 7, "stamp": NOW - 100, "items": [{"id": "new"}], "removed": {}})
            git(repo, "commit", "-qam", "main scan")

            res = git(repo, "merge", "--no-commit", "--no-ff", "feature", check=False)
            self.assertNotEqual(res.returncode, 0)
            reports = merge_data_json.resolve_git_conflicts(repo, now=NOW)
            self.assertEqual(len(reports), 3)
            lens_merged = json.loads((repo / "data/lens_live.json").read_text(encoding="utf-8"))
            self.assertEqual(set(lens_merged), {"base", "from_feat", "from_main"})
            stores_merged = json.loads((repo / "data/store_prices.json").read_text(encoding="utf-8"))
            self.assertEqual(set(stores_merged), {"https://a.pl/1", "https://b.pl/1"})
            self.assertEqual(stores_merged["https://a.pl/1"]["m"], {"x": "exact", "y": "exact"})
            feed_merged = json.loads((repo / "data/feeds7/server-fast.json").read_text(encoding="utf-8"))
            self.assertEqual(feed_merged["items"], [{"id": "new"}])


if __name__ == "__main__":
    unittest.main()

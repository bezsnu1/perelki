import copy
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import scanner
from elektronika import alerts, bot, pipeline, valuation
from elektronika.http import Blocked, Polite, SourceError
from elektronika.models import Catalog
from elektronika.sources.allegro_lokalnie import AllegroLokalnie
from elektronika.sources.base import make_offer
from elektronika.sources.olx import Olx
from elektronika.sources.sklepy import ShopScanner
from elektronika.sources.vinted_src import VintedSource

CFG = json.loads((scanner.ROOT / "config.json").read_text(encoding="utf-8"))["electronics"]


def cfg():
    return copy.deepcopy(CFG)


def offer(title, price, source="olx", oid="1", cond="Nowy", desc="", **kw):
    return make_offer(source, oid, title, price, f"https://x/{source}/{oid}", desc=desc, condition_raw=cond,
                      image="https://img/1.jpg", city=kw.get("city", "Kraków"), shipping=kw.get("shipping", "OLX Dostawa"),
                      seller=kw.get("seller"))


class Matching(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog(cfg())

    def mid(self, title):
        m = self.cat.match(title)
        return m[0]["id"] if m else None

    def test_spelling_variants(self):
        for t in ("Logitech G502 Hero", "mysz g-502 nowa", "Myszka G 502 X", "logitech G502X plus", "LOGITECH G502"):
            self.assertEqual(self.mid(t), "logitech-g502", t)
        for t in ("Sony WH-1000XM4", "sony wh1000xm4 czarne", "Słuchawki Sony WH 1000 XM4", "XM4 sony"):
            self.assertEqual(self.mid(t), "sony-wh-1000xm4", t)
        for t in ("DualShock 4 V2", "dualshock4 biały", "pad PS4 oryginalny", "Dual Shock 4"):
            self.assertEqual(self.mid(t), "dualshock-4", t)

    def test_polish_characters_and_case(self):
        self.assertEqual(self.mid("Słuchawki BOSE QuietComfort 35 II"), "bose-qc35")
        self.assertEqual(self.mid("KEYCHRON K2 V2 klawiatura"), "keychron-k2")

    def test_longest_keyword_wins_and_excludes(self):
        self.assertEqual(self.mid("Logitech G Pro X Superlight czarna"), "logitech-g-pro-x-superlight")
        self.assertEqual(self.mid("Logitech G Pro Wireless"), "logitech-g-pro-wireless")
        self.assertEqual(self.mid("Logitech G Pro X słuchawki gaming"), "logitech-g-pro-x-headset")
        self.assertEqual(self.mid("Logitech G Pro X Superlight"), "logitech-g-pro-x-superlight")  # nie słuchawki
        self.assertEqual(self.mid("HyperX Cloud II"), "hyperx-cloud-ii")
        self.assertIsNone(self.mid("HyperX Cloud Stinger"))              # inny model HyperX – poza whitelistą

    def test_must_have_blocks_lookalikes(self):
        self.assertIsNone(self.mid("Xiaomi Black Shark 4 telefon"))
        self.assertEqual(self.mid("Razer BlackShark V2 Pro"), "razer-blackshark")
        self.assertIsNone(self.mid("Viper pasek"))                 # „viper” bez marki Razer
        self.assertIsNone(self.mid("Ducky kaczka gumowa"))         # „ducky” bez kontekstu klawiatury
        self.assertEqual(self.mid("Ducky One 2 Mini klawiatura"), "ducky")
        self.assertIsNone(self.mid("Samsung 980 500GB"))           # SSD tylko 1 TB
        self.assertEqual(self.mid("Samsung 980 Pro 1TB NVMe"), "ssd-nvme-1tb")

    def test_not_in_whitelist(self):
        self.assertIsNone(self.mid("Logitech G203 myszka"))
        self.assertIsNone(self.mid("DualSense Edge"))               # wykluczone w modelu

    def test_fake_damaged_and_negations(self):
        c = self.cat.classify_text
        self.assertTrue(c("Sony XM4 replika")["fake"])
        self.assertTrue(c("Pad DualShock 4 kopia 1:1")["fake"])
        self.assertTrue(c("iPhone z blokadą iCloud")["fake"])
        self.assertTrue(c("Podróbka Sony XM4")["fake"])
        self.assertFalse(c("Sony XM4 oryginał, nie podróbka")["fake"])
        self.assertTrue(c("DualSense uszkodzony")["damaged"])
        self.assertTrue(c("Słuchawki na części")["damaged"])
        self.assertTrue(c("Pad do naprawy")["damaged"])
        self.assertFalse(c("Pad bez uszkodzeń, nieuszkodzony")["damaged"])
        self.assertTrue(c("DualSense", desc="lewa gałka dryfuje")["damaged"])        # objaw w opisie

    def test_accessories(self):
        c = self.cat.classify_text
        self.assertTrue(c("Etui do Sony WH-1000XM4")["accessory"])
        self.assertTrue(c("Nauszniki Sony XM4 zamienne")["accessory"])
        self.assertTrue(c("Kabel do DualShock 4")["accessory"])
        self.assertFalse(c("Sony WH-1000XM4 + etui")["accessory"])
        self.assertFalse(c("Logitech G502 Hero nowa myszka")["accessory"])

    def test_condition(self):
        k = self.cat.condition
        self.assertEqual(k("Nowy z metką", "sony xm4"), "new")
        self.assertEqual(k("Bardzo dobry", "sony xm4"), "used")
        self.assertEqual(k("new", "sony xm4"), "new")
        self.assertEqual(k(None, "sony xm4 nowe zapakowane"), "new")
        self.assertEqual(k(None, "sony xm4 nieuzywany"), "new")
        self.assertEqual(k(None, "sony xm4 uzywane 2 miesiace"), "used")
        self.assertEqual(k("Nowy", "sony xm4 uzywane"), "used")      # opis sprzedawcy przeważa
        self.assertEqual(k(None, "sony xm4"), "unknown")

    def test_repair_issue(self):
        m = self.cat.match("DualSense")[0]
        self.assertEqual(self.cat.repair_issue(m, "dualsense dryf lewej galki")["cost_pln"], 35)
        self.assertIsNone(self.cat.repair_issue(m, "dualsense uszkodzony"))
        kindle = self.cat.match("Kindle Paperwhite")[0]
        self.assertIsNone(self.cat.repair_issue(kindle, "kindle paperwhite dryf"))


class Valuation(unittest.TestCase):
    def setUp(self):
        self.e = cfg()
        self.v = self.e["valuation"]

    def test_median_haircut_and_min_sample(self):
        ent = [[p, "new"] for p in (500, 520, 540, 560, 580)]
        est = valuation.estimate(ent, self.v)
        self.assertEqual(est["median"], 540)
        self.assertAlmostEqual(est["sale"], 540 * 0.9)
        self.assertEqual(est["n"], 5)
        self.assertFalse(est["mixed"])
        self.assertIsNone(valuation.estimate(ent[:4], self.v))                  # < 5 ofert → brak wyceny

    def test_outliers_removed(self):
        ent = [[p, "new"] for p in (500, 520, 540, 560, 580, 50, 3000)]
        est = valuation.estimate(ent, self.v)
        self.assertEqual(est["n"], 5)                                           # 50 i 3000 odpadają
        self.assertEqual(est["median"], 540)
        # skrajne wartości nie dają próbki, gdy bez nich zostaje < 5
        self.assertIsNone(valuation.estimate([[p, "new"] for p in (500, 520, 540, 50, 3000)], self.v))

    def test_mixed_condition_fallback(self):
        ent = [[p, "new"] for p in (600, 620)] + [[p, "used"] for p in (400, 420, 440, 460)]
        est = valuation.estimate(ent, self.v)
        self.assertTrue(est["mixed"])
        self.assertEqual(est["n"], 6)
        ent = [[p, "new"] for p in (600, 620, 640, 660, 680)] + [[300, "used"]] * 6
        est = valuation.estimate(ent, self.v)
        self.assertFalse(est["mixed"])
        self.assertEqual(est["median"], 640)

    def test_ref_cap(self):
        est = valuation.estimate([[p, "new"] for p in (900, 910, 920, 930, 940)], self.v, ref_price=300)
        self.assertTrue(est["capped"])
        self.assertAlmostEqual(est["sale"], 300 * self.v["ref_cap_factor"])

    def test_profit_roi_after_shipping(self):
        est = {"sale": 450.0}
        pr = valuation.profit(250, "olx", est, self.e)
        cost = 250 + self.e["costs"]["olx"]["ship_pln"]
        self.assertAlmostEqual(pr["profit"], 450 - cost - self.v["sell_costs_pln"])
        self.assertAlmostEqual(pr["roi"], pr["profit"] / cost)
        vt = valuation.profit(250, "vinted", est, self.e)                       # opłata kupującego Vinted
        self.assertLess(vt["profit"], pr["profit"])
        rep = valuation.profit(250, "olx", est, self.e, repair_cost=40)
        self.assertAlmostEqual(rep["profit"], pr["profit"] - 40)

    def test_suspicious(self):
        self.assertTrue(valuation.suspicious(150, 500, self.e))                 # −70%
        self.assertFalse(valuation.suspicious(250, 500, self.e))                # −50%


def sample(prices, cond="new"):
    return [[p, cond] for p in prices]


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.e = cfg()
        self.cat = Catalog(self.e)
        self.state = {"alerts": {}}
        self.entries = sample((560, 580, 600, 620, 640, 660, 680, 700, 720, 740))   # mediana 650 → wycena 585

    def ev(self, o, entries=None, e=None):
        e = e or self.e
        f = {}
        p = pipeline.prepare(o, Catalog(e), f)
        a = pipeline.evaluate(p, self.entries if entries is None else entries, Catalog(e), e, self.state, f) if p else None
        return a, f

    def test_good_deal(self):
        a, f = self.ev(offer("Sony WH-1000XM4 nowe zapakowane", 280))
        self.assertIsNotNone(a)
        self.assertGreaterEqual(a["profit"], self.e["min_profit_pln"])
        self.assertGreaterEqual(a["roi"], self.e["min_roi"])
        self.assertAlmostEqual(a["sale"], 585.0)
        self.assertEqual(a["sample_n"], 10)
        self.assertFalse(a["suspicious"])
        self.assertEqual(f["wycena_ok"], 1)

    def test_filters(self):
        cases = [
            (offer("Sony WH-1000XM4 replika", 280), "wykluczone_podrobki_blokady"),
            (offer("Etui do Sony WH-1000XM4", 60), "wykluczone_akcesoria"),
            (offer("Sony WH-1000XM4 uszkodzone", 100), "wykluczone_uszkodzone"),
            (offer("Sony WH-1000XM4", 280, cond="Bardzo dobry"), "stan_nie_nowy"),
            (offer("Sony WH-1000XM4", 280, cond=None), "stan_nieznany"),
            (offer("Sony WH-1000XM4 nowe", 340), "cena_ponad_max"),                # max_buy modelu = 300
            (offer("Sony WH-1000XM4 nowe", 20), "cena_za_niska"),
            (offer("Logitech G203", 100), "bez_modelu"),
        ]
        for o, key in cases:
            a, f = self.ev(o)
            self.assertIsNone(a, o["title"])
            self.assertIn(key, f, (o["title"], f))

    def test_profit_and_roi_thresholds(self):
        a, f = self.ev(offer("Sony WH-1000XM4 nowe", 280), entries=sample((300, 310, 320, 330, 340)))
        self.assertIsNone(a)
        self.assertIn("zysk_za_maly", f)
        e = cfg()
        e["min_profit_pln"], e["min_roi"] = 10, 0.9
        a, f = self.ev(offer("Sony WH-1000XM4 nowe", 280), entries=sample((420, 430, 440, 450, 460)), e=e)
        self.assertIsNone(a)
        self.assertIn("roi_za_maly", f)

    def test_no_sample_no_alert(self):
        a, f = self.ev(offer("Sony WH-1000XM4 nowe", 280), entries=sample((600, 620, 640, 660)))
        self.assertIsNone(a)
        self.assertEqual(f["brak_probki_5_ofert"], 1)

    def test_suspiciously_cheap_is_quiet_with_warning(self):
        a, _ = self.ev(offer("Sony WH-1000XM4 nowe", 100))
        self.assertTrue(a["suspicious"])
        self.assertFalse(a["loud"])
        text = alerts.format_alert(a, self.e)
        self.assertIn("Podejrzanie tanio", text)
        self.assertIn("🔕", text)

    def test_dedupe(self):
        o = offer("Sony WH-1000XM4 nowe", 280)
        a, f = self.ev(o)
        self.assertIsNotNone(a)
        self.state["alerts"][o["key"]] = {"price": 280, "ts": 1}
        a, f = self.ev(o)
        self.assertIsNone(a)
        self.assertEqual(f["juz_wyslane"], 1)
        a, f = self.ev(offer("Sony WH-1000XM4 nowe", 250))                      # spadek ≥10% → znowu alert
        self.assertIsNotNone(a)

    def test_seller_rating_filter(self):
        e = cfg()
        e["min_seller_rating"] = 4.0
        low = offer("Sony WH-1000XM4 nowe", 280, seller={"name": "x", "rating": 3.2, "reviews": 4})
        a, f = self.ev(low, e=e)
        self.assertIsNone(a)
        self.assertIn("ocena_sprzedawcy_niska", f)

    def test_repair_mode(self):
        o = offer("DualSense dryf lewej gałki, sprawny poza tym", 60, cond="Używany")
        entries = sample((220, 230, 240, 250, 260, 270))
        a, f = self.ev(o, entries=entries)                                      # tryb wyłączony
        self.assertIsNone(a)
        self.assertIn("wykluczone_uszkodzone", f)
        e = cfg()
        e["repair_mode"]["enabled"] = True
        a, f = self.ev(o, entries=entries, e=e)
        self.assertIsNotNone(a, f)
        self.assertEqual(a["repair"]["cost_pln"], 35)
        self.assertFalse(a["loud"])
        text = alerts.format_alert(a, e)
        self.assertIn("koszt naprawy", text)
        self.assertIn("35", text)
        a, f = self.ev(offer("DualSense dryf", 150, cond="Używany"), entries=entries, e=e)   # > 50% mediany
        self.assertIsNone(a)
        self.assertIn("naprawa_za_droga", f)
        a, f = self.ev(offer("DualSense uszkodzony", 60, cond="Używany"), entries=entries, e=e)
        self.assertIn("uszkodzone_nienaprawialne", f)

    def test_loud_vs_quiet(self):
        a, _ = self.ev(offer("Sony WH-1000XM4 nowe", 280))
        self.assertTrue(a["profit"] >= self.e["loud_profit_pln"] and a["loud"])
        self.assertIn("🔴", alerts.format_alert(a, self.e))
        e = cfg()
        e["loud_profit_pln"] = 10 ** 6
        a2, _ = self.ev(offer("Sony WH-1000XM4 nowe", 280), e=e)               # próg zysku nieosiągalny
        self.assertEqual(a2["high_confidence"], a2["loud"])                     # wysoka pewność (10 ofert, stan podany)
        a3, _ = self.ev(offer("Sony WH-1000XM4 nowe", 280, cond=None, desc="nowe zapakowane"), e=e)
        self.assertFalse(a3["loud"])                                            # stan tylko z opisu → cichy
        self.assertIn("🔕", alerts.format_alert(a3, e))


class AlertFormat(unittest.TestCase):
    def test_format_fields(self):
        e = cfg()
        cat = Catalog(e)
        o = offer("Sony WH-1000XM4 <nowe>", 280, city="Gdańsk", seller={"name": "jan_k", "rating": 4.8, "reviews": 120})
        f = {}
        a = pipeline.evaluate(pipeline.prepare(o, cat, f), sample((560, 580, 600, 620, 640, 660)), cat, e, {"alerts": {}}, f)
        t = alerts.format_alert(a, e)
        for s in ("Sony WH-1000XM4", "280 zł", "Wycena", "Zysk", "ROI", "Gdańsk", "OLX Dostawa", "⭐ 4.8/5 (120 opinii)", "OLX", "nowy"):
            self.assertIn(s, t)
        self.assertIn("&lt;nowe&gt;", t)                                        # HTML escapowany
        self.assertEqual(alerts.buttons(a)[0][0][1], "https://x/olx/1")
        self.assertEqual(a["image"], "https://img/1.jpg")


class HttpLayer(unittest.TestCase):
    class Resp:
        def __init__(self, status, text="", headers=None):
            self.status_code, self.text, self.headers = status, text, headers or {}

    class Sess:
        def __init__(self, seq, robots="User-agent: *\nAllow: /\n"):
            self.seq, self.calls, self.headers, self.robots = list(seq), [], {}, robots

        def get(self, url, params=None, headers=None, timeout=None):
            self.calls.append(url)
            if url.endswith("/robots.txt"):
                return HttpLayer.Resp(200, self.robots)
            return self.seq.pop(0)

    def polite(self, seq, **kw):
        sleeps = []
        h = dict(cfg()["http"], **kw)
        return Polite(h, session=self.Sess(seq, kw.pop("robots_txt", "User-agent: *\nAllow: /\n")), sleep=sleeps.append,
                      uniform=lambda a, b: a), sleeps

    def test_ok_has_delay(self):
        p, sleeps = self.polite([self.Resp(200)])
        self.assertEqual(p.get("https://x.pl/a").status_code, 200)
        self.assertEqual(sleeps, [cfg()["http"]["delay_min_s"]])

    def test_backoff_on_429_then_ok(self):
        p, sleeps = self.polite([self.Resp(429, headers={"Retry-After": "7"}), self.Resp(200)])
        self.assertEqual(p.get("https://x.pl/a").status_code, 200)
        self.assertIn(7.0, sleeps)

    def test_blocked_after_retries(self):
        p, _ = self.polite([self.Resp(403)] * 3)
        with self.assertRaises(Blocked):
            p.get("https://x.pl/a")
        self.assertEqual(p.requests, 3)                                         # 1 + max_retries(2)

    def test_robots_disallow(self):
        sleeps = []
        p = Polite(cfg()["http"], session=self.Sess([], robots="User-agent: *\nDisallow: /api/\n"), sleep=sleeps.append,
                   uniform=lambda a, b: a)
        with self.assertRaises(Blocked):
            p.get("https://x.pl/api/v1/offers/")
        p.s.seq.append(self.Resp(200))
        self.assertEqual(p.get("https://x.pl/api/v1/offers/", robots=False).status_code, 200)   # nadpisanie per źródło

    def test_server_error(self):
        p, _ = self.polite([self.Resp(500)])
        with self.assertRaises(SourceError):
            p.get("https://x.pl/a")


class Parsers(unittest.TestCase):
    def test_vinted(self):
        s = VintedSource.__new__(VintedSource)
        s.cfg = {"domain": "www.vinted.pl"}
        o = s.parse({"id": 77, "title": "Sony WH-1000XM4", "price": {"amount": "280.0", "currency_code": "PLN"},
                     "url": "https://www.vinted.pl/items/77-x", "photo": {"url": "https://img/p.jpg"},
                     "status": "Nowy z metką", "user": {"login": "ania", "feedback_reputation": 0.96, "feedback_count": 31}})
        self.assertEqual((o["key"], o["price"], o["condition_raw"]), ("vinted:77", 280.0, "Nowy z metką"))
        self.assertEqual((o["seller"]["rating"], o["seller"]["reviews"]), (4.8, 31))
        self.assertIsNone(s.parse({"id": 1, "title": "x", "price": {"amount": "10", "currency_code": "EUR"}}))
        self.assertIsNone(s.parse({"id": 1, "title": "x", "price": "0"}))

    def test_olx(self):
        s = Olx({"base_url": "https://www.olx.pl", "limit": 50}, None)
        o = s.parse({"id": 5, "title": "Pad DualSense", "url": "https://www.olx.pl/d/oferta/x",
                     "params": [{"key": "price", "value": {"value": 199, "currency": "PLN"}},
                                {"key": "state", "value": {"key": "new"}}],
                     "location": {"city": {"name": "Łódź"}}, "photos": [{"link": "https://i/1;s={width}x{height}"}],
                     "delivery": {"rock": {"active": True}}, "user": {"name": "Marek"}})
        self.assertEqual((o["price"], o["condition_raw"], o["city"], o["shipping"]), (199.0, "new", "Łódź", "OLX Dostawa"))
        self.assertEqual(o["image"], "https://i/1;s=800x600")
        self.assertIsNone(s.parse({"id": 6, "title": "bez ceny", "params": []}))

    def test_allegro_lokalnie_html(self):
        s = AllegroLokalnie({"base_url": "https://allegrolokalnie.pl"}, None)
        ld = '<script type="application/ld+json">{"itemListElement":[{"item":{"name":"Kindle Paperwhite","url":"https://allegrolokalnie.pl/oferta/kindle-123","offers":{"price":"299.00"},"image":"https://i/k.jpg"}}]}</script>'
        out = s.parse_html(ld)
        self.assertEqual((out[0]["price"], out[0]["title"]), (299.0, "Kindle Paperwhite"))
        card = '<a href="/oferta/pad-dualsense-555"><img src="https://i/d.jpg"> Pad DualSense nowy 189,90 zł</a>'
        out = s.parse_html(card)
        self.assertEqual((out[0]["price"], out[0]["id"]), (189.9, "555"))
        self.assertEqual(s.parse_html("<html>captcha</html>"), [])


class FakeShopHttp:
    """Udaje sklepy: domena → lista produktów Shopify; inne domeny nie mają /products.json."""
    shops, calls = {}, []

    def get(self, url, params=None, headers=None, session=None, robots=None):
        dom = url.split("/")[2]
        FakeShopHttp.calls.append((dom, (params or {}).get("page")))
        if dom == "blocked.pl":
            raise Blocked("HTTP 403")
        if dom not in FakeShopHttp.shops:
            raise SourceError("HTTP 404")
        items = FakeShopHttp.shops[dom]
        page = (params or {}).get("page", 1)
        return types.SimpleNamespace(status_code=200, json=lambda: {"products": items if page == 1 else []})


def shop_product(i, title, vendor, price, avail=True):
    return {"id": i, "title": title, "vendor": vendor, "handle": f"p{i}", "product_type": "Headphones", "tags": "audio, sony",
            "images": [{"src": f"https://img/{i}.jpg"}], "variants": [{"price": str(price), "available": avail}]}


class Shops(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "pl.txt").write_text("# komentarz\nsklep.pl\nblocked.pl\nnieshopify.pl\n", encoding="utf-8")
        (self.tmp / "eu.txt").write_text("shop.de\nbrit.co.uk\nsklep.pl\n", encoding="utf-8")
        self.e = cfg()
        self.s = self.e["shops"]
        self.s["candidates_files"] = {"pl": "pl.txt", "eu": "eu.txt"}
        self.maincfg = json.loads((scanner.ROOT / "config.json").read_text(encoding="utf-8"))
        FakeShopHttp.calls = []
        FakeShopHttp.shops = {"sklep.pl": [shop_product(1, "Sony WH-1000XM4 czarne", "Sony", 299),
                                           shop_product(2, "Nauszniki do Sony WH-1000XM4", "Sony", 49),
                                           shop_product(3, "Sony WH-1000XM4 srebrne", "Sony", 299, avail=False),
                                           shop_product(4, "Dron DJI Mini", "DJI", 2999)],
                              "shop.de": [shop_product(5, "Sony WH-1000XM4", "Sony", 60)],      # EUR
                              "brit.co.uk": [shop_product(6, "Sony WH-1000XM4", "Sony", 60)]}   # GBP → pomijany
        self.sc = ShopScanner(self.s, self.e["http"], self.maincfg, self.tmp, polite_factory=FakeShopHttp)
        self.state = {"shopinfo": {}}

    def test_candidates_and_regions(self):
        c = self.sc.candidates()
        self.assertEqual(c["sklep.pl"], "pl")
        self.assertEqual(c["shop.de"], "eu")
        self.assertEqual(c["brit.co.uk"], "eu")
        self.assertNotIn("# komentarz", c)

    def test_discover_once_and_flags_blocked(self):
        found = self.sc.discover(self.state, 1000)
        self.assertEqual(sorted(found), ["brit.co.uk", "shop.de", "sklep.pl"])
        info = self.state["shopinfo"]
        self.assertFalse(info["nieshopify.pl"]["ok"])
        self.assertIn("blokada", info["blocked.pl"]["why"])
        n = len(FakeShopHttp.calls)
        self.assertEqual(self.sc.discover(self.state, 2000), [])                  # nic nowego → zero zapytań
        self.assertEqual(len(FakeShopHttp.calls), n)
        self.sc.discover(self.state, 1000 + self.s["retest_days"] * 86400 + 1)    # po retest_days ponowny test niedziałających
        self.assertGreater(len(FakeShopHttp.calls), n)

    def test_scan_offers(self):
        self.sc.discover(self.state, 1000)
        offers = self.sc.scan(self.state, 1000, {"PLN": 1.0, "EUR": 4.25, "GBP": 5.0})
        by = {o["id"]: o for o in offers}
        self.assertEqual(set(by), {"sklep.pl:1", "sklep.pl:2", "shop.de:5"})      # niedostępne, drogi dron i GBP odpadają
        self.assertEqual(by["sklep.pl:1"]["source"], "sklep_pl")
        self.assertEqual(by["shop.de:5"]["source"], "sklep_eu")
        self.assertAlmostEqual(by["shop.de:5"]["price"], 255.0)                   # 60 EUR × 4,25
        self.assertEqual(by["sklep.pl:1"]["url"], "https://sklep.pl/products/p1")
        self.assertEqual(by["sklep.pl:1"]["condition_raw"], "nowy")
        st = self.state["shopstat"]
        self.assertEqual((st["working"], st["scanned"]), (3, 3))

    def test_failing_shop_goes_to_cooldown(self):
        self.sc.discover(self.state, 1000)
        FakeShopHttp.shops.pop("shop.de")
        for k in range(self.s["fails_before_cooldown"]):
            self.sc.scan(self.state, 1000 + k, {"PLN": 1.0, "EUR": 4.25})
        self.assertIn("shop.de", self.state["shopstat"]["failed"])
        n = len(FakeShopHttp.calls)
        self.sc.scan(self.state, 2000, {"PLN": 1.0, "EUR": 4.25})
        self.assertNotIn("shop.de", [d for d, _ in FakeShopHttp.calls[n:]])         # w okresie ochłodzenia pomijany

    def test_shop_offer_through_pipeline(self):
        self.sc.discover(self.state, 1000)
        offers = self.sc.scan(self.state, 1000, {"PLN": 1.0, "EUR": 4.25})
        cat, f, st = Catalog(self.e), {}, {"alerts": {}}
        res = {}
        for o in offers:
            p = pipeline.prepare(o, cat, f)
            if p:
                res[o["id"]] = pipeline.evaluate(p, sample((560, 580, 600, 620, 640, 660)), cat, self.e, st, f)
        self.assertIsNone(res.get("sklep.pl:2"))                                    # akcesorium odpada w prepare
        self.assertEqual(f["wykluczone_akcesoria"], 1)
        a = res["sklep.pl:1"]                                                      # 299 zł → wycena ~558 zł
        self.assertIsNotNone(a)
        self.assertEqual(a["source"], "sklep_pl")
        self.assertIn("sklep (PL)", alerts.format_alert(a, self.e))
        self.assertIsNotNone(res["shop.de:5"])                                       # EU: 255 zł + wysyłka 45 zł


class FakeSource:
    """Źródło z gotową listą ofert na model (id modelu → oferty) albo blokadą."""
    data, blocked = {}, set()

    def __init__(self, scfg, http, vstate=None):
        self.cfg = scfg
        self.name = scfg["name"]

    def fetch(self, model):
        if self.name in FakeSource.blocked:
            raise Blocked("HTTP 403")
        return [dict(o) for o in FakeSource.data.get(self.name, {}).get(model["id"], [])]


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.e = cfg()
        self.e["http"]["block_after"] = 2
        self.e["shops"]["enabled"] = False
        self.e["sources"] = {"vinted": {"enabled": True, "name": "vinted", "queries_per_run": 99},
                             "olx": {"enabled": True, "name": "olx", "queries_per_run": 99},
                             "allegro_lokalnie": {"enabled": True, "name": "allegro_lokalnie", "queries_per_run": 99}}
        xm4 = [offer(f"Sony WH-1000XM4 nowe {i}", p, source="vinted", oid=f"v{i}", cond="Nowy z metką")
               for i, p in enumerate((560, 580, 600, 620, 640, 660, 680))]
        deal = offer("Sony WH-1000XM4 nowe zapakowane", 270, source="olx", oid="d1")
        junk = offer("Sony WH-1000XM4 replika", 150, source="olx", oid="d2")
        FakeSource.data = {"vinted": {"sony-wh-1000xm4": xm4}, "olx": {"sony-wh-1000xm4": [deal, junk]}}
        FakeSource.blocked = {"allegro_lokalnie"}
        cfg_all = {"electronics": self.e}
        self.sent = []
        self.patches = [
            mock.patch.object(bot.scanner, "load_json", lambda p, d: cfg_all if Path(p).name == "config.json" else _load(p, d)),
            mock.patch.object(bot, "REGISTRY", {"vinted": FakeSource, "olx": FakeSource, "allegro_lokalnie": FakeSource}),
            mock.patch.object(bot.Tg, "send", lambda s, text, photo=None, buttons=None, silent=False: (self.sent.append((text, silent)), True)[1]),
        ]
        for p in self.patches:
            p.start()
        self.args = types.SimpleNamespace(state=str(self.tmp / "s.json"), dry_run=True, no_save=False, no_summary=False)

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_run_alert_dedupe_and_report(self):
        out = bot.run(self.args)
        self.assertEqual(out["sent"], 1)
        text, silent = self.sent[0]
        self.assertIn("Sony WH-1000XM4 nowe zapakowane", text)
        self.assertNotIn("replika", " ".join(t for t, _ in self.sent[:1]))
        self.assertFalse(silent)                                                # głośny
        st = out["state"]
        self.assertEqual(st["last_funnel"]["wykluczone_podrobki_blokady"], 1)
        self.assertGreaterEqual(st["last_funnel"]["alert_glosny"], 1)
        report = next(t for t, _ in self.sent if "raport dzienny" in t)
        self.assertIn("Allegro Lokalnie: BLOKADA", report)                      # ostrzeżenie zamiast wywrotki
        self.assertIn("Top 5", report)
        self.assertIn("Vinted: działa", report)
        self.assertIn("przeskanowanych ofert: 9", report)                       # 7 Vinted + 2 OLX
        # drugi przebieg: ta sama oferta nie wraca (dedup), źródło zablokowane jest w okresie ochłodzenia
        self.sent.clear()
        out2 = bot.run(self.args)
        self.assertEqual(out2["sent"], 0)
        self.assertEqual(out2["state"]["last_funnel"].get("juz_wyslane"), 1)

    def test_technical_errors_stop_source_and_cooldown(self):
        class Dead(FakeSource):
            calls = 0
            def fetch(self, model):
                Dead.calls += 1
                raise SourceError("połączenie: Timeout")
        with mock.patch.object(bot, "REGISTRY", {"vinted": Dead, "olx": FakeSource, "allegro_lokalnie": FakeSource}):
            FakeSource.blocked = set()
            out = bot.run(self.args)
        self.assertEqual(Dead.calls, self.e["http"]["block_after"])            # nie męczymy martwego źródła
        self.assertGreater(out["state"]["sources"]["vinted"]["skip_until"], 0)
        self.assertEqual(out["state"]["sources"]["vinted"]["blocked_runs"], 1)
        self.assertIn("olx", out["state"]["comps"]["sony-wh-1000xm4"])          # reszta źródeł działa dalej

    def test_shops_hourly_interval(self):
        self.e["shops"]["enabled"] = True
        calls = []
        class FakeScanner:
            def __init__(s, *a, **k): pass
            def discover(s, state, ts): return ["x.pl"]
            def scan(s, state, ts, rates):
                calls.append(ts)
                state["shopstat"] = {"total": 1, "working": 1, "scanned": 1, "failed": [], "products": 5, "ts": ts}
                return [offer("Sony WH-1000XM4 sklep", 250, source="sklep_pl", oid="x.pl:1", cond="nowy")]
        with mock.patch.object(bot, "ShopScanner", FakeScanner), mock.patch.object(bot.scanner, "get_rates", lambda c: {"PLN": 1.0}), \
                mock.patch.object(bot.time, "time", lambda: 10_000_000):
            out = bot.run(self.args)
            self.assertEqual(len(calls), 1)
            self.assertEqual(out["state"]["shops_last"], 10_000_000)
            bot.run(self.args)                                                        # to samo „teraz” → za wcześnie
            self.assertEqual(len(calls), 1)
        with mock.patch.object(bot, "ShopScanner", FakeScanner), mock.patch.object(bot.scanner, "get_rates", lambda c: {"PLN": 1.0}), \
                mock.patch.object(bot.time, "time", lambda: 10_000_000 + 3600):
            bot.run(self.args)
        self.assertEqual(len(calls), 2)                                               # po godzinie znowu

    def test_pause_and_commands(self):
        st = bot.load_estate(self.args.state)
        st["paused"] = True
        bot.save_estate(self.args.state, st)
        out = bot.run(self.args)
        self.assertEqual(out["sent"], 0)
        self.assertEqual(out["state"]["last_scan"], 0)
        tg = types.SimpleNamespace(dry=False, token="t", chat="42", sent=[])
        tg.send = lambda text, **kw: tg.sent.append(text) or True
        upd = {"result": [{"update_id": 7, "message": {"chat": {"id": 42}, "text": "/start"}},
                          {"update_id": 8, "message": {"chat": {"id": 42}, "text": "/status"}},
                          {"update_id": 9, "message": {"chat": {"id": 99}, "text": "/pauza"}},       # obcy czat – ignoruj
                          {"update_id": 10, "message": {"chat": {"id": 42}, "text": "/modele@bot"}}]}
        resp = types.SimpleNamespace(status_code=200, json=lambda: upd)
        with mock.patch.object(bot.scanner, "tg_call", lambda *a, **k: resp):
            self.assertTrue(bot.process_commands(st, self.e, tg))
        self.assertFalse(st["paused"])
        self.assertEqual(st["tg_offset"], 11)
        self.assertTrue(any("Elektronika – status" in t for t in tg.sent))
        self.assertTrue(any("Sony WH-1000XM4" in t for t in tg.sent))
        with mock.patch.object(bot.scanner, "tg_call", lambda *a, **k: types.SimpleNamespace(
                status_code=200, json=lambda: {"result": [{"update_id": 11, "message": {"chat": {"id": 42}, "text": "/pauza"}}]})):
            bot.process_commands(st, self.e, tg)
        self.assertTrue(st["paused"])

    def test_separate_chat_never_falls_back(self):
        env = {"TELEGRAM_BOT_TOKEN": "tok", "TELEGRAM_CHAT_ID": "main-chat"}
        with mock.patch.dict(bot.os.environ, env, clear=True):
            self.assertTrue(bot.Tg().dry)                                       # brak ELEKTRONIKA_TELEGRAM_CHAT_ID → tryb suchy
        env["ELEKTRONIKA_TELEGRAM_CHAT_ID"] = "elec-chat"
        with mock.patch.dict(bot.os.environ, env, clear=True):
            t = bot.Tg()
            self.assertFalse(t.dry)
            self.assertEqual(t.chat, "elec-chat")


def _load(p, d):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


if __name__ == "__main__":
    unittest.main()

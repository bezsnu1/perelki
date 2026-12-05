import json, sys, tempfile, unittest, types
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import scanner


class Resp:
    def __init__(self, data, status=200, text=None):
        self._d, self.status_code = data, status
        self.text = text if text is not None else json.dumps(data)
    def json(self):
        if self._d is None:
            raise ValueError
        return self._d


def prod(i, title, vendor, price, cmp_, avail=True, size="M"):
    return {"id": i, "title": title, "vendor": vendor, "handle": f"p{i}", "product_type": "Jackets",
            "images": [{"src": f"https://img/{i}.jpg"}],
            "variants": [{"price": str(price), "compare_at_price": str(cmp_) if cmp_ else None,
                          "available": avail, "option1": size, "title": size}]}


SHOP = [
    prod(1, "Carhartt WIP Detroit Jacket", "Carhartt WIP", 25, 200),        # 80% off, dobra perełka
    prod(2, "Nike Air Max 90", "Nike", 90, 100),                              # 10% off -> nie
    prod(3, "Unknown Brand Coat", "NoName", 10, 100),                         # brak marki -> nie
    prod(4, "Carhartt WIP Socks 2pack", "Carhartt WIP", 5, 30),               # wykluczone
    prod(5, "Stone Island Hoodie", "Stone Island", 20, 400),                  # 95% off, błąd cenowy
    prod(6, "Lacoste Polo", "Lacoste", 20, 100, avail=False),                 # brak na stanie
    prod(7, "Levi's 501 Jeans", "Levi's", 30, 100),                           # 70% off ale Vinted tanie
]

VINTED_ITEMS = {
    "carhartt": [{"title": "Carhartt WIP Detroit jacket", "brand_title": "Carhartt", "price": {"amount": str(p)}}
                 for p in (300, 320, 350, 280, 400, 310)],
    "stone": [{"title": "Stone Island hoodie", "brand_title": "Stone Island", "price": str(p)}
              for p in (500, 600, 550, 700, 650)],
    "levi": [{"title": "Levi's 501", "brand_title": "Levi's", "price": str(p)} for p in (50, 60, 55, 45, 52)],
}


class FakeSession:
    headers = {}
    def __init__(self): self.headers = {}
    def get(self, url, params=None, **kw):
        if "api/v2/catalog" in url:
            q = params["search_text"].lower()
            for k, v in VINTED_ITEMS.items():
                if k in q:
                    return Resp({"items": v})
            return Resp({"items": []})
        return Resp(None, text="<html></html>")


def fake_http_get(url, params=None, **kw):
    if url.endswith("/products.json") and "shop.test" in url:
        page = (params or {}).get("page", 1)
        return Resp({"products": SHOP if page == 1 else []})
    if "broken.test" in url:
        return Resp(None, status=403)
    if "frankfurter" in url:
        return Resp({"rates": {"EUR": 0.235}})
    if "feed.test" in url:
        return Resp(None, text="""<rss><channel>
          <item><title>BŁĄD CENOWY Nike Air Force 1 za 49 zł</title><link>https://x/1</link><description>super</description></item>
          <item><title>Zegarek Casio</title><link>https://x/2</link><description>błąd cenowy</description></item>
          <item><title>Adidas Samba -75% w outlecie</title><link>https://x/3</link><description></description></item>
          </channel></rss>""")
    return Resp(None, status=404)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg_orig = scanner.load_json
        cfg = json.loads((scanner.ROOT / "config.json").read_text())
        cfg["feeds"] = [{"name": "Test", "url": "https://feed.test/rss"}]
        self.cfg = cfg
        shops = [{"domain": "shop.test", "currency": "EUR"}, {"domain": "broken.test", "currency": "EUR"}]
        def loader(path, default):
            p = Path(path)
            if p.name == "config.json": return cfg
            if p.name == "shops.json": return shops
            return self.cfg_orig(path, default)
        self.patches = [mock.patch.object(scanner, "load_json", loader),
                        mock.patch.object(scanner, "http_get", fake_http_get),
                        mock.patch.object(scanner.requests, "Session", FakeSession),
                        mock.patch.object(scanner.time, "sleep", lambda s: None),
                        mock.patch.object(scanner, "ROOT", Path(self.tmp))]
        for p in self.patches: p.start()
        self.sent = []
        self.silent = []
        self.patches.append(mock.patch.object(scanner, "notify", lambda text, photo=None, buttons=None, dry=False, silent=False: (self.sent.append(text), self.silent.append(silent)) and True))
        self.patches[-1].start()
        self.args = types.SimpleNamespace(state=str(Path(self.tmp) / "state.json"), dry_run=True, no_rss=False,
                                          no_save=False, no_summary=True)

    def tearDown(self):
        for p in self.patches: p.stop()

    def test_end_to_end(self):
        out = scanner.run(self.args)
        titles = " ".join(self.sent)
        self.assertIn("Carhartt WIP Detroit Jacket", titles)       # perełka
        self.assertIn("Stone Island Hoodie", titles)               # błąd cenowy
        self.assertIn("BŁĄD CENOWY?", titles)
        self.assertNotIn("Levi's 501", titles)                     # za mały zysk
        self.assertNotIn("Socks", titles)
        self.assertNotIn("Lacoste", titles)                        # niedostępne
        self.assertNotIn("Unknown Brand", titles)
        self.assertNotIn("Nike Air Max", titles)                   # mały rabat
        self.assertIn("Nike Air Force 1", titles)                  # RSS błąd cenowy
        self.assertIn("Adidas Samba", titles)                      # RSS duża przecena
        self.assertNotIn("Casio", titles)                          # RSS bez marki
        self.assertEqual(len(out["alerts"]), 2)

    def test_dedupe_and_price_drop(self):
        scanner.run(self.args)
        n = len(self.sent)
        scanner.run(self.args)                                       # drugi skan: bez duplikatów produktów
        shop_alerts_second = [t for t in self.sent[n:] if "Perełka" in t or "BŁĄD CENOWY?" in t]
        self.assertEqual(shop_alerts_second, [])
        # spadek ceny o >50% na produkcie bez rabatu compare_at
        SHOP.append(prod(8, "Ralph Lauren Cashmere Sweater", "Ralph Lauren", 200, None))
        VINTED_ITEMS["ralph"] = [{"title": "Ralph Lauren sweater", "brand_title": "Ralph Lauren", "price": str(p)} for p in (400, 420, 380, 450, 390)]
        scanner.run(self.args)                                       # zapisuje cenę 200
        SHOP[-1] = prod(8, "Ralph Lauren Cashmere Sweater", "Ralph Lauren", 30, None)
        m = len(self.sent)
        scanner.run(self.args)
        self.assertTrue(any("Ralph Lauren Cashmere" in t and "Spadek" in t for t in self.sent[m:]))
        SHOP.pop(); VINTED_ITEMS.pop("ralph")

    def test_vinted_down_fallback(self):
        with mock.patch.object(scanner.Vinted, "_init", lambda s: False):
            out = scanner.run(self.args)
        texts = " ".join(self.sent)
        self.assertIn("Stone Island Hoodie", texts)                # 95% off -> bez wyceny
        self.assertIn("Brak danych z Vinted", texts)
        self.assertIn("Orientacyjna wartość", texts)
        self.assertNotIn("Levi's 501", texts)

    def test_build_query(self):
        q = scanner.Vinted.build_query({"title": "Carhartt WIP Men's Detroit Jacket SS24 (Black)", "brand": "Carhartt"})
        self.assertEqual(q, "Carhartt wip detroit jacket black")

    def test_failed_shop_is_tracked(self):
        out = scanner.run(self.args)
        self.assertEqual(out["state"]["shops"]["broken.test"]["fails"], 1)
        self.assertEqual(out["state"]["shops"]["shop.test"]["fails"], 0)


if __name__ == "__main__":
    unittest.main()


class DiscoveryTest(unittest.TestCase):
    def test_discovery_adds_working_shops(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "candidates.txt").write_text("# komentarz\nok.test\nbad.test\n")
        def http(url, params=None, **kw):
            if "ok.test/products.json" in url: return Resp({"products": [{"id": 1}]})
            if "ok.test/meta.json" in url: return Resp({"currency": "GBP"})
            return Resp(None, status=404)
        st = scanner.load_state(str(tmp / "s.json"))
        with mock.patch.object(scanner, "ROOT", tmp), mock.patch.object(scanner, "http_get", http), \
             mock.patch.object(scanner, "load_json", lambda p, d: [] if "shops" in str(p) else d):
            n = scanner.discover_shops({"discover_per_run": 10}, st)
        self.assertEqual(n, 1)
        self.assertEqual(st["extra_shops"], [{"domain": "ok.test", "currency": "GBP"}])
        self.assertEqual(sorted(st["tested"]), ["bad.test", "ok.test"])


class VintedFallbackTest(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
        self.state = scanner.load_state(str(Path(tempfile.mkdtemp()) / "s.json"))
        self.offer = {"title": "Adidas Bike Short Tight Black XS", "brand": "Adidas", "type": "Shorts"}

    def make(self, handler):
        v = scanner.Vinted(self.cfg, self.state)
        sess = types.SimpleNamespace(headers={}, get=handler)
        v.s = sess
        return v

    def test_broader_query_is_used_when_exact_has_no_results(self):
        seen = []
        def handler(url, params=None, **kw):
            if "api/v2" not in url:
                return Resp(None, text="ok")
            seen.append(params["search_text"])
            if len(params["search_text"].split()) > 3:
                return Resp({"items": []})
            return Resp({"items": [{"title": "Adidas shorts", "brand_title": "Adidas", "price": {"amount": str(p)}}
                                   for p in (40, 45, 50, 55, 60, 65)]})
        v = self.make(handler)
        with mock.patch.object(scanner.time, "sleep", lambda s: None):
            est = v.comps(self.offer)
        self.assertIsNotNone(est)
        self.assertEqual(est[3], 1)                       # poziom „przybliżone"
        self.assertGreater(len(seen), 1)
        self.assertEqual(v.stats["ok"], len(seen))

    def test_retries_after_401_and_counts_errors(self):
        calls = {"n": 0}
        def handler(url, params=None, **kw):
            if "api/v2" not in url:
                return Resp(None, text="ok")
            calls["n"] += 1
            if calls["n"] == 1:
                return Resp(None, status=401)
            return Resp({"items": [{"title": "Adidas", "brand_title": "Adidas", "price": str(p)} for p in range(40, 100, 10)]})
        v = self.make(handler)
        with mock.patch.object(scanner.time, "sleep", lambda s: None):
            self.assertIsNotNone(v.comps(self.offer))
        self.assertEqual(calls["n"], 2)
        # trwały błąd 403 -> None i licznik błędów
        v2 = self.make(lambda url, params=None, **kw: Resp(None, status=403) if "api/v2" in url else Resp(None, text="ok"))
        self.state["vinted"].clear()
        with mock.patch.object(scanner.time, "sleep", lambda s: None):
            self.assertIsNone(v2.comps(self.offer))
        self.assertGreaterEqual(v2.stats["err"], 1)
        self.assertEqual(v2.stats["last"], 403)


class SizeFilterTest(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
        self.bre = scanner.brand_pattern(self.cfg["brands"])
        self.shop = {"domain": "shop.test", "currency": "EUR"}

    def test_size_ok(self):
        ok = lambda x: scanner.size_ok(x, self.cfg)
        for good in ("M", "L", "XL", "s", "EU 42", "42 2/3", "W32 L32", "32/32", "US 10.5", "One Size", "M / Regular"):
            self.assertTrue(ok(good), good)
        for bad in ("XS", "XXL", "2XL", "EU 50", "52", "US 15", "3XL"):
            self.assertFalse(ok(bad), bad)

    def test_cheapest_allowed_variant_is_used(self):
        p = {"id": 1, "title": "Carhartt WIP Jacket", "vendor": "Carhartt", "handle": "j", "options": [
                {"name": "Color", "position": 1}, {"name": "Size", "position": 2}],
             "variants": [
                {"price": "10", "compare_at_price": "100", "available": True, "option1": "Black", "option2": "XS"},
                {"price": "20", "compare_at_price": "100", "available": True, "option1": "Black", "option2": "M"},
                {"price": "15", "compare_at_price": "100", "available": False, "option1": "Black", "option2": "L"}]}
        o = scanner.parse_offer(p, self.shop, self.cfg, {"EUR": 4.25}, self.bre)
        self.assertEqual(o["price"], 20.0)           # XS (10) odrzucone, L niedostępne
        self.assertEqual(o["sizes"], ["M"])
        p["variants"] = [p["variants"][0]]           # tylko XS -> brak oferty
        self.assertIsNone(scanner.parse_offer(p, self.shop, self.cfg, {"EUR": 4.25}, self.bre))
        self.cfg["sizes"]["enabled"] = False         # filtr wyłączony -> XS wraca
        self.assertIsNotNone(scanner.parse_offer(p, self.shop, self.cfg, {"EUR": 4.25}, self.bre))


class LoudQuietTest(Tests):
    def test_levels(self):
        SHOP.append(prod(9, "Gant Rugger Sweater", "Gant", 20, 100))
        VINTED_ITEMS["gant"] = [{"title": "Gant sweater", "brand_title": "Gant", "price": str(p)}
                                for p in (225, 230, 235, 240, 245, 250)]
        try:
            scanner.run(self.args)
        finally:
            SHOP.pop(); VINTED_ITEMS.pop("gant")
        by_text = dict(zip(self.sent, self.silent))
        gant = [t for t in by_text if "Gant Rugger" in t][0]
        stone = [t for t in by_text if "Stone Island" in t][0]
        self.assertTrue(by_text[gant])                 # zysk ~70 zł, bez błędu -> cichy
        self.assertIn("Perełka", gant)
        self.assertFalse(by_text[stone])               # błąd cenowy -> głośny
        rss_err = [t for t in by_text if "Nike Air Force" in t][0]
        rss_big = [t for t in by_text if "Adidas Samba" in t][0]
        self.assertFalse(by_text[rss_err])             # RSS błąd cenowy -> głośny
        self.assertTrue(by_text[rss_big])              # RSS duża przecena -> cichy


class ShippingTest(unittest.TestCase):
    def test_regions(self):
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
        bre = scanner.brand_pattern(cfg["brands"])
        p = prod(1, "Nike Hoodie", "Nike", 100, 300)
        rates = {"PLN": 1, "EUR": 4.0, "GBP": 5.0}
        pl = scanner.parse_offer(p, {"domain": "a.pl", "currency": "PLN"}, cfg, rates, bre)
        eu = scanner.parse_offer(p, {"domain": "a.de", "currency": "EUR"}, cfg, rates, bre)
        uk = scanner.parse_offer(p, {"domain": "a.uk", "currency": "GBP"}, cfg, rates, bre)
        self.assertEqual((pl["region"], pl["ship_pln"], pl["landed_pln"]), ("PL", 15, 100))
        self.assertEqual((eu["region"], eu["ship_pln"], eu["landed_pln"]), ("EU", 45, 400))
        self.assertEqual(uk["region"], "NON_EU")
        self.assertAlmostEqual(uk["landed_pln"], 100 * 5 * 1.23)
        self.assertEqual(uk["ship_pln"], 70)
        own = scanner.parse_offer(p, {"domain": "a.de", "currency": "EUR", "ship_pln": 0}, cfg, rates, bre)
        self.assertEqual(own["ship_pln"], 0)               # nadpisanie per sklep (np. darmowa dostawa)


class CurrencyGuessTest(unittest.TestCase):
    def test_guess(self):
        g = scanner.guess_currency
        self.assertEqual((g("www.sklep.pl"), g("shop.co.uk"), g("shop.de"), g("x.cz")), ("PLN", "GBP", "EUR", "CZK"))
        self.assertEqual((g("www.sportsdirect.com"), g("flannels.com"), g("www.boozt.com")), ("GBP", "GBP", "EUR"))


class LoopTest(unittest.TestCase):
    def args(self, **kw):
        base = dict(state="x", dry_run=True, no_rss=False, no_save=True, no_summary=True, interval=15, max_minutes=60)
        base.update(kw)
        return types.SimpleNamespace(**base)

    def test_loop_stops_on_time_limit_and_survives_errors(self):
        calls = []
        clock = {"t": 0.0}
        def fake_run(a):
            calls.append(1)
            clock["t"] += 100
            if len(calls) == 2:
                raise RuntimeError("boom")
        def fake_sleep(s): clock["t"] += s
        with mock.patch.object(scanner, "run", fake_run), mock.patch.object(scanner.time, "sleep", fake_sleep), \
             mock.patch.object(scanner.time, "time", lambda: clock["t"]), \
             mock.patch.object(scanner, "git_out", lambda *a: ""):
            n = scanner.loop(self.args())
        self.assertGreaterEqual(n, 3)                      # błąd w 2. skanie nie przerwał pętli
        self.assertLessEqual(clock["t"], 60 * 60)          # nie przekracza limitu

    def test_loop_stops_when_new_code_is_pushed(self):
        calls = []
        with mock.patch.object(scanner, "run", lambda a: calls.append(1)), \
             mock.patch.object(scanner.time, "sleep", lambda s: None), \
             mock.patch.object(scanner, "git_out", lambda *a: "abc123" if a[0] == "rev-parse" else "def456\trefs/heads/main"):
            n = scanner.loop(self.args(max_minutes=600))
        self.assertEqual(n, 1)


class FixCurrencyTest(unittest.TestCase):
    def test_pl_domain_forced_to_pln(self):
        cfg = {"currency_overrides": {"skstore.eu": "PLN"}}
        self.assertEqual(scanner.fix_currency({"domain": "www.peeker.pl", "currency": "EUR"}, cfg)["currency"], "PLN")
        self.assertEqual(scanner.fix_currency({"domain": "skstore.eu", "currency": "EUR"}, cfg)["currency"], "PLN")
        self.assertEqual(scanner.fix_currency({"domain": "www.bstn.com", "currency": "EUR"}, cfg)["currency"], "EUR")
        self.assertEqual(scanner.fix_currency({"domain": "sportsdirect.com", "currency": "EUR"}, cfg)["currency"], "GBP")

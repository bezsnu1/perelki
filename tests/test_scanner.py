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
        cfg["clothes_max_price_pln"], cfg["shoes_max_price_pln"] = 300, 400       # testy nie zależą od progów użytkownika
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
        self.assertIn("MOŻLIWY BŁĄD CENOWY", titles)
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
        shop_alerts_second = [t for t in self.sent[n:] if "Perełka" in t or "MOŻLIWY BŁĄD CENOWY" in t]
        self.assertEqual(shop_alerts_second, [])
        # spadek ceny o >50% na produkcie bez rabatu compare_at
        SHOP.append(prod(8, "Ralph Lauren Cashmere Sweater", "Ralph Lauren", 200, None))
        VINTED_ITEMS["ralph"] = [{"title": "Ralph Lauren sweater", "brand_title": "Ralph Lauren", "price": str(p)} for p in (400, 420, 380, 450, 390)]
        scanner.run(self.args)                                       # zapisuje cenę 200
        SHOP[-1] = prod(8, "Ralph Lauren Cashmere Sweater", "Ralph Lauren", 30, None)
        m = len(self.sent)
        scanner.run(self.args)
        self.assertTrue(any("Ralph Lauren Cashmere" in t and ("spadła o" in t or "najwyższej ceny" in t) for t in self.sent[m:]))
        SHOP.pop(); VINTED_ITEMS.pop("ralph")

    def test_vinted_down_fallback(self):
        with mock.patch.object(scanner.Vinted, "_init", lambda s: False):
            out = scanner.run(self.args)
        texts = " ".join(self.sent)
        self.assertIn("Stone Island Hoodie", texts)                # 95% off -> bez wyceny
        self.assertIn("(szacunek)", texts)                          # wycena z ceny katalogowej × współczynnik marki
        self.assertNotIn("Orientacyjna wartość", texts)
        self.assertNotIn("<b>Levi&#x27;s 501", texts)               # 70% wg sklepu, ale szacowany zysk ujemny -> odrzucone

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
        base = dict(state="x", dry_run=True, no_rss=False, no_save=True, no_summary=True, interval=15, max_minutes=60, full_every=3)
        base.update(kw)
        return types.SimpleNamespace(**base)

    def test_loop_stops_on_time_limit_and_survives_errors(self):
        calls = []
        clock = {"t": 0.0}
        def fake_run(a, full=True):
            calls.append(full)
            clock["t"] += 100
            if len(calls) == 2:
                raise RuntimeError("boom")
        def fake_sleep(s): clock["t"] += s
        with mock.patch.object(scanner, "run", fake_run), mock.patch.object(scanner.time, "sleep", fake_sleep), \
             mock.patch.object(scanner.time, "time", lambda: clock["t"]), \
             mock.patch.object(scanner, "git_out", lambda *a: ""):
            n = scanner.loop(self.args())
        self.assertGreaterEqual(n, 3)                      # błąd w 2. skanie nie przerwał pętli
        self.assertEqual(calls[:4], [True, False, False, True])   # co 3-ci skan pełny
        self.assertLessEqual(clock["t"], 60 * 60)          # nie przekracza limitu

    def test_loop_stops_when_new_code_is_pushed(self):
        calls = []
        with mock.patch.object(scanner, "run", lambda a, full=True: calls.append(full)), \
             mock.patch.object(scanner.time, "sleep", lambda s: None), \
             mock.patch.object(scanner, "git_out", lambda *a: "abc123" if a[0] == "rev-parse" else "def456\trefs/heads/main"):
            n = scanner.loop(self.args(max_minutes=600))
        self.assertEqual(n, 1)


class CounterfeitTest(unittest.TestCase):
    def test_counterfeit_keywords_present(self):
        cfg = json.loads((scanner.ROOT / "config.json").read_text())
        for w in ("replica", "fake", "bootleg", "podróbka"):
            self.assertIn(w, cfg["exclude_keywords"])


class V2Test(Tests):
    """Lekki skan, pick_hot i automatyczne wykrywanie błędnej waluty."""
    def test_light_scan_only_hot_shops_and_no_state_counters(self):
        scanner.run(self.args)                                        # pełny: uczy się liczby produktów
        st = scanner.load_state(self.args.state)
        self.assertEqual(st["shops"]["shop.test"]["count"], 7)
        hot = scanner.pick_hot([{"domain": "shop.test"}, {"domain": "broken.test"}], st, self.cfg)
        self.assertEqual([x["domain"] for x in hot], ["shop.test"])   # broken.test nie ma count
        n = len(self.sent)
        out = scanner.run(self.args, full=False)
        self.assertFalse(out["full"])
        self.assertEqual([t for t in self.sent[n:] if "Stone Island" in t], [])   # duplikaty wyciszone
        self.assertEqual(out["state"]["shops"]["broken.test"]["fails"], 1)       # lekki skan nie liczy błędów

    def test_currency_issues_detects_wrong_currency(self):
        rates = {"PLN": 1.0, "EUR": 4.25, "GBP": 5.0}
        index = {}
        for i in range(8):
            reg = 100 + i
            index["k%d" % i] = [("a.test", 10, reg, "EU"), ("b.test", 10, reg, "EU"), ("c.test", 10, reg, "EU"),
                                ("bad.test", 10, reg * 4.25, "EU")]      # PLN potraktowane jak EUR
        out = scanner.currency_issues(index, {d: "EUR" for d in ("a.test", "b.test", "c.test", "bad.test")}, rates, self.cfg)
        self.assertIn("bad.test", out)
        self.assertNotIn("a.test", out)


class FixCurrencyTest(unittest.TestCase):
    def test_pl_domain_forced_to_pln(self):
        cfg = {"currency_overrides": {"skstore.eu": "PLN"}}
        self.assertEqual(scanner.fix_currency({"domain": "www.peeker.pl", "currency": "EUR"}, cfg)["currency"], "PLN")
        self.assertEqual(scanner.fix_currency({"domain": "skstore.eu", "currency": "EUR"}, cfg)["currency"], "PLN")
        self.assertEqual(scanner.fix_currency({"domain": "www.bstn.com", "currency": "EUR"}, cfg)["currency"], "EUR")
        self.assertEqual(scanner.fix_currency({"domain": "sportsdirect.com", "currency": "EUR"}, cfg)["currency"], "GBP")


def sku_prod(i, title, vendor, price, cmp_, sku, size="M", tags=None, ptype="Shirts"):
    p = prod(i, title, vendor, price, cmp_, size=size)
    p["variants"][0]["sku"] = sku
    p["product_type"] = ptype
    if tags is not None:
        p["tags"] = tags
    return p


class VerifyAndKidsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
        self.bre = scanner.brand_pattern(self.cfg["brands"])
        self.rates = {"PLN": 1, "EUR": 4.25}

    def offer(self, p, domain="a.pl", cur="PLN"):
        return scanner.parse_offer(p, {"domain": domain, "currency": cur}, self.cfg, self.rates, self.bre)

    def index_for(self, entries):
        idx = {}
        for dom, cur, p in entries:
            ref = scanner.build_ref(p, {"domain": dom, "currency": cur}, self.cfg, self.rates, self.bre)
            for k in ref[0]:
                idx.setdefault(k, []).append((dom, ref[1], ref[2], ref[3]))
        return idx

    def test_style_keys(self):
        p = sku_prod(1, "Under Armour Left Chest Lockup", "Under Armour", 45, 249, "1326799-390-SM")
        self.assertIn("under armour|1326799390", scanner.style_keys(p, "Under Armour"))
        p2 = sku_prod(2, "Nike Dunk Low", "Nike", 45, 249, "DD1391-100-42")
        self.assertIn("nike|DD1391100", scanner.style_keys(p2, "Nike"))
        p3 = sku_prod(3, "Adidas Tee SS2024", "Adidas", 45, 249, "SS2024")           # kod sezonu to nie model
        self.assertEqual(scanner.style_keys(p3, "Adidas"), set())

    def test_confirmed_inflated_none(self):
        mine = sku_prod(1, "Under Armour Tee", "Under Armour", 45, 249, "1326799-390")
        o = self.offer(mine)
        same_rrp = sku_prod(2, "UA Tee", "Under Armour", 249, 249, "1326799-390")        # inny sklep: normalna cena 249
        idx = self.index_for([("b.pl", "PLN", same_rrp)])
        v = scanner.verify_price(o, idx, self.cfg)
        self.assertEqual(v["status"], "confirmed")
        self.assertGreater(v["discount_eff"], 0.8)
        low_rrp = sku_prod(3, "UA Tee", "Under Armour", 90, 100, "1326799-390")          # inny sklep: katalogowa 100 -> „było 249" zawyżone
        v = scanner.verify_price(o, self.index_for([("c.pl", "PLN", low_rrp)]), self.cfg)
        self.assertEqual(v["status"], "inflated")
        self.assertEqual(scanner.verify_price(o, {}, self.cfg)["status"], "none")
        non_eu = self.index_for([("d.co.uk", "GBP", same_rrp)])                          # sklepy spoza UE pomijam
        self.cfg["non_eu_currencies"] = ["GBP"]
        non_eu = self.index_for([("d.co.uk", "GBP", same_rrp)])
        self.assertEqual(scanner.verify_price(o, non_eu, self.cfg)["status"], "none")

    def test_kids_sizes_pass_but_adult_128_does_not(self):
        kid = sku_prod(1, "Nike Kids Tracksuit Set", "Nike", 60, 250, "X1", size="128")
        adult = sku_prod(2, "Nike Hoodie", "Nike", 60, 250, "X2", size="128")
        self.assertIsNotNone(self.offer(kid))
        self.assertTrue(self.offer(kid)["kids"])
        self.assertIsNone(self.offer(adult))
        tagged = sku_prod(3, "Reima Winter Jacket", "Reima", 60, 250, "X3", size="6-7 years", tags=["Girls", "Outerwear"])
        self.assertIsNotNone(self.offer(tagged))
        self.cfg["kids"] = {"enabled": False}
        self.assertIsNone(self.offer(kid))

    def test_exclude_keywords_use_word_start(self):
        palace = sku_prod(1, "Palace Tri-Ferg Hoodie", "Nike", 60, 250, "X9")            # „lace" w środku słowa nie wyklucza
        self.assertIsNotNone(self.offer(palace))
        socks = sku_prod(2, "Nike Socks 3 pack", "Nike", 10, 40, "X8")
        self.assertIsNone(self.offer(socks))


class ShoesAndClothesTest(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())
        self.cfg["clothes_max_price_pln"], self.cfg["shoes_max_price_pln"] = 300, 400
        self.cfg.pop("resale", None)                                     # izolujemy reguły cen/butów od wyceny szacunkowej
        self.cfg["shoes"]["only_popular"] = False                       # stare zachowanie: niszowe przy ogromnej zniżce
        self.bre = scanner.brand_pattern(self.cfg["brands"])

    def offer(self, title, vendor, price_eur, cmp_eur, ptype="Shoes", size="42"):
        p = prod(1, title, vendor, price_eur, cmp_eur, size=size)
        p["product_type"] = ptype
        return scanner.parse_offer(p, {"domain": "a.de", "currency": "EUR"}, self.cfg, {"EUR": 4.0}, self.bre)

    def ev(self, o, **kw):
        o = dict(o, verify={"status": "confirmed"}, discount_eff=o["discount"])   # izolujemy reguły cen i butów
        vinted = None
        funnel = {}
        res = scanner.evaluate(o, vinted, self.cfg, {"prices": {}}, funnel)
        return res, funnel

    def test_classification(self):
        self.assertEqual(self.offer("Nike Air Force 1 07", "Nike", 40, 120)["category"], "shoes")
        self.assertTrue(self.offer("Nike Air Force 1 07", "Nike", 40, 120)["popular"])
        self.assertTrue(self.offer("Nike Zoom Vomero Roam Wild", "Nike", 40, 120)["popular"])
        self.assertEqual(self.offer("Levi's Bootcut Jeans", "Levi's", 30, 100, ptype="Jeans", size="M")["category"], "clothes")
        self.assertTrue(self.offer("New Balance 550 White", "New Balance", 40, 120)["popular"])
        self.assertFalse(self.offer("New Balance 9999 Runner Shoes", "New Balance", 40, 120)["popular"])

    def test_popular_vs_niche_shoes(self):
        pop = self.offer("Adidas Samba OG", "Adidas", 30, 100)                         # 70% off, popularny
        res, _ = self.ev(pop)
        self.assertIsNotNone(res)
        niche = self.offer("Adidas Obscure Runner Shoes", "Adidas", 30, 100)           # 70% off, niszowy -> odrzucony
        res, f = self.ev(niche)
        self.assertIsNone(res)
        self.assertEqual(f.get("buty_niszowe_bez_ogromnej_zniżki"), 1)
        huge = self.offer("Adidas Obscure Runner Shoes", "Adidas", 10, 100)            # 90% off -> błąd cenowy, przechodzi
        res, _ = self.ev(huge)
        self.assertIsNotNone(res)
        self.assertTrue(res["error"])

    def test_clothes_price_cap(self):
        cheap = self.offer("Ralph Lauren Polo Shirt", "Ralph Lauren", 60, 300, ptype="Polos", size="M")     # 240 zł
        self.assertIsNotNone(self.ev(cheap)[0])
        pricey = self.offer("Ralph Lauren Wool Coat", "Ralph Lauren", 100, 500, ptype="Coats", size="M")    # 400 zł
        res, f = self.ev(pricey)
        self.assertIsNone(res)
        self.assertEqual(f.get("ubranie_za_drogie"), 1)


class ShoePriceCapTest(ShoesAndClothesTest):
    def test_shoe_price_cap(self):
        cheap = self.offer("Adidas Samba OG", "Adidas", 80, 400)                       # 320 zł
        self.assertIsNotNone(self.ev(cheap)[0])
        pricey = self.offer("Adidas Samba OG", "Adidas", 130, 650)                     # 520 zł
        res, f = self.ev(pricey)
        self.assertIsNone(res)
        self.assertEqual(f.get("buty_za_drogie"), 1)


class HistoryTest(Tests):
    def test_unverified_claim_needs_85_without_vinted_but_history_drop_counts(self):
        with mock.patch.object(scanner.Vinted, "_init", lambda s: False):
            scanner.run(self.args)
            texts = " ".join(self.sent)
            self.assertNotIn("<b>Levi&#x27;s 501", texts)               # szacowany zysk ujemny
            self.assertIn("wg znanego sklepu", texts)                  # shop.test jest w shops.json -> cena „było” z zaufanego sklepu
            st = json.loads(Path(self.args.state).read_text())
            self.assertIn("maxp", st)
            self.assertNotIn("prices", st)
            # cena realnie spada (historia) -> alert nawet bez potwierdzenia „było"
            SHOP.append(prod(20, "Lacoste Zip Hoodie", "Lacoste", 100, None))
            try:
                scanner.run(self.args)                                 # zapamiętuje 100 EUR
                SHOP[-1] = prod(20, "Lacoste Zip Hoodie", "Lacoste", 40, None)
                n = len(self.sent)
                scanner.run(self.args)
                self.assertTrue(any("Lacoste Zip Hoodie" in x and ("spadła o" in x or "najwyższej ceny" in x) for x in self.sent[n:]))
            finally:
                SHOP.pop()

    def test_migration_from_old_prices(self):
        p = Path(self.args.state)
        p.write_text(json.dumps({"prices": {"shop.test:1": 99.0}}))
        st = scanner.load_state(str(p))
        self.assertEqual(st["maxp"]["shop.test:1"][0], 99.0)
        self.assertNotIn("prices", st)


class ShipsToPolandTest(unittest.TestCase):
    def check(self, html, status=200):
        with mock.patch.object(scanner, "http_get", lambda *a, **k: Resp(None, status=status, text=html)):
            return scanner.ships_to_poland("x.test")

    def test_detection(self):
        self.assertTrue(self.check('<select name="country_code"><option value="PL">Poland</option></select>'))
        self.assertFalse(self.check('<select name="country_code"><option value="US">United States</option><option value="DE">Germany</option></select>'))
        self.assertFalse(self.check("<p>Free shipping. We ship to the USA only.</p>"))
        self.assertIsNone(self.check("<p>Welcome to our store</p>"))
        self.assertIsNone(self.check("", status=403))

    def test_us_currency_and_non_shipping_shops_are_skipped(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = json.loads((scanner.ROOT / "config.json").read_text())
        cfg["feeds"] = []
        shops = [{"domain": "shop.test", "currency": "EUR"}, {"domain": "us.test", "currency": "USD"},
                 {"domain": "nopl.test", "currency": "EUR"}]
        seen = []
        def http(url, params=None, **kw):
            if url.endswith("/products.json"):
                seen.append(url)
                return Resp({"products": []})
            if "nopl.test" in url:
                return Resp(None, text='<select name="country_code"><option value="DE">Germany</option></select>')
            return Resp(None, text="<p>hi</p>")
        args = types.SimpleNamespace(state=str(tmp / "s.json"), dry_run=True, no_rss=True, no_save=False, no_summary=True)
        with mock.patch.object(scanner, "load_json", lambda p, d: cfg if Path(p).name == "config.json" else shops if Path(p).name == "shops.json" else d), \
             mock.patch.object(scanner, "http_get", http), mock.patch.object(scanner.time, "sleep", lambda s: None), \
             mock.patch.object(scanner, "notify", lambda *a, **k: True), mock.patch.object(scanner.requests, "Session", FakeSession):
            out = scanner.run(args)
        self.assertEqual([u for u in seen if "shop.test" in u or "us.test" in u or "nopl.test" in u],
                         ["https://shop.test/products.json"])
        self.assertIs(out["state"]["ship_pl"]["nopl.test"], False)


class FallbackValuationTest(unittest.TestCase):
    """Gdy Vinted/OLX są niedostępne, wycena idzie z potwierdzonej ceny katalogowej."""

    def offer(self, landed, regular):
        return {"price": landed, "price_pln": landed, "landed_pln": landed, "ship_pln": 15, "discount": 0.6,
                "title": "Adidas Samba OG", "shop": "s.test", "brand": "Adidas", "category": "shoes", "popular": True,
                "verify": {"status": "confirmed", "n": 3, "median_regular": regular, "best_other": regular}}

    def test_profit_estimated_without_vinted(self):
        cfg = scanner.load_json(scanner.ROOT / "config.json", {})
        got = scanner.evaluate(self.offer(150, 600), None, cfg, {})      # buty: zysk ≥ shoes.min_profit_pln
        self.assertIsNotNone(got)
        self.assertEqual(got["level"], 2)
        self.assertAlmostEqual(got["sale"], 600 * scanner.resale_factor(self.offer(150, 600), cfg))
        self.assertGreater(got["profit"], cfg["min_profit_pln"])

    def test_small_margin_rejected(self):
        cfg = scanner.load_json(scanner.ROOT / "config.json", {})
        self.assertIsNone(scanner.evaluate(self.offer(200, 400), None, cfg, {}))


class ResaleFactorTest(unittest.TestCase):
    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def f(self, title, brand, **kw):
        return scanner.resale_factor(dict({"title": title, "brand": brand}, **kw), self.cfg)

    def test_hits_beat_generic(self):
        self.assertGreater(self.f("Nike Tech Fleece Hoodie", "Nike"), self.f("Nike Basic Tee", "Nike"))
        self.assertGreater(self.f("Adidas Samba OG", "Adidas"), self.f("Adidas Basic Tee", "Adidas"))
        self.assertGreater(self.f("Stone Island Hoodie", "Stone Island"), self.f("Superdry Hoodie", "Superdry"))

    def test_kids_lower_and_capped(self):
        self.assertLess(self.f("Nike Tech Fleece", "Nike", kids=True), self.f("Nike Tech Fleece", "Nike"))
        self.assertLessEqual(self.f("Air Jordan 4 Retro", "Jordan", popular=True), self.cfg["resale"]["max"])


class SaleCollectionTest(unittest.TestCase):
    """Duży sklep obcięty limitem stron: skaner dociąga kolekcję wyprzedaży i zapamiętuje jej adres."""

    def fake(self, url, params=None, **kw):
        page = (params or {}).get("page", 1)
        if url.endswith("/products.json") and "/collections/" not in url:
            items = [{"id": page * 1000 + i} for i in range(250)]          # zawsze pełna strona -> obcięte
        elif url.endswith("/collections/outlet/products.json") and page == 1:
            items = [{"id": 1000}, {"id": 99999}]                           # 1000 już jest, 99999 nowy
        else:
            return types.SimpleNamespace(status_code=404, json=lambda: {})
        return types.SimpleNamespace(status_code=200, json=lambda: {"products": items})

    def test_sale_collection_merged_and_remembered(self):
        cfg = {"max_pages": 2, "sale_max_pages": 3}
        shop = {"domain": "big.test", "currency": "EUR"}
        with mock.patch.object(scanner, "http_get", self.fake), mock.patch.object(scanner.time, "sleep", lambda s: None):
            got = scanner.fetch_shop_products(shop, cfg)
        ids = {p["id"] for p in got}
        self.assertIn(99999, ids)
        self.assertEqual(len(got), 501)
        self.assertEqual(shop["sale_path"], "/collections/outlet/products.json")

    def test_light_scan_skips_sale_collection(self):
        shop = {"domain": "big.test", "currency": "EUR"}
        with mock.patch.object(scanner, "http_get", self.fake), mock.patch.object(scanner.time, "sleep", lambda s: None):
            got = scanner.fetch_shop_products(shop, {"max_pages": 2}, max_pages=1)
        self.assertEqual(len(got), 250)
        self.assertNotIn("sale_path", shop)


class AlertLogTest(unittest.TestCase):
    """Pomiar: dziennik alertów, oceny 👍/👎 z Telegrama i raport trafności."""

    def test_record_feedback_and_report(self):
        st, ts = {}, 1_800_000_000
        a = {"key": "s.test:1", "shop": "s.test", "title": "Nike Tech Fleece", "url": "https://s.test/p",
             "price_pln": 100, "landed_pln": 100, "compare_pln": 400, "discount": 0.75, "sale": 250, "profit": 105,
             "error": True, "updated_at": "2027-01-15T08:00:00Z"}
        aid = scanner.record_alert(st, a, ts)
        rec = st["alog"][aid]
        self.assertEqual(rec["shop"], "s.test")
        self.assertEqual(rec["lat"], ts - scanner._iso_ts("2027-01-15T08:00:00Z"))
        acks = scanner.apply_feedback(st, [{"update_id": 7, "callback_query": {"id": "c1", "data": f"fb:+:{aid}"}},
                                           {"update_id": 8, "message": {"text": "hej"}},
                                           {"update_id": 9, "callback_query": {"id": "c2", "data": "fb:-:0123456789"}}])
        self.assertEqual(rec["fb"], "+")
        self.assertEqual(st["tg_offset"], 10)
        self.assertEqual([t for _, t in acks], ["Zapisane 👍", "Ten alert jest już za stary"])
        rep = scanner.accuracy_report(st, ts)
        self.assertIn("trafność 100%", rep)
        self.assertIn("s.test (1👍)", rep)

    def test_callback_button(self):
        self.assertEqual(scanner._button("👍", "cb:fb:+:abc"), {"text": "👍", "callback_data": "fb:+:abc"})
        self.assertEqual(scanner._button("Kup", "https://x"), {"text": "Kup", "url": "https://x"})


class PriceErrorSignalsTest(unittest.TestCase):
    """P1: sygnały błędów cenowych bez sieci."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})
        self.rates = {"PLN": 1.0, "EUR": 4.25, "GBP": 5.0}

    def offer(self, **kw):
        o = {"price": 20.0, "price_pln": 85.0, "currency": "EUR", "discount": 0.0, "compare_pln": 0,
             "verify": {"status": "none"}, "hist_max": None, "prev_seen": None, "var_median": None, "var_n": 0}
        o.update(kw)
        return o

    def codes(self, o):
        return {(s["code"], s["strong"]) for s in scanner.price_error_signals(o, self.cfg, self.rates, ts=10_000)}

    def test_cross_shop(self):
        o = self.offer(verify={"status": "confirmed", "n": 3, "median_price": 400.0, "median_regular": 500.0})
        self.assertIn(("cross", True), self.codes(o))
        txt = scanner.price_error_signals(o, self.cfg, self.rates)[0]["text"]
        self.assertIn("4,7× taniej niż mediana z 3 sklepów", txt)
        one = self.offer(verify={"status": "confirmed", "n": 1, "median_price": 400.0, "median_regular": 500.0})
        self.assertIn(("cross", False), self.codes(one))                   # jeden sklep = słabszy sygnał
        self.assertEqual(self.codes(self.offer(verify={"n": 3, "median_price": 150.0})), set())

    def test_variant_anomaly(self):
        self.assertIn(("variant", True), self.codes(self.offer(var_median=100.0, var_n=4, best_size="M", discount=0.5)))
        self.assertIn(("variant", False), self.codes(self.offer(var_median=100.0, var_n=4, best_size="M")))  # bez obniżki
        self.assertNotIn(("variant", True), self.codes(self.offer(var_median=30.0, var_n=4)))
        self.assertNotIn(("variant", True), self.codes(self.offer(var_median=100.0, var_n=1)))

    def test_decimal_and_currency(self):
        dec = self.offer(price=8.5, price_pln=36.1, verify={"n": 2, "median_price": 361.0})
        self.assertIn(("decimal", True), self.codes(dec))
        # sklep w PLN, kwota wpisana w EUR: 100 zamiast 425
        cur = self.offer(price=100.0, price_pln=100.0, currency="PLN", verify={"n": 2, "median_price": 425.0})
        sig = scanner.price_error_signals(cur, self.cfg, self.rates)
        self.assertTrue(any(s["code"] == "currency" and "EUR zamiast PLN" in s["text"] for s in sig))

    def test_fast_vs_slow_drop(self):
        self.assertIn(("fast_drop", True), self.codes(self.offer(prev_seen=[50.0, 10_000 - 900])))
        self.assertIn(("fast_drop", False), self.codes(self.offer(prev_seen=[50.0, 10_000 - 3 * 86400])))
        self.assertIn(("slow_drop", False), self.codes(self.offer(hist_max=50.0)))

    def test_strong_signal_bypasses_discount_gates(self):
        o = self.offer(title="Adidas Samba OG Shoes", brand="Adidas", landed_pln=85.0, ship_pln=45, discount=0.0,
                       category="shoes", popular=True, kids=False, shop="s.test", key="s.test:1", type="Shoes",
                       verify={"status": "confirmed", "n": 3, "median_price": 400.0, "median_regular": 500.0})
        o["signals"] = scanner.price_error_signals(o, self.cfg, self.rates)
        got = scanner.evaluate(o, None, self.cfg, {})
        self.assertIsNotNone(got)
        self.assertTrue(got["error"])
        self.assertIsNone(scanner.evaluate(dict(o, signals=[]), None, self.cfg, {}))   # bez sygnału: za mały rabat

    def test_variant_fields_from_shopify(self):
        cfg = dict(self.cfg, sizes={"enabled": False})
        p = prod(5, "Nike Tech Fleece Hoodie", "Nike", 100, None)
        p["variants"] = [{"price": "100.00", "compare_at_price": None, "available": True, "option1": s, "title": s}
                         for s in ("S", "L", "XL")] + [{"price": "30.00", "compare_at_price": None, "available": True,
                                                       "option1": "M", "title": "M"}]
        o = scanner.parse_offer(p, {"domain": "a.de", "currency": "EUR"}, cfg, self.rates, scanner.brand_pattern(cfg["brands"]))
        self.assertEqual((o["price"], o["var_median"], o["var_n"], o["best_size"]), (30.0, 100.0, 3, "M"))


class SchedulingTest(unittest.TestCase):
    """Lekki skan sięga do działów wyprzedaży; zimne sklepy są skanowane rzadziej."""

    def test_light_scan_uses_known_sale_collection(self):
        calls = []

        def fake(url, params=None, **kw):
            calls.append(url)
            return types.SimpleNamespace(status_code=200, json=lambda: {"products": [{"id": 1}]})
        shop = {"domain": "big.test", "currency": "EUR", "sale_path": "/collections/sale/products.json"}
        with mock.patch.object(scanner, "http_get", fake):
            got = scanner.fetch_shop_products(shop, {"max_pages": 20}, max_pages=2)
        self.assertEqual(got, [{"id": 1}])
        self.assertEqual(calls, ["https://big.test/collections/sale/products.json"])

    def test_pick_hot_includes_big_shop_with_sale(self):
        st = {"shops": {"big.test": {"count": 50000}, "small.test": {"count": 100}}, "shop_yield": {}}
        shops = [{"domain": "big.test", "sale_path": "/collections/sale/products.json"}, {"domain": "small.test"}]
        self.assertEqual([x["domain"] for x in scanner.pick_hot(shops, st, {"light_max_products": 3000})],
                         ["big.test", "small.test"])

    def test_cold_shops(self):
        day, ts = 86400, 100 * 86400
        st = {"shops": {"old.test": {"first": ts - 30 * day}, "hit.test": {"first": ts - 30 * day},
                        "new.test": {"first": ts - 2 * day}}, "shop_hit": {"hit.test": ts - day}, "full_n": 1}
        shops = [{"domain": d} for d in ("old.test", "hit.test", "new.test")]
        hot, cold = scanner.split_cold(shops, st, {"cold_days": 14, "cold_every": 4}, ts)
        self.assertEqual([x["domain"] for x in cold], ["old.test"])
        st["full_n"] = 4                                                 # co 4. pełny skan – wszystkie
        self.assertEqual(scanner.split_cold(shops, st, {"cold_days": 14, "cold_every": 4}, ts)[1], [])


class TrustTest(unittest.TestCase):
    """P2: zaufanie do sklepu i filtr podróbek."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def test_levels(self):
        t = lambda d, cur=(): scanner.shop_trust(d, self.cfg, cur)[0]
        self.assertEqual(t("www.endclothing.com"), "wysokie")
        self.assertEqual(t("mojsklep.pl", ["www.mojsklep.pl"]), "wysokie")              # z shops.json
        self.assertEqual(t("nike-outlet-sale.com"), "niskie")
        self.assertEqual(t("stoneislandstore.com"), "niskie")
        self.assertEqual(t("cheap-kicks.top"), "niskie")
        self.assertEqual(t("eu.stussy.com"), "wysokie")
        self.assertEqual(t("www.asics.com"), "wysokie")                                   # oficjalny sklep marki
        self.assertEqual(t("jakis-butik.de"), "średnie")

    def test_low_trust_and_absurd_premium_rejected(self):
        base = {"price": 20.0, "price_pln": 85.0, "landed_pln": 85.0, "ship_pln": 45, "discount": 0.9,
                "discount_eff": 0.9, "title": "Stone Island Hoodie", "brand": "Stone Island", "category": "clothes",
                "shop": "x.de", "key": "x.de:1", "type": "Hoodie", "compare_pln": 850, "verify": {"status": "none"}}
        f = {}
        self.assertIsNone(scanner.evaluate(dict(base, trust="średnie"), None, self.cfg, {}, f))
        self.assertEqual(f.get("podejrzanie_tanio"), 1)
        self.assertIsNone(scanner.evaluate(dict(base, brand="Carhartt", trust="niskie"), None, self.cfg, {}, f))
        self.assertEqual(f.get("sklep_niezaufany"), 1)
        self.assertIsNotNone(scanner.evaluate(dict(base, trust="wysokie"), None, self.cfg, {}))

    def test_fake_keywords(self):
        cfg = dict(self.cfg, sizes={"enabled": False})
        bre = scanner.brand_pattern(cfg["brands"])
        for t in ("Nike Dunk Low AAA quality", "Nike Tech Fleece UA quality", "Adidas Samba mirror grade"):
            self.assertIsNone(scanner.parse_offer(prod(1, t, "Nike", 20, 100), {"domain": "a.de", "currency": "EUR"},
                                                  cfg, {"EUR": 4.25}, bre), t)


class ScoreAndGroupingTest(unittest.TestCase):
    """P4/P5: koszt netto, wynik okazji z pewnością, jeden alert dla tego samego modelu z kilku sklepów."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def test_net_sale(self):
        self.assertAlmostEqual(scanner.net_sale(200, self.cfg), 200 * 0.95 - 3)

    def test_score_orders_certainty_and_trust(self):
        good = {"profit": 150, "roi": 1.2, "level": 0, "comps": 12, "source": "Vinted", "trust": "wysokie",
                "trust_why": "znany sklep", "popular": True, "title": "Adidas Samba OG", "brand": "Adidas"}
        weak = dict(good, level=2, comps=0, trust="średnie", trust_why="sklep spoza listy znanych", popular=False,
                    verify={"status": "none"}, title="Adidas Tee")
        s1, c1, w1 = scanner.deal_score(good, self.cfg)
        s2, c2, w2 = scanner.deal_score(weak, self.cfg)
        self.assertGreater(s1, s2)
        self.assertEqual((c1, c2), ("wysoka", "niska"))
        self.assertIn("wycena z Vinted (12 ofert)", w1)
        self.assertIn("cena „było” tylko według sklepu", w2)
        self.assertLessEqual(s1, 100)

    def test_error_gets_urgency(self):
        o = {"profit": None, "error": True, "trust": "wysokie", "title": "Nike Dunk", "brand": "Nike",
             "signals": [{"code": "cross", "strong": True, "text": "x"}], "verify": {"status": "confirmed", "n": 3}}
        s, conf, why = scanner.deal_score(o, self.cfg)
        self.assertEqual(conf, "wysoka")
        self.assertIn("porównanie z 3 sklepami", why)

    def test_group_same_model(self):
        a = {"key": "a:1", "shop": "a.de", "keys": {"nike|DD1391100"}, "landed_pln": 200, "url": "u1", "price": 47}
        b = {"key": "b:1", "shop": "b.de", "keys": {"nike|DD1391100"}, "landed_pln": 220, "url": "u2", "price": 52}
        c = {"key": "c:1", "shop": "c.de", "keys": set(), "landed_pln": 100, "url": "u3", "price": 24}
        d = {"key": "d:1", "shop": "d.de", "keys": set(), "landed_pln": 100, "url": "u4", "price": 24}
        out = scanner.group_same_model([a, b, c, d])
        self.assertEqual([x["key"] for x in out], ["a:1", "c:1", "d:1"])               # bez kodu nie łączymy
        self.assertEqual(out[0]["also"][0]["shop"], "b.de")


class RssDetailsTest(unittest.TestCase):
    """P3: cena, temperatura i kod rabatowy z wpisu RSS."""

    def test_details(self):
        rates = {"PLN": 1.0, "EUR": 4.25}
        xml = ('<rss xmlns:pepper="https://www.pepper.com/rss"><channel><item><title>Nike Tech Fleece -65% za 149,99 zł</title>'
               '<link>https://p/1</link><description>Z kodem: EXTRA20 dodatkowo 512°</description>'
               '<pepper:merchant name="Sizeer" price="149,99zł"/></item>'
               '<item><title>Adidas Samba €39.95</title><link>https://p/2</link><description>bez kodu</description></item>'
               '</channel></rss>')
        a, b = scanner.parse_rss(xml)
        self.assertEqual(a["attrs"]["name"], "Sizeer")
        price, temp, code = scanner.rss_details(a, rates)
        self.assertAlmostEqual(price, 149.99)
        self.assertEqual((temp, code), (512, "EXTRA20"))
        price, temp, code = scanner.rss_details(b, rates)
        self.assertAlmostEqual(price, 39.95 * 4.25)
        self.assertEqual((temp, code), (None, None))


class OutlierShopTest(unittest.TestCase):
    """Regresja z 6.12: sklep z cenami ~10× (źle rozpoznana waluta) dawał fałszywe „błędy cenowe”."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})
        self.rates = {"PLN": 1.0, "EUR": 4.25, "GBP": 5.0, "CAD": 2.9}

    def offer(self, price_pln, cmp_pln=0):
        return {"shop": "patta.nl", "keys": {"nike|CW2288111"}, "price_pln": price_pln, "price": price_pln / 4.25,
                "compare_pln": cmp_pln, "discount": 0.0, "currency": "EUR"}

    def test_single_crazy_shop_ignored(self):
        idx = {"nike|CW2288111": [("tres-bien.com", 6400.0, 7100.0, "EU")]}
        o = self.offer(620.0)
        v = scanner.verify_price(o, idx, self.cfg)
        self.assertEqual(v["status"], "none")
        o["verify"] = v
        self.assertEqual(scanner.price_error_signals(o, self.cfg, self.rates), [])

    def test_outlier_dropped_among_many(self):
        idx = {"nike|CW2288111": [("a.de", 600.0, 640.0, "EU"), ("b.pl", 590.0, 650.0, "PL"),
                                  ("tres-bien.com", 6400.0, 7100.0, "EU")]}
        v = scanner.verify_price(self.offer(620.0), idx, self.cfg)
        self.assertEqual(v["n"], 2)
        self.assertLess(v["median_regular"], 700)

    def test_real_cross_error_still_found(self):
        idx = {"nike|CW2288111": [("a.de", 600.0, 640.0, "EU"), ("b.pl", 590.0, 650.0, "PL"), ("c.de", 610.0, 640.0, "EU")]}
        o = self.offer(150.0, cmp_pln=640.0)
        o["verify"] = scanner.verify_price(o, idx, self.cfg)
        codes = {x["code"] for x in scanner.price_error_signals(o, self.cfg, self.rates)}
        self.assertIn("cross", codes)

    def test_currency_signal_only_common_currencies(self):
        o = {"price": 539.0, "price_pln": 539.0, "currency": "PLN", "discount": 0.0,
             "verify": {"n": 2, "median_price": 1650.0, "median_regular": 1650.0}}         # 3,06× ≈ kurs CAD
        self.assertFalse(any(x["code"] == "currency" for x in scanner.price_error_signals(o, self.cfg, self.rates)))


class DiscoveryQueueTest(unittest.TestCase):
    """Regresja: kandydaci bez odpowiedzi blokowali kolejkę odkrywania sklepów."""

    def test_dead_candidates_do_not_block_queue(self):
        tmp = Path(tempfile.mkdtemp())
        cands = ["dead%d.test" % i for i in range(3)] + ["fresh.test"]
        st = {"tested": [], "woo_tested": [], "extra_shops": [], "probe_fails": {"dead0.test": 1, "dead1.test": 1, "dead2.test": 1}}
        cfg = {"discover_per_run": 3, "probe_max_tries": 3}
        seen = []

        def probe_shopify(d):
            seen.append(d)
            return ({"domain": d, "currency": "EUR"}, True) if d == "fresh.test" else (None, False)
        with mock.patch.object(scanner, "ROOT", tmp), mock.patch.object(scanner, "probe_shopify", probe_shopify), \
                mock.patch.object(scanner, "probe_woo", lambda d: (None, False)), \
                mock.patch.object(scanner, "load_json", lambda p, d: [] if str(p).endswith("shops.json") else d):
            (tmp / "candidates.txt").write_text("\n".join(cands))
            added = scanner.discover_shops(cfg, st)
            self.assertEqual(added, 1)
            self.assertEqual(seen[0], "fresh.test")                         # świeży kandydat idzie pierwszy
            self.assertEqual(st["probe_fails"]["dead0.test"], 2)
            scanner.discover_shops(cfg, st)                                 # trzecia porażka -> odpada z kolejki
            self.assertIn("dead0.test", st["tested"])


class UserLimitsTest(unittest.TestCase):
    """Ustawienia użytkownika: buty i ubrania do 200 zł, buty tylko popularne modele (także przy błędzie cenowym)."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def ev(self, **kw):
        o = {"price": 30.0, "price_pln": 130.0, "landed_pln": 130.0, "ship_pln": 45, "discount": 0.7, "discount_eff": 0.7,
             "title": "Nike Air Force 1", "brand": "Nike", "category": "shoes", "popular": True, "trust": "wysokie",
             "shop": "s.de", "key": "s.de:1", "type": "Shoes", "compare_pln": 800,
             "verify": {"status": "confirmed", "n": 3, "median_regular": 800.0}}
        o.update(kw)
        f = {}
        return scanner.evaluate(o, None, self.cfg, {}, f), f

    def test_limits(self):
        self.assertEqual((self.cfg["shoes_max_price_pln"], self.cfg["clothes_max_price_pln"]), (200, 200))
        self.assertIsNotNone(self.ev()[0])
        self.assertEqual(self.ev(price_pln=250.0, landed_pln=250.0)[1].get("buty_za_drogie"), 1)
        res, f = self.ev(title="Nike Obscure Runner", popular=False, discount=0.95, discount_eff=0.95)
        self.assertIsNone(res)
        self.assertEqual(f.get("buty_niszowe_bez_ogromnej_zniżki"), 1)
        strong = [{"code": "cross", "strong": True, "text": "x"}]
        self.assertEqual(self.ev(price_pln=300.0, landed_pln=300.0, signals=strong)[1].get("blad_za_drogi"), 1)
        self.assertIsNone(self.ev(title="Nike Obscure Runner", popular=False, signals=strong)[0])
        self.assertEqual(self.ev(category="clothes", title="Nike Tech Fleece", price_pln=220.0, landed_pln=220.0)[1]
                         .get("ubranie_za_drogie"), 1)


class RssApparelFilterTest(unittest.TestCase):
    """RSS: tylko ciuchy i popularne buty – bez gier („Champion Edition”) i elektroniki."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def ok(self, title, brand):
        return scanner.rss_is_apparel(title, title.lower(), brand, self.cfg)

    def test_filter(self):
        self.assertFalse(self.ok("Steam, World Racing 2 - Champion Edition (-85% -> Bestpreis)", "Champion"))
        self.assertFalse(self.ok("Hugo Boss Smartwatch -70%", "Boss"))
        self.assertTrue(self.ok("Nike Tech Fleece Hoodie -65%", "Nike"))
        self.assertTrue(self.ok("Adidas Trainingsanzug für 29€", "Adidas"))
        self.assertTrue(self.ok("Adidas Samba OG -60%", "Adidas"))                    # popularny model butów
        self.assertFalse(self.ok("Adidas Laufschuh Runfalcon -70%", "Adidas"))          # buty niepopularne


class ShortAlertTest(unittest.TestCase):
    """Alert ma być krótki: bez „Kup szybko”, ze średnią ceną rynkową ze wszystkich sklepów z tym modelem."""

    def test_format(self):
        idx = {"jordan|DQ8423104": [("a.pl", 900.0, 1300.0, "PL"), ("b.de", 950.0, 1500.0, "EU"), ("c.de", 1000.0, 1400.0, "EU")]}
        o = {"shop": "spicysneakers.pl", "keys": {"jordan|DQ8423104"}, "price": 599.0, "price_pln": 599.0, "compare_at": 799.0,
             "compare_pln": 799.0, "discount": 0.25, "currency": "PLN", "brand": "Jordan", "title": "Jordan 1 Mid (GS)",
             "error": False, "kids": True, "sizes": ["37.5"], "ship_pln": 15, "region": "PL", "score": 55, "confidence": "wysoka",
             "profit": 120.0, "roi": 0.2, "sale": 700.0, "level": 2, "comps": 3, "signals": []}
        o["verify"] = scanner.verify_price(o, idx, scanner.load_json(scanner.ROOT / "config.json", {}))
        txt = scanner.format_offer(o, None)
        self.assertNotIn("Kup szybko", txt)
        self.assertIn("średnio 1400 zł w 3 sklepach", txt)
        self.assertIn("💰 <b>599 zł</b> · było 799 zł (−25%)", txt)
        self.assertLessEqual(len(txt.splitlines()), 8)


class ProfitThresholdTest(unittest.TestCase):
    """Zysk min. 50 zł (ubrania) i 150 zł (buty); cena „było” ze znanego sklepu wystarcza przy rabacie ≥ min_discount."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def offer(self, **kw):
        o = {"price": 20.0, "price_pln": 85.0, "landed_pln": 85.0, "ship_pln": 15, "discount": 0.55, "discount_eff": 0.55,
             "title": "Carhartt WIP Chase Hoodie", "brand": "Carhartt", "category": "clothes", "popular": False,
             "trust": "wysokie", "trust_why": "znany sklep", "shop": "s.pl", "key": "s.pl:1", "type": "Hoodie",
             "compare_pln": 400.0, "verify": {"status": "none"}}
        o.update(kw)
        f = {}
        return scanner.evaluate(o, None, self.cfg, {}, f), f

    def test_thresholds(self):
        self.assertEqual((self.cfg["min_profit_pln"], self.cfg["shoes"]["min_profit_pln"]), (50, 150))
        self.assertEqual(scanner.min_profit({"category": "shoes"}, self.cfg), 150)
        self.assertEqual(scanner.min_profit({"category": "clothes"}, self.cfg), 50)

    def test_known_shop_compare_trusted(self):
        res, f = self.offer()                                             # −55% w znanym sklepie: wycena z ceny „było”
        self.assertIsNotNone(res)
        self.assertEqual(res["ref_src"], "znany_sklep")
        self.assertGreaterEqual(res["profit"], 50)
        res, f = self.offer(trust="średnie")                              # nieznany sklep: −55% to za mało (próg 70%)
        self.assertIsNone(res)
        self.assertEqual(f.get("bez_wyceny_odrzucone"), 1)

    def test_shoes_need_150(self):
        res, f = self.offer(category="shoes", popular=True, title="Nike Air Force 1", brand="Nike", discount=0.65,
                            discount_eff=0.65, compare_pln=450.0, price_pln=150.0, landed_pln=150.0)
        self.assertIsNone(res)                                            # zysk ~70 zł < 150 zł
        self.assertEqual(f.get("zysk_za_maly"), 1)


class MultiUnitTest(unittest.TestCase):
    """Mega okazja / błąd cenowy: zakładamy kilka sztuk w paczce, wysyłka dzieli się na sztuki."""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def offer(self, disc):
        return {"price": 20.0, "price_pln": 85.0, "landed_pln": 85.0, "ship_pln": 45, "discount": disc, "discount_eff": disc,
                "title": "Carhartt WIP Chase Hoodie", "brand": "Carhartt", "category": "clothes", "popular": False,
                "trust": "wysokie", "trust_why": "znany sklep", "shop": "s.de", "key": "s.de:1", "type": "Hoodie",
                "compare_pln": 85.0 / (1 - disc), "verify": {"status": "none"}, "url": "https://s.de/p", "currency": "EUR",
                "compare_at": 20.0 / (1 - disc), "error": False, "sizes": ["M"], "region": "EU"}

    def test_units(self):
        self.assertEqual(scanner.multi_units(0.75, False, self.cfg), 3)
        self.assertEqual(scanner.multi_units(0.55, False, self.cfg), 1)
        self.assertEqual(scanner.multi_units(0.1, True, self.cfg), 3)                # błąd cenowy

    def test_shipping_split_raises_profit(self):
        loose = dict(self.cfg, min_profit_pln=-999, min_roi=-1)             # porównujemy sam koszt wysyłki
        res = scanner.evaluate(self.offer(0.75), None, loose, {})
        self.assertEqual((res["units"], res["ship_unit"]), (3, 15))
        single = scanner.evaluate(self.offer(0.75), None, dict(loose, multi={"enabled": False}), {})
        self.assertAlmostEqual(res["profit"] - single["profit"], 30)
        txt = scanner.format_offer(dict(res, score=70, confidence="średnia"), None)
        self.assertIn("Przy 3 szt. w paczce: wysyłka ~15 zł/szt.", txt)

    def test_near_report_links(self):
        rep = scanner.near_report([[101, "Puma Speedcat", "asphaltgold.com", 69, "https://a/p"], [64, "Old", "x.pl", 60]])
        self.assertIn('<a href="https://a/p">Puma Speedcat</a> – asphaltgold.com, −69%, zysk ~101 zł', rep)
        self.assertIn("• Old – x.pl", rep)
        self.assertEqual(scanner.near_report([]), "")


class PolishFirstDiscoveryTest(unittest.TestCase):
    def test_pl_candidates_first(self):
        tmp = Path(tempfile.mkdtemp())
        seen = []
        st = {"tested": [], "woo_tested": [], "extra_shops": [], "probe_fails": {}}

        def probe_shopify(d):
            seen.append(d)
            return None, True
        with mock.patch.object(scanner, "ROOT", tmp), mock.patch.object(scanner, "probe_shopify", probe_shopify), \
                mock.patch.object(scanner, "probe_woo", lambda d: (None, True)), \
                mock.patch.object(scanner, "parallel_map", lambda fn, items, **kw: [fn(x) for x in items]), \
                mock.patch.object(scanner, "load_json", lambda p, d: [] if str(p).endswith("shops.json") else d):
            (tmp / "candidates.txt").write_text("www.a.de\nwww.b.co.uk\nwww.sklep.pl\nc.pl\n")
            scanner.discover_shops({"discover_per_run": 2}, st)
        self.assertEqual(seen, ["www.sklep.pl", "c.pl"])


class HtmlShopTest(unittest.TestCase):
    """Sklepy spoza Shopify/WooCommerce (np. picksport.de): mapa strony + JSON-LD + cena „zamiast” z HTML."""
    PAGE = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@type":"Product",
    "name":"Męska bluza treningowa adidas FIGC Aero niebieska","brand":{"@type":"Brand","name":"adidas"},"sku":"JY9630",
    "image":"https://x/i.jpg","offers":{"@type":"Offer","price":"29.99","priceCurrency":"EUR",
    "availability":"https://schema.org/InStock"}}</script></head><body>
    <div class="price">29,99</div><span>zamiast <del>100,00 €</del></span><div>-70,01 €</div></body></html>"""

    def setUp(self):
        self.cfg = scanner.load_json(scanner.ROOT / "config.json", {})

    def test_page_to_product(self):
        p = scanner.page_to_product(self.PAGE, "https://www.picksport.de/pl/meska-bluza-adidas-jy9630", "EUR")
        self.assertEqual(p["title"], "Męska bluza treningowa adidas FIGC Aero niebieska")
        self.assertEqual(p["vendor"], "adidas")
        self.assertEqual(p["variants"][0]["price"], "29.99")
        self.assertEqual(p["variants"][0]["compare_at_price"], "100.00")
        self.assertTrue(p["variants"][0]["available"])
        self.assertIsNone(scanner.page_to_product(self.PAGE, "u", "PLN"))          # inna waluta niż sklep
        self.assertIsNone(scanner.page_to_product("<html>bez danych</html>", "u", "EUR"))

    def test_strikethrough_spec_and_number_formats(self):
        doc = self.PAGE.replace('"availability"', '"priceSpecification":[{"@type":"UnitPriceSpecification",'
                                '"priceType":"https://schema.org/StrikethroughPrice","price":"119.95"}],"availability"')
        self.assertEqual(scanner.page_to_product(doc, "u", "EUR")["variants"][0]["compare_at_price"], "119.95")
        self.assertEqual(scanner._num("1.299,00"), 1299.0)
        self.assertEqual(scanner._num("99.95"), 99.95)

    def test_candidate_urls(self):
        urls = ["https://www.picksport.de/pl/meska-bluza-adidas-figc-jy9630", "https://www.picksport.de/de/herren-adidas-jacke",
                "https://www.picksport.de/pl/pilka-select-123", "https://www.picksport.de/pl/kontakt"]
        got = scanner.html_candidate_urls({"url_filter": "/pl/"}, self.cfg, urls)
        self.assertEqual(got, urls[:1])

    def test_fetch_uses_cursor(self):
        shop = {"domain": "h.test", "currency": "EUR", "type": "html", "pages_per_run": 2}
        urls = [f"https://h.test/adidas-{i}" for i in range(5)]
        resp = mock.Mock(status_code=200, text=self.PAGE)
        scanner.HTML_CURSOR.pop("h.test", None)
        with mock.patch.object(scanner, "_sitemap_urls", lambda d, c: urls), \
                mock.patch.object(scanner, "http_get", lambda *a, **k: resp):
            a = scanner.fetch_shop_products(shop, self.cfg)
            b = scanner.fetch_shop_products(shop, self.cfg)
        self.assertEqual([x["_url"] for x in a + b], urls[:4])
        with mock.patch.object(scanner, "_sitemap_urls", lambda d, c: urls), \
                mock.patch.object(scanner, "http_get", lambda *a, **k: None):
            self.assertIsNone(scanner.fetch_shop_products(shop, self.cfg))          # sklep nie odpowiada

    def test_figc_jacket_passes_thresholds(self):
        """Oferta ze zrzutu: 29,99 € zamiast 100 € w picksport.de – ma przejść progi (zysk ≥50 zł)."""
        self.assertEqual(scanner.shop_trust("www.picksport.de", self.cfg)[0], "wysokie")
        o = {"price": 29.99, "price_pln": 127.5, "landed_pln": 127.5, "ship_pln": self.cfg["default_ship_pln"],
             "discount": 0.7, "discount_eff": 0.7, "title": "Męska bluza treningowa adidas FIGC Aero niebieska",
             "brand": "Adidas", "category": "clothes", "popular": False, "trust": "wysokie", "trust_why": "znany sklep",
             "shop": "www.picksport.de", "key": "picksport:1", "type": "", "compare_pln": 425.0, "verify": {"status": "none"}}
        f = {}
        res = scanner.evaluate(o, None, self.cfg, {}, f)
        self.assertIsNotNone(res, f)
        self.assertGreaterEqual(res["profit"], 50)

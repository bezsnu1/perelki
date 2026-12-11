"""Wybor alertow (limit na sklep, buty max 30%, dedup 7 dni), lista aktywnych
ofert na stronie (refresh_active), czas polski i bezpieczne HTML strony."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import pipeline as P  # noqa: E402
from scanner import sitegen as S  # noqa: E402
from scanner.core import filters as F  # noqa: E402
from scanner.models import Deal, Offer  # noqa: E402
from scanner.storage.db import Store  # noqa: E402

RULES = {"max_alerts_per_store_per_run": 5, "dedup_days": 7, "max_footwear_alert_share": 0.30}


def _deal(store: str, title: str, category: str = "apparel", tier: str = "MEGA_DEAL",
          price: float = 99.0) -> Deal:
    o = Offer(store_id=store, store_name=store, title=title, brand="Nike",
              url=f"https://{store}.example/{abs(hash(title))}", price_pln=price,
              original_price_pln=price * 3, category=category)
    return Deal(offer=o, tier=tier)


class _DBCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Store(os.path.join(self._tmp.name, "t.db"))

    def tearDown(self):
        self.db.close()
        self._tmp.cleanup()


class FootwearCapTest(unittest.TestCase):
    def test_share(self):
        self.assertEqual(F.footwear_cap(7, 0.30), 3)    # 3 z 10 = 30%
        self.assertEqual(F.footwear_cap(14, 0.30), 6)   # 6 z 20 = 30%
        self.assertEqual(F.footwear_cap(1, 0.30), 1)    # co najmniej 1 but obok odziezy

    def test_no_apparel_or_no_limit(self):
        self.assertIsNone(F.footwear_cap(0, 0.30))
        self.assertIsNone(F.footwear_cap(5, 1.0))


class SelectAlertsTest(_DBCase):
    def test_footwear_max_30_percent(self):
        deals = ([_deal(f"a{i}", f"Bluza {i}") for i in range(7)]
                 + [_deal(f"b{i}", f"Buty {i}", "footwear") for i in range(6)])
        out = P._select_alerts(deals, self.db, RULES)
        shoes = [d for d in out if d.offer.category == "footwear"]
        self.assertEqual(len(out), 10)
        self.assertEqual(len(shoes), 3)
        self.assertEqual([d.offer.title for d in shoes], ["Buty 0", "Buty 1", "Buty 2"])  # wg rankingu

    def test_price_error_shoes_outside_limit(self):
        deals = [_deal("a", "Bluza"), _deal("b", "Buty blad", "footwear", "PRICE_ERROR")] + \
                [_deal(f"c{i}", f"Buty {i}", "footwear") for i in range(3)]
        out = P._select_alerts(deals, self.db, RULES)
        titles = [d.offer.title for d in out]
        self.assertIn("Buty blad", titles)                # blad cenowy zawsze
        self.assertEqual(titles, ["Bluza", "Buty blad", "Buty 0"])  # + 1 zwykly but na 1 bluze

    def test_per_store_cap(self):
        deals = [_deal("s1", f"Koszulka {i}") for i in range(8)] + [_deal("s2", "Kurtka")]
        out = P._select_alerts(deals, self.db, RULES)
        self.assertEqual(sum(1 for d in out if d.offer.store_id == "s1"), 5)
        self.assertIn("Kurtka", [d.offer.title for d in out])

    def test_shoes_only_run_has_no_share_limit(self):
        deals = [_deal(f"b{i}", f"Buty {i}", "footwear") for i in range(4)]
        self.assertEqual(len(P._select_alerts(deals, self.db, RULES)), 4)

    def test_already_sent_skipped(self):
        deals = [_deal("a", "Bluza"), _deal("a", "Spodnie")]
        self.db.mark_sent(Store.key("a", "Bluza", 99.0))
        self.assertEqual([d.offer.title for d in P._select_alerts(deals, self.db, RULES)], ["Spodnie"])

    def test_apparel_sent_earlier_still_counts(self):
        # 10 ciuchow wyslanych godzine temu (sklep dalej je pokazuje) + 6 nowych
        # butow: limit liczony od tych 10 ciuchow (4 buty), a nie "brak odziezy,
        # wiec bez limitu" i nie round(16 * 0.3) = 5 jak w oryginale.
        deals = ([_deal(f"a{i}", f"Bluza {i}") for i in range(10)]
                 + [_deal(f"b{i}", f"Buty {i}", "footwear") for i in range(6)])
        for i in range(10):
            self.db.mark_sent(Store.key(f"a{i}", f"Bluza {i}", 99.0))
        out = [d.offer.title for d in P._select_alerts(deals, self.db, RULES)]
        self.assertEqual(out, ["Buty 0", "Buty 1", "Buty 2", "Buty 3"])


class ActiveListTest(_DBCase):
    T0 = 1_800_000_000.0

    def test_lifecycle(self):
        cur = {"k1": ("s1", {"title": "A"}), "k2": ("s2", {"title": "B"})}
        out = self.db.refresh_active(cur, {"s1", "s2"}, now=self.T0)
        self.assertEqual(sorted(d["title"] for d in out), ["A", "B"])

        # godzine pozniej sklep s2 sprawdzony i oferty B juz nie ma -> znika od razu
        out = self.db.refresh_active({"k1": ("s1", {"title": "A"})}, {"s1", "s2"}, now=self.T0 + 3600)
        self.assertEqual([d["title"] for d in out], ["A"])
        self.assertEqual(out[0]["first_seen"], S_iso(self.T0))          # od kiedy jest na liscie
        self.assertEqual(out[0]["last_seen"], S_iso(self.T0 + 3600))

        # sklep s1 z bledem (nie ma go w sprawdzonych) -> oferta zostaje...
        out = self.db.refresh_active({}, {"s9"}, now=self.T0 + 7200)
        self.assertEqual([d["title"] for d in out], ["A"])
        # ...ale najdluzej 48 h od ostatniego widzenia
        out = self.db.refresh_active({}, set(), max_age_hours=48, now=self.T0 + 3600 + 49 * 3600)
        self.assertEqual(out, [])

    def test_dry_run_does_not_write(self):
        self.db.refresh_active({"k1": ("s1", {"title": "A"})}, {"s1"}, persist=False, now=self.T0)
        self.assertEqual(self.db.refresh_active({}, set(), now=self.T0 + 60), [])


def S_iso(ts: float) -> str:
    from scanner.storage.db import _iso
    return _iso(ts)


class PolishTimeTest(unittest.TestCase):
    CASES = [
        ("2026-12-09T14:04:00+00:00", "09.12.2026, 15:04"),   # zima: UTC+1
        ("2026-07-01T10:00:00Z", "01.07.2026, 12:00"),        # lato: UTC+2
        ("2026-03-29T00:59:00+00:00", "29.03.2026, 01:59"),   # tuz przed zmiana na czas letni
        ("2026-03-29T01:00:00+00:00", "29.03.2026, 03:00"),
        ("2026-10-25T00:59:00+00:00", "25.10.2026, 02:59"),   # tuz przed powrotem czasu zimowego
        ("2026-10-25T01:00:00+00:00", "25.10.2026, 02:00"),
        ("2026-12-09T14:04:00", "09.12.2026, 15:04"),         # bez strefy = UTC
        ("demo/offline", "demo/offline"),
    ]

    def test_with_system_timezones(self):
        for iso, want in self.CASES:
            with self.subTest(iso=iso):
                self.assertEqual(S.pl_time(iso), want)

    def test_without_tz_database(self):
        # Windows bez pakietu tzdata: wlasne liczenie czasu letniego wg zasad UE.
        with mock.patch("zoneinfo.ZoneInfo", side_effect=Exception("brak tzdata")):
            for iso, want in self.CASES:
                with self.subTest(iso=iso):
                    self.assertEqual(S.pl_time(iso), want)


class SiteRenderTest(unittest.TestCase):
    def _deal_dict(self, title: str, **kw) -> dict:
        d = _deal("sklep", title).to_dict()
        d.update(kw)
        return d

    def test_titles_escaped_and_counted(self):
        evil = 'Nike <script>alert(1)</script> "Air" & co'
        deals = [self._deal_dict(evil, url='https://x.example/?a=1&b="2"'),
                 self._deal_dict("Bluza adidas", first_seen="2026-12-09T14:04:00+00:00")]
        with tempfile.TemporaryDirectory() as d:
            path = S.render(deals, d, "2026-12-09T14:04:00+00:00")
            with open(path, encoding="utf-8") as f:
                page = f.read()
            self.assertTrue(os.path.exists(os.path.join(d, "deals.json")))
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("Nike &lt;script&gt;alert(1)&lt;/script&gt; &quot;Air&quot; &amp; co", page)
        self.assertIn('href="https://x.example/?a=1&amp;b=&quot;2&quot;"', page)
        self.assertEqual(page.count('<article class="deal"'), 2)
        self.assertIn("Pokazano 2 z 2 ofert.", page)
        self.assertIn("od 09.12.2026, 15:04", page)
        self.assertIn("Stan na 09.12.2026, 15:04 (czas polski)", page)
        self.assertIn("Co godzinę sprawdzamy wyprzedaże w", page)

    def test_empty_list_message(self):
        with tempfile.TemporaryDirectory() as d:
            with open(S.render([], d, "2026-12-09T14:04:00+00:00"), encoding="utf-8") as f:
                page = f.read()
        self.assertIn("Teraz nie ma ofert spełniających progi", page)
        self.assertIn("Brak wyróżnionych ofert.", page)


if __name__ == "__main__":
    unittest.main()

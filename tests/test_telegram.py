"""Telegram: blad wysylki nie moze byc cichy, a alert wraca do kolejki."""
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scanner import __main__ as cli  # noqa: E402
from scanner.notifiers import telegram  # noqa: E402
from scanner.storage.db import Store  # noqa: E402

DEAL = {"tier": "MEGA_DEAL", "brand": "adidas", "title": "Sambae W", "store": "Asphaltgold",
        "store_id": "asphaltgold", "price_pln": 142.44, "original_price_pln": 485.19,
        "discount_pct": 70.6, "total_cost_pln": 160.0, "url": "https://example.com/x",
        "vinted_median_pln": None, "vinted_offers": 0, "profit_pln": 0.0, "multiplier": 0.0,
        "sizes": ["38", "39"], "note": "mega deal"}
ENV = {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "-100"}


class TelegramTest(unittest.TestCase):
    # Patch the mapping, not the process environment. On Windows restoring empty Git variables deletes them.
    def setUp(self):
        # Komunikaty "::error::" z testow GitHub pokazuje jako prawdziwe bledy - wyciszamy.
        p = mock.patch("sys.stdout", new_callable=io.StringIO)
        p.start()
        self.addCleanup(p.stop)

    def test_format_has_tier_price_and_link(self):
        t = telegram.format_deal(DEAL)
        self.assertIn("MEGA OKAZJA", t)
        self.assertIn("Cena: 142 zl (bylo 485 zl, -71%)", t)
        self.assertIn("https://example.com/x", t)

    def test_disabled_without_secrets_returns_ok(self):
        with mock.patch.object(os, "environ", {}):
            self.assertEqual(cli.notify([DEAL], "nie-ma.db"), 0)

    def test_failed_send_unmarks_and_returns_3(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(os, "environ", {**os.environ, **ENV}), \
                mock.patch.object(telegram, "send", return_value=(False, "HTTP 400 chat not found")), \
                mock.patch("time.sleep"):
            path = os.path.join(tmp, "s.db")
            db = Store(path)
            key = Store.key(DEAL["store_id"], DEAL["title"], DEAL["price_pln"])
            db.mark_sent(key)
            db.close()
            self.assertEqual(cli.notify([DEAL], path), 3)
            db = Store(path)
            self.assertFalse(db.already_sent(key, 7))  # wroci w nastepnym przebiegu
            db.close()

    def test_all_sent_returns_0(self):
        with mock.patch.object(os, "environ", {**os.environ, **ENV}), \
                mock.patch.object(telegram, "send", return_value=(True, "")), mock.patch("time.sleep"):
            self.assertEqual(cli.notify([DEAL, DEAL], "nie-uzywana.db"), 0)


if __name__ == "__main__":
    unittest.main()

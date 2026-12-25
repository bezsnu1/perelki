"""Regresje jakości cen porównawczych pomiędzy niezależnymi skanami v17."""
import unittest

from scanner import engine7, history7

NOW = 1_798_000_000


def item(url="https://drugi.pl/b", price=180, stamp=NOW, **extra):
    return dict(brand="Nike", sku="DD1391-100", price=price, url=url, stamp=stamp, **extra)


class PeerPrices(unittest.TestCase):
    def peers(self, *others, removed=None, sizes=None):
        target = item("https://pierwszy.pl/a", 80, sizes=sizes or ["42"])
        feeds = [dict(format=7, items=[x]) for x in others]
        feeds.append(dict(format=7, items=[], removed=removed or {}))
        engine7.add_peers([target], feeds, NOW)
        return target.get("peers", [])

    def test_removed_on_another_node_and_restock(self):
        old = item(id="old", stamp=NOW - 90)
        copy = item("https://pierwszy.pl/a", peers=[item()])
        removed = {"old": NOW - 60}
        self.assertEqual(self.peers(old, copy, removed=removed), [])
        fresh = item(id="old", price=199)
        self.assertEqual(self.peers(fresh, old, removed=removed)[0]["price"], 199)

    def test_removed_nested_url_without_direct_row(self):
        peer = item()
        key = history7.uid(history7.url_key(peer["url"]))
        copy = item("https://pierwszy.pl/a", peers=[peer])
        self.assertEqual(self.peers(copy, removed={key: NOW}), [])

    def test_latest_offer_wins_regardless_of_order_or_tracking(self):
        old = item("https://www.drugi.pl/b/?utm_source=test", 66, NOW - 90)
        new = item(price=219.99)
        for offers in [(old, new), (new, old)]:
            self.assertEqual([x["price"] for x in self.peers(*offers)], [219.99])

    def test_bad_or_reassigned_offer_does_not_resurrect_stale_price(self):
        old = item(stamp=NOW - 90)
        for latest in [item(price=0), item(price=float("nan")), item(price=-2),
                       item(price="abc"), dict(item(), sku="AA1234-010")]:
            self.assertEqual(self.peers(old, latest), [])

    def test_sizes_filtered_before_lowest_price_per_seller(self):
        wrong = item(price=85, sizes=["38", "40"])
        good = item(price=151, sizes=["EU 42,5"])
        copy = item("https://pierwszy.pl/a", peers=[item(price=85)])
        self.assertEqual(self.peers(wrong, copy), [])
        self.assertEqual(self.peers(dict(wrong, stamp=NOW - 60), copy), [])
        self.assertEqual(self.peers(wrong, good, sizes=["42.5"])[0]["price"], 151)
        self.assertEqual(self.peers(wrong, item("https://drugi.pl/c", 125, sizes=["42"]))[0]["price"], 125)

    def test_stale_peer_and_expired_feed(self):
        self.assertEqual(self.peers(item(stamp=NOW - 21601)), [])
        conflict = dict(item(), sku="AA1234-010")
        self.assertEqual(self.peers(item("https://pierwszy.pl/a", peers=[conflict])), [])
        self.assertEqual(self.peers(item("https://pierwszy.pl/a", peers=[item(stamp=NOW - 21601)])), [])

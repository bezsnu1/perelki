import unittest
from pathlib import Path
from scanner import sources7, radar7, history7
from scanner.models import Offer
from scanner.pipeline import load_rules

class CheapTest(unittest.TestCase):
    def test_browse(self):
        base = Path(__file__).resolve().parents[1]
        cfg, stores = sources7.config(base, 'local')
        db = history7.connect(':memory:')
        self.addCleanup(db.close)
        def run(brand, price, sold=False):
            o = Offer('v7_mm_0', 'Test', brand+' Koszulka T-shirt', brand,
                      'https://www.mandm.com/pl/pl/product/X', price, price, sizes=['XS'])
            o.out_of_stock = sold
            return radar7.evaluate([o], {}, stores, cfg, load_rules(str(base)), db,
                                   {'PLN':1}, 1000, 0, online=False)[0]
        for brand, price in [('adidas',66), ('Nike',150)]:
            row, = run(brand, price)
            self.assertTrue(row['browse_only'])
            self.assertFalse(row['radar'])
            self.assertEqual(row['price'], price)
        self.assertFalse(run('Puma',66))
        self.assertFalse(run('Nike',151))
        self.assertFalse(run('Nike',66,True))

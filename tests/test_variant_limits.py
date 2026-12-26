from pathlib import Path
import subprocess
import unittest

from scanner import compare7, page7, resell_radar
from scanner.connectors import html
from tests.test_price_proof7 import product, page, quote, NOW


class VariantTests(unittest.TestCase):
    def test_normalized_code_needs_colour(self):
        for brand, sku in [('Puma','52387687'), ('Nike','432943101'), ('Carhartt WIP','I0249478902')]:
            self.assertTrue(compare7.valid_code(brand, sku))
            self.assertFalse(compare7.valid_code(brand, sku[:-2]))
        self.assertFalse(compare7.valid_code('Carhartt WIP','I024947'))

    def test_structured_colour_only_from_main_product(self):
        body = page(name='Carhartt WIP Rebel',sku='I024947-8902')
        self.assertEqual(html.page_code(body,'Carhartt WIP'),'I0249478902')
        self.assertFalse(html.page_code(body + page(name='Carhartt Rebel',sku='I024947-8903'),'Carhartt WIP'))

    def test_restore_sku_never_refresh_stock(self):
        d = product(id='offer',title='adidas bluza',sku='',read=NOW-50,check='unknown')
        old = dict(d,sku='HN4496',check='confirmed',read=NOW-90000,price=600,sizes=['L'])
        compare7.recover_codes([d],[dict(format=7,items=[old])],NOW)
        self.assertEqual((d['sku'],d['sku_at'],d['sizes'],d['price'],d['check'],d['read']),
                         ('HN4496',NOW-90000,['M'],100,'unknown',NOW-50))

    def test_reject_stale_and_conflicting_variants(self):
        old = product(id='offer',title='adidas bluza')
        for records in ([dict(old, read=NOW-7*86400)], [dict(old,url='https://other.pl')],
                        [old,dict(old,sku='HN4499')], [dict(old,title='other')]):
            d = dict(old,sku='')
            compare7.recover_codes([d],[],NOW,records)
            self.assertFalse(d['sku'])

    def test_sizes_share_search_within_budget(self):
        d=product(sizes=['XS','M','L'],hot_sizes=['L'])
        calls=[]
        def fetch(url,**kwargs):
            calls.append(url)
            if 'szukaj' in url:
                return 200,'<a href="/12345">'
            size=url.split('=')[-1]
            return 200,page(quote('peer.pl',210 if size=='L' else 150),size=dict(name=size))
        cache=compare7.refresh([d,d],{},NOW,limit=2,fetch=fetch)
        self.assertEqual(len(calls),3)
        self.assertTrue(calls[1].endswith('=L'))
        compare7.attach(d,cache,NOW)
        self.assertEqual({x['size'] for x in d['comparisons']},{'L','M'})
        self.assertEqual(d['retail_ceiling'],150)

    def test_large_queue_does_not_starve_other_sizes(self):
        older = product(sizes=['M','L'])
        key = compare7.query(older)
        previous = {key+'|M':dict(at=NOW,rows=[dict(price=185)])}
        def fetch(url,**kwargs):
            return 200, '<a href="/12345">' if 'szukaj' in url else ''
        items = [older] + [product(sku='HN449'+str(i)) for i in range(5)]
        cache = compare7.refresh(items,previous,NOW,limit=3,fetch=fetch)
        self.assertIn(key+'|L',cache)
        self.assertEqual(len(cache),4)

    def test_same_company_can_undercut_but_not_corroborate(self):
        d=product(url='https://sportspar.de/item',shops=[],exact_n=0)
        url='https://modao.pl/12345?rozmiar=M'
        rows=compare7.parse(page(quote('sportrabat.pl',75),quote('other.pl',310)),d,'M',url,NOW)
        compare7.attach(d,{compare7.query(d)+'|M':dict(rows=rows,at=NOW)},NOW)
        self.assertTrue(d['comparisons'][0]['own'])
        self.assertEqual(d['retail_ceiling'],75)
        self.assertIsNone(resell_radar.assess(d,NOW))

    def test_limits_require_fresh_stock_and_shipping(self):
        self.assertTrue(resell_radar.market_basis(product(),NOW)['caps'])
        for changes in (dict(shipping_unknown=True),dict(check='unknown'),dict(read=NOW-21600),
                        dict(is_risky=True),dict(fee=-1),dict(sku='')):
            self.assertIsNone(resell_radar.market_basis(product(**changes),NOW))

    def test_gap_requires_both_roi_and_net(self):
        row=dict(url='https://butoteka.pl/1657314?rozmiar=37',
                 shops=[dict(store='answear.com',price=259.99,fee=9.9),dict(price=519)])
        scenario=page7.gap_scenario(row)['scenario']
        self.assertGreaterEqual(scenario['net'],50)
        self.assertLess(scenario['roi'],30)
        self.assertFalse(scenario['meets'])

    def test_private_sales_apply_once_only_to_same_variant(self):
        board=(Path(__file__).resolve().parents[1]/'scanner/board7.html').read_text('utf8')
        rules=board[board.index('const skuKey='):board.index('function limitHtml')]
        program="""
        const assert=require('node:assert/strict'),now=()=>1798244500,isRiskyDeal=()=>false,
            $=()=>({value:''}),r2=x=>Math.round(x*100)/100;
        const d={id:'a',sku:'HN4496',brand:'adidas',sizes:['M'],
            basis:{expires:now()+120,neg:.06,cost:100,fixed:110,caps:[]}};
        const b={sku:d.sku,brand:d.brand,size:'M',condition:'DS',soldAt:now(),at:now(),sold:10};
        const buys=[{...b,id:1,sold:200},{...b,id:2,sold:245},{...b,id:3,sold:300},
            {...b,id:3},{...b,id:4,size:'S'},{...b,id:5,sku:'HN4497'},
            {...b,id:6,soldAt:now()-91*86400},{...b,id:7,condition:'USED'}];
        """+rules+"""
        indexSales();
        assert.equal(limitFor(d).n,3);
        assert.equal(limitFor(d).net,60);
        assert.equal(limitFor(d).ceiling,110);
        d.basis.caps=[{size:'M',price:120,at:now()}];indexSales();
        assert.ok(limitFor(d).gap<0);
        d.basis.caps=[];buys.shift();indexSales();
        assert.equal(limitFor(d).ceiling,null);
        """
        subprocess.run(['node','-e',program],check=True)

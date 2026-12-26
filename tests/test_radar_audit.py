import subprocess
import unittest
from pathlib import Path

from unittest.mock import patch
from scanner.connectors import html
from scanner.models import Offer
from scanner import compare7, radar7, resell_radar as radar
from tests.test_price_proof7 import product, NOW


class Audit(unittest.TestCase):
    def test_only_real_lows_or_two_independent_merchants(self):
        d = product(original=999)
        self.assertIsNone(radar.anomaly(d, NOW))
        ref = d['shops'][0]
        for extra in (dict(url='https://other.pl/x'), dict(mismatch=True), dict(at=NOW-86401)):
            d['shops'] = [ref, dict(dict(ref, url='https://third.pl/x'), **extra)]
            self.assertIsNone(radar.anomaly(d, NOW))
        d['shops'] = [ref, dict(ref, url='https://third.pl/x', at=NOW-86000)]
        a = radar.anomaly(d, NOW)
        self.assertEqual((a['kind'], a['expires']), ('market', NOW+400))
        self.assertNotIn('net', a)

    def test_shipping_and_lower_bound_on_resale(self):
        d = product(omnibus=400)
        a = radar.anomaly(d, NOW)
        self.assertEqual((a['cost'], a['kind']), (120, 'store'))
        self.assertGreaterEqual(a['required']*.85, radar.assess(d, NOW)['target_sell'])
        for fields in [dict(fee=50),dict(check='unknown'),dict(shipping_unknown=True),
                       dict(retail_ceiling=210),dict(read=NOW-21600),dict(is_risky=True)]:
            self.assertIsNone(radar.anomaly(dict(d, **fields), NOW))
        self.assertIsNone(radar.assess(product(retail_ceiling=210), NOW))

    def test_historical_size_and_low(self):
        d = product(history=dict(prev=420,low30=300,drop_size='M'))
        self.assertEqual(radar.anomaly(d, NOW)['kind'], 'history')
        self.assertIsNone(radar.anomaly(dict(d,sizes=['L']), NOW))
        self.assertIsNone(radar.anomaly(dict(d,omnibus=150), NOW))

    def test_recheck_sharp_drop_in_existing_budget(self):
        memory = dict(prices={'a':200},read={'a':NOW-100},sizes={'a':(NOW-100,['M'])})
        o = type('Offer',(),dict(sizes=[]))()
        d = dict(id='a',check='unknown',price=100)
        queue = radar7.page_queue([(None,dict(id=str(n))) for n in range(10)]+[(o,d)],4,memory,NOW)
        self.assertEqual(len(queue),4)
        self.assertEqual(queue[0][1],d)
        radar7.recall([(o,d)],memory,NOW)
        self.assertEqual((d['check'],o.sizes),('unknown',[]))

    def test_unknown_model_does_not_consume_size_budget(self):
        calls=[]
        def fetch(url,**kwargs):
            calls.append(url)
            return 200,'<body>Brak produktu</body>'
        d=product(sizes=['M','L','XL'],anomaly=dict(kind='store'))
        cache=compare7.refresh([product(sku='HN4497'),d],{},NOW,limit=2,fetch=fetch)
        self.assertTrue(calls[0].endswith('HN4496'))
        compare7.refresh([d],cache,NOW+3600,fetch=fetch)
        self.assertEqual(len(calls),2)

    def test_radar_prefers_consistent_fresh_history(self):
        html=(Path(__file__).resolve().parents[1]/'scanner/board7.html').read_text('utf8')
        rules=html[html.index('const skuKey='):html.index('function limitHtml')]
        rules+=html[html.index('const salePass='):html.index('const signalNow=')]
        program="""
        const assert=require('node:assert/strict'),now=()=>1798244500,isRiskyDeal=()=>false,
            $=()=>({value:''}),r2=x=>Math.round(x*100)/100,currentFlip=d=>!!d.flip;
        const d={id:'a',sku:'HN4496',brand:'adidas',sizes:['M','XL'],liquidity:56,size_tier:'HOT',
            basis:{expires:now()+120,neg:.06,cost:100,fixed:110,caps:[]}};
        const buys=[200,220,210].map((sold,id)=>({sku:d.sku,brand:d.brand,size:'M',condition:'DS',soldAt:now(),at:now(),id,sold}));
        """+rules+"""
        indexSales();assert.equal(radarPass(d),true);assert.equal(radarNet(d),60);
        buys[2].sold=600;indexSales();assert.equal(radarPass(d),false);
        buys[2].sold=210;buys.forEach(b=>b.soldAt-=31*86400);
        indexSales();assert.equal(radarPass(d),false);
        buys[0].soldAt=now();buys[0].sold=150;d.flip={level:'exact',stress_net:90};
        indexSales();assert.equal(radarPass(d),false);
        """
        subprocess.run(['node','-e',program],check=True)

    def test_price_shock_requires_fresh_product_price(self):
        offer = Offer('id','test','adidas Classics','adidas','https://eastend.pl/item',100)
        tag = '<meta property="product:price:currency" content="PLN">'
        for price, expected in [('150','changed'),('','unknown')]:
            page = tag+'<meta property="product:price:amount" content="'+price+'">'
            with patch.object(html,'fetch',return_value=(200,page)) as fetch:
                html.enrich_product_page(offer,recheck_price=True)
                self.assertEqual(fetch.call_args.kwargs['fresh_ttl'],0)
                self.assertEqual(offer.detail_status,expected)

    def test_detail_currency_and_availability(self):
        offer = Offer('id','test','adidas Classics','adidas','https://shop.de/p',420,currency='EUR',raw_price=100)
        page = '<script type="application/ld+json">{"@type":"Product","offers":{"priceCurrency":"EUR","price":100,"availability":"https://schema.org/InStock"}}</script>'
        self.assertEqual(html.detail_price(page,offer),'matched')
        self.assertEqual(html.detail_price(page.replace('EUR','PLN'),offer),'unknown')
        self.assertEqual(html.detail_price(page.replace('InStock','SoldOut'),offer),'sold')
        self.assertEqual(html.detail_price(page+page,offer),'unknown')

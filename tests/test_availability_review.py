from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from scanner import radar7, engine7
from scanner.models import Offer


class AvailabilityTest(unittest.TestCase):
    def test_domain_rotation(self):
        buckets = {str(n): [(None, {'id': str(n)})] for n in range(90)}
        attempts = {}
        for step in (1, 2, 3):
            selected = radar7.shop_queue(buckets, {'attempts': attempts})
            self.assertEqual(len(selected), 40)
            attempts.update({g[0][1]['id']:step for g in selected})
        self.assertEqual(len(attempts), 90)

    def test_unknown_does_not_block_queue_or_prove_stock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine7, '_load_lens_live', return_value={}):
            d = dict(id='0', stamp=900, check='unknown', detail_attempt=900)
            (Path(tmp)/'feed.json').write_text(json.dumps(dict(format=7,items=[d])))
            m = engine7.page_memory([tmp],1000)
        self.assertEqual(m['attempts'],{'0':900})
        self.assertNotIn('0',m['read'])
        group = [(None, dict(id=str(i))) for i in range(6)]
        self.assertEqual([x['id'] for _,x in radar7.page_queue(group,3,m,1000)],['1','2','3'])

    def test_cheap_top_and_rotation_share_budget(self):
        group = [(None, dict(id=str(i))) for i in range(10)]
        for p in (112,66):
            o = Offer('t','Test','Nike T-Shirt','Nike','https://shop.pl/tee',p)
            group.append((o,dict(id=str(p),source_type='store',price=p,brand='Nike')))
        picks = radar7.page_queue(group,4,{},1000)
        self.assertEqual([d['id'] for _,d in picks],['66','0','1','2'])

    def test_review(self):
        html = (Path(__file__).resolve().parents[1]/'scanner/board7.html').read_text('utf8')
        code = html[html.index('const reviewKey='):html.index('function sizePills(')]
        js = """
const assert=require('node:assert/strict'),now=()=>20000,currentOffer=d=>d.current!==false;
const loadObj=()=>({}),cash=x=>String(x),r2=x=>x;
const RULE={cheap:d=>d.brand==='Nike'},draw=()=>{},$=()=>({});
const localStorage={setItem(){}};
const d={brand:'Nike',id:'a',price:100,stock_verified:true,sizes:['M'],size_checked_at:18000};
const rows=[d];
""" + code + """
assert(!stockFits({...d,sizes:['M','M','XS']},'many'));
assert(!sizeFresh({...d,size_checked_at:9200}));
assert(!sizeFresh({...d,stock_verified:false}));
assert.deepEqual(compareReview(d),{});
recordReview();
assert.deepEqual(compareReview({...d,id:'b'}),{new:'Nowa na liście'});
assert.deepEqual(compareReview({...d,price:80}),{drop:'Taniej o 20'});
const offer={...d,sizes:['M','L'],size_checked_at:19000};
assert(stockFits(offer,'verified'));
assert.deepEqual(compareReview(offer),{added:'Dodatkowe rozmiary: L'});
assert.deepEqual(compareReview({...offer,stock_verified:false}),{});
assert.deepEqual(compareReview({...offer,current:false}),{});
assert.deepEqual(compareReview({...offer,size_checked_at:17500}),{});
"""
        subprocess.run(['node','-e',js],check=True)

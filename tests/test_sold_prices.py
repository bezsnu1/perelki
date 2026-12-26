from datetime import datetime, timezone
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scanner import sold7
from scripts import sold_sync

AT = 1798249398
DATE = datetime.fromtimestamp(AT-86000,timezone.utc).isoformat()
ITEM = dict(brand='Converse',sku='A12563C',sizes=['36','37'],shoe=True,condition_grade='DS',basis=dict(expires=AT+10))
INDEX = sold7.catalog([ITEM])


def vinted(i=1):
    return dict(id=i,status='COMPLETED',currency='PLN',amount=180,created_at=DATE,
                items=[dict(price=180,title='Converse Chuck 70',item_reference='A12563C|EU 37|DS')])


def allegro(i=1):
    total=dict(currency='PLN',amount='199.99')
    line=dict(id=i,price=dict(currency='PLN',amount='180.00'),originalPrice=total,quantity=1,boughtAt=DATE,
              offer=dict(name='Converse A12563C nowe z metką EU 37'))
    return dict(payment=dict(type='ONLINE',paidAmount=total,finishedAt=DATE),summary=dict(totalToPay=total),
                status='READY_FOR_PROCESSING',fulfillment=dict(status='PICKED_UP'),lineItems=[line])


class Orders(unittest.TestCase):
    def stats(self, *rows):
        return sold7.private_stats(rows,INDEX,AT)

    def test_paid_not_original_or_shipping(self):
        order=allegro()
        order['buyer']=dict(email='private.example',name='Sensitive')
        row,=self.stats(('allegro',order),('vinted',vinted()),('vinted',vinted(2)))
        self.assertEqual((row['count'],row['p25'],row['median'],row['reliable']),(3,180,180,True))
        self.assertNotIn('private',json.dumps(row))
        self.assertNotIn('Sensitive',json.dumps(row))

    def test_reject_refunds_bundles_unknown_shipping_and_wrong_currency(self):
        a=allegro()
        v=vinted()
        for order in [dict(a,status='CANCELLED'),dict(a,fulfillment=dict(status='SENT')),
                      dict(a,lineItems=[*a['lineItems']]*2),dict(a,payment={}),dict(a,discounts=[{}]),
                      dict(a,lineItems=[dict(a['lineItems'][0],quantity=2)]),dict(a,refunds=[{}])]:
            self.assertFalse(self.stats(('allegro',order)))
        for order in [dict(v,status='PARTIALLY_COMPLETED'),dict(v,items=v['items']*2),dict(v,currency='EUR'),
                      dict(v,amount=170),dict(v,amount=-1),dict(v,created_at='2005-01-01')]:
            self.assertFalse(self.stats(('vinted',order)))

    def test_no_fabricated_votes(self):
        a=('vinted',vinted())
        self.assertEqual(self.stats(a,a,a)[0]['count'],1)
        self.assertFalse(self.stats(a,('vinted',dict(vinted(),status='RETURNED'))))
        outlier=vinted(3)
        outlier['amount']=outlier['items'][0]['price']=1100
        self.assertFalse(self.stats(a,('vinted',vinted(2)),('vinted',outlier))[0]['reliable'])

    def test_strict_variant(self):
        for text in ['Converse A12563C EU 37', 'Converse A12563C EU 38 NWT',
                     'Converse A12563C EU 37 NWT used','Converse A12563C NWT EU 36 EU 37',
                     'Converse A12563C A12562C EU 37 DS','Converse A12563C DS EU 36-39']:
            self.assertIsNone(sold7.variant(INDEX,text),text)

    def test_one_listing_is_not_a_sale(self):
        table=[['ITEM','SOLD FOR','DATE'],['Converse A12563C EU 37','$25.65','2026-11-27'],
               ['Converse A12563C A12562C EU 37','$99','2026-11-28'],['Converse A12563C EU 37','80 zł','2026-11-28']]
        s=sold7.public_stats(ITEM,'ebay',table,AT,'Converse A12563C',4)
        self.assertEqual(len(s['matches']),1)
        self.assertEqual(s['matches'][0]['usd'],25.65)
        self.assertNotIn('p25',s)
        self.assertFalse(sold7.public_stats(ITEM,'ebay',[['ITEM','PRICE']],AT,'q',3))

    def test_orders_use_fixed_read_endpoints(self):
        def read(host,path,headers):
            if host=='api.allegro.pl':
                self.assertIn('fulfillment.status=PICKED_UP',path)
                return dict(checkoutForms=[allegro()])
            self.assertEqual(host,'pro.svc.vinted.com')
            self.assertTrue(headers.get('X-Vpi-Hmac-Sha256'))
            if path.endswith('/1'):
                return vinted()
            if '?' in path:
                return dict(orders=[])
            return dict(orders=[dict(id=1,status='COMPLETED',created_at=DATE)])
        with patch.object(sold_sync.time,'time',return_value=AT):
            self.assertEqual(sold_sync.vinted('test,example',read),[vinted()])
            self.assertEqual(sold_sync.allegro('test',read),[allegro()])

    def test_no_network_after_quota_and_no_ids_in_output(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            state=root/'budget.json'
            snap=root/'summary.json'
            state.write_text(json.dumps(dict(used=[AT-3,AT-2])))
            raw='source;transaction_id;brand;sku;size;condition;quantity;sold_at;sold_pln;status\n'
            raw+='vinted;private-value;Converse;A12563C;37;DS;1;'+DATE+';170,25;COMPLETED\n'
            (root/'sold.csv').write_text(raw)
            with patch.multiple(sold_sync,PRIVATE=root,ROOT=root,STATE=state,SNAP=snap), \
                    patch.object(sold_sync.time,'time',return_value=AT), patch.object(sold_sync,'lookup') as lookup:
                result=sold_sync.run([ITEM])
                self.assertEqual(result['groups'],1)
                self.assertEqual(result['remaining'],0)
                self.assertNotIn('private-value',snap.read_text())
                lookup.assert_not_called()

    def test_daily_bound_and_refusal_pause(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            with patch.multiple(sold_sync,PRIVATE=p,ROOT=p,STATE=p/'budget.json',SNAP=p/'summary.json'), \
                    patch.object(sold_sync.time,'time',return_value=AT), \
                    patch.object(sold_sync,'lookup',side_effect=sold_sync.Refused(429,100000)) as lookup:
                sold_sync.run([ITEM])
                sold_sync.run([ITEM])
                lookup.assert_called_once()
                self.assertEqual(json.loads((p/'budget.json').read_bytes())['pause'],AT+100000)

import json
import unittest
from unittest.mock import patch

from scanner import compare7, drops7, engine7, resell_radar
from scanner.connectors import html, cards
from scanner.models import Offer
from scripts import auto_prices

NOW = 1798244500


def product(**kw):
    d = dict(price=100, url='https://outlet.pl/item', source_type='store', fee=20,
             brand='adidas', sku='HN4496', proof='code', exact_n=1, resell_source='code',
             sizes=['M'], check='confirmed', size_tier='HOT', liquidity=55, condition_grade='DS',
             stamp=NOW, read=NOW, resell_gross_pln=250, sure=True, confidence_score=80,
             shops=[dict(kind='exact', live=True, url='https://other.pl/item', price=350, at=NOW)])
    return dict(d, **kw)


def quote(host, price, **fields):
    d = dict(priceCurrency='PLN', price=price, url='https://'+host+'/item', seller=dict(name=host),
             availability='https://schema.org/InStock', itemCondition='https://schema.org/NewCondition',
             shippingDetails=dict(shippingRate=dict(value=10, currency='PLN'),
                                  shippingDestination=dict(addressCountry='PL')))
    return dict(d, **fields)


def page(*shops, **fields):
    d = dict(productID='12345', name='adidas Classics', brand=dict(name='Adidas'), mpn='HN4496',
             size=dict(name='M'), offers=dict(offers=list(shops)))
    return '<script type="application/ld+json">'+json.dumps({'@type':'Product', **d, **fields})+'</script>'


class PriceProofTest(unittest.TestCase):
    def test_net_50_after_stress_and_cheap_competitor_veto(self):
        f = resell_radar.assess(product(), NOW)
        self.assertTrue(50 <= f['stress_net'] < 100)
        self.assertIsNone(resell_radar.assess(product(retail_ceiling=150), NOW))
        cheap = dict(product()['shops'][0], price=130)
        self.assertIsNone(resell_radar.assess(product(shops=[cheap]), NOW))

    def test_first_sighting_and_wrong_size_are_not_history(self):
        for history in (dict(low30=599), dict(low30=599, prev=620, drop_size='L')):
            e = resell_radar.price_evidence(product(history=history, original=900), NOW)
            self.assertEqual(e['status'], 'unknown')

    def test_discount_uses_lower_prior_minimum(self):
        d = product(price=187.99, omnibus=234.99, original=469.99)
        self.assertEqual(resell_radar.price_evidence(d,NOW)['pct'], 20)
        d.update(history=dict(prev=260, low30=170, drop_size='M'))
        self.assertEqual(resell_radar.price_evidence(d,NOW)['status'], 'ordinary')

    def test_no_confirmation_on_empty_response(self):
        o = Offer('id','test','adidas Classics','adidas','https://eastend.pl/item',100,sizes=['M'])
        with patch.object(html, 'fetch', return_value=(200, '')):
            html.enrich_product_page(o)
        self.assertEqual(o.detail_status, 'unknown')
        self.assertEqual(engine7.fair_sizes(product(domain='eastend.pl'),dict(reader=3))['check'],'unknown')

    def test_skstore_disabled_sizes(self):
        data = '<ul class="size__list"><input name="size" value="L" data-disabled="true"><input name="size" value="M" data-availability="2"></ul>'
        self.assertEqual(html.page_stock(data,'https://skstore.eu/item','apparel'),['M'])

    def test_mismatched_event_price_rejected(self):
        store = dict(id='test', name='test', currency='PLN')
        body = """<li class="product-listing__item"><a class="listing-product__link" href="/shoe"
        data-ga='{"currency":"PLN","item_name":"Nike Dunk","price":80,"item_id":"DD1391-100"}'></a>
        <div class="listing-product__price">80,00 zł</div><div class="listing-product__sizes">40 · 42</div>"""
        for price, n in [('80,00',1),('70,00',0)]:
            self.assertEqual(len(cards.parse_sx(body.replace('80,00',price),store,{},'https://skstore.eu/')),n)

    def test_43einhalb_adapter_uses_supplied_fx(self):
        body = '{"products":[{"name":"Nike Dunk Low","url":"/sneaker/001","price":{"currency":"EUR","current":49,"regular":140},"styleCode":"DD1391-100","sizes":["42"]}]}'
        st = dict(id='v7_einhalb43',name='43einhalb',url='https://www.43einhalb.com/sale',currency='EUR')
        o, = html.parse_page(body,st,{'EUR':4})
        self.assertEqual((o.price_pln,o.original_price_pln),(196,560))

    def test_code_and_size_required(self):
        d = product()
        link = 'https://modao.pl/12345?rozmiar=M'
        def read(**kw):
            return compare7.parse(page(quote('peer.pl',210),**kw), d, 'M',link,NOW)
        self.assertEqual(read(mpn='HN4497'), [])
        self.assertEqual(read(size=dict(name='S')), [])
        rows = read()
        key = compare7.query(d)+'|M'
        compare7.attach(d, {key:dict(rows=rows,at=NOW)},NOW)
        self.assertEqual(d['retail_ceiling'],210)
        d2=product()
        compare7.attach(d2,{key:dict(rows=rows,at=NOW)},NOW+86400)
        self.assertNotIn('retail_ceiling',d2)

    def test_repeat_merchant_is_not_a_comparison(self):
        d=product()
        def fetch(url,**kwargs):
            if 'szukaj' in url:
                return 200,'<a href="/12345">'
            return 200,page(quote('outlet.pl',99),quote('other.pl',250,availability='https://schema.org/OutOfStock'))
        cache = compare7.refresh([d],{},NOW,fetch=fetch)
        compare7.attach(d,cache,NOW)
        self.assertTrue(d['comparisons'][0]['own'])
        self.assertNotIn('retail_ceiling',d)

    def test_gap_requires_delivery_and_independent_in_stock_rival(self):
        info = dict(url='https://modao.pl/12345?rozmiar=M',pid='12345',size='M',price=100)
        buy = quote('one.pl',100)
        def read(a,b):
            return drops7.parse_product(page(a,b),info,NOW)
        self.assertIsNone(read(buy,quote('two.pl',330,availability='https://schema.org/OutOfStock')))
        self.assertIsNone(read(buy,quote('two.pl',330,seller=dict(name='Marketplace(one.pl)'))))
        self.assertIsNone(read(dict(buy,shippingDetails={}),quote('two.pl',330)))
        self.assertIsNone(read(buy,quote('two.pl',125)))
        row=read(buy,quote('two.pl',330))
        self.assertGreater(row['target'], row['cost']+50)
        self.assertNotIn('profit',row)

    def test_auto_stops_at_consent_and_captcha(self):
        for url,status,body in [('https://consent.google.com/',200,''), ('https://www.google.com/',429,''),
                                ('https://lens.google.com/',200,'Nietypowy ruch')]:
            self.assertTrue(auto_prices.blocked(url,status,body))
        with patch.object(auto_prices.bridge, 'captcha_until', return_value=NOW+600):
            self.assertEqual(auto_prices.scan()['status'],'cooldown')

    def test_code_preview_never_invents_live_stock(self):
        job=dict(mode='code',brand='adidas',sku='HN4496',domain='other.pl')
        rows=[dict(url='https://store.pl/HN4496?track=x',lens_price=220),
              dict(url='https://foo.pl/HN4497?ref=HN4496',lens_price=499)]
        out=auto_prices.preview(job,dict(matched_urls=rows),NOW)
        self.assertEqual(out['count'],1)
        self.assertFalse(out['live_stores'][0]['live'])
        self.assertNotIn('?',out['live_stores'][0]['url'])

    def test_failed_search_preserves_direct_record(self):
        known={'a':dict(stamp=NOW-1,live_stores=[dict(price=160)])}
        engine7.merge_previews(known,{'a':dict(stamp=NOW,count=0,lens_try=NOW)},NOW)
        self.assertEqual(known['a']['live_stores'][0]['price'],160)
        self.assertEqual(known['a']['lens_try'],NOW)

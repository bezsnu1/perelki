"""Testy v18: tylko rozmiary, które są w magazynie, i tylko promocje z forów, które jeszcze działają."""
import json
import time
import unittest
from unittest.mock import patch
from urllib.parse import quote

from scanner import engine7, radar7, valuation7
from scanner.connectors import deals_rss, html, outlets
from scanner.models import Offer

NOW = int(time.time())


def eastend(stock):
    ids = {'26': 245, '27': 241, '28': 243}
    combos = [dict(id=i, url='https://eastend.pl/x', attributes={'1': ids[s], '2': 5}, inStock=ok) for i, (s, ok) in enumerate(stock.items())]
    options = ''.join(f'<option value="{ids[s]}" >{s}</option>' for s in stock)
    return ('<script>var eastendProductPage = ' + json.dumps(dict(enabled=True, groupKinds={'1': 'size', '2': 'color'}, combinations=combos)) + ';</script>'
            '<select class="form-select" id="input_1_815" data-product-attribute="1" name="group[1]"> ' + options + ' </select>'
            '<select class="form-select" id="input_2_815" data-product-attribute="2" name="group[2]"> <option value="5" selected="selected">Czarny</option> </select>')


def mig(rows, first='S'):
    variants = [dict(label=size, offer=dict(id=7 if ok else 0, name='', add_to_cart=ok, discount=None, _embedded=dict(promoPrice=None), link=link)) for size, ok, link in rows]
    return '<script>window.app="' + quote(json.dumps(dict(slug='size_eu', values=[dict(name=first)], variant_product_offer=variants), separators=(',', ':'))) + '"</script>'


def tiles(rows):
    def tab(kind):
        return (f'<div class="size-tab is-{kind} js-sizes-tab " > ' + ' '.join(
            f'<div class="size-item {"" if ok else "size-unavailable"}"> <span class="size-text js-size-item" data-size-id="{i}" data-size-name="{s}"> {s} </span></div>'
            for i, (s, ok) in enumerate(rows)) + '</div>')
    return tab('euSizes') + tab('usSizes')


def rgol(rows):
    return ('<script>data.variants = ' + json.dumps([dict(variant_id=i, deleted=False, stock=n, remaining_amount=n, attributes={
        '128': dict(attribute_behaviour='Rozmiar', attribute_name='Rozmiar', value=s)}) for i, (s, n) in enumerate(rows)]) + ';</script>')


def outlet(rows, price='19.99'):
    return ('"price":"' + price + '"<ul data-eg-attributes="191">' + ''.join(
        f'<li data-eg-value="{i}" data-eg-attrname="{s}" data-eg-issalable="{str(ok).lower()}"> <span>{s}</span> </li>' for i, (s, ok) in enumerate(rows))
            + '</ul><a class="cat-item">Polecane <span class="availsize">M</span> <span class="availsize">XXL</span></a>')


HERE = '/nike-t-shirt-zielony-hv5002-017'
OTHER = '/nike-t-shirt-czarny-hv5002-010'
SHOP = 'https://sklep.sizeer.com' + HERE


def offer(url=SHOP, sizes=(), **kw):
    return Offer('s', 'Sklep', 'Nike T-shirt damski HV5002-017', 'Nike', url, kw.pop('price', 80), 200, sizes=list(sizes), category=kw.pop('category', ''), **kw)


class StockTest(unittest.TestCase):
    CASES = {
        'eastend': (eastend({'26': False, '27': False, '28': True}), 'https://eastend.pl/x', ['28']),
        'sizeer': (mig([('XS', True, HERE), ('S', False, HERE), ('M', False, HERE)]), SHOP, ['XS']),
        'jd, inny kolor na tej samej stronie': (mig([('S', True, '/meskie/szorty' + HERE), ('M', False, HERE), ('L', True, OTHER)]), 'https://jdsports.pl' + HERE, ['S']),
        '50style': (tiles([('XS', False), ('S', True), ('M', True), ('L', False)]), 'https://50style.pl/x', ['S', 'M']),
        '50style, rozmiary łączone': (tiles([('XS/S', True), ('M/L', False)]), 'https://50style.pl/x', ['XS/S']),
        'r-gol': (rgol([('XS', 2), ('S', 0), ('XXL', 1)]), 'https://r-gol.com/x', ['XS', 'XXL']),
        'outlet46, bez rozmiarów polecanych rzeczy': (outlet([('XS', True), ('S', False)]), 'https://www.outlet46.de/x', ['XS']),
    }

    def test_only_sizes_in_stock(self):
        for name, (body, url, want) in self.CASES.items():
            with self.subTest(name):
                self.assertEqual(html.page_stock(body, url), want)
                self.assertEqual(html.parse_product_page_details(body, '', url)[0], want)
                self.assertFalse(html.is_out_of_stock(body, '', url))

    def test_everything_sold_is_not_the_same_as_unknown(self):
        sold = {
            'https://eastend.pl/x': eastend({'26': False, '27': False}), SHOP: mig([('XS', False, HERE), ('S', False, HERE)]),
            'https://50style.pl/x': tiles([('S', False), ('M', False)]), 'https://r-gol.com/x': rgol([('S', 0)]),
            'https://www.outlet46.de/x': outlet([('S', False)]),
        }
        for url, body in sold.items():
            with self.subTest(url):
                self.assertEqual(html.page_stock(body, url), [])
                self.assertEqual(html.parse_product_page_details(body, '', url)[0], [])
                self.assertTrue(html.is_out_of_stock(body, '', url))
        for body in ('', '<select name="size"><option>S</option><option>M</option></select>', mig([('XS', True, OTHER)]), rgol([('UNI', 0)]),
                     'eastendProductPage = {bad', 'data.variants = [1,2]', outlet([('Einheitsgröße', True)])):
            self.assertIsNone(html.page_stock(body, SHOP))
        self.assertIsNone(html.page_stock(rgol([('S', 0), ('JR 128', 3)]), 'https://r-gol.com/x'))      # coś jest, ale nie wiemy, jaki to rozmiar

    def test_page_corrects_the_list_and_marks_sold_out(self):
        for body, had, sizes, sold in ((mig([('XS', True, HERE), ('S', False, HERE)]), ['S', 'M'], ['XS'], False),
                                       (mig([('XS', False, HERE)]), ['S'], [], True)):
            o = offer(sizes=had)
            with patch.object(html, 'fetch', return_value=(200, body)):
                html.enrich_product_page(o)
            self.assertEqual((o.sizes, bool(o.out_of_stock)), (sizes, sold))

    def test_outlet46_page(self):
        for rows, state, sizes in (([('XS', True), ('S', False)], 'confirmed', ['XS']), ([('S', False)], 'sold', ['L'])):
            o = offer('https://www.outlet46.de/x', sizes=['L'], price=19.99)
            with patch.object(outlets, 'fetch', return_value=(200, outlet(rows))):
                self.assertEqual(outlets.verify(o, 'outlet46', 1), state)
            self.assertEqual(o.sizes, sizes)

    def test_sizes_read_by_older_code_are_not_shown_nor_remembered(self):
        row = dict(id='a', url='https://50style.pl/x', domain='50style.pl', sizes=['S', 'M', 'L'], check='confirmed', stamp=NOW, read=NOW)
        self.assertEqual(engine7.fair_sizes(row, dict(reader=2))['sizes'], [])
        self.assertEqual(engine7.fair_sizes(row, dict(reader=engine7.READER)), row)
        self.assertEqual(engine7.fair_sizes(dict(row, domain='mandm.com'), {})['sizes'], ['S', 'M', 'L'])
        self.assertEqual(engine7.fair_sizes(dict(row, domain='outlet46.de', check='unknown'), {})['sizes'], ['S', 'M', 'L'])      # rozmiary z listy są dobre


RSS = '''<rss><item><title>{title}</title><link>https://www.pepper.pl/promocje/{n}</link><pepper:merchant name="adidas" price="{price}"/>
<description><![CDATA[{desc}]]></description></item></rss>'''


class ForumTest(unittest.TestCase):
    STORE = dict(id='f', name='Forum', url='https://www.pepper.pl/rss', currency='PLN')

    def parse(self, title, desc='', price='100zł'):
        return deals_rss.parse_rss(RSS.format(title=title, desc=desc, price=price, n=1), self.STORE, {'PLN': 1, 'EUR': 4.3})

    def test_price_for_chosen_people_is_not_a_deal(self):
        for title in ('Adidas Essentials Hooded Jacke (CB) [AdiClub Member]', 'adidas Hoodie mit Corporate Benefits', 'Nike Tee + Geschenkgutschein', 'Bluza adidas dla studentów'):
            self.assertEqual(self.parse(title), [], title)
        self.assertEqual(len(self.parse('adidas Trefoil T-Shirt', 'mit CB sogar 10% weniger')), 1)      # cena z tytułu działa dla każdego

    def test_shoe_range_means_every_size(self):
        def sizes(title):
            return deals_rss._extract_sizes(title, '', 'footwear')
        self.assertEqual(sizes('Buty damskie rozm:36-40 (możliwe 134.55zl)'), ['36', '37', '38', '39', '40'])
        self.assertEqual(sizes('Sneakersy 38,5–41 za 120 zł'), ['38.5', '39', '40', '41'])
        self.assertEqual(sizes('Baskets tailles 40 à 42,5'), ['40', '41', '42', '42.5'])
        self.assertEqual(sizes('Sneaker 38 - 45€'), [])
        self.assertEqual(deals_rss._extract_sizes('Bluza rozm: 36-40', '', 'hoodies'), [])

    def test_expired_deal_is_dropped(self):
        for body, state in (('{"isExpired":true}', 'sold'), ('&quot;isExpired&quot;:false', 'unknown'), ('', 'unknown')):
            with patch.object(deals_rss, 'fetch', return_value=(200, body)):
                self.assertEqual(deals_rss.verify(offer('https://www.pepper.pl/promocje/1')), state)
        with patch.object(deals_rss, 'fetch', return_value=(403, '')):
            self.assertEqual(deals_rss.verify(offer('https://www.pepper.pl/promocje/1')), '403')

    def test_expired_deal_does_not_return_from_an_older_scan(self):
        base = dict(id='a', brand='Nike', title='Nike Bluza', price=80.0, original=300.0, url='https://www.pepper.pl/promocje/1', domain='pepper.pl', garment='hoodie',
                    gender='m', sizes=['M', 'L'], source_type='rss', basket_cost=80.0, cost=90.0, est_mid=40.0, liquidity=70, est_grade='B', stamp=NOW,
                    store_id='f', shoe=False, score=1, radar=True, goal=35, shipping_unknown=False, target_ok=False, profit=None, check='unknown')
        new = dict(format=7, reader=3, items=[], removed={'a': NOW - 600})
        self.assertEqual(engine7.combine([new, dict(format=7, items=[base])], NOW), [])
        self.assertEqual(len(engine7.combine([dict(format=7, items=[base])], NOW)), 1)
        self.assertEqual(engine7.combine([dict(format=7, items=[dict(base, title='adidas Jacke (CB)')])], NOW), [])

    def test_forum_abroad_is_never_sure(self):
        lens = dict(source='lens', low=200, p25=220, median=260, count=12, trusted_count=6, trusted_p25=220, trusted_med=260, confidence='high', stamp=NOW)
        def tier(**kw):
            d = dict(id='a', brand='Nike', title='Nike Bluza Tech Fleece (DD1234-010)', sku='DD1234010', price=80.0, original=400.0, url='https://x.pl/a', domain='pepper.pl',
                     source_type='rss', merchant='adidas', garment='hoodie', sizes=['M'], basket_cost=80.0, cost=90.0, est_mid=40.0, liquidity=70, est_grade='B', stamp=NOW)
            return valuation7.value(dict(d, **kw), lens, NOW, .1)['tier']
        self.assertEqual(tier(), 'verified')
        self.assertEqual(tier(domain='mydealz.de'), 'thin')
        self.assertEqual(tier(domain='mydealz.de', merchant='PickSport'), 'verified')
        store = tier(source_type='store', basket_cost=115.0), tier(basket_cost=115.0)
        self.assertEqual(store, ('verified', 'thin'))      # forum nie podaje kosztu dostawy, więc zapas musi być większy


if __name__ == '__main__':
    unittest.main()

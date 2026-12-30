"""Nowe sklepy, kody ukryte na stronach, Lens po zdjęciu, skan raz na dobę i karta oferty bez cen z Vinted."""
import json
import re
import subprocess
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scanner import compare7, engine7, market7, radar7, sources7, valuation7
from scanner.connectors import html, outlets
from scanner.models import Offer
from scripts import daily_report, lens_live_helper
from tests.test_hardening_regressions import _run_js_extractor

NOW = int(time.time())

ROOT = Path(__file__).resolve().parents[1]
CFG, STORES = sources7.config(ROOT, 'local')
BOARD = (ROOT / 'scanner/board7.html').read_text('utf8')


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj) + '</script>'


def offer(url, brand, price=100, **kw):
    return Offer('s', 'S', brand + ' rzecz', brand, url, price, **kw)


class NewShops(unittest.TestCase):
    def tile(self, price='<span>99,90 zł</span>'):
        return ('<li data-testid="productTile-123"><a href="/p/nike/bluza-1?x=1">'
                '<p data-testid="brandName">Nike</p><p data-testid="productName">Bluzka sportowa \'Club\'</p>'
                '<img alt="Nike Bluzka w kolorze czarny: przód" data-testid="productImageView" '
                'src="https://cdn.aboutstatic.com/a.jpg?w=1">'
                '<div data-testid="finalPrice">' + price + '</div>'
                '<div data-testid="originalPrice"><span>249,90 zł</span></div>'
                '<div data-testid="SizesContainer">Dostępne rozmiary: S, M REGULAR</div></a></li>')

    def test_aboutyou_list(self):
        store = STORES['v7_aboutyou_nike_bluzy']
        o, = outlets.parse(self.tile(), store, {'PLN': 1})
        self.assertEqual((o.price_pln, o.original_price_pln, o.sizes), (99.9, 249.9, ['S', 'M']))
        self.assertEqual(o.url, 'https://www.aboutyou.pl/p/nike/bluza-1')
        self.assertIn('Bluza sportowa', o.title)
        self.assertIn('czarny', o.title)
        # „od” dotyczy tylko części rozmiarów
        self.assertFalse(list(outlets.parse(self.tile('<span> od 99,90 zł</span>'), store, {'PLN': 1})))

    def test_aboutyou_product_page(self):
        def page(*rows):
            return ld({'@type': 'ProductGroup', 'hasVariant': [
                {'@type': 'Product', 'size': s, 'offers': {'price': p, 'priceCurrency': 'PLN',
                 'availability': 'https://schema.org/' + a}} for s, p, a in rows]})
        for rows, want in (([('S', 99.9, 'OutOfStock'), ('M', 99.9, 'InStock')], 'confirmed'),
                           ([('S', 99.9, 'OutOfStock')], 'sold'), ([], 'unknown')):
            o = offer('https://www.aboutyou.pl/p/a', 'Nike', 99.9)
            with patch.object(outlets, 'fetch', return_value=(200, page(*rows))):
                self.assertEqual(outlets.verify(o, 'aboutyou', 1), want)
            if want == 'confirmed':
                self.assertEqual(o.sizes, ['M'])

    def test_futbolemotion_list_and_code(self):
        row = {'@type': 'Product', 'productId': 1, 'name': 'Tiro 23', 'image': 'https://x.pl/a.jpg',
               'url': 'https://pl.futbolemotion.com/pl/kup/bluza/adidas/tiro-23',
               'offers': {'price': 89.99, 'priceCurrency': 'PLN', 'availability': 'InStock',
                          'extraPriceData': [{'name': 'OriginalPrice', 'value': '199,99 zł'}]}}
        store = STORES['v7_futbolemotion_outlet']
        o, = outlets.parse(ld(row), store, {'PLN': 1})
        self.assertEqual((o.brand, o.price_pln, o.original_price_pln), ('adidas', 89.99, 199.99))
        gone = dict(row, offers=dict(row['offers'], availability='OutOfStock'))
        self.assertFalse(list(outlets.parse(ld(gone), store, {'PLN': 1})))
        item = ld({'@type': 'Product', 'sku': 'HK7651', 'offers': dict(row['offers'], availability='https://schema.org/InStock')})
        with patch.object(outlets, 'fetch', return_value=(200, item)):
            self.assertEqual(outlets.verify(o, 'futbolemotion', 1), 'unknown')   # rozmiaru strona nie podaje
        self.assertEqual(o.sku, 'HK7651')

    def test_tradeinn_list(self):
        def tile(name):
            return ('<a href="/dressinn/pl/x/1/p" title="x"><img class="js-image_list_product" data-src="https://x.pl/a.jpg">'
                    '<p class="js-nombre_producto_listado">' + name + '</p><p class="js-precio_producto">zł 79.99</p></a>')
        rows = list(outlets.tradeinn(tile('adidas Bluza Essentials') + tile('adidas Bluza Odnowiony')))
        self.assertEqual([(r['title'], r['price']) for r in rows], [('adidas Bluza Essentials', '79.99')])

    def test_new_shops_are_configured_with_known_shipping(self):
        for conn in ('aboutyou', 'futbolemotion', 'tradeinn'):
            mine = [s for s in STORES.values() if s['connector'] == conn]
            self.assertTrue(mine, conn)
            self.assertTrue(all(s['shipping_to_pl'] > 0 for s in mine), conn)


class HiddenCodes(unittest.TestCase):
    def test_codes(self):
        for body, brand, host, want in (
                ('"sku":"2005-AJW4751-1-L" "sku":"2005-AJW4751-1-M"', 'adidas', 'otrium.pl', 'JW4751'),
                ('"sku":"2005-AJW4751-1-L" "sku":"2005-AJW4752-1-L"', 'adidas', 'otrium.pl', ''),
                ('"sku":"CW-24947-8902"', 'Carhartt WIP', 'eastend.pl', 'I0249478902'),
                ('"sku":"684719 30"', 'Puma', 'xwearfactory.pl', '68471930'),
                ('"sku":"2005-AJW4751-1-L"', 'adidas', 'inny.pl', '')):
            got = html.shop_code(body, brand, host)
            self.assertEqual(got.replace('-', ''), want, (host, body))


class Comparison(unittest.TestCase):
    def test_best_matching_result_goes_first(self):
        card = '<a href="/{}?rozmiar=M"><h3 class="card-name">{}</h3><p class="card-meta">adidas</p></a>'
        body = card.format(11111, 'Buty Samba') + card.format(22222, 'Bluza Tiro 24 Competition') + card.format(33333, 'Bluza Essentials')
        urls = compare7.product_urls('https://modao.pl/szukaj?q=x', body, 'M', 'adidas bluza Tiro 24 Competition')
        self.assertEqual([re.search(r'/(\d+)\?', u)[1] for u in urls], ['22222', '33333', '11111'])
        self.assertEqual(compare7.product_urls('https://modao.pl/szukaj?q=x', body, '<M>'), [])


class DailyScan(unittest.TestCase):
    ITEM = dict(id='x', store_id='shop', shoe=False, score=1, target_ok=False, radar=False, cost=50, stamp=1000)

    def test_only_full_pc_scan_lives_a_day(self):
        for node, fast, daily in (('laptop', False, True), ('laptop', True, False), ('cloud', False, False)):
            feed = engine7.snapshot(node, fast, [dict(self.ITEM)], [], 1000, {})
            self.assertEqual(bool(feed['items'][0].get('daily')), daily)
            self.assertEqual(bool(engine7.combine([feed], 1000 + 80000)), daily)
            self.assertFalse(engine7.combine([feed], 1000 + engine7.DAILY_AGE + 1))


class JacketLimit(unittest.TestCase):
    def test_good_jacket_may_cost_more_than_a_hoodie(self):
        cfg = dict(CFG)

        def passes(title, price):
            o = Offer('s', 'S', title, 'Nike', 'https://shop.pl/p/1', price, price * 4, category='apparel', sizes=['M'])
            return bool(radar7.classify(o, {}, None, None, cfg))
        self.assertTrue(passes('Nike Sportswear Windrunner kurtka męska', 245))
        self.assertFalse(passes('Nike Sportswear Windrunner kurtka męska', 320))
        self.assertFalse(passes('Nike Sportswear Club bluza męska', 245))


class LensPhoto(unittest.TestCase):
    def run_lens(self, cards, title):
        body = 'Dopasowania wizualne\n' + ''.join(f"{t}\n{p} zł\n{s}\n" for t, p, s, _, _ in cards)
        links = [dict(href=u, text=f"{t} {p} zł {s} {note}") for t, p, s, u, note in cards]
        return _run_js_extractor('lens_extractor.js',
                                 f"extractPerelkiMarket('Carhartt WIP','outlet.pl',false,'pants','',{json.dumps(title)})", body, links)

    def test_same_garment_counts_before_lookalikes(self):
        r = self.run_lens([
            ('Carhartt WIP Pierce Pant Double Knee', 420, 'Zalando', 'https://www.zalando.pl/carhartt-pierce-1.html', ''),
            ('Carhartt WIP Pierce Pant Double Knee', 399, 'Answear', 'https://answear.com/p/carhartt-pierce-2', ''),
            ('Carhartt WIP Simple Pant', 120, 'Sizeer', 'https://sizeer.com/carhartt-simple-3', ''),
            ('Carhartt WIP Pierce Pant Double Knee', 90, 'Modivo', 'https://modivo.pl/p/carhartt-pierce-4', 'wyprzedane'),
        ], 'Spodnie damskie Carhartt WIP Pierce Pant Double Knee')
        self.assertEqual(r['same_count'], 2)
        self.assertEqual(sorted(x['price'] for x in r['stores'] if x.get('same')), [399, 420])
        self.assertTrue(all(x['url'].startswith('https://') for x in r['stores'] if x.get('same')))
        self.assertNotIn(90, [x['price'] for x in r['stores']])

    def test_web_results_name_the_shop_not_the_title(self):
        title = 'Carhartt WIP Pierce Pant Double Knee'
        body = f'Dopasowania wizualne\n420 zł\nZalando\n{title}\nWyniki wyszukiwania w sieci\n{title} | Answear\n399 zł\nOpis bez linku\n111 zł\n'
        links = [dict(href='https://www.zalando.pl/carhartt-pierce-1.html', text=f'420 zł Zalando {title}'),
                 dict(href='https://answear.com/p/carhartt-pierce-2', text=f'{title} | Answear 399 zł')]
        r = _run_js_extractor('lens_extractor.js',
                              f"extractPerelkiMarket('Carhartt WIP','outlet.pl',false,'pants','',{json.dumps(title)})", body, links)
        self.assertEqual({x['store']: x['price'] for x in r['stores']}, {'Zalando': 420, 'answear.com': 399})

    def test_two_products_of_one_shop_do_not_mix(self):
        text = '728 zł Zalando Carhartt WIP Simple Pant'
        links = [dict(href='https://www.zalando.pl/carhartt-simple-1.html', text=text,
                      boxText=text + ' Carhartt WIP Pierce Pant Double Knee',
                      siblingHrefs=['https://www.zalando.pl/carhartt-pierce-2.html'])]
        r = _run_js_extractor('lens_extractor.js',
                              "extractPerelkiMarket('Carhartt WIP','outlet.pl',false,'pants','','Carhartt WIP Pierce Pant Double Knee')",
                              'Dopasowania wizualne\n728 zł\nZalando\nCarhartt WIP Simple Pant\n', links)
        self.assertFalse(any(x.get('same') for x in r['stores']))

    def test_card_keeps_only_safe_links(self):
        now = 1_800_000_000
        rows = [dict(store='A sklep', price=200, url='https://a.pl/p/1', same=True), dict(store='B sklep', price=100, url='javascript:alert(1)'),
                dict(store='C sklep', price=150, url='https://www.vinted.pl/items/1'), dict(store='A sklep', price=90)]
        got = market7.visual_prices(dict(domain='x.pl', lens_live=dict(source='lens', stamp=now, stores=rows)), now)
        self.assertEqual([(x['store'], x['price'], x.get('url', '')) for x in got],
                         [('A sklep', 200, 'https://a.pl/p/1'), ('B sklep', 100, ''), ('C sklep', 150, '')])

    def test_three_agreeing_shops_are_strong(self):
        self.assertTrue(valuation7._strong_lens(dict(same_count=3), 200, 220))
        self.assertFalse(valuation7._strong_lens(dict(same_count=3), 200, 200 * valuation7.AGREE + 50))
        self.assertFalse(valuation7._strong_lens(dict(same_count=2), 200, 220))


class DailyReport(unittest.TestCase):
    def item(self, **kw):
        return dict(dict(id='1', title='Bluza [Tech]', url='https://a.pl/x', domain='a.pl', brand='Nike', price=60, cost=73, sizes=['M'], tier='verified',
                         sure=True, proof='code', lens_profit=52.4, discount=70, est_mid=50, shops=[]), **kw)

    def test_only_confirmed_prices_are_called_deals(self):
        items = [self.item(shops=[dict(store='b.pl', price=180, url='https://b.pl/x', kind='exact')]),
                 self.item(id='2', title='Niepewna', sure=False), self.item(id='3', title='Zagadka', tier='guess', lens_profit=None)]
        text = daily_report.report(items, dict(ok=True, at=NOW, seconds=420, pushed=True), dict(worth_checked=4, worth_total=9), now=NOW)
        deals, maybe = text.split('**Sprawdzone okazje**')[1].split('**Duże przeceny')
        self.assertIn('[Bluza (Tech)](https://a.pl/x)', deals)
        self.assertIn('ten sam kod', deals)
        self.assertNotIn('Niepewna', text)
        self.assertNotIn('zysk', maybe)
        self.assertIn('7 min', text)

    def test_report_links_a_shop_that_still_sells_it(self):
        gone = dict(store='c.pl', price=90, url='https://c.pl/x', kind='similar', unavailable=True)
        text = daily_report.line(self.item(shops=[gone, dict(store='d.pl', price=120, url='https://d.pl/x', kind='similar'),
                                                  dict(store='b.pl', price=180, url='https://b.pl/x', kind='similar', live=True)]))
        self.assertIn('https://b.pl/x', text)

    def test_careful_profit_respects_the_cheapest_same_item(self):
        shop = lambda price, **kw: dict(dict(store=str(price), price=price, trusted=True, same=True), **kw)
        offer = dict(brand='Nike', price=60, basket_cost=60, url='https://a.pl/x', domain='a.pl', source_type='store', sku='', hype_line='Tech', sizes=['M'])
        rec = dict(source='lens', confidence='high', count=6, same_count=4, trusted_count=4, trusted_p25=230, trusted_med=250, p25=230, median=250,
                   low=165, stamp=NOW, stores=[shop(165), shop(230), shop(250)])
        out = valuation7.value(offer, rec, NOW)
        self.assertLess(out['lens_resale'], 165)
        self.assertGreater(out['lens_resale_max'], out['lens_resale'])
        rec['stores'][0]['same'] = False
        self.assertGreater(valuation7.value(offer, rec, NOW)['lens_resale'], out['lens_resale'])

    def test_old_scan_is_reported_as_failed(self):
        text = daily_report.report([], dict(ok=True, at=NOW - 86400), {}, now=NOW)
        self.assertIn('nie udał się dziś', text)
        self.assertIn('żadna oferta', text)

    def test_nike_and_adidas_lead_the_price_queue(self):
        q = [(0, 'lens', dict(brand=b)) for b in ('Fila', 'Fila', 'Puma', 'Nike', 'adidas', 'Nike')]
        self.assertEqual([x[2]['brand'] for x in lens_live_helper._mix(q)], ['Nike', 'adidas', 'Puma', 'Nike', 'Fila', 'Fila'])


class Board(unittest.TestCase):
    def test_offer_has_one_vinted_link_and_no_vinted_price(self):
        actions = BOARD[BOARD.index('<div class="actions">'):].split('\n', 1)[0]
        self.assertEqual(actions.count('Vinted ↗'), 1)
        for gone in ('flipHtml', 'saleHtml', 'platRowHtml', 'resellBarHtml'):
            self.assertNotIn(gone, BOARD)

    def test_only_checked_prices_make_a_deal(self):
        code = BOARD[BOARD.index('const marketRows='):BOARD.index('let localSales=null')]
        js = """
        const assert=require('node:assert/strict'),now=()=>1000000,r2=x=>Math.round(x*100)/100;
        """ + code + """
        const at=now()-60,d={price:100,shops:[],peers:[],comparisons:[],previews:[]};
        assert.equal(reference(d),null);
        d.previews=[{store:'a',price:90,at}];                       // podobna rzecz nie wyznacza okazji
        assert.equal(reference(d),null);
        d.previews.push({store:'b',price:200,at,same:true});
        assert.equal(reference(d).saving,50);assert.equal(reference(d).type,'photo');
        d.shops=[{store:'c',price:250,at,kind:'exact'},{store:'d',price:50,at,kind:'exact',mismatch:'colour'}];
        assert.equal(reference(d).type,'code');assert.equal(reference(d).less,150);
        assert.equal(trusted({proof:'lens',lens_resale:150,sure:true}),true);
        for(const x of [{proof:'',lens_resale:150,sure:true},{proof:'code',lens_resale:null,sure:true},
          {proof:'code',lens_resale:150,sure:false},{proof:'code',lens_resale:150,sure:true,clash:'x'}])assert.equal(trusted(x),false);
        """
        subprocess.run(['node', '-e', js], check=True)


if __name__ == '__main__':
    unittest.main()

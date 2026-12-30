"""Testy v17: ten sam kod produktu, ostrożna wycena, brak fałszywych pułapek i brak fałszywych pewniaków."""
import json
import re
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from scanner import engine7, http, match7, page7, radar7, valuation7, value7
from scanner.connectors import html as html_conn, outlets
from scripts import lens_live_helper, lens_store_checker, pc_scan, price_bridge, price_recheck, push_prices

NOW = int(time.time())


def page(name, price, *, sku='', cur='PLN', avail='InStock', title='', body=''):
    product = {'@type': 'Product', 'name': name, 'sku': sku,
               'offers': {'@type': 'Offer', 'price': str(price), 'priceCurrency': cur, 'availability': 'https://schema.org/' + avail}}
    if not cur:
        product['offers'].pop('priceCurrency')
    return ('<html><head><title>' + (title or name) + '</title><script type="application/ld+json">' + json.dumps(product)
            + '</script></head><body><h1>' + name + '</h1>' + body + '</body></html>')


def shop(store, price, kind='exact', live=True, **extra):
    return dict(store=store, price=price, url='https://' + store + '/p/1', match=kind, live=live, in_stock=True if live else None, at=NOW, **extra)


def deal(**kw):
    base = dict(id='a', brand='Nike', title='Nike Bluza Tech Fleece (DD1234-010)', sku='DD1234010', price=80.0, original=400.0,
                url='https://outlet.de/a', domain='outlet.de', garment='hoodie', gender='m', sizes=['M', 'L'], source_type='store',
                basket_cost=85.0, cost=100.0, est_mid=40.0, liquidity=70, est_grade='B', stamp=NOW)
    return dict(base, **kw)


LENS = dict(source='lens', low=200, p25=220, median=260, count=12, trusted_count=6, trusted_p25=220, trusted_med=260, confidence='high', stamp=NOW)


class MatchTest(unittest.TestCase):
    def check(self, html, url, sku, title, garment, brand='adidas', **kw):
        return lens_store_checker.parse_store_page(html, url, brand=brand, sku=sku, title=title, garment=garment, **kw)

    def test_same_code_is_exact_and_other_code_never_is(self):
        good = self.check(page('adidas szorty damskie KD7707', 130, sku='KD7707'), 'https://sklep.pl/adidas-kd7707', 'KD7707', 'adidas shorts KD7707', 'shorts')
        self.assertEqual((good['ok'], good['match'], good['price']), (True, 'exact', 130))
        near = self.check(page('adidas Tiro 24 spodnie dresowe męskie', 130, sku='JM4040'), 'https://sklep.pl/jm4040', 'GT9165', 'adidas spodnie męskie GT9165', 'pants')
        self.assertNotEqual(near.get('match'), 'exact')

    def test_wrong_garment_kids_and_kit_are_refused(self):
        cases = [
            (page('adidas legginsy damskie', 99), 'https://sklep.pl/legginsy', 'adidas shorts damskie', 'shorts'),
            (page('adidas dres dziecięcy junior', 99), 'https://sklep.pl/dres-junior', 'adidas bluza męska', 'hoodie'),
            (page('adidas kurtka Tiro 26 męska', 199), 'https://sklep.pl/kurtka', 'adidas spodnie męskie', 'pants'),
        ]
        for html, url, title, garment in cases:
            with self.subTest(url=url):
                self.assertFalse(self.check(html, url, 'HF1993', title, garment)['ok'])

    def test_blocked_gone_and_unknown_currency(self):
        self.assertEqual(self.check('<html></html>', 'https://www.ceneo.pl/1', 'JY1339', 'adidas bluza', 'hoodie')['reason'], 'blocked_page')
        gone = self.check(page('Pako Jeans spodnie', 179), 'https://sklep.pl/adidas-bluza-jy1339', 'JY1339', 'adidas bluza JY1339', 'hoodie')
        self.assertEqual((gone['ok'], gone['reason']), (False, 'gone_page'))
        cur = self.check(page('adidas bluza JY1339', 50, sku='JY1339', cur=''), 'https://shop.com/jy1339', 'JY1339', 'adidas bluza JY1339', 'hoodie')
        self.assertEqual(cur['reason'], 'currency_unknown')
        sold = self.check(page('adidas bluza JY1339', 50, sku='JY1339', avail='OutOfStock'), 'https://shop.pl/jy1339', 'JY1339', 'adidas bluza JY1339', 'hoodie')
        self.assertEqual(sold['reason'], 'out_of_stock')

    def test_set_price_is_not_a_price_of_one_piece(self):
        for name in ('Komplet Strój Piłkarski Nike Park VII', 'Zestaw 3-pack koszulek', 'adidas Tracksuit', 'Dres męski adidas', 'Trainingsanzug'):
            self.assertTrue(match7.is_set(name), name)
        for name in ('adidas Tracksuit Bottoms', 'Spodnie dresowe', 'Bluza dres Nike', 'Koszulka 1 szt.', 'adidas Tracksuit Jacket', 'Nike Sportswear'):
            self.assertFalse(match7.is_set(name), name)
        kit = page('Komplet Strój Piłkarski Nike Park VII (BV6708-677)', 145, sku='BV6708-677')
        got = self.check(kit, 'https://sklep.pl/komplet-bv6708-677', 'BV6708677', 'Nike koszulka Park VII (BV6708-677)', 'tee', brand='Nike')
        self.assertEqual((got['ok'], got['reason']), (False, 'misfit_set'))

    def test_price_written_as_visible_text(self):
        html = ('<html><head><title>Koszulka Nike BV6708-677</title></head><body><h1>Koszulka Nike BV6708-677</h1><span itemprop="price">69.00</span>'
                '<span itemprop="priceCurrency" content="PLN">zł</span><button>Do koszyka</button></body></html>')
        got = self.check(html, 'https://sklep.pl/koszulka-bv6708-677', 'BV6708677', 'Nike koszulka (BV6708-677)', 'tee', brand='Nike')
        self.assertEqual((got['ok'], got.get('price'), got.get('match')), (True, 69, 'exact'))

    def test_second_hand_shops_are_not_a_reference(self):
        for host in ('vinted.pl', 'olx.pl', 'sprzedajemy.pl'):
            self.assertTrue(match7.second_hand(host), host)
        self.assertFalse(match7.second_hand('answear.com'))


class ValueTest(unittest.TestCase):
    def value(self, d, **rec):
        return valuation7.value(d, dict(LENS, **rec) if rec.get('source') != 'code' else dict(dict(source='code', stamp=NOW), **rec), NOW)

    def test_similar_product_neither_confirms_nor_kills(self):
        alone = self.value(deal())
        for price in (60, 900):
            both = self.value(deal(), live_stores=[shop('a.pl', price, 'similar')])
            self.assertEqual((both['tier'], both['lens_resale']), (alone['tier'], alone['lens_resale']))
            self.assertNotIn('cheapest_live', both)

    def test_cheap_similar_item_makes_a_nameless_offer_uncertain(self):
        plain = deal(sku='', title='Nike Bluza w kolorze szarym')
        self.assertEqual(self.value(plain)['tier'], 'verified')
        cheap = self.value(plain, live_stores=[shop('a.pl', 110, 'similar')])
        self.assertEqual((cheap['tier'], cheap['lens_resale'], cheap['lens_anchor']), ('thin', 88, 220))
        for other in (dict(hype_line='Nike Tech Fleece'), dict(sku='DD1234010')):
            named = self.value(dict(plain, **other), live_stores=[shop('a.pl', 110, 'similar')])
            self.assertEqual(named['tier'], 'verified')
        for miss in (shop('a.pl', 110, 'similar', live=False), shop('laden.de', 110, 'similar')):
            self.assertEqual(self.value(plain, live_stores=[miss])['tier'], 'verified')

    def test_nothing_is_worth_more_than_its_catalogue_price(self):
        self.assertEqual(self.value(deal(original=190.0))['lens_anchor'], 190)
        self.assertEqual(self.value(deal(original=130.0))['tier'], 'thin')
        self.assertEqual(self.value(deal(original=80.0))['lens_anchor'], 220)

    def test_exact_price_beats_lens(self):
        v = self.value(deal(), live_stores=[shop('a.pl', 100), shop('b.pl', 110)])
        self.assertEqual((v['proof'], v['tier']), ('code', 'trap'))
        good = self.value(deal(), source='code', live_stores=[shop('a.pl', 220), shop('b.pl', 240)])
        self.assertEqual((good['proof'], good['tier'], good['buy_grade'], good['cheapest_live']['price']), ('code', 'verified', 'A', 220))

    def test_profit_is_counted_from_the_low_end(self):
        v = self.value(deal(), low=120, p25=220)
        self.assertEqual(v['lens_resale'], round(120 * valuation7.NEAR_LOW * valuation7.SHOP_CUT))
        self.assertLess(v['lens_profit'], v['lens_profit_max'])

    def test_google_prices_without_a_readable_shop(self):
        two = self.value(deal(), source='code', live_stores=[shop('a.pl', 220, live=False), shop('b.pl', 240, live=False)])
        self.assertEqual((two['tier'], two['exact_n'], two['seen_n']), ('verified', 0, 2))
        one = self.value(deal(), source='code', live_stores=[shop('a.pl', 220, live=False)])
        self.assertEqual((one['tier'], one['lens_confidence']), ('thin', 'low'))
        compare = self.value(deal(), source='code', live_stores=[shop('a.pl', 220, live=False), shop('ceneo.pl', 215, live=False)])
        self.assertEqual(compare['tier'], 'thin')

    def test_cheaper_comparison_site_and_sets_lower_the_price(self):
        rec = dict(source='code', stamp=NOW, live_stores=[shop('sklep.pl', 300, name='Nike Bluza'), shop('ceneo.pl', 150, live=False)])
        self.assertEqual(valuation7.value(deal(), rec, NOW)['lens_anchor'], 150)
        rec = dict(source='code', stamp=NOW, live_stores=[shop('sklep.pl', 300, name='Komplet Nike bluza i spodnie')])
        out = valuation7.value(deal(), rec, NOW)
        self.assertEqual((out['tier'], out['shops']), ('guess', []))

    def test_foreign_and_own_shop_do_not_count(self):
        v = self.value(deal(), source='code', live_stores=[shop('laden.de', 300), shop('outlet.de', 300)])
        self.assertEqual((v['tier'], v['exact_n']), ('guess', 0))
        self.assertTrue(valuation7.sells_in_poland('https://www.boozt.com/pl/pl/nike'))
        self.assertFalse(valuation7.sells_in_poland('https://www.zalando.de/nike'))

    def test_private_listing_needs_a_code(self):
        d = deal(source_type='local', sku='', title='Bluza Nike nowa XL', price=25.0, basket_cost=36.0)
        v = self.value(d)
        self.assertEqual((v['tier'], v['buy_grade']), ('thin', 'B'))

    def test_no_price_means_guess_and_never_grade_a(self):
        v = valuation7.value(deal(est_grade='A'), None, NOW)
        self.assertEqual((v['tier'], v['buy_grade'], v['lens_profit']), ('guess', 'B', None))

    def test_old_prices_expire(self):
        old = NOW - valuation7.MAX_AGE - 60
        v = self.value(deal(), source='code', live_stores=[dict(shop('a.pl', 220), at=old)])
        self.assertEqual(v['shops'], [])


class OtherCodeTest(unittest.TestCase):
    def run_value(self, **rec):
        return valuation7.value(deal(), dict(LENS, **rec), NOW)

    def test_other_model_seen_by_google_is_never_verified(self):
        v = self.run_value(sku='FB7921-010', sku_votes=3)
        self.assertEqual((v['tier'], v['buy_grade'], v['clash']), ('thin', 'C', 'FB7921-010'))
        self.assertFalse(v['sure'])

    def test_price_of_other_model_is_not_a_reason_to_reject(self):
        cheap = dict(low=90, p25=95, median=110, trusted_p25=95, trusted_med=110)
        self.assertEqual(self.run_value(**cheap)['tier'], 'trap')
        v = self.run_value(sku='FB7921-010', sku_votes=3, **cheap)
        self.assertEqual((v['tier'], v['buy_grade']), ('thin', 'C'))

    def test_different_colour_is_not_the_same_variant(self):
        v = self.run_value(sku='DD1234-657', sku_votes=4)
        self.assertEqual((v['tier'], v['clash'], v['sure']), ('thin', 'DD1234-657', False))

    def test_single_vote_is_not_enough_for_a_conflict(self):
        for rec in (dict(sku='FB7921-010', sku_votes=1), {}):
            with self.subTest(rec=rec):
                v = self.run_value(**rec)
                self.assertEqual((v['tier'], v['clash']), ('verified', ''))


class ScannerRulesTest(unittest.TestCase):
    def test_kids_sizes_and_garments(self):
        self.assertEqual(value7.garment_of('Kurtka damska adidas Half-Zip Windbreaker black'), 'jacket')
        self.assertEqual(value7.garment_of('Nike Dri-FIT Half Zip Top'), 'hoodie')
        self.assertTrue(radar7.unwanted(radar7.M.norm('adidas legginsy damskie')))

    def test_guess_never_exceeds_catalogue_price(self):
        r = value7.market_realism('jacket', 'Nike', 'Nike kurtka', 60, 0, None, False, 0.1, 120)
        self.assertLessEqual(r['band'][2], 120)

    def test_peers_and_shared_code_result(self):
        rows = [deal(), deal(id='b', url='https://inny.pl/b', domain='inny.pl', price=70.0)]
        engine7.add_peers(rows, [dict(format=7, items=[dict(r) for r in rows])], NOW)
        self.assertEqual([p['store'] for p in rows[0]['peers']], ['inny.pl'])
        lens = {'a': dict(source='code', stamp=NOW, live_stores=[shop('a.pl', 220)])}
        self.assertIn(('Nike', match7.norm_code('DD1234-010')), engine7.share_by_code(lens, rows))

    def test_newer_shop_visit_replaces_or_removes_the_price(self):
        rec = dict(LENS, live_stores=[dict(shop('a.pl', 220), at=NOW - 9000)])
        url = 'https://a.pl/p/1'
        new = engine7.overlay(rec, 'a', {url: dict(at=NOW, ok=True, price=199, code='DD1234010', name='x', m={'a': 'exact'})})
        self.assertEqual((new['live_stores'][0]['price'], new['live_stores'][0]['match']), (199, 'exact'))
        out = engine7.overlay(rec, 'a', {url: dict(at=NOW, ok=False, reason='out_of_stock', m={'a': ''})})
        self.assertEqual(out['live_stores'], [])


class QueueTest(unittest.TestCase):
    def test_photo_first_then_code_then_rest(self):
        it = deal(image='https://img.pl/a.jpg')
        nxt = lens_live_helper._next_mode
        self.assertEqual(nxt(it, None, NOW, 86400), 'lens')
        photo = lens_live_helper.merge_record(None, dict(LENS), NOW)
        self.assertEqual(nxt(it, photo, NOW, 86400), 'code')
        proven = dict(photo, live_stores=[dict(shop('a.pl', 220), match='exact', live=True)])
        self.assertEqual(nxt(it, proven, NOW, 86400), '')           # sklep z tym samym kodem juz jest
        full = lens_live_helper.merge_record(photo, dict(source='code', count=0), NOW)
        self.assertEqual(nxt(it, full, NOW, 86400), '')
        self.assertEqual(nxt(it, full, NOW + 86401, 86400), 'lens')
        self.assertEqual(nxt(deal(image=''), None, NOW, 86400), 'code')

    def test_empty_search_keeps_the_old_price_and_photo_never_beats_code(self):
        code = dict(source='code', low=130, stamp=NOW - 90000, code_try=NOW - 90000, live_stores=[shop('a.pl', 130)])
        kept = lens_live_helper.merge_record(code, dict(source='code', count=0), NOW)
        self.assertEqual((kept['low'], kept['stamp'], kept['code_try']), (130, NOW - 90000, NOW))
        self.assertEqual(lens_live_helper.merge_record(code, dict(LENS), NOW)['source'], 'code')

    def test_recheck_starts_with_confirmed_deals(self):
        a = deal(tier='guess', lens_live=dict(live_stores=[dict(shop('a.pl', 1), at=1)]))
        b = deal(id='b', tier='verified', lens_live=dict(live_stores=[dict(shop('b.pl', 1), at=1)]))
        self.assertEqual([u for u, _ in price_recheck.targets({}, [a, b], {}, NOW, 3600)], ['https://b.pl/p/1', 'https://a.pl/p/1'])
        self.assertEqual(price_recheck.targets({}, [a], {'https://a.pl/p/1': dict(at=NOW)}, NOW, 3600), [])

    def test_bridge_hides_its_address_and_respects_captcha(self):
        items = [dict(key='a', mode='code', sku='DD1234010', brand='Nike', domain='outlet.de', garment='hoodie', url='https://www.google.com/')]
        b = price_bridge.Bridge(items, 12)
        self.assertGreaterEqual(len(b.token), 12)
        self.assertEqual(b.job()['items'][0]['call'], 'perelkiByCode("DD1234010")')
        self.assertEqual(b.save({'out': {'a': {'low': 1}, 'obcy': {'low': 2}}, 'stop': 'captcha'}), dict(saved=1, left=0, stop='captcha'))
        with patch.object(price_bridge, 'CAPTCHA_FILE') as f:
            f.read_text.return_value = json.dumps({'at': NOW})
            self.assertGreater(price_bridge.captcha_until(NOW + 60), 0)
            self.assertEqual(price_bridge.captcha_until(NOW + price_bridge.CAPTCHA_BREAK + 1), 0)

    def test_bridge_keeps_results_when_the_browser_tab_crashes(self):
        row = lambda key: dict(key=key, mode='lens', sku='', brand='Nike', domain='outlet.de', garment='hoodie', url='https://www.google.com/')
        keys = lambda job: [it['key'] for it in job['items']]
        b = price_bridge.Bridge([row(k) for k in 'abc'], 2)
        self.assertEqual(keys(b.job()), ['a', 'b'])
        self.assertEqual(b.save({'out': {'a': {'low': 1}}}), dict(saved=1, left=2, stop=''))
        self.assertEqual(keys(b.job()), ['c', 'b'])             # karta padla przy b: wynik a zostaje, b na koniec
        self.assertEqual(b.save({'out': {'c': {'low': 3}}})['left'], 1)
        self.assertEqual(b.save({'skip': 'b'}), dict(saved=3, left=0, stop=''))
        self.assertTrue(b.finished.is_set())
        self.assertEqual(b.results['b'], dict(source='lens', count=0, brand='Nike', garment='hoodie'))

    def test_queue_sees_offers_from_every_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            for folder, name, stamp, title in (('feeds7', 'server-fast', 5, 'S'), ('feeds7', 'laptop-full', 1, 'stary'), ('runtime7/feeds7', 'laptop-full', 9, 'nowy')):
                engine7.write_json(Path(tmp) / 'data' / folder / (name + '.json'), dict(format=7, node=name, stamp=stamp, title=title))
            with patch.object(lens_live_helper, 'ROOT', Path(tmp)), patch.object(engine7, 'combine', side_effect=lambda feeds, now: feeds):
                self.assertEqual(sorted(f['title'] for f in lens_live_helper._load_combined_items(NOW)), ['S', 'nowy'])


class PhotoTest(unittest.TestCase):
    def test_broken_allegro_address_is_repaired_and_big_photos_shrink(self):
        broken = "https://allegrolokalnie.pl/%7B'@type':%20'ImageObject',%20'url':%20'https:/a.allegroimg.com/original/1e/ab'%7D"
        self.assertEqual(engine7.fix_image(broken), 'https://a.allegroimg.com/s512/1e/ab')
        self.assertEqual(engine7.fix_image('https://x.pl/{zle}'), '')
        self.assertTrue(engine7.fix_image('https://ireland.apollo.olxcdn.com:443/v1/files/a-PL/image;s=3072x4080').endswith('image;s=480x640'))
        self.assertEqual(engine7.fix_image('https://sklep.pl/original/a.jpg'), 'https://sklep.pl/original/a.jpg')
        self.assertEqual(engine7.fix_image(None), '')


class PeersTest(unittest.TestCase):
    def test_same_company_and_foreign_shops_are_only_a_hint(self):
        rows = [deal(url='https://sklep.pl/a', domain='sklep.pl')]
        others = [deal(id='c', url='https://laden.de/c', price=50.0), deal(id='d', url='https://drugi.pl/d', price=90.0)]
        engine7.add_peers(rows, [dict(format=7, items=others)], NOW)
        self.assertEqual([(p['store'], p.get('note')) for p in rows[0]['peers']], [('drugi.pl', None), ('laden.de', 'zagranica')])

    def test_niche_sport_sells_slower_and_local_pays_full_delivery(self):
        args = ('tee', 'm', ['M', 'L'], 50, 40)
        plain = value7.liquidity_profile('adidas', 'adidas koszulka treningowa', *args)['liquidity']
        self.assertLess(value7.liquidity_profile('adidas', 'adidas koszulka sędziowska referee', *args)['liquidity'], plain)
        self.assertEqual(value7.market_realism('tee', 'Nike', 'Nike tee', 40, 12, None, False, split=1)['basket_cost'], 52)
        self.assertEqual(value7.market_realism('tee', 'Nike', 'Nike tee', 40, 12, None, False)['basket_cost'], 43)


class LensFilterTest(unittest.TestCase):
    def test_zne_line_is_a_word_not_a_piece_of_another_one(self):
        js = (Path(__file__).resolve().parents[1] / 'scripts/lens_extractor.js').read_text(encoding='utf-8')
        rx = re.compile(re.search(r'adidas: /(.+)/i,', js).group(1), re.I | re.A)
        for text in ('Bluza Z.N.E. Hoodie', 'bluza zne full zip', 'z.n.e premium', 'adidas Tiro 24', 'spodnie Z N E'):
            self.assertTrue(rx.search(text), text)
        for text in ('Spodnie antyelektrostatyczne', 'spodnie robocze elastyczne', 'kurtka termiczne'):
            self.assertFalse(rx.search(text), text)


class PageCodeTest(unittest.TestCase):
    def test_code_comes_only_from_places_about_this_product(self):
        other = '<div class="related"><a>adidas Tiro (KY4117)</a> "sku": "KY4117"</div>'
        code = html_conn.page_code
        self.assertEqual(code('<title>Spodnie adidas Superstar (HF1993) - Sklep</title>' + other, 'adidas'), 'HF1993')
        self.assertEqual(code('<title>Koszulka Nike</title>{"productID": "mpn:HJ0818-100"}', 'Nike'), 'HJ0818100')
        self.assertEqual(code('<h1>NIKE NBA TEE</h1><meta itemprop="sku" content="DA6444-051" />', 'Nike'), 'DA6444051')
        self.assertEqual(code('<title>Bluza adidas</title><h1>Bluza adidas</h1>' + other, 'adidas'), '')
        self.assertEqual(code('<title>adidas HF1993 / HF1994</title>', 'adidas'), '')

    def test_nike_style_without_colour_needs_one_full_code_on_the_page(self):
        title = '<title>Spodenki Nike Park III (BV6860) - Sklep</title>'
        self.assertEqual(html_conn.page_code(title + 'img/bv6860.jpg BV6860-657', 'Nike'), 'BV6860-657')
        self.assertEqual(html_conn.page_code(title + 'BV6860-657 BV6860-010', 'Nike'), '')
        self.assertEqual(html_conn.page_code(title, 'Nike'), '')


class MergeTest(unittest.TestCase):
    def merged(self, old, new, removed=None):
        feeds = [dict(format=7, items=[old], removed=removed or {}), dict(format=7, items=[new])]
        return engine7.combine(feeds, NOW)[0]

    def test_newer_scan_without_photo_keeps_the_known_one(self):
        old = deal(image='https://outlet.de/a.jpg', stamp=NOW - 3600, store_id='s', shoe=False, score=1, radar=False, goal=35, shipping_unknown=False)
        new = dict(old, image='', sku='', sizes=[], price=70.0, stamp=NOW)
        row = self.merged(old, new)
        self.assertEqual((row['image'], row['sku'], row['sizes'], row['price']), ('https://outlet.de/a.jpg', 'DD1234010', ['M', 'L'], 70.0))
        self.assertEqual(self.merged(old, dict(new, sizes=['S']))['sizes'], ['S'])

    def test_old_sizes_are_not_reused(self):
        old = deal(image='https://outlet.de/a.jpg', stamp=NOW - 12000, store_id='s', shoe=False, score=1, radar=False, goal=35, shipping_unknown=False)
        new = dict(old, image='', sizes=[], stamp=NOW)
        self.assertEqual((self.merged(old, new)['image'], self.merged(old, new)['sizes']), ('https://outlet.de/a.jpg', []))
        sold = dict(old, stamp=NOW - 3600)
        self.assertEqual(self.merged(sold, new, {'a': NOW - 60})['sizes'], [])

    def rows(self, *feeds):
        base = dict(store_id='s', shoe=False, score=1, radar=False, goal=35, shipping_unknown=False)
        return engine7.combine([dict(dict(format=7), **dict(f, items=[deal(**dict(base, **d)) for d in f['items']])) for f in feeds], NOW)

    def test_sold_out_page_beats_a_newer_list_until_someone_reads_the_page_again(self):
        gone = dict(items=[], removed={'a': NOW - 3000})
        self.assertEqual(self.rows(gone, dict(items=[dict(check='unknown', sizes=[])])), [])
        self.assertEqual(self.rows(gone, dict(items=[dict(check='confirmed', read=NOW - 5000)])), [])
        self.assertEqual(len(self.rows(gone, dict(items=[dict(check='confirmed', read=NOW - 60)]))), 1)
        self.assertEqual(len(self.rows(gone, dict(items=[dict(check='confirmed', stamp=NOW - 900)]), dict(items=[dict(check='unknown', sizes=[])]))), 1)
        self.assertEqual(len(self.rows(dict(items=[], removed={'a': NOW - 12000}), dict(items=[dict(check='unknown', sizes=[])]))), 1)

    def test_one_picksport_product_is_shown_once_with_real_sizes(self):
        de = dict(id='de', url='https://www.picksport.de/herren-shorts-grau-kd5241-kd5241030000622', sizes=['S', 'M', 'L', 'XL', 'XXL'], check='confirmed')
        pl = dict(id='pl', url='https://www.picksport.de/pl/meskie-spodenki-szare-kd5241-kd5241030000622', sizes=['XXL'], check='confirmed')
        both = self.rows(dict(items=[de]), dict(items=[pl], reader=2))
        self.assertEqual([(d['id'], d['sizes']) for d in both], [('pl', ['XXL'])])
        self.assertEqual([d['sizes'] for d in self.rows(dict(items=[de]))], [[]])
        self.assertEqual([d['sizes'] for d in self.rows(dict(items=[dict(de, sizes=['XXL'])], reader=2))], [['XXL']])
        self.assertEqual(len(self.rows(dict(items=[pl, dict(pl, id='x', url='https://www.picksport.de/pl/inna-kd5242030000623')]))), 2)


class PageQueueTest(unittest.TestCase):
    def group(self, n):
        return [(None, dict(id=str(i))) for i in range(n)]

    def ids(self, *args):
        return [d['id'] for _, d in radar7.page_queue(*args)]

    def test_every_page_gets_its_turn(self):
        group, read, seen = self.group(10), {}, set()
        for scan in range(3):
            now = NOW + scan * 3600
            took = self.ids(group, 4, dict(read=read), now)
            seen |= set(took)
            read.update({k: now for k in took})
        self.assertEqual(seen, {str(i) for i in range(10)})
        self.assertEqual(self.ids(self.group(3), 4, {}, NOW), ['0', '1', '2'])

    def test_priced_offers_go_first_and_sold_ones_wait(self):
        memory = dict(read={'5': NOW - 3000, '1': NOW - 600}, gone={'0': NOW - 60}, first={'5', '1'})
        self.assertEqual(self.ids(self.group(6), 3, memory, NOW), ['5', '2', '3'])

    def test_unread_offer_uses_the_last_reading(self):
        def after(memory, **kw):
            o, d = type('O', (), dict(sizes=kw.pop('sizes', [])))(), dict(dict(id='a', check='unknown'), **kw)
            radar7.recall([(o, d)], memory, NOW)
            return d['check'], o.sizes, d.get('read')
        known = dict(sizes={'a': (NOW - 3600, ['S', 'M'])})
        self.assertEqual(after(known), ('confirmed', ['S', 'M'], NOW - 3600))
        self.assertEqual(after(known, check='sold'), ('sold', [], None))
        self.assertEqual(after(known, sizes=['L']), ('unknown', ['L'], None))
        self.assertEqual(after(dict(sizes={'a': (NOW - 12000, ['S'])})), ('unknown', [], None))
        self.assertEqual(after(dict(known, gone={'a': NOW - 60}))[0], 'gone')
        self.assertEqual(after(dict(known, gone={'a': NOW - 5000}))[0], 'confirmed')

    def test_refusing_shop_is_left_alone_and_keeps_known_sizes(self):
        pairs = [(type('O', (), dict(store_id='s', sizes=[], currency='PLN'))(),
                  dict(id=str(i), domain='sklep.pl', shoe=False, brand='Nike', score=1, check='unknown')) for i in range(4)]
        memory = dict(sizes={'2': (NOW - 600, ['M'])})
        with patch.object(radar7.outlets, 'verify', side_effect=['confirmed', '429']) as read, patch.object(radar7.time, 'sleep'):
            radar7.verify(pairs, dict(s=dict(connector='mandm')), dict(PLN=1), False, memory, NOW)
        radar7.recall(pairs, memory, NOW)
        self.assertEqual(read.call_count, 2)
        self.assertEqual([(d['check'], d.get('read')) for _, d in pairs],
                         [('confirmed', NOW), ('unknown', None), ('confirmed', NOW - 600), ('unknown', None)])

    def test_two_shops_share_one_server_limit(self):
        clock = [1000.0]
        with patch.object(http, '_TURNS', {}), patch.object(http.time, 'monotonic', lambda: clock[0]), \
                patch.object(http.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s)):
            at = []
            for i in range(150):
                http._wait_turn(('https://www.sportspar.de/p%d', 'https://sportrabat.pl/p%d')[i % 2] % i)
                at.append(clock[0])
                clock[0] += 0.1
            http._wait_turn('https://www.mandmdirect.pl/x')
            self.assertLess(clock[0] - at[-1], 1)
        for t in at:
            self.assertLessEqual(sum(t <= x < t + 60 for x in at), http.PER_MINUTE)
        self.assertLess(at[-1] - at[0], 135)

    def test_memory_joins_all_machines(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine7, '_load_lens_live', return_value={'a': dict(LENS), 'b': dict(LENS, stamp=1)}):
            for name, feed in dict(
                pc=dict(format=7, removed={'z': NOW - 9}, items=[dict(id='a', stamp=NOW, read=NOW - 50, check='confirmed', sizes=['M']), dict(id='b', stamp=NOW, check='unknown', sizes=[])]),
                srv=dict(format=7, items=[dict(id='a', stamp=NOW - 400, check='confirmed', sizes=['S'])]),
                old=dict(format=6, items=[dict(id='c', stamp=NOW, check='confirmed', sizes=['S'])])).items():
                (Path(tmp) / (name + '.json')).write_text(json.dumps(feed), 'utf8')
            (Path(tmp) / 'zepsuty.json').write_text('{', 'utf8')
            memory = engine7.page_memory((tmp, Path(tmp) / 'brak'), NOW)
        self.assertEqual(memory, dict(read={'a': NOW - 50}, sizes={'a': (NOW - 50, ['M'])}, gone={'z': NOW - 9}, first={'a'}))

    def test_sold_out_sizes_in_other_languages(self):
        def read(note):
            body = '<select class="form-select"><option>S (%s)</option><option title="%s">M</option><option>XXL</option></select>' % (note, note)
            return html_conn.parse_product_page_details(body, '', '', 'apparel')[0]
        for note in ('Nicht verfügbar', 'Diese Option ist nicht verfügbar', 'Niedostępne', 'Not available', 'Uitverkocht', 'Esaurito', 'Indisponible'):
            with self.subTest(note=note):
                self.assertEqual(read(note), ['XXL'])
        self.assertEqual(read('sofort verfügbar'), ['S', 'M', 'XXL'])


class PageTest(unittest.TestCase):
    def build(self, items, lens=None):
        feed = dict(format=7, node='server', fast=True, stamp=NOW, items=items, summary={}, removed={})
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine7, '_load_lens_live', return_value=lens or {}), \
                patch.object(engine7, '_load_store_prices', return_value={}):
            page7.render([feed], dict(buffer=.1, manual={}), tmp, NOW)
            return {n: (Path(tmp) / n).read_text('utf8') for n in ('index.html', 'data.json', 'deals.json')}

    def item(self, **kw):
        return deal(**dict(dict(currency='PLN', fee=15.0, free=None, shoe=False, discount=80, profit=None, market=None, history={}, goal=50,
                                vinted='https://www.vinted.pl/catalog', target_ok=False, shipping_unknown=False, score=50, radar=[]), **kw))

    def test_page_data_is_small_complete_and_escaped(self):
        rec = dict(LENS, source='code', live_stores=[shop('a.pl', 260), shop('b.pl', 280)], matched_urls=[{'url': 'https://a.pl'}])
        out = self.build([self.item(title='Nike Bluza <script>alert(1)</script> DD1234-010')], {'a': rec})
        data = json.loads(out['data.json'])
        d = data['items'][0]
        self.assertEqual((d['tier'], d['proof']), ('verified', 'code'))
        self.assertNotIn('lens_live', d)
        self.assertNotIn('matched_urls', out['data.json'])
        self.assertEqual(data['rules'], {'trap': 25, 'hero': 35, 'shoe': 60, 'other': 40, 'thin': 20})
        self.assertEqual((data['checks']['done'], data['checks']['total']), (1, 1))
        self.assertNotIn('<script>alert(1)', out['index.html'])
        self.assertNotIn('/*SNAPSHOT*/null', out['index.html'])
        self.assertIn('Content-Security-Policy', out['index.html'])

    def test_old_offers_disappear(self):
        self.assertEqual(json.loads(self.build([self.item(stamp=NOW - 21700)])['data.json'])['items'], [])


class PublishTest(unittest.TestCase):
    def git(self, where, *args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=where, capture_output=True, text=True, encoding='utf8', check=True).stdout

    def test_two_machines_never_lose_each_other(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp)
            self.git(tmp, 'init', '-q', '--bare', '-b', 'main', 'origin.git')
            self.git(tmp, 'clone', '-q', 'origin.git', 'a')
            a, b = tmp / 'a', tmp / 'b'
            (a / 'data').mkdir()
            (a / 'kod.txt').write_text('1')
            (a / 'data' / 'lens_live.json').write_text(json.dumps({'x': dict(stamp=NOW - 50, low=1)}))
            self.git(a, 'add', '.')
            self.git(a, 'commit', '-qm', 'start')
            self.git(a, 'push', '-q', 'origin', 'HEAD:main')
            self.git(tmp, 'clone', '-q', 'origin.git', 'b')
            for who, key in ((a, 'aa'), (b, 'bb')):
                own = push_prices.read(who, push_prices.LENS)
                engine7.write_json(who / push_prices.LENS, dict(own, **{key: dict(stamp=NOW, low=2)}))
            engine7.write_json(b / push_prices.SHOPS, {'https://s.pl/1': dict(at=NOW, ok=True, price=5)})
            (b / 'kod.txt').write_text('moja niezapisana zmiana')
            self.assertTrue(push_prices.push(a))
            self.assertTrue(push_prices.push(b))
            self.assertFalse(push_prices.push(b))
            self.assertEqual(self.git(tmp / 'origin.git', 'show', 'main:kod.txt'), '1')
            self.assertEqual((b / 'kod.txt').read_text(), 'moja niezapisana zmiana')
            self.git(b, 'checkout', '--', 'kod.txt')
            self.assertTrue(push_prices.pull(b))
            self.assertEqual(sorted(push_prices.read(b, push_prices.LENS)), ['aa', 'bb', 'x'])
            self.assertEqual(list(push_prices.read(b, push_prices.SHOPS)), ['https://s.pl/1'])
            self.assertEqual(self.git(b, 'status', '--porcelain'), '')

    def test_code_price_wins_and_attempts_are_kept(self):
        code = dict(source='code', stamp=NOW - 100, code_try=NOW - 100, live_stores=[shop('a.pl', 1)])
        lens = dict(LENS, stamp=NOW, lens_try=NOW)
        for one, two in ((code, lens), (lens, code)):
            out = push_prices.merge(push_prices.LENS, {'k': one}, {'k': two}, NOW)['k']
            self.assertEqual((out['source'], out['code_try'], out['lens_try']), ('code', NOW - 100, NOW))
        self.assertEqual(push_prices.merge(push_prices.SHOPS, {'u': dict(at=1)}, {}, NOW), {})


class PcScanTest(unittest.TestCase):
    def tick(self, tmp, items, now, last=None):
        paths = {n: Path(tmp) / (n.lower() + '.json') for n in ('STATE', 'LAST', 'NEWS')}
        if last is not None:
            engine7.write_json(paths['LAST'], last)
        started = []
        with patch.multiple(pc_scan, **paths):
            res = pc_scan.tick(now, lambda: started.append(1), lambda: (200, json.dumps({'items': items})))
        return res, len(started)

    def test_wakes_only_for_news_or_a_failure(self):
        good = dict(id='a', tier='verified', brand='Nike', proof='code', lens_profit=60, price=80.0)
        weak = dict(good, id='b', proof='lens', lens_profit=40)
        with tempfile.TemporaryDirectory() as tmp:
            res, n = self.tick(tmp, [good], NOW)
            self.assertEqual((res['wakeAgent'], n), (False, 1))
            res, n = self.tick(tmp, [good, weak], NOW + 600)
            self.assertEqual((res['wakeAgent'], n), (False, 0))
            res, n = self.tick(tmp, [dict(good, price=70.0)], NOW + 3600, dict(ok=True, at=NOW + 300))
            self.assertEqual((res['news'], res['wakeAgent'], n), (1, True, 1))
            res, _ = self.tick(tmp, [], NOW + 7200, dict(ok=False, stage='Blad', at=NOW + 3900))
            self.assertEqual((res['problem'], res['wakeAgent']), ('Blad', True))
            res, _ = self.tick(tmp, [], NOW + 10800, dict(ok=False, stage='Blad', at=NOW + 7500))
            self.assertEqual(res['wakeAgent'], False)


class SourceOrderTest(unittest.TestCase):
    def test_picksport_departments_are_not_sorted_from_the_cheapest(self):
        _, stores = engine7.config(Path(__file__).resolve().parents[1], 'local', False)
        for sid in ('picksport_herren', 'picksport_damen', 'picksport_herren_shirts'):
            self.assertNotIn('order=', stores[sid]['url'])
        self.assertIn('order=price-asc', stores['picksport_70_90']['url'])


class ShopwarePhotoTests(unittest.TestCase):
    CARD = ('<div class="card product-box"><a href="https://www.picksport.de/bluza-ke1666" class="product-image-link is-standard" title="x">'
            '<img src="data:image/gif;base64,AAAA" data-src="https://www.picksport.de/media/a/KE1666-1.png?ts=1" '
            'data-srcset="https://www.picksport.de/media/a/KE1666-1.png?ts=1 1921w, https://www.picksport.de/thumbnail/a/KE1666-1_400x400.png?ts=1 400w" /></a></div>')

    def test_photo_comes_from_the_link_of_the_same_product(self):
        from scanner.connectors.html import listing_photos
        self.assertEqual(listing_photos(self.CARD, 'www.picksport.de'),
                         {'/bluza-ke1666': 'https://www.picksport.de/thumbnail/a/KE1666-1_400x400.png?ts=1'})

    def test_photo_from_a_foreign_host_is_ignored(self):
        from scanner.connectors.html import listing_photos
        self.assertEqual(listing_photos(self.CARD.replace('/www.picksport.de/thumbnail', '/zly.example/thumbnail'), 'www.picksport.de'), {})


if __name__ == '__main__':
    unittest.main()

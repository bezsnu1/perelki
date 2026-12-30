from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scanner import value7, radar7, history7, engine7, page7, sources7
from scanner.models import Offer
from scanner.connectors import outlets

BASE=Path(__file__).resolve().parents[1]
CFG,STORES=sources7.config(BASE,'local')
def offer():
    return Offer('t','Test','Nike Bluza czarna DD1234-010','Nike','https://shop.pl/bluza',50,200,sizes=['M','L'])
def listings():
    return [dict(id=str(n),brand='Nike',title=offer().title,size='M',price=p,condition='Nowy z metką')
            for n,p in enumerate([120,130,950])]

class VintedTest(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(value7.groups(offer(),listings()),{'tag':[125,3,'M']})
    def test_wrong_variant_color_brand_size_and_condition(self):
        for changed in [dict(title='Nike Bluza DD1234-100'),dict(title='Nike Bluza czarna'),
                     dict(title='Nike Bluza DD1234-010 biała'),dict(brand='Puma'),
                     dict(title='Nike Bluza czarna DD1234-010 DD1234-200'),
                     dict(size='XL'),dict(size='L'),dict(condition='Bardzo dobry'),dict(id='0')]:
            with self.subTest(changed=changed):
                rows=listings()
                rows[1].update(changed)
                self.assertEqual(value7.groups(offer(),rows),{})
    def test_used_is_not_a_promise(self):
        quotes=value7.groups(offer(),[dict(r,condition='Bardzo dobry') for r in listings()])
        self.assertIn('used',quotes)
        self.assertIsNone(value7.economics(50,50,.1,quotes)['profit'])
    def test_price(self):
        self.assertEqual(value7.economics(50,50,.1,{})['needed'],112)
        self.assertEqual(value7.economics(100,50,.1,{})['needed'],167)
        self.assertEqual(value7.economics(62,50,.1,{'tag':[125,3,'M']})['profit'],50.5)
    def test_no_fake_mandm_sku(self):
        o=offer()
        o.title='adidas Bluza'
        o.brand='adidas'
        o.url='https://www.mandm.com/pl/pl/product/AB1234'
        self.assertFalse(value7.code(o))
    def test_refusal_stops_calls(self):
        db=history7.connect(':memory:')
        self.addCleanup(db.close)
        d={'sku':'DD1234010','quotes':{}}
        with patch.object(value7,'fetch',return_value=(403,'')) as request:
            for now in [100000,100005]:
                value7.lookup(db,[(offer(),d)]*3,3,now,0)
            self.assertEqual(request.call_count,1)
            self.assertFalse(d['quotes'])

class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.db=history7.connect(':memory:')
        self.addCleanup(self.db.close)
    def test_currency_and_size(self):
        o=offer()
        o.raw_price=12
        o.currency='EUR'
        self.assertFalse(history7.track(self.db,[o],10000))
        o.price_pln=51
        self.assertEqual(history7.track(self.db,[o],10500)[id(o)]['drop'],0)
        self.assertEqual(self.db.execute('select count(*) from prices').fetchone()[0],2)
        o.sizes=['XL']
        o.raw_price=3
        o.price_pln=12
        self.assertFalse(history7.track(self.db,[o],10600))
        o.sizes=['M']
        h=history7.track(self.db,[o],10700)[id(o)]
        self.assertEqual((h['drop'],h['drop_size'],h['prev']),(75,'M',48))
    def test_marketing_link_is_same_but_color_is_distinct(self):
        key=history7.url_key
        self.assertEqual(key(offer().url),key(offer().url+'?utm_source=summer'))
        self.assertNotEqual(key(offer().url),key(offer().url+'?color=black'))
    def test_radar_without_vinted(self):
        o=offer()
        o.original_price_pln=None
        self.assertTrue(radar7.classify(o,{'drop':75},None,None,CFG)['radar'])
        self.assertIsNone(radar7.classify(o,{},None,None,CFG))
    def test_shoes_need_extraordinary_price(self):
        o=offer()
        o.category='footwear'
        o.price_pln=55
        self.assertIsNone(radar7.classify(o,{},None,None,CFG))
        self.assertIsNotNone(radar7.classify(o,{},220,None,CFG))

class FeedsTest(unittest.TestCase):
    def test_partial_list_and_confirmed_removal(self):
        item=dict(id='x',store_id='shop',shoe=False,score=1,target_ok=False,radar=False,cost=50,stamp=1000)
        full=engine7.snapshot('laptop',False,[item],[],1000,{})
        fast=engine7.snapshot('server',True,[],[dict(id='shop',status='ok')],1100,full)
        # v17: scalanie dopisuje wspolna wycene, ale nie zmienia danych samej oferty.
        self.assertEqual([{k:r[k] for k in item} for r in engine7.combine([fast,full],1120)],[item])
        failed=engine7.snapshot('server',True,[],[dict(id='shop',status='blocked')],1100,full)
        self.assertEqual(failed['items'],[item])
        sold=engine7.snapshot('server',True,[],[],1200,fast,['x'])
        self.assertFalse(engine7.combine([sold,full],1210))
        self.assertTrue(engine7.combine([full],23000))       # komputer skanuje raz na dobę
        self.assertFalse(engine7.combine([full],100000))
        self.assertFalse(engine7.combine([dict(full,items=[dict(item,daily=False)])],23000))
        new=engine7.snapshot('laptop',False,[dict(item,stamp=1300,cost=100)],[],1300,full)
        self.assertEqual(engine7.combine([new,sold,full],1301)[0]['cost'],100)
    def test_fast_reuses_quote_only_for_matching_variant_and_new_cost(self):
        old=dict(id='a',shoe=False,score=10,radar=False,sku='DD1234010',title='Nike',brand='Nike',sizes=['L'],
                 shipping_unknown=False,cost=50,goal=50,stamp=1000,quotes={'tag':[150,4,'L']},quote_at=990)
        newer=dict(old,stamp=1100,cost=90,quotes={})
        def merged():
            return engine7.combine([dict(format=7,items=[old,newer])],1200)[0]
        self.assertEqual(merged()['profit'],45)
        self.assertFalse(merged()['target_ok'])
        newer['sizes']=['S']
        self.assertIsNone(merged()['profit'])
        newer.update(sizes=['L'],sku='DD1234200')
        self.assertIsNone(merged()['profit'])
    def test_page_escape(self):
        with tempfile.TemporaryDirectory() as d:
            page7.render([],dict(CFG,manual={'</script><script>':'#'}),d,10)
            html=Path(d,'index.html').read_text('utf8')
            self.assertNotIn('</script><script>',html)
            self.assertIn('https://www.google.com/search?udm=28&hl=pl&gl=pl&q=',html)
            self.assertIn('https://lens.google.com/uploadbyurl?url=',html)
            self.assertIn('https://www.ceneo.pl/;szukaj-',html)
            self.assertIn('https://allegro.pl/listing?string=',html)
    def test_mandm(self):
        source='<a href="/pl/pl/product/AB1234" title="adidas Bluza" data-mm-id="product-description-A">Current 45,99 zł Cena det. 200 zł Poprzednio 75 zł</a>'
        o=list(outlets.parse(source,STORES['v7_mm_0'],{'PLN':1}))[0]
        self.assertEqual((o.price_pln,o.original_price_pln,o.list_previous),(45.99,200,75))
    def test_euro_shipping_on_pln_product(self):
        from scanner.pipeline import load_rules
        db=history7.connect(':memory:')
        self.addCleanup(db.close)
        o=offer()
        o.store_id='v7_ree_0'
        o.brand='Reebok'
        o.title='Reebok Bluza męska'
        o.url='https://www.reebok.eu/pl-pl/products/bluza'
        d=radar7.evaluate([o],{},STORES,CFG,load_rules(str(BASE)),db,{'PLN':1,'EUR':4},1000,0,online=False)[0][0]
        self.assertEqual(d['fee'],23.96)
    def test_catalog_alone_vs_recent_price(self):
        o=offer()
        o.original_price_pln=400
        o.list_previous=55
        self.assertFalse(radar7.classify(o,{},None,None,CFG)['radar'])
    def test_photo_tied_to_its_product(self):
        from scanner.connectors.html import listing_photos
        from urllib.parse import quote
        raw='{"id":2,"name":"Nike","product_parent_id":4,"price_gross":1100,"link":"/abc","gallery":["images/51/52/shirt.jpg"]}'
        mapping=listing_photos(quote(raw),'sklep.sizeer.com')
        self.assertIn('offer-2/',mapping['/abc'])
        self.assertFalse(listing_photos(quote(raw),'random.pl'))
        self.assertFalse(listing_photos(quote(raw.replace('images/51/52/shirt.jpg','https://random.pl/logo')),'sklep.sizeer.com'))
    def test_spar(self):
        source='<a href="/products/x" class="sp-card__image-container"><a class="sp-card__title-link">adidas Shirt</a><span class="sp-price-tag__sr-only">9,99 €</span><del>70 €</del>'
        o=list(outlets.parse(source,STORES['v7_ss_0'],{'EUR':4}))[0]
        self.assertEqual((o.price_pln,o.raw_price,o.shipping_pln),(39.96,9.99,20))
    def test_offline_scan_has_no_automatic_profit(self):
        from scanner.pipeline import load_rules
        st=STORES['v7_mm_0']
        o=offer()
        o.store_id=st['id']
        o.url='https://www.mandm.com/pl/pl/product/X'
        db=history7.connect(':memory:')
        self.addCleanup(db.close)
        def run():
            return radar7.evaluate([o],{},STORES,CFG,load_rules(str(BASE)),db,{'PLN':1},1000,0,online=False)[0]
        d=run()[0]
        self.assertIsNone(d['profit'])
        self.assertEqual(d['cost'],70)
        o.sizes=['L']
        self.assertEqual(run()[0]['id'],d['id'])
        o.title='Nike bluza dla dzieci'
        self.assertFalse(run())
    def test_new_outlets_skus_gender_and_fast_filter(self):
        # 1. SportRabat PLN via spar parser
        sr='<a href="/products/x" class="sp-card__image-container"><a class="sp-card__title-link">Lyle &amp; Scott T-Shirt TS400VOG-W485</a><span class="sp-price-tag__sr-only">49,95 zł</span><del>200,00 zł</del>'
        o_sr=list(outlets.parse(sr,STORES['v7_sr_4'],{'PLN':1}))[0]
        self.assertEqual((o_sr.brand,o_sr.price_pln,o_sr.original_price_pln),('Lyle & Scott',49.95,200.0))
        self.assertEqual(value7.code(o_sr),'TS400VOGW485')
        # 2. Booztlet JSON parser
        bz='{"products":[{"type":"product","data":{"in_stock":true,"brand_name":"Polo Ralph Lauren","display_name":"Bluza męska","color_name":"NAVY","product_url":"https://www.booztlet.com/pl/pl/polo-ralph-lauren/x_1","sizes":["M","L"],"prices":{"base":{"price":"500.00"},"sale":null,"optin":{"price":"149.00"},"previous":null},"media":[{"url":"https://img.booztcdn.com/a.webp"}]}}]}'
        o_bz=list(outlets.parse(bz,STORES['v7_bz_0'],{'PLN':1}))[0]
        self.assertEqual((o_bz.brand,o_bz.price_pln,o_bz.original_price_pln,o_bz.sizes),('Ralph Lauren',149.0,500.0,['M','L']))
        # 3. Expanded SKUs & gender
        o_tnf=Offer('t','T','Koszulka męska The North Face Foundation 0A8J66JK31','The North Face','https://x.pl/meskie/1',99,160,sizes=['M'])
        self.assertEqual(value7.code(o_tnf),'0A8J66JK31')
        self.assertEqual(radar7.gender_of(o_tnf),'m')
        o_w=Offer('t','T','adidas Damskie szorty','adidas','https://x.pl/damskie/1',44,180,sizes=['S'])
        self.assertEqual(radar7.gender_of(o_w),'w')
        # 4. Curated fast scan excludes old shoe shopify stores
        _,fast_stores=sources7.config(BASE,'local',fast=True)
        self.assertLess(len(fast_stores),105)
        self.assertIn('v7_inter_bluzy',fast_stores)
        self.assertIn('v7_alok_nike_bluza',fast_stores)
        self.assertIn('v7_rss_pep_nike',fast_stores)
        self.assertIn('v7_mm_0',fast_stores)
        self.assertIn('v7_sr_0',fast_stores)
        self.assertIn('v7_ub_0',fast_stores)
        self.assertIn('v7_bz_0',fast_stores)
    def test_ranking_prefers_liquid_sizes_and_penalizes_kits(self):
        good=Offer('t','T','adidas Bluza z kapturem czarna','adidas','https://x.pl/1',60,250,sizes=['M','L'])
        kit=Offer('t','T','Spanien adidas Authentic Herren Auswärts Shorts','adidas','https://x.pl/2',60,250,sizes=['M','L'])
        c_good=radar7.classify(good,{},None,None,CFG)
        c_kit=radar7.classify(kit,{},None,None,CFG)
        self.assertGreater(c_good['score'],c_kit['score']+15)
        c_drop=radar7.classify(good,{'drop':35},None,None,CFG)
        self.assertIn('Spadek w historii',c_drop['signals'])
        self.assertGreater(c_drop['score'],c_good['score'])
    def test_vinted_realism_and_basket_economics(self):
        # Spodenki adidas za 35 zl + 22 zl dostawy: pojedynczo drogo, ale w paczce 4 szt. realne jako dokladka!
        r_shorts=value7.market_realism('shorts','adidas','adidas Hyperglam Shorts',35,22,425,False)
        self.assertEqual(r_shorts['verdict'],'basket')
        self.assertEqual(r_shorts['basket_fee'],5.5)
        self.assertGreaterEqual(r_shorts['est_mid'],20)
        # Spodenki adidas za 65 zl: za drogo nawet w paczce -> tight
        r_exp_shorts=value7.market_realism('shorts','adidas','adidas Shorts',65,22,425,False)
        self.assertEqual(r_exp_shorts['verdict'],'tight')
        # Bluza adidas Originals za 89 zl lub spodnie Carhartt WIP za 55 zl -> hit50!
        r_hood=value7.market_realism('hoodie','adidas','adidas Originals bluza z kapturem',89,20,475,False)
        self.assertEqual(r_hood['verdict'],'hit50')
        r_car=value7.market_realism('pants','Carhartt WIP','Carhartt WIP Rebel Pant',55,15,300,False)
        self.assertEqual(r_car['verdict'],'hit50')
        self.assertGreater(r_car['est_mid'],100)
        # Garment detection
        self.assertEqual(value7.garment_of('adidas Bluza z kapturem'),'hoodie')
        self.assertEqual(value7.garment_of('Carhartt WIP spodnie jeansowe'),'pants')
        self.assertEqual(value7.garment_of('NIKE Summerized Destroyer Herren Jacke'),'jacket')
        self.assertEqual(value7.garment_of('adidas Hyperglam Shorts'),'shorts')
        self.assertEqual(value7.garment_of('Nike Sportswear Club T-Shirt'),'tee')
        # Regresje v8: Crewneck T-Shirt / bluzka NIE moga wpasc jako bluza (hoodie)!
        self.assertEqual(value7.garment_of('Champion Crewneck T-Shirt'),'tee')
        self.assertEqual(value7.garment_of('Calvin Klein SS MICRO LOGO CREWNECK TEE'),'tee')
        self.assertEqual(value7.garment_of('ID Basketball Damska bluzka z siateczki'),'tee')
    def test_v8_blocks_kids_socks_tights_and_fake_boss(self):
        from scanner.pipeline import load_rules
        bl=radar7.M.compile_blacklist(load_rules(str(BASE))['blacklist_substrings'],load_rules(str(BASE))['blacklist_words'],[])
        st=STORES['v7_mm_0']
        for title,sz in [
            ('Nike Y NK FLC PARK20 PO HOODIE',['(122-128','(128-137']),
            ('ADIDAS B FL PT SPODNIE DRESOWE',['M']),
            ('Everyday Elevated Crew 1P x Union',['M','L']),
            ('NIKE Sporttight Herren Trainings-Hose',['M']),
            ('ADIDAS DAMEN TIGHTS OPT CON CAPRI',['M']),
            ('PUMA LIGA Baselayer Short Tight',['M']),
            ('ID Basketball Damska bluzka z siateczki',['M']),
        ]:
            o=Offer(st['id'],'MandM',title,'Nike','https://www.mandm.com/pl/pl/product/X',40,200,sizes=sz)
            self.assertFalse(radar7.eligible(o,st,bl),msg=f'Should reject: {title}')
        # False Hugo Boss on thebossshop.dk
        o_boss=Offer('t','Boss','The Boss Push Zip Hood - Black','Hugo Boss','https://thebossshop.dk/products/x',80,250,sizes=['M'])
        self.assertFalse(radar7.eligible(o_boss,{'url':'https://thebossshop.dk/collections/sale'},bl))
        # Jackets up to 175 zl are now allowed!
        o_jkt=Offer(st['id'],'MandM','The North Face Kurtka męska','The North Face','https://www.mandm.com/pl/pl/product/J',145,550,sizes=['M','L'])
        self.assertIsNotNone(radar7.classify(o_jkt,{},None,None,CFG))
    def test_v9_parsers_dickies_sku_nike_adidas_tier_and_peer_history(self):
        # 1. Dickies SKU (prawdziwy kod DK0A*, bez wewnętrznego numeru artykułu SportSpar 36235-67594)
        o_dk=Offer('t','T','Dickies Okemo GPX Herren Sweatshirt DK0A4XT6BLK1','Dickies','https://x.pl/1',53,200,sizes=['M'])
        self.assertEqual(value7.code(o_dk),'DK0A4XT6BLK1')
        # 2. Nike/adidas high-liquidity tier: 85 zl Nike hoodie is hit50 in basket!
        r_nk=value7.market_realism('hoodie','Nike','Nike Sportswear Club Hoodie',85,20,400,False)
        self.assertEqual(r_nk['verdict'],'hit50')
        self.assertGreaterEqual(r_nk['est_mid'],50)
        # 3. Outlet46 parser
        o46='<div class="article-body x"><a href="/adidas-hoodie/a-12345/" title="adidas Herren Hoodie Schwarz"><img data-full="https://cdn02.outlet46.de/a.jpg"></a><span class="availsize">M</span><span class="availsize">L</span><span>59,99 €</span><span>19,99 €</span>'
        oo=list(outlets.parse(o46,STORES['v7_o46_1'],{'EUR':4.25}))
        self.assertEqual(len(oo),1)
        self.assertEqual((oo[0].brand,oo[0].price_pln,oo[0].sizes),('adidas',84.96,['M','L']))
        # 4. Bergzeit parser
        bgz='{"item_brand":"Patagonia","itemId":"1146106-009","name":"Sweter Daily Crew","price":{"priceForSchemaOrgOffer":"140.00","old":"300,00zł","bestPrice":"280,00zł"},"url":"/p/patagonia-crew/1146106/","src":"https://static.bergzeit.com/a.jpg","label":"M","url":"/p/patagonia-crew/1146106/"}'
        oo_b=list(outlets.parse(bgz,STORES['v7_bgz_0'],{'PLN':1}))
        self.assertEqual(len(oo_b),1)
        self.assertEqual((oo_b[0].brand,oo_b[0].price_pln),('Patagonia',140.0))
        # 5. Teamsport-Philipp parser
        tsp='<div class="t-product__info"><a href="https://teamsport-philipp.de/nike-hoodie.html" class="t-product__name">Nike Park Hoodie</a><span class="t-price__price">18,90 €</span>UVP 59,95 €<img alt="Nike" class="t-product__manufacturer-image">'
        oo_t=list(outlets.parse(tsp,STORES['v7_tsp_0'],{'EUR':4.25}))
        self.assertEqual(len(oo_t),1)
        self.assertEqual((oo_t[0].brand,oo_t[0].price_pln),('Nike',80.32))
        # 6. Shared cross-node history preserves strongest drop across server/PC
        f_srv=dict(format=7,items=[dict(id='x',stamp=1000,shoe=False,score=10,target_ok=False,radar=True,cost=60,goal=50,history={'drop':65,'prev':200,'low30':60})])
        f_pc=dict(format=7,items=[dict(id='x',stamp=1100,shoe=False,score=10,target_ok=False,radar=False,cost=60,goal=50,history={'drop':0,'low30':60})])
        merged=engine7.combine([f_srv,f_pc],1150)
        self.assertEqual(merged[0]['history']['drop'],65)
    def test_v10_whitelist_liquidity_rss_junk_and_waist_sizes(self):
        from scanner.connectors import deals_rss, html as html_conn
        from scanner.pipeline import load_rules
        # 1. Fleece Pant -> pants (never hoodie!) & Solo Swoosh whitelist valuation -> hit50!
        self.assertEqual(value7.garment_of('NRG Soloswoosh Fleece Pant'),'pants')
        self.assertEqual(value7.garment_of('Nike Tech Fleece Jogger'),'pants')
        r_ss=value7.market_realism('pants','Nike','NRG Solo Swoosh Fleece Pant',133,15,400,False)
        self.assertEqual(r_ss['verdict'],'hit50')
        self.assertGreater(r_ss['est_mid'],60)
        # 2. Liquidity & Grade A for black Nike Solo Swoosh XL vs loud/stale/XS junk
        liq_a=value7.liquidity_profile('Nike','Nike Solo Swoosh Fleece Pant Black','pants','m',['L','XL'],135,72,age_h=1.5)
        liq_c=value7.liquidity_profile('adidas','adidas Neon Orange Polar','hoodie','w',['XS'],110,15,age_h=300)
        self.assertEqual(liq_a['buy_grade'],'A')
        self.assertGreater(liq_a['liquidity'],80)
        self.assertEqual(liq_c['buy_grade'],'C')
        # 3. Hard-block hi-vis vests & short-sleeve hoodies
        bl=radar7.M.compile_blacklist(load_rules(str(BASE))['blacklist_substrings'],load_rules(str(BASE))['blacklist_words'],[])
        st=STORES['v7_mm_0']
        for bad_t in [
            'Dickies High Visibility Vest Herren Sicherheitsweste SA22010AA',
            'Kamizelka męska odblaskowa Dickies SA22010AA',
            'adidas Mężczyźni bluza do koszykówki z krótkim rękawem',
        ]:
            o=Offer(st['id'],'MandM',bad_t,'Dickies','https://www.mandm.com/pl/pl/product/BAD',20,100,sizes=['M'])
            self.assertFalse(radar7.eligible(o,st,bl),msg=f'Should block: {bad_t}')
        # 4. Jeans waist sizes 26..32 in <select> are NOT treated as quantity dropdown!
        self.assertFalse(html_conn._is_quantity_sequence(['26','27','28','29','30','31','32']))
        self.assertTrue(html_conn._is_quantity_sequence(['1','2','3','4','5','6','7']))
        # 5. Pepper/MyDealz RSS connector extracts merchant, price, sizes, and promo code
        xml='''<rss><channel><item>
        <category><![CDATA[Bluzy]]></category>
        <pepper:merchant name="adidas" price="103,00zł"/>
        <title><![CDATA[142° - Bluza męska Adidas Firebird Originals czarna rozm: M-XL z kodem EXTRA25 zamiast 329 zł]]></title>
        <link>https://www.pepper.pl/promocje/bluza-adidas-firebird-123</link>
        <description><![CDATA[<strong>103,00zł - adidas</strong> Kod rabatowy: EXTRA25]]></description>
        </item></channel></rss>'''
        rss_st={'id':'v7_rss_pep_bluzy','name':'Pepper.pl Bluzy','url':'https://www.pepper.pl/rss/grupa/bluzy','currency':'PLN','shipping_to_pl':0,'connector':'deals_rss'}
        oo=deals_rss.parse_rss(xml,rss_st,{'PLN':1,'EUR':4.25})
        self.assertEqual(len(oo),1)
        self.assertEqual((oo[0].brand,oo[0].price_pln,oo[0].original_price_pln,oo[0].promo_code,oo[0].sizes),('adidas',103.0,329.0,'EXTRA25',['M','L','XL']))
        self.assertEqual((oo[0].source_type,oo[0].merchant,oo[0].hot_temp),('rss','adidas',142))
    def test_v11_platform_sizes_hype_40pct_and_calibrated_liquidity(self):
        from scanner.connectors import html as html_conn
        # 1. Magento 2 (Sportano) extracts ONLY isInStock=true sizes
        mag='{"id":"316","options":[{"id":"1","label":"S","products":["1"],"isInStock":false},{"id":"2","label":"M","products":["2"],"isInStock":true},{"id":"3","label":"L","products":["3"],"isInStock":true}]}'
        self.assertEqual(html_conn._extract_embedded_platform_sizes(mag),['M','L'])
        # 2. MIG/Nuxt URL-encoded size_eu (Sizeer / JD Sports)
        from urllib.parse import quote
        mig=quote('{"slug":"size_eu","values":[{"id":1,"name":"M","settings":[]},{"id":2,"name":"L","settings":[]}]}')
        self.assertEqual(html_conn._extract_embedded_platform_sizes(mig),['M','L'])
        # 3. Limango excludes OutOfStock buttons
        lim='<button class="_x_sizeOption">L</button><button class="_x_sizeOption _x_sizeOptionOutOfStock">S</button>'
        self.assertEqual(html_conn._extract_embedded_platform_sizes(lim),['L'])
        # 4. Whitelisted hype line passes at -45% discount (e.g. Nike Tech Fleece / Solo Swoosh)
        o_tf=Offer('t','T','Nike Tech Fleece Hoodie Black','Nike','https://x.pl/tf',165,300,sizes=['M','L'])
        self.assertIsNotNone(radar7.classify(o_tf,{},None,None,CFG))
        # 5. Calibrated liquidity: men's black M+L hoodie > women's white W24-W28 jeans
        liq_m=value7.liquidity_profile('Nike','Nike Solo Swoosh Hoodie Black','hoodie','m',['M','L'],130,90,age_h=1)
        liq_w=value7.liquidity_profile('Carhartt WIP','Spodnie damskie białe Carhartt WIP Pierce Pant','pants','w',['24','25','26','28'],60,140,age_h=1)
        self.assertGreater(liq_m['liquidity'],liq_w['liquidity'])
        self.assertLessEqual(liq_m['liquidity'],98)
        # 6. EU size 32 on a women's jacket is XXS (extreme small -> Grade C, NEVER Grade A!)
        liq_xxs=value7.liquidity_profile('adidas','Kurtka damska adidas Adicolor','jacket','w',['32'],86,140,age_h=1)
        self.assertEqual(liq_xxs['buy_grade'],'C')
        # 7. Brand-name "Jeans" (Calvin Klein Jeans T-Shirt) -> tee, Sweater Vest & Glacier Quarter-Zip -> hoodie!
        self.assertEqual(value7.garment_of('Calvin Klein Jeans Damskie t-shirt z prążkowanej bawełny'),'tee')
        self.assertEqual(value7.garment_of('DICKIES BEZRĘKAWNIK SLAYDEN SWEATER VEST'),'hoodie')
        self.assertEqual(value7.garment_of('The North Face GLACIER QUARTER-ZIP FLEECE','jackets'),'hoodie')
        self.assertEqual(value7.garment_of('The North Face GLACIER QUARTER-ZIP FLEECE JACKET SUMMIT NAVY'),'hoodie')
        self.assertEqual(value7.garment_of('NRG Solo Swoosh Fleece Pant'),'pants')
        # 8. build_query preserves lowercase model names in Polish MandM titles
        from scanner.core.vinted import build_query
        q_tx=build_query('adidas','adidas Mężczyźni kurtka polarowa terrex xperior climawarm Semi Impact Orange')
        self.assertIn('terrex',q_tx.lower())
        self.assertIn('xperior',q_tx.lower())
        # 9. Shoper data-user-value radiogroup size extraction (XWearFactory)
        shoper='<input type="radio" name="option_26" value="106" data-user-value="M"><input type="radio" name="option_26" value="107" data-user-value="L">'
        self.assertEqual(html_conn._extract_radio_sizes(shoper)[0],['M','L'])
    def test_v12_lens_sku_sort_and_magento_jsonconfig(self):
        from scanner.connectors import html as html_conn
        from scripts import lens_live_helper
        # 1. Windbreaker/track pants classified as pants, not jacket
        self.assertEqual(value7.garment_of('adidas UNISEX SPORTSWEAR CITY TECH WINDBREAKER PANTS'),'pants')
        # 2. Levi's and Champion real SKUs accepted; 9-digit store IDs rejected by Lens helper
        self.assertEqual(value7.codes("Levi's",'A7364-0001'),{'A73640001'})
        self.assertEqual(value7.codes('Champion','221809'),{'221809'})
        self.assertEqual(lens_live_helper._clean_sku('112357210','Converse'),'')
        self.assertEqual(lens_live_helper._clean_sku('112349189',"Levi's"),'')
        self.assertEqual(lens_live_helper._clean_sku('JW5085','adidas'),'JW5085')
        self.assertEqual(lens_live_helper._clean_sku('221809','Champion'),'221809')
        # 3. Standard Magento 2 jsonConfig (SklepMartes) extracts only sizes with non-empty products[]
        martes='"jsonConfig":{"attributes":{"153":{"id":"153","code":"size","label":"Rozmiar","options":[{"id":"1","label":"S","products":["101"]},{"id":"2","label":"M","products":[]},{"id":"3","label":"L","products":["103"]}]}}}'
        self.assertEqual(html_conn._extract_embedded_platform_sizes(martes),['S','L'])
        # 4. Price-asc sorting and shipping applied to Polish Nike/adidas giants
        _,stores=sources7.config(Path(__file__).resolve().parents[1],'local',False)
        self.assertIn('sort=price_asc',stores['sizeer_nike_wyp']['url'])
        self.assertIn('sort=price_asc',stores['jdsports_nike_odziez']['url'])
        self.assertIn('product_list_order=price',stores['sportano_nike_wyp']['url'])
        self.assertIn('order=product.price.asc',stores['eastend_adidas']['url'])
        self.assertEqual(stores['sklepmartes_wyprzedaz_odziez']['shipping_to_pl'],12.0)
        # 5. Dickies rejects SportSpar internal 10-digit code, RSS ignores EUR price as jacket size
        self.assertEqual(value7.codes('Dickies','36235-67594'),set())
        self.assertEqual(value7.codes('Dickies','DK0A4XT6BLK1'),{'DK0A4XT6BLK1'})
        from scanner.connectors import deals_rss
        self.assertEqual(deals_rss._extract_sizes('Adidas Jacke (Größe XS & S) 45€ statt 90€','','jackets'),['XS','S'])
        # 6. Champion 116745-KK001 SKU pattern recognized & radar7 priority brands include Nike/adidas
        self.assertEqual(value7.codes('Champion','Champion 116745-KK001 czarna bluza'),{'116745KK001'})
        self.assertIn('Nike',radar7._VERIFY_TOP_BRANDS)
        self.assertIn('adidas',radar7._VERIFY_TOP_BRANDS)
        # 7. _ingest_peer_history handles two variants with same URL & stamp without IntegrityError
        import json as _json
        with tempfile.TemporaryDirectory() as td:
            db=history7.connect(':memory:')
            p=Path(td)/'laptop-full.json'
            p.write_text(_json.dumps({'format':7,'stamp':1000,'items':[
                {'url':'https://x.pl/p1','price':50.0,'title':'A'},
                {'url':'https://x.pl/p1','price':55.0,'title':'A'},
            ]}),'utf8')
            engine7._ingest_peer_history(db,Path(td),None,'cloud-full',1100)
            self.assertEqual(db.execute('SELECT count(*) FROM prices').fetchone()[0],1)
        # 8. v13 Lens-first coverage_status & CDN-blocked domain fallback
        self.assertIn('50style.pl',lens_live_helper._CDN_BLOCKED_DOMAINS)
        st_lens=lens_live_helper.coverage_status()
        self.assertIn('coverage_pct',st_lens)
    def test_v14_nike_adidas_parsers_and_priority(self):
        from scanner.connectors import cards, outlets
        import json as _json
        fx={'PLN':1.0,'EUR':4.28}
        # 1. Intersport JSON data-row parser
        inter_html="""<div data-product_id="1" data-row='{"product_id":"1","name":"Bluza męska Nike Club Fleece BV2654","sku":"196_NIKE_BV2654-010","price":"299.99","price_promo":"119.99","manufacturer_name":"Nike","url_path":"bluza-nike-bv2654.html","sizes_str":"S M L XL","obrazekURLOrig":"https://www.intersport.pl/img/1.jpg"}'></div>"""
        st_i={'id':'v7_inter_bluzy','name':'Intersport','url':'https://www.intersport.pl/odziez/bluzy/wyprzedaz/','currency':'PLN','shipping_to_pl':12.99}
        oi=cards.parse_intersport(inter_html,st_i,fx,st_i['url'])
        self.assertEqual(len(oi),1)
        self.assertEqual((oi[0].brand,oi[0].price_pln,oi[0].original_price_pln,oi[0].sizes),('Nike',119.99,299.99,['S','M','L','XL']))
        # 2. Modivo card parser
        mod_html='<li data-product-card="0" class="product-list-item"><a href="/p/nike-bluza-czarny-1"><img src="https://img.modivo.cloud/p/1.jpg" alt="Nike Nike Bluza Club Fleece Czarny"></a><div class="product-price"><span>129,99 zł</span><span>259,99 zł</span></div></li>'
        st_m={'id':'mod','name':'Modivo','url':'https://modivo.pl/c/nike','currency':'PLN','shipping_to_pl':9.99}
        om=cards.parse_modivo(mod_html,st_m,fx,st_m['url'])
        self.assertEqual(len(om),1)
        self.assertEqual((om[0].brand,om[0].price_pln,om[0].original_price_pln,om[0].title),('Nike',129.99,259.99,'Nike Bluza Club Fleece Czarny'))
        # 3. OLX new-only parser rejects used/vintage/bulk
        olx_payload={'listing':{'listing':{'ads':[
            {'title':'Bluza Nike Club czarna nowa','url':'https://www.olx.pl/d/oferta/1.html','price':{'regularPrice':{'value':75}},'params':[{'key':'state','normalizedValue':'new'},{'key':'size','normalizedValue':'l'},{'key':'fashionbrand','normalizedValue':'nike'}],'photos':['https://olxcdn.com/1.jpg']},
            {'title':'Bluza Nike vintage retro','url':'https://www.olx.pl/d/oferta/2.html','price':{'regularPrice':{'value':75}},'params':[{'key':'state','normalizedValue':'new'},{'key':'size','normalizedValue':'m'}],'photos':[]},
            {'title':'Bluza Nike uzywana','url':'https://www.olx.pl/d/oferta/3.html','price':{'regularPrice':{'value':50}},'params':[{'key':'state','normalizedValue':'used'}],'photos':[]},
        ]}}}
        olx_body='window.__PRERENDERED_STATE__ = ' + _json.dumps(_json.dumps(olx_payload)) + ';'
        st_o={'id':'v7_olx_nike_bluza','name':'OLX','url':'https://www.olx.pl/moda/','connector':'olx','currency':'PLN','shipping_to_pl':11.99}
        oo=list(outlets.parse(olx_body,st_o,fx))
        self.assertEqual(len(oo),1)
        self.assertEqual((oo[0].brand,oo[0].price_pln,oo[0].sizes,getattr(oo[0],'source_type','')),('Nike',75.0,['L'],'local'))
        # 4. Allegro Lokalnie parser requires new-with-tags & extracts size
        al_ld={'@type':'ItemList','itemListElement':[
            {'item':{'@type':'Product','name':'Nike Sportswear bluza czarna M CZ8336-063 nowa z metką','image':'https://a.allegroimg.com/1.jpg','offers':{'price':'65','url':'https://allegrolokalnie.pl/oferta/1'}}},
            {'item':{'@type':'Product','name':'Nike bluza uzywana M','offers':{'price':'40','url':'https://allegrolokalnie.pl/oferta/2'}}},
        ]}
        al_body=f'<script type="application/ld+json">{_json.dumps(al_ld)}</script>'
        st_a={'id':'v7_alok_nike_bluza','name':'Allegro Lokalnie','url':'https://allegrolokalnie.pl/oferty/q/nike','connector':'allegro_local','currency':'PLN','shipping_to_pl':10.99}
        oa=list(outlets.parse(al_body,st_a,fx))
        self.assertEqual(len(oa),1)
        self.assertEqual((oa[0].brand,oa[0].sizes,getattr(oa[0],'source_type','')),('Nike',['M'],'local'))
        # 5. Nike/adidas priority in liquidity & classify (accepts -38% Nike hoodie & local Nike hoodie)
        liq_nike=value7.liquidity_profile('Nike','Nike Bluza Club Fleece czarna','hoodie','m',['M','L'],85,75)
        liq_umbro=value7.liquidity_profile('Umbro','Umbro Bluza czarna','hoodie','m',['M','L'],85,75)
        self.assertGreater(liq_nike['liquidity'],liq_umbro['liquidity']+15)
        cfg,_=sources7.config(BASE,'local',False)
        o_n38=Offer('t','T','Nike Bluza męska czarna','Nike','https://x.pl/1',99,160,sizes=['M','L'])
        self.assertIsNotNone(radar7.classify(o_n38,{},None,None,cfg))
        self.assertIsNotNone(radar7.classify(oa[0],{},None,None,cfg))
        # 6. combine() backfills liquidity & buy_grade for older peer feed items
        peer={'format':7,'node':'server','fast':False,'stamp':1000,'removed':{},'items':[
            {'id':'p1','store_id':'s','brand':'Nike','title':'Nike SB Bluza czarna','url':'https://x.pl/1','price':80.0,'fee':12.0,'free':200.0,'cost':92.0,'shoe':False,'sizes':['M','L'],'radar':True,'score':80,'stamp':1000,'target_ok':False,'shipping_unknown':False,'history':{},'quotes':{},'signals':[]}
        ]}
        comb=engine7.combine([peer],1050)
        self.assertIn(comb[0]['buy_grade'],('A','B'))
        self.assertGreater(comb[0]['liquidity'],60)
    def test_v15_pure_lens_confidence_and_sku_first(self):
        from scripts import lens_live_helper
        # 1. Clean SKU formatting for Google Shopping SKU-first queries
        self.assertEqual(lens_live_helper._fmt_sku_query('Nike','FZ4081222'),'Nike FZ4081-222')
        self.assertEqual(lens_live_helper._fmt_sku_query('Jordan','FN5842457'),'Jordan FN5842-457')
        self.assertEqual(lens_live_helper._fmt_sku_query('adidas','JY1337'),'adidas JY1337')
        # 2. Low-confidence Lens entry must NOT trap or promote an item; high-confidence trusted Lens drives profit
        orig_loader=engine7._load_lens_live
        try:
            engine7._load_lens_live=lambda:{
                'low1':{'low':90,'p25':95,'median':260,'count':2,'confidence':'low','stamp':1040},
                'ok1':{'low':140,'p25':190,'median':250,'trusted_count':4,'trusted_p25':195,'trusted_med':245,'count':12,'confidence':'high','stamp':1040},
                'trap1':{'low':95,'p25':105,'median':120,'trusted_count':3,'trusted_p25':105,'trusted_med':120,'count':10,'confidence':'high','stamp':1040},
            }
            feed={'format':7,'node':'laptop','fast':False,'stamp':1050,'removed':{},'items':[
                {'id':'low1','store_id':'s','brand':'Nike','title':'Nike Bluza czarna','url':'https://x.pl/1','price':80.0,'fee':10.0,'free':200.0,'cost':90.0,'basket_cost':82.5,'shoe':False,'sizes':['M','L'],'radar':True,'score':80,'stamp':1050,'target_ok':False,'shipping_unknown':False,'buy_grade':'B','liquidity':70,'history':{},'quotes':{},'signals':[]},
                {'id':'ok1','store_id':'s','brand':'adidas','title':'adidas Bluza czarna','url':'https://x.pl/2','price':80.0,'fee':10.0,'free':200.0,'cost':90.0,'basket_cost':82.5,'shoe':False,'sizes':['M','L'],'radar':True,'score':80,'stamp':1050,'target_ok':False,'shipping_unknown':False,'buy_grade':'B','liquidity':70,'history':{},'quotes':{},'signals':[]},
                {'id':'trap1','store_id':'s','brand':'adidas','title':'adidas Bluza szara','url':'https://x.pl/3','price':90.0,'fee':10.0,'free':200.0,'cost':100.0,'basket_cost':92.5,'shoe':False,'sizes':['M','L'],'radar':True,'score':80,'stamp':1050,'target_ok':False,'shipping_unknown':False,'buy_grade':'A','liquidity':75,'history':{},'quotes':{},'signals':[]},
            ]}
            by_id={it['id']:it for it in engine7.combine([feed],1060)}
            self.assertTrue(by_id['low1'].get('lens_low_conf'))
            self.assertFalse(by_id['low1'].get('lens_trap'))
            self.assertFalse(by_id['low1'].get('lens_verified'))
            self.assertTrue(by_id['ok1'].get('lens_verified'))
            self.assertEqual(by_id['ok1'].get('buy_grade'),'A')
            self.assertTrue(by_id['trap1'].get('lens_trap'))
            self.assertEqual(by_id['trap1'].get('buy_grade'),'C')
        finally:
            engine7._load_lens_live=orig_loader
    def test_v16_live_store_price_checker(self):
        from scripts import lens_store_checker as lsc
        # 1. JSON-LD InStock extraction + PLN conversion
        html_ok='<html><head><title>Bluza adidas ZNE JW4729</title><script type="application/ld+json">{"@type":"Product","name":"Bluza adidas","offers":{"@type":"Offer","price":"219.99","priceCurrency":"PLN","availability":"https://schema.org/InStock"}}</script></head></html>'
        r_ok=lsc.parse_store_page(html_ok,'https://sportroom.pl/p/1',brand='adidas')
        self.assertTrue(r_ok['ok'])
        self.assertEqual((r_ok['price'],r_ok['in_stock'],r_ok['store']),(219.99,True,'sportroom.pl'))
        # 2. OutOfStock must be rejected so ghost sold-out listings never poison valuation
        html_oos='<html><head><title>Bluza adidas ZNE</title><script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","price":"89.00","priceCurrency":"PLN","availability":"https://schema.org/OutOfStock"}}</script></head></html>'
        r_oos=lsc.parse_store_page(html_oos,'https://r-gol.com/p/1',brand='adidas')
        self.assertFalse(r_oos['ok'])
        self.assertEqual(r_oos['reason'],'out_of_stock')
        # 3. EUR conversion & brand mismatch guard
        html_eur='<html><head><title>Nike Tech Fleece Hoodie</title><script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer","price":"50.00","priceCurrency":"EUR","availability":"https://schema.org/InStock"}}</script></head></html>'
        r_eur=lsc.parse_store_page(html_eur,'https://shop.de/p/1',brand='Nike',fx={'EUR':4.30,'PLN':1.0})
        self.assertTrue(r_eur['ok'])
        self.assertEqual(r_eur['price'],215)
        r_bad=lsc.parse_store_page(html_eur,'https://shop.de/p/1',brand='adidas')
        self.assertFalse(r_bad['ok'])
        # 4. Two shops with the SAME producer code beat the higher Lens snippet and expose a trap
        orig_loader=engine7._load_lens_live
        try:
            engine7._load_lens_live=lambda:{
                'live_trap':{'low':190,'p25':210,'median':250,'count':8,'confidence':'high','stamp':1040,'live_stores':[
                    {'store':'r-gol.com','price':115,'url':'https://r-gol.com/p/1','match':'exact','in_stock':True,'live':True},
                    {'store':'sizeer.pl','price':129,'url':'https://sizeer.pl/p/1','match':'exact','in_stock':True,'live':True}]},
            }
            feed={'format':7,'node':'laptop','fast':False,'stamp':1050,'removed':{},'items':[
                {'id':'live_trap','store_id':'s','sku':'CZ8336010','goal':50,'brand':'Nike','title':'Nike Bluza czarna','url':'https://x.pl/1','price':85.0,'fee':10.0,'free':200.0,'cost':95.0,'basket_cost':87.5,'shoe':False,'sizes':['M','L'],'radar':True,'score':80,'stamp':1050,'target_ok':False,'shipping_unknown':False,'buy_grade':'A','liquidity':75,'history':{},'quotes':{},'signals':[]},
            ]}
            res=engine7.combine([feed],1060)[0]
            self.assertTrue(res.get('lens_trap'))
            self.assertEqual(res.get('buy_grade'),'C')
        finally:
            engine7._load_lens_live=orig_loader

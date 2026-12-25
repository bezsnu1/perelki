'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const bsm = require('../scripts/brand_size_matrix.js');
const qf = require('../scripts/quick_flip_evaluator.js');
const bm = require('../scripts/quick_flip_bookmarklet.js');
const antifake = require('../scripts/antifake_detector.js');
const importCalc = require('../scripts/import_cost_calc.js');
const platformFees = require('../scripts/platform_fees.js');
const taxPl = require('../scripts/resell_tax_pl.js');
const leaderboard = require('../scripts/store_leaderboard.js');

// ============================================================================
// 1. BRAND-SPECIFIC SNEAKER SIZING MATRIX (6 MAREK: NIKE/JORDAN, ADIDAS, NB, ASICS, SALOMON)
// ============================================================================

test('BrandMatrix: Nike/Jordan vs adidas (US 10.5 = EU 44.5 vs EU 44 2/3, UK 10 vs UK 9.5, ułamki Unicode)', () => {
  const nike = bsm.convertSize('US 10.5', { brand: 'Nike' });
  const jordan = bsm.convertSize('US 10.5', { brand: 'Jordan' });
  const adidas = bsm.convertSize('US 10.5', { brand: 'adidas' });

  assert.equal(nike.valid, true);
  assert.equal(nike.eu, '44.5');
  assert.equal(nike.uk, 9.5);
  assert.equal(nike.cm, 28.5);
  assert.equal(jordan.eu, '44.5');

  assert.equal(adidas.valid, true);
  assert.equal(adidas.eu, '44 2/3');
  assert.equal(adidas.uk, 10);
  assert.equal(adidas.cm, 27.6);
  assert.equal(adidas.jp, 285);

  // Odwrotna konwersja i ułamki Unicode
  assert.equal(bsm.normalizeSizeToEu('44⅔', { brand: 'adidas' }), '44 2/3');
  assert.equal(bsm.normalizeSizeToEu('43⅓', { brand: 'adidas' }), '43 1/3');
  assert.equal(bsm.normalizeSizeToEu('EU 38 2/3', { brand: 'adidas' }), '38 2/3');
  assert.equal(bsm.normalizeSizeToEu('42½', { brand: 'Nike' }), '42.5');
  assert.equal(bsm.normalizeSizeToEu('JP 285', { brand: 'adidas' }), '44 2/3');
  assert.equal(bsm.normalizeSizeToEu('JP 275', { brand: 'Nike' }), '43');

  // Shopify multi-label i zapis wieloregionowy
  assert.equal(bsm.normalizeSizeToEu('US9.0,EU42.5,UK8.0', { brand: 'Nike' }), '42.5');
  assert.equal(bsm.normalizeSizeToEu('42 / Black / White', { brand: 'Nike' }), '42');
});

test('BrandMatrix: WMNS vs MENS shift — Nike (+1.5 US) vs adidas & Salomon (+1.0 US) bez pomyłek', () => {
  // Nike WMNS US 10 = EU 42 (NIE EU 44 jak w MENS!)
  const nikeW10 = bsm.convertSize('US W 10', { brand: 'Nike' });
  assert.equal(nikeW10.valid, true);
  assert.equal(nikeW10.gender, 'women');
  assert.equal(nikeW10.eu, '42');
  assert.equal(nikeW10.uk, 7.5);
  assert.ok(nikeW10.mensShiftWarningPl.includes('EU 42'));
  assert.ok(nikeW10.mensShiftWarningPl.includes('EU 44'));

  // Nike WMNS US 8 = EU 39 vs adidas WMNS US 8 = EU 40 vs Salomon WMNS US 8 = EU 40!
  const nikeW8 = bsm.convertSize('US W 8', { brand: 'Nike' });
  const adidasW8 = bsm.convertSize('US W 8', { brand: 'adidas' });
  const salomonW8 = bsm.convertSize('US W 8', { brand: 'Salomon' });
  assert.equal(nikeW8.eu, '39');
  assert.equal(nikeW8.uk, 5.5);
  assert.equal(adidasW8.eu, '40');
  assert.equal(adidasW8.uk, 6.5);
  assert.equal(salomonW8.eu, '40');
  assert.equal(salomonW8.uk, 6.5);

  // Auto-wykrywanie WMNS po tytule i po SKU (DD1503-101)
  const dunkWmns = bsm.convertSize('US 8.5', { sku: 'DD1503-101', title: 'Nike Dunk Low WMNS Panda' });
  assert.equal(dunkWmns.gender, 'women');
  assert.equal(dunkWmns.eu, '40');
  assert.equal(bsm.classifyBrandSizeLiquidity('US 8.5', { sku: 'DD1503-101', title: 'Nike Dunk Low WMNS Panda' }).tier, 'HOT');

  // Jeśli ktoś omyłkowo porównuje damski rozmiar US W 10 (EU 42) — dla WMNS EU 42 to MID, a EU 43 to BRICK!
  assert.equal(bsm.classifyBrandSizeLiquidity('US W 10', { brand: 'Nike' }).tier, 'MID');
  assert.equal(bsm.classifyBrandSizeLiquidity('US W 11', { brand: 'Nike' }).tier, 'BRICK');
});

test('BrandMatrix: New Balance (UK = US - 0.5, brak EU 41/46), Asics (brak EU 43/45.5), Salomon (skala 1/3 i 2/3)', () => {
  // New Balance: UK 9 = EU 43 (podczas gdy Nike UK 9 = EU 44!)
  const nbUk9 = bsm.convertSize('UK 9', { brand: 'New Balance' });
  const nikeUk9 = bsm.convertSize('UK 9', { brand: 'Nike' });
  assert.equal(nbUk9.eu, '43');
  assert.equal(nbUk9.us, 9.5);
  assert.equal(nikeUk9.eu, '44');
  assert.equal(nikeUk9.us, 10);

  // New Balance pomija EU 41 (US 8 = EU 41.5) oraz EU 46 (US 12 = EU 46.5)
  assert.equal(bsm.convertSize('US 8', { brand: 'New Balance' }).eu, '41.5');
  assert.equal(bsm.convertSize('US 12', { brand: 'New Balance' }).eu, '46.5');
  assert.equal(bsm.convertSize('US W 10', { brand: 'New Balance' }).eu, '41.5');

  // Asics: US 9.5 = EU 43.5 (Asics NIE MA EU 43!), US 8 = EU 41.5, US 11.5 = EU 46
  const asicsUs95 = bsm.convertSize('US 9.5', { brand: 'Asics' });
  assert.equal(asicsUs95.eu, '43.5');
  assert.equal(asicsUs95.uk, 8.5);
  assert.equal(bsm.convertSize('US 8', { brand: 'Asics' }).eu, '41.5');
  assert.equal(bsm.convertSize('US 11.5', { brand: 'Asics' }).eu, '46');

  // Ostrzeżenie gdy dla Asics ktoś poda nieistniejące EU 43
  const asicsEu43 = bsm.convertSize('EU 43', { brand: 'Asics' });
  assert.equal(asicsEu43.exactMatch, false);
  assert.ok(asicsEu43.warningsPl.some((w) => w.includes('pomija')));

  // Salomon: francuska skala 1/3 i 2/3 (US 9.5 = UK 9 = EU 43 1/3; US 10.5 = UK 10 = EU 44 2/3)
  const sal95 = bsm.convertSize('US 9.5', { brand: 'Salomon' });
  const sal105 = bsm.convertSize('US 10.5', { brand: 'Salomon' });
  assert.equal(sal95.eu, '43 1/3');
  assert.equal(sal95.uk, 9);
  assert.equal(sal105.eu, '44 2/3');
  assert.equal(sal105.uk, 10);

  // Porównanie między wszystkimi 5 matrycami (compareBrandEquivalent)
  const cmpUk9 = bsm.compareBrandEquivalent('UK 9', { gender: 'men' });
  assert.equal(cmpUk9.nike.eu, '44');
  assert.equal(cmpUk9.adidas.eu, '43 1/3');
  assert.equal(cmpUk9.new_balance.eu, '43');
  assert.equal(cmpUk9.asics.eu, '44');
  assert.equal(cmpUk9.salomon.eu, '43 1/3');
});

test('BrandMatrix: GS / Youth dokładne progi (3.5Y–7Y -> EU 35.5–40), detekcja SKU GS i blokada fałszywego HOT', () => {
  // 6.5Y -> EU 39, ale ZAWSZE YOUTH_GS / BRICK (nigdy dorosły HOT!)
  const gs65 = bsm.classifyBrandSizeLiquidity('6.5Y', { brand: 'Nike' });
  assert.equal(gs65.isYouthGS, true);
  assert.equal(gs65.liquidityCode, 'YOUTH_GS');
  assert.equal(gs65.tier, 'BRICK');
  assert.equal(gs65.sizeNormalized, '39');
  assert.equal(gs65.conversion.usLabel, '6.5Y');

  // 7Y -> EU 40 (górna granica GS)
  const gs7 = bsm.convertSize('7Y', { brand: 'Jordan' });
  assert.equal(gs7.eu, '40');
  assert.equal(gs7.isYouthGS, true);
  assert.equal(gs7.gsOutOfRange, false);

  // Poza skalą GS (> 7Y / > EU 40) -> flaga gsOutOfRange!
  const badGs = bsm.convertSize('EU 42', { title: 'Air Jordan 4 Military Black GS', sku: '408452-111' });
  assert.equal(badGs.isYouthGS, true);
  assert.equal(badGs.gsOutOfRange, true);
  assert.ok(badGs.warningsPl.some((w) => w.includes('nie istnieje')));

  // Detekcja GS po samym SKU (Nike Dunk Low GS CW1590-100, NB GS GC9060EC, Asics GS 1204A123-001)
  assert.equal(bsm.classifyBrandSizeLiquidity('38.5', { sku: 'CW1590-100' }).liquidityCode, 'YOUTH_GS');
  assert.equal(bsm.classifyBrandSizeLiquidity('38', { sku: 'GC9060EC' }).liquidityCode, 'YOUTH_GS');
  assert.equal(bsm.classifyBrandSizeLiquidity('39', { sku: '1204A123-001' }).liquidityCode, 'YOUTH_GS');

  // Rozmiar dziecięcy TD/PS (12C)
  const td12c = bsm.classifyBrandSizeLiquidity('12C', { brand: 'Nike' });
  assert.equal(td12c.isYouthGS, true);
  assert.equal(td12c.liquidityCode, 'YOUTH_GS');
});

test('QuickFlip + BrandMatrix: poprawna konwersja US/UK w ocenie KUP oraz twarda blokada pułapki GS_YOUTH_TRAP', () => {
  // 1. New Balance 9060 Sea Salt z UK 9 -> NB UK 9 = EU 43 (HOT!) -> KUP na BSTN DE za 105 EUR
  const nbDeal = qf.evaluateQuickFlip({
    price: 105,
    currency: 'EUR',
    sku: 'U9060MAC',
    size: 'UK 9',
    source: 'bstn_eu',
    title: 'New Balance 9060 Sea Salt U9060MAC',
  });
  assert.equal(nbDeal.decision, 'KUP');
  assert.equal(nbDeal.sizeLiquidity.sizeNormalized, '43');
  assert.equal(nbDeal.sizeLiquidity.tier, 'HOT');
  assert.equal(nbDeal.sizeLiquidity.brand, 'new_balance');

  // 2. adidas Samba OG z US 10.5 -> konwersja na EU 44 2/3 (HOT!)
  const adidasDeal = qf.evaluateQuickFlip({
    price: 65,
    currency: 'EUR',
    sku: 'B75806',
    size: 'US 10.5',
    source: 'bstn_eu',
    title: 'adidas Samba OG White Black B75806',
  });
  assert.equal(adidasDeal.sizeLiquidity.sizeNormalized, '44 2/3');
  assert.equal(adidasDeal.sizeLiquidity.tier, 'HOT');
  assert.equal(adidasDeal.sizeLiquidity.brand, 'adidas');

  // 3. Pułapka GS: Dunk Low Panda GS (6.5Y / EU 39) za 260 zł NIE MOŻE dać KUP na bazie dorosłego benchmarku!
  const gsTrap = qf.evaluateQuickFlip({
    price: 260,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '6.5Y',
    source: 'vinted',
    title: 'Nike Dunk Low Panda GS 6.5Y EU 39',
    description: 'Nowe z paragonem Nike',
    seller: { reviews_count: 25, rating: 4.9 },
    photos: { count: 6, has_size_tag: true, has_box_label: true, has_receipt: true },
  });
  assert.equal(gsTrap.decision, 'OMIŃ');
  assert.equal(gsTrap.reasonCode, 'GS_YOUTH_TRAP');
  assert.equal(gsTrap.sizeLiquidity.liquidityCode, 'YOUTH_GS');
  assert.equal(gsTrap.quickScore, 0);

  // 4. HTML bundle parity check: scanner/quick_flip.html musi mieć wbudowane PerelkiBrandSizeMatrix
  const html = fs.readFileSync(path.join(__dirname, '..', 'scanner', 'quick_flip.html'), 'utf8');
  const scriptMatches = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  const rawScript = scriptMatches[scriptMatches.length - 1][1];
  const engineBundle = rawScript.slice(0, rawScript.indexOf(';(function() {'));
  const sandbox = { console, URL, URLSearchParams, Intl, Math, Date, JSON, Number, String, Array, Object, Set, Map, RegExp, Error };
  sandbox.globalThis = sandbox;
  vm.runInContext(engineBundle, vm.createContext(sandbox));
  assert.ok(sandbox.PerelkiBrandSizeMatrix, 'PerelkiBrandSizeMatrix musi być wbudowane w quick_flip.html');
  assert.equal(sandbox.PerelkiBrandSizeMatrix.normalizeSizeToEu('US 10.5', { brand: 'adidas' }), '44 2/3');
  assert.equal(sandbox.PerelkiBrandSizeMatrix.normalizeSizeToEu('UK 9', { brand: 'New Balance' }), '43');
});

// ============================================================================
// 2. CHAOS / FUZZ STRESS TESTS — DZIWNE WALUTY, USZKODZONY JSON-LD, UTF-8, NULL, FUZZ
// ============================================================================

test('Chaos JS: dziwne waluty, spacje nierozdzielające, ujemne ceny, NaN/Infinity i mieszany UTF-8', () => {
  // Poprawne parsowanie trudnych formatów cenowych
  assert.equal(bm.parseNumericPrice('1 299,99 zł'), 1299.99);
  assert.equal(bm.parseNumericPrice('1\u00a0299,99\u202fPLN'), 1299.99);
  assert.equal(bm.parseNumericPrice('€149.95'), 149.95);
  assert.equal(bm.parseNumericPrice('149,95 €'), 149.95);
  assert.equal(bm.parseNumericPrice('£119.00'), 119);
  assert.equal(bm.parseNumericPrice('1.299,00 €'), 1299);
  assert.equal(bm.parseNumericPrice('1.299 €'), 1299);
  assert.equal(bm.parseNumericPrice('\ufeff329,99 zł\x00'), 329.99);

  // Ujemne, puste, śmieci, NaN, Infinity, obiekty -> ZAWSZE 0 (bez crasha!)
  for (const bad of ['-50 zł', '-€149.95', '−199 PLN', 'Gratis', 'N/A', '', '   ', null, undefined, NaN, Infinity, -Infinity, true, false, {}, []]) {
    assert.equal(bm.parseNumericPrice(bad), 0, `Oczekiwano 0 dla: ${String(bad)}`);
  }

  // Ekstrakcja ze zrzutu strony z dziwnymi walutami i uszkodzonym JSON-LD
  const weirdPln = bm.extractFromPageSnapshot({
    url: 'https://www.vinted.pl/items/123',
    title: '\ufeffNike Air Force 1 07 CW2288-111 — żółć & łoś',
    jsonLdBlocks: [null, 'broken', 123, { '@type': 'Product', offers: 'invalid_not_object', image: { nested: 1 } }],
    bodyText: 'Super cena 1\u00a0299,99\u202fzł\nRozmiar 44⅔\nStan: nowe z metką',
  });
  assert.equal(weirdPln.price, 1299.99);
  assert.equal(weirdPln.currency, 'PLN');
  assert.equal(weirdPln.sku, 'CW2288-111');
  assert.equal(weirdPln.size, '44 2/3');

  const weirdEur = bm.extractFromPageSnapshot({
    url: 'https://www.bstn.com/eu_en/p/test',
    bodyText: 'Nike Dunk Low DD1391-100 €149.95 Size: EU 43',
  });
  assert.equal(weirdEur.price, 149.95);
  assert.equal(weirdEur.currency, 'EUR');

  const weirdGbp = bm.extractFromPageSnapshot({
    url: 'https://www.footpatrol.com/product/test',
    bodyText: 'New Balance U9060MAC £119.00 Size UK 9',
  });
  assert.equal(weirdGbp.price, 119);
  assert.equal(weirdGbp.currency, 'GBP');
});

test('Chaos JS: deterministyczny fuzz test (120 iteracji) na wszystkich 8 silnikach JS — zero nieobsłużonych wyjątków', () => {
  // Deterministyczny PRNG Mulberry32 (powtarzalny w CI)
  let seed = 20261225;
  const rnd = () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const pick = (arr) => arr[Math.floor(rnd() * arr.length)];

  const chaosStrings = [
    '', '   ', '\ufeff\x00\x01\x02', '1 299,99 zł', '€149.95', '£119.00', '-999 PLN',
    'US 10.5', 'US W 8.5', 'UK 9', '44⅔', '43⅓', '6.5Y', '12C', '999999', 'XXXL',
    'ąęćłńóśźż ĄĘĆŁŃÓŚŹŻ 👟🔥', '</script><img src=x onerror=alert(1)>',
    'A'.repeat(25000), '1:1 LJR PK batch bez pudełka i paragonu', 'DD1391-100', 'U9060MAC', 'L41086600',
  ];
  const chaosValues = [...chaosStrings, null, undefined, 0, -50, 1e12, NaN, Infinity, -Infinity, {}, [], true, false];
  const brands = ['', 'Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon', 'UNKNOWN', null, 123];
  const currencies = ['PLN', 'EUR', 'GBP', 'USD', 'JPY', '', null];
  const stores = ['vinted', 'olx', 'bstn_eu', 'footpatrol_uk', 'end_clothing_uk', 'pl_domestic', 'nonexistent', ''];

  // Najpierw ekstremalne wywołania null/undefined
  assert.doesNotThrow(() => bsm.convertSize(null, null));
  assert.doesNotThrow(() => bsm.classifyBrandSizeLiquidity(undefined, null));
  assert.doesNotThrow(() => qf.evaluateQuickFlip(null, null));
  assert.doesNotThrow(() => bm.extractFromPageSnapshot(null));
  assert.doesNotThrow(() => antifake.analyzeListing({}));
  assert.doesNotThrow(() => importCalc.calculateImportCost({ priceNative: NaN, currency: 'GBP' }));

  for (let i = 0; i < 120; i++) {
    const rawSize = pick(chaosValues);
    const brand = pick(brands);
    const title = pick(chaosValues);
    const sku = pick(chaosValues);
    const price = pick([0, -10, 50, 275, 1299.99, NaN, Infinity, '1 299,99 zł', '€149.95', null]);
    const cur = pick(currencies);
    const store = pick(stores);

    const conv = bsm.convertSize(rawSize, { brand, title, sku });
    assert.equal(typeof conv.valid, 'boolean');
    if (conv.euNum !== null) assert.ok(Number.isFinite(conv.euNum));

    const liq = bsm.classifyBrandSizeLiquidity(rawSize, { brand, title, sku });
    assert.ok(['HOT', 'MID', 'BRICK'].includes(liq.tier));
    assert.ok(Number.isFinite(liq.estSellDays));

    const evalRes = qf.evaluateQuickFlip({
      price,
      currency: cur,
      size: rawSize,
      brand: typeof brand === 'string' ? brand : '',
      sku: typeof sku === 'string' ? sku : '',
      title: typeof title === 'string' ? title : '',
      description: pick(chaosStrings),
      source: store,
    });
    assert.ok(['KUP', 'NEGOCJUJ', 'OMIŃ'].includes(evalRes.decision));
    assert.ok(Number.isFinite(evalRes.quickScore) && evalRes.quickScore >= 0 && evalRes.quickScore <= 100);
    assert.ok(Number.isFinite(evalRes.importCost.effectiveLandedCostPln));

    const snap = bm.extractFromPageSnapshot({
      url: pick(['', 'not-a-url', 'https://www.vinted.pl/items/1', 'javascript:alert(1)']),
      title: typeof title === 'string' ? title : '',
      bodyText: pick(chaosStrings),
      jsonLdBlocks: pick([[], [null], [{ '@type': 'Product', offers: { price } }]]),
    });
    assert.ok(Number.isFinite(snap.price) && snap.price >= 0);

    const af = antifake.analyzeListing({
      title: typeof title === 'string' ? title : '',
      description: pick(chaosStrings),
      sku: typeof sku === 'string' ? sku : '',
      price_pln: typeof price === 'number' && Number.isFinite(price) ? Math.max(0, price) : 0,
      platform: pick(['vinted', 'olx', 'allegro_lokalnie', 'authorized_retail']),
    });
    assert.ok(Number.isFinite(af.risk_score) && af.risk_score >= 0 && af.risk_score <= 100);
  }

  // Dodatkowy smoke test odporności kalkulatora podatkowego PL, prowizji i leaderboardu
  const feeRes = platformFees.calculatePlatformNet('vinted', { buyPricePln: 200, salePricePln: 400 });
  assert.ok(Number.isFinite(feeRes.net_profit_pln));

  const csvOut = taxPl.exportSalesLedgerCsv([
    { saleDate: '2026-03-10', sku: 'DD1391-100', description: '=HYPERLINK("http://evil","x"); żółć', buyPricePln: 250, salePricePln: 450, platform: 'vinted' },
  ]);
  assert.ok(csvOut.startsWith('\ufeff'), 'CSV musi zaczynać się od UTF-8 BOM');
  assert.ok(!csvOut.includes(';=HYPERLINK'), 'CSV musi chronić przed formułą Excel CSV-injection');

  const lb = leaderboard.buildLeaderboard({
    offers: [{ source: 'bstn', brand: 'Nike', pricePLN: 300, discountPct: 40, netProfitPln: 120, roiPct: 40, hotSizes: ['43'] }, {}],
    sales: [],
  });
  assert.ok(Array.isArray(lb.storesLeaderboard));
  assert.ok(Array.isArray(lb.brandsLeaderboard));
});

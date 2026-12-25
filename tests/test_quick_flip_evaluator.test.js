'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const qf = require('../scripts/quick_flip_evaluator.js');
const bm = require('../scripts/quick_flip_bookmarklet.js');

// ============================================================================
// 1. QUICK-FLIP LIVE EVALUATOR — DECYZJE KUP / NEGOCJUJ / OMIŃ
// ============================================================================

test('QuickFlip: KUP na prawdziwej perełce Vinted PL i na okazji EU EUR (BSTN DE, 0% cła) z wyceną wszystkich 6 platform', () => {
  // 1. Vinted PL: Nike Dunk Low Panda DD1391-100, EU 43 (HOT), 260 zł z paragonem i zdjęciami
  const vintedSteal = qf.evaluateQuickFlip({
    price: 260,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '43',
    source: 'vinted',
    title: 'Nike Dunk Low Retro Panda DD1391-100 EU 43 nowe',
    description: 'Oryginał z fakturą Nike SNKRS, pełen komplet z pudełkiem i paragonem',
    seller: { reviews_count: 35, rating: 4.9 },
    photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
  });
  assert.equal(vintedSteal.decision, 'KUP');
  assert.equal(vintedSteal.decisionCode, 'BUY');
  assert.equal(vintedSteal.color, 'green');
  assert.equal(vintedSteal.sizeLiquidity.tier, 'HOT');
  assert.equal(vintedSteal.antiFake.verdict, 'SAFE');
  assert.equal(vintedSteal.antiFake.isBlocked, false);
  assert.equal(vintedSteal.allPlatforms.length, 6);
  assert.equal(vintedSteal.bestPlatform.platform, 'vinted');
  assert.ok(vintedSteal.bestPlatform.netProfitPln >= 75);
  assert.ok(vintedSteal.bestPlatform.roiPct >= 25);
  assert.equal(vintedSteal.benchmark.id, 'nike-dunk-low-panda');

  // 2. BSTN DE (EUR, UE 0% cła): New Balance 9060 Sea Salt U9060MAC, €105 EUR, EU 43 (HOT)
  const bstnDeal = qf.evaluateQuickFlip({
    price: 105,
    currency: 'EUR',
    sku: 'U9060MAC',
    size: '43',
    source: 'bstn_eu',
    title: 'New Balance 9060 Sea Salt U9060MAC',
  });
  assert.equal(bstnDeal.decision, 'KUP');
  assert.equal(bstnDeal.importCost.zone, 'EU');
  assert.equal(bstnDeal.importCost.totalImportExtrasPln, 0);
  assert.equal(bstnDeal.antiFake.verdict, 'SAFE');
  assert.ok(bstnDeal.bestPlatform.netProfitPln >= 120);
  assert.ok(bstnDeal.quickScore >= 65);
});

test('QuickFlip: UK DDU (Footpatrol £145 GBP >150 EUR) zabija marżę cłem i VAT -> OMIŃ, podczas gdy END EU DDP -> KUP', () => {
  // Footpatrol UK DDU £145 GBP (~732 zł na metce, ale po 16.9% cła + 23% VAT + 75 zł DHL = ~1200+ zł -> strata przy 1050 zł!)
  const ukTrap = qf.evaluateQuickFlip({
    price: 145,
    currency: 'GBP',
    sku: 'DH6927-111',
    size: '43',
    source: 'footpatrol_uk',
    title: 'Air Jordan 4 Retro Military Black DH6927-111',
    resalePricePln: 1050,
  });
  assert.equal(ukTrap.decision, 'OMIŃ');
  assert.equal(ukTrap.reasonCode, 'UK_CUSTOMS_KILLED_MARGIN');
  assert.equal(ukTrap.importCost.exceedsDutyThreshold, true);
  assert.ok(ukTrap.importCost.totalImportExtrasPln > 400);
  assert.ok(ukTrap.bestPlatform.netProfitPln < 0);

  // END. Clothing EU (DDP w cenie, €99 EUR + €14 wys. = 486 zł <= target 508 zł) na Salomon XT-6 L41086600 -> KUP!
  const endDdp = qf.evaluateQuickFlip({
    price: 99,
    currency: 'EUR',
    sku: 'L41086600',
    size: '44',
    source: 'end_clothing_eu',
    title: 'Salomon XT-6 Black Phantom L41086600',
  });
  assert.equal(endDdp.decision, 'KUP');
  assert.equal(endDdp.importCost.ddpIncluded, true);
  assert.equal(endDdp.importCost.totalImportExtrasPln, 0);
});

test('QuickFlip: Tarcza Anti-Fake bezwzględnie wymusza OMIŃ na fejku/replice mimo ogromnego pozornego zysku', () => {
  const fakeDeal = qf.evaluateQuickFlip({
    price: 320,
    currency: 'PLN',
    sku: 'DH6927-111',
    size: '43',
    source: 'olx',
    title: 'Air Jordan 4 Military Black 1:1 EU 43 nowe',
    description: 'Prezent bez dowodu zakupu, bez pudełka i paragonu, LJR batch.',
    photos: { count: 2, has_size_tag: false, has_box_label: false },
  });
  assert.equal(fakeDeal.decision, 'OMIŃ');
  assert.equal(fakeDeal.reasonCode, 'ANTIFAKE_BLOCKED');
  assert.equal(fakeDeal.antiFake.isBlocked, true);
  assert.equal(fakeDeal.antiFake.verdict, 'LIKELY_FAKE');
  assert.equal(fakeDeal.quickScore, 0);
});

test('QuickFlip: NEGOCJUJ wylicza konkretną kontrofertę (suggestedOfferPln) oraz rozróżnia płynność HOT vs BRICK i rozmiary damskie', () => {
  // 1. Cienka marża na Vinted (Dunk Panda 330 zł: poniżej Break-Even 365, ale poniżej celu +70 zł / 25% ROI -> NEGOCJUJ!)
  const thinVinted = qf.evaluateQuickFlip({
    price: 330,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '43',
    source: 'vinted',
    title: 'Nike Dunk Low Retro Panda DD1391-100',
    description: 'Kupione na Zalando, oryginalne z fakturą i boxem',
    seller: { reviews_count: 30, rating: 4.9 },
    photos: { count: 7, has_size_tag: true, has_box_label: true, has_receipt: true },
  });
  assert.equal(thinVinted.decision, 'NEGOCJUJ');
  assert.equal(thinVinted.decisionCode, 'NEGOTIATE');
  assert.equal(thinVinted.color, 'yellow');
  assert.ok(thinVinted.suggestedOfferPln > 0 && thinVinted.suggestedOfferPln < 330);

  // Po zaakceptowaniu suggestedOfferPln oferta MUSI wejść w strefę KUP!
  const afterNeg = qf.evaluateQuickFlip({
    price: thinVinted.suggestedOfferPln,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '43',
    source: 'vinted',
    title: 'Nike Dunk Low Retro Panda DD1391-100',
    description: 'Kupione na Zalando, oryginalne z fakturą i boxem',
    seller: { reviews_count: 30, rating: 4.9 },
    photos: { count: 7, has_size_tag: true, has_box_label: true, has_receipt: true },
  });
  assert.equal(afterNeg.decision, 'KUP');

  // 2. Ten sam zakup 265 zł dla rozmiaru BRICK (EU 48 -> resale spada do 310 zł!) NIE może być KUP!
  const brickSize = qf.evaluateQuickFlip({
    price: 265,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '48',
    source: 'pl_domestic',
    title: 'Nike Dunk Low Retro Panda DD1391-100',
  });
  assert.equal(brickSize.sizeLiquidity.tier, 'BRICK');
  assert.notEqual(brickSize.decision, 'KUP');

  // 3. Damski model adidas Gazelle Indoor (W) IE7002: EU 38 2/3 = HOT, EU 43 = BRICK
  const wmnsHot = qf.classifySizeLiquidity('38 2/3', { gender: 'w', category: 'footwear' });
  const wmnsBrick = qf.classifySizeLiquidity('43', { gender: 'w', category: 'footwear' });
  assert.equal(wmnsHot.tier, 'HOT');
  assert.equal(wmnsBrick.tier, 'BRICK');
});

test('QuickFlip: obsługuje stan NO_BOX (wyklucza StockX/Klekt, zachowuje GOAT/Vinted) oraz model spoza Top 50', () => {
  const noBox = qf.evaluateQuickFlip({
    price: 220,
    currency: 'PLN',
    sku: 'DD1391-100',
    size: '43',
    source: 'pl_domestic',
    condition: 'NO_BOX',
    title: 'Nike Dunk Low Retro Panda DD1391-100',
  });
  const ineligIds = new Set(noBox.ineligiblePlatforms.map((p) => p.platform));
  assert.ok(ineligIds.has('stockx'));
  assert.ok(ineligIds.has('klekt_restocks'));
  assert.ok(noBox.allPlatforms.some((p) => p.platform === 'goat'));
  assert.ok(noBox.allPlatforms.some((p) => p.platform === 'vinted'));

  // Model spoza Top 50 bez ręcznej ceny -> MISSING_MARKET_PRICE + linki 1-klikowe
  const unknownNoPrice = qf.evaluateQuickFlip({
    price: 250,
    currency: 'PLN',
    sku: 'XX9999-001',
    size: '43',
    source: 'pl_domestic',
    title: 'Nike Unknown Rare Runner XX9999-001',
  });
  assert.equal(unknownNoPrice.decision, 'OMIŃ');
  assert.equal(unknownNoPrice.reasonCode, 'MISSING_MARKET_PRICE');
  assert.ok(unknownNoPrice.lookupLinks.stockx.includes('XX9999-001'));

  // Ten sam model z ręczną ceną sprzedaży 550 zł -> dynamiczne progi i KUP!
  const unknownWithPrice = qf.evaluateQuickFlip({
    price: 250,
    currency: 'PLN',
    sku: 'XX9999-001',
    size: '43',
    source: 'pl_domestic',
    title: 'Nike Unknown Rare Runner XX9999-001',
    resalePricePln: 550,
  });
  assert.equal(unknownWithPrice.decision, 'KUP');
  assert.ok(unknownWithPrice.thresholds.breakEvenBuyPln > 450);
});

// ============================================================================
// 2. BROWSER BOOKMARKLET — EKSTRAKCJA ZE SKLEPÓW, ROUNDTRIP I BEZPIECZEŃSTWO
// ============================================================================

test('Bookmarklet: poprawnie wyciąga cenę, walutę, SKU, rozmiar i źródło ze stron Vinted, OLX, eobuwie, BSTN, END i Footpatrol', () => {
  // 1. Vinted PL (P2P + opis do Anti-Fake)
  const vSnap = bm.extractFromPageSnapshot({
    url: 'https://www.vinted.pl/items/9912345-nike-dunk-low-panda',
    title: 'Nike Dunk Low Retro Panda DD1391-100 - Vinted',
    bodyText: 'Nike Dunk Low Panda DD1391-100\n275,00 zł\nRozmiar 43\nNowe z metką, faktura Nike SNKRS',
  });
  assert.equal(vSnap.source, 'vinted');
  assert.equal(vSnap.currency, 'PLN');
  assert.equal(vSnap.price, 275);
  assert.equal(vSnap.sku, 'DD1391-100');
  assert.equal(vSnap.size, '43');
  assert.ok(vSnap.desc.includes('SNKRS'));

  // 2. eobuwie.com.pl (JSON-LD Product)
  const eobSnap = bm.extractFromPageSnapshot({
    url: 'https://eobuwie.com.pl/p/salomon-xt-6-l41086600',
    title: 'Salomon XT-6',
    jsonLdBlocks: [{
      '@type': 'Product',
      name: 'Sneakersy Salomon XT-6 Black Phantom',
      sku: 'L41086600',
      offers: { price: '459.99', priceCurrency: 'PLN' },
      size: 'EU 44',
    }],
  });
  assert.equal(eobSnap.source, 'pl_domestic');
  assert.equal(eobSnap.price, 459.99);
  assert.equal(eobSnap.sku, 'L41086600');
  assert.equal(eobSnap.size, '44');

  // 3. BSTN DE (EUR JSON-LD)
  const bstnSnap = bm.extractFromPageSnapshot({
    url: 'https://www.bstn.com/eu_en/p/new-balance-9060-u9060mac',
    jsonLdBlocks: [{
      '@type': 'Product',
      name: 'New Balance 9060 Sea Salt',
      mpn: 'U9060MAC',
      offers: { price: '105.00', priceCurrency: 'EUR' },
    }],
    bodyText: 'Size: EU 43',
  });
  assert.equal(bstnSnap.source, 'bstn_eu');
  assert.equal(bstnSnap.currency, 'EUR');
  assert.equal(bstnSnap.price, 105);
  assert.equal(bstnSnap.sku, 'U9060MAC');

  // 4. END. Clothing EU (/eu/ EUR) vs END. UK (/gb/ GBP)
  const endEu = bm.extractFromPageSnapshot({
    url: 'https://www.endclothing.com/eu/asics-gel-kayano-14-1201a019-108.html',
    meta: { 'product:price:amount': '119', 'product:price:currency': 'EUR', 'og:title': 'Asics Gel-Kayano 14' },
    bodyText: 'Size EU 42.5',
  });
  assert.equal(endEu.source, 'end_clothing_eu');
  assert.equal(endEu.currency, 'EUR');
  assert.equal(endEu.sku, '1201A019-108');

  const endUk = bm.extractFromPageSnapshot({
    url: 'https://www.endclothing.com/gb/air-jordan-4-dh6927-111.html',
    bodyText: 'Air Jordan 4 Military Black DH6927-111 £149.00 Size EU 43',
  });
  assert.equal(endUk.source, 'end_clothing_uk');
  assert.equal(endUk.currency, 'GBP');
  assert.equal(endUk.price, 149);

  // 5. Footpatrol UK (GBP) + pełny E2E roundtrip URL -> parseQueryParams -> evaluateQuickFlip
  const fpSnap = bm.extractFromPageSnapshot({
    url: 'https://www.footpatrol.com/product/adidas-samba-og/b75806/',
    bodyText: 'adidas Originals Samba OG Cloud White B75806 £55.00 Size: 42 2/3',
  });
  assert.equal(fpSnap.source, 'footpatrol_uk');
  assert.equal(fpSnap.currency, 'GBP');
  assert.equal(fpSnap.sku, 'B75806');
  assert.equal(fpSnap.size, '42 2/3');

  const fullUrl = bm.buildEvaluatorUrl('https://bezsnu1.github.io/perelki/quick_flip.html', bstnSnap);
  const parsedBack = bm.parseQueryParams(new URL(fullUrl).search);
  const evalOut = qf.evaluateQuickFlip(parsedBack);
  assert.equal(evalOut.decision, 'KUP');
  assert.equal(evalOut.benchmark.sku, 'U9060MAC');
});

test('Bookmarklet: gwarancje bezpieczeństwa (zero eval/cookies/localStorage/fetch, blokada javascript: URL, poprawna składnia)', () => {
  // Odrzuca złośliwe schematy URL
  assert.throws(() => bm.buildBookmarkletUri('javascript:alert(1)'));
  assert.throws(() => bm.buildBookmarkletUri('data:text/html,<script>alert(1)</script>'));

  const uri = bm.buildBookmarkletUri('https://bezsnu1.github.io/perelki/quick_flip.html');
  assert.ok(uri.startsWith('javascript:'));
  // Brak surowego znaku # poza kodowaniem %23 (chroni przed obcięciem w pasku zakładek)
  assert.equal(uri.includes('#'), false);

  const decoded = decodeURIComponent(uri.slice('javascript:'.length));
  // Poprawna składnia JS
  assert.doesNotThrow(() => new Function(decoded));
  // Zero niebezpiecznych API
  assert.equal(/(?:eval\s*\(|document\.cookie|localStorage|sessionStorage|fetch\s*\(|XMLHttpRequest|innerHTML)/.test(decoded), false);
  // Otwieranie okna z noopener,noreferrer
  assert.ok(decoded.includes("'noopener,noreferrer'"));
});

// ============================================================================
// 3. WERYFIKACJA PRZEGLĄDARKOWA (VM SANDBOX) SAMOWYSTARCZALNEGO scanner/quick_flip.html
// ============================================================================

test('QuickFlip HTML: wbudowane silniki UMD i Top 50 działają 1:1 w środowisku przeglądarkowym bez Node require()', () => {
  const htmlPath = path.join(__dirname, '..', 'scanner', 'quick_flip.html');
  assert.equal(fs.existsSync(htmlPath), true, 'scanner/quick_flip.html must exist');
  const html = fs.readFileSync(htmlPath, 'utf8');
  assert.ok(html.includes('Content-Security-Policy'));
  assert.ok(html.includes('id="bookmarkletLink"'));

  const m = html.match(/<script>([\s\S]*?)<\/script>/i);
  assert.ok(m, 'Inline script tag missing in scanner/quick_flip.html');

  // Wytnij część przed inicjalizacją DOM `;(function() { const QF = ...` i uruchom same wbudowane silniki UMD + EMBEDDED_BENCHMARKS w czystym kontekście przeglądarkowym (bez require/module!)
  const splitIdx = m[1].indexOf(';(function() {\n  const QF = globalThis.PerelkiQuickFlip;');
  assert.ok(splitIdx > 0, 'Expected UI bootstrap IIFE marker');
  const enginesCode = m[1].slice(0, splitIdx);

  const sandbox = { URL, URLSearchParams, console, Date, Math, Number, String, Array, Object, Set, Map, RegExp, JSON, Error, encodeURI, encodeURIComponent, decodeURIComponent };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(enginesCode, sandbox);

  assert.ok(sandbox.PerelkiPlatformFees);
  assert.ok(sandbox.PerelkiImportCalc);
  assert.ok(sandbox.PerelkiAntiFake);
  assert.ok(sandbox.PerelkiQuickFlip);
  assert.ok(sandbox.PerelkiBookmarklet);
  assert.equal(sandbox.EMBEDDED_BENCHMARKS.count, 150);

  // Porównaj wynik w przeglądarce vs wynik w Node.js -> musi być 100% identyczny!
  const sample = { price: 115, currency: 'EUR', sku: 'U9060MAC', size: '43', source: 'bstn_eu', title: 'New Balance 9060 Sea Salt' };
  const browserRes = sandbox.PerelkiQuickFlip.evaluateQuickFlip(sample, { benchmarks: sandbox.EMBEDDED_BENCHMARKS });
  const nodeRes = qf.evaluateQuickFlip(sample);
  assert.equal(browserRes.decision, nodeRes.decision);
  assert.equal(browserRes.bestPlatform.netProfitPln, nodeRes.bestPlatform.netProfitPln);
  assert.equal(browserRes.importCost.effectiveLandedCostPln, nodeRes.importCost.effectiveLandedCostPln);

  // Nowy model z Top 150 (Kobe 6 Protro Reverse Grinch) działa 1:1 offline w quick_flip.html
  const kobeSample = { price: 849, currency: 'PLN', sku: 'FV4921-600', size: '44', source: 'nike_pl', title: 'Nike Kobe 6 Protro Reverse Grinch' };
  const kobeBrowser = sandbox.PerelkiQuickFlip.evaluateQuickFlip(kobeSample, { benchmarks: sandbox.EMBEDDED_BENCHMARKS });
  assert.equal(kobeBrowser.decision, 'KUP');
  assert.ok(kobeBrowser.benchmark && kobeBrowser.benchmark.sku === 'FV4921-600');
});

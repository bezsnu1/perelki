'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const fees = require('../scripts/platform_fees.js');
const antifake = require('../scripts/antifake_detector.js');
const benchmarks = fees.loadBenchmarks(path.join(__dirname, '..', 'data', 'resell_benchmarks.json'));

// ============================================================================
// 1. ANTI-FAKE DETECTOR — REPLIKI, ANOMALIE CENOWE, SKU, OPISY, ZDJĘCIA vs PEREŁKI
// ============================================================================

test('AntiFake: jawne słowa kluczowe replik (1:1, UA, PK batch, LJR, replika, zamiennik, PandaBuy) zawsze blokują ofertę', () => {
  const replicaSamples = [
    { title: 'Nike Dunk Low Panda 1:1 EU 43 nowe', price_pln: 290, expectedCode: 'REPLICA_1_TO_1' },
    { title: 'Air Jordan 4 Military Black UA nowe z pudełkiem', price_pln: 550, expectedCode: 'REPLICA_UA_TAG' },
    { title: 'Jordan 4 Bred Reimagined PK batch EU 44', price_pln: 480, expectedCode: 'REPLICA_FACTORY_BATCH' },
    { title: 'Air Jordan 1 Chicago Lost & Found LJR EU 42.5', price_pln: 600, expectedCode: 'REPLICA_FACTORY_BATCH' },
    { title: 'adidas Samba OG replika wysokiej jakości EU 42', price_pln: 180, expectedCode: 'REPLICA_EXPLICIT_TERM' },
    { title: 'Nike Air Force 1 Triple White zamiennik nowe', price_pln: 190, expectedCode: 'REPLICA_EXPLICIT_TERM' },
    { title: 'New Balance 9060 Sea Salt z PandaBuy EU 43', price_pln: 320, expectedCode: 'REPLICA_AGENT_MARKETPLACE' },
  ];

  for (const sample of replicaSamples) {
    const res = antifake.analyzeListing({
      title: sample.title,
      price_pln: sample.price_pln,
      platform: 'vinted',
      photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
      seller: { reviews_count: 50, rating: 4.9 },
    });
    assert.equal(res.verdict, 'LIKELY_FAKE', `Expected LIKELY_FAKE for: ${sample.title}, got ${res.verdict} (${res.risk_score})`);
    assert.equal(res.is_blocked, true, `Expected blocked for: ${sample.title}`);
    assert.ok(res.risk_score >= 75, `Expected risk_score >= 75 for ${sample.title}, got ${res.risk_score}`);
    assert.ok(
      res.flags.some((f) => f.code === sample.expectedCode),
      `Expected flag ${sample.expectedCode} for "${sample.title}", got: ${res.flags.map((f) => f.code).join(', ')}`
    );
    // Korekta zaufania NIE może zmniejszyć ryzyka przy krytycznej fladze repliki!
    assert.equal(res.factors.trust_credit, 0);
  }
});

test('AntiFake: brak fałszywego alarmu dla "UA" w Under Armour oraz kontekście Ukrainy', () => {
  const uaSport = antifake.analyzeListing({
    title: 'Under Armour UA Charged Pursuit EU 43 nowe',
    description: 'Kupione w sklepie sportowym, oryginalne z paragonem',
    price_pln: 180,
    market_median_pln: 280,
    platform: 'vinted',
    photos: { count: 6, has_size_tag: true, has_box_label: true, has_receipt: true },
    seller: { reviews_count: 25, rating: 4.9 },
  });
  assert.equal(uaSport.flags.some((f) => f.code === 'REPLICA_UA_TAG'), false);
  assert.equal(uaSport.verdict, 'SAFE');
  assert.equal(uaSport.is_blocked, false);
});

test('AntiFake: klasyczne polskie wymówki ("bez pudełka i paragonu", "prezent bez dowodu zakupu") + brak zdjęć blokują ofertę', () => {
  const res = antifake.analyzeListing({
    title: 'Nike Dunk Low Panda EU 43 nowe',
    description: 'Nietrafiony prezent bez dowodu zakupu, sprzedaję bez pudełka i paragonu, nie gwarantuję oryginalności.',
    price_pln: 230,
    size: '43',
    platform: 'vinted',
    photos: { count: 2, has_size_tag: false, has_box_label: false },
    seller: { reviews_count: 1, account_age_days: 5 },
  });
  const codes = new Set(res.flags.map((f) => f.code));
  assert.ok(codes.has('NO_BOX_AND_NO_RECEIPT'));
  assert.ok(codes.has('GIFT_NO_PROOF'));
  assert.ok(codes.has('ORIGINALITY_DISCLAIMER'));
  assert.ok(codes.has('MISSING_SIZE_TAG_PHOTO'));
  assert.equal(res.is_blocked, true);
  assert.equal(res.verdict, 'LIKELY_FAKE');
});

test('AntiFake: anomalie cenowe poniżej 35% mediany rynkowej dla modeli hyped na OLX/Vinted vs legalna wyprzedaż w sklepie', () => {
  // 1. Jordan 4 Military Black na OLX za 420 zł (mediana HOT = 1480 zł -> 28.4%!)
  const aj4Olx = antifake.analyzeListing({
    title: 'Air Jordan 4 Retro Military Black EU 43 nowe',
    description: 'Nowe nieużywane',
    price_pln: 420,
    size: '43',
    platform: 'olx',
    photos: { count: 3, has_size_tag: false, has_box_label: false },
  });
  assert.equal(aj4Olx.benchmark_match.id, 'jordan-4-retro-military-black');
  assert.equal(aj4Olx.price_analysis.market_median_pln, 1480);
  assert.ok(aj4Olx.price_analysis.price_to_market_ratio < 0.35);
  assert.ok(aj4Olx.flags.some((f) => f.code === 'PRICE_BELOW_35PCT_HYPED'));
  assert.equal(aj4Olx.is_blocked, true);

  // 2. Nike Dunk Low Panda za 95 zł na Vinted (22.6% z 420 zł -> ekstremalna anomalia <25%)
  const dunkExtreme = antifake.analyzeListing({
    title: 'Nike Dunk Low Retro Panda EU 42',
    price_pln: 95,
    size: '42',
    platform: 'vinted',
  });
  assert.ok(dunkExtreme.flags.some((f) => f.code === 'PRICE_EXTREME_ANOMALY'));
  assert.equal(dunkExtreme.is_blocked, true);

  // 3. Legalna wyprzedaż w autoryzowanym sklepie (sklep.sizeer.com / sportspar.de) — NIE może zostać zablokowana!
  const legitOutlet = antifake.analyzeListing({
    title: 'Nike Dunk Low Retro Panda DD1391-100 EU 43',
    price_pln: 169,
    size: '43',
    url: 'https://sklep.sizeer.com/nike-dunk-low-retro-dd1391-100',
  });
  assert.equal(legitOutlet.is_authorized_retail, true);
  assert.equal(legitOutlet.factors.price_anomaly, 0);
  assert.equal(legitOutlet.verdict, 'SAFE');
  assert.equal(legitOutlet.is_blocked, false);

  // 4. Uczciwie wyceniona używana para (USED) Dunk Panda za 180 zł (~69% skorygowanej mediany 260.4 zł) — brak anomalii cenowej!
  const legitUsed = antifake.analyzeListing({
    title: 'Nike Dunk Low Retro Panda DD1391-100 EU 43',
    description: 'Używane 5 razy, kupione na Zalando, mam paragon i pudełko',
    price_pln: 180,
    size: '43',
    condition: 'USED',
    platform: 'vinted',
    photos: { count: 7, has_size_tag: true, has_box_label: true, has_receipt: true },
    seller: { reviews_count: 30, rating: 4.9 },
  });
  assert.equal(legitUsed.factors.price_anomaly, 0);
  assert.equal(legitUsed.verdict, 'SAFE');
});

test('AntiFake: wykrywanie niespójności SKU (zły format, inny model, inna kolorystyka, GS SKU na dorosłym rozmiarze EU 43)', () => {
  // 1. SKU od Dunk Low Panda (DD1391-100) wpisany w ogłoszeniu Jordan 4 Military Black
  const wrongModelSku = antifake.analyzeListing({
    title: 'Air Jordan 4 Retro Military Black EU 43 nowe',
    sku: 'DD1391-100',
    price_pln: 950,
    size: '43',
    platform: 'vinted',
  });
  assert.ok(wrongModelSku.flags.some((f) => f.code === 'SKU_MODEL_MISMATCH'));
  assert.equal(wrongModelSku.is_blocked, true);

  // 2. SKU od zwykłego Dunk Low (DD1391-100) wpisany w ogłoszeniu Nike SB Dunk Low
  const sbMismatch = antifake.analyzeListing({
    title: 'Nike SB Dunk Low Pro Black White Gum EU 43',
    sku: 'DD1391-100',
    price_pln: 380,
    size: '43',
    platform: 'vinted',
  });
  assert.ok(sbMismatch.flags.some((f) => f.code === 'SKU_MODEL_MISMATCH'));
  assert.equal(sbMismatch.is_blocked, true);

  // 3. SKU od Dunk Panda (White/Black) w ogłoszeniu "Dunk Low Grey Fog" lub "AF1 Triple Black" z CW2288-111 (Triple White)
  const wrongColorway1 = antifake.analyzeListing({
    title: 'Nike Dunk Low Retro Grey Fog EU 43',
    sku: 'DD1391-100',
    price_pln: 320,
    size: '43',
    platform: 'olx',
  });
  assert.ok(wrongColorway1.flags.some((f) => f.code === 'SKU_COLORWAY_MISMATCH'));

  const wrongColorway2 = antifake.analyzeListing({
    title: 'Nike Air Force 1 Triple Black czarne EU 44',
    sku: 'CW2288-111',
    price_pln: 300,
    size: '44',
    platform: 'vinted',
  });
  assert.ok(wrongColorway2.flags.some((f) => f.code === 'SKU_COLORWAY_MISMATCH'));

  // 4. Konflikt ikonicznej nazwy kolorystyki (Jordan 4 Black Cat z SKU DH6927-111 należącym do Military Black!)
  const wrongColorway3 = antifake.analyzeListing({
    title: 'Air Jordan 4 Black Cat EU 43',
    sku: 'DH6927-111',
    price_pln: 900,
    size: '43',
    platform: 'allegro_lokalnie',
  });
  assert.ok(wrongColorway3.flags.some((f) => f.code === 'SKU_COLORWAY_MISMATCH'));

  // 5. Niepoprawny format SKU względem marki
  const invalidFmt = antifake.analyzeListing({
    title: 'Nike Air Force 1 White EU 42',
    sku: 'INVALID-99',
    price_pln: 300,
    size: '42',
    platform: 'vinted',
  });
  assert.ok(invalidFmt.flags.some((f) => f.code === 'SKU_FORMAT_INVALID'));

  // 6. Młodzieżowy SKU GS (CW1590-100) na dorosłym rozmiarze EU 43 (klasyczna podróbka!) vs legalny EU 38.5
  const gsAdultFake = antifake.analyzeListing({
    title: 'Nike Dunk Low Panda CW1590-100 EU 43',
    price_pln: 260,
    size: '43',
    platform: 'vinted',
  });
  assert.ok(gsAdultFake.flags.some((f) => f.code === 'GS_SKU_ADULT_SIZE_MISMATCH'));
  assert.equal(gsAdultFake.is_blocked, true);

  const gsYouthOk = antifake.analyzeListing({
    title: 'Nike Dunk Low GS Panda CW1590-100 EU 38.5',
    description: 'Kupione na Nike.com, mam fakturę i pudełko',
    price_pln: 250,
    size: '38.5',
    platform: 'vinted',
    photos: { count: 6, has_size_tag: true, has_box_label: true, has_receipt: true },
    seller: { reviews_count: 35, rating: 4.9 },
  });
  assert.equal(gsYouthOk.flags.some((f) => f.code === 'GS_SKU_ADULT_SIZE_MISMATCH'), false);
  assert.equal(gsYouthOk.verdict, 'SAFE');
});

test('AntiFake: wykrywanie scamu poza platformą (BLIK/WhatsApp), dropshippingu 14-21 dni, "wszystkie rozmiary" i braku zdjęć detali', () => {
  // 1. Scam BLIK poza Vinted + WhatsApp
  const scam = antifake.analyzeListing({
    title: 'adidas Campus 00s Core Black EU 42 nowe',
    description: 'Płatność BLIK poza Vinted lub przelew na konto, kontakt na WhatsApp.',
    price_pln: 240,
    size: '42',
    platform: 'vinted',
    seller: { reviews_count: 0, account_age_days: 2 },
    photos: { count: 2, stock_photos_only: true, has_size_tag: false, has_box_label: false },
  });
  const scamCodes = new Set(scam.flags.map((f) => f.code));
  assert.ok(scamCodes.has('OFF_PLATFORM_PAYMENT'));
  assert.ok(scamCodes.has('STOCK_PHOTOS_ONLY'));
  assert.ok(scamCodes.has('ZERO_REVIEW_SELLER'));
  assert.ok(scamCodes.has('FRESH_SELLER_ACCOUNT'));
  assert.equal(scam.verdict, 'LIKELY_FAKE');
  assert.equal(scam.is_blocked, true);
  assert.ok(scam.recommended_checks.length >= 3);

  // 2. Dropshipping z Chin na Allegro Lokalnie (wszystkie rozmiary 36-46, czas realizacji 14-21 dni)
  const dropship = antifake.analyzeListing({
    title: 'New Balance 9060 Sea Salt nowe',
    description: 'Dostępne rozmiary 36-46, czas realizacji 14-21 dni, wysyłka z magazynu zagranicznego, zdjęcia poglądowe.',
    price_pln: 380,
    platform: 'allegro_lokalnie',
    seller: { reviews_count: 2, is_pro: false, multi_size_stock: true },
    photos: { count: 1, has_size_tag: false, has_box_label: false, has_insole_stitching: false, has_receipt: false },
  });
  const dsCodes = new Set(dropship.flags.map((f) => f.code));
  assert.ok(dsCodes.has('DROPSHIP_OR_BULK_FAKE_FARM'));
  assert.ok(dsCodes.has('PRIVATE_ACCOUNT_MULTI_SIZE_STOCK'));
  assert.ok(dsCodes.has('STOCK_PHOTO_TEXT_CLUE'));
  assert.ok(dsCodes.has('TOO_FEW_PHOTOS'));
  assert.ok(dsCodes.has('MISSING_SIZE_TAG_PHOTO'));
  assert.ok(dsCodes.has('MISSING_BOX_LABEL_PHOTO'));
  assert.ok(dsCodes.has('MISSING_INSOLE_STITCHING_PHOTO'));
  assert.equal(dropship.is_blocked, true);
});

test('AntiFake: prawdziwe perełki na Vinted, OLX i Allegro Lokalnie otrzymują werdykt SAFE (zero fałszywych blokad)', () => {
  const legitDeals = [
    {
      title: 'Nike Dunk Low Retro Panda DD1391-100 EU 43 nowe DS',
      description: 'Kupione na Nike SNKRS, dołączam fakturę PDF, oryginalne pudełko i metki.',
      price_pln: 280,
      size: '43',
      platform: 'vinted',
      seller: { reviews_count: 48, rating: 4.95, account_age_days: 420 },
      photos: { count: 9, has_size_tag: true, has_box_label: true, has_insole_stitching: true, has_receipt: true },
    },
    {
      title: 'adidas Samba OG Cloud White Core Black B75806 EU 42.5',
      description: 'Nowe z metkami, kupione na Zalando, oryginalny box i dowód zakupu.',
      price_pln: 265,
      size: '42.5',
      platform: 'olx',
      seller: { reviews_count: 22, rating: 4.9, account_age_days: 300 },
      photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
    },
    {
      title: 'Salomon XT-6 Black Phantom L41086600 EU 44 nowe',
      description: 'DS z pudełkiem i paragonem ze sklepu PRM, szybka wysyłka InPost.',
      price_pln: 480,
      size: '44',
      platform: 'allegro_lokalnie',
      seller: { reviews_count: 65, rating: 5.0, account_age_days: 700 },
      photos: { count: 10, has_size_tag: true, has_box_label: true, has_insole_stitching: true, has_receipt: true },
    },
    {
      title: 'Asics Gel-Kayano 14 Cream Black Metallic Plum 1201A019-108 EU 43.5',
      description: 'Nowe, oryginalne, faktura z eobuwie, pełen komplet.',
      price_pln: 520,
      size: '43.5',
      platform: 'vinted',
      seller: { reviews_count: 31, rating: 4.85, account_age_days: 500 },
      photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
    },
  ];

  const batch = antifake.batchAnalyze(legitDeals);
  assert.equal(batch.total, 4);
  assert.equal(batch.safe_count, 4);
  assert.equal(batch.blocked_count, 0);
  for (const r of batch.results) {
    assert.equal(r.analysis.verdict, 'SAFE', `Expected SAFE for ${r.listing.title}, got ${r.analysis.verdict} (${r.analysis.risk_score})`);
    assert.equal(r.analysis.is_blocked, false);
    assert.ok(r.analysis.risk_score <= 10, `Expected low risk_score <= 10, got ${r.analysis.risk_score}`);
    assert.ok(r.analysis.positive_signals.length >= 3);
  }
});

// ============================================================================
// 2. KALKULATOR PROWIZJI, PODATKÓW I OPŁAT DLA 6 PLATFORM RESELLU PL/EU
// ============================================================================

test('PlatformFees: dokładna arytmetyka opłat dla wszystkich 6 platform (w tym cap 50 zł Allegro, min 22 zł i poziomy StockX, rating GOAT)', () => {
  // 1. Vinted PL: 0% prowizji, 6% negocjacji, 8 zł pakowanie, zwrot PL 2.5% od 250 = 6.25 zł, ryczałt 3% od (500 - 30) = 14.10 zł
  const v = fees.calculatePlatformNet('vinted', {
    buyPricePln: 250,
    salePricePln: 500,
    category: 'footwear',
    taxMode: 'ryczalt_3',
    returnRiskOrigin: 'pl',
  });
  assert.equal(v.commission_pln, 0);
  assert.equal(v.negotiation_buffer_pln, 30);
  assert.equal(v.packaging_pln, 8);
  assert.equal(v.return_risk_pln, 6.25);
  assert.equal(v.tax_pln, 14.1);
  assert.equal(v.net_profit_pln, 191.65);

  // 2. OLX: 0% prowizji, 8% negocjacji + opcjonalne wyróżnienie 15 zł
  const olx = fees.calculatePlatformNet('olx', {
    buyPricePln: 250,
    salePricePln: 500,
    listingPromoPln: 15,
    taxMode: 'none',
    returnRiskOrigin: 'none',
  });
  assert.equal(olx.commission_pln, 0);
  assert.equal(olx.negotiation_buffer_pln, 40);
  assert.equal(olx.listing_promo_pln, 15);
  assert.equal(olx.net_profit_pln, 500 - 250 - 40 - 15 - 8); // 187

  // 3. Allegro Lokalnie: 7.9% poniżej capu (400 -> 31.60 zł) ORAZ cap 50 zł powyżej (1000 -> 50.00 zł) + 3.99 zł Smart
  const algLow = fees.calculatePlatformNet('allegro_lokalnie', { buyPricePln: 200, salePricePln: 400, taxMode: 'none', returnRiskOrigin: 'none' });
  assert.equal(algLow.commission_pln, 31.6);
  assert.equal(algLow.fixed_fee_pln, 3.99);
  const algCap = fees.calculatePlatformNet('allegro_lokalnie', { buyPricePln: 500, salePricePln: 1000, taxMode: 'none', returnRiskOrigin: 'none' });
  assert.equal(algCap.commission_pln, 50);

  // 4. StockX EU: min 22 zł prowizji przy małej sprzedaży (200 * 9% = 18 -> min 22 zł) + L1 vs L5 oszczędność
  const stxMin = fees.calculatePlatformNet('stockx', { buyPricePln: 100, salePricePln: 200, stockxLevel: 1, taxMode: 'none', returnRiskOrigin: 'none' });
  assert.equal(stxMin.commission_pln, 22);
  assert.equal(stxMin.processing_fee_pln, 6);
  assert.equal(stxMin.outbound_shipping_pln, 35);

  const stxL1 = fees.calculatePlatformNet('stockx', { buyPricePln: 600, salePricePln: 1200, stockxLevel: 1, taxMode: 'ryczalt_3' });
  const stxL5 = fees.calculatePlatformNet('stockx', { buyPricePln: 600, salePricePln: 1200, stockxLevel: 5, taxMode: 'ryczalt_3' });
  assert.equal(stxL1.commission_pln, 108); // 9%
  assert.equal(stxL5.commission_pln, 84); // 7%
  assert.equal(stxL1.outbound_shipping_pln, 35);
  assert.equal(stxL5.outbound_shipping_pln, 22);
  assert.ok(stxL5.net_profit_pln > stxL1.net_profit_pln + 35);

  // 5. GOAT / Alias EU: progi ratingu (95 -> 9.5%, 80 -> 15%, 60 -> 20%, 40 -> 25%) + 24 zł fixed + 2.9% cash-out
  assert.equal(fees.goatCommissionPct(95), 0.095);
  assert.equal(fees.goatCommissionPct(80), 0.15);
  assert.equal(fees.goatCommissionPct(60), 0.20);
  assert.equal(fees.goatCommissionPct(40), 0.25);

  const goatHigh = fees.calculatePlatformNet('goat', { buyPricePln: 500, salePricePln: 1000, goatSellerRating: 95, taxMode: 'none', returnRiskOrigin: 'none' });
  const goatLow = fees.calculatePlatformNet('goat', { buyPricePln: 500, salePricePln: 1000, goatSellerRating: 65, taxMode: 'none', returnRiskOrigin: 'none' });
  assert.equal(goatHigh.commission_pln, 95);
  assert.equal(goatHigh.fixed_fee_pln, 24);
  assert.equal(goatHigh.outbound_shipping_pln, 35);
  assert.ok(goatHigh.payout_cashout_pln > 20);
  assert.ok(goatHigh.net_profit_pln > goatLow.net_profit_pln + 95);

  // 6. Klekt / Restocks EU: 10% prowizji + 2.5% processing + 42 zł wysyłka EU + 1.5% FX
  const klekt = fees.calculatePlatformNet('klekt_restocks', { buyPricePln: 500, salePricePln: 1000, taxMode: 'none', returnRiskOrigin: 'none' });
  assert.equal(klekt.commission_pln, 100);
  assert.equal(klekt.processing_fee_pln, 25);
  assert.equal(klekt.outbound_shipping_pln, 42);
  assert.ok(klekt.payout_fx_spread_pln > 10);
});

test('PlatformFees: wszystkie 6 trybów podatkowych PL (none, private_6m, ryczalt_3, ndg_pit12, jdg_skala, jdg_liniowy)', () => {
  const base = { buyPricePln: 300, salePricePln: 600, returnRiskOrigin: 'pl' };
  const tNone = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'none' });
  const tPriv = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'private_6m' });
  const tRycz = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'ryczalt_3' });
  const tNdg = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'ndg_pit12' });
  const tSkala = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'jdg_skala' });
  const tLin = fees.calculatePlatformNet('vinted', { ...base, taxMode: 'jdg_liniowy' });

  assert.equal(tNone.tax_pln, 0);
  assert.equal(tPriv.tax_pln, 0);
  assert.equal(tNone.net_profit_pln, tPriv.net_profit_pln);
  assert.ok(tRycz.tax_pln > 0);
  assert.ok(tNdg.tax_pln > tRycz.tax_pln);
  assert.ok(tSkala.tax_pln > tNdg.tax_pln);
  assert.ok(tLin.tax_pln > tSkala.tax_pln);

  // Przy stracie podatek dochodowy (NDG / JDG skala / liniowy) wynosi 0 zł, a ryczałt 3% dalej nalicza się od przychodu!
  const lossNdg = fees.calculatePlatformNet('vinted', { buyPricePln: 600, salePricePln: 400, taxMode: 'ndg_pit12' });
  const lossRycz = fees.calculatePlatformNet('vinted', { buyPricePln: 600, salePricePln: 400, taxMode: 'ryczalt_3' });
  assert.equal(lossNdg.tax_pln, 0);
  assert.ok(lossRycz.tax_pln > 0);
});

test('PlatformFees: automatyczny wybór najbardziej zyskownej platformy dla cen jednolitych, arbitrażu EU (StockX/GOAT/Klekt) oraz stanu NO_BOX/odzieży', () => {
  // 1. Jednolita cena 520 zł -> Vinted PL wygrywa z powodu 0% prowizji i braku kosztów wysyłki EU/FX
  const uniform = fees.compareAllPlatforms({ buyPricePln: 240, salePricePln: 520, category: 'footwear', condition: 'DS', taxMode: 'ryczalt_3' });
  assert.equal(uniform.ranked.length, 6);
  assert.equal(uniform.ineligible.length, 0);
  assert.equal(uniform.best_platform.platform, 'vinted');
  assert.ok(uniform.savings_vs_worst_pln > 80);

  // 2. Arbitraż na Jordan 4 Military Black: na StockX EU wyższa cena (1520 zł) niż na polskim Vinted (1120 zł) -> wygrywa StockX EU!
  const stockxWins = fees.compareAllPlatforms({
    buyPricePln: 820,
    category: 'footwear',
    condition: 'DS',
    taxMode: 'ryczalt_3',
    stockxLevel: 2,
    platformPrices: {
      vinted: 1120,
      olx: 1100,
      allegro_lokalnie: 1160,
      stockx: 1520,
      goat: 1460,
      klekt_restocks: 1470,
    },
  });
  assert.equal(stockxWins.best_platform.platform, 'stockx');
  assert.ok(stockxWins.best_platform.net_profit_pln > stockxWins.by_platform.vinted.net_profit_pln + 150);

  // 3. Para NO_BOX (Jordan 4 bez pudełka): StockX i Klekt wykluczone, ale GOAT akceptuje NO_BOX i wygrywa przy wyższej cenie EU!
  const noBoxCompare = fees.compareAllPlatforms({
    buyPricePln: 650,
    category: 'footwear',
    condition: 'NO_BOX',
    salePriceIsConditionAdjusted: true,
    taxMode: 'ryczalt_3',
    platformPrices: {
      vinted: 950,
      olx: 920,
      allegro_lokalnie: 960,
      stockx: 1400,
      goat: 1320,
      klekt_restocks: 1350,
    },
  });
  assert.equal(noBoxCompare.by_platform.stockx.eligible, false);
  assert.equal(noBoxCompare.by_platform.klekt_restocks.eligible, false);
  assert.equal(noBoxCompare.by_platform.goat.eligible, true);
  assert.equal(noBoxCompare.best_platform.platform, 'goat');

  // 4. Arbitraż na Klekt / Restocks EU
  const klektWins = fees.compareAllPlatforms({
    buyPricePln: 520,
    category: 'footwear',
    condition: 'DS',
    taxMode: 'ryczalt_3',
    platformPrices: {
      vinted: 820,
      olx: 800,
      allegro_lokalnie: 850,
      stockx: 940,
      goat: 950,
      klekt_restocks: 1120,
    },
  });
  assert.equal(klektWins.best_platform.platform, 'klekt_restocks');

  // 5. Odzież (Nike Tech Fleece Hoodie): GOAT i Klekt wykluczone, StockX + PL platformy aktywne
  const apparelCompare = fees.compareAllPlatforms({
    buyPricePln: 170,
    salePricePln: 340,
    category: 'apparel',
    condition: 'DS',
    taxMode: 'ryczalt_3',
  });
  assert.equal(apparelCompare.by_platform.goat.eligible, false);
  assert.equal(apparelCompare.by_platform.klekt_restocks.eligible, false);
  assert.equal(apparelCompare.by_platform.stockx.eligible, true);
  assert.equal(apparelCompare.best_platform.platform, 'vinted');
});

test('PlatformFees: solveBuyThresholds wyznacza matematycznie ścisły Break-Even i Target Buy Price', () => {
  for (const pid of ['vinted', 'allegro_lokalnie', 'stockx', 'goat', 'klekt_restocks']) {
    const t = fees.solveBuyThresholds(pid, {
      salePricePln: 900,
      category: 'footwear',
      condition: 'DS',
      taxMode: 'ryczalt_3',
      returnRiskOrigin: 'pl',
      targetProfitPln: 80,
      targetRoiPct: 25,
    });
    assert.ok(t.target_buy_pln > 0 && t.target_buy_pln < t.break_even_buy_pln && t.break_even_buy_pln < 900, `Bad thresholds for ${pid}`);

    const atBE = fees.calculatePlatformNet(pid, { buyPricePln: t.break_even_buy_pln, salePricePln: 900, taxMode: 'ryczalt_3', returnRiskOrigin: 'pl' });
    const aboveBE = fees.calculatePlatformNet(pid, { buyPricePln: t.break_even_buy_pln + 2, salePricePln: 900, taxMode: 'ryczalt_3', returnRiskOrigin: 'pl' });
    assert.ok(atBE.net_profit_pln >= 0, `${pid} break-even must be >= 0, got ${atBE.net_profit_pln}`);
    assert.ok(aboveBE.net_profit_pln < 0, `${pid} break-even + 2 must be < 0, got ${aboveBE.net_profit_pln}`);

    const atTarget = fees.calculatePlatformNet(pid, { buyPricePln: t.target_buy_pln, salePricePln: 900, taxMode: 'ryczalt_3', returnRiskOrigin: 'pl' });
    assert.ok(atTarget.net_profit_pln >= 80, `${pid} target profit check failed: ${atTarget.net_profit_pln}`);
    assert.ok(atTarget.roi_pct >= 25, `${pid} target ROI check failed: ${atTarget.roi_pct}`);
  }
});

// ============================================================================
// 3. BAZA REFERENCYJNA TOP 50 BREAK-EVEN BUY PRICE (data/resell_benchmarks.json)
// ============================================================================

test('Benchmarks Top 150: kompletność 150 modeli, 6 marek, unikalne ID/SKU, poprawny format SKU i spójność matematyczna', () => {
  assert.ok(benchmarks, 'Nie udało się załadować data/resell_benchmarks.json');
  assert.equal(benchmarks.count, 150);
  assert.equal(benchmarks.models.length, 150);

  const expectedBrands = ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'];
  const brandCounts = {};
  const ids = new Set();
  const skus = new Set();
  const targets = benchmarks.methodology.targets;

  for (const m of benchmarks.models) {
    assert.ok(expectedBrands.includes(m.brand), `Unexpected brand: ${m.brand}`);
    brandCounts[m.brand] = (brandCounts[m.brand] || 0) + 1;

    assert.equal(ids.has(m.id), false, `Duplicate id: ${m.id}`);
    ids.add(m.id);
    assert.equal(skus.has(m.sku), false, `Duplicate sku: ${m.sku}`);
    skus.add(m.sku);

    const fmt = antifake.validateBrandSkuFormat(m.brand.toLowerCase(), m.sku);
    assert.equal(fmt.valid, true, `Invalid SKU format for ${m.brand} ${m.model}: ${m.sku}`);

    for (const tier of ['HOT', 'MID', 'BRICK']) {
      const sz = m.sizes[tier];
      assert.ok(sz, `Missing ${tier} for ${m.id}`);
      assert.ok(sz.target_buy_pln > 0, `${m.id} ${tier} target_buy_pln must be > 0`);
      assert.ok(sz.target_buy_pln < sz.break_even_buy_pln, `${m.id} ${tier} target < break_even`);
      assert.ok(sz.break_even_buy_pln < sz.market_resale_pln, `${m.id} ${tier} break_even < market_resale`);

      // Pełna weryfikacja odtwarzalności przez solveBuyThresholds!
      const recomputed = fees.solveBuyThresholds(m.best_platform_hint, {
        salePricePln: sz.market_resale_pln,
        category: m.category,
        condition: benchmarks.methodology.condition,
        taxMode: benchmarks.methodology.tax_mode,
        returnRiskOrigin: benchmarks.methodology.return_risk_origin,
        targetProfitPln: targets[tier].targetProfitPln,
        targetRoiPct: targets[tier].targetRoiPct,
      });
      assert.equal(sz.break_even_buy_pln, recomputed.break_even_buy_pln, `${m.id} ${tier} break_even mismatch`);
      assert.equal(sz.target_buy_pln, recomputed.target_buy_pln, `${m.id} ${tier} target_buy mismatch`);
    }

    assert.ok(m.sizes.HOT.market_resale_pln > m.sizes.MID.market_resale_pln);
    assert.ok(m.sizes.MID.market_resale_pln > m.sizes.BRICK.market_resale_pln);
    assert.ok(m.sizes.HOT.break_even_buy_pln > m.sizes.MID.break_even_buy_pln);
    assert.ok(m.sizes.MID.break_even_buy_pln > m.sizes.BRICK.break_even_buy_pln);
    assert.ok(m.sizes.HOT.target_buy_pln > m.sizes.MID.target_buy_pln);
    assert.ok(m.sizes.MID.target_buy_pln > m.sizes.BRICK.target_buy_pln);
    assert.ok(m.sizes.HOT.est_sell_days < m.sizes.MID.est_sell_days);
    assert.ok(m.sizes.MID.est_sell_days < m.sizes.BRICK.est_sell_days);
  }

  for (const b of expectedBrands) {
    assert.ok((brandCounts[b] || 0) >= 4, `Expected >=4 models for ${b}, got ${brandCounts[b]}`);
  }
});

test('Benchmarks Top 50: findBenchmark (SKU, alt_sku, aliasy) oraz evaluateAgainstBenchmark (HOT/MID/BRICK)', () => {
  // Exact SKU & alt_sku
  assert.equal(fees.findBenchmark(benchmarks, { sku: 'DD1391-100' }).entry.id, 'nike-dunk-low-panda');
  assert.equal(fees.findBenchmark(benchmarks, { sku: 'DD1503-101' }).match_type, 'alt_sku');

  // Aliasy i rozróżnianie XT-6 vs XT-4, AJ1 High vs Mid vs Low, SB Dunk vs Dunk
  assert.equal(fees.findBenchmark(benchmarks, { title: 'AJ4 Military Black' }).entry.id, 'jordan-4-retro-military-black');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'AF1 Triple White' }).entry.id, 'nike-af1-07-triple-white');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'NB 9060 Sea Salt' }).entry.id, 'nb-9060-sea-salt');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Salomon XT-6 Black Phantom' }).entry.id, 'salomon-xt-6-triple-black');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Salomon XT-4 OG White Lunar Rock' }).entry.id, 'salomon-xt-4-og-white');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Nike SB Dunk Low Black White Gum' }).entry.id, 'nike-sb-dunk-low-black-gum');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Air Jordan 1 Mid Panda' }).entry.id, 'jordan-1-mid-panda-wmns');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Air Jordan 1 High UNC Toe' }).entry.id, 'jordan-1-high-og-unc-toe');
  assert.equal(fees.findBenchmark(benchmarks, { title: 'Air Jordan 1 Low OG Mocha' }).entry.id, 'jordan-1-low-og-mocha');

  // Ekstrakcja SKU z tekstu dla wszystkich 6 marek
  assert.equal(antifake.extractSkuFromText('Nike Dunk Low DD1391-100 EU 43'), 'DD1391-100');
  assert.equal(antifake.extractSkuFromText('Jordan 4 DH6927-111 nowe'), 'DH6927-111');
  assert.equal(antifake.extractSkuFromText('adidas Samba OG B75806'), 'B75806');
  assert.equal(antifake.extractSkuFromText('New Balance 9060 U9060MAC'), 'U9060MAC');
  assert.equal(antifake.extractSkuFromText('Asics Gel-Kayano 14 1201A019-108'), '1201A019-108');
  assert.equal(antifake.extractSkuFromText('Salomon XT-6 L41086600'), 'L41086600');

  // evaluateAgainstBenchmark dla Jordan 4 Military Black (HOT target=947, BE=1183; BRICK target=606)
  const aj4 = fees.findBenchmark(benchmarks, { sku: 'DH6927-111' }).entry;
  const strongBuy = fees.evaluateAgainstBenchmark(aj4, 880, 'HOT');
  assert.equal(strongBuy.action, 'STRONG_BUY');
  assert.ok(strongBuy.margin_below_target_pln > 0);

  const thin = fees.evaluateAgainstBenchmark(aj4, 1080, 'HOT');
  assert.equal(thin.action, 'NEGOTIATE_OR_THIN');

  const skip = fees.evaluateAgainstBenchmark(aj4, 1250, 'HOT');
  assert.equal(skip.action, 'SKIP');

  const cautiousBrick = fees.evaluateAgainstBenchmark(aj4, 580, 'BRICK');
  assert.equal(cautiousBrick.action, 'CAUTIOUS_BRICK_BUY');
});

test('AntiFake: strefa pośrednia CAUTION (25-49 pkt) dla ogłoszenia z brakującymi zdjęciami i brakiem SKU, ale bez twardych flag podróbki', () => {
  const res = antifake.analyzeListing({
    title: 'Nike Dunk Low Grey Fog EU 43 nowe',
    description: 'Nowe buty, nietrafiony prezent, pudełko lekko zagięte.',
    price_pln: 260,
    size: '43',
    platform: 'vinted',
    photos: { count: 4, has_size_tag: false, has_box_label: true },
    seller: { reviews_count: 8, rating: 4.8 },
  });
  assert.equal(res.verdict, 'CAUTION', `Expected CAUTION (25-49), got ${res.verdict} (${res.risk_score})`);
  assert.equal(res.is_blocked, false);
  assert.ok(res.risk_score >= 25 && res.risk_score < 50);
  assert.ok(res.recommended_checks.length >= 2);
});

// ============================================================================
// 4. TEST INTEGRACYJNY END-TO-END (ANTI-FAKE + BENCHMARKS + 6 PLATFORM)
// ============================================================================

test('E2E Pipeline: odrzuca pozornie mega-zyskownego fejka i rekomenduje prawdziwą perełkę z najlepszą platformą sprzedaży', () => {
  // Pozornie genialna "okazja" na Vinted: Jordan 4 Military Black za 390 zł (wygląda na +800 zł zysku, ale to fejk!)
  const fakeTrap = {
    title: 'Air Jordan 4 Military Black EU 43 nowe',
    description: 'Prezent bez dowodu zakupu, bez pudełka i paragonu, jakość 1:1',
    price_pln: 390,
    size: '43',
    platform: 'vinted',
    photos: { count: 2, has_size_tag: false, has_box_label: false },
    seller: { reviews_count: 0, account_age_days: 4 },
  };
  const fakeCheck = antifake.analyzeListing(fakeTrap);
  assert.equal(fakeCheck.is_blocked, true);
  assert.equal(fakeCheck.verdict, 'LIKELY_FAKE');

  // Prawdziwa perełka z Vinted: Nike Dunk Low Grey Fog DD1391-103 EU 43 za 290 zł (target HOT = 322 zł)
  const realSteal = {
    title: 'Nike Dunk Low Retro Grey Fog DD1391-103 EU 43 nowe DS',
    description: 'Kupione na Nike.com, faktura i oryginalne pudełko w komplecie.',
    price_pln: 290,
    size: '43',
    platform: 'vinted',
    photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
    seller: { reviews_count: 34, rating: 4.9, account_age_days: 600 },
  };
  const stealCheck = antifake.analyzeListing(realSteal);
  assert.equal(stealCheck.is_blocked, false);
  assert.equal(stealCheck.verdict, 'SAFE');

  const bench = fees.findBenchmark(benchmarks, { sku: stealCheck.extracted_sku }).entry;
  const evalRes = fees.evaluateAgainstBenchmark(bench, realSteal.price_pln, stealCheck.size_tier);
  assert.equal(evalRes.action, 'STRONG_BUY');
  assert.equal(evalRes.best_platform.platform, 'vinted');
  assert.ok(evalRes.best_platform.net_profit_pln >= 90);
  assert.ok(evalRes.best_platform.roi_pct >= 30);
});

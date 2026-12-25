'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const tracker = require('../scripts/price_diff_tracker.js');
const sniper = require('../scripts/sniper_alerts.js');

const benchmarks = tracker.loadBenchmarks(path.join(__dirname, '..', 'data', 'resell_benchmarks.json'));
const HOUR_MS = 3600 * 1000;
const BASE_TS = Date.parse('2026-12-25T12:00:00Z');

// ============================================================================
// 1. NAGŁE BŁĘDY CENOWE & GWAŁTOWNE SPADKI CENY ≥ 25% W 24H
// ============================================================================

test('PriceDiff: wykrywa nagły błąd cenowy (-55% w 2h) jako P0_CRITICAL PRICE_ERROR', () => {
  const scan1 = [{
    sku: 'L41086600',
    brand: 'Salomon',
    model: 'XT-6',
    title: 'Salomon XT-6 Black Phantom L41086600',
    source: 'intersport_pl',
    sourceName: 'Intersport PL',
    url: 'https://www.intersport.pl/salomon-xt-6-l41086600',
    pricePLN: 720,
    originalPricePLN: 799,
    shippingPLN: 0,
    totalCostPLN: 720,
    sizesEU: ['42', '43', '44'],
  }];

  const r1 = tracker.diffSnapshots(scan1, null, { nowMs: BASE_TS, benchmarks });

  // Po 2 godzinach cena spada gwałtownie o 55% (720 -> 324 zł)
  const scan2 = [{
    ...scan1[0],
    pricePLN: 324,
    totalCostPLN: 324,
  }];

  const r2 = tracker.diffSnapshots(scan2, r1.nextState, { nowMs: BASE_TS + 2 * HOUR_MS, benchmarks });
  const errEvt = r2.events.find((e) => e.eventType === 'PRICE_ERROR');
  assert.ok(errEvt, 'Expected PRICE_ERROR event');
  assert.equal(errEvt.priority, 'P0_CRITICAL');
  assert.equal(errEvt.sniperTag, '🚨 PRICE_ERROR');
  assert.equal(errEvt.dropPct24h, 55);
  assert.equal(errEvt.dropPln24h, 396);
  assert.equal(errEvt.previousPricePLN, 720);
  assert.equal(errEvt.currentPricePLN, 324);
  assert.equal(r2.summary.priceErrors, 1);
  assert.equal(r2.sniperQueue[0].sniperPriority, 'P0_CRITICAL');
  assert.equal(r2.sniperQueue[0].sniperTag, '🚨 PRICE_ERROR');
});

test('PriceDiff: wykrywa gwałtowny spadek ≥ 25% w 24h (SHARP_DROP_24H) i ignoruje mniejszy spadek 20% oraz spadek sprzed >24h', () => {
  const baseOffer = {
    sku: 'CN8490-100',
    brand: 'Nike',
    model: 'Air Max 90',
    title: 'Nike Air Max 90 Triple White CN8490-100',
    source: 'courir_eu',
    sourceName: 'Courir (FR/EU -> PL)',
    url: 'https://www.courir.com/en/p/cn8490-100',
    pricePLN: 500,
    originalPricePLN: 599,
    shippingPLN: 0,
    totalCostPLN: 500,
    sizesEU: ['42', '43'],
  };

  const r1 = tracker.diffSnapshots([baseOffer], null, { nowMs: BASE_TS, benchmarks });

  // 1. Spadek o 20% (500 -> 400) po 5h -> NIE powinien wyzwolić SHARP_DROP_24H
  const rSmall = tracker.diffSnapshots(
    [{ ...baseOffer, pricePLN: 400, totalCostPLN: 400 }],
    r1.nextState,
    { nowMs: BASE_TS + 5 * HOUR_MS, benchmarks }
  );
  assert.equal(rSmall.summary.sharpDrops24h, 0);
  assert.equal(rSmall.summary.priceErrors, 0);

  // 2. Kolejny spadek po 12h (400 -> 360) -> skumulowany spadek od szczytu 24h (500 -> 360 = -28%!) -> SHARP_DROP_24H!
  const rCumulative = tracker.diffSnapshots(
    [{ ...baseOffer, pricePLN: 360, totalCostPLN: 360 }],
    rSmall.nextState,
    { nowMs: BASE_TS + 12 * HOUR_MS, benchmarks }
  );
  const sharp = rCumulative.events.find((e) => e.eventType === 'SHARP_DROP_24H');
  assert.ok(sharp, 'Expected cumulative SHARP_DROP_24H against 24h peak');
  assert.equal(sharp.priority, 'P1_HIGH');
  assert.equal(sharp.sniperTag, '⚡ SHARP_DROP_24H');
  assert.equal(sharp.dropPct24h, 28);
  assert.equal(sharp.previousPricePLN, 500);

  // 3. Spadek sprzed 30 godzin (poza oknem 24h!) -> NIE powinien wyzwolić SHARP_DROP_24H!
  const rStale = tracker.diffSnapshots(
    [{ ...baseOffer, pricePLN: 320, totalCostPLN: 320 }],
    r1.nextState,
    { nowMs: BASE_TS + 30 * HOUR_MS, benchmarks }
  );
  assert.equal(rStale.summary.sharpDrops24h, 0);
  assert.equal(rStale.summary.priceErrors, 0);
});

// ============================================================================
// 2. RESTOCKI WYPRZEDANYCH ROZMIARÓW HOT (EU 42–45 / 37.5–40) Z resell_benchmarks.json
// ============================================================================

test('Restock: wykrywa pełny restock rozmiarów HOT (męskie EU 42–45) dla modelu z resell_benchmarks.json poniżej Target Buy jako P0_CRITICAL', () => {
  // Scan 1: Jordan 4 Military Black (DH6927-111) całkowicie wyprzedany (sizesEU: [])
  const scan1 = [{
    sku: 'DH6927-111',
    brand: 'Jordan',
    model: 'Air Jordan 4 Retro',
    title: 'Air Jordan 4 Retro Military Black DH6927-111',
    source: 'overkill_eu',
    sourceName: 'Overkill Shop (DE -> PL)',
    url: 'https://www.overkillshop.com/products/dh6927-111',
    pricePLN: 890,
    originalPricePLN: 949,
    shippingPLN: 0,
    totalCostPLN: 890,
    sizesEU: [],
  }];
  const r1 = tracker.diffSnapshots(scan1, null, { nowMs: BASE_TS, benchmarks });

  // Scan 2: Restock rozmiarów HOT 42.5, 43, 44 (poniżej target_buy_pln = 947 zł!)
  const scan2 = [{
    ...scan1[0],
    sizesEU: ['42.5', '43', '44', '46'],
  }];
  const r2 = tracker.diffSnapshots(scan2, r1.nextState, { nowMs: BASE_TS + HOUR_MS, benchmarks });
  const restock = r2.events.find((e) => e.eventType === 'HOT_SIZE_RESTOCK');
  assert.ok(restock, 'Expected HOT_SIZE_RESTOCK event');
  assert.equal(restock.priority, 'P0_CRITICAL');
  assert.equal(restock.sniperTag, '🔥 HOT_RESTOCK_BELOW_TARGET');
  assert.equal(restock.wasCompletelySoldOut, true);
  assert.equal(restock.belowTargetBuy, true);
  assert.deepEqual(restock.restockedHotSizes, ['42.5', '43', '44']);
  assert.equal(restock.benchmark.id, 'jordan-4-retro-military-black');
});

test('Restock: wykrywa częściowy restock damskich rozmiarów HOT (EU 37.5–40) z ułamkami adidas i ignoruje restock samych rozmiarów BRICK', () => {
  // 1. Damski model z resell_benchmarks.json: adidas Gazelle Indoor (W) Bliss Pink IE7002
  const wScan1 = [{
    sku: 'IE7002',
    brand: 'adidas',
    model: 'Gazelle Indoor (W)',
    title: 'adidas Gazelle Indoor (W) Bliss Pink IE7002',
    source: 'naked_cph_eu',
    sourceName: 'Naked Copenhagen (DK/EU -> PL)',
    url: 'https://www.nakedcph.com/products/ie7002',
    pricePLN: 310,
    originalPricePLN: 516,
    shippingPLN: 0,
    totalCostPLN: 310,
    sizesEU: ['36', '42'],
  }];
  const r1 = tracker.diffSnapshots(wScan1, null, { nowMs: BASE_TS, benchmarks });

  // Restock damskich HOT 38, 38 2/3, 39 1/3 (oraz BRICK 35.5)
  const wScan2 = [{
    ...wScan1[0],
    sizesEU: ['35.5', '36', '38', '38 2/3', '39 1/3', '42'],
  }];
  const r2 = tracker.diffSnapshots(wScan2, r1.nextState, { nowMs: BASE_TS + 2 * HOUR_MS, benchmarks });
  const restockW = r2.events.find((e) => e.eventType === 'HOT_SIZE_RESTOCK');
  assert.ok(restockW, 'Expected women HOT_SIZE_RESTOCK');
  assert.deepEqual(restockW.restockedHotSizes, ['38', '38 2/3', '39 1/3']);
  assert.equal(restockW.wasCompletelySoldOut, false);
  assert.equal(restockW.priority, 'P0_CRITICAL'); // 310 <= target_buy_pln 329

  // 2. Restock wyłącznie rozmiarów BRICK (35.5, 47.5) -> ZERO eventów HOT_SIZE_RESTOCK!
  const brickScan1 = [{
    sku: 'DD1391-100',
    brand: 'Nike',
    model: 'Dunk Low Retro',
    title: 'Nike Dunk Low Panda DD1391-100',
    source: 'halfprice_pl',
    url: 'https://www.halfprice.eu/pl/p/dd1391-100',
    pricePLN: 280,
    totalCostPLN: 280,
    sizesEU: ['36'],
  }];
  const rb1 = tracker.diffSnapshots(brickScan1, null, { nowMs: BASE_TS, benchmarks });
  const rb2 = tracker.diffSnapshots(
    [{ ...brickScan1[0], sizesEU: ['35.5', '36', '47.5'] }],
    rb1.nextState,
    { nowMs: BASE_TS + HOUR_MS, benchmarks }
  );
  assert.equal(rb2.summary.hotSizeRestocks, 0);

  // 3. Model spoza resell_benchmarks.json -> domyślnie pominięty dla restocku
  const nonBench1 = [{
    sku: 'ZZ9999-001',
    brand: 'Nike',
    model: 'Court Vision Low',
    title: 'Nike Court Vision Low ZZ9999-001',
    source: 'intersport_pl',
    url: 'https://www.intersport.pl/zz9999-001',
    pricePLN: 220,
    totalCostPLN: 220,
    sizesEU: [],
  }];
  const rnb1 = tracker.diffSnapshots(nonBench1, null, { nowMs: BASE_TS, benchmarks });
  const rnb2 = tracker.diffSnapshots(
    [{ ...nonBench1[0], sizesEU: ['42', '43'] }],
    rnb1.nextState,
    { nowMs: BASE_TS + HOUR_MS, benchmarks }
  );
  assert.equal(rnb2.summary.hotSizeRestocks, 0);
});

test('Restock: cykl 3-skanowy z markMissingAsOutOfStock (był -> zniknął ze sklepu -> wrócił z EU 43)', () => {
  const offer = {
    sku: 'U9060MAC',
    brand: 'New Balance',
    model: '9060',
    title: 'New Balance 9060 Sea Salt U9060MAC',
    source: 'einhalb43_eu',
    sourceName: '43einhalb (DE -> PL)',
    url: 'https://www.43einhalb.com/en/p/u9060mac',
    pricePLN: 499,
    originalPricePLN: 817,
    shippingPLN: 0,
    totalCostPLN: 499,
    sizesEU: ['43'],
  };
  const otherSameStore = {
    sku: 'ML2002RC',
    brand: 'New Balance',
    model: '2002R',
    title: 'New Balance 2002R Grey ML2002RC',
    source: 'einhalb43_eu',
    url: 'https://www.43einhalb.com/en/p/ml2002rc',
    pricePLN: 480,
    totalCostPLN: 480,
    sizesEU: ['42'],
  };

  // Scan 1: U9060MAC obecny
  const r1 = tracker.diffSnapshots([offer, otherSameStore], null, { nowMs: BASE_TS, benchmarks, markMissingAsOutOfStock: true });
  // Scan 2: U9060MAC zniknął z katalogu einhalb43_eu -> oznaczony jako OOS ([])
  const r2 = tracker.diffSnapshots([otherSameStore], r1.nextState, { nowMs: BASE_TS + HOUR_MS, benchmarks, markMissingAsOutOfStock: true });
  assert.deepEqual(r2.nextState.offers['einhalb43_eu|U9060MAC'].lastSizesEU, []);
  // Scan 3: U9060MAC wraca w rozmiarach 42.5 i 43 -> wykryty HOT_SIZE_RESTOCK!
  const r3 = tracker.diffSnapshots(
    [{ ...offer, sizesEU: ['42.5', '43'] }, otherSameStore],
    r2.nextState,
    { nowMs: BASE_TS + 2 * HOUR_MS, benchmarks, markMissingAsOutOfStock: true }
  );
  const restock = r3.events.find((e) => e.eventType === 'HOT_SIZE_RESTOCK' && e.sku === 'U9060MAC');
  assert.ok(restock, 'Expected HOT_SIZE_RESTOCK after disappearing and reappearing');
  assert.equal(restock.wasCompletelySoldOut, true);
  assert.deepEqual(restock.restockedHotSizes, ['42.5', '43']);
});

// ============================================================================
// 3. PIERWSZE POJAWIENIE SIĘ NOWEJ PRZECENY (NEW_DROP_DEAL) + PRIORYTET SNIPER
// ============================================================================

test('NewDropDeal: wykrywa pierwsze pojawienie się przeceny (nowy drop + pierwsze wejście z pełnej ceny na sale) bez dublowania w kolejnym skanie', () => {
  // Przypadek A: Brand-new drop z bazy Top 50 poniżej Target Buy (Asics Gel-Kayano 14: target=546 zł)
  const newDrop = {
    sku: '1201A019-108',
    brand: 'Asics',
    model: 'Gel-Kayano 14',
    title: 'Asics Gel-Kayano 14 Cream Black Metallic Plum 1201A019-108',
    source: 'afew_eu',
    sourceName: 'AFEW Store (DE -> PL)',
    url: 'https://en.afew-store.com/products/1201a019-108',
    pricePLN: 480,
    originalPricePLN: 731,
    shippingPLN: 42.79,
    totalCostPLN: 522.79,
    sizesEU: ['42.5', '43.5'],
  };
  // Przypadek B: Pełna cena (0% rabatu) w skanie 1
  const fullPrice = {
    sku: 'B75806',
    brand: 'adidas',
    model: 'Samba OG',
    title: 'adidas Samba OG Cloud White B75806',
    source: 'size_uk',
    sourceName: 'size? (UK -> PL)',
    url: 'https://www.size.co.uk/product/b75806',
    pricePLN: 499,
    originalPricePLN: 499,
    shippingPLN: 0,
    totalCostPLN: 499,
    sizesEU: ['42', '43 1/3'],
  };

  const r1 = tracker.diffSnapshots([newDrop, fullPrice], null, { nowMs: BASE_TS, benchmarks });
  assert.equal(r1.summary.newDropDeals, 1);
  const nd1 = r1.events.find((e) => e.eventType === 'NEW_DROP_DEAL');
  assert.equal(nd1.sku, '1201A019-108');
  assert.equal(nd1.triggerReason, 'first_seen_on_sale');
  assert.equal(nd1.priority, 'P0_CRITICAL');
  assert.equal(nd1.sniperTag, '🎯 SNIPER_NEW_DROP_S');

  // Scan 2: newDrop bez zmian (NIE dubluje NEW_DROP_DEAL!), a fullPrice wchodzi po raz pierwszy na przecenę -42% (289 zł)!
  const r2 = tracker.diffSnapshots(
    [
      newDrop,
      { ...fullPrice, pricePLN: 289, totalCostPLN: 289, discountPct: 42.1 },
    ],
    r1.nextState,
    { nowMs: BASE_TS + 3 * HOUR_MS, benchmarks }
  );
  const ndEvents2 = r2.events.filter((e) => e.eventType === 'NEW_DROP_DEAL');
  assert.equal(ndEvents2.length, 1);
  assert.equal(ndEvents2[0].sku, 'B75806');
  assert.equal(ndEvents2[0].triggerReason, 'first_markdown_from_retail');
  assert.equal(ndEvents2[0].priority, 'P0_CRITICAL');
  // Dodatkowo spadek 499 -> 289 (-42.1% w 3h) wyzwala też SHARP_DROP_24H!
  assert.ok(r2.events.some((e) => e.sku === 'B75806' && (e.eventType === 'SHARP_DROP_24H' || e.eventType === 'PRICE_ERROR')));

  // Scan 3: B75806 nadal na tej samej przecenie -> ZERO nowych NEW_DROP_DEAL!
  const r3 = tracker.diffSnapshots(
    [newDrop, { ...fullPrice, pricePLN: 289, totalCostPLN: 289, discountPct: 42.1 }],
    r2.nextState,
    { nowMs: BASE_TS + 6 * HOUR_MS, benchmarks }
  );
  assert.equal(r3.summary.newDropDeals, 0);
});

// ============================================================================
// 4. ATOMOWA PERSISTENCJA SNAPSHOTÓW + INTEGRACJA Z SNIPER ALERTS
// ============================================================================

test('Integration: PriceSnapshotStore zapisuje/odtwarza stan atomowo i przekazuje priorytetową kolejkę do sniper_alerts.js', async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-diff-'));
  const snapFile = path.join(tmpDir, 'price_snapshots.json');
  const alertHistFile = path.join(tmpDir, 'alert_history.json');

  try {
    const store1 = new tracker.PriceSnapshotStore(snapFile);
    store1.processScan([{
      sku: 'DD1391-103',
      brand: 'Nike',
      model: 'Dunk Low Retro',
      title: 'Nike Dunk Low Retro Grey Fog DD1391-103',
      source: 'halfprice_pl',
      sourceName: 'HalfPrice.eu (PL Off-Price)',
      url: 'https://www.halfprice.eu/pl/p/dd1391-103',
      pricePLN: 499,
      originalPricePLN: 499,
      shippingPLN: 0,
      totalCostPLN: 499,
      sizesEU: [],
    }], { nowMs: BASE_TS, benchmarks });
    store1.save();
    assert.equal(fs.existsSync(snapFile), true);

    // Odczyt w nowej instancji sklepu snapshotów — nagły błąd cenowy 499 -> 219 (-56.1%) + restock EU 42, 43!
    const store2 = new tracker.PriceSnapshotStore(snapFile);
    const diff = store2.processScan([{
      sku: 'DD1391-103',
      brand: 'Nike',
      model: 'Dunk Low Retro',
      title: 'Nike Dunk Low Retro Grey Fog DD1391-103',
      source: 'halfprice_pl',
      sourceName: 'HalfPrice.eu (PL Off-Price)',
      url: 'https://www.halfprice.eu/pl/p/dd1391-103',
      pricePLN: 219,
      originalPricePLN: 499,
      shippingPLN: 0,
      totalCostPLN: 219,
      sizesEU: ['42', '43'],
    }], { nowMs: BASE_TS + HOUR_MS, benchmarks });
    store2.save();

    // Wszystkie 3 typy zdarzeń (PRICE_ERROR + HOT_SIZE_RESTOCK + NEW_DROP_DEAL) powinny się odpalić i scalić w 1 wpis sniperQueue!
    const types = new Set(diff.events.map((e) => e.eventType));
    assert.ok(types.has('PRICE_ERROR'));
    assert.ok(types.has('HOT_SIZE_RESTOCK'));
    assert.ok(types.has('NEW_DROP_DEAL'));
    assert.equal(diff.sniperQueue.length, 1);
    assert.equal(diff.sniperQueue[0].sniperPriority, 'P0_CRITICAL');
    assert.equal(diff.sniperQueue[0].diffEventTypes.length, 3);

    // Przekazanie kolejki bezpośrednio do scripts/sniper_alerts.js (dry-run)
    const alertRes = await sniper.dispatchAlerts(
      diff.sniperQueue,
      {
        minProfitPLN: 100,
        minRoiPct: 25,
        requireHotSize: true,
        historyFile: alertHistFile,
      },
      { dryRun: true, nowMs: BASE_TS + HOUR_MS }
    );
    assert.equal(alertRes.sentCount, 1);
    assert.ok(alertRes.sent[0].telegramPreview.includes('DD1391-103'));
    assert.ok(alertRes.sent[0].telegramPreview.includes('PRICE_ERROR') || alertRes.sent[0].telegramPreview.includes('HOT_RESTOCK'));
    assert.ok(alertRes.sent[0].telegramPreview.includes('stockx.com/search?s=DD1391-103'));
    assert.ok(alertRes.sent[0].discordPreview.embeds[0].title.includes('[S]'));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

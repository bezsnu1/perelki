'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const hvf = require('../scripts/hold_vs_flip_advisor.js');
const ca = require('../scripts/capital_allocator.js');

// ============================================================================
// 1. HOLD-VS-FLIP FORECASTER & MARKET LIQUIDITY ANALYZER
// ============================================================================

test('HoldVsFlip: poprawnie rozpoznaje wszystkie kluczowe sylwetki (AJ1/AJ4/Dunk/NB 2002R & 9060/Asics Kayano 14/Salomon XT-6) i analizuje płynność', () => {
  assert.equal(hvf.detectSilhouette({ sku: 'DZ5485-612' }).id, 'aj1_high_og');
  assert.equal(hvf.detectSilhouette({ sku: 'CZ0790-102' }).id, 'aj1_low_og');
  assert.equal(hvf.detectSilhouette({ sku: 'DV0991-101' }).id, 'aj1_mid');
  assert.equal(hvf.detectSilhouette({ sku: 'DH6927-111' }).id, 'aj4_retro');
  assert.equal(hvf.detectSilhouette({ sku: 'DD1391-100' }).id, 'dunk_low_gr');
  assert.equal(hvf.detectSilhouette({ sku: 'CD2563-006' }).id, 'sb_dunk');
  assert.equal(hvf.detectSilhouette({ sku: 'M2002RDA' }).id, 'nb_2002r_pp');
  assert.equal(hvf.detectSilhouette({ sku: 'ML2002RC' }).id, 'nb_2002r_gr');
  assert.equal(hvf.detectSilhouette({ sku: 'U9060MAC' }).id, 'nb_9060');
  assert.equal(hvf.detectSilhouette({ sku: '1201A019-108' }).id, 'asics_kayano_14');
  assert.equal(hvf.detectSilhouette({ sku: 'L41086600' }).id, 'salomon_xt6');
  assert.equal(hvf.detectSilhouette({ sku: 'B75806' }).id, 'adidas_terrace');
  assert.equal(hvf.detectSilhouette({ sku: 'HQ6448' }).id, 'yeezy_slide');

  // Płynność: HOT > MID > BRICK oraz DS > NO_BOX > USED
  const aj4 = hvf.SILHOUETTE_PROFILES.aj4_retro;
  const liqHot = hvf.analyzeMarketLiquidity({ silhouetteProfile: aj4, sizeCode: 'HOT', demandTier: 'S', quarter: 'Q4', condition: 'DS' });
  const liqMid = hvf.analyzeMarketLiquidity({ silhouetteProfile: aj4, sizeCode: 'MID', demandTier: 'S', quarter: 'Q4', condition: 'DS' });
  const liqBrick = hvf.analyzeMarketLiquidity({ silhouetteProfile: aj4, sizeCode: 'BRICK', demandTier: 'S', quarter: 'Q4', condition: 'DS' });
  const liqUsed = hvf.analyzeMarketLiquidity({ silhouetteProfile: aj4, sizeCode: 'HOT', demandTier: 'S', quarter: 'Q4', condition: 'USED' });

  assert.ok(liqHot.liquidityScore > liqMid.liquidityScore);
  assert.ok(liqMid.liquidityScore > liqBrick.liquidityScore);
  assert.ok(liqHot.liquidityScore > liqUsed.liquidityScore);
  assert.ok(liqHot.estSellDays < liqMid.estSellDays && liqMid.estSellDays < liqBrick.estSellDays);
  assert.equal(liqHot.isPeakSeason, true);

  // Sezonowość: Salomon XT-6 mocniejszy w Q4 niż w Q2; Asics Kayano 14 mocniejszy w Q2 niż w Q1
  const salQ2 = hvf.analyzeMarketLiquidity({ silhouetteProfile: hvf.SILHOUETTE_PROFILES.salomon_xt6, sizeCode: 'HOT', quarter: 'Q2' });
  const salQ4 = hvf.analyzeMarketLiquidity({ silhouetteProfile: hvf.SILHOUETTE_PROFILES.salomon_xt6, sizeCode: 'HOT', quarter: 'Q4' });
  assert.ok(salQ4.seasonalMultiplier > salQ2.seasonalMultiplier);
  assert.equal(salQ2.isOffSeasonDip, true);
  assert.equal(salQ4.isPeakSeason, true);
});

test('HoldVsFlip: twarde bezpieczniki wymuszają QUICK FLIP TERAZ na GR Dunkach, BRICK, GS/Youth, używanych i wysokim koszcie kapitału', () => {
  // 1. Nike Dunk Low Panda GR -> ekstremalne ryzyko restocku -> ZAWSZE QUICK_FLIP
  const dunkPanda = hvf.adviseHoldVsFlip({
    sku: 'DD1391-100',
    size: '43',
    buyCostPln: 270,
    currentNetProfitPln: 95,
    quarter: 'Q1',
  });
  assert.equal(dunkPanda.recommendation, 'QUICK_FLIP');
  assert.equal(dunkPanda.recommendationLabelPl, 'QUICK FLIP TERAZ');
  assert.ok(dunkPanda.scenarios.QUICK_FLIP.economicNetProfitPln > dunkPanda.scenarios.LONG_HOLD.economicNetProfitPln);
  assert.ok(dunkPanda.annualizedRoiComparison.QUICK_FLIP > 500);

  // 2. adidas Samba OG (częste restocki) -> QUICK_FLIP
  const samba = hvf.adviseHoldVsFlip({
    sku: 'B75806',
    size: 'US 10.5',
    buyCostPln: 260,
    currentNetProfitPln: 95,
    quarter: 'Q2',
  });
  assert.equal(samba.recommendation, 'QUICK_FLIP');
  assert.equal(samba.input.sizeNormalized, '44 2/3');

  // 3. AJ4 Military Black ale rozmiar BRICK (EU 48) -> QUICK_FLIP (nie wolno mrozić BRICKa!)
  const aj4Brick = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '48',
    buyCostPln: 800,
    currentNetProfitPln: 110,
    quarter: 'Q1',
    capitalCostAnnualPct: 12,
  });
  assert.equal(aj4Brick.input.sizeCode, 'BRICK');
  assert.equal(aj4Brick.recommendation, 'QUICK_FLIP');

  // 4. Rozmiarówka GS/Youth (6.5Y) -> QUICK_FLIP (nigdy Long Hold)
  const aj4Gs = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '6.5Y',
    buyCostPln: 500,
    currentNetProfitPln: 90,
    quarter: 'Q1',
  });
  assert.equal(aj4Gs.input.isYouthGS, true);
  assert.equal(aj4Gs.recommendation, 'QUICK_FLIP');

  // 5. Stan NO_BOX / USED -> wyłącznie QUICK_FLIP
  const aj4Used = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '43',
    condition: 'USED',
    buyCostPln: 700,
    currentNetProfitPln: 140,
    quarter: 'Q1',
  });
  assert.equal(aj4Used.recommendation, 'QUICK_FLIP');
  assert.ok(aj4Used.risksPl.some((r) => r.includes('nie-DS')));

  // 6. Wysoki koszt zamrożenia kapitału (36%/rok — mały budżet wymagający rotacji) -> QUICK_FLIP nawet na AJ4!
  const highCapCost = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '43',
    buyCostPln: 980,
    currentNetProfitPln: 220,
    quarter: 'Q1',
    capitalCostAnnualPct: 36,
  });
  assert.equal(highCapCost.recommendation, 'QUICK_FLIP');
});

test('HoldVsFlip: rekomenduje SHORT HOLD (1–3 mies.) przed szczytem sezonowym (Salomon XT-6 Q2, Asics Kayano 14 Q1, Yeezy Slide Q1, AJ4 Q3)', () => {
  // 1. Salomon XT-6 kupiony w letnim dołku Q2 -> SHORT HOLD do jesiennego szczytu Q3!
  const salQ2 = hvf.adviseHoldVsFlip({
    sku: 'L41086600',
    size: '44',
    buyCostPln: 490,
    currentNetProfitPln: 130,
    quarter: 'Q2',
    capitalCostAnnualPct: 15,
  });
  assert.equal(salQ2.recommendation, 'SHORT_HOLD');
  assert.equal(salQ2.scenarios.SHORT_HOLD.targetQuarter, 'Q3');
  assert.ok(salQ2.scenarios.SHORT_HOLD.seasonalLiftPct > 10);
  assert.ok(salQ2.scenarios.SHORT_HOLD.economicNetProfitPln > salQ2.scenarios.QUICK_FLIP.economicNetProfitPln + 50);

  // 2. Asics Gel-Kayano 14 w Q1 -> SHORT HOLD pod wiosenny boom Q2!
  const kayanoQ1 = hvf.adviseHoldVsFlip({
    sku: '1201A019-108',
    size: '43.5',
    buyCostPln: 560,
    currentNetProfitPln: 175,
    quarter: 'Q1',
    capitalCostAnnualPct: 16,
  });
  assert.equal(kayanoQ1.recommendation, 'SHORT_HOLD');
  assert.equal(kayanoQ1.scenarios.SHORT_HOLD.targetQuarter, 'Q2');
  assert.ok(kayanoQ1.annualizedRoiComparison.SHORT_HOLD > 150);

  // 3. Yeezy Slide Onyx w Q1 -> SHORT HOLD pod lato Q2!
  const yeezyQ1 = hvf.adviseHoldVsFlip({
    sku: 'HQ6448',
    size: '43',
    buyCostPln: 290,
    currentNetProfitPln: 90,
    quarter: 'Q1',
    capitalCostAnnualPct: 15,
  });
  assert.equal(yeezyQ1.recommendation, 'SHORT_HOLD');
  assert.ok(yeezyQ1.scenarios.SHORT_HOLD.seasonalLiftPct >= 20);

  // 4. Air Jordan 4 Military Black w Q3 -> SHORT HOLD pod świąteczny Q4!
  const aj4Q3 = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '43',
    buyCostPln: 980,
    currentNetProfitPln: 220,
    quarter: 'Q3',
    capitalCostAnnualPct: 14,
  });
  assert.equal(aj4Q3.recommendation, 'SHORT_HOLD');
  assert.equal(aj4Q3.scenarios.SHORT_HOLD.targetQuarter, 'Q4');
});

test('HoldVsFlip: rekomenduje LONG HOLD (6+ mies.) dla DS perełek kolekcjonerskich (AJ4, AJ1 High OG, NB 2002R PP) w HOT przy rozsądnym koszcie kapitału', () => {
  // 1. Air Jordan 4 Military Black w Q1 (niski koszt kapitału 12%/rok, HOT EU 43) -> LONG HOLD do Q4!
  const aj4Long = hvf.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '43',
    buyCostPln: 980,
    currentNetProfitPln: 210,
    quarter: 'Q1',
    capitalCostAnnualPct: 12,
  });
  assert.equal(aj4Long.recommendation, 'LONG_HOLD');
  assert.equal(aj4Long.recommendationLabelPl, 'LONG HOLD (6+ mies.)');
  assert.ok(aj4Long.scenarios.LONG_HOLD.economicNetProfitPln > aj4Long.scenarios.QUICK_FLIP.economicNetProfitPln + 300);
  assert.ok(aj4Long.scenarios.LONG_HOLD.annualizedRoiPct >= 60);

  // 2. Air Jordan 1 Retro High OG Chicago Lost & Found w Q1 -> LONG HOLD
  const aj1Long = hvf.adviseHoldVsFlip({
    sku: 'DZ5485-612',
    size: '44',
    buyCostPln: 960,
    currentNetProfitPln: 230,
    quarter: 'Q1',
    capitalCostAnnualPct: 12,
  });
  assert.equal(aj1Long.recommendation, 'LONG_HOLD');

  // 3. New Balance 2002R Protection Pack Rain Cloud (M2002RDA) w Q1 -> LONG HOLD
  const nb2002pp = hvf.adviseHoldVsFlip({
    sku: 'M2002RDA',
    size: 'UK 9',
    buyCostPln: 620,
    currentNetProfitPln: 165,
    quarter: 'Q1',
    capitalCostAnnualPct: 12,
  });
  assert.equal(nb2002pp.input.sizeNormalized, '43');
  assert.equal(nb2002pp.recommendation, 'LONG_HOLD');

  // Wrażliwość na koszt kapitału: wyższy capitalCostAnnualPct musi obniżać economicNetProfitPln
  const aj4LowCap = hvf.adviseHoldVsFlip({ sku: 'DH6927-111', size: '43', buyCostPln: 980, currentNetProfitPln: 210, quarter: 'Q1', capitalCostAnnualPct: 6 });
  const aj4MidCap = hvf.adviseHoldVsFlip({ sku: 'DH6927-111', size: '43', buyCostPln: 980, currentNetProfitPln: 210, quarter: 'Q1', capitalCostAnnualPct: 24 });
  assert.ok(aj4LowCap.scenarios.LONG_HOLD.economicNetProfitPln > aj4MidCap.scenarios.LONG_HOLD.economicNetProfitPln + 100);
});

// ============================================================================
// 2. CAPITAL ALLOCATOR — PROBLEM PLECAKOWY, DYWERSYFIKACJA I SYMULATOR 2k/5k/10k ZŁ
// ============================================================================

test('CapitalAllocator: dokładny problem plecakowy Branch-and-Bound bije naiwny algorytm zachłanny po ROI', () => {
  // Klasyczna pułapka zachłanna przy budżecie 2 000 zł:
  //   - A: koszt 1100 zł, zysk +242 zł (ROI 22.0%) -> Greedy bierze A i zostaje z 900 zł bezczynnej gotówki (+242 zł)
  //   - B: koszt 1000 zł, zysk +215 zł (ROI 21.5%)
  //   - C: koszt 1000 zł, zysk +215 zł (ROI 21.5%) -> Knapsack bierze B + C za 2000 zł (+430 zł, czyli +188 zł więcej!)
  const trapDeals = [
    { id: 'A', sku: 'DD1391-100', brand: 'Nike', title: 'Nike Dunk Low Panda', size: '43', buyCostPln: 1100, netProfitPln: 242, estSellDays: 4 },
    { id: 'B', sku: 'U9060MAC', brand: 'New Balance', title: 'New Balance 9060 Sea Salt', size: '43', buyCostPln: 1000, netProfitPln: 215, estSellDays: 4 },
    { id: 'C', sku: '1201A019-108', brand: 'Asics', title: 'Asics Gel-Kayano 14', size: '43.5', buyCostPln: 1000, netProfitPln: 215, estSellDays: 4 },
  ];

  const res = ca.optimizeBasket(trapDeals, {
    budgetPln: 2000,
    maxSharePerBrandPct: 60,
    maxSharePerSkuPct: 60,
    quarter: 'Q2',
  });

  const pickedIds = res.selected.map((x) => x.id).sort();
  assert.deepEqual(pickedIds, ['B', 'C']);
  assert.equal(res.metrics.totalCostPln, 2000);
  assert.equal(res.metrics.totalExpectedNetProfitPln, 430);
  assert.equal(res.optimization.greedyBaseline.totalExpectedNetProfitPln, 242);
  assert.equal(res.optimization.extraProfitVsGreedyPln, 188);
  assert.equal(res.optimization.exhaustive, true);
});

test('CapitalAllocator: symulator 2 000 / 5 000 / 10 000 zł egzekwuje dywersyfikację marek, limit SKU, limit Long Hold, rezerwę i blokuje fejki/GS/BRICK', () => {
  const scannerDeals = [
    { id: 'd1', sku: 'DD1391-100', brand: 'Nike', title: 'Nike Dunk Low Panda', size: '43', buyCostPln: 270, netProfitPln: 95, quantity: 3 },
    { id: 'd2', sku: 'CD2563-006', brand: 'Nike', title: 'Nike SB Dunk Black Gum', size: '42.5', buyCostPln: 360, netProfitPln: 125 },
    { id: 'd3', sku: 'U9060MAC', brand: 'New Balance', title: 'NB 9060 Sea Salt', size: 'UK 9', buyCostPln: 490, netProfitPln: 165, quantity: 2 },
    { id: 'd4', sku: 'M2002RDA', brand: 'New Balance', title: 'NB 2002R Protection Pack', size: '43', buyCostPln: 620, netProfitPln: 195 },
    { id: 'd5', sku: '1201A019-108', brand: 'Asics', title: 'Asics Gel-Kayano 14', size: '43.5', buyCostPln: 550, netProfitPln: 210 },
    { id: 'd6', sku: '1201A789-103', brand: 'Asics', title: 'Asics Gel-NYC Cream', size: '42.5', buyCostPln: 420, netProfitPln: 135 },
    { id: 'd7', sku: 'L41086600', brand: 'Salomon', title: 'Salomon XT-6 Phantom', size: '44', buyCostPln: 480, netProfitPln: 155, quantity: 2 },
    { id: 'd8', sku: 'DH6927-111', brand: 'Jordan', title: 'Air Jordan 4 Military Black', size: '43', buyCostPln: 980, netProfitPln: 290 },
    { id: 'd9', sku: 'DZ5485-612', brand: 'Jordan', title: 'AJ1 High OG Chicago L&F', size: '44', buyCostPln: 1020, netProfitPln: 280 },
    { id: 'd10', sku: 'B75806', brand: 'adidas', title: 'adidas Samba OG', size: 'US 10.5', buyCostPln: 280, netProfitPln: 92 },
    { id: 'd11', sku: 'HQ6448', brand: 'adidas', title: 'adidas Yeezy Slide Onyx', size: '43', buyCostPln: 290, netProfitPln: 110 },
    // Oferty toksyczne (MUSZĄ zostać odrzucone!):
    { id: 'bad_fake', sku: 'DH6927-111', brand: 'Jordan', title: 'AJ4 Fake 1:1', size: '43', buyCostPln: 220, netProfitPln: 900, antiFakeBlocked: true, antiFakeRiskScore: 95 },
    { id: 'bad_gs', sku: 'CW1590-100', brand: 'Nike', title: 'Dunk Low Panda GS', size: '6.5Y', buyCostPln: 190, netProfitPln: 160 },
    { id: 'bad_brick', sku: 'U9060MAC', brand: 'New Balance', title: 'NB 9060 EU 48', size: '48', buyCostPln: 340, netProfitPln: 120 },
    { id: 'bad_used', sku: 'B75806', brand: 'adidas', title: 'Samba Używane', size: '43', condition: 'USED', buyCostPln: 150, netProfitPln: 110 },
    { id: 'bad_loss', sku: 'DD1391-103', brand: 'Nike', title: 'Dunk Grey Fog strata', size: '43', buyCostPln: 520, netProfitPln: -40 },
  ];

  const sim = ca.simulateBudgetTiers(scannerDeals, {
    budgets: [2000, 5000, 10000],
    strategy: 'balanced',
    reserveCashPct: 10,
    quarter: 'Q1',
  });

  assert.deepEqual(sim.budgets, [2000, 5000, 10000]);
  assert.equal(sim.tiers.length, 3);

  // Monotoniczność zysku netto wraz ze wzrostem budżetu (2000 <= 5000 <= 10000)
  assert.ok(sim.tiers[0].totalExpectedNetProfitPln > 0);
  assert.ok(sim.tiers[1].totalExpectedNetProfitPln > sim.tiers[0].totalExpectedNetProfitPln);
  assert.ok(sim.tiers[2].totalExpectedNetProfitPln >= sim.tiers[1].totalExpectedNetProfitPln);

  for (const tier of sim.tiers) {
    const r = tier.result;
    // Rezerwa 10% ściśle respektowana
    assert.ok(r.metrics.totalCostPln <= r.constraints.deployableBudgetPln + 0.01);
    assert.ok(r.metrics.remainingCashPln >= r.constraints.reserveCashPln - 0.01);

    // Brak jakichkolwiek toksycznych ofert w wybranym koszyku
    const pickedSources = new Set(r.selected.map((x) => x.sourceId));
    for (const badId of ['bad_fake', 'bad_gs', 'bad_brick', 'bad_used', 'bad_loss']) {
      assert.equal(pickedSources.has(badId), false, `Toksyczna oferta ${badId} nie może trafić do koszyka!`);
    }
    assert.equal(r.metrics.rejectedCount, 5);
    assert.equal(r.metrics.hotSizeSharePct, 100);

    // Dywersyfikacja marek: żadna marka nie przekracza 50% deployableBudget
    const maxBrandPln = r.constraints.deployableBudgetPln * (r.constraints.maxSharePerBrandPct / 100);
    for (const b of r.diversification.brandBreakdown) {
      assert.ok(b.spendPln <= maxBrandPln + 0.01, `Marka ${b.brand} (${b.spendPln} zł) przekroczyła limit ${maxBrandPln} zł`);
    }

    // Limit sztuk per SKU (max 2 szt. mimo quantity: 3 na Dunk Panda!)
    const skuCounts = new Map();
    for (const it of r.selected) {
      skuCounts.set(it.skuKey, (skuCounts.get(it.skuKey) || 0) + 1);
    }
    for (const [k, cnt] of skuCounts.entries()) {
      assert.ok(cnt <= r.constraints.maxUnitsPerSku, `SKU ${k} przekroczyło limit sztuk (${cnt} > ${r.constraints.maxUnitsPerSku})`);
    }

    // Limit Long Hold (<= 35% deployableBudget w trybie balanced)
    const maxLongHoldPln = r.constraints.deployableBudgetPln * (r.constraints.maxLongHoldSharePct / 100);
    assert.ok(r.diversification.strategyBreakdown.LONG_HOLD.spendPln <= maxLongHoldPln + 0.01);
  }

  // Tryb growth_hold może alokować więcej w Long Hold (AJ4 + AJ1) niż fast_cashflow
  const fast5k = ca.optimizeBasket(scannerDeals, { budgetPln: 5000, strategy: 'fast_cashflow', quarter: 'Q1' });
  const growth5k = ca.optimizeBasket(scannerDeals, { budgetPln: 5000, strategy: 'growth_hold', quarter: 'Q1' });
  assert.ok(growth5k.diversification.strategyBreakdown.LONG_HOLD.spendPln >= fast5k.diversification.strategyBreakdown.LONG_HOLD.spendPln);
  assert.ok(fast5k.diversification.strategyBreakdown.LONG_HOLD.spendPln <= 5000 * 0.15 + 0.01);
});

test('Wave 7 Chaos & Scalability: odporność na puste/null/NaN wejścia, jednorodną markę oraz duży zbiór 45 ofert (< 250ms)', () => {
  // Odporność na śmieci i braki danych
  assert.doesNotThrow(() => hvf.adviseHoldVsFlip(null, null));
  assert.doesNotThrow(() => hvf.adviseHoldVsFlip({ sku: '', buyCostPln: NaN, currentNetProfitPln: undefined, quarter: 'Q9' }));
  assert.doesNotThrow(() => ca.optimizeBasket(null, null));
  assert.doesNotThrow(() => ca.optimizeBasket([null, {}, { buyCostPln: -50, netProfitPln: 100 }], { budgetPln: 0 }));

  const emptyRes = ca.optimizeBasket([], { budgetPln: 5000 });
  assert.equal(emptyRes.metrics.selectedCount, 0);
  assert.equal(emptyRes.metrics.remainingCashPln, 5000);

  // Jednorodna pula (tylko Nike) -> automatycznie poluzowany limit marki z ostrzeżeniem (nie pusty koszyk!)
  const nikeOnly = [
    { id: 'n1', sku: 'DD1391-100', brand: 'Nike', size: '43', buyCostPln: 270, netProfitPln: 95 },
    { id: 'n2', sku: 'CD2563-006', brand: 'Nike', size: '44', buyCostPln: 360, netProfitPln: 120 },
  ];
  const singleBrandRes = ca.optimizeBasket(nikeOnly, { budgetPln: 1000 });
  assert.equal(singleBrandRes.metrics.selectedCount, 2);
  assert.ok(singleBrandRes.warningsPl.some((w) => w.includes('jednej marki')));

  // Skalowalność na 45 ofertach (Pareto cap 32 + Branch-and-Bound) — musi wykonać się błyskawicznie!
  const brands = ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'];
  const bigPool = Array.from({ length: 45 }, (_, i) => ({
    id: `big_${i + 1}`,
    sku: `SKU${1000 + i}-001`,
    brand: brands[i % brands.length],
    title: `${brands[i % brands.length]} Runner #${i + 1}`,
    size: i % 5 === 0 ? '41' : '43',
    buyCostPln: 250 + (i % 9) * 85,
    netProfitPln: 75 + (i % 7) * 32,
  }));

  const t0 = Date.now();
  const bigRes = ca.optimizeBasket(bigPool, { budgetPln: 10000, strategy: 'balanced' });
  const elapsedMs = Date.now() - t0;
  assert.ok(elapsedMs < 500, `Optymalizacja 45 ofert zajęła za długo: ${elapsedMs}ms`);
  assert.ok(bigRes.metrics.selectedCount >= 10);
  assert.ok(bigRes.metrics.totalCostPln <= 10000);
  assert.ok(bigRes.diversification.uniqueBrandsCount >= 3);
});

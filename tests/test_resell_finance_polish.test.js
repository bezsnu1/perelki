'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const taxPl = require('../scripts/resell_tax_pl.js');
const impCalc = require('../scripts/import_cost_calc.js');
const leaderboard = require('../scripts/store_leaderboard.js');

// ============================================================================
// 1. EWIDENCJA RESELLERA PL / LIMIT NDG & JDG + EKSPORT CSV UTF-8 BOM
// ============================================================================

test('TaxPL: precyzyjne progi ostrzeżeń limitu NDG (70% / 85% / 95% / >=100%) w trybie kwartalnym 2026 i miesięcznym 2025', () => {
  // 2026: 225% × 4806 zł = 10 813,50 zł / kwartał
  const cfg2026 = taxPl.resolveYearConfig(2026);
  assert.equal(cfg2026.limitMode, 'quarterly');
  assert.equal(cfg2026.quarterlyLimitPln, 10813.5);
  assert.equal(cfg2026.vatExemptionPln, 240000);

  // 2025: 75% × 4666 zł = 3 499,50 zł / miesiąc
  const cfg2025 = taxPl.resolveYearConfig(2025);
  assert.equal(cfg2025.limitMode, 'monthly');
  assert.equal(cfg2025.monthlyLimitPln, 3499.5);
  assert.equal(cfg2025.vatExemptionPln, 200000);

  // Sprawdź wszystkie 5 progów dla Q1 2026 (limit = 10 813,50 zł)
  const makeQuarterSales = (rev) => [{
    status: 'sold',
    soldDate: '2026-02-15',
    sku: 'DD1391-100',
    brand: 'Nike',
    model: 'Dunk Low Panda',
    buyPricePLN: rev * 0.6,
    sellPricePLN: rev,
    platform: 'Vinted',
    feePLN: 0,
  }];

  assert.equal(taxPl.analyzeResellerFinances(makeQuarterSales(6500), { year: 2026 }).ndgStatus.alert.level, 'OK');            // 60.1%
  assert.equal(taxPl.analyzeResellerFinances(makeQuarterSales(7700), { year: 2026 }).ndgStatus.alert.level, 'WARNING_70');    // 71.2%
  assert.equal(taxPl.analyzeResellerFinances(makeQuarterSales(9300), { year: 2026 }).ndgStatus.alert.level, 'CRITICAL_85');   // 86.0%
  assert.equal(taxPl.analyzeResellerFinances(makeQuarterSales(10350), { year: 2026 }).ndgStatus.alert.level, 'DANGER_95');    // 95.7%

  const exceeded = taxPl.analyzeResellerFinances(makeQuarterSales(11200), { year: 2026 }); // 103.6%
  assert.equal(exceeded.ndgStatus.alert.level, 'LIMIT_EXCEEDED');
  assert.equal(exceeded.ndgStatus.mustRegisterJdg, true);
  assert.ok(exceeded.ndgStatus.overLimitPln > 380);
  // Gdy limit NDG przekroczony, forma ndg_pit12 musi być oznaczona jako ineligible!
  const ndgRegime = exceeded.taxComparison.regimes.find((r) => r.id === 'ndg_pit12');
  assert.equal(ndgRegime.eligible, false);
  assert.notEqual(exceeded.taxComparison.recommendedId, 'ndg_pit12');

  // Sprawdź tryb miesięczny 2025 (limit 3 499,50 zł)
  const m2025 = taxPl.analyzeResellerFinances([{
    status: 'sold',
    soldDate: '2025-05-10',
    sku: 'B75806',
    brand: 'adidas',
    model: 'Samba OG',
    buyPricePLN: 1800,
    sellPricePLN: 3000, // 85.7% limitu 3499.50 -> CRITICAL_85
    platform: 'Vinted',
  }], { year: 2025 });
  assert.equal(m2025.ndgStatus.limitMode, 'monthly');
  assert.equal(m2025.ndgStatus.alert.level, 'CRITICAL_85');
});

test('TaxPL: wyklucza pary niesprzedane/zwrócone, śledzi DAC7 (30 szt. lub >2000 EUR) oraz porównuje NDG vs JDG', () => {
  // 31 drobnych sprzedaży na Vinted po 320 zł -> przekracza DAC7 (31 >= 30 oraz 9920 zł > 8600 zł), ale mieści się w kwartale 2026!
  const items = [];
  for (let i = 0; i < 31; i++) {
    items.push({
      status: 'sold',
      soldDate: `2026-0${1 + Math.floor(i / 12)}-${String(1 + (i % 25)).padStart(2, '0')}`,
      sku: 'DD1391-100',
      brand: 'Nike',
      model: 'Dunk Low',
      buyPricePLN: 200,
      sellPricePLN: 320,
      platform: 'Vinted',
      feePLN: 0,
    });
  }
  // Dodaj niesprzedane i zwrócone — NIE mogą zawyżać przychodu NDG ani DAC7!
  items.push({ status: 'in_stock', purchaseDate: '2026-01-05', sku: 'DH6927-111', buyPricePLN: 900, sellPricePLN: 1500, platform: 'StockX' });
  items.push({ status: 'returned', soldDate: '2026-01-12', sku: 'U9060MAC', buyPricePLN: 500, sellPricePLN: 500, platform: 'Vinted' });

  const rep = taxPl.analyzeResellerFinances(items, { year: 2026 });
  assert.equal(rep.annualSummary.salesCount, 31);
  assert.equal(rep.annualSummary.revenuePln, 9920);
  assert.equal(rep.ndgStatus.mustRegisterJdg, false); // rozłożone na Q1 <= 10 813.50 zł
  assert.equal(rep.taxComparison.recommendedId, 'ndg_pit12');

  const vintedDac7 = rep.dac7ByPlatform.find((p) => p.platform === 'Vinted');
  assert.ok(vintedDac7);
  assert.equal(vintedDac7.salesCount, 31);
  assert.equal(vintedDac7.dac7Triggered, true);
});

test('TaxPL: eksport CSV Excel-ready z UTF-8 BOM, polskimi nagłówkami, wierszem SUMA i ochroną przed CSV Formula Injection', () => {
  const sales = [
    {
      status: 'sold',
      soldDate: '2026-03-04',
      sku: 'DH6927-111',
      brand: 'Jordan',
      model: 'Air Jordan 4 Military Black',
      sizeEU: '43',
      sourceStore: 'BSTN DE',
      buyPricePLN: 850,
      buyShippingPLN: 0,
      platform: 'StockX',
      feePLN: 155.4,
      sellShippingPLN: 35,
      sellPricePLN: 1480,
    },
    {
      status: 'sold',
      soldDate: '2026-03-10',
      sku: 'B75806',
      description: '=CMD("evil") adidas Samba; "Panda"',
      sourceStore: 'HalfPrice PL',
      buyPricePLN: 300,
      platform: 'Vinted',
      feePLN: 0,
      sellShippingPLN: 8,
      sellPricePLN: 280, // celowa lekka strata -28,00 zł (musi pozostać liczbą ujemną!)
    },
    {
      status: 'in_stock',
      purchaseDate: '2026-03-11',
      sku: 'IGNORED-001',
      buyPricePLN: 400,
    },
  ];

  const csv = taxPl.exportSalesLedgerCsv(sales, { year: 2026 });
  assert.equal(csv.startsWith('\uFEFF'), true, 'CSV must start with UTF-8 BOM for Polish Excel');
  const lines = csv.slice(1).trim().split('\r\n');
  assert.equal(lines.length, 4); // header + 2 sold rows + SUMA row
  assert.ok(lines[0].includes('Data sprzedaży;SKU;Opis;Cena zakupu (PLN);Platforma;Prowizja (PLN);Wysyłka sprzedawcy (PLN);Cena sprzedaży (PLN);Zysk netto (PLN)'));
  // Sprawdź polski format dziesiętny z przecinkiem
  assert.ok(lines[1].includes('850,00;StockX;155,40;35,00;1480,00;439,60'));
  // Ochrona przed CSV Formula Injection w polu Opis (`'=CMD...`), przy zachowaniu ujemnego zysku `-28,00`
  assert.ok(lines[2].includes(`"'=CMD(""evil"") adidas Samba; ""Panda"""`));
  assert.ok(lines[2].includes(';-28,00;'));
  // Wiersz SUMA
  assert.ok(lines[3].includes(';SUMA;;Liczba transakcji: 2;1150,00;;155,40;43,00;1760,00;411,60'));

  // Zapis na dysk z zachowaniem UTF-8 BOM (EF BB BF)
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-tax-'));
  try {
    const outPath = path.join(tmpDir, 'ewidencja_2026.csv');
    taxPl.writeSalesLedgerCsv(outPath, sales, { year: 2026 });
    const rawBuf = fs.readFileSync(outPath);
    assert.equal(rawBuf[0], 0xef);
    assert.equal(rawBuf[1], 0xbb);
    assert.equal(rawBuf[2], 0xbf);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

// ============================================================================
// 2. KALKULATOR IMPORTU I CŁA UK / EU + REALNY NET PROFIT & ROI
// ============================================================================

test('ImportCalc: strefa EUR (BSTN / SNS / SVD / Asphaltgold) ma 0% cła, 0 zł VAT importowego i respektuje próg darmowej wysyłki', () => {
  // BSTN poniżej €150 -> płatna wysyłka €9.99, 0 cła, 0 VAT
  const bstnPaid = impCalc.calculateImportCost({ store: 'bstn_eu', priceNative: 110 });
  assert.equal(bstnPaid.zone, 'EU');
  assert.equal(bstnPaid.customsDutyPln, 0);
  assert.equal(bstnPaid.importVatPln, 0);
  assert.equal(bstnPaid.courierClearanceFeePln, 0);
  assert.equal(bstnPaid.totalImportExtrasPln, 0);
  assert.equal(bstnPaid.goodsPln, 473); // 110 * 4.30
  assert.equal(bstnPaid.shippingPln, 42.96); // 9.99 * 4.30

  // BSTN powyżej €150 -> darmowa wysyłka (0 zł)
  const bstnFree = impCalc.calculateImportCost({ store: 'bstn_eu', priceNative: 160 });
  assert.equal(bstnFree.shippingNative, 0);
  assert.equal(bstnFree.shippingPln, 0);
  assert.equal(bstnFree.totalImportExtrasPln, 0);

  // END. Clothing EU (DDP) -> 0 zł dopłat celno-podatkowych przy odbiorze!
  const endDdp = impCalc.calculateImportCost({ store: 'end_clothing_eu', priceNative: 180 });
  assert.equal(endDdp.zone, 'UK_DDP');
  assert.equal(endDdp.ddpIncluded, true);
  assert.equal(endDdp.totalImportExtrasPln, 0);
});

test('ImportCalc: UK DDU (Footpatrol / size?) dokładnie nalicza 0% cła ≤150 EUR vs 16,9%/8%/12% cła >150 EUR + 23% VAT PL + agencję kuriera', () => {
  // 1. Footpatrol UK £100 GBP = 505 zł ≈ 117.44 EUR (≤ 150 EUR!) -> 0% cła, ALE 23% VAT + 75 zł DHL!
  const ukUnder150 = impCalc.calculateImportCost({
    store: 'footpatrol_uk',
    priceNative: 100,
    category: 'footwear',
  });
  assert.equal(ukUnder150.exceedsDutyThreshold, false);
  assert.equal(ukUnder150.customsDutyPln, 0);
  assert.equal(ukUnder150.courierClearanceFeePln, 75);
  // VAT 23% od (505 + 11.99*5.05 = 565.55) = 130.08 zł
  assert.equal(ukUnder150.importVatPln, 130.08);
  assert.equal(ukUnder150.totalImportExtrasPln, 205.08);

  // 2. Footpatrol UK £145 GBP = 732.25 zł ≈ 170.29 EUR (> 150 EUR!) -> cło 16,9% + 23% VAT + 75 zł DHL!
  const ukOver150Synth = impCalc.calculateImportCost({
    store: 'footpatrol_uk',
    priceNative: 145,
    category: 'footwear',
  });
  assert.equal(ukOver150Synth.exceedsDutyThreshold, true);
  assert.equal(ukOver150Synth.dutyRatePct, 16.9);
  assert.ok(ukOver150Synth.customsDutyPln > 130);
  assert.ok(ukOver150Synth.importVatPln > 200);
  assert.ok(ukOver150Synth.totalImportExtrasPln > 410);

  // 3. Skórzane buty (CN 6403 -> 8% cła) oraz odzież (CN 61/62 -> 12% cła) są tańsze w cle niż syntetyczne 16,9%
  const ukLeather = impCalc.calculateImportCost({ store: 'footpatrol_uk', priceNative: 145, category: 'footwear_leather' });
  const ukApparel = impCalc.calculateImportCost({ store: 'footpatrol_uk', priceNative: 145, category: 'apparel' });
  assert.equal(ukLeather.dutyRatePct, 8);
  assert.equal(ukApparel.dutyRatePct, 12);
  assert.ok(ukLeather.customsDutyPln < ukApparel.customsDutyPln);
  assert.ok(ukApparel.customsDutyPln < ukOver150Synth.customsDutyPln);

  // 4. Czynny podatnik VAT na JDG odlicza importowy VAT 23%
  const ukVatPayer = impCalc.calculateImportCost({
    store: 'footpatrol_uk',
    priceNative: 145,
    category: 'footwear',
    isVatPayerJdg: true,
  });
  assert.equal(ukVatPayer.recoverableVatPln, ukOver150Synth.importVatPln);
  assert.equal(
    Math.round((ukOver150Synth.effectiveLandedCostPln - ukVatPayer.effectiveLandedCostPln) * 100) / 100,
    ukOver150Synth.importVatPln
  );
});

test('ImportCalc: automatyczne wpięcie Landed Cost w Net Profit & ROI pokazuje przewagę BSTN DE (EUR) nad pozornie tańszym Footpatrol UK (GBP DDU)', () => {
  // Porównanie tego samego modelu (resell na Vinted 1050 zł):
  // - Footpatrol UK: £135 GBP (~681,75 zł na metce, ale DDU > 150 EUR -> cło + VAT + DHL = ponad 1050 zł!)
  // - END. EU (DDP): €165 EUR (VAT/cło w cenie)
  // - BSTN DE (EU): €155 EUR (0% cła, darmowa wysyłka ≥ €150!)
  const cmp = impCalc.compareImportOffers(
    [
      { store: 'footpatrol_uk', priceNative: 135 },
      { store: 'end_clothing_eu', priceNative: 165 },
      { store: 'bstn_eu', priceNative: 155 },
    ],
    { salePricePln: 1050, category: 'footwear', sellPlatform: 'vinted', taxMode: 'ryczalt_3' }
  );

  assert.equal(cmp.bestOffer.importCost.storeId, 'bstn_eu');
  assert.equal(cmp.bestOffer.profitable, true);
  assert.ok(cmp.bestOffer.netProfitPln > 200);

  const fpRes = cmp.ranked.find((x) => x.importCost.storeId === 'footpatrol_uk');
  assert.ok(fpRes.netProfitPln < 0, `Expected Footpatrol UK DDU to turn unprofitable after duty+VAT, got ${fpRes.netProfitPln}`);
  assert.ok(cmp.savingsVsWorstPln > 350);
});

// ============================================================================
// 3. LEADERBOARD SKLEPÓW I MAREK (WIN-RATE ANALYTICS)
// ============================================================================

test('Leaderboard: ranking sklepów i marek nagradza wysoki Win-Rate + ROI + realne flipy i karze źródła z pułapkami', () => {
  const deals = [
    // BSTN DE: 4/4 czyste perełki z wysokim ROI (New Balance & Asics)
    { source: 'bstn_eu', sourceName: 'BSTN (DE -> PL)', brand: 'New Balance', sku: 'U9060MAC', netProfitPLN: 185, roiPct: 38, sizeTier: 'HOT', isRisky: false },
    { source: 'bstn_eu', sourceName: 'BSTN (DE -> PL)', brand: 'New Balance', sku: 'M2002RDA', netProfitPLN: 240, roiPct: 44, sizeTier: 'HOT', isRisky: false },
    { source: 'bstn_eu', sourceName: 'BSTN (DE -> PL)', brand: 'Asics', sku: '1201A019-108', netProfitPLN: 210, roiPct: 42, sizeTier: 'HOT', isRisky: false },
    { source: 'bstn_eu', sourceName: 'BSTN (DE -> PL)', brand: 'New Balance', sku: 'M1906RA', netProfitPLN: 150, roiPct: 34, sizeTier: 'HOT', isRisky: false },
    // eobuwie.pl: 2/3 perełki (Nike & Salomon)
    { source: 'eobuwie_pl', sourceName: 'eobuwie.pl', brand: 'Salomon', sku: 'L41086600', netProfitPLN: 160, roiPct: 33, sizeTier: 'HOT', isRisky: false },
    { source: 'eobuwie_pl', sourceName: 'eobuwie.pl', brand: 'Nike', sku: 'DD1391-103', netProfitPLN: 110, roiPct: 35, sizeTier: 'HOT', isRisky: false },
    { source: 'eobuwie_pl', sourceName: 'eobuwie.pl', brand: 'Nike', sku: 'CW2288-111', netProfitPLN: 30, roiPct: 9, sizeTier: 'MID', isRisky: false },
    // Podejrzany feed OLX: 3/4 to pułapki / fejki -> wysoki trapRatePct!
    { source: 'olx_pl', sourceName: 'OLX.pl', brand: 'Jordan', sku: 'DH6927-111', netProfitPLN: 500, roiPct: 90, sizeTier: 'HOT', isRisky: true, antiFakeVerdict: 'LIKELY_FAKE' },
    { source: 'olx_pl', sourceName: 'OLX.pl', brand: 'Jordan', sku: 'FV5029-006', netProfitPLN: 420, roiPct: 85, sizeTier: 'HOT', isRisky: true, antiFakeVerdict: 'HIGH_RISK' },
    { source: 'olx_pl', sourceName: 'OLX.pl', brand: 'Nike', sku: 'DD1391-100', netProfitPLN: 190, roiPct: 70, sizeTier: 'HOT', isRisky: true },
    { source: 'olx_pl', sourceName: 'OLX.pl', brand: 'Nike', sku: 'DD1391-100', netProfitPLN: 95, roiPct: 31, sizeTier: 'HOT', isRisky: false },
  ];

  const portfolio = [
    { status: 'sold', sourceStore: 'BSTN (DE -> PL)', source: 'bstn_eu', brand: 'New Balance', model: '9060', sku: 'U9060MAC', buyPricePLN: 480, sellPricePLN: 740, feePLN: 0, sellShippingPLN: 8, holdDays: 5 },
    { status: 'sold', sourceStore: 'BSTN (DE -> PL)', source: 'bstn_eu', brand: 'Asics', model: 'Gel-Kayano 14', sku: '1201A019-108', buyPricePLN: 510, sellPricePLN: 820, feePLN: 0, sellShippingPLN: 8, holdDays: 4 },
  ];

  const lb = leaderboard.buildLeaderboard({ deals, portfolio });
  assert.equal(lb.storesLeaderboard[0].label, 'BSTN (DE -> PL)');
  assert.equal(lb.storesLeaderboard[0].scanWinRatePct, 100);
  assert.equal(lb.storesLeaderboard[0].realizedSoldCount, 2);
  assert.equal(lb.storesLeaderboard[0].grade, 'S');

  const olxRow = lb.storesLeaderboard.find((s) => s.key === 'olx_pl');
  assert.equal(olxRow.trapRatePct, 75);
  assert.equal(olxRow.badgePl, '⚠️ DUŻO PUŁAPEK');
  assert.ok(lb.storesLeaderboard[0].efficiencyScore > olxRow.efficiencyScore + 40);

  // Marki: New Balance lub Asics na samym szczycie (100% win-rate + realne zyski!)
  assert.ok(['New Balance', 'Asics'].includes(lb.brandsLeaderboard[0].label));
  // Top combo Sklep × Marka
  assert.ok(lb.bestCombos.length >= 3);
  assert.ok(lb.bestCombos[0].label.includes('BSTN'));
});

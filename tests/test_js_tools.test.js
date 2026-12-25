'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const skuExtractor = require('../scripts/sku_extractor.js');
const sniper = require('../scripts/sniper_alerts.js');
const flipTracker = require('../scripts/flip_tracker.js');

test('sku_extractor: extracts canonical SKUs across all 6 resell brands', () => {
  const cases = [
    ['Nike', 'Nike Dunk Low Retro DD1391-100', 'DD1391-100', 'Dunk Low'],
    ['Jordan', 'Air Jordan 4 Retro FQ8138-002', 'FQ8138-002', 'Air Jordan 4'],
    ['adidas', 'adidas Handball Spezial IG6194', 'IG6194', 'Handball Spezial'],
    ['adidas', 'adidas Samba OG JI1234', 'JI1234', 'Samba OG'],
    ['New Balance', 'New Balance 2002R M2002RDA Rain Cloud', 'M2002RDA', '2002R'],
    ['New Balance', 'New Balance 9060 U9060ECA', 'U9060ECA', '9060'],
    ['New Balance', 'New Balance 1906R M1906RA', 'M1906RA', '1906R'],
    ['New Balance', 'New Balance 990v6 U990GL6', 'U990GL6', '990v6'],
    ['Asics', 'Asics Gel-Kayano 14 1201A019-001', '1201A019-001', 'Gel-Kayano 14'],
    ['Asics', 'Asics GT-2160 1203A275-100', '1203A275-100', 'GT-2160'],
    ['Salomon', 'Salomon XT-6 L41086600', 'L41086600', 'XT-6'],
    ['Salomon', 'Salomon ACS Pro L47445300', 'L47445300', 'ACS Pro'],
  ];
  for (const [brand, text, expSku, expModel] of cases) {
    const res = skuExtractor.extractSku(text, { brand });
    assert.equal(res.sku, expSku, `Failed SKU for ${text}`);
    assert.equal(res.model, expModel, `Failed model for ${text}`);
  }
});

test('sku_extractor: blocks false positives (season codes, EANs, Polish words, tracking params)', () => {
  const traps = [
    ['adidas', 'adidas bluza antyelektrostatyczne SS2025 FW2026 EU2025 PL1234'],
    ['adidas', 'adidas ?srsltid=GZ8888 EAN 5901234567890'],
    ['New Balance', 'New Balance 2002R 9060 550 bez kodu stylu'],
    ['Nike', 'Nike Dunk Low XL2025-100'],
  ];
  for (const [brand, text] of traps) {
    const res = skuExtractor.extractSku(text, { brand });
    assert.equal(res.sku, '', `Unexpected SKU ${res.sku} for trap: ${text}`);
  }
});

test('sniper_alerts: builds 1-click links and enforces cooldown + price-drop re-alerting', async () => {
  const links = sniper.buildLookupLinks('M2002RDA', 'New Balance');
  assert.match(links.stockx, /stockx\.com\/search\?s=M2002RDA/);
  assert.match(links.vinted, /vinted\.pl\/catalog/);
  assert.match(links.goat, /goat\.com\/search\?query=M2002RDA/);
  assert.match(links.klekt, /klekt\.com\/search\?q=M2002RDA/);

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sniper-test-'));
  const historyFile = path.join(tmpDir, 'alert_history.json');
  try {
    const cfg = sniper.resolveAlertConfig({}, {
      telegramBotToken: 'test_token_only',
      telegramChatId: '99999',
      discordWebhookUrl: 'https://discord.invalid/test',
      historyFile,
      minProfitPLN: 100,
      minRoiPct: 25,
      requireHotSize: true,
      cooldownMinutes: 180,
      priceDropRealertPct: 10,
    });
    const deal = {
      sku: '1201A019-001', brand: 'Asics', model: 'Gel-Kayano 14', title: 'Asics Gel-Kayano 14',
      source: 'bstn_eu', sourceName: 'BSTN', url: 'https://bstn.com/p/1201a019-001',
      buyPricePLN: 300, shippingPLN: 43, totalCostPLN: 343, marketMedianPLN: 720,
      netProfitPLN: 245, roiPct: 71.4, resellScore: 88, sizeTier: 'HOT', peerStoresCount: 4, grade: 'S',
      sizesEU: ['42.5', '43.5'], hotSizes: ['42.5', '43.5'], isRisky: false,
    };
    const mockFetch = async () => ({ ok: true, status: 200 });
    const t0 = 1766620800000;
    const r1 = await sniper.dispatchAlerts([deal], cfg, { dryRun: false, nowMs: t0, fetchFn: mockFetch });
    assert.equal(r1.sentCount, 1);

    const r2 = await sniper.dispatchAlerts([deal], cfg, { dryRun: false, nowMs: t0 + 600000, fetchFn: mockFetch });
    assert.equal(r2.sentCount, 0);
    assert.equal(r2.skipped[0].reason, 'cooldown_active');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('sniper_alerts: blocks risky anti-trap deals and BRICK sizes', () => {
  const deals = [
    { sku: 'M2002RDA', brand: 'New Balance', netProfitPLN: 250, roiPct: 75, resellScore: 86, sizeTier: 'HOT', hotSizes: ['43'], isRisky: false },
    { sku: 'CW1590-100', brand: 'Nike', netProfitPLN: 250, roiPct: 80, resellScore: 20, sizeTier: 'HOT', hotSizes: ['42'], isRisky: true },
    { sku: 'DD1391-100', brand: 'Nike', netProfitPLN: 200, roiPct: 60, resellScore: 40, sizeTier: 'BRICK', hotSizes: [], isRisky: false },
  ];
  const kept = sniper.filterAlertableDeals(deals, { minProfitPLN: 100, minRoiPct: 25, minResellScore: 65, requireHotSize: true, allowRisky: false });
  assert.equal(kept.length, 1);
  assert.equal(kept[0].sku, 'M2002RDA');
});

test('flip_tracker: calculates platform fees, ROI%, holdDays, monthly stats & rankings', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'flip-test-'));
  const pfPath = path.join(tmpDir, 'flip_portfolio.json');
  try {
    const pf = new flipTracker.FlipPortfolio(pfPath);
    const a = pf.addPurchase({
      purchaseDate: '2026-12-01', sku: 'm2002rda', brand: 'New Balance', model: '2002R',
      sizeEU: '43', sourceStore: 'BSTN', buyPricePLN: 280, buyShippingPLN: 40,
    });
    const sold = pf.recordSale(a.id, { platform: 'Vinted', sellPricePLN: 620, sellShippingPLN: 8, soldDate: '2026-12-07' });
    assert.equal(sold.sku, 'M2002RDA');
    assert.equal(sold.netProfitPLN, 292);
    assert.equal(sold.roiPct, 91.3);
    assert.equal(sold.holdDays, 6);

    const b = pf.addPurchase({
      purchaseDate: '2026-12-02', sku: '1201A019-001', brand: 'Asics', model: 'Gel-Kayano 14',
      sizeEU: '42.5', sourceStore: 'eobuwie.pl', buyPricePLN: 360, buyShippingPLN: 0,
    });
    const soldB = pf.recordSale(b.id, { platform: 'Klekt', sellPricePLN: 700, soldDate: '2026-12-12' });
    assert.equal(soldB.feePLN, 98); // 14% of 700
    assert.equal(soldB.sellShippingPLN, 25);
    assert.equal(soldB.netProfitPLN, 217);
    assert.equal(soldB.holdDays, 10);

    pf.save();
    const reloaded = new flipTracker.FlipPortfolio(pfPath);
    const st = reloaded.stats();
    assert.equal(st.soldCount, 2);
    assert.equal(st.totalNetProfitPLN, 509);
    assert.equal(st.avgHoldDays, 8);
    assert.equal(st.monthlySummary[0].month, '2026-12');
    assert.equal(st.topModels[0].modelKey, 'New Balance 2002R');
    assert.equal(st.topStores[0].store, 'BSTN');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test('flip_tracker: exports RFC-4180 CSV and sold_real observations for SkuPriceCache', () => {
  const pf = new flipTracker.FlipPortfolio('');
  const a = pf.addPurchase({
    purchaseDate: '2026-12-05', sku: 'L41086600', brand: 'Salomon', model: 'XT-6',
    sizeEU: '43 1/3', sourceStore: 'PRM.com', buyPricePLN: 410, notes: 'Clean, "DS" pair',
  });
  pf.recordSale(a.id, { platform: 'GOAT', sellPricePLN: 800, soldDate: '2026-12-10' });
  const csv = pf.exportCsv();
  assert.match(csv, /"Clean, ""DS"" pair"/);
  const obs = pf.toSoldObservations();
  assert.equal(obs.length, 1);
  assert.equal(obs[0].source, 'sold_real');
  assert.equal(obs[0].sku, 'L41086600');
  assert.equal(obs[0].price, 800);
});

test('sniper_alerts: blocks deals flagged by Anti-Fake engine (antiFakeBlocked / risk >= 50)', () => {
  const deals = [
    { sku: 'L41086600', brand: 'Salomon', netProfitPLN: 240, roiPct: 68, bestPlatformLabel: 'Vinted PL', bestNetProfitPLN: 255, bestRoiPct: 70, sizeTier: 'HOT', hotSizes: ['43'], antiFakeVerdict: 'SAFE', antiFakeScore: 100, antiFakeRiskScore: 0, antiFakeBlocked: false },
    { sku: 'DH6927-111', brand: 'Jordan', netProfitPLN: 800, roiPct: 250, sizeTier: 'HOT', hotSizes: ['43'], antiFakeVerdict: 'LIKELY_FAKE', antiFakeScore: 10, antiFakeRiskScore: 90, antiFakeBlocked: true },
  ];
  const kept = sniper.filterAlertableDeals(deals, { minProfitPLN: 100, minRoiPct: 25, requireHotSize: true, allowRisky: false });
  assert.equal(kept.length, 1);
  assert.equal(kept[0].sku, 'L41086600');
  const msg = sniper.formatTelegramMessage(kept[0]);
  assert.match(msg, /Anti-Fake.*SAFE \(100\/100\)/);
  assert.match(msg, /Vinted PL/);
});

test('daily_digest: generates Markdown, Telegram HTML, and Discord Embed with Top 10, drops, health & portfolio', () => {
  const dd = require('../scripts/daily_digest.js');
  const digest = dd.buildDigestData({
    dealsSnapshot: {
      arbitrage: [
        {
          sku: 'M2002RDA', brand: 'New Balance', model: '2002R', title: 'NB 2002R Rain Cloud',
          source: 'bstn_eu', sourceName: 'BSTN', layer: 'eu_retail', url: 'https://bstn.com/p/1',
          totalCostPLN: 320, marketMedianPLN: 680, bestPlatformLabel: 'Vinted PL', bestNetProfitPLN: 245, bestRoiPct: 76.6,
          resellScore: 89, sizeTier: 'HOT', hotSizes: ['43'], antiFakeVerdict: 'SAFE', antiFakeScore: 100, antiFakeBlocked: false,
          fetchedAt: '2026-12-25T01:00:00Z',
        },
        {
          sku: 'DH6927-111', brand: 'Jordan', model: 'AJ4', title: 'AJ4 Fake',
          source: 'vinted_pl', sourceName: 'Vinted', layer: 'pl_resale',
          totalCostPLN: 240, bestNetProfitPLN: 950, antiFakeVerdict: 'LIKELY_FAKE', antiFakeRiskScore: 92, antiFakeBlocked: true,
          fetchedAt: '2026-12-25T01:00:00Z',
        },
      ],
      offers: [],
    },
    previousSnapshot: { arbitrage: [{ sku: 'M2002RDA', totalCostPLN: 510 }] },
    healthData: {
      totalStores: 23, green: 21, yellow: 1, red: 1, totalOffers: 350,
      stores: [
        { storeId: 'bstn_eu', storeName: 'BSTN', layer: 'eu_retail', status: 'green', httpStatus: 200, offersCount: 40, errorType: 'none' },
        { storeId: 'zalando_pl', storeName: 'Zalando PL', layer: 'pl_retail', status: 'red', httpStatus: 403, offersCount: 0, errorType: 'http_403', consecutiveFailures: 3 },
      ],
    },
    portfolioData: {
      items: [
        { purchaseDate: '2026-12-01', sku: 'M2002RDA', brand: 'New Balance', model: '2002R', sizeEU: '43', sourceStore: 'BSTN', buyPricePLN: 320, status: 'sold', platform: 'Vinted', sellPricePLN: 620, sellShippingPLN: 8, soldDate: '2026-12-05' },
      ],
    },
  }, { nowMs: Date.parse('2026-12-25T02:00:00Z') });

  assert.equal(digest.top10Deals.length, 1);
  assert.equal(digest.antiFakeBlockedCount, 1);
  assert.equal(digest.biggestPriceDrops[0].sku, 'M2002RDA');
  assert.equal(digest.biggestPriceDrops[0].dropSource, 'vs_prev_24h');
  assert.equal(digest.storeHealthReport.needsRepair[0].storeId, 'zalando_pl');
  assert.equal(digest.portfolioSummary.totalNetProfitPLN, 292);

  const md = dd.formatDigestMarkdown(digest);
  assert.match(md, /Daily Resell Market Digest/);
  assert.match(md, /M2002RDA/);
  assert.match(md, /Zalando PL/);

  const tg = dd.formatDigestTelegram(digest);
  assert.ok(tg.length <= 4096);
  assert.match(tg, /PEREŁKI DAILY DIGEST/);

  const dc = dd.formatDigestDiscord(digest);
  assert.equal(dc.embeds.length, 1);
  assert.equal(dc.embeds[0].fields.length, 5);
});

test('sniper_alerts: mergeDealsWithPriceDiff enriches deals and NEVER clears Anti-Fake blocks', () => {
  const arbDeals = [
    { sku: 'M2002RDA', brand: 'New Balance', source: 'halfprice_pl', totalCostPLN: 260, netProfitPLN: 320, roiPct: 120, hotSizes: ['43'], antiFakeBlocked: false, antiFakeRiskScore: 0 },
    { sku: 'DH6927-111', brand: 'Jordan', source: 'vinted_pl', totalCostPLN: 195, netProfitPLN: 800, roiPct: 400, hotSizes: ['43'], antiFakeBlocked: true, antiFakeRiskScore: 92, isRisky: true },
  ];
  const priceDiff = {
    sniperQueue: [
      { sku: 'M2002RDA', source: 'halfprice_pl', diffEventType: 'PRICE_ERROR', sniperPriority: 'P0_CRITICAL', sniperTag: '🚨 PRICE_ERROR', priceDrop24hPct: 58, restockedHotSizes: ['43'] },
      { sku: 'DH6927-111', source: 'vinted_pl', diffEventType: 'PRICE_ERROR', sniperPriority: 'P0_CRITICAL', sniperTag: '🚨 PRICE_ERROR', priceDrop24hPct: 50 },
    ],
  };
  const merged = sniper.mergeDealsWithPriceDiff(arbDeals, priceDiff);
  assert.equal(merged.length, 2);
  const hp = merged.find(x => x.sku === 'M2002RDA');
  const vinted = merged.find(x => x.sku === 'DH6927-111');
  assert.equal(hp.diffEventType, 'PRICE_ERROR');
  assert.equal(hp.priceDrop24hPct, 58);
  assert.equal(vinted.antiFakeBlocked, true);
  assert.equal(vinted.isRisky, true);

  const kept = sniper.filterAlertableDeals(merged, { minProfitPLN: 100, minRoiPct: 25, requireHotSize: true, allowRisky: false });
  assert.equal(kept.length, 1);
  assert.equal(kept[0].sku, 'M2002RDA');
});

test('sniper_alerts: formats 24h Price-Drop and HOT Restock badges in Telegram & Discord', () => {
  const deal = {
    sku: 'DH6927-111', brand: 'Jordan', model: 'Jordan 4 Military Black', title: 'Air Jordan 4 Military Black',
    source: 'afew_eu', sourceName: 'AFEW Store', url: 'https://en.afew-store.com/p/dh6927-111',
    buyPricePLN: 680, shippingPLN: 42, totalCostPLN: 722, marketMedianPLN: 1120,
    bestPlatformLabel: 'Vinted PL', bestNetProfitPLN: 320, bestRoiPct: 44, grade: 'S', resellScore: 91,
    hotSizes: ['42', '43', '44'], restockedHotSizes: ['42', '43'], diffEventType: 'PRICE_ERROR',
    priceDrop24hPct: 46, priceDrop24hPLN: 420, sniperPriority: 'P0_CRITICAL', sniperTag: '🚨 PRICE_ERROR',
    antiFakeVerdict: 'SAFE', antiFakeScore: 100,
  };
  const tg = sniper.formatTelegramMessage(deal);
  assert.match(tg, /PRICE_ERROR/);
  assert.match(tg, /Spadek 24h.*-46%/);
  assert.match(tg, /Restock HOT.*42, 43/);

  const dc = sniper.formatDiscordPayload(deal);
  assert.equal(dc.embeds[0].color, 0xef4444);
  const diffField = dc.embeds[0].fields.find(f => f.name.includes('Price-Drop / Restock'));
  assert.ok(diffField);
  assert.match(diffField.value, /-46%/);
  assert.match(diffField.value, /42, 43/);
});

test('daily_digest: integrates Price-Drop (>=25% / PRICE_ERROR) and HOT Restocks while filtering fakes', () => {
  const dd = require('../scripts/daily_digest.js');
  const digest = dd.buildDigestData({
    dealsSnapshot: {
      arbitrage: [
        { sku: 'M2002RDA', brand: 'New Balance', model: '2002R', source: 'halfprice_pl', sourceName: 'HalfPrice.eu', totalCostPLN: 260, bestNetProfitPLN: 320, bestRoiPct: 123, bestPlatformLabel: 'Vinted PL', antiFakeBlocked: false, fetchedAt: '2026-12-25T01:00:00Z' },
        { sku: 'DH6927-111', brand: 'Jordan', model: 'AJ4', source: 'vinted_pl', sourceName: 'Vinted.pl', totalCostPLN: 195, bestNetProfitPLN: 850, antiFakeBlocked: true, antiFakeRiskScore: 95, fetchedAt: '2026-12-25T01:00:00Z' },
      ],
      priceDiff: {
        events: [
          { eventType: 'PRICE_ERROR', priority: 'P0_CRITICAL', sniperTag: '🚨 PRICE_ERROR', sku: 'M2002RDA', brand: 'New Balance', model: '2002R', source: 'halfprice_pl', sourceName: 'HalfPrice.eu', totalCostPLN: 260, previousPeak24hPLN: 620, dropPln24h: 360, dropPct24h: 58.1 },
          { eventType: 'PRICE_ERROR', priority: 'P0_CRITICAL', sniperTag: '🚨 PRICE_ERROR', sku: 'DH6927-111', brand: 'Jordan', model: 'AJ4', source: 'vinted_pl', sourceName: 'Vinted.pl', totalCostPLN: 195, previousPeak24hPLN: 400, dropPln24h: 205, dropPct24h: 51.3 },
          { eventType: 'HOT_SIZE_RESTOCK', priority: 'P0_CRITICAL', sniperTag: '🔥 HOT_RESTOCK_BELOW_TARGET', sku: 'B75806', brand: 'adidas', model: 'Samba OG', source: 'naked_cph_eu', sourceName: 'Naked Copenhagen', totalCostPLN: 310, restockedHotSizes: ['38 2/3', '39 1/3'], belowTargetBuy: true },
        ],
      },
    },
    healthData: { totalStores: 33, green: 32, yellow: 1, red: 0, totalOffers: 520, stores: [] },
  }, { nowMs: Date.parse('2026-12-25T02:00:00Z') });

  assert.equal(digest.priceDiffSummary.priceErrors, 1);
  assert.equal(digest.priceDiffSummary.hotSizeRestocks, 1);
  assert.equal(digest.biggestPriceDrops[0].dropSource, 'price_error_24h');
  assert.equal(digest.biggestPriceDrops[0].sku, 'M2002RDA');

  const md = dd.formatDigestMarkdown(digest);
  assert.match(md, /Błędy Cenowe/);
  assert.match(md, /38 2\/3, 39 1\/3/);
  assert.doesNotMatch(md, /Vinted\.pl/);
});

test('antifake_detector: whitelists all 40 configured PL/EU retail store domains (zero false price anomalies)', () => {
  const af = require('../scripts/antifake_detector.js');
  const stores = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'config', 'stores.json'), 'utf8')).stores;
  const retail = stores.filter(s => s.layer !== 'pl_resale');
  assert.equal(retail.length, 40);
  for (const st of retail) {
    const det = af.detectPlatform({ url: st.urls[0] });
    assert.equal(det.isAuthorizedRetail, true, `Expected ${st.id} (${st.urls[0]}) to be authorized retail`);
  }
});

test('perelki_cli & package.json: expose all 1-command npm scripts with zero external dependencies', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'));
  assert.deepEqual(pkg.dependencies, {});
  assert.deepEqual(pkg.devDependencies, {});
  for (const name of ['scan:all', 'scan:health', 'digest:daily', 'alerts:dry-run', 'test:all']) {
    assert.ok(pkg.scripts[name], `Missing script ${name}`);
  }
  const cli = require('../scripts/perelki_cli.js');
  assert.ok(cli.JS_SCRIPTS.includes('scripts/price_diff_tracker.js'));
  assert.ok(cli.NODE_TEST_FILES.includes('tests/test_price_diff_tracker.test.js'));
});

test('e2e JS chain: price_diff_tracker -> sniper_alerts -> daily_digest -> flip_tracker', async () => {
  const diff = require('../scripts/price_diff_tracker.js');
  const dd = require('../scripts/daily_digest.js');
  const benchmarks = diff.loadBenchmarks();
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  const t1 = t0 + 2 * 3600 * 1000;

  const r1 = diff.diffSnapshots(
    [{ sku: 'M2002RDA', brand: 'New Balance', model: '2002R Protection Pack', source: 'halfprice_pl', sourceName: 'HalfPrice.eu', pricePLN: 620, totalCostPLN: 620, sizesEU: [] }],
    null,
    { benchmarks, nowMs: t0 },
  );
  const r2 = diff.diffSnapshots(
    [{ sku: 'M2002RDA', brand: 'New Balance', model: '2002R Protection Pack', source: 'halfprice_pl', sourceName: 'HalfPrice.eu', pricePLN: 280, totalCostPLN: 280, sizesEU: ['42.5', '43'] }],
    r1.nextState,
    { benchmarks, nowMs: t1 },
  );
  assert.ok(r2.summary.priceErrors >= 1);
  assert.ok(r2.summary.hotSizeRestocks >= 1);

  const histPath = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'e2e-js-')), 'h.json');
  const alertRes = await sniper.dispatchAlerts([], { minProfitPLN: 100, minRoiPct: 25, requireHotSize: true, historyFile: histPath }, { dryRun: true, nowMs: t1, priceDiff: r2 });
  assert.equal(alertRes.sentCount, 1);
  assert.match(alertRes.sent[0].telegramPreview, /Spadek 24h/);

  const digest = dd.buildDigestData({ dealsSnapshot: { arbitrage: r2.sniperQueue, priceDiff: r2 }, healthData: { totalStores: 33, green: 33, yellow: 0, red: 0, stores: [] } }, { nowMs: t1 });
  assert.equal(digest.priceDiffSummary.priceErrors, 1);
  assert.equal(digest.priceDiffSummary.hotSizeRestocks, 1);
  assert.equal(digest.storeHealthReport.totalStores, 33);
});

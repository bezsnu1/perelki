'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const readiness = require('../scripts/live_readiness_check.js');
const hype = require('../scripts/hype_calendar.js');
const cb = require('../scripts/circuit_breaker.js');

const ROOT = path.resolve(__dirname, '..');

function withTmpDir(fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-w7-'));
  try {
    return fn(dir);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// ============================================================================
// 1. LIVE READINESS SWITCHBOARD (`scripts/live_readiness_check.js`)
// ============================================================================

test('LiveReadiness: GO when .env has valid Telegram/Discord, FX & thresholds, and NEVER leaks raw secrets', async () => {
  await withTmpDir(async (dir) => {
    const fakeToken = ['987654321', 'TestBotTokenValueForUnitTestOnly12345'].join(':');
    const fakeWebhook = ['https://discord.com', 'api', 'webhooks', '123456789012345678', 'TestWebhookSecretPartForUnitTestOnly99'].join('/');
    const envPath = path.join(dir, '.env');
    fs.writeFileSync(
      envPath,
      [
        `TELEGRAM_BOT_TOKEN=${fakeToken}`,
        'TELEGRAM_CHAT_ID=-1001234567890',
        `DISCORD_WEBHOOK_URL=${fakeWebhook}`,
        'FX_EUR_PLN=4.30',
        'FX_GBP_PLN=5.05',
        'FX_USD_PLN=4.00',
        'SNIPER_MIN_PROFIT_PLN=100',
        'SNIPER_MIN_ROI_PCT=25',
        'SNIPER_MIN_RESELL_SCORE=65',
        'ENABLED_BRANDS=Nike,Jordan,adidas,New Balance,Asics,Salomon',
      ].join('\n'),
      'utf8',
    );

    const report = await readiness.runLiveReadinessCheck({
      envPath,
      baseEnv: {},
      cbPath: path.join(dir, 'nonexistent_cb.json'),
      dealsPath: path.join(dir, 'nonexistent_deals.json'),
    });

    assert.equal(report.verdict, 'GO');
    assert.equal(report.go, true);
    assert.equal(report.summary.fail, 0);
    assert.equal(report.summary.warn, 0);
    assert.equal(report.summary.pass, 5);

    // Zero raw secret leakage in JSON or formatted report!
    const serialized = JSON.stringify(report) + '\n' + readiness.formatReadinessReport(report);
    assert.equal(serialized.includes(fakeToken), false, 'Raw Telegram token must NEVER appear in readiness output');
    assert.equal(serialized.includes(fakeWebhook), false, 'Raw Discord webhook must NEVER appear in readiness output');
    assert.match(serialized, /SET \(masked/);

    const sniperCheck = report.checks.find((c) => c.id === 'sniper_dry_run');
    assert.equal(sniperCheck.status, 'PASS');
    assert.equal(sniperCheck.details.dryRun, true);
    assert.match(sniperCheck.details.telegramHtml, /M2002RDA/);
    assert.ok(sniperCheck.details.discordEmbed.title.includes('New Balance'));
  });
});

test('LiveReadiness: GO_WITH_WARNINGS when .env missing in normal mode, NO-GO in --strict mode', async () => {
  await withTmpDir(async (dir) => {
    const normal = await readiness.runLiveReadinessCheck({
      envPath: path.join(dir, 'missing.env'),
      baseEnv: {},
      cbPath: path.join(dir, 'missing_cb.json'),
      dealsPath: path.join(dir, 'missing_deals.json'),
      strict: false,
    });
    assert.equal(normal.verdict, 'GO_WITH_WARNINGS');
    assert.equal(normal.go, true);

    const strict = await readiness.runLiveReadinessCheck({
      envPath: path.join(dir, 'missing.env'),
      baseEnv: {},
      cbPath: path.join(dir, 'missing_cb.json'),
      dealsPath: path.join(dir, 'missing_deals.json'),
      strict: true,
    });
    assert.equal(strict.verdict, 'NO-GO');
    assert.equal(strict.go, false);
  });
});

test('LiveReadiness: NO-GO on half-configured Telegram, malformed Discord URL, or typo FX rate (430 instead of 4.30)', async () => {
  await withTmpDir(async (dir) => {
    const partialTok = ['123456789', 'OnlyTokenNoChatIdHere123456789012345'].join(':');
    const envPath = path.join(dir, '.env');
    fs.writeFileSync(
      envPath,
      [
        `TELEGRAM_BOT_TOKEN=${partialTok}`,
        'DISCORD_WEBHOOK_URL=http://insecure.example.com/hook',
        'FX_EUR_PLN=430',
      ].join('\n'),
      'utf8',
    );
    const report = await readiness.runLiveReadinessCheck({
      envPath,
      baseEnv: {},
      cbPath: path.join(dir, 'missing_cb.json'),
      dealsPath: path.join(dir, 'missing_deals.json'),
    });
    assert.equal(report.verdict, 'NO-GO');
    const envCheck = report.checks.find((c) => c.id === 'env');
    assert.equal(envCheck.status, 'FAIL');
    assert.ok(envCheck.errors.some((e) => /Telegram częściowo/.test(e)));
    assert.ok(envCheck.errors.some((e) => /DISCORD_WEBHOOK_URL/.test(e)));
    assert.ok(envCheck.errors.some((e) => /FX_EUR_PLN/.test(e)));
  });
});

test('LiveReadiness: NO-GO when Circuit Breaker detects mass outage (>=65% stores OPEN)', async () => {
  await withTmpDir(async (dir) => {
    const cbPath = path.join(dir, 'mass_cb.json');
    const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'config', 'stores.json'), 'utf8'));
    const store = new cb.CircuitBreakerStore(cbPath);
    const outcomes = cfg.stores.slice(0, 30).map((s) => ({
      storeId: s.id,
      status: 'red',
      httpStatus: 403,
      errorType: 'http_403',
    }));
    const now = Date.now();
    store.recordBatch(outcomes, { nowMs: now, totalConfigured: cfg.stores.length });
    store.recordBatch(outcomes, { nowMs: now + 1000, totalConfigured: cfg.stores.length });
    store.save();

    const report = await readiness.runLiveReadinessCheck({
      envPath: path.join(dir, 'missing.env'),
      baseEnv: {},
      cbPath,
      dealsPath: path.join(dir, 'missing_deals.json'),
    });
    assert.equal(report.verdict, 'NO-GO');
    const cbCheck = report.checks.find((c) => c.id === 'circuit_breaker');
    assert.equal(cbCheck.status, 'FAIL');
    assert.equal(cbCheck.details.massOutageDetected, true);
  });
});

test('LiveReadiness: NO-GO when stores.json is broken or has invalid URLs/duplicate IDs', async () => {
  await withTmpDir(async (dir) => {
    const badCfg = path.join(dir, 'bad_stores.json');
    fs.writeFileSync(
      badCfg,
      JSON.stringify({
        stores: [
          { id: 'dup', name: 'A', adapter: 'a', extraction: 'html', layer: 'pl_retail', currency: 'PLN', rateLimitMs: 100, shippingCost: 0, urls: ['http://not-https.example.com'] },
          { id: 'dup', name: 'B', adapter: 'b', extraction: 'html', layer: 'invalid_layer', currency: 'XYZ', rateLimitMs: -5, shippingCost: -1, urls: [] },
        ],
      }),
      'utf8',
    );
    const chk = readiness.checkStoresConfig({ configPath: badCfg });
    assert.equal(chk.status, 'FAIL');
    assert.ok(chk.errors.length >= 5);
  });
});

test('LiveReadiness: dry-run uses real deals file when present and never mutates alert history', async () => {
  await withTmpDir(async (dir) => {
    const dealsPath = path.join(dir, 'deals.json');
    fs.writeFileSync(
      dealsPath,
      JSON.stringify({
        arbitrage: [
          {
            sku: '1201A019-108',
            brand: 'Asics',
            model: 'Gel-Kayano 14 Cream Black',
            title: 'Asics Gel-Kayano 14 1201A019-108',
            source: 'afew_eu',
            sourceName: 'AFEW Store (DE)',
            url: 'https://en.afew-store.com/products/asics-1201a019-108',
            buyPricePLN: 420,
            shippingPLN: 0,
            totalCostPLN: 420,
            marketMedianPLN: 760,
            netProfitPLN: 245,
            bestNetProfitPLN: 245,
            roiPct: 58.3,
            bestRoiPct: 58.3,
            bestPlatformLabel: 'Vinted PL',
            grade: 'S',
            resellScore: 88,
            sizeTier: 'HOT',
            hotSizes: ['42.5', '43.5'],
            sizesEU: ['42.5', '43.5'],
            antiFakeVerdict: 'SAFE',
            antiFakeScore: 95,
            antiFakeBlocked: false,
            isRisky: false,
          },
        ],
      }),
      'utf8',
    );
    const preview = await readiness.generateSniperDryRunPreview({ dealsPath, resolvedEnv: {} });
    assert.equal(preview.status, 'PASS');
    assert.equal(preview.details.syntheticSample, false);
    assert.equal(preview.details.previewSku, '1201A019-108');
    assert.match(preview.details.telegramHtml, /1201A019-108/);
  });
});

test('LiveReadiness CLI: `--json` and `--help` work cleanly on repository defaults', () => {
  const helpOut = execFileSync('node', ['scripts/live_readiness_check.js', '--help'], { cwd: ROOT, encoding: 'utf8' });
  assert.match(helpOut, /Live Readiness Switchboard/);

  const jsonOut = execFileSync('node', ['scripts/live_readiness_check.js', '--json'], { cwd: ROOT, encoding: 'utf8' });
  const parsed = JSON.parse(jsonOut);
  assert.equal(parsed.go, true);
  assert.equal(parsed.checks.find((c) => c.id === 'stores').details.total, 43);
  assert.equal(parsed.checks.find((c) => c.id === 'core_data').details.benchmarkCount, 150);
});

// ============================================================================
// 2. SEASONAL HYPE CALENDAR & EU SIZE-VALUE HEATMAP (`scripts/hype_calendar.js`)
// ============================================================================

test('HypeCalendar: covers all 10 core silhouettes across all 6 supported brands', () => {
  assert.equal(hype.SILHOUETTES.length, 10);
  const brands = new Set(hype.SILHOUETTES.map((s) => s.brand));
  for (const b of ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon']) {
    assert.ok(brands.has(b), `Missing brand ${b} in HypeCalendar`);
  }
  for (const s of hype.SILHOUETTES) {
    assert.equal(s.monthlyDemand.length, 12);
    assert.ok(s.monthlyDemand.every((v) => v >= 40 && v <= 100));
  }
});

test('HypeCalendar: Q2 Spring peak identifies Samba OG & Asics Kayano 14 as PEAK_SELL while flagging Salomon XT-6 for summer ACCUMULATE', () => {
  const q2 = hype.getSeasonalSnapshot({ month: 5 }); // Maj
  assert.equal(q2.activeQuarter, 'Q2');
  const samba = q2.quarterlyMatrix.find((r) => r.id === 'adidas_terrace');
  const kayano = q2.quarterlyMatrix.find((r) => r.id === 'asics_kayano14');
  const salomon = q2.quarterlyMatrix.find((r) => r.id === 'salomon_xt6');

  assert.equal(samba.action.code, 'PEAK_SELL');
  assert.equal(kayano.action.code, 'PEAK_SELL');
  assert.equal(salomon.action.code, 'ACCUMULATE');
  assert.ok(salomon.upcomingUplift >= 10);
  assert.ok(q2.accumulateNow.some((r) => r.id === 'salomon_xt6'));
});

test('HypeCalendar: Q3 Back-to-School (September) peaks NB 9060, Campus 00s, Dunk Low, NB 2002R & AJ4', () => {
  const sep = hype.getSeasonalSnapshot({ month: 9 });
  assert.equal(sep.activeQuarter, 'Q3');
  for (const id of ['nb_9060', 'adidas_campus', 'nike_dunk_low', 'nb_2002r', 'jordan_4']) {
    const row = sep.quarterlyMatrix.find((r) => r.id === id);
    assert.equal(row.action.code, 'PEAK_SELL', `Expected ${id} to be PEAK_SELL in September`);
    assert.ok(row.currentDemand >= 93);
  }
});

test('HypeCalendar: Q4 Winter/Gifts (November/December) peaks Salomon XT-6 & AJ4 while flagging Asics Kayano 14 / NB 1906R as winter dip', () => {
  const nov = hype.getSeasonalSnapshot({ month: 11 });
  assert.equal(nov.activeQuarter, 'Q4');
  const xt6 = nov.quarterlyMatrix.find((r) => r.id === 'salomon_xt6');
  const aj4 = nov.quarterlyMatrix.find((r) => r.id === 'jordan_4');
  const kayano = nov.quarterlyMatrix.find((r) => r.id === 'asics_kayano14');
  assert.equal(xt6.action.code, 'PEAK_SELL');
  assert.equal(aj4.action.code, 'PEAK_SELL');
  assert.ok(xt6.currentDemand > kayano.currentDemand + 20);
});

test('HypeCalendar: EU Size-Value Heatmap accurately differentiates WMNS terrace (37.5-40 HOT) vs Mens street (42.5-44 HOT) and penalizes BRICK (48.5)', () => {
  const sambaHm = hype.getSizeValueHeatmap('adidas_terrace');
  const aj1Hm = hype.getSizeValueHeatmap('jordan_1');

  const samba38 = sambaHm.cells.find((c) => c.sizeEu === '38');
  const samba485 = sambaHm.cells.find((c) => c.sizeEu === '48.5');
  assert.equal(samba38.tier, 'HOT');
  assert.equal(samba485.tier, 'BRICK');
  assert.ok(samba38.valueMultiplier > samba485.valueMultiplier + 0.30);
  assert.ok(samba38.estSellDays < samba485.estSellDays);

  const aj1_43 = aj1Hm.cells.find((c) => c.sizeEu === '43');
  const aj1_36 = aj1Hm.cells.find((c) => c.sizeEu === '36');
  assert.equal(aj1_43.tier, 'HOT');
  assert.equal(aj1_36.tier, 'BRICK');
  assert.ok(aj1_43.liquidityScore > 90);
});

test('HypeCalendar: evaluateSeasonalTiming projects combined seasonal × EU size multiplier and normalizes adidas fractional EU sizes (42 2/3)', () => {
  const hotPeak = hype.evaluateSeasonalTiming({
    silhouette: 'salomon_xt6',
    sizeEu: '42 2/3',
    month: 11,
    baseResalePln: 750,
  });
  const brickOff = hype.evaluateSeasonalTiming({
    silhouette: 'salomon_xt6',
    sizeEu: '48.5',
    month: 6,
    baseResalePln: 750,
  });
  assert.equal(hotPeak.sizeTier, 'HOT');
  assert.equal(brickOff.sizeTier, 'BRICK');
  assert.ok(hotPeak.projectedResalePln > 850, `Expected strong Q4 HOT resale projection, got ${hotPeak.projectedResalePln}`);
  assert.ok(hotPeak.projectedResalePln > brickOff.projectedResalePln + 300);
});

test('HypeCalendar CLI: `--json` and Markdown output work cleanly', () => {
  const jsonOut = execFileSync('node', ['scripts/hype_calendar.js', '--quarter', 'Q3', '--silhouette', 'nb_9060', '--json'], { cwd: ROOT, encoding: 'utf8' });
  const parsed = JSON.parse(jsonOut);
  assert.equal(parsed.snapshot.activeQuarter, 'Q3');
  assert.equal(parsed.heatmap.silhouetteId, 'nb_9060');

  const mdOut = execFileSync('node', ['scripts/hype_calendar.js', '--month', '5', '--silhouette', 'asics_kayano14'], { cwd: ROOT, encoding: 'utf8' });
  assert.match(mdOut, /Seasonal Hype Calendar/);
  assert.match(mdOut, /Asics Gel-Kayano 14/);
});

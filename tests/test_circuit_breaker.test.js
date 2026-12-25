'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const cb = require('../scripts/circuit_breaker.js');
const dd = require('../scripts/daily_digest.js');

const ROOT = path.resolve(__dirname, '..');

function tmpStatePath(name = 'cb.json') {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-cb-'));
  return path.join(dir, name);
}

test('CircuitBreaker: trips OPEN per error category threshold (403=2, 429=2, timeout=3, zero_offers=4) without premature trips', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');

  // 1x 403 does NOT trip yet
  let d = store.recordOutcome({ storeId: 'zalando_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 });
  assert.equal(d.state, cb.STATES.CLOSED);
  assert.equal(d.allow, true);

  // 2x 403 trips OPEN for 60 min
  d = store.recordOutcome({ storeId: 'zalando_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 + 60000 });
  assert.equal(d.state, cb.STATES.OPEN);
  assert.equal(d.allow, false);
  assert.equal(d.remainingMin, 60);
  assert.equal(d.tripCount, 1);

  // 2x 429 trips OPEN for 45 min
  store.recordOutcome({ storeId: 'bstn_eu', status: 'red', httpStatus: 429, errorType: 'http_429' }, { nowMs: t0 });
  const d429 = store.recordOutcome({ storeId: 'bstn_eu', status: 'red', httpStatus: 429, errorType: 'http_429' }, { nowMs: t0 + 60000 });
  assert.equal(d429.state, cb.STATES.OPEN);
  assert.equal(d429.remainingMin, 45);

  // timeout needs 3 consecutive failures -> 30 min cooldown
  store.recordOutcome({ storeId: 'svd_eu', status: 'red', httpStatus: 0, errorType: 'timeout' }, { nowMs: t0 });
  const dT2 = store.recordOutcome({ storeId: 'svd_eu', status: 'red', httpStatus: 0, errorType: 'timeout' }, { nowMs: t0 + 1000 });
  assert.equal(dT2.state, cb.STATES.CLOSED);
  const dT3 = store.recordOutcome({ storeId: 'svd_eu', status: 'red', httpStatus: 0, errorType: 'timeout' }, { nowMs: t0 + 2000 });
  assert.equal(dT3.state, cb.STATES.OPEN);
  assert.equal(dT3.remainingMin, 30);

  // zero_offers needs 4 consecutive failures -> 90 min cooldown
  for (let i = 0; i < 3; i++) {
    const z = store.recordOutcome({ storeId: 'worldbox_pl', status: 'yellow', httpStatus: 200, offersCount: 0, errorType: 'zero_offers' }, { nowMs: t0 + i * 1000 });
    assert.equal(z.state, cb.STATES.CLOSED);
  }
  const z4 = store.recordOutcome({ storeId: 'worldbox_pl', status: 'red', httpStatus: 200, offersCount: 0, errorType: 'zero_offers' }, { nowMs: t0 + 4000 });
  assert.equal(z4.state, cb.STATES.OPEN);
  assert.equal(z4.remainingMin, 90);
});

test('CircuitBreaker: exponential cooldown backoff (60m -> 120m -> 240m -> 360m cap) on repeated HALF_OPEN probe failures', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  let t = Date.parse('2026-12-25T00:00:00Z');

  // Initial trip #1 -> 60m
  store.recordOutcome({ storeId: 'sportano_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t });
  let d = store.recordOutcome({ storeId: 'sportano_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t + 1000 });
  assert.equal(d.remainingMin, 60);
  assert.equal(d.tripCount, 1);

  // Wait 61m -> HALF_OPEN -> probe fails -> trip #2 -> 120m
  t += 61 * 60000;
  assert.equal(store.shouldScanStore('sportano_pl', { nowMs: t }).state, cb.STATES.HALF_OPEN);
  d = store.recordOutcome({ storeId: 'sportano_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t });
  assert.equal(d.state, cb.STATES.OPEN);
  assert.equal(d.tripCount, 2);
  assert.equal(d.remainingMin, 120);

  // Wait 121m -> probe fails -> trip #3 -> 240m
  t += 121 * 60000;
  d = store.recordOutcome({ storeId: 'sportano_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t });
  assert.equal(d.tripCount, 3);
  assert.equal(d.remainingMin, 240);

  // Wait 241m -> probe fails -> trip #4 -> capped at 360m (6h)
  t += 241 * 60000;
  d = store.recordOutcome({ storeId: 'sportano_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t });
  assert.equal(d.tripCount, 4);
  assert.equal(d.remainingMin, 360);
});

test('CircuitBreaker: full OPEN -> HALF_OPEN -> CLOSED auto-recovery when probe succeeds', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');

  store.recordOutcome({ storeId: 'nike_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 });
  store.recordOutcome({ storeId: 'nike_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 + 1000 });
  assert.equal(store.shouldScanStore('nike_pl', { nowMs: t0 + 10 * 60000 }).allow, false);

  // After 61 min -> HALF_OPEN probe allowed
  const tProbe = t0 + 61 * 60000;
  const probeDec = store.shouldScanStore('nike_pl', { nowMs: tProbe });
  assert.equal(probeDec.allow, true);
  assert.equal(probeDec.isProbe, true);
  assert.equal(probeDec.state, cb.STATES.HALF_OPEN);

  // Probe succeeds -> instant recovery to CLOSED with reset counters
  const okDec = store.recordOutcome({ storeId: 'nike_pl', status: 'green', httpStatus: 200, offersCount: 15, errorType: 'none' }, { nowMs: tProbe });
  assert.equal(okDec.state, cb.STATES.CLOSED);
  assert.equal(okDec.allow, true);
  assert.equal(okDec.consecutiveFailures, 0);
  assert.equal(okDec.tripCount, 0);
});

test('CircuitBreaker: partitionStores isolates broken stores so remaining 41 stores proceed unblocked', () => {
  const storesCfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'config', 'stores.json'), 'utf8')).stores;
  const all43 = storesCfg.map(s => s.id);
  assert.equal(all43.length, 43);

  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  store.forceOpen('sportano_pl', { errorType: 'http_403', cooldownMinutes: 60, nowMs: t0 });
  store.forceOpen('zalando_pl', { errorType: 'http_429', cooldownMinutes: 10, nowMs: t0 });

  // At t0 + 20m: sportano_pl is OPEN (skipped), zalando_pl is HALF_OPEN (probe), other 41 are ACTIVE!
  const part = store.partitionStores(all43, { nowMs: t0 + 20 * 60000, recordSkips: true });
  assert.deepEqual(part.skipped, ['sportano_pl']);
  assert.deepEqual(part.probes, ['zalando_pl']);
  assert.equal(part.active.length, 41);
  assert.equal(part.summary.open, 1);
  assert.equal(part.summary.halfOpen, 1);
  assert.equal(part.summary.massOutageDetected, false);
});

test('CircuitBreaker: detects massOutageDetected when >=65% of stores trip simultaneously', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  for (let i = 1; i <= 23; i++) {
    store.forceOpen(`store_${i}`, { errorType: 'network_error', cooldownMinutes: 30, nowMs: t0 });
  }
  const sum = store.summary({ nowMs: t0, totalConfigured: 33 });
  assert.equal(sum.open, 23);
  assert.equal(sum.massOutageDetected, true);
});

test('CircuitBreaker: partial success with real offers does NOT trip breaker', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  store.recordOutcome({ storeId: 'eobuwie_pl', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 });
  const d = store.recordOutcome({ storeId: 'eobuwie_pl', status: 'yellow', httpStatus: 200, offersCount: 12, errorType: 'timeout', urlsOk: 1 }, { nowMs: t0 + 1000 });
  assert.equal(d.state, cb.STATES.CLOSED);
  assert.equal(d.consecutiveFailures, 0);
});

test('CircuitBreaker: atomic save & reload preserves state, tripCount, and totalSkippedScans', () => {
  const filePath = tmpStatePath('persist_cb.json');
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  const s1 = new cb.CircuitBreakerStore(filePath);
  s1.forceOpen('footlocker_eu', { errorType: 'blocked', cooldownMinutes: 60, nowMs: t0 });
  s1.shouldScanStore('footlocker_eu', { nowMs: t0 + 5 * 60000, recordSkip: true });
  s1.shouldScanStore('footlocker_eu', { nowMs: t0 + 10 * 60000, recordSkip: true });
  s1.save(t0 + 10 * 60000);

  const s2 = new cb.CircuitBreakerStore(filePath);
  const dec = s2.shouldScanStore('footlocker_eu', { nowMs: t0 + 15 * 60000 });
  assert.equal(dec.state, cb.STATES.OPEN);
  assert.equal(dec.remainingMin, 45);
  assert.equal(s2.summary({ nowMs: t0 + 15 * 60000 }).totalSkippedScans, 2);
});

test('CircuitBreaker: forceOpen, resetStore, and resetAll operator controls work cleanly', () => {
  const store = new cb.CircuitBreakerStore(tmpStatePath());
  const t0 = Date.parse('2026-12-25T00:00:00Z');
  store.forceOpen('asos_eu', { errorType: 'http_403', cooldownMinutes: 60, nowMs: t0 });
  store.forceOpen('sns_eu', { errorType: 'http_429', cooldownMinutes: 45, nowMs: t0 });
  assert.equal(store.summary({ nowMs: t0 }).open, 2);

  store.resetStore('asos_eu');
  assert.equal(store.shouldScanStore('asos_eu', { nowMs: t0 }).state, cb.STATES.CLOSED);
  assert.equal(store.shouldScanStore('sns_eu', { nowMs: t0 }).state, cb.STATES.OPEN);

  store.resetAll();
  assert.equal(store.summary({ nowMs: t0 }).open, 0);
});

test('CircuitBreaker: normalizeErrorType maps HTTP status codes and anti-bot markers accurately', () => {
  assert.equal(cb.normalizeErrorType('', 403), 'http_403');
  assert.equal(cb.normalizeErrorType('cloudflare_challenge', 503), 'blocked');
  assert.equal(cb.normalizeErrorType('', 429), 'http_429');
  assert.equal(cb.normalizeErrorType('timed_out', 0), 'timeout');
  assert.equal(cb.normalizeErrorType('', 502), 'http_5xx');
  assert.equal(cb.normalizeErrorType('zero_offers', 200), 'zero_offers');
});

test('CircuitBreaker CLI: trip, status --json, reset --store, and --help work end-to-end', () => {
  const filePath = tmpStatePath('cli_cb.json');
  const helpOut = execFileSync('node', ['scripts/circuit_breaker.js', '--help'], { cwd: ROOT, encoding: 'utf8' });
  assert.match(helpOut, /Circuit Breaker CLI/);

  execFileSync('node', ['scripts/circuit_breaker.js', 'trip', '--store', 'sportano_pl', '--error', 'http_403', '--minutes', '60', '--state', filePath], { cwd: ROOT, encoding: 'utf8' });
  const statusJson = JSON.parse(execFileSync('node', ['scripts/circuit_breaker.js', 'status', '--state', filePath, '--json'], { cwd: ROOT, encoding: 'utf8' }));
  assert.equal(statusJson.open, 1);
  assert.equal(statusJson.openStores[0].storeId, 'sportano_pl');

  execFileSync('node', ['scripts/circuit_breaker.js', 'reset', '--store', 'sportano_pl', '--state', filePath], { cwd: ROOT, encoding: 'utf8' });
  const afterReset = JSON.parse(execFileSync('node', ['scripts/circuit_breaker.js', 'status', '--state', filePath, '--json'], { cwd: ROOT, encoding: 'utf8' }));
  assert.equal(afterReset.open, 0);
});

test('DailyDigest: renders Circuit Breaker cooldown count & Polish hint cleanly', () => {
  const digest = dd.buildDigestData({
    dealsSnapshot: { arbitrage: [], offers: [] },
    healthData: {
      totalStores: 33, green: 31, yellow: 1, red: 1, circuitOpen: 1, totalOffers: 420,
      stores: [
        { storeId: 'sportano_pl', storeName: 'Sportano.pl', layer: 'pl_retail', status: 'yellow', circuitState: 'open', cooldownRemainingMin: 55, httpStatus: 403, errorType: 'circuit_open', consecutiveFailures: 2, skippedByCircuit: true },
        { storeId: 'worldbox_pl', storeName: 'Worldbox', layer: 'pl_retail', status: 'red', circuitState: 'closed', httpStatus: 500, errorType: 'http_5xx', consecutiveFailures: 1 },
      ],
    },
  });
  assert.equal(digest.storeHealthReport.circuitOpen, 1);
  assert.match(dd.ERROR_HINTS_PL.circuit_open, /Circuit Breaker/);
  const md = dd.formatDigestMarkdown(digest);
  assert.match(md, /Circuit Breaker Cooldown.*1/);
  assert.match(md, /cooldown 55 min/);
});

test('Wave 6 JS modules compose cleanly: resell_tax_pl + import_cost_calc + store_leaderboard + circuit_breaker', () => {
  const tax = require('../scripts/resell_tax_pl.js');
  const imp = require('../scripts/import_cost_calc.js');
  const lb = require('../scripts/store_leaderboard.js');

  const cmp = imp.compareImportOffers([
    { store: 'footpatrol_uk', priceNative: 135 },
    { store: 'bstn_eu', priceNative: 155 },
  ], { salePricePln: 1050, category: 'footwear', sellPlatform: 'vinted', taxMode: 'ryczalt_3' });
  assert.equal(cmp.bestOffer.importCost.storeId, 'bstn_eu');
  assert.equal(cmp.bestOffer.profitable, true);

  const soldItems = [
    { purchaseDate: '2026-01-10', soldDate: '2026-01-15', sku: 'M2002RDA', brand: 'New Balance', model: '2002R', source: 'bstn_eu', sourceStore: 'BSTN', buyPricePLN: 666, sellPricePLN: 1050, platform: 'Vinted', status: 'sold' },
  ];
  const ledger = tax.analyzeResellerFinances(soldItems, { year: 2026 });
  assert.equal(ledger.ndgStatus.limitMode, 'quarterly');
  assert.equal(ledger.ndgStatus.alert.level, 'OK');
  assert.equal(ledger.annualSummary.salesCount, 1);
  assert.ok(tax.exportSalesLedgerCsv(soldItems, { year: 2026 }).startsWith('\uFEFF'));

  const board = lb.buildLeaderboard({
    deals: [{ sku: 'M2002RDA', brand: 'New Balance', source: 'bstn_eu', sourceName: 'BSTN', netProfitPLN: 280, roiPct: 42, antiFakeBlocked: false, isRisky: false, sizeTier: 'HOT' }],
    portfolio: soldItems,
  });
  assert.ok(board.storesLeaderboard.length >= 1);
  assert.equal(board.storesLeaderboard[0].label, 'BSTN');
});

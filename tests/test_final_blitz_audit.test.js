'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');

const smoke = require('../scripts/store_smoke_matrix.js');
const cc = require('../scripts/command_center_server.js');
const vault = require('../scripts/vault_backup.js');
const flip = require('../scripts/flip_tracker.js');
const tax = require('../scripts/resell_tax_pl.js');
const imp = require('../scripts/import_cost_calc.js');
const fees = require('../scripts/platform_fees.js');
const hold = require('../scripts/hold_vs_flip_advisor.js');
const alloc = require('../scripts/capital_allocator.js');
const movers = require('../scripts/market_movers.js');
const sizing = require('../scripts/brand_size_matrix.js');
const hype = require('../scripts/hype_calendar.js');
const cb = require('../scripts/circuit_breaker.js');
const diff = require('../scripts/price_diff_tracker.js');
const gate = require('../scripts/release_gate.js');
const readiness = require('../scripts/live_readiness_check.js');

function withTmpDir(fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-blitz-'));
  const cleanup = () => fs.rmSync(dir, { recursive: true, force: true });
  try {
    const res = fn(dir);
    if (res && typeof res.then === 'function') {
      return res.finally(cleanup);
    }
    cleanup();
    return res;
  } catch (err) {
    cleanup();
    throw err;
  }
}

function httpRequest(port, reqPath, { method = 'GET', headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: '127.0.0.1',
      port,
      path: reqPath,
      method,
      headers,
    }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (c) => { body += c; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body }));
    });
    req.on('error', reject);
    req.end();
  });
}

// =========================================================================
// GROUP A: SECURITY & 43-STORE HARDENING (Auditor #1)
// =========================================================================

test('Blitz Security: redactProxyUrl fails closed on special chars, queries & malformed URLs', () => {
  // Password containing '@' and query params
  const r1 = smoke.redactProxyUrl('http://alice:p@ss!word#1@proxy.example:8080/path?token=abc');
  assert.ok(!r1.includes('alice'));
  assert.ok(!r1.includes('word'));
  assert.ok(!r1.includes('token=abc'));
  assert.ok(r1.includes('***:***'));
  assert.ok(r1.includes('proxy.example:8080'));

  // Missing scheme or invalid scheme fails closed (never echoes raw creds)
  const r2 = smoke.redactProxyUrl('user:supersecret@10.0.0.1:8080');
  assert.ok(!r2.includes('supersecret'));
  const r3 = smoke.redactProxyUrl('ftp://u:secretpass@host.example:21');
  assert.ok(!r3.includes('secretpass'));
});

test('Blitz Security: isSafePublicProbeUrl blocks SSRF (HTTP, localhost, loopback, link-local, RFC1918, IPv6)', () => {
  assert.equal(smoke.isSafePublicProbeUrl('https://www.bstn.com/eu_pl/p/sale').ok, true);
  assert.equal(smoke.isSafePublicProbeUrl('http://www.bstn.com/eu_pl/p/sale').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://127.0.0.1/admin').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://localhost:8080/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://169.254.169.254/latest/meta-data/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://10.0.0.5/internal').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://192.168.1.1/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://172.16.0.1/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://[::1]/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('https://[fe80::1]/').ok, false);
  assert.equal(smoke.isSafePublicProbeUrl('javascript:alert(1)').ok, false);
});

test('Blitz Security: Command Center blocks DNS rebinding Host, cross-site Sec-Fetch-Site, invalid numeric params & serves /api/smoke-matrix', async () => {
  await withTmpDir(async (dir) => {
    const outDir = path.join(dir, 'cc_out');
    const server = cc.createCommandCenterServer({
      outDir,
      cbPath: path.join(dir, 'cb.json'),
      forceRebuild: true,
    });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const { port } = server.address();
    try {
      // DNS rebinding Host header rejected with 403
      const rRebind = await httpRequest(port, '/api/status', { headers: { Host: 'evil.attacker.com:4343' } });
      assert.equal(rRebind.status, 403);

      // Cross-site Sec-Fetch-Site blocked on API
      const rCross = await httpRequest(port, '/api/status', { headers: { 'Sec-Fetch-Site': 'cross-site' } });
      assert.equal(rCross.status, 403);

      // Invalid numeric query params return 400 (never silently NaN)
      const rBadNum = await httpRequest(port, '/api/capital-allocator?budget=notanumber');
      assert.equal(rBadNum.status, 400);

      // /api/smoke-matrix returns all 43 stores in dry-run (0 network calls)
      const rSmoke = await httpRequest(port, '/api/smoke-matrix?tier=1');
      assert.equal(rSmoke.status, 200);
      const sm = JSON.parse(rSmoke.body);
      assert.equal(sm.ok, true);
      assert.equal(sm.report.mode, 'dry-run');
      assert.equal(sm.report.summary.totalCatalogStores, 43);
      assert.equal(sm.report.results.length, 20);
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  });
});

test('Blitz Security: ensureCommandCenterBuild safely handles $-patterns (no String.replace breakout)', () => {
  withTmpDir((dir) => {
    const dealsPath = path.join(dir, 'deals.json');
    fs.writeFileSync(dealsPath, JSON.stringify({
      offers: [{ title: "Nike Dunk $' $` $$ Test", pricePLN: 300, source: 'nike_pl', url: 'https://nike.com/x' }],
      arbitrage: [{ sku: 'DD1391-100', title: "Nike Dunk $' $` $$ Test", pricePLN: 300, totalCostPLN: 300, netProfitPLN: 120, source: 'nike_pl', url: 'https://nike.com/x' }],
    }), 'utf8');
    const outDir = path.join(dir, 'build');
    cc.ensureCommandCenterBuild({ outDir, snapshotOptions: { dealsPath }, forceRebuild: true });
    const html = fs.readFileSync(path.join(outDir, 'index.html'), 'utf8');
    assert.ok(html.includes("Nike Dunk $' $` $$ Test"));
    // HTML document must still terminate cleanly with single </html> (no $' template tail duplication!)
    assert.equal((html.match(/<\/html>/gi) || []).length, 1);
  });
});

test('Blitz Security: vault_backup rejects symlinks and detects backupRelativePath/jsonValid tampering', () => {
  withTmpDir((dir) => {
    const dataDir = path.join(dir, 'data');
    fs.mkdirSync(dataDir, { recursive: true });
    const targetFile = path.join(dataDir, 'flip_portfolio.json');
    fs.writeFileSync(targetFile, JSON.stringify({ flips: [{ id: 1 }] }), 'utf8');

    const backupOut = path.join(dir, 'backups');
    const created = vault.createBackup({
      rootDir: dir,
      backupDir: backupOut,
      targets: ['data/flip_portfolio.json'],
    });
    assert.equal(created.ok, true);
    assert.ok(created.snapshotDir);

    const v1 = vault.verifyBackup(created.snapshotDir);
    assert.equal(v1.ok, true);

    // Tamper backupRelativePath in manifest -> bundleSha256 mismatch detected!
    const manifestPath = path.join(created.snapshotDir, 'manifest.json');
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
    manifest.entries[0].backupRelativePath = 'files/../outside.json';
    fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2), 'utf8');
    const vTampered = vault.verifyBackup(created.snapshotDir);
    assert.equal(vTampered.ok, false);

    // Symlink inside target dir is never backed up (fileCount: 0, never leaks outside file)
    const outside = path.join(dir, 'outside_secret.txt');
    fs.writeFileSync(outside, 'SECRET', 'utf8');
    const linkPath = path.join(dataDir, 'evil_link.json');
    function plantLink(dest) {
      // Windows without Developer Mode supports directory junctions without elevated privileges.
      if (process.platform === 'win32') {
        const ext = path.join(dir, 'external');
        fs.mkdirSync(ext, { recursive: true });
        fs.copyFileSync(outside, path.join(ext, 'secret.json'));
        fs.symlinkSync(ext, dest, 'junction');
      } else {
        fs.symlinkSync(outside, dest);
      }
    }
    plantLink(linkPath);
    const symBackup = vault.createBackup({
      rootDir: dir,
      backupDir: path.join(dir, 'backups2'),
      targets: { evil: ['data/evil_link.json'] },
    });
    assert.equal(symBackup.fileCount, 0);

    // Symlink planted inside a backup snapshot directory MUST fail verifyBackup!
    const vClean = vault.createBackup({
      rootDir: dir,
      backupDir: path.join(dir, 'backups3'),
      targets: { fp: ['data/flip_portfolio.json'] },
    });
    plantLink(path.join(vClean.snapshotDir, 'files', 'planted_link.json'));
    const vSym = vault.verifyBackup(vClean.snapshotDir);
    assert.equal(vSym.ok, false);
  });
});

test('Blitz Security: CSV formula injection protection in flip_tracker and resell_tax_pl preserves negative numbers', () => {
  const csv1 = flip.exportPortfolioCsv([{
    id: 'f1',
    sku: '=CMD|calc',
    brand: ' \t+SUM(A1:A2)',
    model: '\n@HYPERLINK("http://evil")',
    sizeEU: '42.5',
    buyPricePLN: 400,
    sellPricePLN: 350, // negative profit -> must NOT get quoted with apostrophe!
    platform: 'Vinted',
    status: 'sold',
    purchaseDate: '2026-01-10',
    soldDate: '2026-01-12',
  }]);
  assert.ok(csv1.includes("'=CMD|CALC"));
  assert.ok(csv1.includes("' \t+SUM(A1:A2)") || csv1.includes("'\t+SUM(A1:A2)") || csv1.includes("'+SUM(A1:A2)"));
  assert.ok(!csv1.includes("'-50"));

  const csv2 = tax.exportSalesLedgerCsv([{
    purchaseDate: '2026-01-10',
    soldDate: '2026-01-15',
    sku: '  =1+1',
    brand: 'Nike',
    model: 'Dunk',
    platform: 'Vinted',
    buyPricePLN: 500,
    sellPricePLN: 450,
    status: 'sold',
  }], { year: 2026 });
  assert.ok(csv2.includes("'=1+1"));
  assert.ok(!csv2.includes("'-50"));
});

test('Blitz Security: flip_dashboard.html guards href/src against javascript: XSS and includes all EU stores', () => {
  const html = fs.readFileSync(path.join(ROOT, 'scanner', 'flip_dashboard.html'), 'utf8');
  assert.ok(html.includes('const safeHref ='));
  assert.ok(html.includes('const safeImg ='));
  for (const sid of ['naked_cph_eu', 'solebox_eu', 'courir_eu', 'footlocker_eu', 'asos_eu']) {
    assert.ok(html.includes(sid), `flip_dashboard.html missing EU store ${sid}`);
  }
});

// =========================================================================
// GROUP B: FINANCIAL & RESELL MATHEMATICS (Auditor #2)
// =========================================================================

test('Blitz Math (C1): capital_allocator 0-1 B&B matches exact brute-force optimum with diversity bonus', () => {
  // Known counterexample where an inadmissible optimistic UB pruned the optimal diverse basket
  const offers = [
    { sku: 'NK-1', brand: 'Nike', model: 'Dunk Low', totalCostPLN: 600, netProfitPLN: 180, roiPct: 30, sizeTier: 'HOT', resellScore: 80, estSellDays: 10 },
    { sku: 'AD-1', brand: 'adidas', model: 'Samba OG', totalCostPLN: 300, netProfitPLN: 100, roiPct: 33.3, sizeTier: 'HOT', resellScore: 78, estSellDays: 10 },
    { sku: 'NB-1', brand: 'New Balance', model: '2002R', totalCostPLN: 300, netProfitPLN: 98, roiPct: 32.7, sizeTier: 'HOT', resellScore: 78, estSellDays: 10 },
    { sku: 'AS-1', brand: 'Asics', model: 'Kayano 14', totalCostPLN: 290, netProfitPLN: 95, roiPct: 32.8, sizeTier: 'HOT', resellScore: 78, estSellDays: 10 },
    { sku: 'SL-1', brand: 'Salomon', model: 'XT-6', totalCostPLN: 290, netProfitPLN: 94, roiPct: 32.4, sizeTier: 'HOT', resellScore: 78, estSellDays: 10 },
  ];
  const res = alloc.optimizeBasket(offers, { budgetPln: 900, strategy: 'BALANCED', maxSameSku: 2, maxSharePerBrandPct: 100 });
  assert.equal(res.optimization.exhaustive, true);
  assert.ok(res.selected.length >= 2);

  // Brute-force check over all 2^5 subsets using the exact same diversity bonus formula as optimizeBasket
  const prepared = alloc.prepareCandidateOffers(offers, { strategy: 'BALANCED', budgetPln: 900 }).eligible;
  assert.equal(prepared.length, 5);
  const avgUtil = prepared.reduce((s, it) => s + it.utilityScore, 0) / prepared.length;
  const bonus = Math.min(50, Math.max(8, avgUtil * 0.06));
  let bruteBest = -Infinity;
  for (let mask = 0; mask < (1 << prepared.length); mask++) {
    let cost = 0;
    let util = 0;
    const brands = new Set();
    for (let i = 0; i < prepared.length; i++) {
      if (mask & (1 << i)) {
        cost += prepared[i].buyCostPln;
        util += prepared[i].utilityScore;
        brands.add(prepared[i].brand);
      }
    }
    if (cost <= 900 + 1e-9) {
      const total = util + brands.size * bonus;
      if (total > bruteBest) bruteBest = total;
    }
  }
  const actualScore = res.selected.reduce((s, it) => s + it.utilityScore, 0)
    + new Set(res.selected.map((it) => it.brand)).size * bonus;
  assert.ok(Math.abs(actualScore - bruteBest) < 1e-4, `B&B (${actualScore}) != brute-force (${bruteBest})`);
});

test('Blitz Math (C5): unknown brands (Puma, UGG, Vans) are NOT collapsed to Nike in sizing or allocator', () => {
  assert.equal(sizing.detectKnownBrand('Puma Speedcat OG'), '');
  assert.equal(sizing.detectKnownBrand('UGG Tasman Slipper'), '');
  assert.equal(sizing.detectKnownBrand('Nike Dunk Low Panda'), 'nike');
  assert.equal(sizing.detectKnownBrand('', { sku: 'M2002RDA' }), 'new_balance');

  const prepared = alloc.prepareCandidateOffers([
    { sku: 'PUMA-01', brand: 'Puma', model: 'Speedcat', totalCostPLN: 300, netProfitPLN: 120, roiPct: 40, sizeTier: 'HOT', resellScore: 78 },
    { sku: 'UGG-01', brand: 'UGG', model: 'Tasman', totalCostPLN: 350, netProfitPLN: 140, roiPct: 40, sizeTier: 'HOT', resellScore: 80 },
  ], { budgetPln: 1000 });
  const brands = prepared.eligible.map((x) => x.brand);
  assert.ok(brands.includes('Puma'));
  assert.ok(brands.includes('UGG'));
  assert.ok(!brands.includes('Nike'));
});

test('Blitz Math (C2/C3): resell_tax_pl exact NDG boundary (strict >) and JDG Skala 120k bracket', () => {
  // 2026 Q1 NDG limit is 10,813.50 PLN -> exact 10,813.50 must NOT trigger mustRegisterJdg
  const atLimit = tax.analyzeResellerFinances([
    { purchaseDate: '2026-01-05', soldDate: '2026-01-20', sku: 'S1', brand: 'Nike', model: 'Dunk', buyPricePLN: 5000, sellPricePLN: 10813.50, platform: 'Vinted', status: 'sold' },
  ], { year: 2026 });
  assert.equal(atLimit.ndgStatus.mustRegisterJdg, false);
  assert.notEqual(atLimit.ndgStatus.alert.level, 'LIMIT_EXCEEDED');

  // 10,813.51 PLN strictly exceeds limit -> mustRegisterJdg === true
  const overLimit = tax.analyzeResellerFinances([
    { purchaseDate: '2026-01-05', soldDate: '2026-01-20', sku: 'S1', brand: 'Nike', model: 'Dunk', buyPricePLN: 5000, sellPricePLN: 10813.51, platform: 'Vinted', status: 'sold' },
  ], { year: 2026 });
  assert.equal(overLimit.ndgStatus.mustRegisterJdg, true);
  assert.equal(overLimit.ndgStatus.alert.level, 'LIMIT_EXCEEDED');

  // JDG Skala 2026 for 150,000 PLN annual income:
  // PIT = 120,000 * 0.12 + 30,000 * 0.32 - 3,600 = 14,400 + 9,600 - 3,600 = 20,400 PLN
  const regimes = tax.comparePolishTaxRegimes({
    annualRevenuePln: 300000,
    annualCostPln: 150000,
    year: 2026,
    monthsActive: 12,
    zusVariant: 'none',
  });
  const skala = regimes.regimes.find((r) => r.id === 'jdg_skala');
  assert.ok(skala);
  assert.equal(skala.taxPln, 20400);
});

test('Blitz Math (C4/H7): import_cost_calc treats US/JP as DDU (not EU) and honors explicit ddpIncluded: false', () => {
  const us = imp.calculateImportCost({
    country: 'US',
    priceNative: 200,
    currency: 'USD',
    shippingNative: 25,
    fxRates: { EUR: 4.30, USD: 4.00 },
  });
  assert.equal(us.zone, 'US_DDU');
  assert.ok(us.importVatPln > 0);
  assert.ok(us.customsDutyPln > 0);

  // Explicit --ddu override on END. Clothing (normally UK_DDP)
  const endDdu = imp.calculateImportCost({
    storeId: 'end_clothing_eu',
    priceNative: 180,
    currency: 'EUR',
    ddpIncluded: false,
    fxRates: { EUR: 4.30 },
  });
  assert.equal(endDdu.ddpIncluded, false);
  assert.ok(endDdu.importVatPln > 0);
  assert.ok(endDdu.customsDutyPln > 0);

  // eurRate <= 0 must throw in DDU calculation
  assert.throws(() => imp.calculateImportCost({
    country: 'US',
    priceNative: 100,
    currency: 'USD',
    fxRates: { EUR: 0, USD: 4.0 },
  }), /EUR/i);
});

test('Blitz Math: platform_fees rejects null/comma quirks, zeroes sale=0 fees, and solves exact buy thresholds', () => {
  // goatSellerRating: null must not become 0 (<50 penalty); Polish comma parsed cleanly
  const g = fees.calculatePlatformNet('goat', {
    salePricePln: '1000,50',
    buyPricePln: '500,25',
    goatSellerRating: null,
  });
  assert.ok(g.level_note.includes('9.5%'));
  assert.equal(g.commission_pln, 95.05);
  assert.equal(g.effective_sale_pln, 1000.5);

  // Zero sale price should not invent outbound/packaging/returnRisk fees
  const z = fees.calculatePlatformNet('vinted', { salePricePln: 0, buyPricePln: 100 });
  assert.equal(z.outbound_shipping_pln, 0);
  assert.equal(z.packaging_pln, 0);
  assert.equal(z.return_risk_pln, 0);

  // Exact solveBuyThresholds ceiling verification (no binary search overshoot!)
  const th = fees.solveBuyThresholds('vinted', { salePricePln: 600, targetRoiPct: 25 });
  const verifyBreakEven = fees.calculatePlatformNet('vinted', { salePricePln: 600, buyPricePln: th.break_even_buy_pln });
  assert.ok(verifyBreakEven.net_profit_pln >= 0);
  const verifyTarget = fees.calculatePlatformNet('vinted', { salePricePln: 600, buyPricePln: th.target_buy_pln });
  assert.ok(verifyTarget.roi_pct >= 25);
});

test('Blitz Math: hold_vs_flip_advisor never recommends SHORT_HOLD on losing deals and treats negative buyCost as missing', () => {
  // Negative buyCostPln must not be silently clamped to 1 PLN (falls back to benchmark target)
  const bad = hold.adviseHoldVsFlip({ buyCostPln: -500, marketResalePln: 600, model: 'Nike Dunk Low' });
  assert.ok(bad.input.buyCostPln > 100, `Expected fallback buyCostPln > 100, got ${bad.input.buyCostPln}`);

  // Losing deal (buy 950 > resale 800) must NOT be SHORT_HOLD or LONG_HOLD
  const losing = hold.adviseHoldVsFlip({
    buyCostPln: 950,
    marketResalePln: 800,
    model: 'Air Jordan 4 Retro',
    sizeEU: '43',
    date: '2026-07-15',
  });
  assert.notEqual(losing.recommendation, 'SHORT_HOLD');
  assert.notEqual(losing.recommendation, 'LONG_HOLD');
});

test('Blitz Math: market_movers rejects 60s single-scan spikes, groups canonical SKUs, and filters future points', () => {
  const base = Date.parse('2026-03-01T10:00:00Z');
  const shortSpan = movers.analyzeSkuSeries({
    sku: 'DD1391-100',
    points: [
      { tsMs: base, pricePLN: 400, source: 'bstn_eu' },
      { tsMs: base + 60_000, pricePLN: 560, source: 'sizeer_pl' },
    ],
  }, { nowMs: base + 60_000 });
  assert.equal(shortSpan.trendDirection, 'INSUFFICIENT_DATA');
  assert.equal(shortSpan.slopePctPerWeek, 0);

  // Canonical SKU grouping (DD1391-100 == dd1391 100) + future point filtered out
  const rep = movers.buildWeeklyMoversReport({
    series: {
      'DD1391-100': [
        { tsMs: base - 10 * 86400_000, pricePLN: 500, source: 'bstn_eu' },
        { tsMs: base, pricePLN: 550, source: 'bstn_eu' },
        { tsMs: base + 30 * 86400_000, pricePLN: 9999, source: 'bstn_eu' }, // future!
      ],
      'dd1391 100': [
        { tsMs: base - 5 * 86400_000, pricePLN: 525, source: 'sizeer_pl' },
      ],
    },
  }, { nowMs: base });
  assert.equal(rep.allSkus.length, 1);
  assert.equal(rep.allSkus[0].currentPricePln, 550);
});

test('Blitz Math: brand_size_matrix & hype_calendar parse GS/TD/PS, slash tokens, 2-decimal EU & invalid dates', () => {
  const gs = sizing.parseRawSizeToken('GS 6.5');
  assert.equal(gs.system, 'US_GS');
  assert.equal(gs.isYouthToken, true);
  const td = sizing.parseRawSizeToken('TD 10C');
  assert.equal(td.isYouthToken, true);
  assert.equal(sizing.parseRawSizeToken('42 2/3 / Black').value, 42.67);
  assert.equal(sizing.parseRawSizeToken('US 9.5 / UK 7 / EU 41').system, 'EU');
  assert.equal(sizing.parseRawSizeToken('US 9.5 / UK 7 / EU 41').value, 41);
  assert.equal(sizing.parseRawSizeToken('44.67').value, 44.67);

  // Youth apparel must stay YOUTH_GS (never promoted to adult apparel HOT L/XL!)
  const cls = sizing.classifyBrandSizeLiquidity('YOUTH L', { brand: 'Nike', title: 'Nike Kids Youth Hoodie GS', category: 'apparel' });
  assert.equal(cls.isYouthGS, true);
  assert.equal(cls.liquidityCode, 'YOUTH_GS');
  assert.equal(cls.tier, 'BRICK');

  // Hype calendar invalid date falls back safely & strips EU prefix + 1/3 fraction
  const snap = hype.getSeasonalSnapshot({ date: 'not-a-date' });
  assert.ok(['Q1', 'Q2', 'Q3', 'Q4'].includes(snap.activeQuarter));
  const timing = hype.evaluateSeasonalTiming({ silhouette: 'adidas_terrace', sizeEu: 'EU 37 1/3', month: 4 });
  assert.equal(timing.silhouetteId, 'adidas_terrace');
  assert.equal(timing.sizeEu, '37.5');
});

// =========================================================================
// GROUP C: CIRCUIT BREAKER, PRICE DIFF & RELEASE GATE (Auditor #3)
// =========================================================================

test('Blitz CB: proactive transport mass-outage abort, backward clock-skew HALF_OPEN, corrupt store null & no OPEN re-trip', () => {
  withTmpDir((dir) => {
    const cbPath = path.join(dir, 'cb.json');
    const store = new cb.CircuitBreakerStore(cbPath);
    const t0 = Date.parse('2026-04-01T12:00:00Z');

    // 1. Mass transport failure (>=5 stores, >=65% network_error/timeout with httpStatus 0) aborts tripping!
    const netOutage = Array.from({ length: 10 }, (_, i) => ({
      storeId: `store_${i}`,
      status: 'red',
      httpStatus: 0,
      errorType: 'network_error',
    }));
    const rOutage = store.recordBatch(netOutage, { nowMs: t0, totalConfigured: 10 });
    assert.equal(rOutage.massOutageAborted, true);
    assert.equal(rOutage.summary.open, 0);
    assert.equal(rOutage.summary.massOutageDetected, true);

    // 2. WAF keyword takes priority over status 403
    assert.equal(cb.normalizeErrorType('cloudflare_challenge', 403), 'blocked');

    // 3. No OPEN re-trip escalation on duplicate failure while already OPEN
    store.recordOutcome({ storeId: 'bstn_eu', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 });
    const d1 = store.recordOutcome({ storeId: 'bstn_eu', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 + 1000 });
    assert.equal(d1.state, cb.STATES.OPEN);
    assert.equal(d1.tripCount, 1);
    const dDup = store.recordOutcome({ storeId: 'bstn_eu', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: t0 + 5000 });
    assert.equal(dDup.tripCount, 1);
    assert.equal(dDup.cooldownUntilMs, d1.cooldownUntilMs);

    // 4. Backward clock skew (>60s before openedMs) transitions to HALF_OPEN rather than permanent lock
    const skewed = store.shouldScanStore('bstn_eu', { nowMs: t0 - 3600_000 });
    assert.equal(skewed.state, cb.STATES.HALF_OPEN);
    assert.equal(skewed.allow, true);

    // 5. Corrupt state with null store entry loads cleanly without crashing
    fs.writeFileSync(cbPath, JSON.stringify({ version: 1, stores: { nike_pl: null, bstn_eu: 'corrupt' } }), 'utf8');
    const reloaded = new cb.CircuitBreakerStore(cbPath);
    assert.equal(reloaded.shouldScanStore('nike_pl', { nowMs: t0 }).allow, true);
    assert.equal(reloaded.summary({ nowMs: t0 }).trackedStores, 0);
  });
});

test('Blitz PriceDiff: nowMs=null does not reset to 1970 and intra-scan duplicates do not self-trigger PRICE_ERROR', () => {
  const resNull = diff.diffSnapshots(
    [{ sku: 'DD1391-100', source: 'bstn_eu', pricePLN: 400, sizesEU: ['42'] }],
    null,
    { nowMs: null, benchmarks: [] },
  );
  assert.ok(resNull.nextState.updatedMs > Date.parse('2025-01-01T00:00:00Z'));

  // Two offers with same key in ONE scan (600 then 200) must NOT fire PRICE_ERROR against itself
  const t0 = Date.parse('2026-04-01T12:00:00Z');
  const resDup = diff.diffSnapshots(
    [
      { sku: 'DD1391-100', source: 'bstn_eu', pricePLN: 600, sizesEU: ['42'] },
      { sku: 'DD1391-100', source: 'bstn_eu', pricePLN: 200, sizesEU: ['43'] },
    ],
    null,
    { nowMs: t0, benchmarks: [] },
  );
  assert.equal(resDup.events.filter((e) => e.eventType === 'PRICE_ERROR' || e.eventType === 'SHARP_DROP_24H').length, 0);
  const rec = Object.values(resDup.nextState.offers)[0];
  assert.equal(rec.lastPricePLN, 200);
  assert.deepEqual(rec.lastSizesEU.sort(), ['42', '43']);
});

test('Blitz ReleaseGate & Readiness: secret scanner catches new token classes, markdown conflict markers & missing .gitignore', async () => {
  await withTmpDir(async (dir) => {
    // Init tiny git repo for auditSecretsAndConflicts
    spawnSync('git', ['init', '-q'], { cwd: dir });
    // Dynamically synthesize secret patterns (zero literal secrets in source!)
    const synthStripe = ['sk', 'live', 'A'.repeat(24)].join('_');
    const synthGithub = ['github', 'pat', 'B'.repeat(26)].join('_');
    const synthTg = ['123456789', 'C'.repeat(35)].join(':');
    const synthProxy = ['http://alice', 'superPass99@gw.realproxy.io:8080'].join(':');
    fs.writeFileSync(path.join(dir, 'leak.txt'), `${synthStripe}\n${synthGithub}\n${synthTg}\n${synthProxy}\n`, 'utf8');
    fs.writeFileSync(path.join(dir, 'README.md'), '<<<<<<< HEAD\nfoo\n=======\nbar\n>>>>>>> branch\n', 'utf8');

    fs.writeFileSync(path.join(dir, '.env'), '', 'utf8');
    fs.writeFileSync(path.join(dir, 'config.txt'), ['API_KEY', 'A'.repeat(28)].join('='), 'utf8');
    const audit = gate.auditSecretsAndConflicts(dir);
    assert.ok(audit.secretHits.includes('env_file:.env'));
    assert.ok(audit.secretHits.includes('literal_secret:config.txt'));
    assert.equal(audit.ok, false);
    assert.ok(audit.secretHits.some((h) => h.startsWith('api_secret_key:')));
    assert.ok(audit.secretHits.some((h) => h.startsWith('github_pat:')));
    assert.ok(audit.secretHits.some((h) => h.startsWith('telegram_token:')));
    assert.ok(audit.secretHits.some((h) => h.startsWith('proxy_credentials:')));
    assert.ok(audit.conflictHits.includes('README.md'));

    // Non-git directory fails closed!
    const nonGit = path.join(dir, 'nogit');
    fs.mkdirSync(nonGit);
    const badGitAudit = gate.auditSecretsAndConflicts(nonGit);
    assert.equal(badGitAudit.ok, false);

    // Missing .gitignore fails live_readiness_check
    const coreRes = readiness.checkCoreDataReadiness({
      benchmarksPath: path.join(ROOT, 'data', 'resell_benchmarks.json'),
      skuCachePath: path.join(ROOT, 'data', 'sku_price_cache.json'),
      gitignorePath: path.join(dir, 'nonexistent.gitignore'),
    });
    assert.equal(coreRes.status, 'FAIL');
  });
});

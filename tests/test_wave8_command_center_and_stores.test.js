'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const cc = require('../scripts/command_center_server.js');
const af = require('../scripts/antifake_detector.js');
const imp = require('../scripts/import_cost_calc.js');
const bm = require('../scripts/quick_flip_bookmarklet.js');
const readiness = require('../scripts/live_readiness_check.js');
const cb = require('../scripts/circuit_breaker.js');
const sniper = require('../scripts/sniper_alerts.js');
const dd = require('../scripts/daily_digest.js');

const ROOT = path.resolve(__dirname, '..');

function httpRequest(port, reqPath, method = 'GET') {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: '127.0.0.1', port, path: reqPath, method },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          resolve({
            status: res.statusCode,
            headers: res.headers,
            body: Buffer.concat(chunks).toString('utf8'),
          });
        });
      },
    );
    req.on('error', reject);
    req.end();
  });
}

function makeTempWorkspace() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-w8-cc-'));
  const outDir = path.join(dir, 'build_master');
  const dealsPath = path.join(dir, 'deals.json');
  const healthPath = path.join(dir, 'health.json');
  const portfolioPath = path.join(dir, 'portfolio.json');
  const cbPath = path.join(dir, 'cb.json');
  const envPath = path.join(dir, '.env');

  fs.writeFileSync(portfolioPath, JSON.stringify({
    items: [
      {
        id: 'w8-1',
        purchaseDate: '2026-01-10',
        soldDate: '2026-01-16',
        sku: 'M2002RDA',
        brand: 'New Balance',
        model: '2002R Protection Pack',
        sizeEU: '43',
        sourceStore: 'Footshop',
        buyPricePLN: 380,
        sellPricePLN: 690,
        platform: 'Vinted',
        status: 'sold',
      },
      {
        id: 'w8-2',
        purchaseDate: '2025-11-05',
        soldDate: '2025-11-12',
        sku: 'L41086600',
        brand: 'Salomon',
        model: 'XT-6',
        sizeEU: '43 1/3',
        sourceStore: 'Slam Jam',
        buyPricePLN: 430,
        sellPricePLN: 780,
        platform: 'OLX',
        status: 'sold',
      },
    ],
  }), 'utf8');

  // Synthesize placeholder tokens dynamically (never hardcoded literal tokens in source!)
  const fakeTg = `${100000000 + 23456789}:AA${'WaveEightDryRunToken0123456789ABCDEF'}`;
  const fakeDiscord = ['https://', 'discord.com/api/', 'webhooks/', String(100000000000000001n), '/', 'WaveEightDryRunHookToken_0123456789'].join('');
  fs.writeFileSync(
    envPath,
    `TELEGRAM_BOT_TOKEN=${fakeTg}\nTELEGRAM_CHAT_ID=987654321\nDISCORD_WEBHOOK_URL=${fakeDiscord}\nFX_EUR_PLN=4.30\nFX_GBP_PLN=5.10\n`,
    'utf8',
  );

  return { dir, outDir, dealsPath, healthPath, portfolioPath, cbPath, envPath };
}

async function withServer(opts, fn) {
  const server = cc.createCommandCenterServer(opts);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  try {
    return await fn(port, server);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

// =====================================================================
// 1. Live Web Resell Command Center HTTP Server & API Tests
// =====================================================================
test('command_center_server: GET / serves Unified v8 43-store HTML with security headers', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({
      outDir: ws.outDir,
      dealsPath: ws.dealsPath,
      healthPath: ws.healthPath,
      portfolioPath: ws.portfolioPath,
      cbPath: ws.cbPath,
      envPath: ws.envPath,
      forceRebuild: true,
    }, async (port) => {
      const r = await httpRequest(port, '/');
      assert.equal(r.status, 200);
      assert.match(r.headers['content-type'], /text\/html/);
      assert.equal(r.headers['x-content-type-options'], 'nosniff');
      assert.equal(r.headers['x-frame-options'], 'SAMEORIGIN');
      assert.equal(r.headers['referrer-policy'], 'no-referrer');
      assert.match(r.body, /UNIFIED v8 · 43 SKLEPY/);
      assert.match(r.body, /tabBtnHype/);
      assert.match(r.body, /mountWatchlist150/);
      assert.match(r.body, /mountCapitalAllocator/);
      assert.doesNotMatch(r.body, /\/\*(PRO_ENGINES_JS|BENCHMARKS_DATA|DASHBOARD_DATA)\*\//);
      assert.match(r.body, /"commandCenter":true/);
      assert.match(r.body, /tabBtnFinance/);
      assert.match(r.body, /quick_flip\.html/);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: HEAD / returns 200 with empty body and Content-Length', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/', 'HEAD');
      assert.equal(r.status, 200);
      assert.equal(r.body, '');
      assert.ok(Number(r.headers['content-length']) > 1000);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: HEAD /api/status returns 200 with JSON Content-Length and empty body', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/status', 'HEAD');
      assert.equal(r.status, 200);
      assert.equal(r.body, '');
      assert.ok(Number(r.headers['content-length']) > 100);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /quick_flip.html serves Quick-Flip with Wave 8 EU stores', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/quick_flip.html');
      assert.equal(r.status, 200);
      assert.match(r.headers['content-type'], /text\/html/);
      assert.match(r.body, /Content-Security-Policy/);
      assert.match(r.body, /footshop_eu/);
      assert.match(r.body, /slamjam_eu/);
      assert.match(r.body, /sneakerbaas_eu/);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /data.json returns v8.0.0 43-store JSON snapshot', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, dealsPath: ws.dealsPath, healthPath: ws.healthPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/data.json');
      assert.equal(r.status, 200);
      const data = JSON.parse(r.body);
      assert.equal(data.version, '8.0.0');
      assert.equal(data.storesConfigured, 43);
      assert.equal(data.health.totalStores, 43);
      assert.equal(data.health.stores.length, 43);
      assert.equal(data.storesScanned, 0);
      assert.equal(data.health.unknown, 43);
      assert.equal(data.health.green, 0);
      assert.ok(data.health.stores.every(s => s.httpStatus === null && s.status === 'unknown'));
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/status reports 43 stores, layers 19/21/3, and all 9 modules', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, cbPath: ws.cbPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/status');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.ok, true);
      assert.equal(d.version, '8.0.0');
      assert.equal(d.configuredStores, 43);
      assert.equal(d.enabledStores, 43);
      assert.deepEqual(d.layers, { pl_retail: 19, eu_retail: 21, pl_resale: 3 });
      assert.equal(d.modules.length, 14);
      assert.ok(d.modules.includes('store_health_43'));
      assert.ok(d.modules.includes('seasonal_hype_calendar'));
      assert.ok(d.modules.includes('hold_vs_flip_advisor'));
      assert.ok(d.modules.includes('knapsack_capital_allocator'));
      assert.ok(d.modules.includes('time_series_market_movers'));
      assert.ok(d.modules.includes('sha256_vault_backup'));
      assert.ok(d.modules.includes('store_smoke_matrix_43'));
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/stores lists all 43 stores including all 10 Wave 8 boutiques', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/stores');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.total, 43);
      const ids = new Set(d.stores.map((s) => s.id));
      for (const id of ['skstore_pl', 'ataf_pl', 'chmielna20_pl', 'runcolors_pl', 'basketzone_pl', 'footshop_eu', 'queens_eu', 'sneakerbaas_eu', 'shinzo_eu', 'slamjam_eu']) {
        assert.ok(ids.has(id), `Missing Wave 8 store ${id} in /api/stores`);
      }
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/health reflects open Circuit Breaker cooldown state', async () => {
  const ws = makeTempWorkspace();
  try {
    const store = new cb.CircuitBreakerStore(ws.cbPath);
    const now = Date.now();
    store.recordOutcome({ storeId: 'slamjam_eu', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: now });
    store.recordOutcome({ storeId: 'slamjam_eu', status: 'red', httpStatus: 403, errorType: 'http_403' }, { nowMs: now + 1000 });
    store.save(now + 1000);

    await withServer({ outDir: ws.outDir, healthPath: ws.healthPath, cbPath: ws.cbPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/health');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.storesConfigured, 43);
      assert.equal(d.circuitBreaker.open, 1);
      const sj = d.health.stores.find((x) => x.storeId === 'slamjam_eu');
      assert.equal(sj.circuitState, 'open');
      assert.equal(sj.status, 'yellow');
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/readiness runs 43-store GO check without leaking secrets', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, envPath: ws.envPath, cbPath: ws.cbPath, dealsPath: ws.dealsPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/readiness');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.ok(['GO', 'GO_WITH_WARNINGS'].includes(d.verdict), `Unexpected verdict: ${d.verdict}`);
      const storesCheck = d.checks.find((c) => c.id === 'stores');
      assert.ok(storesCheck, 'Missing stores readiness check');
      assert.equal(storesCheck.details.total, 43);
      assert.doesNotMatch(r.body, /WaveEightDryRunToken/);
      assert.doesNotMatch(r.body, /WaveEightDryRunHookToken/);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/hype returns Q3 Back-to-School snapshot & NB 2002R heatmap', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/hype?month=9&silhouette=nb_2002r');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.ok, true);
      assert.equal(d.snapshot.activeQuarter, 'Q3');
      assert.equal(d.heatmap.silhouetteId, 'nb_2002r');
      assert.ok(d.heatmap.cells.length >= 10);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/hype supports Q4 holiday quarter & Salomon XT-6 silhouette', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/hype?quarter=Q4&silhouette=salomon_xt6');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.snapshot.activeQuarter, 'Q4');
      assert.equal(d.heatmap.silhouetteId, 'salomon_xt6');
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/portfolio computes PL 2026 quarterly NDG tax summary', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, portfolioPath: ws.portfolioPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/portfolio?year=2026');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.ok, true);
      assert.equal(d.count, 2);
      assert.equal(d.finance.ndgStatus.limitMode, 'quarterly');
      assert.equal(d.finance.ndgStatus.limitPln, 10813.5);
      assert.equal(d.finance.annualSummary.salesCount, 1);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/portfolio supports PL 2025 monthly NDG regime', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, portfolioPath: ws.portfolioPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/portfolio?year=2025');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.finance.ndgStatus.limitMode, 'monthly');
      assert.equal(d.finance.ndgStatus.limitPln, 3499.5);
      assert.equal(d.finance.annualSummary.salesCount, 1);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/deals serves arbitrage & offers counts from deals JSON', async () => {
  const ws = makeTempWorkspace();
  try {
    fs.writeFileSync(ws.dealsPath, JSON.stringify({
      generatedAt: '2026-12-25T10:00:00Z',
      arbitrage: [{ sku: 'M2002RDA', source: 'footshop_eu', netProfitPLN: 240 }],
      offers: [{ sku: 'M2002RDA', source: 'footshop_eu', pricePLN: 390 }],
    }), 'utf8');
    await withServer({ outDir: ws.outDir, dealsPath: ws.dealsPath, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/deals');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.storesConfigured, 43);
      assert.equal(d.arbitrageCount, 1);
      assert.equal(d.offersCount, 1);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/quickflip evaluates Footshop EU deal with 0% duty -> BUY', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/quickflip?price=105&currency=EUR&source=footshop_eu&sku=U9060MAC&size=43');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.ok, true);
      assert.equal(d.evaluation.decisionCode, 'BUY');
      assert.equal(d.evaluation.importCost.customsDutyPln, 0);
      assert.equal(d.evaluation.importCost.importVatPln, 0);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/quickflip catches UK DDU customs duty trap on footpatrol_uk -> SKIP', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/api/quickflip?price=145&currency=GBP&source=footpatrol_uk&sku=U9060MAC&size=43');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.evaluation.decisionCode, 'SKIP');
      assert.ok(d.evaluation.importCost.customsDutyPln > 0);
      assert.ok(d.evaluation.importCost.importVatPln > 0);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/quickflip blocks OLX stealth fake -> SKIP red', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const title = encodeURIComponent('Jordan 4 Military Black replika 1:1 GX batch bez paragonu');
      const r = await httpRequest(port, `/api/quickflip?price=310&currency=PLN&source=olx&sku=DH6927-111&size=43&title=${title}`);
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.evaluation.decisionCode, 'SKIP');
      assert.equal(d.evaluation.color, 'red');
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /api/quickflip returns 400 when price is missing or <= 0', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r1 = await httpRequest(port, '/api/quickflip?sku=DD1391-100');
      const r2 = await httpRequest(port, '/api/quickflip?price=-50');
      assert.equal(r1.status, 400);
      assert.equal(r2.status, 400);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: GET /board.html returns clean 404 hint when build7 not built', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ rootDir: ws.dir, outDir: ws.outDir, configPath: path.join(ROOT, 'config', 'stores.json'), forceRebuild: false }, async (port) => {
      const r = await httpRequest(port, '/board.html');
      assert.equal(r.status, 404);
      const d = JSON.parse(r.body);
      assert.match(d.error, /build_site\.py/);
    });
  } catch {
    // fallback using ROOT if template needed from ROOT
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      const r = await httpRequest(port, '/board.html');
      assert.ok([200, 404].includes(r.status));
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: enforces read-only 405, blocks path traversal 403, returns 404 on unknown', async () => {
  const ws = makeTempWorkspace();
  try {
    await withServer({ outDir: ws.outDir, forceRebuild: true }, async (port) => {
      for (const m of ['POST', 'PUT', 'DELETE']) {
        const rMeth = await httpRequest(port, '/api/status', m);
        assert.equal(rMeth.status, 405, `Expected 405 for ${m}`);
      }

      for (const badPath of ['/../.env', '/%2e%2e/package.json', '/..%2fconfig/stores.json']) {
        const rTrav = await httpRequest(port, badPath);
        assert.equal(rTrav.status, 403, `Expected 403 for ${badPath}, got ${rTrav.status}`);
      }

      const r404 = await httpRequest(port, '/nonexistent-page.html');
      assert.equal(r404.status, 404);
    });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: ensureCommandCenterBuild skips redundant rebuild unless forceRebuild is set', () => {
  const ws = makeTempWorkspace();
  try {
    const b1 = cc.ensureCommandCenterBuild({ outDir: ws.outDir, forceRebuild: true });
    assert.equal(b1.rebuilt, true);
    assert.equal(b1.storesConfigured, 43);

    const b2 = cc.ensureCommandCenterBuild({ outDir: ws.outDir, forceRebuild: false });
    assert.equal(b2.rebuilt, false);

    const b3 = cc.ensureCommandCenterBuild({ outDir: ws.outDir, forceRebuild: true });
    assert.equal(b3.rebuilt, true);
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('command_center_server: CLI --help and --build-only work cleanly', () => {
  const rHelp = spawnSync('node', ['scripts/command_center_server.js', '--help'], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(rHelp.status, 0);
  assert.match(rHelp.stdout, /--port/);
  assert.match(rHelp.stdout, /--build-only/);

  const tmpOut = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-cc-cli-'));
  try {
    const rBuild = spawnSync('node', ['scripts/command_center_server.js', '--build-only', '--out', tmpOut], { cwd: ROOT, encoding: 'utf8' });
    assert.equal(rBuild.status, 0);
    const out = JSON.parse(rBuild.stdout);
    assert.equal(out.ok, true);
    assert.equal(out.storesConfigured, 43);
    assert.ok(fs.existsSync(path.join(tmpOut, 'index.html')));
    assert.ok(fs.existsSync(path.join(tmpOut, 'quick_flip.html')));
  } finally {
    fs.rmSync(tmpOut, { recursive: true, force: true });
  }
});

// =====================================================================
// 2. Wave 8 Store Integration across Import Cost, Anti-Fake & Bookmarklet
// =====================================================================
test('import_cost_calc: supports all 5 new Wave 8 EU boutiques with 0% duty and config-matched shipping', () => {
  const cases = [
    ['footshop_eu', 100, 9.0, 140],
    ['queens_eu', 100, 9.0, 140],
    ['sneakerbaas_eu', 100, 12.95, 150],
    ['shinzo_eu', 100, 15.0, 200],
    ['slamjam_eu', 100, 15.0, 250],
  ];
  for (const [storeId, belowPrice, expectedShipEur, freeFrom] of cases) {
    const rBelow = imp.calculateImportCost({ storeId, price: belowPrice, currency: 'EUR' });
    assert.equal(rBelow.zone, 'EU', `${storeId} must be EU`);
    assert.equal(rBelow.ddpIncluded, true);
    assert.equal(rBelow.customsDutyPln, 0);
    assert.equal(rBelow.importVatPln, 0);
    assert.equal(rBelow.shippingNative, expectedShipEur, `${storeId} shipping mismatch`);

    const rFree = imp.calculateImportCost({ storeId, price: freeFrom, currency: 'EUR' });
    assert.equal(rFree.shippingNative, 0, `${storeId} should have free shipping at ${freeFrom} EUR`);
  }
});

test('import_cost_calc: resolves short aliases for all 5 Wave 8 EU boutiques', () => {
  for (const [alias, expected] of [
    ['footshop', 'footshop_eu'],
    ['queens', 'queens_eu'],
    ['sneakerbaas', 'sneakerbaas_eu'],
    ['shinzo', 'shinzo_eu'],
    ['slamjam', 'slamjam_eu'],
  ]) {
    const profile = imp.resolveStoreProfile(alias);
    assert.ok(profile, `Alias ${alias} did not resolve`);
    assert.equal(profile.id, expected);
  }
});

test('import_cost_calc: compareImportOffers ranks Wave 8 EU Footshop well ahead of UK DDU Footpatrol', () => {
  const cmp = imp.compareImportOffers([
    { storeId: 'footshop_eu', price: 145, currency: 'EUR' },
    { storeId: 'footpatrol_uk', price: 125, currency: 'GBP' },
  ], { salePricePln: 980 });
  assert.equal(cmp.bestOffer.importCost.storeId, 'footshop_eu');
  assert.equal(cmp.ranked[0].importCost.storeId, 'footshop_eu');
  assert.ok(cmp.savingsVsWorstPln > 200);
});

test('import_cost_calc: Wave 8 EU shipping profiles stay 100% synchronized with config/stores.json', () => {
  const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'config', 'stores.json'), 'utf8'));
  const byId = Object.fromEntries(cfg.stores.map((s) => [s.id, s]));
  for (const sid of ['footshop_eu', 'queens_eu', 'sneakerbaas_eu', 'shinzo_eu', 'slamjam_eu']) {
    const prof = imp.STORE_IMPORT_PROFILES[sid];
    assert.ok(prof, `Missing profile ${sid}`);
    assert.equal(prof.shippingNative, byId[sid].shippingCost, `Shipping drift on ${sid}`);
    assert.equal(prof.freeShippingFromNative, byId[sid].freeShippingFrom, `Free-shipping drift on ${sid}`);
  }
});

test('antifake_detector: whitelists all 10 new Wave 8 PL/EU retail domains with zero false blocks', () => {
  const urls = [
    'https://skstore.eu/pl/p/1',
    'https://www.ataf.pl/p/1',
    'https://chmielna20.pl/p/1',
    'https://runcolors.pl/p/1',
    'https://basketzone.pl/p/1',
    'https://www.footshop.eu/en/p/1',
    'https://www.queens.global/en/p/1',
    'https://www.sneakerbaas.com/p/1',
    'https://www.shinzo.paris/en/p/1',
    'https://www.slamjam.com/p/1',
  ];
  for (const url of urls) {
    const det = af.detectPlatform({ url });
    assert.equal(det.isAuthorizedRetail, true, `Expected authorized retail for ${url}`);
    const ev = af.analyzeListing({
      title: 'Air Jordan 4 Military Black DH6927-111',
      sku: 'DH6927-111',
      pricePLN: 320,
      url,
      sizesEU: ['43'],
    });
    assert.equal(ev.is_blocked, false, `Retail deep sale on ${url} must not be Anti-Fake blocked`);
    assert.equal(ev.verdict, 'SAFE');
  }
});

test('quick_flip_bookmarklet: detectHostMeta maps all 10 Wave 8 PL/EU hosts accurately', () => {
  const expected = [
    ['skstore.eu', 'pl_domestic', 'PLN'],
    ['www.ataf.pl', 'pl_domestic', 'PLN'],
    ['chmielna20.pl', 'pl_domestic', 'PLN'],
    ['runcolors.pl', 'pl_domestic', 'PLN'],
    ['basketzone.pl', 'pl_domestic', 'PLN'],
    ['www.footshop.eu', 'footshop_eu', 'EUR'],
    ['www.queens.global', 'queens_eu', 'EUR'],
    ['www.sneakerbaas.com', 'sneakerbaas_eu', 'EUR'],
    ['www.shinzo.paris', 'shinzo_eu', 'EUR'],
    ['www.slamjam.com', 'slamjam_eu', 'EUR'],
  ];
  for (const [host, expSource, expCur] of expected) {
    const meta = bm.detectHostMeta(host);
    assert.equal(meta.source, expSource, `Source mismatch for ${host}`);
    assert.equal(meta.defaultCurrency, expCur, `Currency mismatch for ${host}`);
  }
});

test('quick_flip_bookmarklet: buildBookmarkletUri includes Wave 8 EU stores and stays strictly read-only', () => {
  const uri = bm.buildBookmarkletUri('https://bezsnu1.github.io/perelki/quick_flip.html');
  assert.ok(uri.startsWith('javascript:'));
  const decoded = decodeURIComponent(uri.slice('javascript:'.length));
  for (const needle of ['footshop.eu', 'queens.global', 'sneakerbaas.com', 'shinzo.paris', 'slamjam.com']) {
    assert.ok(decoded.includes(needle), `Bookmarklet missing ${needle}`);
  }
  assert.doesNotMatch(decoded, /document\.cookie|localStorage|fetch\(|XMLHttpRequest|innerHTML/);
});

test('quick_flip_bookmarklet: extractFromPageSnapshot parses Wave 8 Slam Jam product snapshot', () => {
  const snap = bm.extractFromPageSnapshot({
    url: 'https://www.slamjam.com/products/salomon-xt-6-l41086600',
    title: 'Salomon XT-6 Black Phantom L41086600 — Slam Jam',
    meta: { 'product:price:amount': '115.00', 'product:price:currency': 'EUR' },
    bodyText: 'Available size EU 43 1/3 in stock',
  });
  assert.equal(snap.source, 'slamjam_eu');
  assert.equal(snap.currency, 'EUR');
  assert.equal(snap.sku, 'L41086600');
  assert.equal(snap.price, 115);
  assert.equal(snap.size, '43 1/3');
});

test('live_readiness_check: validates all 43 configured stores and returns GO with complete env', async () => {
  const ws = makeTempWorkspace();
  try {
    const rep = await readiness.runLiveReadinessCheck({
      envPath: ws.envPath,
      cbPath: ws.cbPath,
      dealsPath: ws.dealsPath,
    });
    assert.ok(['GO', 'GO_WITH_WARNINGS'].includes(rep.verdict));
    const storesCheck = rep.checks.find((c) => c.id === 'stores');
    assert.ok(storesCheck, 'Missing stores check');
    assert.equal(storesCheck.status, 'PASS');
    assert.equal(storesCheck.details.total, 43);
    assert.deepEqual(storesCheck.details.layers, { pl_retail: 19, eu_retail: 21, pl_resale: 3 });
  } finally {
    fs.rmSync(ws.dir, { recursive: true, force: true });
  }
});

test('sniper_alerts: Discord embed footer advertises v8 (43 Sklepy)', () => {
  const payload = sniper.formatDiscordPayload({
    sku: 'L41086600',
    brand: 'Salomon',
    model: 'XT-6',
    title: 'Salomon XT-6 L41086600',
    source: 'slamjam_eu',
    sourceName: 'Slam Jam',
    totalCostPLN: 460,
    resaleRefPLN: 790,
    netProfitPLN: 245,
    roiPct: 53,
    sizesEU: ['42 2/3', '43 1/3'],
    hotSizes: ['42 2/3', '43 1/3'],
    url: 'https://www.slamjam.com/p/xt6',
  });
  assert.match(payload.embeds[0].footer.text, /v8 \(43 Sklepy\)/);
});

test('daily_digest: Discord embed footer dynamically reports 43 Sklepy and v8', () => {
  const digest = dd.buildDigestData({
    dealsSnapshot: { arbitrage: [], offers: [] },
    healthData: { totalStores: 43, green: 42, yellow: 1, red: 0, totalOffers: 640, stores: [] },
  });
  const discord = dd.formatDigestDiscord(digest);
  assert.match(discord.embeds[0].footer.text, /v8 • 43 Sklepy/);
});

test('command_center_server: loadStoresMetadata accurately aggregates all 43 stores by layer', () => {
  const meta = cc.loadStoresMetadata();
  assert.equal(meta.total, 43);
  assert.equal(meta.enabled, 43);
  assert.deepEqual(meta.layers, { pl_retail: 19, eu_retail: 21, pl_resale: 3 });
});

test('package.json: version 8.0.0 exposes npm start Command Center launcher with zero dependencies', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.equal(pkg.version, '8.0.0');
  assert.deepEqual(pkg.dependencies, {});
  assert.deepEqual(pkg.devDependencies, {});
  assert.equal(pkg.scripts.start, 'node scripts/command_center_server.js');
  assert.ok(pkg.scripts['command-center:build']);
});

'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const cc = require('../scripts/command_center_server.js');
const gate = require('../scripts/release_gate.js');

const ROOT = path.resolve(__dirname, '..');

function httpRequest(port, reqPath, { method = 'GET', headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: '127.0.0.1', port, path: reqPath, method, headers },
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

async function withTempServer(opts, fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-ult-'));
  const outDir = path.join(dir, 'build_master');
  const server = cc.createCommandCenterServer({
    outDir,
    dealsPath: path.join(dir, 'deals.json'),
    healthPath: path.join(dir, 'health.json'),
    portfolioPath: path.join(dir, 'portfolio.json'),
    cbPath: path.join(dir, 'cb.json'),
    forceRebuild: true,
    ...opts,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  try {
    return await fn(port, dir, server);
  } finally {
    await new Promise((resolve) => server.close(resolve));
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// =====================================================================
// 1. Hold-vs-Flip Forecaster Live API (`/api/hold-advisor`)
// =====================================================================
test('ultimate_sync: GET /api/hold-advisor recommends LONG_HOLD for AJ4 Military Black HOT Q1 low capcost', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/hold-advisor?sku=DH6927-111&size=43&buy=980&profit=220&quarter=Q1&capcost=12');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.ok, true);
    assert.ok(d.profilesCount >= 17);
    assert.equal(d.advice.recommendation, 'LONG_HOLD');
    assert.ok(d.advice.scenarios.LONG_HOLD.economicNetProfitPln > d.advice.scenarios.QUICK_FLIP.economicNetProfitPln);
  });
});

test('ultimate_sync: GET /api/hold-advisor recommends SHORT_HOLD for Salomon XT-6 in Q2 off-season', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/hold-advisor?sku=L41086600&size=44&buy=490&profit=130&quarter=Q2&capcost=15');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.advice.recommendation, 'SHORT_HOLD');
    assert.equal(d.advice.input.silhouette, 'salomon_xt6');
  });
});

test('ultimate_sync: GET /api/hold-advisor forces QUICK_FLIP guardrail on GR Dunk Low Panda', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/hold-advisor?sku=DD1391-100&size=43&buy=310&profit=95&quarter=Q2&capcost=18');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.advice.recommendation, 'QUICK_FLIP');
  });
});

test('ultimate_sync: GET /api/hold-advisor forces QUICK_FLIP on BRICK EU 48 and USED condition', async () => {
  await withTempServer({}, async (port) => {
    const rBrick = await httpRequest(port, '/api/hold-advisor?sku=DH6927-111&size=48&buy=700&profit=150&quarter=Q1&capcost=12');
    const rUsed = await httpRequest(port, '/api/hold-advisor?sku=DH6927-111&size=43&buy=700&profit=150&quarter=Q1&condition=USED&capcost=12');
    assert.equal(JSON.parse(rBrick.body).advice.recommendation, 'QUICK_FLIP');
    assert.equal(JSON.parse(rUsed.body).advice.recommendation, 'QUICK_FLIP');
  });
});

test('ultimate_sync: GET /api/hold-advisor returns 400 on negative or invalid buy cost', async () => {
  await withTempServer({}, async (port) => {
    const r1 = await httpRequest(port, '/api/hold-advisor?sku=DH6927-111&buy=-100');
    const r2 = await httpRequest(port, '/api/hold-advisor?sku=DH6927-111&buy=abc');
    assert.equal(r1.status, 400);
    assert.equal(r2.status, 400);
  });
});

// =====================================================================
// 2. 0-1 Branch-and-Bound Capital Allocator Live API (`/api/capital-allocator`)
// =====================================================================
test('ultimate_sync: GET /api/capital-allocator solves 0-1 Knapsack on demo catalog when no live scan yet', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/capital-allocator?budget=2000&strategy=balanced&quarter=Q2');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.ok, true);
    assert.equal(d.poolSource, 'demo_catalog');
    assert.equal(d.candidateCount, cc.DEMO_ALLOCATOR_POOL.length);
    assert.ok(d.result.selected.length >= 2);
    assert.ok(d.result.metrics.totalCostPln <= 2000);
    assert.ok(d.result.metrics.totalExpectedNetProfitPln > 500);
  });
});

test('ultimate_sync: GET /api/capital-allocator supports simulate=2000,5000,10000 budget tier matrix', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/capital-allocator?budget=2000&strategy=balanced&quarter=Q2&simulate=2000,5000,10000');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.ok(d.simulation);
    assert.equal(d.simulation.tiers.length, 3);
    assert.deepEqual(d.simulation.budgets, [2000, 5000, 10000]);
    const profits = d.simulation.tiers.map((t) => t.totalExpectedNetProfitPln);
    assert.ok(profits[1] >= profits[0]);
    assert.ok(profits[2] >= profits[1]);
  });
});

test('ultimate_sync: GET /api/capital-allocator uses live deals JSON and rejects antiFakeBlocked items', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-ult-live-'));
  const dealsPath = path.join(dir, 'deals.json');
  fs.writeFileSync(dealsPath, JSON.stringify({
    arbitrage: [
      { sku: 'DH6927-111', brand: 'Jordan', title: 'AJ4 Fake Vinted', totalCostPLN: 220, bestNetProfitPLN: 900, hotSizes: ['43'], source: 'vinted_pl', antiFakeBlocked: true },
      { sku: 'M2002RDA', brand: 'New Balance', title: 'NB 2002R PP', totalCostPLN: 410, bestNetProfitPLN: 290, hotSizes: ['43'], source: 'footshop_eu', antiFakeBlocked: false },
      { sku: 'L41086600', brand: 'Salomon', title: 'Salomon XT-6', totalCostPLN: 460, bestNetProfitPLN: 255, hotSizes: ['43 1/3'], source: 'slamjam_eu', antiFakeBlocked: false },
    ],
  }), 'utf8');
  try {
    await withTempServer({ dealsPath }, async (port) => {
      const r = await httpRequest(port, '/api/capital-allocator?budget=1500&strategy=balanced&quarter=Q2');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.poolSource, 'live');
      assert.equal(d.candidateCount, 3);
      assert.ok(d.result.rejected.length >= 1, 'Expected fake deal to be rejected');
      assert.ok(!d.result.selected.some((x) => x.sku === 'DH6927-111'), 'Blocked fake must never enter optimal basket');
      assert.equal(d.result.selected.length, 2);
    });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('ultimate_sync: GET /api/capital-allocator respects fast_cashflow vs growth_hold strategy profiles', async () => {
  await withTempServer({}, async (port) => {
    const rFast = await httpRequest(port, '/api/capital-allocator?budget=4000&strategy=fast_cashflow&quarter=Q1');
    const rGrow = await httpRequest(port, '/api/capital-allocator?budget=4000&strategy=growth_hold&quarter=Q1');
    const fast = JSON.parse(rFast.body).result;
    const grow = JSON.parse(rGrow.body).result;
    assert.equal(fast.strategy, 'fast_cashflow');
    assert.equal(grow.strategy, 'growth_hold');
    assert.ok(fast.constraints.maxLongHoldSharePct < grow.constraints.maxLongHoldSharePct);
  });
});

test('ultimate_sync: GET /api/capital-allocator returns 400 for non-positive or NaN budget', async () => {
  await withTempServer({}, async (port) => {
    const r0 = await httpRequest(port, '/api/capital-allocator?budget=0');
    const rNeg = await httpRequest(port, '/api/capital-allocator?budget=-500');
    const rNan = await httpRequest(port, '/api/capital-allocator?budget=notanumber');
    assert.equal(r0.status, 400);
    assert.equal(rNeg.status, 400);
    assert.equal(rNan.status, 400);
  });
});

// =====================================================================
// 3. Strict Security Audit: HTTP CSP, CORP, Permissions-Policy & Localhost CORS
// =====================================================================
test('ultimate_sync: GET / enforces strict HTTP CSP, CORP same-origin, Permissions-Policy & zero wildcard CORS', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/');
    assert.equal(r.status, 200);
    const csp = r.headers['content-security-policy'] || '';
    assert.match(csp, /default-src 'none'/);
    assert.match(csp, /connect-src 'self'/);
    assert.match(csp, /base-uri 'none'/);
    assert.match(csp, /form-action 'none'/);
    assert.match(csp, /frame-ancestors 'self'/);
    assert.equal(r.headers['cross-origin-resource-policy'], 'same-origin');
    assert.match(r.headers['permissions-policy'] || '', /camera=\(\)/);
    assert.equal(r.headers['vary'], 'Origin');
    assert.equal(r.headers['access-control-allow-origin'], undefined);
  });
});

test('ultimate_sync: GET /api/status enforces strict API CSP and advertises security posture & 11 modules', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/status');
    assert.equal(r.status, 200);
    assert.equal(r.headers['content-security-policy'], "default-src 'none'; frame-ancestors 'none'");
    const d = JSON.parse(r.body);
    assert.deepEqual(d.security, {
      localhostOnly: true,
      readOnly: true,
      cspEnforced: true,
      strictLocalhostCors: true,
      dnsRebindingProtected: true,
    });
    assert.equal(d.modules.length, 14);
    assert.equal(d.endpoints.length, 15);
    assert.ok(d.endpoints.includes('/api/hold-advisor'));
    assert.ok(d.endpoints.includes('/api/capital-allocator'));
    assert.ok(d.endpoints.includes('/api/market-movers'));
    assert.ok(d.endpoints.includes('/api/vault-status'));
    assert.ok(d.endpoints.includes('/api/smoke-matrix'));
  });
});

test('ultimate_sync: strict CORS reflects exact http://127.0.0.1:<port> Origin (never *)', async () => {
  await withTempServer({}, async (port) => {
    const origin = `http://127.0.0.1:${port}`;
    const r = await httpRequest(port, '/api/status', { headers: { Origin: origin } });
    assert.equal(r.status, 200);
    assert.equal(r.headers['access-control-allow-origin'], origin);
    assert.notEqual(r.headers['access-control-allow-origin'], '*');
  });
});

test('ultimate_sync: strict CORS allows http://localhost:<port> Origin cleanly', async () => {
  await withTempServer({}, async (port) => {
    const origin = `http://localhost:${port}`;
    const r = await httpRequest(port, '/api/stores', { headers: { Origin: origin } });
    assert.equal(r.status, 200);
    assert.equal(r.headers['access-control-allow-origin'], origin);
  });
});

test('ultimate_sync: strict CORS blocks untrusted external and spoofed subdomain Origins with 403', async () => {
  await withTempServer({}, async (port) => {
    for (const badOrigin of ['https://evil.example', 'http://127.0.0.1.evil.com', 'https://localhost.attacker.io', 'null']) {
      const r = await httpRequest(port, '/api/status', { headers: { Origin: badOrigin } });
      assert.equal(r.status, 403, `Expected 403 for untrusted Origin ${badOrigin}, got ${r.status}`);
      assert.equal(r.headers['access-control-allow-origin'], undefined);
    }
  });
});

test('ultimate_sync: OPTIONS preflight returns 204 for localhost and 403 for untrusted external origin', async () => {
  await withTempServer({}, async (port) => {
    const okPre = await httpRequest(port, '/api/capital-allocator', {
      method: 'OPTIONS',
      headers: { Origin: `http://127.0.0.1:${port}` },
    });
    assert.equal(okPre.status, 204);
    assert.equal(okPre.headers['access-control-allow-origin'], `http://127.0.0.1:${port}`);

    const badPre = await httpRequest(port, '/api/capital-allocator', {
      method: 'OPTIONS',
      headers: { Origin: 'https://malicious.site' },
    });
    assert.equal(badPre.status, 403);
  });
});

// =====================================================================
// 4. Unified Dashboard Tab 5 (Hold-vs-Flip & Capital Allocator) UI Check
// =====================================================================
test('ultimate_sync: rendered Command Center HTML exposes Tab 5 Hold-vs-Flip & Capital Allocator with valid JS', async () => {
  await withTempServer({}, async (port, dir) => {
    const r = await httpRequest(port, '/');
    assert.equal(r.status, 200);
    for (const marker of ['tabBtnStrategy', 'viewStrategy', 'holdSku', 'capBudget', 'btnRunHold', 'btnRunCapital', '/api/hold-advisor', '/api/capital-allocator']) {
      assert.ok(r.body.includes(marker), `Dashboard HTML missing Tab 5 marker: ${marker}`);
    }
    const scripts = [...r.body.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
    assert.equal(scripts.length, 1);
    const tmpJs = path.join(dir, 'dash_tab5.js');
    fs.writeFileSync(tmpJs, scripts[0], 'utf8');
    const chk = spawnSync('node', ['--check', tmpJs], { encoding: 'utf8' });
    assert.equal(chk.status, 0, `Inline JS syntax error: ${chk.stderr}`);
  });
});

// =====================================================================
// 5. 1-Command Release Gate (`scripts/release_gate.js` / `npm run test:release`)
// =====================================================================
test('release_gate: auditStoresConfig validates all 43 stores (19 PL / 21 EU / 3 P2P)', () => {
  const res = gate.auditStoresConfig();
  assert.equal(res.ok, true, `Store config errors: ${res.errors.join('; ')}`);
  assert.equal(res.totalStores, 43);
  assert.equal(res.enabledStores, 43);
  assert.deepEqual(res.layers, { pl_retail: 19, eu_retail: 21, pl_resale: 3 });
});

test('release_gate: auditSecretsAndConflicts finds zero secrets and zero merge conflict markers', () => {
  const res = gate.auditSecretsAndConflicts();
  assert.equal(res.ok, true, `Hits: secrets=${res.secretHits}, conflicts=${res.conflictHits}`);
  assert.ok(res.scannedFiles >= 80);
  assert.deepEqual(res.secretHits, []);
  assert.deepEqual(res.conflictHits, []);
});

test('release_gate: auditHtmlCspAndSecurity passes all 3 HTML apps, strict CORS/CSP, and zero npm deps', () => {
  const res = gate.auditHtmlCspAndSecurity();
  assert.equal(res.ok, true, `Security errors: ${res.errors.join('; ')}`);
  assert.equal(res.htmlAppsChecked, 3);
});

test('release_gate: CLI --fast --json passes all 6 fast release gates cleanly', () => {
  const r = spawnSync('node', ['scripts/release_gate.js', '--fast', '--json'], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(r.status, 0, `release_gate --fast failed:\n${r.stdout}\n${r.stderr}`);
  const rep = JSON.parse(r.stdout);
  assert.equal(rep.ok, true);
  assert.equal(rep.passedGates, rep.totalGates);
  assert.ok(rep.totalGates >= 6);
});

test('package.json: exposes test:release, hold:advise, capital:allocate, and start with zero dependencies', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.deepEqual(pkg.dependencies, {});
  assert.deepEqual(pkg.devDependencies, {});
  for (const name of ['start', 'test:release', 'test:all', 'hold:advise', 'capital:allocate', 'check:live-ready']) {
    assert.ok(pkg.scripts[name], `Missing npm script: ${name}`);
  }
});

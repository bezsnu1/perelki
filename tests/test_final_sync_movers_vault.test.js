'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const cc = require('../scripts/command_center_server.js');
const vb = require('../scripts/vault_backup.js');

const ROOT = path.resolve(__dirname, '..');

function runNpm(args, options) {
  // Avoid shell parsing and npm.cmd execution via spawnSync on Windows.
  if (process.platform !== 'win32') return spawnSync('npm', args, options);
  const npm = process.env.npm_execpath || path.join(path.dirname(process.execPath), 'node_modules', 'npm', 'bin', 'npm-cli.js');
  return spawnSync(process.execPath, [npm, ...args], options);
}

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
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-final-sync-'));
  const outDir = path.join(dir, 'build_master');
  const backupDir = path.join(dir, 'backups');
  const server = cc.createCommandCenterServer({
    outDir,
    backupDir,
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
    return await fn(port, dir, backupDir, server);
  } finally {
    await new Promise((resolve) => server.close(resolve));
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// =====================================================================
// 1. Live Command Center `/api/market-movers` Tests
// =====================================================================
test('final_sync: GET /api/market-movers analyzes real data/sku_price_cache.json cleanly', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/market-movers?window=7d&limit=5');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.ok, true);
    assert.equal(d.window, '7d');
    assert.ok(d.report.totalSkusAnalyzed > 0);
    assert.ok(['BULLISH', 'NEUTRAL', 'BEARISH'].includes(d.report.marketOverview.marketSentiment));
    assert.ok(Array.isArray(d.report.topGainers7d));
    assert.ok(Array.isArray(d.report.topLosers7d));
  });
});

test('final_sync: GET /api/market-movers supports 30d and 90d windows', async () => {
  await withTempServer({}, async (port) => {
    const r30 = await httpRequest(port, '/api/market-movers?window=30d&limit=3');
    const r90 = await httpRequest(port, '/api/market-movers?window=90d&limit=3');
    assert.equal(JSON.parse(r30.body).window, '30d');
    assert.equal(JSON.parse(r90.body).window, '90d');
  });
});

test('final_sync: GET /api/market-movers supports markdown format preview', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/market-movers?format=markdown&limit=4');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.format, 'markdown');
    assert.match(d.formatted, /Weekly Market Movers/i);
  });
});

test('final_sync: GET /api/market-movers supports telegram HTML format within 4000-char safety limit', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/market-movers?format=telegram&limit=5');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.format, 'telegram');
    assert.ok(typeof d.formatted === 'string' && d.formatted.length > 50);
    assert.ok(d.formatted.length <= 4000);
  });
});

test('final_sync: GET /api/market-movers supports discord embed format with <=1024-char fields', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/market-movers?format=discord&limit=5');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.ok(d.formatted && Array.isArray(d.formatted.embeds));
    for (const f of d.formatted.embeds[0].fields || []) {
      assert.ok(String(f.value).length <= 1024);
    }
  });
});

test('final_sync: GET /api/market-movers detects synthetic bull uptrend and dip-buy drop accurately', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-mm-synth-'));
  const cachePath = path.join(dir, 'sku_cache.json');
  const nowSec = Math.floor(Date.now() / 1000);
  const day = 86400;
  fs.writeFileSync(cachePath, JSON.stringify({
    skus: {
      'Jordan|DH6927-111': {
        brand: 'Jordan',
        sku: 'DH6927-111',
        observations: [
          { ts: nowSec - 6 * day, price: 950 },
          { ts: nowSec - 4 * day, price: 1120 },
          { ts: nowSec - 2 * day, price: 1290 },
          { ts: nowSec - 1 * day, price: 1460 },
        ],
      },
      'Salomon|L41086600': {
        brand: 'Salomon',
        sku: 'L41086600',
        observations: [
          { ts: nowSec - 6 * day, price: 780 },
          { ts: nowSec - 4 * day, price: 720 },
          { ts: nowSec - 2 * day, price: 610 },
          { ts: nowSec - 1 * day, price: 520 },
        ],
      },
    },
  }), 'utf8');
  try {
    await withTempServer({ skuCachePath: cachePath }, async (port) => {
      const r = await httpRequest(port, '/api/market-movers?window=7d');
      assert.equal(r.status, 200);
      const d = JSON.parse(r.body);
      assert.equal(d.report.totalSkusAnalyzed, 2);
      assert.equal(d.report.topGainers7d[0].sku, 'DH6927-111');
      assert.ok(d.report.topGainers7d[0].change7dPct > 40);
      assert.equal(d.report.topLosers7d[0].sku, 'L41086600');
      assert.ok(d.report.topLosers7d[0].change7dPct < -25);
    });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

// =====================================================================
// 2. Live Command Center `/api/vault-status` (Read-Only + SHA-256 Verification)
// =====================================================================
test('final_sync: GET /api/vault-status discovers protected JSON databases without exposing absolute host paths', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/vault-status');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.ok, true);
    assert.ok(d.protectedFiles.length >= 4);
    assert.equal(d.backupsCount, 0);
    assert.equal(d.latestVerification, null);
    for (const f of d.protectedFiles) {
      assert.ok(!path.isAbsolute(f.relativePath), `Must not leak absolute path: ${f.relativePath}`);
      assert.equal(f.absPath, undefined);
      assert.ok(f.bytes > 0);
    }
    assert.doesNotMatch(r.body, /\/home\/antigravity/);
  });
});

test('final_sync: GET /api/vault-status cryptographically verifies latest SHA-256 backup snapshot as OK', async () => {
  await withTempServer({}, async (port, _dir, backupDir) => {
    const created = vb.createBackup({ rootDir: ROOT, backupDir, label: 'cmd-center-test', env: {} });
    assert.ok(created.ok !== false && created.snapshotDir);

    const r = await httpRequest(port, '/api/vault-status');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.backupsCount, 1);
    assert.ok(d.latestVerification);
    assert.equal(d.latestVerification.ok, true);
    assert.ok(d.latestVerification.checkedFiles >= 4);
    assert.match(d.latestVerification.bundleSha256, /^[a-f0-9]{64}$/);
  });
});

test('final_sync: GET /api/vault-status detects 1-byte tampered backup snapshot immediately', async () => {
  await withTempServer({}, async (port, _dir, backupDir) => {
    const created = vb.createBackup({ rootDir: ROOT, backupDir, label: 'tamper-test', env: {} });
    const targetFile = path.join(created.snapshotDir, 'files', 'data', 'store_prices.json');
    fs.appendFileSync(targetFile, ' ', 'utf8');

    const r = await httpRequest(port, '/api/vault-status');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.backupsCount, 1);
    assert.ok(d.latestVerification);
    assert.equal(d.latestVerification.ok, false);
    assert.ok(d.latestVerification.errors.length >= 1);
  });
});

// =====================================================================
// 3. Status, Security (CORS/CSP/405), UI Tab 5 & Config Wiring
// =====================================================================
test('final_sync: GET /api/status advertises all 14 modules and 15 endpoints', async () => {
  await withTempServer({}, async (port) => {
    const r = await httpRequest(port, '/api/status');
    assert.equal(r.status, 200);
    const d = JSON.parse(r.body);
    assert.equal(d.modules.length, 14);
    assert.equal(d.endpoints.length, 15);
    assert.ok(d.modules.includes('time_series_market_movers'));
    assert.ok(d.modules.includes('sha256_vault_backup'));
    assert.ok(d.modules.includes('store_smoke_matrix_43'));
    assert.ok(d.endpoints.includes('/api/market-movers'));
    assert.ok(d.endpoints.includes('/api/vault-status'));
    assert.ok(d.endpoints.includes('/api/smoke-matrix'));
  });
});

test('final_sync: strict localhost CORS blocks external Origins (403) on /api/market-movers and /api/vault-status', async () => {
  await withTempServer({}, async (port) => {
    for (const ep of ['/api/market-movers', '/api/vault-status']) {
      const rBad = await httpRequest(port, ep, { headers: { Origin: 'https://attacker.example' } });
      assert.equal(rBad.status, 403, `Expected 403 on ${ep} for external Origin`);
      const rPost = await httpRequest(port, ep, { method: 'POST' });
      assert.equal(rPost.status, 405, `Expected 405 on POST ${ep}`);
    }
  });
});

test('final_sync: GET / renders Market Movers & SHA-256 Vault Status UI in Tab 5 with valid JS', async () => {
  await withTempServer({}, async (port, dir) => {
    const r = await httpRequest(port, '/');
    assert.equal(r.status, 200);
    for (const marker of ['moversWindow', 'btnRunMovers', 'moversResultBox', 'btnRunVault', 'vaultStatusBox', '/api/market-movers', '/api/vault-status']) {
      assert.ok(r.body.includes(marker), `Dashboard HTML missing ${marker}`);
    }
    const scripts = [...r.body.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
    assert.equal(scripts.length, 1);
    const jsPath = path.join(dir, 'dash_final.js');
    fs.writeFileSync(jsPath, scripts[0], 'utf8');
    const chk = spawnSync('node', ['--check', jsPath], { encoding: 'utf8' });
    assert.equal(chk.status, 0, `Dashboard inline JS syntax error: ${chk.stderr}`);
  });
});

test('final_sync: package.json registers market:movers and vault:{backup,verify,restore,list} with zero deps', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.deepEqual(pkg.dependencies, {});
  assert.deepEqual(pkg.devDependencies, {});
  for (const k of ['market:movers', 'vault:backup', 'vault:verify', 'vault:restore', 'vault:list', 'test:release']) {
    assert.ok(pkg.scripts[k], `Missing npm script ${k}`);
  }
});

test('final_sync: .gitignore protects backups/ directory from accidental public commits', () => {
  const gi = fs.readFileSync(path.join(ROOT, '.gitignore'), 'utf8');
  assert.match(gi, /^backups\/$/m);
});

test('final_sync: npm run market:movers -- --format json outputs valid report on repo cache', () => {
  const r = runNpm(['run', '--silent', 'market:movers', '--', '--format', 'json', '--limit', '3'], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(r.status, 0, `market:movers failed: ${r.stderr}`);
  const d = JSON.parse(r.stdout);
  assert.ok(d.totalSkusAnalyzed > 0);
  assert.ok(d.marketOverview && d.marketOverview.marketSentiment);
});

test('final_sync: npm run vault:backup + vault:verify + vault:list + vault:restore --dry-run round-trip in temp dir', () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-vault-npm-'));
  try {
    const rBak = runNpm(['run', '--silent', 'vault:backup', '--', '--out-dir', tmpDir, '--label', 'e2e'], { cwd: ROOT, encoding: 'utf8' });
    assert.equal(rBak.status, 0, `vault:backup failed: ${rBak.stderr}`);
    const bak = JSON.parse(rBak.stdout);
    assert.ok(bak.snapshotDir && fs.existsSync(bak.snapshotDir));

    const rVer = runNpm(['run', '--silent', 'vault:verify', '--', bak.snapshotDir], { cwd: ROOT, encoding: 'utf8' });
    assert.equal(rVer.status, 0, `vault:verify failed: ${rVer.stderr}`);
    assert.equal(JSON.parse(rVer.stdout).ok, true);

    const rList = runNpm(['run', '--silent', 'vault:list', '--', '--out-dir', tmpDir], { cwd: ROOT, encoding: 'utf8' });
    assert.equal(rList.status, 0);
    assert.equal(JSON.parse(rList.stdout).length, 1);

    const rDry = runNpm(['run', '--silent', 'vault:restore', '--', bak.snapshotDir, '--dry-run'], { cwd: ROOT, encoding: 'utf8' });
    assert.equal(rDry.status, 0, `vault:restore --dry-run failed: ${rDry.stderr}`);
    assert.equal(JSON.parse(rDry.stdout).ok, true);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

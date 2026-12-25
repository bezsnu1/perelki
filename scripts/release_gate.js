#!/usr/bin/env node
'use strict';

/**
 * Perelki Unified Resell Master v8 — 1-Command Release Gate (`npm run test:release`).
 * (`scripts/release_gate.js`)
 *
 * Wykonuje kompletny audyt wydaniowy przed mergem / deploymentem:
 *   1. Schema Audit wszystkich 43 sklepów (`config/stores.json`: 19 PL / 21 EU / 3 P2P) + 150 benchmarków.
 *   2. Audyt bezpieczeństwa publicznego repozytorium: 0 sekretów, 0 markerów konfliktu,
 *      ścisłe CSP w 3 aplikacjach HTML, localhost-only CORS/CSP w Command Center, 0 zależności npm.
 *   3. Lint wszystkich 24 skryptów JS i inline <script> w 3 aplikacjach HTML (`lint:js`).
 *   4. Bramka Live Readiness Switchboard (`live_readiness_check.js`: brak NO-GO).
 *   5. Wszystkie 16 pakietów testów Node.js (`node --test`).
 *   6. Pełna bateria testów Python (`python3 -m unittest discover -s tests`).
 *   7. Integralność `data/*.json` (`merge_data_json.py --verify`) + izolowany smoke-build
 *      `build_site.py` oraz `command_center_server.js --build-only` w katalogu tymczasowym.
 *
 * Pure Node.js 22 (zero zewnętrznych zależności, zero sekretów).
 */

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const cli = require('./perelki_cli.js');
const cc = require('./command_center_server.js');
const readiness = require('./live_readiness_check.js');

const ROOT = path.resolve(__dirname, '..');
const PYTHON = process.platform === 'win32' ? 'python' : 'python3';

const SECRET_PATTERNS = [
  ['telegram_token', /\b\d{8,12}:[A-Za-z0-9_-]{30,}/],
  ['discord_webhook', /https:\/\/(?:ptb\.|canary\.)?discord(?:app)?\.com\/api\/webhooks\/\d+\/[A-Za-z0-9_-]+/],
  ['github_pat', /\b(?:(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,})\b/],
  ['provider_key', /\b(?:AIza[0-9A-Za-z_-]{35}|sk-(?:proj-|ant-|org-)?[A-Za-z0-9_-]{24,}|glpat-[\w-]{18,})\b/],
  ['literal_secret', /\b(?:api[_-]?key|proxy[_-]?pass(?:word)?|client[_-]?secret|access[_-]?token|bot[_-]?token|secret[_-]?key)["']?\s*[:=]\s*["']?[\w+\/=-]{18,}/i],
  ['aws_key', /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/],
  ['private_key', /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/],
  ['api_secret_key', /\b(?:sk[-_]live|sk-proj)[-_]?[A-Za-z0-9]{20,}\b/],
  ['slack_token', /\bxox[baprs]-[0-9A-Za-z-]{10,}\b/],
  ['proxy_credentials', /\b(?:https?|socks5h?):\/\/(?!\*{2,}:\*{2,}@|user(?:name)?:pass(?:word)?@)[^:\s/@"'`<>]{1,64}:[^@\s/"'`<>]{4,128}@(?!localhost\b|127\.|10\.|192\.168\.|[a-z0-9.-]+\.(?:example|invalid|test|local)\b|[a-z0-9.-]*example\.com\b)[a-z0-9.-]+(?::\d{2,5})?/i],
];

const CONFLICT_MARKER_RX = /^(?:<{7}|={7}|>{7})(?:\s|$)/m;
const MD_CONFLICT_MARKER_RX = /^(?:<{7}|>{7})(?:\s|$)/m;
const BINARY_EXTS = new Set(['.png', '.jpg', '.jpeg', '.webp', '.ico', '.db', '.gz', '.zip', '.woff2']);

function auditStoresConfig(configPath = path.join(ROOT, 'config', 'stores.json')) {
  const errors = [];
  let cfg;
  try {
    cfg = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  } catch (err) {
    return {
      ok: false,
      totalStores: 0,
      enabledStores: 0,
      layers: { pl_retail: 0, eu_retail: 0, pl_resale: 0 },
      errors: [`Failed to read/parse stores config (${configPath}): ${err.message}`],
    };
  }
  const stores = Array.isArray(cfg && cfg.stores) ? cfg.stores : [];
  const seenIds = new Set();
  const layers = { pl_retail: 0, eu_retail: 0, pl_resale: 0 };
  const validCurrencies = new Set(['PLN', 'EUR', 'GBP', 'USD', 'CZK', 'SEK', 'DKK']);

  if (stores.length !== 43) {
    errors.push(`Expected 43 configured stores, found ${stores.length}`);
  }
  for (const s of stores) {
    if (!s || !s.id || !s.name || !s.adapter || !s.extraction) {
      errors.push(`Incomplete store entry: ${JSON.stringify(s)}`);
      continue;
    }
    if (seenIds.has(s.id)) errors.push(`Duplicate store id: ${s.id}`);
    seenIds.add(s.id);
    if (layers[s.layer] === undefined) errors.push(`Invalid layer "${s.layer}" on ${s.id}`);
    else layers[s.layer] += 1;
    if (!validCurrencies.has(s.currency)) errors.push(`Invalid currency "${s.currency}" on ${s.id}`);
    if (!Number.isFinite(Number(s.shippingCost)) || Number(s.shippingCost) < 0) {
      errors.push(`Invalid shippingCost on ${s.id}`);
    }
    if (!Number.isFinite(Number(s.rateLimitMs)) || Number(s.rateLimitMs) < 500) {
      errors.push(`rateLimitMs too low (<500ms) on ${s.id}`);
    }
    const urls = Array.isArray(s.urls) ? s.urls : [];
    if (!urls.length || !urls.every((u) => typeof u === 'string' && u.startsWith('https://'))) {
      errors.push(`Invalid HTTPS urls on ${s.id}`);
    }
  }
  if (layers.pl_retail !== 19 || layers.eu_retail !== 21 || layers.pl_resale !== 3) {
    errors.push(`Unexpected layer breakdown: ${JSON.stringify(layers)}`);
  }

  return {
    ok: errors.length === 0,
    totalStores: stores.length,
    enabledStores: stores.filter((s) => s.enabled !== false).length,
    layers,
    errors,
  };
}

function auditSecretsAndConflicts(rootDir = ROOT) {
  const trackedRes = spawnSync('git', ['ls-files'], { cwd: rootDir, encoding: 'utf8', timeout: 30000 });
  const untrackedRes = spawnSync('git', ['ls-files', '--others', '--exclude-standard'], { cwd: rootDir, encoding: 'utf8', timeout: 30000 });
  const gitErrors = [];
  if (trackedRes.error || trackedRes.status !== 0) {
    gitErrors.push(`git ls-files failed: ${(trackedRes.stderr || (trackedRes.error && trackedRes.error.message) || `exit ${trackedRes.status}`).trim()}`);
  }
  if (untrackedRes.error || untrackedRes.status !== 0) {
    gitErrors.push(`git ls-files --others failed: ${(untrackedRes.stderr || (untrackedRes.error && untrackedRes.error.message) || `exit ${untrackedRes.status}`).trim()}`);
  }
  const files = Array.from(new Set([
    ...(trackedRes.stdout || '').split(/\r?\n/),
    ...(untrackedRes.stdout || '').split(/\r?\n/),
  ].filter(Boolean)));

  const secretHits = [];
  for (const rel of files) {
    if (/^\.env(?:\..*)?$/i.test(path.basename(rel)) && path.basename(rel) !== '.env.example') {
      secretHits.push(`env_file:${rel}`);
    }
  }
  const conflictHits = [];
  let scannedFiles = 0;

  for (const rel of files) {
    const abs = path.join(rootDir, rel);
    let st;
    try {
      st = fs.lstatSync(abs);
    } catch {
      continue;
    }
    if (!st.isFile()) continue;
    const ext = path.extname(rel).toLowerCase();
    if (BINARY_EXTS.has(ext)) continue;
    scannedFiles += 1;
    let txt;
    try {
      txt = fs.readFileSync(abs, 'utf8');
    } catch (err) {
      gitErrors.push(`Failed to read ${rel}: ${err.message}`);
      continue;
    }
    for (const [name, rx] of SECRET_PATTERNS) {
      if (rx.test(txt)) secretHits.push(`${name}:${rel}`);
    }
    if (ext === '.md') {
      if (MD_CONFLICT_MARKER_RX.test(txt)) conflictHits.push(rel);
    } else if (CONFLICT_MARKER_RX.test(txt)) {
      conflictHits.push(rel);
    }
  }

  if (scannedFiles === 0) {
    gitErrors.push('Zero files scanned by auditSecretsAndConflicts (fail-closed)');
  }

  return {
    ok: gitErrors.length === 0 && secretHits.length === 0 && conflictHits.length === 0 && scannedFiles > 0,
    scannedFiles,
    secretHits,
    conflictHits,
    gitErrors,
  };
}

function auditHtmlCspAndSecurity(rootDir = ROOT) {
  const errors = [];
  const htmlApps = ['scanner/board7.html', 'scanner/flip_dashboard.html', 'scanner/quick_flip.html'];
  for (const rel of htmlApps) {
    const abs = path.join(rootDir, rel);
    if (!fs.existsSync(abs)) {
      errors.push(`Missing HTML app: ${rel}`);
      continue;
    }
    const html = fs.readFileSync(abs, 'utf8');
    if (!/Content-Security-Policy/i.test(html)) errors.push(`Missing CSP meta tag in ${rel}`);
    if (!/default-src\s+'none'/i.test(html)) errors.push(`Weak CSP (missing default-src 'none') in ${rel}`);
    if (!/base-uri\s+'none'/i.test(html)) errors.push(`Weak CSP (missing base-uri 'none') in ${rel}`);
  }

  // Command Center strict CORS & CSP checks
  if (!cc.HTML_CSP.includes("default-src 'none'") || !cc.HTML_CSP.includes("connect-src 'self'")) {
    errors.push('command_center_server.js HTML_CSP is not strict');
  }
  if (!cc.API_CSP.includes("default-src 'none'")) {
    errors.push('command_center_server.js API_CSP is not strict');
  }
  if (cc.isAllowedLocalhostOrigin('https://evil.example') || cc.isAllowedLocalhostOrigin('http://127.0.0.1.evil.com')) {
    errors.push('command_center_server.js CORS allowlist accepted untrusted origin');
  }
  if (!cc.isAllowedLocalhostOrigin('http://127.0.0.1:4343') || !cc.isAllowedLocalhostOrigin('http://localhost:4343')) {
    errors.push('command_center_server.js CORS allowlist rejected valid localhost origin');
  }

  // Zero external npm dependencies
  try {
    const pkg = JSON.parse(fs.readFileSync(path.join(rootDir, 'package.json'), 'utf8'));
    if (Object.keys(pkg.dependencies || {}).length > 0 || Object.keys(pkg.devDependencies || {}).length > 0) {
      errors.push('package.json must have zero external dependencies');
    }
  } catch (err) {
    errors.push(`Failed to read/parse package.json: ${err.message}`);
  }

  // .gitignore protects secrets & runtime files
  try {
    const gi = fs.readFileSync(path.join(rootDir, '.gitignore'), 'utf8');
    for (const req of ['.env', 'data/circuit_breaker.json', 'data/alert_history.json', 'build_master/', 'backups/']) {
      if (!gi.includes(req)) errors.push(`.gitignore missing protection for ${req}`);
    }
  } catch (err) {
    errors.push(`Missing or unreadable .gitignore: ${err.message}`);
  }

  // Wave 9 Anti-Bot Rollout Matrix & Guide presence
  const smokeMatrixPath = path.join(rootDir, 'scripts', 'store_smoke_matrix.js');
  const guidePath = path.join(rootDir, 'AG_ANTIBOT_PROXY_GUIDE.md');
  if (!fs.existsSync(smokeMatrixPath)) errors.push('Missing scripts/store_smoke_matrix.js');
  if (!fs.existsSync(guidePath)) errors.push('Missing AG_ANTIBOT_PROXY_GUIDE.md');

  return { ok: errors.length === 0, htmlAppsChecked: htmlApps.length, errors };
}

function runSubprocess(cmd, args, { cwd = ROOT, timeout = 300000 } = {}) {
  const t0 = Date.now();
  const r = spawnSync(cmd, args, { cwd, encoding: 'utf8', maxBuffer: 25 * 1024 * 1024, timeout });
  const signalNote = r.signal ? `Terminated by signal ${r.signal}` : '';
  return {
    ok: r.status === 0 && !r.error && !r.signal,
    status: r.status,
    signal: r.signal || null,
    durationMs: Date.now() - t0,
    stdout: r.stdout || '',
    stderr: r.stderr || (r.error ? r.error.message : signalNote),
  };
}

function runIsolatedBuildSmoke(rootDir = ROOT) {
  const tmpBase = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-release-gate-'));
  const siteDir = path.join(tmpBase, 'site');
  const ccDir = path.join(tmpBase, 'cc');
  const errors = [];
  try {
    const rSite = runSubprocess(PYTHON, ['-B', 'scripts/build_site.py', siteDir], { cwd: rootDir });
    if (!rSite.ok) errors.push(`build_site.py failed: ${rSite.stderr || rSite.stdout}`);
    else {
      for (const f of ['index.html', 'quick_flip.html', 'data.json']) {
        if (!fs.existsSync(path.join(siteDir, f))) errors.push(`build_site.py missing ${f}`);
      }
    }

    const rCc = runSubprocess('node', ['scripts/command_center_server.js', '--build-only', '--out', ccDir], { cwd: rootDir });
    if (!rCc.ok) errors.push(`command_center_server --build-only failed: ${rCc.stderr || rCc.stdout}`);
    else {
      for (const f of ['index.html', 'quick_flip.html', 'data.json']) {
        if (!fs.existsSync(path.join(ccDir, f))) errors.push(`command_center_server missing ${f}`);
      }
    }
    return { ok: errors.length === 0, errors };
  } finally {
    fs.rmSync(tmpBase, { recursive: true, force: true });
  }
}

async function runReleaseGate({
  rootDir = ROOT,
  skipTests = false,
  skipBuildSmoke = false,
} = {}) {
  const startedAt = Date.now();
  const gates = [];

  // 1. 43 Stores Config Audit
  const storesAudit = auditStoresConfig(path.join(rootDir, 'config', 'stores.json'));
  gates.push({
    id: 'stores_config_43',
    label: '43 Stores Config Schema (19 PL / 21 EU / 3 P2P)',
    ok: storesAudit.ok,
    details: storesAudit,
  });

  // 2. Security, Zero Secrets, CSP & Localhost CORS Audit
  const secSecrets = auditSecretsAndConflicts(rootDir);
  const secCsp = auditHtmlCspAndSecurity(rootDir);
  gates.push({
    id: 'security_audit',
    label: 'Security Audit (0 Secrets, 0 Conflicts, Strict CSP & Localhost CORS)',
    ok: secSecrets.ok && secCsp.ok,
    details: { ...secSecrets, ...secCsp },
  });

  // 3. Lint JS + 3 HTML Inline Scripts + 150 Benchmarks
  const rLint = runSubprocess('node', ['scripts/perelki_cli.js', 'lint-js'], { cwd: rootDir });
  gates.push({
    id: 'lint_js',
    label: `Lint ${cli.JS_SCRIPTS.length} JS Scripts, 3 HTML Apps & 150 Benchmarks`,
    ok: rLint.ok,
    durationMs: rLint.durationMs,
    summary: rLint.stdout.trim().split(/\r?\n/).pop() || '',
    error: rLint.ok ? '' : (rLint.stderr || rLint.stdout).slice(-600),
  });

  // 4. Live Readiness Switchboard (izolowany do rootDir)
  const readyRep = await readiness.runLiveReadinessCheck({
    envPath: path.join(rootDir, '.env'),
    baseEnv: {},
    configPath: path.join(rootDir, 'config', 'stores.json'),
    cbPath: path.join(rootDir, 'data', 'circuit_breaker.json'),
    benchmarksPath: path.join(rootDir, 'data', 'resell_benchmarks.json'),
    skuCachePath: path.join(rootDir, 'data', 'sku_price_cache.json'),
    dealsPath: path.join(rootDir, 'data', 'multistore_deals.json'),
    gitignorePath: path.join(rootDir, '.gitignore'),
  });
  const readyOk = readyRep.verdict !== 'NO-GO'
    && Boolean((readyRep.checks.find((c) => c.id === 'stores') || {}).status === 'PASS');
  gates.push({
    id: 'live_readiness',
    label: 'Live Readiness Switchboard (GO / GO_WITH_WARNINGS)',
    ok: readyOk,
    details: { verdict: readyRep.verdict, summary: readyRep.summary },
  });

  // 5. Data Integrity Verification
  const rData = runSubprocess(PYTHON, ['scripts/merge_data_json.py', '--verify'], { cwd: rootDir });
  let dataParsed = null;
  try { dataParsed = JSON.parse(rData.stdout); } catch { dataParsed = null; }
  const verifiedFilesCount = dataParsed && Array.isArray(dataParsed.files) ? dataParsed.files.length : 0;
  gates.push({
    id: 'data_integrity',
    label: 'Data JSON Integrity (merge_data_json --verify)',
    ok: rData.ok && Boolean(dataParsed && dataParsed.ok && verifiedFilesCount > 0),
    durationMs: rData.durationMs,
    details: { filesCount: verifiedFilesCount },
  });

  // 6. Isolated Build Smoke Tests
  if (!skipBuildSmoke) {
    const buildRes = runIsolatedBuildSmoke(rootDir);
    gates.push({
      id: 'isolated_builds',
      label: 'Isolated Build Smoke (build_site.py + Command Center --build-only)',
      ok: buildRes.ok,
      details: buildRes,
    });
  }

  // 7. Full Node.js + Python Test Suites
  if (!skipTests) {
    const rNode = runSubprocess('node', ['--test', '--test-reporter=tap', ...cli.NODE_TEST_FILES], { cwd: rootDir });
    const nodePassMatch = rNode.stdout.match(/# pass (\d+)/);
    const nodeFailMatch = rNode.stdout.match(/# fail (\d+)/);
    gates.push({
      id: 'node_tests',
      label: `Node.js Test Suites (${cli.NODE_TEST_FILES.length} files)`,
      ok: rNode.ok,
      durationMs: rNode.durationMs,
      details: {
        suites: cli.NODE_TEST_FILES.length,
        passed: nodePassMatch ? Number(nodePassMatch[1]) : 0,
        failed: nodeFailMatch ? Number(nodeFailMatch[1]) : 0,
      },
      error: rNode.ok ? '' : (rNode.stderr || rNode.stdout).slice(-800),
    });

    const rPy = runSubprocess(PYTHON, ['-m', 'unittest', 'discover', '-s', 'tests'], { cwd: rootDir });
    const pyRanMatch = (rPy.stderr + rPy.stdout).match(/Ran (\d+) tests?/);
    gates.push({
      id: 'python_tests',
      label: 'Python Test Suite (unittest discover -s tests)',
      ok: rPy.ok,
      durationMs: rPy.durationMs,
      details: {
        ran: pyRanMatch ? Number(pyRanMatch[1]) : 0,
      },
      error: rPy.ok ? '' : (rPy.stderr || rPy.stdout).slice(-800),
    });
  }

  const passedGates = gates.filter((g) => g.ok).length;
  const failedGates = gates.filter((g) => !g.ok).length;
  return {
    ok: failedGates === 0,
    version: '8.0.0',
    checkedAt: new Date().toISOString(),
    durationMs: Date.now() - startedAt,
    passedGates,
    totalGates: gates.length,
    gates,
  };
}

if (require.main === module) {
  const args = process.argv.slice(2);
  if (args.includes('--help') || args.includes('-h')) {
    console.log(
      'Perełki 1-Command Release Gate (npm run test:release)\n'
      + 'Użycie: node scripts/release_gate.js [--json] [--fast]\n\n'
      + 'Opcje:\n'
      + '  --json    Wypisz pełny raport JSON\n'
      + '  --fast    Pomiń pełne testy Python/Node (uruchom tylko bramki audytu, lint, readiness i smoke-build)\n',
    );
    process.exit(0);
  }
  const asJson = args.includes('--json');
  const skipTests = args.includes('--fast');

  runReleaseGate({ skipTests }).then((rep) => {
    if (asJson) {
      process.stdout.write(`${JSON.stringify(rep, null, 2)}\n`);
    } else {
      console.log('==============================================================================');
      console.log('🛡️  PEREŁKI UNIFIED RESELL MASTER v8 — 1-COMMAND RELEASE GATE');
      console.log('==============================================================================');
      for (const g of rep.gates) {
        const icon = g.ok ? '✅ [PASS]' : '❌ [FAIL]';
        const dur = g.durationMs ? ` (${(g.durationMs / 1000).toFixed(1)}s)` : '';
        console.log(`${icon} ${g.label}${dur}`);
        if (!g.ok && g.error) console.error(`    ${g.error}`);
        if (!g.ok && g.details && g.details.errors && g.details.errors.length) {
          for (const e of g.details.errors) console.error(`    - ${e}`);
        }
      }
      console.log('------------------------------------------------------------------------------');
      console.log(
        `WERDYKT: ${rep.ok ? '🟢 RELEASE GATE PASS' : '🔴 RELEASE GATE FAIL'} `
        + `(${rep.passedGates}/${rep.totalGates} bramek, ${(rep.durationMs / 1000).toFixed(1)}s)`,
      );
    }
    process.exit(rep.ok ? 0 : 1);
  }).catch((err) => {
    console.error(err);
    process.exit(1);
  });
}

module.exports = {
  SECRET_PATTERNS,
  auditStoresConfig,
  auditSecretsAndConflicts,
  auditHtmlCspAndSecurity,
  runIsolatedBuildSmoke,
  runReleaseGate,
};

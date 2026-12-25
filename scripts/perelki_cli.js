#!/usr/bin/env node
'use strict';

/**
 * Perelki Unified Resell Master v6 — 1-Command CLI Runner (`scripts/perelki_cli.js`).
 *
 * Powers `npm run scan:all`, `npm run scan:health`, `npm run digest:daily`,
 * `npm run alerts:dry-run`, `npm run lint:js`, and `npm run test:all`.
 *
 * Pure Node.js 22 (zero external npm dependencies, zero hardcoded secrets).
 */

const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');
const PYTHON = process.platform === 'win32' ? 'python' : 'python3';

const JS_SCRIPTS = [
  'scripts/lens_extractor.js',
  'scripts/code_extractor.js',
  'scripts/sku_extractor.js',
  'scripts/sniper_alerts.js',
  'scripts/flip_tracker.js',
  'scripts/antifake_detector.js',
  'scripts/platform_fees.js',
  'scripts/daily_digest.js',
  'scripts/price_diff_tracker.js',
  'scripts/resell_tax_pl.js',
  'scripts/import_cost_calc.js',
  'scripts/store_leaderboard.js',
  'scripts/circuit_breaker.js',
  'scripts/quick_flip_evaluator.js',
  'scripts/quick_flip_bookmarklet.js',
  'scripts/build_quick_flip_html.js',
  'scripts/brand_size_matrix.js',
  'scripts/live_readiness_check.js',
  'scripts/hype_calendar.js',
  'scripts/hold_vs_flip_advisor.js',
  'scripts/capital_allocator.js',
  'scripts/market_movers.js',
  'scripts/vault_backup.js',
  'scripts/store_smoke_matrix.js',
  'scripts/ui_pro_widgets.js',
  'scripts/command_center_server.js',
  'scripts/release_gate.js',
  'scripts/perelki_cli.js',
];

const NODE_TEST_FILES = [
  'tests/test_js_tools.test.js',
  'tests/test_antifake_and_pricing.test.js',
  'tests/test_price_diff_tracker.test.js',
  'tests/test_resell_finance_polish.test.js',
  'tests/test_circuit_breaker.test.js',
  'tests/test_quick_flip_evaluator.test.js',
  'tests/test_brand_size_matrix_and_chaos.test.js',
  'tests/test_wave7_readiness_and_hype.test.js',
  'tests/test_wave8_command_center_and_stores.test.js',
  'tests/test_hold_and_capital_allocator.test.js',
  'tests/test_ultimate_sync_release.test.js',
  'tests/test_market_movers_and_vault.test.js',
  'tests/test_final_sync_movers_vault.test.js',
  'tests/test_store_smoke_matrix.test.js',
  'tests/test_final_blitz_audit.test.js',
  'tests/test_ui_pro_widgets.test.js',
];

function runOrExit(cmd, args, { label = '', cwd = ROOT } = {}) {
  if (label) {
    process.stdout.write(`\n==> ${label}\n`);
  }
  const res = spawnSync(cmd, args, { cwd, stdio: 'inherit', env: process.env });
  if (res.error) {
    console.error(`Command failed (${cmd}): ${res.error.message}`);
    process.exit(1);
  }
  if (res.signal) {
    console.error(`Command terminated by signal (${cmd}): ${res.signal}`);
    process.exit(1);
  }
  if (res.status !== 0) {
    process.exit(res.status || 1);
  }
}

function getArg(args, flag, fallback = '') {
  const i = args.indexOf(flag);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
}

function cmdScanAll(extraArgs) {
  const dealsOut = getArg(extraArgs, '--output', 'data/multistore_deals.json');
  const prevOut = dealsOut.replace(/\.json$/i, '_prev.json');
  const absDeals = path.resolve(ROOT, dealsOut);
  const absPrev = path.resolve(ROOT, prevOut);
  if (fs.existsSync(absDeals)) {
    fs.copyFileSync(absDeals, absPrev);
  }

  const pyArgs = [
    '-m', 'scrapers.runner',
    '--config', 'config/stores.json',
    '--output', dealsOut,
    '--health', 'data/store_health.json',
    '--snapshots', 'data/price_snapshots.json',
    '--save-snapshots',
    '--mark-missing-oos',
    '--circuit-breaker', 'data/circuit_breaker.json',
    '--save-circuit-breaker',
    '--portfolio', process.env.FLIP_PORTFOLIO_FILE || 'data/flip_portfolio.json',
    '--html', 'build_master',
    ...extraArgs,
  ];
  runOrExit(PYTHON, pyArgs, { label: 'Running Unified 43-Store Scan + Circuit Breaker + Price-Drop/Restock + Dashboard' });
}

function cmdScanHealth(extraArgs) {
  const healthPath = path.resolve(ROOT, getArg(extraArgs, '--health', 'data/store_health.json'));
  const configPath = path.resolve(ROOT, getArg(extraArgs, '--config', 'config/stores.json'));
  const cbPath = path.resolve(ROOT, getArg(extraArgs, '--circuit-breaker', 'data/circuit_breaker.json'));
  const asJson = extraArgs.includes('--json');

  let cfg = { stores: [] };
  if (fs.existsSync(configPath)) {
    try {
      cfg = JSON.parse(fs.readFileSync(configPath, 'utf8')) || { stores: [] };
    } catch (err) {
      console.error(`Failed to parse stores config ${configPath}: ${err.message}`);
      cfg = { stores: [] };
    }
  }
  const configured = Array.isArray(cfg.stores) ? cfg.stores : [];
  const byLayer = { pl_retail: 0, eu_retail: 0, pl_resale: 0 };
  for (const s of configured) {
    byLayer[s.layer] = (byLayer[s.layer] || 0) + 1;
  }

  let health = null;
  if (fs.existsSync(healthPath)) {
    try {
      health = JSON.parse(fs.readFileSync(healthPath, 'utf8'));
    } catch {
      health = null;
    }
  }

  const cb = require('./circuit_breaker.js');
  const cbExists = fs.existsSync(cbPath);
  const cbSummary = cbExists
    ? new cb.CircuitBreakerStore(cbPath).summary({ totalConfigured: configured.length })
    : { open: 0, halfOpen: 0, closed: configured.length, openStores: [], massOutageDetected: false };

  const storesHealth = (health && Array.isArray(health.stores)) ? health.stores : [];
  // Preferuj live stan z data/circuit_breaker.json (np. po `circuit:reset` lub wygaśnięciu cooldownu)
  const circuitOpenCount = cbExists
    ? Number(cbSummary.open || 0)
    : Number((health && health.circuitOpen) || 0);
  const circuitHalfOpenCount = cbExists
    ? Number(cbSummary.halfOpen || 0)
    : Number((health && health.circuitHalfOpen) || 0);
  const report = {
    configuredStores: configured.length,
    enabledStores: configured.filter(s => s.enabled !== false).length,
    layers: byLayer,
    healthFileExists: Boolean(health),
    updatedAt: (health && (health.generatedAt || health.updatedAt)) || null,
    green: Number((health && health.green) || 0),
    yellow: Number((health && health.yellow) || 0),
    red: Number((health && health.red) || 0),
    circuitOpen: circuitOpenCount,
    circuitHalfOpen: circuitHalfOpenCount,
    massOutageDetected: Boolean(cbSummary.massOutageDetected),
    totalOffers: Number((health && health.totalOffers) || 0),
    storesNeedingAttention: storesHealth
      .filter(s => s.status === 'red' || s.status === 'yellow' || s.circuitState === 'open')
      .map(s => ({
        storeId: s.storeId,
        storeName: s.storeName || s.storeId,
        status: s.status,
        circuitState: s.circuitState || 'closed',
        cooldownRemainingMin: Number(s.cooldownRemainingMin || 0),
        httpStatus: s.httpStatus || 0,
        errorType: s.errorType || 'unknown',
      })),
  };

  if (asJson) {
    process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
    return;
  }

  process.stdout.write(`🩺 Perełki Store Health Summary (${report.configuredStores} skonfigurowanych / ${report.enabledStores} aktywnych)\n`);
  process.stdout.write(`   Warstwy: PL retail=${byLayer.pl_retail || 0} | EU→PL=${byLayer.eu_retail || 0} | PL resale=${byLayer.pl_resale || 0}\n`);
  if (!health) {
    process.stdout.write(`   Brak pliku zdrowia (${path.relative(ROOT, healthPath)}) — uruchom najpierw \`npm run scan:all\`.\n`);
    return;
  }
  process.stdout.write(`   Status:  🟢 ${report.green} OK | 🟡 ${report.yellow} Uwaga | 🔴 ${report.red} Błąd | ⏸ ${report.circuitOpen} Cooldown | Łącznie ofert: ${report.totalOffers}\n`);
  if (report.massOutageDetected) {
    process.stdout.write('   🚨 UWAGA: Wykryto masową awarię (>=65% sklepów w cooldownie) — sprawdź sieć runnera!\n');
  }
  if (report.storesNeedingAttention.length) {
    process.stdout.write('   Wymagają uwagi:\n');
    for (const st of report.storesNeedingAttention) {
      const icon = st.circuitState === 'open' ? '⏸' : (st.status === 'red' ? '🔴' : '🟡');
      const extra = st.circuitState === 'open' ? ` [COOLDOWN ${st.cooldownRemainingMin} min]` : '';
      process.stdout.write(`     ${icon} ${st.storeName} (${st.storeId}) — ${st.errorType} (HTTP ${st.httpStatus})${extra}\n`);
    }
  } else {
    process.stdout.write('   ✅ Wszystkie przeskanowane sklepy działają na zielono.\n');
  }
}

function cmdDigestDaily(extraArgs) {
  const hasDeals = extraArgs.includes('--deals');
  const hasPrev = extraArgs.includes('--prev');
  const hasHealth = extraArgs.includes('--health');
  const args = ['scripts/daily_digest.js'];
  if (!hasDeals) args.push('--deals', 'data/multistore_deals.json');
  if (!hasPrev && fs.existsSync(path.resolve(ROOT, 'data/multistore_deals_prev.json'))) {
    args.push('--prev', 'data/multistore_deals_prev.json');
  }
  if (!hasHealth) args.push('--health', 'data/store_health.json');
  args.push(...extraArgs);
  runOrExit('node', args, { label: 'Generating Daily Resell Market Digest' });
}

function cmdAlertsDryRun(extraArgs) {
  const inputFile = getArg(extraArgs, '--input', getArg(extraArgs, '-i', 'data/multistore_deals.json'));
  const absInput = path.resolve(ROOT, inputFile);
  if (!fs.existsSync(absInput)) {
    process.stdout.write(`${JSON.stringify({
      dryRun: true,
      inputFile,
      warning: 'Deals file not found yet. Run `npm run scan:all` first or pass `-- --input <path>`.',
      checked: 0,
      matchedThresholds: 0,
      sentCount: 0,
      skippedCount: 0,
    }, null, 2)}\n`);
    return;
  }
  const hasInput = extraArgs.includes('--input') || extraArgs.includes('-i');
  const args = ['scripts/sniper_alerts.js', '--dry-run'];
  if (!hasInput) args.push('--input', inputFile);
  args.push(...extraArgs.filter(a => a !== '--send'));
  runOrExit('node', args, { label: 'Running Sniper Alerts (Dry-Run)' });
}

function cmdLintJs() {
  for (const rel of JS_SCRIPTS) {
    runOrExit('node', ['--check', rel]);
  }
  const inlineCheck = `
import pathlib, re, subprocess, tempfile, json
for html_path in ("scanner/board7.html", "scanner/flip_dashboard.html", "scanner/quick_flip.html"):
    text = pathlib.Path(html_path).read_text(encoding="utf-8")
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", text, flags=re.S | re.I)
    assert scripts, f"No inline script in {html_path}"
    for s in scripts:
        if not s.strip():
            continue
        tmp = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
                tf.write(s)
                tmp = tf.name
            r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
            assert r.returncode == 0, f"Inline JS syntax error in {html_path}: {r.stderr}"
        finally:
            if tmp:
                pathlib.Path(tmp).unlink(missing_ok=True)
stores = json.loads(pathlib.Path("config/stores.json").read_text(encoding="utf-8"))["stores"]
assert len(stores) == 43, f"Expected 43 stores, got {len(stores)}"
bench = json.loads(pathlib.Path("data/resell_benchmarks.json").read_text(encoding="utf-8"))["models"]
assert len(bench) == 150, f"Expected 150 benchmarks, got {len(bench)}"
print(f"OK lint-js: {len(stores)} stores, {len(bench)} benchmarks, all ${JS_SCRIPTS.length} JS scripts & 3 inline HTML apps valid.")
`;
  runOrExit(PYTHON, ['-c', inlineCheck], { label: 'Checking inline HTML JS (3 apps), 43 stores & 150 benchmarks' });
}

function cmdTestAll() {
  cmdLintJs();
  runOrExit('node', ['--test', ...NODE_TEST_FILES], { label: 'Running all Node.js test suites' });
  runOrExit(PYTHON, ['-m', 'unittest', 'discover', '-s', 'tests'], { label: 'Running all Python unittest suites' });
  runOrExit(PYTHON, ['scripts/merge_data_json.py', '--verify'], { label: 'Verifying data/*.json integrity' });
}

function printHelp() {
  process.stdout.write(
    'Perelki Unified Resell Master v9 CLI\n'
    + 'Usage: node scripts/perelki_cli.js <command> [options]\n\n'
    + 'Commands:\n'
    + '  scan-all        Run full 43-store scan + Circuit Breaker + Price-Drop/Restock + Fast Flip Dashboard\n'
    + '  scan-health     Print 43-store Health Monitor & Circuit Breaker status summary (--json supported)\n'
    + '  digest-daily    Generate Daily Resell Market Digest (Markdown/Telegram/Discord/JSON)\n'
    + '  alerts-dry-run  Run Sniper Alerts in safe dry-run mode (never sends messages)\n'
    + `  lint-js         Run node --check on all ${JS_SCRIPTS.length} JS scripts & 3 inline HTML apps + config validation\n`
    + '  test-all        Run full Python + Node.js test suite + data integrity checks\n',
  );
}

if (require.main === module) {
  const [cmd, ...rest] = process.argv.slice(2);
  if (!cmd || cmd === '--help' || cmd === '-h' || cmd === 'help') {
    printHelp();
    process.exit(0);
  }
  if (cmd === 'scan-all') cmdScanAll(rest);
  else if (cmd === 'scan-health') cmdScanHealth(rest);
  else if (cmd === 'digest-daily') cmdDigestDaily(rest);
  else if (cmd === 'alerts-dry-run') cmdAlertsDryRun(rest);
  else if (cmd === 'lint-js') cmdLintJs();
  else if (cmd === 'test-all') cmdTestAll();
  else {
    console.error(`Unknown command: ${cmd}`);
    printHelp();
    process.exit(2);
  }
}

module.exports = { JS_SCRIPTS, NODE_TEST_FILES };

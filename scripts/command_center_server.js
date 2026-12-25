#!/usr/bin/env node
'use strict';

/**
 * Perelki Wave 8 — 1-Command Local Web Resell Command Center Launcher (`npm start`).
 * (`scripts/command_center_server.js`)
 *
 * Uruchamia kompletny lokalny Command Center na http://127.0.0.1:4343/ łączący w jednym UI:
 *   - ⚡ Fast Flip Feed + Health Dashboard (wszystkie 43 sklepy PL/EU/P2P + Circuit Breaker)
 *   - 💼 Flip Portfolio & Profit Tracker (zysk netto PLN, ROI %, czas obrotu)
 *   - 🇵🇱 Finanse PL (NDG 2026 kwartalny / 2025 miesięczny / DAC7 / CSV UTF-8 BOM) & Cło UK/EU + Leaderboard
 *   - 📅 Seasonal Hype Calendar (Q1–Q4) & Wizualna Mapa Opłacalności Rozmiarów EU
 *   - 🎯 Quick-Flip Live Evaluator & 100% Read-Only Browser Bookmarklet (`/quick_flip.html`)
 *   - 🚦 Live API Endpoints (`/api/status`, `/api/health`, `/api/readiness`, `/api/hype`,
 *     `/api/portfolio`, `/api/deals`, `/api/stores`, `/api/quickflip`)
 *
 * Bezpieczeństwo:
 *   - Bindowanie wyłącznie do `127.0.0.1` (localhost-only).
 *   - Tylko odczyt (`GET` / `HEAD`), twarda ochrona przed path traversal i wyciekiem sekretów.
 *   - Pure Node.js 22 (ZERO zewnętrznych zależności npm, ZERO zakodowanych sekretów).
 */

const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const cb = require('./circuit_breaker.js');
const hype = require('./hype_calendar.js');
const readiness = require('./live_readiness_check.js');
const taxPl = require('./resell_tax_pl.js');
const quickFlip = require('./quick_flip_evaluator.js');

const ROOT = path.resolve(__dirname, '..');
const DEFAULT_HOST = '127.0.0.1';
const DEFAULT_PORT = 4343;

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
};

function safeInlineJson(obj) {
  return JSON.stringify(obj)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
}

function readJsonSafe(filePath, fallback = null) {
  try {
    if (!filePath || !fs.existsSync(filePath)) return fallback;
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return fallback;
  }
}

function loadStoresMetadata(configPath = path.join(ROOT, 'config', 'stores.json')) {
  const cfg = readJsonSafe(configPath, { stores: [] });
  const stores = Array.isArray(cfg.stores) ? cfg.stores : [];
  const layers = { pl_retail: 0, eu_retail: 0, pl_resale: 0 };
  for (const s of stores) {
    if (layers[s.layer] !== undefined) layers[s.layer] += 1;
    else layers[s.layer] = 1;
  }
  return {
    total: stores.length,
    enabled: stores.filter((s) => s.enabled !== false).length,
    layers,
    stores: stores.map((s) => ({
      id: s.id,
      name: s.name,
      layer: s.layer,
      country: s.country || 'PL',
      currency: s.currency || 'PLN',
      shippingCost: Number(s.shippingCost || 0),
      freeShippingFrom: s.freeShippingFrom ?? null,
      enabled: s.enabled !== false,
    })),
  };
}

/**
 * Buduje deterministyczny snapshot Command Center z istniejących plików `data/*` oraz `config/stores.json`
 * (działa czysto nawet przy świeżej instalacji przed pierwszym skanem!).
 */
function buildCommandCenterSnapshot({
  rootDir = ROOT,
  configPath = path.join(rootDir, 'config', 'stores.json'),
  dealsPath = path.join(rootDir, 'data', 'multistore_deals.json'),
  healthPath = path.join(rootDir, 'data', 'store_health.json'),
  portfolioPath = path.join(rootDir, 'data', 'flip_portfolio.json'),
  cbPath = path.join(rootDir, 'data', 'circuit_breaker.json'),
} = {}) {
  const storesMeta = loadStoresMetadata(configPath);
  const existingDeals = readJsonSafe(dealsPath, null);
  const existingHealth = readJsonSafe(healthPath, null);
  const existingPortfolio = readJsonSafe(portfolioPath, null);

  const cbSummary = fs.existsSync(cbPath)
    ? new cb.CircuitBreakerStore(cbPath).summary({ totalConfigured: storesMeta.total })
    : { open: 0, halfOpen: 0, closed: storesMeta.total, openStores: [], massOutageDetected: false };

  const openByStore = new Map((cbSummary.openStores || []).map((x) => [x.storeId, x]));

  let health = existingHealth;
  if (!health || !Array.isArray(health.stores) || !health.stores.length) {
    const baselineStores = storesMeta.stores.map((s) => {
      const opened = openByStore.get(s.id);
      return {
        storeId: s.id,
        storeName: s.name,
        layer: s.layer,
        status: opened ? 'yellow' : 'green',
        offersCount: 0,
        httpStatus: opened ? Number(opened.lastHttpStatus || 403) : 200,
        latencyMs: 0,
        errorType: opened ? 'circuit_open' : 'none',
        circuitState: opened ? 'open' : 'closed',
        cooldownRemainingMin: opened ? Number(opened.remainingMin || 0) : 0,
        tripCount: opened ? Number(opened.tripCount || 1) : 0,
        skippedByCircuit: Boolean(opened),
      };
    });
    health = {
      generatedAt: new Date().toISOString(),
      totalStores: baselineStores.length,
      green: baselineStores.filter((x) => x.status === 'green').length,
      yellow: baselineStores.filter((x) => x.status === 'yellow').length,
      red: 0,
      circuitOpen: cbSummary.open,
      circuitHalfOpen: cbSummary.halfOpen,
      skippedByCircuit: cbSummary.open,
      totalOffers: 0,
      stores: baselineStores,
    };
  }

  const pfItems = Array.isArray(existingPortfolio)
    ? existingPortfolio
    : (existingPortfolio && Array.isArray(existingPortfolio.items) ? existingPortfolio.items : []);

  const baseDeals = existingDeals && typeof existingDeals === 'object' ? existingDeals : {};
  return {
    version: '8.0.0',
    generatedAt: baseDeals.generatedAt || new Date().toISOString(),
    storesConfigured: storesMeta.total,
    storesScanned: baseDeals.storesScanned || storesMeta.enabled,
    enabledBrands: baseDeals.enabledBrands || ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    arbitrage: Array.isArray(baseDeals.arbitrage) ? baseDeals.arbitrage : [],
    offers: Array.isArray(baseDeals.offers) ? baseDeals.offers : [],
    priceDiff: baseDeals.priceDiff || null,
    resellStats: {
      ...(baseDeals.resellStats || {}),
      circuitOpenStores: cbSummary.open,
    },
    circuitBreaker: {
      enabled: true,
      ...cbSummary,
    },
    health,
    portfolio: { items: pfItems },
  };
}

/**
 * Generuje/aktualizuje `build_master/index.html`, `build_master/data.json` i `build_master/quick_flip.html`.
 */
function ensureCommandCenterBuild({
  rootDir = ROOT,
  outDir = path.join(rootDir, 'build_master'),
  forceRebuild = false,
  snapshotOptions = {},
} = {}) {
  fs.mkdirSync(outDir, { recursive: true });
  const indexPath = path.join(outDir, 'index.html');
  const dataPath = path.join(outDir, 'data.json');
  const qfDestPath = path.join(outDir, 'quick_flip.html');
  const qfSrcPath = path.join(rootDir, 'scanner', 'quick_flip.html');
  const tplPath = path.join(rootDir, 'scanner', 'flip_dashboard.html');

  const shouldBuild = forceRebuild || !fs.existsSync(indexPath) || !fs.existsSync(dataPath);
  let snapshot = null;
  if (shouldBuild) {
    snapshot = buildCommandCenterSnapshot({ rootDir, ...snapshotOptions });
    const tpl = fs.readFileSync(tplPath, 'utf8');
    const html = tpl.replace('/*DASHBOARD_DATA*/null', safeInlineJson(snapshot));
    fs.writeFileSync(indexPath, html, 'utf8');
    fs.writeFileSync(dataPath, `${JSON.stringify(snapshot, null, 2)}\n`, 'utf8');
  }
  if (fs.existsSync(qfSrcPath) && (forceRebuild || !fs.existsSync(qfDestPath))) {
    fs.copyFileSync(qfSrcPath, qfDestPath);
  }
  return {
    outDir,
    indexPath,
    dataPath,
    quickFlipPath: qfDestPath,
    rebuilt: shouldBuild,
    storesConfigured: snapshot ? snapshot.storesConfigured : loadStoresMetadata(path.join(rootDir, 'config', 'stores.json')).total,
  };
}

function sendJson(res, statusCode, payload) {
  const body = `${JSON.stringify(payload, null, 2)}\n`;
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'no-referrer',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function sendFile(res, filePath, method = 'GET') {
  const ext = path.extname(filePath).toLowerCase();
  const content = fs.readFileSync(filePath);
  res.writeHead(200, {
    'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
    'Content-Length': content.length,
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'no-referrer',
    'Cache-Control': 'no-cache',
  });
  if (method === 'HEAD') {
    res.end();
  } else {
    res.end(content);
  }
}

/**
 * Tworzy instancję lokalnego serwera HTTP Web Resell Command Center (testowalna na porcie 0).
 */
function createCommandCenterServer(options = {}) {
  const rootDir = options.rootDir || ROOT;
  const outDir = options.outDir || path.join(rootDir, 'build_master');
  const configPath = options.configPath || path.join(rootDir, 'config', 'stores.json');
  const dealsPath = options.dealsPath || path.join(rootDir, 'data', 'multistore_deals.json');
  const healthPath = options.healthPath || path.join(rootDir, 'data', 'store_health.json');
  const portfolioPath = options.portfolioPath || path.join(rootDir, 'data', 'flip_portfolio.json');
  const cbPath = options.cbPath || path.join(rootDir, 'data', 'circuit_breaker.json');
  const envPath = options.envPath || path.join(rootDir, '.env');
  const buildInfo = ensureCommandCenterBuild({
    rootDir,
    outDir,
    forceRebuild: Boolean(options.forceRebuild),
    snapshotOptions: { configPath, dealsPath, healthPath, portfolioPath, cbPath },
  });

  const resolvedOutDir = path.resolve(outDir);

  const server = http.createServer(async (req, res) => {
    try {
      const method = String(req.method || 'GET').toUpperCase();
      if (method !== 'GET' && method !== 'HEAD') {
        sendJson(res, 405, { ok: false, error: 'Method Not Allowed (read-only Command Center server)' });
        return;
      }

      const rawUrl = String(req.url || '/');
      if (rawUrl.includes('\0') || /%2e%2e|\.\./i.test(rawUrl)) {
        sendJson(res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }

      const parsedUrl = new URL(rawUrl, 'http://127.0.0.1');
      const pathname = parsedUrl.pathname;

      // --- API Endpoints ---
      if (pathname === '/api/status') {
        const meta = loadStoresMetadata(configPath);
        const cbSum = fs.existsSync(cbPath)
          ? new cb.CircuitBreakerStore(cbPath).summary({ totalConfigured: meta.total })
          : { open: 0, halfOpen: 0, closed: meta.total, massOutageDetected: false };
        sendJson(res, 200, {
          ok: true,
          service: 'Perelki Web Resell Command Center',
          version: '8.0.0',
          configuredStores: meta.total,
          enabledStores: meta.enabled,
          layers: meta.layers,
          circuitBreaker: cbSum,
          modules: [
            'fast_flip_feed',
            'store_health_43',
            'flip_portfolio',
            'quick_flip_evaluator',
            'ndg_jdg_tax_pl',
            'uk_eu_customs',
            'win_rate_leaderboard',
            'seasonal_hype_calendar',
            'live_readiness_switchboard',
          ],
          endpoints: [
            '/',
            '/quick_flip.html',
            '/api/status',
            '/api/stores',
            '/api/health',
            '/api/readiness',
            '/api/hype',
            '/api/portfolio',
            '/api/deals',
            '/api/quickflip',
          ],
        });
        return;
      }

      if (pathname === '/api/stores') {
        sendJson(res, 200, loadStoresMetadata(configPath));
        return;
      }

      if (pathname === '/api/health') {
        const snap = buildCommandCenterSnapshot({ rootDir, configPath, dealsPath, healthPath, portfolioPath, cbPath });
        sendJson(res, 200, {
          ok: true,
          storesConfigured: snap.storesConfigured,
          circuitBreaker: snap.circuitBreaker,
          health: snap.health,
        });
        return;
      }

      if (pathname === '/api/readiness') {
        const rep = await readiness.runLiveReadinessCheck({
          envPath,
          configPath,
          cbPath,
          dealsPath,
          benchmarksPath: path.join(rootDir, 'data', 'resell_benchmarks.json'),
          skuCachePath: path.join(rootDir, 'data', 'sku_price_cache.json'),
          gitignorePath: path.join(rootDir, '.gitignore'),
        });
        sendJson(res, 200, rep);
        return;
      }

      if (pathname === '/api/hype') {
        const monthParam = parsedUrl.searchParams.get('month');
        const quarterParam = parsedUrl.searchParams.get('quarter');
        const silParam = parsedUrl.searchParams.get('silhouette') || 'nike_dunk_low';
        const month = monthParam ? Number(monthParam) : null;
        sendJson(res, 200, {
          ok: true,
          snapshot: hype.getSeasonalSnapshot({ month, quarter: quarterParam || null }),
          heatmap: hype.getSizeValueHeatmap(silParam),
        });
        return;
      }

      if (pathname === '/api/portfolio') {
        const pfRaw = readJsonSafe(portfolioPath, { items: [] });
        const items = Array.isArray(pfRaw) ? pfRaw : (Array.isArray(pfRaw.items) ? pfRaw.items : []);
        const year = Number(parsedUrl.searchParams.get('year') || 2026);
        const finance = taxPl.analyzeResellerFinances(items, { year });
        sendJson(res, 200, { ok: true, count: items.length, items, finance });
        return;
      }

      if (pathname === '/api/deals') {
        const snap = buildCommandCenterSnapshot({ rootDir, configPath, dealsPath, healthPath, portfolioPath, cbPath });
        sendJson(res, 200, {
          ok: true,
          generatedAt: snap.generatedAt,
          storesConfigured: snap.storesConfigured,
          arbitrageCount: snap.arbitrage.length,
          offersCount: snap.offers.length,
          arbitrage: snap.arbitrage,
          offers: snap.offers,
        });
        return;
      }

      if (pathname === '/api/quickflip') {
        const price = Number(parsedUrl.searchParams.get('price') || 0);
        if (!Number.isFinite(price) || price <= 0) {
          sendJson(res, 400, { ok: false, error: 'Missing positive `price` query parameter' });
          return;
        }
        const evalRes = quickFlip.evaluateQuickFlip({
          price,
          currency: parsedUrl.searchParams.get('currency') || 'PLN',
          source: parsedUrl.searchParams.get('source') || 'vinted',
          sku: parsedUrl.searchParams.get('sku') || '',
          size: parsedUrl.searchParams.get('size') || '43',
          title: parsedUrl.searchParams.get('title') || '',
          description: parsedUrl.searchParams.get('desc') || '',
          condition: parsedUrl.searchParams.get('condition') || 'DS',
          taxMode: parsedUrl.searchParams.get('tax') || 'ryczalt_3',
        });
        sendJson(res, 200, { ok: true, evaluation: evalRes });
        return;
      }

      // --- Static UI Routes ---
      if (pathname === '/board.html') {
        const boardPath = path.join(rootDir, 'build7', 'index.html');
        if (fs.existsSync(boardPath)) {
          sendFile(res, boardPath, method);
        } else {
          sendJson(res, 404, { ok: false, error: 'build7/index.html not built yet — run `python3 scripts/build_site.py build7`' });
        }
        return;
      }

      const relTarget = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
      const fullPath = path.resolve(resolvedOutDir, relTarget);
      if (!fullPath.startsWith(resolvedOutDir + path.sep) && fullPath !== resolvedOutDir) {
        sendJson(res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }
      if (fs.existsSync(fullPath) && fs.statSync(fullPath).isFile()) {
        sendFile(res, fullPath, method);
        return;
      }
      sendJson(res, 404, { ok: false, error: `Not Found: ${pathname}` });
    } catch (err) {
      sendJson(res, 500, { ok: false, error: err && err.message ? err.message : 'Internal server error' });
    }
  });

  server._buildInfo = buildInfo;
  return server;
}

function getArg(args, flag, fallback = '') {
  const i = args.indexOf(flag);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
}

if (require.main === module) {
  const args = process.argv.slice(2);
  if (args.includes('--help') || args.includes('-h')) {
    console.log(
      'Perełki Web Resell Command Center Launcher (npm start)\n'
      + 'Użycie: node scripts/command_center_server.js [opcje]\n\n'
      + 'Opcje:\n'
      + '  --port <N>      Port lokalny (domyślnie 4343 lub env PORT)\n'
      + '  --out <dir>     Katalog builda UI (domyślnie build_master)\n'
      + '  --rebuild       Wymuś przebudowanie snapshotu Command Center przed startem\n'
      + '  --build-only    Zbuduj build_master/index.html + quick_flip.html i zakończ\n',
    );
    process.exit(0);
  }

  const outDir = path.resolve(ROOT, getArg(args, '--out', 'build_master'));
  const forceRebuild = args.includes('--rebuild') || args.includes('--build-only');

  if (args.includes('--build-only')) {
    const info = ensureCommandCenterBuild({ outDir, forceRebuild: true });
    console.log(JSON.stringify({ ok: true, ...info }, null, 2));
    process.exit(0);
  }

  const port = Number(getArg(args, '--port', process.env.PORT || String(DEFAULT_PORT)));
  const server = createCommandCenterServer({ outDir, forceRebuild });

  server.listen(port, DEFAULT_HOST, () => {
    const addr = server.address();
    const actualPort = addr && typeof addr === 'object' ? addr.port : port;
    const base = `http://${DEFAULT_HOST}:${actualPort}`;
    const storesTotal = server._buildInfo ? server._buildInfo.storesConfigured : 43;
    console.log('==============================================================================');
    console.log(`🚀 PEREŁKI WEB RESELL COMMAND CENTER v8 (${storesTotal} SKLEPÓW PL/EU/P2P)`);
    console.log('==============================================================================');
    console.log(`  ⚡ Command Center (Feed + Health 43 + Portfolio + Finanse + Hype): ${base}/`);
    console.log(`  🎯 Quick-Flip Live Evaluator & Bookmarklet:                        ${base}/quick_flip.html`);
    console.log(`  🚦 Live Readiness Switchboard API (GO/NO-GO):                      ${base}/api/readiness`);
    console.log(`  🩺 Store Health & Circuit Breaker API:                             ${base}/api/health`);
    console.log(`  📅 Seasonal Hype Calendar & EU Heatmap API:                        ${base}/api/hype`);
    console.log(`  💼 Flip Portfolio & PL NDG/JDG Tax API:                            ${base}/api/portfolio`);
    console.log('------------------------------------------------------------------------------');
    console.log('  Zatrzymaj serwer kombinacją Ctrl+C.');
  });

  const shutdown = () => {
    server.close(() => process.exit(0));
  };
  process.on('SIGINT', shutdown);
  process.on('SIGTERM', shutdown);
}

module.exports = {
  DEFAULT_HOST,
  DEFAULT_PORT,
  loadStoresMetadata,
  buildCommandCenterSnapshot,
  ensureCommandCenterBuild,
  createCommandCenterServer,
};

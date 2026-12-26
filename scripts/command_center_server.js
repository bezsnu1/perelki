#!/usr/bin/env node
'use strict';

/**
 * Perelki Unified Resell Master v8 — 1-Command Local Web Resell Command Center Launcher (`npm start`).
 * (`scripts/command_center_server.js`)
 *
 * Uruchamia kompletny lokalny Command Center na http://127.0.0.1:4343/ łączący w jednym UI:
 *   - ⚡ Fast Flip Feed + Health Dashboard (wszystkie 43 sklepy PL/EU/P2P + Circuit Breaker)
 *   - 💼 Flip Portfolio & Profit Tracker (zysk netto PLN, ROI %, czas obrotu)
 *   - 🇵🇱 Finanse PL (NDG 2026 kwartalny / 2025 miesięczny / DAC7 / CSV UTF-8 BOM) & Cło UK/EU + Leaderboard
 *   - 📅 Seasonal Hype Calendar (Q1–Q4) & Wizualna Mapa Opłacalności Rozmiarów EU
 *   - 💎 Deadstock Hold-vs-Flip Forecaster (`adviseHoldVsFlip`) & 0-1 Knapsack Capital Allocator (`optimizeBasket`)
 *   - 🎯 Quick-Flip Live Evaluator & 100% Read-Only Browser Bookmarklet (`/quick_flip.html`)
 *   - 🚦 Live API Endpoints (`/api/status`, `/api/stores`, `/api/health`, `/api/readiness`,
 *     `/api/hype`, `/api/portfolio`, `/api/deals`, `/api/quickflip`, `/api/hold-advisor`, `/api/capital-allocator`)
 *
 * Bezpieczeństwo:
 *   - Bindowanie wyłącznie do `127.0.0.1` (localhost-only).
 *   - Tylko odczyt (`GET` / `HEAD` + ścisły preflight `OPTIONS` dla localhost).
 *   - Rygorystyczny CSP (`default-src 'none'`), `Cross-Origin-Resource-Policy: same-origin`,
 *     ścisły CORS localhost-only (blokada `403` obcych `Origin` na `/api/*`, NIGDY `Access-Control-Allow-Origin: *`).
 *   - Twarda ochrona przed path traversal (`403`) i wyciekiem sekretów.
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
const holdAdvisor = require('./hold_vs_flip_advisor.js');
const capitalAllocator = require('./capital_allocator.js');
const marketMovers = require('./market_movers.js');
const vaultBackup = require('./vault_backup.js');
const smokeMatrix = require('./store_smoke_matrix.js');

const ROOT = path.resolve(__dirname, '..');
const DEFAULT_HOST = '127.0.0.1';
const DEFAULT_PORT = 4343;

const LOCALHOST_ORIGIN_RX = /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d{1,5})?$/i;
const LOCALHOST_HOST_RX = /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$/i;

const HTML_CSP = [
  "default-src 'none'",
  "style-src 'unsafe-inline'",
  "script-src 'unsafe-inline'",
  'img-src https: data:',
  "connect-src 'self'",
  "base-uri 'none'",
  "form-action 'none'",
  "frame-ancestors 'self'",
].join('; ');

const API_CSP = "default-src 'none'; frame-ancestors 'none'";

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
};

/**
 * Curated 6-brand demo pool used by `/api/capital-allocator` ONLY when no live
 * `data/multistore_deals.json` arbitrage deals exist yet (e.g. fresh checkout before first scan).
 */
const DEMO_ALLOCATOR_POOL = [
  {
    sku: 'DH6927-111',
    brand: 'Jordan',
    title: 'Air Jordan 4 Retro Military Black',
    size: '43',
    source: 'skstore_pl',
    sourceName: 'Sklep Koszykarza',
    buyCostPln: 720,
    netProfitPln: 390,
    condition: 'DS',
  },
  {
    sku: 'M2002RDA',
    brand: 'New Balance',
    title: 'New Balance 2002R Protection Pack Rain Cloud',
    size: '43',
    source: 'footshop_eu',
    sourceName: 'Footshop (CZ/EU)',
    buyCostPln: 420,
    netProfitPln: 280,
    condition: 'DS',
  },
  {
    sku: 'L41086600',
    brand: 'Salomon',
    title: 'Salomon XT-6 Black Phantom',
    size: '43 1/3',
    source: 'slamjam_eu',
    sourceName: 'Slam Jam (IT/EU)',
    buyCostPln: 460,
    netProfitPln: 255,
    condition: 'DS',
  },
  {
    sku: '1201A019-108',
    brand: 'Asics',
    title: 'Asics Gel-Kayano 14 Cream Black',
    size: '43.5',
    source: 'runcolors_pl',
    sourceName: 'RunColors',
    buyCostPln: 490,
    netProfitPln: 265,
    condition: 'DS',
  },
  {
    sku: 'U9060MAC',
    brand: 'New Balance',
    title: 'New Balance 9060 Sea Salt',
    size: '42.5',
    source: 'queens_eu',
    sourceName: 'Queens (CZ/EU)',
    buyCostPln: 470,
    netProfitPln: 240,
    condition: 'DS',
  },
  {
    sku: 'DD1391-100',
    brand: 'Nike',
    title: 'Nike Dunk Low Retro Panda',
    size: '43',
    source: 'ataf_pl',
    sourceName: 'ATAF',
    buyCostPln: 290,
    netProfitPln: 115,
    condition: 'DS',
  },
  {
    sku: 'B75806',
    brand: 'adidas',
    title: 'adidas Samba OG Cloud White',
    size: '38 2/3',
    source: 'naked_cph_eu',
    sourceName: 'Naked Copenhagen',
    buyCostPln: 310,
    netProfitPln: 145,
    condition: 'DS',
  },
  {
    sku: 'DZ5485-612',
    brand: 'Jordan',
    title: 'Air Jordan 1 Retro High OG Lost & Found',
    size: '44',
    source: 'basketzone_pl',
    sourceName: 'BasketZone',
    buyCostPln: 780,
    netProfitPln: 340,
    condition: 'DS',
  },
];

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

function isAllowedLocalhostOrigin(origin) {
  if (!origin) return true;
  return LOCALHOST_ORIGIN_RX.test(String(origin).trim());
}

function buildSecurityHeaders(req, { isHtml = false } = {}) {
  const origin = req && req.headers ? String(req.headers.origin || '').trim() : '';
  const headers = {
    'Content-Security-Policy': isHtml ? HTML_CSP : API_CSP,
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'SAMEORIGIN',
    'Referrer-Policy': 'no-referrer',
    'Cross-Origin-Resource-Policy': 'same-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
    Vary: 'Origin',
  };
  if (origin && isAllowedLocalhostOrigin(origin)) {
    headers['Access-Control-Allow-Origin'] = origin;
    headers['Access-Control-Allow-Methods'] = 'GET, HEAD, OPTIONS';
  }
  return headers;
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
        status: opened ? 'yellow' : 'unknown',
        offersCount: 0,
        httpStatus: opened ? Number(opened.lastHttpStatus || 0) : null,
        latencyMs: 0,
        errorType: opened ? 'circuit_open' : 'not_scanned',
        circuitState: opened ? 'open' : 'closed',
        cooldownRemainingMin: opened ? Number(opened.remainingMin || 0) : 0,
        tripCount: opened ? Number(opened.tripCount || 1) : 0,
        skippedByCircuit: Boolean(opened),
      };
    });
    health = {
      generatedAt: new Date().toISOString(),
      totalStores: baselineStores.length,
      green: 0,
      unknown: baselineStores.filter((x) => x.status === 'unknown').length,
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
    commandCenter: true,
    storesConfigured: storesMeta.total,
    hasBoard: fs.existsSync(path.join(rootDir, 'build7', 'index.html')),
    storesScanned: baseDeals.storesScanned ?? 0,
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
    // Match scrapers/dashboard.py. Replace only template markers, never user-supplied strings.
    const engines = ['platform_fees', 'import_cost_calc', 'brand_size_matrix', 'hold_vs_flip_advisor',
      'capital_allocator', 'resell_tax_pl', 'store_smoke_matrix', 'ui_pro_widgets'];
    const bundle = engines.map(name => fs.readFileSync(path.join(rootDir, 'scripts', name + '.js'), 'utf8')
      .replace(/^#!.*\r?\n/, '')).join('\n;\n').replace(/<\/script/gi, '<\\/script');
    const slots = {
      '/*PRO_ENGINES_JS*/': bundle,
      '/*BENCHMARKS_DATA*/null': safeInlineJson(JSON.parse(fs.readFileSync(path.join(rootDir, 'data', 'resell_benchmarks.json'), 'utf8'))),
      '/*DASHBOARD_DATA*/null': safeInlineJson(snapshot),
    };
    const html = tpl.replace(/\/\*(?:PRO_ENGINES_JS|BENCHMARKS_DATA|DASHBOARD_DATA)\*\/(?:null)?/g, key => slots[key]);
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

function sendJson(req, res, statusCode, payload) {
  const body = `${JSON.stringify(payload, null, 2)}\n`;
  res.writeHead(statusCode, {
    ...buildSecurityHeaders(req, { isHtml: false }),
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  if (req && String(req.method || '').toUpperCase() === 'HEAD') {
    res.end();
  } else {
    res.end(body);
  }
}

function sendFile(req, res, filePath, method = 'GET') {
  const ext = path.extname(filePath).toLowerCase();
  const content = fs.readFileSync(filePath);
  res.writeHead(200, {
    ...buildSecurityHeaders(req, { isHtml: ext === '.html' }),
    'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
    'Content-Length': content.length,
    'Cache-Control': 'no-cache',
  });
  if (method === 'HEAD') {
    res.end();
  } else {
    res.end(content);
  }
}

function mapDealToAllocatorOffer(d) {
  const sizes = Array.isArray(d.hotSizes) && d.hotSizes.length
    ? d.hotSizes
    : (Array.isArray(d.sizesEU) ? d.sizesEU : []);
  return {
    sku: d.sku || d.styleCode || '',
    brand: d.brand || '',
    title: d.title || `${d.brand || ''} ${d.model || ''}`.trim(),
    size: d.size || d.sizeEU || sizes[0] || '43',
    source: d.source || '',
    sourceName: d.sourceName || d.source || '',
    buyCostPln: Number(d.buyCostPln ?? d.totalCostPLN ?? d.buyPricePLN ?? d.pricePLN ?? 0),
    netProfitPln: Number(d.netProfitPln ?? d.bestNetProfitPLN ?? d.netProfitPLN ?? 0),
    marketResalePln: Number(d.marketResalePln ?? d.resaleReferencePLN ?? d.marketMedianPLN ?? 0) || undefined,
    condition: d.condition || 'DS',
    antiFakeBlocked: Boolean(d.antiFakeBlocked),
    riskScore: Number(d.antiFakeRiskScore ?? d.riskScore ?? 0),
  };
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
  const skuCachePath = options.skuCachePath || path.join(rootDir, 'data', 'sku_price_cache.json');
  const backupDir = options.backupDir || path.join(rootDir, 'backups');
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
      const hostHeader = req.headers ? String(req.headers.host || '').trim() : '';
      const origin = req.headers ? String(req.headers.origin || '').trim() : '';
      const fetchSite = req.headers ? String(req.headers['sec-fetch-site'] || '').trim().toLowerCase() : '';

      // Ochrona przed DNS rebinding: akceptuj wyłącznie Host localhost / 127.0.0.1 / [::1]
      if (hostHeader && !LOCALHOST_HOST_RX.test(hostHeader)) {
        sendJson(req, res, 403, { ok: false, error: 'Forbidden Host header (localhost-only Command Center)' });
        return;
      }

      // Ścisły CORS localhost-only: blokuj obce Origin na każdym zapytaniu (ochrona przed cross-origin exfiltracją!)
      if (origin && !isAllowedLocalhostOrigin(origin)) {
        sendJson(req, res, 403, { ok: false, error: 'Cross-origin request blocked (localhost-only Command Center)' });
        return;
      }

      if (method === 'OPTIONS') {
        res.writeHead(204, {
          ...buildSecurityHeaders(req, { isHtml: false }),
          'Access-Control-Max-Age': '600',
        });
        res.end();
        return;
      }

      if (method !== 'GET' && method !== 'HEAD') {
        sendJson(req, res, 405, { ok: false, error: 'Method Not Allowed (read-only Command Center server)' });
        return;
      }

      const rawUrl = String(req.url || '/');
      if (rawUrl.includes('\0')) {
        sendJson(req, res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }
      const rawPathPart = rawUrl.split(/[?#]/)[0];
      if (/(?:%2e%2e|\.%2e|%2e\.|\.\.)/i.test(rawPathPart)) {
        sendJson(req, res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }

      let parsedUrl;
      try {
        parsedUrl = new URL(rawUrl, 'http://127.0.0.1');
      } catch {
        sendJson(req, res, 400, { ok: false, error: 'Malformed request URL' });
        return;
      }
      const pathname = parsedUrl.pathname;
      if (/(?:^|\/)\.\.(?:\/|$)/.test(pathname) || pathname.includes('\0')) {
        sendJson(req, res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }
      if (pathname.startsWith('/api/') && fetchSite === 'cross-site') {
        sendJson(req, res, 403, { ok: false, error: 'Cross-site API request blocked' });
        return;
      }

      // --- API Endpoints ---
      if (pathname === '/api/status') {
        const meta = loadStoresMetadata(configPath);
        const cbSum = fs.existsSync(cbPath)
          ? new cb.CircuitBreakerStore(cbPath).summary({ totalConfigured: meta.total })
          : { open: 0, halfOpen: 0, closed: meta.total, massOutageDetected: false };
        sendJson(req, res, 200, {
          ok: true,
          service: 'Perelki Web Resell Command Center',
          version: '8.0.0',
          configuredStores: meta.total,
          enabledStores: meta.enabled,
          layers: meta.layers,
          circuitBreaker: cbSum,
          security: {
            localhostOnly: true,
            readOnly: true,
            cspEnforced: true,
            strictLocalhostCors: true,
            dnsRebindingProtected: true,
          },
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
            'hold_vs_flip_advisor',
            'knapsack_capital_allocator',
            'time_series_market_movers',
            'sha256_vault_backup',
            'store_smoke_matrix_43',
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
            '/api/hold-advisor',
            '/api/capital-allocator',
            '/api/market-movers',
            '/api/vault-status',
            '/api/smoke-matrix',
          ],
        });
        return;
      }

      if (pathname === '/api/stores') {
        sendJson(req, res, 200, loadStoresMetadata(configPath));
        return;
      }

      if (pathname === '/api/health') {
        const snap = buildCommandCenterSnapshot({ rootDir, configPath, dealsPath, healthPath, portfolioPath, cbPath });
        sendJson(req, res, 200, {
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
        sendJson(req, res, 200, rep);
        return;
      }

      if (pathname === '/api/smoke-matrix') {
        const tiers = parsedUrl.searchParams.get('tier') || parsedUrl.searchParams.get('tiers') || 'all';
        const layers = parsedUrl.searchParams.get('layers') || null;
        const countries = parsedUrl.searchParams.get('countries') || null;
        const report = await smokeMatrix.runSmokeDiagnostics({
          configPath,
          source: 'merged',
          tiers,
          layers,
          countries,
          dryRun: true,
          env: {},
        });
        sendJson(req, res, 200, { ok: true, report });
        return;
      }

      if (pathname === '/api/hype') {
        const monthParam = parsedUrl.searchParams.get('month');
        const quarterParam = parsedUrl.searchParams.get('quarter');
        const silParam = parsedUrl.searchParams.get('silhouette') || 'nike_dunk_low';
        let month = null;
        if (monthParam !== null && monthParam !== '') {
          month = Number(monthParam);
          if (!Number.isInteger(month) || month < 1 || month > 12) {
            sendJson(req, res, 400, { ok: false, error: 'Parameter `month` must be an integer between 1 and 12' });
            return;
          }
        }
        sendJson(req, res, 200, {
          ok: true,
          snapshot: hype.getSeasonalSnapshot({ month, quarter: quarterParam || null }),
          heatmap: hype.getSizeValueHeatmap(silParam),
        });
        return;
      }

      if (pathname === '/api/portfolio') {
        const pfRaw = readJsonSafe(portfolioPath, { items: [] });
        const items = Array.isArray(pfRaw) ? pfRaw : (Array.isArray(pfRaw.items) ? pfRaw.items : []);
        const yearParam = parsedUrl.searchParams.get('year');
        const year = yearParam !== null && yearParam !== '' ? Number(yearParam) : 2026;
        if (!Number.isInteger(year) || year < 2020 || year > 2100) {
          sendJson(req, res, 400, { ok: false, error: 'Parameter `year` must be a valid integer year (2020-2100)' });
          return;
        }
        const finance = taxPl.analyzeResellerFinances(items, { year });
        sendJson(req, res, 200, { ok: true, count: items.length, items, finance });
        return;
      }

      if (pathname === '/api/deals') {
        const snap = buildCommandCenterSnapshot({ rootDir, configPath, dealsPath, healthPath, portfolioPath, cbPath });
        sendJson(req, res, 200, {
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
          sendJson(req, res, 400, { ok: false, error: 'Missing positive `price` query parameter' });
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
        sendJson(req, res, 200, { ok: true, evaluation: evalRes });
        return;
      }

      if (pathname === '/api/hold-advisor') {
        const sku = parsedUrl.searchParams.get('sku') || 'DH6927-111';
        const title = parsedUrl.searchParams.get('title') || '';
        const brand = parsedUrl.searchParams.get('brand') || '';
        const size = parsedUrl.searchParams.get('size') || '43';
        const buyRaw = parsedUrl.searchParams.get('buy') ?? parsedUrl.searchParams.get('buyCostPln');
        const profitRaw = parsedUrl.searchParams.get('profit') ?? parsedUrl.searchParams.get('netProfitPln');
        const resaleRaw = parsedUrl.searchParams.get('resale') ?? parsedUrl.searchParams.get('marketResalePln');
        const capCostRaw = parsedUrl.searchParams.get('capcost') ?? parsedUrl.searchParams.get('capitalCostAnnualPct');
        const storageRaw = parsedUrl.searchParams.get('storage');
        const quarter = parsedUrl.searchParams.get('quarter') || undefined;
        const condition = parsedUrl.searchParams.get('condition') || 'DS';

        const params = { sku, title, brand, size, quarter, condition };
        if (buyRaw !== null && buyRaw !== '') {
          const buyNum = Number(buyRaw);
          if (!Number.isFinite(buyNum) || buyNum <= 0) {
            sendJson(req, res, 400, { ok: false, error: 'Parameter `buy` must be a positive number' });
            return;
          }
          params.buyCostPln = buyNum;
        }
        const optionalNums = [
          ['profit', profitRaw, 'netProfitPln', false],
          ['resale', resaleRaw, 'marketResalePln', true],
          ['capcost', capCostRaw, 'capitalCostAnnualPct', false],
          ['storage', storageRaw, 'storagePlnPerMonth', false],
        ];
        for (const [label, rawVal, key, mustBePositive] of optionalNums) {
          if (rawVal !== null && rawVal !== '') {
            const n = Number(rawVal);
            if (!Number.isFinite(n) || (mustBePositive && n <= 0)) {
              sendJson(req, res, 400, { ok: false, error: `Parameter \`${label}\` must be a valid finite number` });
              return;
            }
            params[key] = n;
          }
        }

        const advice = holdAdvisor.adviseHoldVsFlip(params);
        sendJson(req, res, 200, {
          ok: true,
          profilesCount: Object.keys(holdAdvisor.SILHOUETTE_PROFILES).length,
          advice,
        });
        return;
      }

      if (pathname === '/api/capital-allocator') {
        const budgetRaw = parsedUrl.searchParams.get('budget');
        const budgetPln = budgetRaw !== null && budgetRaw !== '' ? Number(budgetRaw) : 5000;
        if (!Number.isFinite(budgetPln) || budgetPln <= 0) {
          sendJson(req, res, 400, { ok: false, error: 'Parameter `budget` must be a positive PLN number' });
          return;
        }
        const strategy = parsedUrl.searchParams.get('strategy') || 'balanced';
        const quarter = parsedUrl.searchParams.get('quarter') || undefined;
        const reserveRaw = parsedUrl.searchParams.get('reservePct');
        const maxBrandRaw = parsedUrl.searchParams.get('maxBrandPct');
        const simulateRaw = parsedUrl.searchParams.get('simulate') || '';
        const mode = (parsedUrl.searchParams.get('pool') || 'auto').toLowerCase();

        const snap = buildCommandCenterSnapshot({ rootDir, configPath, dealsPath, healthPath, portfolioPath, cbPath });
        const useLive = mode !== 'demo' && Array.isArray(snap.arbitrage) && snap.arbitrage.length > 0;
        const rawPool = useLive ? snap.arbitrage.map(mapDealToAllocatorOffer) : DEMO_ALLOCATOR_POOL;
        const poolSource = useLive ? 'live' : 'demo_catalog';

        const allocOpts = { budgetPln, strategy, quarter };
        if (reserveRaw !== null && reserveRaw !== '') {
          const n = Number(reserveRaw);
          if (!Number.isFinite(n) || n < 0 || n >= 100) {
            sendJson(req, res, 400, { ok: false, error: 'Parameter `reservePct` must be between 0 and 99' });
            return;
          }
          allocOpts.reserveCashPct = n;
        }
        if (maxBrandRaw !== null && maxBrandRaw !== '') {
          const n = Number(maxBrandRaw);
          if (!Number.isFinite(n) || n <= 0 || n > 100) {
            sendJson(req, res, 400, { ok: false, error: 'Parameter `maxBrandPct` must be between 1 and 100' });
            return;
          }
          allocOpts.maxSharePerBrandPct = n;
        }

        const result = capitalAllocator.optimizeBasket(rawPool, allocOpts);
        let simulation = null;
        if (simulateRaw) {
          const tiers = simulateRaw
            .split(',')
            .map((x) => Number(x.trim()))
            .filter((n) => Number.isFinite(n) && n > 0)
            .slice(0, 8);
          if (tiers.length) {
            simulation = capitalAllocator.simulateBudgetTiers(rawPool, { budgets: tiers, tiers, strategy, quarter });
          }
        }
        sendJson(req, res, 200, {
          ok: true,
          poolSource,
          candidateCount: rawPool.length,
          result,
          simulation,
        });
        return;
      }

      if (pathname === '/api/market-movers') {
        const limitRaw = parsedUrl.searchParams.get('limit');
        const minObsRaw = parsedUrl.searchParams.get('minObs');
        const limit = limitRaw !== null && limitRaw !== '' ? Math.max(1, Math.min(50, Number(limitRaw) || 10)) : 10;
        const minObservations = minObsRaw !== null && minObsRaw !== '' ? Math.max(1, Number(minObsRaw) || 2) : 2;
        const windowParam = (parsedUrl.searchParams.get('window') || '7d').toLowerCase();
        const format = (parsedUrl.searchParams.get('format') || 'json').toLowerCase();

        const resolvedCache = fs.existsSync(skuCachePath)
          ? skuCachePath
          : path.join(rootDir, 'data', 'sku_resell_cache.json');
        const rawSeries = readJsonSafe(resolvedCache, {});
        const report = marketMovers.buildWeeklyMoversReport(rawSeries, { limit, minObservations });

        let formatted = null;
        if (format === 'markdown') formatted = marketMovers.formatMoversMarkdown(report);
        else if (format === 'telegram') formatted = marketMovers.formatMoversTelegram(report);
        else if (format === 'discord') formatted = marketMovers.formatMoversDiscord(report);

        sendJson(req, res, 200, {
          ok: true,
          window: ['7d', '30d', '90d'].includes(windowParam) ? windowParam : '7d',
          format,
          report,
          ...(formatted !== null ? { formatted } : {}),
        });
        return;
      }

      if (pathname === '/api/vault-status') {
        const disc = vaultBackup.discoverTargetFiles(rootDir, { env: {} });
        const protectedFiles = (disc.found || []).map((f) => {
          let bytes = 0;
          try { bytes = fs.statSync(f.absPath).size; } catch { bytes = 0; }
          return {
            targetKey: f.targetKey,
            relativePath: f.relativePath,
            bytes,
          };
        });
        const rawBackups = vaultBackup.listBackups(backupDir) || [];
        const backups = rawBackups.map((b) => ({
          name: b.name || path.basename(String(b.snapshotDir || '')),
          createdAt: b.createdAt || null,
          label: b.label || '',
          filesCount: Number(b.fileCount ?? b.filesCount ?? (b.files ? b.files.length : 0)),
          totalBytes: Number(b.totalBytes || 0),
          bundleSha256: b.bundleSha256 || '',
        }));
        let latestVerification = null;
        if (rawBackups.length > 0 && rawBackups[0].snapshotDir) {
          const v = vaultBackup.verifyBackup(rawBackups[0].snapshotDir);
          latestVerification = {
            snapshotName: backups[0].name,
            ok: Boolean(v.ok),
            checkedFiles: Number(v.verifiedCount ?? (Array.isArray(v.details) ? v.details.length : 0)),
            verifiedCount: Number(v.verifiedCount || 0),
            failedCount: Number(v.failedCount || 0),
            errors: Array.isArray(v.errors) ? v.errors : [],
            bundleSha256: v.bundleSha256 || backups[0].bundleSha256 || '',
          };
        }
        sendJson(req, res, 200, {
          ok: true,
          schemaVersion: vaultBackup.SCHEMA_VERSION,
          protectedFiles,
          missingTargets: (disc.missingTargets || []).map((m) => m.targetKey),
          backupsCount: backups.length,
          backups,
          latestVerification,
        });
        return;
      }

      // --- Static UI Routes ---
      if (pathname === '/api/sold-summary') {
        // Only same-origin board fetches. Other localhost apps and top-level navigations are excluded.
        if (fetchSite !== 'same-origin' || req.headers['x-perelki-board'] !== 'sales' ||
            (origin && origin !== 'http://' + hostHeader)) {
          sendJson(req, res, 403, { ok: false });
          return;
        }
        const dir = path.join(rootDir, 'data', 'runtime7');
        const file = path.join(dir, 'sold_summary.json');
        if (!fs.existsSync(file) || fs.lstatSync(dir).isSymbolicLink() || fs.lstatSync(file).isSymbolicLink() ||
            !fs.lstatSync(file).isFile() || fs.statSync(file).size > 2000000) {
          sendJson(req, res, 200, {at: 0, domestic: [], foreign: []});
          return;
        }
        const report = readJsonSafe(file, {});
        sendJson(req, res, 200, {at: report.at, status: report.status, domestic: report.domestic, foreign: report.foreign});
        return;
      }
      if (pathname === '/board-data.json') {
        const boardData = path.join(rootDir, 'build7', 'data.json');
        if (fs.existsSync(boardData) && !fs.lstatSync(boardData).isSymbolicLink()) {
          sendFile(req, res, boardData, method);
        } else {
          sendJson(req, res, 404, { ok: false, error: 'Board data not built' });
        }
        return;
      }
      if (pathname === '/board.html') {
        const boardPath = path.join(rootDir, 'build7', 'index.html');
        if (fs.existsSync(boardPath) && !fs.lstatSync(boardPath).isSymbolicLink()) {
          sendFile(req, res, boardPath, method);
        } else {
          sendJson(req, res, 404, { ok: false, error: 'build7/index.html not built yet — run `python3 scripts/build_site.py build7`' });
        }
        return;
      }

      const relTarget = pathname === '/' ? 'index.html' : pathname.replace(/^\/+/, '');
      const fullPath = path.resolve(resolvedOutDir, relTarget);
      if (!fullPath.startsWith(resolvedOutDir + path.sep) && fullPath !== resolvedOutDir) {
        sendJson(req, res, 403, { ok: false, error: 'Forbidden path' });
        return;
      }
      if (fs.existsSync(fullPath)) {
        const st = fs.lstatSync(fullPath);
        if (st.isSymbolicLink()) {
          sendJson(req, res, 403, { ok: false, error: 'Forbidden path (symlink blocked)' });
          return;
        }
        const realOut = fs.realpathSync(resolvedOutDir);
        const realFile = fs.realpathSync(fullPath);
        if (!realFile.startsWith(realOut + path.sep) && realFile !== realOut) {
          sendJson(req, res, 403, { ok: false, error: 'Forbidden path' });
          return;
        }
        if (st.isFile()) {
          sendFile(req, res, realFile, method);
          return;
        }
      }
      sendJson(req, res, 404, { ok: false, error: `Not Found: ${pathname}` });
    } catch {
      sendJson(req, res, 500, { ok: false, error: 'Internal server error' });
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
  // Refresh the snapshot and embedded UI whenever the CLI starts.
  const forceRebuild = true;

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
    console.log(`🚀 PEREŁKI WEB RESELL COMMAND CENTER v8 (${storesTotal} SKLEPÓW · 13 MODUŁÓW)`);
    console.log('==============================================================================');
    console.log(`  ⚡ Command Center (Feed + Health 43 + Portfolio + Finanse + Hype + Strategia): ${base}/`);
    console.log(`  🎯 Quick-Flip Live Evaluator & Bookmarklet:                                    ${base}/quick_flip.html`);
    console.log(`  ⏳ Hold-vs-Flip Forecaster API (adviseHoldVsFlip):                             ${base}/api/hold-advisor`);
    console.log(`  🧮 0-1 Knapsack Capital Allocator API (Branch-and-Bound):                      ${base}/api/capital-allocator`);
    console.log(`  📈 Time-Series Market Movers API (7d/30d/90d + Volatility):                    ${base}/api/market-movers`);
    console.log(`  🔐 SHA-256 Vault Backup Status & Verification API:                             ${base}/api/vault-status`);
    console.log(`  🚦 Live Readiness Switchboard API (GO/NO-GO):                                  ${base}/api/readiness`);
    console.log(`  🩺 Store Health & Circuit Breaker API:                                         ${base}/api/health`);
    console.log(`  📅 Seasonal Hype Calendar & EU Heatmap API:                                    ${base}/api/hype`);
    console.log(`  💼 Flip Portfolio & PL NDG/JDG Tax API:                                        ${base}/api/portfolio`);
    console.log('------------------------------------------------------------------------------');
    console.log('  Bezpieczeństwo: localhost-only (127.0.0.1), read-only, strict CSP & CORS.');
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
  HTML_CSP,
  API_CSP,
  DEMO_ALLOCATOR_POOL,
  isAllowedLocalhostOrigin,
  loadStoresMetadata,
  buildCommandCenterSnapshot,
  ensureCommandCenterBuild,
  createCommandCenterServer,
};

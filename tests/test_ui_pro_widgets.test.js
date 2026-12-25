'use strict';

/**
 * Perelki Pro UI — Jednostkowy pakiet testów Node.js + VM (`tests/test_ui_pro_widgets.test.js`).
 *
 * Weryfikuje:
 *   1. Moduł `scripts/ui_pro_widgets.js` (Node CJS + czysta piaskownica VM bez `require()`):
 *      - pełne pokrycie wszystkich 43 sklepów z `scripts/store_smoke_matrix.js` w `STORE_BRAND_COVERAGE`,
 *      - `computeSniperCardEnrichment`: pigułka Hold-vs-Flip (Quick Flip dla Dunk Panda vs Hold dla AJ4 Military Black Q1),
 *        mapa rozmiarów EU/US/UK/CM (adidas `44 2/3`, New Balance `EU 43 = UK 9`) oraz badge cła UK DDU vs EU 0%,
 *      - eksport i bezpieczeństwo (zero `eval`/`new Function`/niezescapowanego XSS) dla
 *        `mountCapitalAllocator`, `mountNdg2026Bar`, `mountStoreCoverageMatrix`, `mountWatchlist150`.
 *   2. Statyczna + VM weryfikacja `scanner/quick_flip.html`:
 *      - ścisłe CSP, brak zewnętrznych skryptów/CDN, brak sekretów, poprawna składnia JS,
 *      - wbudowane silniki UMD (`PerelkiHoldVsFlip`, `PerelkiCapitalAllocator`, `PerelkiStoreSmokeMatrix`,
 *        `PerelkiBrandSizeMatrix`), `EMBEDDED_BENCHMARKS.count === 150`, sekcje `#watchlist150Panel` i `#proWidgetsPanel`.
 *   3. Statyczna + VM weryfikacja `scanner/flip_dashboard.html`:
 *      - ścisłe CSP, brak zewnętrznych skryptów/CDN, brak sekretów, poprawna składnia JS,
 *      - obecność zakładek `#tabBtnWatchlist` i `#tabBtnAllocator`, integracja Sniper Card enrichment
 *        (Hold-vs-Flip + mapa rozmiarów EU/US/CM).
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.resolve(__dirname, '..');
const UI_PRO_WIDGETS_PATH = path.join(ROOT, 'scripts', 'ui_pro_widgets.js');
const QUICK_FLIP_HTML_PATH = path.join(ROOT, 'scanner', 'quick_flip.html');
const FLIP_DASHBOARD_HTML_PATH = path.join(ROOT, 'scanner', 'flip_dashboard.html');
const BENCHMARKS_PATH = path.join(ROOT, 'data', 'resell_benchmarks.json');

const STORE_MATRIX = require('../scripts/store_smoke_matrix.js');

// ============================================================================
// POMOCNIKI BEZPIECZEŃSTWA, VM I EKSTRAKCJI DOM/HTML
// ============================================================================

const SECRET_LEAK_CHECKS = [
  { name: 'GitHub PAT', rx: /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b/ },
  { name: 'AWS Access Key', rx: /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/ },
  { name: 'Google API Key', rx: /\bAIza[0-9A-Za-z\-_]{35}\b/ },
  { name: 'Slack Token', rx: /\bxox[baprs]-[0-9A-Za-z-]{10,}\b/ },
  { name: 'OpenAI/Anthropic/Stripe Secret', rx: /\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9\-_]{20,}\b|\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b/ },
  { name: 'Telegram Bot Token', rx: /bot\d{8,}:[A-Za-z0-9_-]{20,}|\b\d{8,12}:AA[A-Za-z0-9_-]{30,}\b/ },
  { name: 'Discord Webhook URL', rx: /discord(?:app)?\.com\/api\/webhooks\/\d+\/[A-Za-z0-9_-]{10,}/i },
  { name: 'PEM Private Key', rx: new RegExp('-----BEGIN ' + '[A-Z0-9 ]*' + 'PRIVATE KEY-----') },
  { name: 'Proxy Credentials URL', rx: /(?:https?|socks5h?):\/\/[^/\s:@"'<>]+:[^/\s@"'<>]+@(?!proxy(?:-host)?\.example|host:port)[^/\s"'<>]+/i },
  { name: 'Personal Email', rx: /[\w.+-]+@(?:gmail|googlemail|wp|onet|interia|o2|tlen|poczta|proton|protonmail|icloud|outlook|hotmail|yahoo)\.[a-z]{2,}/i },
];

function assertNoSecretsInText(text, label) {
  for (const check of SECRET_LEAK_CHECKS) {
    const m = check.rx.exec(text);
    assert.equal(m, null, `Detected potential secret leak (${check.name}) in ${label}: ${m ? m[0].slice(0, 48) : ''}`);
  }
}

function assertStrictCspAndNoExternalCdn(html, label) {
  const cspMatch = html.match(/<meta\s+http-equiv=(?:"Content-Security-Policy"|'Content-Security-Policy')\s+content=(?:"([^"]+)"|'([^']+)')/i);
  assert.ok(cspMatch, `Missing Content-Security-Policy meta tag in ${label}`);
  const csp = cspMatch[1] || cspMatch[2] || '';
  assert.ok(csp.includes("default-src 'none'"), `CSP in ${label} must include default-src 'none'`);
  assert.ok(csp.includes("base-uri 'none'"), `CSP in ${label} must include base-uri 'none'`);
  assert.ok(csp.includes("form-action 'none'"), `CSP in ${label} must include form-action 'none'`);

  // Zero external <script src=...> or CDN stylesheets/scripts
  const extScript = html.match(/<script\b[^>]*\bsrc\s*=/i);
  assert.equal(extScript, null, `External <script src=...> forbidden in ${label}`);

  const extLinkCdn = html.match(/<link\b[^>]*\bhref\s*=\s*["']https?:\/\//i);
  assert.equal(extLinkCdn, null, `External <link href="http..."> forbidden in ${label}`);

  const cdnHosts = /(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|fonts\.googleapis\.com|fonts\.gstatic\.com|ajax\.googleapis\.com|code\.jquery\.com)/i;
  assert.equal(cdnHosts.test(html), false, `External CDN reference forbidden in ${label}`);
}

function extractInlineScripts(html) {
  const blocks = [];
  const re = /<script\b([^>]*)>([\s\S]*?)<\/script>/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    assert.equal(/\bsrc\s*=/i.test(m[1]), false, 'Inline <script> tag must not have src attribute');
    blocks.push(m[2]);
  }
  return blocks;
}

function assertAllInlineScriptsParseCleanly(html, label) {
  const scripts = extractInlineScripts(html);
  assert.ok(scripts.length >= 1, `Expected at least one inline <script> in ${label}`);
  scripts.forEach((code, idx) => {
    assert.doesNotThrow(
      () => new vm.Script(code, { filename: `${label}#script-${idx}` }),
      `Inline script #${idx} in ${label} has a JavaScript syntax error`
    );
  });
  return scripts;
}

function stripShebang(code) {
  return String(code).replace(/^#!.*\r?\n/, '');
}

/**
 * Lekka, samowystarczalna atrapa DOM do testowania funkcji `mount*` w piaskownicy VM
 * (bez zewnętrznych zależności typu jsdom) oraz wykrywania niezescapowanego XSS.
 */
function createMockElement(tagName = 'div', id = '') {
  const listeners = new Map();
  const attrs = new Map();
  const classSet = new Set();
  const children = [];
  let _innerHTML = '';
  let _textContent = '';

  const el = {
    tagName: String(tagName).toUpperCase(),
    id,
    value: '',
    checked: false,
    disabled: false,
    dataset: {},
    style: {},
    children,
    options: [],
    get innerHTML() { return _innerHTML; },
    set innerHTML(v) { _innerHTML = String(v ?? ''); },
    get textContent() { return _textContent || _innerHTML.replace(/<[^>]*>/g, ''); },
    set textContent(v) { _textContent = String(v ?? ''); _innerHTML = ''; },
    classList: {
      add: (...cls) => cls.forEach((c) => classSet.add(c)),
      remove: (...cls) => cls.forEach((c) => classSet.delete(c)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (classSet.has(c)) { classSet.delete(c); return false; }
          classSet.add(c); return true;
        }
        if (force) classSet.add(c); else classSet.delete(c);
        return Boolean(force);
      },
      contains: (c) => classSet.has(c),
    },
    setAttribute(k, v) {
      attrs.set(String(k), String(v));
      if (k === 'id') el.id = String(v);
    },
    getAttribute(k) { return attrs.has(String(k)) ? attrs.get(String(k)) : null; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const arr = listeners.get(type) || [];
      listeners.set(type, arr.filter((x) => x !== fn));
    },
    dispatchEvent(evt) {
      const arr = listeners.get(evt && evt.type) || [];
      for (const fn of arr) fn(evt);
      return true;
    },
    appendChild(child) {
      if (child) children.push(child);
      return child;
    },
    replaceChildren(...nodes) {
      children.length = 0;
      for (const n of nodes) children.push(n);
    },
    insertAdjacentHTML(_pos, htmlStr) {
      _innerHTML += String(htmlStr ?? '');
    },
    querySelector(selector) {
      return el.querySelectorAll(selector)[0] || null;
    },
    querySelectorAll(selector) {
      const found = [];
      const walk = (node) => {
        for (const ch of node.children || []) {
          if (selector.startsWith('#') && ch.id === selector.slice(1)) found.push(ch);
          else if (selector.startsWith('.') && ch.classList && ch.classList.contains(selector.slice(1))) found.push(ch);
          else if (ch.tagName && ch.tagName.toLowerCase() === selector.toLowerCase()) found.push(ch);
          walk(ch);
        }
      };
      walk(el);
      // Jeśli widget wstrzyknął HTML przez innerHTML z id="..." lub data-..., zwróć atrapę dopasowaną do selektora
      if (found.length === 0 && _innerHTML) {
        if (selector.startsWith('#')) {
          const targetId = selector.slice(1);
          if (_innerHTML.includes(`id="${targetId}"`) || _innerHTML.includes(`id='${targetId}'`)) {
            found.push(createMockElement('div', targetId));
          }
        }
      }
      return found;
    },
    closest() { return null; },
    focus() {},
    blur() {},
  };
  return el;
}

function createMockDocument() {
  const byId = new Map();
  const root = createMockElement('body', 'mockBody');
  return {
    body: root,
    createElement(tag) { return createMockElement(tag); },
    createTextNode(txt) { return { nodeType: 3, textContent: String(txt ?? '') }; },
    getElementById(id) {
      if (byId.has(id)) return byId.get(id);
      const found = root.querySelector(`#${id}`);
      if (found) return found;
      return null;
    },
    registerElement(el) {
      if (el && el.id) byId.set(el.id, el);
      return el;
    },
    querySelector(sel) { return root.querySelector(sel); },
    querySelectorAll(sel) { return root.querySelectorAll(sel); },
    addEventListener() {},
  };
}

function createBrowserSandbox() {
  const document = createMockDocument();
  const storage = new Map();
  const localStorage = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => { storage.set(String(k), String(v)); },
    removeItem: (k) => { storage.delete(String(k)); },
  };
  const sandbox = {
    URL,
    URLSearchParams,
    console,
    Date,
    Math,
    Number,
    String,
    Boolean,
    Array,
    Object,
    Set,
    Map,
    RegExp,
    JSON,
    Error,
    TypeError,
    Intl,
    encodeURI,
    encodeURIComponent,
    decodeURIComponent,
    setTimeout: () => 0,
    clearTimeout: () => {},
    document,
    localStorage,
    location: { href: 'https://bezsnu1.github.io/perelki/quick_flip.html', search: '', pathname: '/perelki/quick_flip.html' },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
  };
  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;
  sandbox.self = sandbox;
  vm.createContext(sandbox);
  return sandbox;
}

function resolveUiProWidgetsGlobal(sandbox) {
  return (
    sandbox.PerelkiUiProWidgets ||
    sandbox.PerelkiUIProWidgets ||
    sandbox.PerelkiProWidgets ||
    sandbox.UiProWidgets ||
    null
  );
}

function loadUiProWidgetsNode() {
  assert.equal(
    fs.existsSync(UI_PRO_WIDGETS_PATH),
    true,
    'scripts/ui_pro_widgets.js must exist (created by Subagent A)'
  );
  delete require.cache[require.resolve(UI_PRO_WIDGETS_PATH)];
  return require(UI_PRO_WIDGETS_PATH);
}

function loadUiProWidgetsInBrowserVm() {
  assert.equal(
    fs.existsSync(UI_PRO_WIDGETS_PATH),
    true,
    'scripts/ui_pro_widgets.js must exist (created by Subagent A)'
  );
  const sandbox = createBrowserSandbox();
  sandbox.EMBEDDED_BENCHMARKS = JSON.parse(fs.readFileSync(BENCHMARKS_PATH, 'utf8'));

  const engineFiles = [
    'scripts/platform_fees.js',
    'scripts/import_cost_calc.js',
    'scripts/antifake_detector.js',
    'scripts/brand_size_matrix.js',
    'scripts/hold_vs_flip_advisor.js',
    'scripts/capital_allocator.js',
    'scripts/resell_tax_pl.js',
    'scripts/store_smoke_matrix.js',
    'scripts/ui_pro_widgets.js',
  ];
  for (const rel of engineFiles) {
    const code = stripShebang(fs.readFileSync(path.join(ROOT, rel), 'utf8'));
    vm.runInContext(code, sandbox, { filename: rel });
  }
  const widgets = resolveUiProWidgetsGlobal(sandbox);
  assert.ok(widgets, 'scripts/ui_pro_widgets.js must expose a UMD global on globalThis (e.g. PerelkiUiProWidgets)');
  return { sandbox, widgets };
}

/**
 * Normalizuje `STORE_BRAND_COVERAGE` niezależnie od struktury (obiekt {storeId: ...} lub tablica [{id/storeId, ...}]).
 */
function normalizeStoreBrandCoverage(coverage) {
  const byId = new Map();
  if (Array.isArray(coverage)) {
    for (const entry of coverage) {
      if (!entry || typeof entry !== 'object') continue;
      const id = entry.id || entry.storeId || entry.store_id;
      if (id) byId.set(String(id), entry);
    }
  } else if (coverage && typeof coverage === 'object') {
    for (const [id, val] of Object.entries(coverage)) {
      byId.set(String(id), val);
    }
  }
  return byId;
}

function extractBrandsFromCoverageEntry(entry) {
  if (Array.isArray(entry)) return entry.map(String).filter(Boolean);
  if (typeof entry === 'string') return entry.split(/[,/|•]+/).map((s) => s.trim()).filter(Boolean);
  if (entry && typeof entry === 'object') {
    const candidate = entry.brands || entry.topBrands || entry.coveredBrands || entry.brandList || entry.labels;
    if (Array.isArray(candidate)) return candidate.map(String).filter(Boolean);
    if (typeof candidate === 'string') return candidate.split(/[,/|•]+/).map((s) => s.trim()).filter(Boolean);
    // Obsługa słownika { Nike: true, adidas: 'high', ... }
    const brandKeys = Object.keys(entry).filter((k) =>
      /nike|jordan|adidas|new\s*balance|nb|asics|salomon|yeezy|puma|converse|vans|hoka|on\b/i.test(k) && entry[k]
    );
    if (brandKeys.length) return brandKeys;
  }
  return [];
}

function flattenTextAndPrimitives(val, depth = 0) {
  if (val === null || val === undefined || depth > 6) return '';
  if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean') return String(val);
  if (Array.isArray(val)) return val.map((v) => flattenTextAndPrimitives(v, depth + 1)).join(' ');
  if (typeof val === 'object') {
    return Object.entries(val)
      .map(([k, v]) => `${k}:${flattenTextAndPrimitives(v, depth + 1)}`)
      .join(' ');
  }
  return '';
}

function pickSubfield(obj, keys) {
  if (!obj || typeof obj !== 'object') return null;
  for (const k of keys) {
    if (obj[k] !== undefined && obj[k] !== null) return obj[k];
  }
  return null;
}

// ============================================================================
// 1. TESTY JEDNOSTKOWE MODUŁU `scripts/ui_pro_widgets.js` (NODE + VM UMD)
// ============================================================================

test('UiProWidgets: moduł istnieje, ładuje się w Node i czystej piaskownicy VM UMD oraz eksportuje pełne API', () => {
  const nodeApi = loadUiProWidgetsNode();
  const { widgets: vmApi } = loadUiProWidgetsInBrowserVm();

  for (const [envName, api] of [['Node CJS', nodeApi], ['Browser VM UMD', vmApi]]) {
    assert.ok(api && typeof api === 'object', `${envName}: API must be an object`);
    assert.ok(api.STORE_BRAND_COVERAGE, `${envName}: STORE_BRAND_COVERAGE must be exported`);
    assert.equal(typeof api.computeSniperCardEnrichment, 'function', `${envName}: computeSniperCardEnrichment must be a function`);
    assert.equal(typeof api.mountCapitalAllocator, 'function', `${envName}: mountCapitalAllocator must be a function`);
    assert.equal(typeof api.mountNdg2026Bar, 'function', `${envName}: mountNdg2026Bar must be a function`);
    assert.equal(typeof api.mountStoreCoverageMatrix, 'function', `${envName}: mountStoreCoverageMatrix must be a function`);
    assert.equal(typeof api.mountWatchlist150, 'function', `${envName}: mountWatchlist150 must be a function`);
  }
});

test('UiProWidgets: STORE_BRAND_COVERAGE pokrywa wszystkie 43 sklepy z store_smoke_matrix.js bez braków', () => {
  const api = loadUiProWidgetsNode();
  const catalog = STORE_MATRIX.MASTER_43_STORE_CATALOG;
  assert.equal(catalog.length, 43, 'store_smoke_matrix.js MASTER_43_STORE_CATALOG must contain 43 stores');

  const coverageMap = normalizeStoreBrandCoverage(api.STORE_BRAND_COVERAGE);
  assert.ok(
    coverageMap.size >= 43,
    `STORE_BRAND_COVERAGE must cover at least 43 stores, found ${coverageMap.size}`
  );

  const missingStores = [];
  const emptyBrandStores = [];
  const allBrandsSeen = new Set();

  for (const store of catalog) {
    if (!coverageMap.has(store.id)) {
      missingStores.push(store.id);
      continue;
    }
    const brands = extractBrandsFromCoverageEntry(coverageMap.get(store.id));
    if (brands.length === 0) {
      emptyBrandStores.push(store.id);
    }
    for (const b of brands) allBrandsSeen.add(b.toLowerCase());
  }

  assert.deepEqual(
    missingStores,
    [],
    `STORE_BRAND_COVERAGE is missing stores from store_smoke_matrix.js: ${missingStores.join(', ')}`
  );
  assert.deepEqual(
    emptyBrandStores,
    [],
    `STORE_BRAND_COVERAGE has empty brand list for stores: ${emptyBrandStores.join(', ')}`
  );

  // Wszystkie 6 głównych marek resellu musi być obecnych w macierzy pokrycia
  const allBrandsJoined = [...allBrandsSeen].join(' ');
  for (const brandRx of [/nike/i, /jordan/i, /adidas/i, /new\s*balance/i, /asics/i, /salomon/i]) {
    assert.match(allBrandsJoined, brandRx, `Expected major resell brand matching ${brandRx} in STORE_BRAND_COVERAGE`);
  }
});

test('UiProWidgets: computeSniperCardEnrichment — Hold-vs-Flip (Quick Flip Dunk Panda vs Hold AJ4 Military Black Q1)', () => {
  const nodeApi = loadUiProWidgetsNode();
  const { widgets: vmApi, sandbox } = loadUiProWidgetsInBrowserVm();
  const benchmarks = sandbox.EMBEDDED_BENCHMARKS;

  const dunkPandaDeal = {
    sku: 'DD1391-100',
    brand: 'Nike',
    model: 'Dunk Low Retro',
    title: 'Nike Dunk Low Retro Panda DD1391-100',
    source: 'bstn_eu',
    sourceName: 'BSTN',
    layer: 'eu_retail',
    currency: 'EUR',
    buyPricePLN: 270,
    totalCostPLN: 270,
    buyCostPln: 270,
    netProfitPLN: 95,
    bestNetProfitPLN: 95,
    currentNetProfitPln: 95,
    marketMedianPLN: 430,
    size: '43',
    sizeEU: '43',
    sizesEU: ['43'],
    hotSizes: ['43'],
    condition: 'DS',
    quarter: 'Q1',
  };

  const aj4MilitaryBlackQ1Deal = {
    sku: 'DH6927-111',
    brand: 'Jordan',
    model: 'Air Jordan 4 Retro',
    title: 'Air Jordan 4 Retro Military Black DH6927-111',
    source: 'asphaltgold_eu',
    sourceName: 'Asphaltgold',
    layer: 'eu_retail',
    currency: 'EUR',
    buyPricePLN: 980,
    totalCostPLN: 980,
    buyCostPln: 980,
    netProfitPLN: 200,
    bestNetProfitPLN: 200,
    currentNetProfitPln: 200,
    marketMedianPLN: 1480,
    size: '43',
    sizeEU: '43',
    sizesEU: ['43'],
    hotSizes: ['43'],
    condition: 'DS',
    quarter: 'Q1',
    capitalCostAnnualPct: 16,
  };

  for (const [envName, api] of [['Node CJS', nodeApi], ['Browser VM UMD', vmApi]]) {
    const dunkRes = api.computeSniperCardEnrichment(dunkPandaDeal, { quarter: 'Q1', benchmarks });
    const aj4Res = api.computeSniperCardEnrichment(aj4MilitaryBlackQ1Deal, { quarter: 'Q1', benchmarks });

    assert.ok(dunkRes && typeof dunkRes === 'object', `${envName}: Dunk enrichment must return an object`);
    assert.ok(aj4Res && typeof aj4Res === 'object', `${envName}: AJ4 enrichment must return an object`);

    const dunkHold = pickSubfield(dunkRes, ['holdVsFlip', 'holdPill', 'holdBadge', 'hold', 'holdAdvice', 'holdRecommendation']) || dunkRes;
    const aj4Hold = pickSubfield(aj4Res, ['holdVsFlip', 'holdPill', 'holdBadge', 'hold', 'holdAdvice', 'holdRecommendation']) || aj4Res;

    const dunkCode = String(dunkHold.actionCode || dunkHold.recommendation || dunkHold.code || dunkHold.action || '').toUpperCase();
    const dunkLabel = String(dunkHold.labelPl || dunkHold.label || dunkHold.text || '');
    const aj4Code = String(aj4Hold.actionCode || aj4Hold.recommendation || aj4Hold.code || aj4Hold.action || '').toUpperCase();
    const aj4Label = String(aj4Hold.labelPl || aj4Hold.label || aj4Hold.text || '');

    assert.equal(
      dunkCode,
      'QUICK_FLIP',
      `${envName}: Dunk Low Panda should recommend QUICK_FLIP, got code=${dunkCode} label=${dunkLabel}`
    );
    assert.match(
      dunkLabel,
      /QUICK\s*FLIP|FLIP\s+TERAZ/i,
      `${envName}: Dunk Low Panda pill label should say Quick Flip, got: ${dunkLabel}`
    );

    assert.ok(
      aj4Code === 'LONG_HOLD' || aj4Code === 'SHORT_HOLD',
      `${envName}: AJ4 Military Black in Q1 should recommend LONG_HOLD or SHORT_HOLD (must forward quarter='Q1' to adviseHoldVsFlip!), got code=${aj4Code} label=${aj4Label}`
    );
    assert.match(
      aj4Label,
      /LONG\s*HOLD|SHORT\s*HOLD|\bHOLD\b/i,
      `${envName}: AJ4 Military Black Q1 pill label should indicate Hold, got: ${aj4Label}`
    );
  }
});

test('UiProWidgets: computeSniperCardEnrichment — mapa rozmiarów EU/US/UK/CM (adidas 44 2/3 oraz New Balance EU 43 = UK 9)', () => {
  const api = loadUiProWidgetsNode();

  // 1. adidas Samba OG — EU 44 2/3 -> US 10.5, UK 10, CM 27.6 (JP 285)
  const adidasRes = api.computeSniperCardEnrichment({
    sku: 'B75806',
    brand: 'adidas',
    model: 'Samba OG',
    title: 'adidas Samba OG Cloud White B75806',
    source: 'bstn_eu',
    currency: 'EUR',
    buyPricePLN: 270,
    totalCostPLN: 270,
    netProfitPLN: 110,
    size: '44 2/3',
    sizeEU: '44 2/3',
    sizesEU: ['44 2/3'],
    hotSizes: ['44 2/3'],
  });
  const adidasSizeNode = pickSubfield(adidasRes, [
    'sizeMap', 'sizeMatrix', 'sizeConversion', 'sizeInfo', 'sizePill', 'sizeBadge', 'sizes', 'size',
  ]) || adidasRes;
  const adidasSizeTxt = flattenTextAndPrimitives(adidasSizeNode);

  assert.match(adidasSizeTxt, /44\s*2\/3|44⅔/, `adidas size map must include EU 44 2/3, got: ${adidasSizeTxt}`);
  assert.match(adidasSizeTxt, /10\.5/, `adidas 44 2/3 must map to US 10.5, got: ${adidasSizeTxt}`);
  assert.match(adidasSizeTxt, /(?:uk\s*[:=]?\s*10(?:\.0)?\b|\b10(?:\.0)?\s*uk\b)/i, `adidas 44 2/3 must map to UK 10, got: ${adidasSizeTxt}`);
  assert.match(adidasSizeTxt, /27[.,]6|28\.5|285/, `adidas 44 2/3 must include CM/JP length (27.6 cm / 285 JP), got: ${adidasSizeTxt}`);

  // 2. New Balance 9060 — EU 43 -> UK 9 (NIE Nike'owe UK 8.5!), US 9.5, CM 27.5
  const nbRes = api.computeSniperCardEnrichment({
    sku: 'U9060MAC',
    brand: 'New Balance',
    model: '9060',
    title: 'New Balance 9060 Sea Salt U9060MAC',
    source: 'bstn_eu',
    currency: 'EUR',
    buyPricePLN: 450,
    totalCostPLN: 450,
    netProfitPLN: 180,
    size: '43',
    sizeEU: '43',
    sizesEU: ['43'],
    hotSizes: ['43'],
  });
  const nbSizeNode = pickSubfield(nbRes, [
    'sizeMap', 'sizeMatrix', 'sizeConversion', 'sizeInfo', 'sizePill', 'sizeBadge', 'sizes', 'size',
  ]) || nbRes;
  const nbSizeTxt = flattenTextAndPrimitives(nbSizeNode);

  assert.match(nbSizeTxt, /\b43\b/, `NB size map must include EU 43, got: ${nbSizeTxt}`);
  assert.match(nbSizeTxt, /9\.5/, `NB EU 43 must map to US 9.5, got: ${nbSizeTxt}`);
  assert.match(nbSizeTxt, /(?:uk\s*[:=]?\s*9(?:\.0)?\b|\b9(?:\.0)?\s*uk\b)/i, `NB EU 43 must map to UK 9 (brand-specific!), got: ${nbSizeTxt}`);
  assert.doesNotMatch(nbSizeTxt, /uk\s*[:=]?\s*8\.5\b/i, `NB EU 43 must NOT use Nike UK 8.5 mapping, got: ${nbSizeTxt}`);
  assert.match(nbSizeTxt, /27[.,]5/, `NB EU 43 must include CM 27.5, got: ${nbSizeTxt}`);
});

test('UiProWidgets: computeSniperCardEnrichment — badge cła UK DDU (Footpatrol UK) vs EU 0% (BSTN DE)', () => {
  const api = loadUiProWidgetsNode();

  const ukDduRes = api.computeSniperCardEnrichment({
    sku: 'DH6927-111',
    brand: 'Jordan',
    model: 'Air Jordan 4',
    title: 'Air Jordan 4 Military Black DH6927-111',
    source: 'footpatrol_uk',
    sourceName: 'Footpatrol UK',
    layer: 'eu_retail',
    currency: 'GBP',
    rawPrice: 145,
    buyPricePLN: 732,
    totalCostPLN: 793,
    netProfitPLN: 150,
    size: '43',
    sizesEU: ['43'],
    url: 'https://www.footpatrol.com/product/air-jordan-4/dh6927-111/',
  });

  const euZeroDutyRes = api.computeSniperCardEnrichment({
    sku: 'U9060MAC',
    brand: 'New Balance',
    model: '9060',
    title: 'New Balance 9060 Sea Salt U9060MAC',
    source: 'bstn_eu',
    sourceName: 'BSTN',
    layer: 'eu_retail',
    currency: 'EUR',
    rawPrice: 105,
    buyPricePLN: 451.5,
    totalCostPLN: 494.5,
    netProfitPLN: 185,
    size: '43',
    sizesEU: ['43'],
    url: 'https://www.bstn.com/eu_en/p/new-balance-9060-u9060mac',
  });

  const ukCustoms = pickSubfield(ukDduRes, ['customsBadge', 'customs', 'dutyBadge', 'importBadge', 'importCost']) || ukDduRes;
  const euCustoms = pickSubfield(euZeroDutyRes, ['customsBadge', 'customs', 'dutyBadge', 'importBadge', 'importCost']) || euZeroDutyRes;

  const ukTxt = flattenTextAndPrimitives(ukCustoms);
  const euTxt = flattenTextAndPrimitives(euCustoms);

  assert.match(ukTxt, /UK|DDU|cło|clo|VAT|customs/i, `Footpatrol UK must expose UK DDU / customs badge, got: ${ukTxt}`);
  assert.match(ukTxt, /DDU|cło|clo|VAT|duty|UK_DDU/i, `Footpatrol UK must signal duty/VAT risk, got: ${ukTxt}`);

  assert.match(euTxt, /EU|UE|0%|0\s*zł|bez\s*cła/i, `BSTN DE must expose EU 0% customs badge, got: ${euTxt}`);
  assert.doesNotMatch(euTxt, /UK_DDU|\bDDU\b/i, `BSTN DE (EU) must NOT be flagged as UK DDU, got: ${euTxt}`);
  assert.notEqual(ukTxt, euTxt, 'UK DDU and EU 0% customs badges must clearly differ');
});

test('UiProWidgets: audyt bezpieczeństwa statycznego i dynamicznego XSS dla wszystkich funkcji mount*', () => {
  assert.equal(fs.existsSync(UI_PRO_WIDGETS_PATH), true, 'scripts/ui_pro_widgets.js must exist');
  const src = fs.readFileSync(UI_PRO_WIDGETS_PATH, 'utf8');

  // 1. Statyczny zakaz niebezpiecznych konstrukcji i wycieków sekretów
  assert.equal(/\beval\s*\(/.test(src), false, 'scripts/ui_pro_widgets.js must NOT use eval()');
  assert.equal(/\bnew\s+Function\s*\(/.test(src), false, 'scripts/ui_pro_widgets.js must NOT use new Function()');
  assert.equal(/\bFunction\s*\(/.test(src), false, 'scripts/ui_pro_widgets.js must NOT call Function()');
  assert.equal(/\bdocument\.write\s*\(/.test(src), false, 'scripts/ui_pro_widgets.js must NOT use document.write()');
  assert.equal(/set(?:Timeout|Interval)\s*\(\s*['"`]/.test(src), false, 'scripts/ui_pro_widgets.js must NOT pass string code to setTimeout/setInterval');
  assert.equal(/https?:\/\/(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)/i.test(src), false, 'scripts/ui_pro_widgets.js must NOT reference external CDNs');
  assertNoSecretsInText(src, 'scripts/ui_pro_widgets.js');

  // Musi posiadać mechanizm escapowania HTML (ochrona przed XSS przy renderowaniu DOM)
  const hasHtmlEscaper = /&amp;|&lt;|&gt;|&quot;|escapeHtml|escHtml|\besc\s*=|function\s+esc\b|textContent/.test(src);
  assert.equal(hasHtmlEscaper, true, 'scripts/ui_pro_widgets.js must escape HTML / sanitize user inputs against XSS');

  // 2. Dynamiczny test XSS w piaskownicy VM z mock DOM
  const { sandbox, widgets } = loadUiProWidgetsInBrowserVm();
  const xssPayload = '<img src=x onerror=alert(1)>"><script>alert(1)</script>';

  // 2a. computeSniperCardEnrichment nie może zwracać niezescapowanego XSS w polach HTML
  const xssEnrich = widgets.computeSniperCardEnrichment({
    sku: xssPayload,
    brand: 'Nike',
    model: xssPayload,
    title: xssPayload,
    source: 'bstn_eu',
    sourceName: xssPayload,
    buyPricePLN: 270,
    netProfitPLN: 95,
    size: '43',
  });
  for (const [k, v] of Object.entries(xssEnrich || {})) {
    if (typeof v === 'string' && /html|badge|pill|markup/i.test(k)) {
      assert.equal(v.includes('<script>alert(1)</script>'), false, `Unescaped <script> in enrichment.${k}`);
      assert.equal(v.includes('<img src=x onerror=alert(1)>'), false, `Unescaped <img onerror> in enrichment.${k}`);
    }
  }

  // 2b. Wywołanie wszystkich 4 funkcji mount* na bezpiecznym kontenerze z danymi zawierającymi payload XSS
  const maliciousDeals = [{
    id: 'xss-1',
    sku: 'DD1391-100',
    brand: 'Nike',
    model: xssPayload,
    title: xssPayload,
    source: 'bstn_eu',
    sourceName: xssPayload,
    size: '43',
    sizeEU: '43',
    sizesEU: ['43'],
    hotSizes: ['43'],
    buyPricePLN: 270,
    buyCostPln: 270,
    totalCostPLN: 270,
    netProfitPLN: 95,
    bestNetProfitPLN: 95,
    roiPct: 35,
    antiFakeVerdict: 'SAFE',
    antiFakeBlocked: false,
  }];
  const maliciousPortfolio = [{
    id: 'pf-xss-1',
    sku: xssPayload,
    brand: 'Nike',
    model: xssPayload,
    status: 'sold',
    purchaseDate: '2026-01-10',
    soldDate: '2026-02-15',
    buyPricePLN: 300,
    totalBuyCostPLN: 300,
    sellPricePLN: 500,
    netProfitPLN: 180,
    platform: 'Vinted',
  }];
  const maliciousBenchmarks = {
    count: 1,
    models: [{
      ...sandbox.EMBEDDED_BENCHMARKS.models[0],
      model: xssPayload,
      colorway: xssPayload,
    }],
  };

  const mountCases = [
    ['mountCapitalAllocator', (el) => widgets.mountCapitalAllocator(el, { deals: maliciousDeals, budgetPln: 5000, budgets: [2000, 5000, 10000] })],
    ['mountNdg2026Bar', (el) => widgets.mountNdg2026Bar(el, { items: maliciousPortfolio, portfolioItems: maliciousPortfolio, portfolio: maliciousPortfolio, year: 2026 })],
    ['mountStoreCoverageMatrix', (el) => widgets.mountStoreCoverageMatrix(el, { stores: STORE_MATRIX.MASTER_43_STORE_CATALOG })],
    ['mountWatchlist150', (el) => widgets.mountWatchlist150(el, { benchmarks: maliciousBenchmarks, models: maliciousBenchmarks.models })],
  ];

  for (const [fnName, invoke] of mountCases) {
    const container = sandbox.document.registerElement(createMockElement('div', `test_${fnName}`));
    assert.doesNotThrow(() => invoke(container), `${fnName} must mount cleanly into a DOM container without throwing`);
    const rendered = String(container.innerHTML || '');
    assert.equal(rendered.includes('<script>alert(1)</script>'), false, `${fnName} leaked unescaped <script> XSS into innerHTML`);
    assert.equal(rendered.includes('<img src=x onerror=alert(1)>'), false, `${fnName} leaked unescaped <img onerror> XSS into innerHTML`);
  }
});

// ============================================================================
// 2. STATYCZNA + VM WERYFIKACJA `scanner/quick_flip.html`
// ============================================================================

test('QuickFlip HTML: ścisłe CSP, brak zewnętrznych skryptów/CDN, zero sekretów i poprawna składnia JS', () => {
  assert.equal(fs.existsSync(QUICK_FLIP_HTML_PATH), true, 'scanner/quick_flip.html must exist');
  const html = fs.readFileSync(QUICK_FLIP_HTML_PATH, 'utf8');

  assertStrictCspAndNoExternalCdn(html, 'scanner/quick_flip.html');
  assertNoSecretsInText(html, 'scanner/quick_flip.html');
  assertAllInlineScriptsParseCleanly(html, 'scanner/quick_flip.html');
});

test('QuickFlip HTML: wbudowane silniki UMD (HoldVsFlip, CapitalAllocator, StoreSmokeMatrix, BrandSizeMatrix), Top 150 SKU oraz #watchlist150Panel i #proWidgetsPanel', () => {
  assert.equal(fs.existsSync(QUICK_FLIP_HTML_PATH), true, 'scanner/quick_flip.html must exist');
  const html = fs.readFileSync(QUICK_FLIP_HTML_PATH, 'utf8');

  // 1. Sekcje UI wymagane w Quick-Flip Pro
  assert.match(html, /id=["']watchlist150Panel["']/, 'scanner/quick_flip.html must contain #watchlist150Panel');
  assert.match(html, /id=["']proWidgetsPanel["']/, 'scanner/quick_flip.html must contain #proWidgetsPanel');

  // 2. Uruchom wbudowane silniki UMD + EMBEDDED_BENCHMARKS w czystej piaskownicy VM (bez Node require())
  const scripts = extractInlineScripts(html);
  const sandbox = createBrowserSandbox();
  let executedAnyEngine = false;

  for (const scriptCode of scripts) {
    // Wytnij ewentualny końcowy bootstrap UI korzystający z konkretnych kontrolek formularza
    const markerIdx = scriptCode.indexOf(';(function() {\n  const QF = globalThis.PerelkiQuickFlip;');
    const codeToRun = markerIdx > 0 ? scriptCode.slice(0, markerIdx) : scriptCode;
    // Pomiń czysty skrypt bootstrapowy, jeśli zaczyna się bezpośrednio od DOM IIFE bez definicji silników
    if (markerIdx === -1 && /^\s*;?\(function\s*\(\)\s*\{[\s\S]*document\.getElementById/.test(codeToRun) && !/EMBEDDED_BENCHMARKS|PerelkiHoldVsFlip|PerelkiCapitalAllocator/.test(codeToRun)) {
      continue;
    }
    vm.runInContext(codeToRun, sandbox, { filename: 'scanner/quick_flip.html' });
    executedAnyEngine = true;
  }
  assert.equal(executedAnyEngine, true, 'No engine script executed from scanner/quick_flip.html');

  // 3. Weryfikacja obecności wszystkich wymaganych silników UMD oraz Top 150 SKU
  assert.ok(sandbox.PerelkiHoldVsFlip, 'scanner/quick_flip.html must embed PerelkiHoldVsFlip');
  assert.ok(sandbox.PerelkiCapitalAllocator, 'scanner/quick_flip.html must embed PerelkiCapitalAllocator');
  assert.ok(sandbox.PerelkiStoreSmokeMatrix, 'scanner/quick_flip.html must embed PerelkiStoreSmokeMatrix');
  assert.ok(sandbox.PerelkiBrandSizeMatrix, 'scanner/quick_flip.html must embed PerelkiBrandSizeMatrix');
  assert.ok(sandbox.PerelkiQuickFlip, 'scanner/quick_flip.html must embed PerelkiQuickFlip');
  assert.ok(sandbox.PerelkiPlatformFees, 'scanner/quick_flip.html must embed PerelkiPlatformFees');
  assert.ok(sandbox.PerelkiImportCalc, 'scanner/quick_flip.html must embed PerelkiImportCalc');
  assert.ok(sandbox.PerelkiAntiFake, 'scanner/quick_flip.html must embed PerelkiAntiFake');

  assert.ok(sandbox.EMBEDDED_BENCHMARKS, 'scanner/quick_flip.html must define EMBEDDED_BENCHMARKS');
  assert.equal(sandbox.EMBEDDED_BENCHMARKS.count, 150, 'EMBEDDED_BENCHMARKS.count must equal 150');
  assert.equal(sandbox.EMBEDDED_BENCHMARKS.models.length, 150, 'EMBEDDED_BENCHMARKS.models.length must equal 150');

  // 4. Test funkcjonalny każdego wbudowanego silnika w VM
  const hvfOut = sandbox.PerelkiHoldVsFlip.adviseHoldVsFlip({
    sku: 'DH6927-111',
    size: '43',
    buyCostPln: 980,
    currentNetProfitPln: 200,
    quarter: 'Q1',
  });
  assert.equal(hvfOut.recommendation, 'LONG_HOLD');

  const sizeOut = sandbox.PerelkiBrandSizeMatrix.convertSize('44 2/3', { brand: 'adidas' });
  assert.equal(sizeOut.us, 10.5);
  assert.equal(sizeOut.uk, 10);

  assert.equal(sandbox.PerelkiStoreSmokeMatrix.MASTER_43_STORE_CATALOG.length, 43);

  const allocOut = sandbox.PerelkiCapitalAllocator.optimizeBasket([
    { id: 'd1', sku: 'DD1391-100', brand: 'Nike', size: '43', buyCostPln: 270, netProfitPln: 95 },
    { id: 'd2', sku: 'U9060MAC', brand: 'New Balance', size: '43', buyCostPln: 490, netProfitPln: 165 },
  ], { budgetPln: 2000 });
  assert.ok(allocOut.selected.length >= 1, 'Embedded PerelkiCapitalAllocator must select profitable deals');
});

// ============================================================================
// 3. STATYCZNA + VM WERYFIKACJA `scanner/flip_dashboard.html`
// ============================================================================

test('FlipDashboard HTML: ścisłe CSP, brak zewnętrznych skryptów/CDN, zero sekretów i poprawna składnia inline JS', () => {
  assert.equal(fs.existsSync(FLIP_DASHBOARD_HTML_PATH), true, 'scanner/flip_dashboard.html must exist');
  const html = fs.readFileSync(FLIP_DASHBOARD_HTML_PATH, 'utf8');

  assertStrictCspAndNoExternalCdn(html, 'scanner/flip_dashboard.html');
  assertNoSecretsInText(html, 'scanner/flip_dashboard.html');
  assertAllInlineScriptsParseCleanly(html, 'scanner/flip_dashboard.html');
});

test('FlipDashboard HTML: obecność zakładek #tabBtnWatchlist i #tabBtnAllocator oraz Sniper Card enrichment (Hold-vs-Flip + mapa EU/US/CM)', () => {
  assert.equal(fs.existsSync(FLIP_DASHBOARD_HTML_PATH), true, 'scanner/flip_dashboard.html must exist');
  const html = fs.readFileSync(FLIP_DASHBOARD_HTML_PATH, 'utf8');

  // 1. Nowe zakładki Pro UI
  assert.match(html, /id=["']tabBtnWatchlist["']/, 'scanner/flip_dashboard.html must contain #tabBtnWatchlist');
  assert.match(html, /id=["']tabBtnAllocator["']/, 'scanner/flip_dashboard.html must contain #tabBtnAllocator');

  // 2. Integracja Sniper Card enrichment z Hold-vs-Flip i mapą rozmiarów EU/US/CM
  const hasHoldIntegration = /computeSniperCardEnrichment|PerelkiHoldVsFlip|adviseHoldVsFlip|holdVsFlip|QUICK\s*FLIP|LONG\s*HOLD|SHORT\s*HOLD/i.test(html);
  assert.equal(
    hasHoldIntegration,
    true,
    'scanner/flip_dashboard.html must include Sniper Card Hold-vs-Flip enrichment'
  );

  const hasSizeMatrixIntegration = (
    /computeSniperCardEnrichment|PerelkiBrandSizeMatrix|convertSize|sizeMap|sizeMatrix/i.test(html) &&
    /\bEU\b/.test(html) &&
    /\bUS\b/.test(html) &&
    /\bCM\b/i.test(html)
  );
  assert.equal(
    hasSizeMatrixIntegration,
    true,
    'scanner/flip_dashboard.html must include Sniper Card EU/US/CM size mapping enrichment'
  );

  // 3. Brak niebezpiecznych wywołań eval / new Function w kodzie dashboardu
  const scripts = extractInlineScripts(html);
  const allJs = scripts.join('\n');
  assert.equal(/\beval\s*\(/.test(allJs), false, 'scanner/flip_dashboard.html must NOT contain eval()');
  assert.equal(/\bnew\s+Function\s*\(/.test(allJs), false, 'scanner/flip_dashboard.html must NOT contain new Function()');
});

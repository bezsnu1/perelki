'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const matrix = require('../scripts/store_smoke_matrix.js');

const REPO_ROOT = path.resolve(__dirname, '..');
const LOCAL_STORES_JSON = path.join(REPO_ROOT, 'config', 'stores.json');

test('StoreSmokeMatrix: pełny katalog 43 sklepów ma unikalne ID, poprawne URL HTTPS, dokładny podział Tier 1/2/3 i 100% pokrycia stores.json', () => {
  const catalog = matrix.MASTER_43_STORE_CATALOG;
  assert.equal(catalog.length, 43, 'Katalog master musi zawierać dokładnie 43 sklepy');

  const ids = new Set();
  for (const s of catalog) {
    assert.ok(s.id && !ids.has(s.id), `Duplikat lub puste ID sklepu: ${s.id}`);
    ids.add(s.id);
    assert.ok([1, 2, 3].includes(s.tier), `Nieprawidłowy tier dla ${s.id}: ${s.tier}`);
    assert.match(s.sampleUrl, /^https:\/\//, `URL sklepu ${s.id} musi używać HTTPS`);
    assert.ok(['pl_retail', 'eu_retail', 'pl_resale'].includes(s.layer), `Nieznana warstwa: ${s.layer}`);
    assert.ok(s.defaultRateLimitMs >= 1000, `Rate limit dla ${s.id} nie powinien być agresywny (<1000 ms)`);
  }

  const loaded = matrix.loadRolloutMatrix({ configPath: LOCAL_STORES_JSON, source: 'merged' });
  assert.equal(loaded.summary.totalCatalogStores, 43);
  assert.equal(loaded.summary.totalInMatrix, 43);
  assert.equal(loaded.summary.byTier[1], 20);
  assert.equal(loaded.summary.byTier[2], 13);
  assert.equal(loaded.summary.byTier[3], 10);
  assert.equal(loaded.summary.byLayer.pl_retail, 19);
  assert.equal(loaded.summary.byLayer.eu_retail, 21);
  assert.equal(loaded.summary.byLayer.pl_resale, 3);

  // Każdy sklep z lokalnego config/stores.json musi mieć dokładny profil w katalogu
  const localOnly = matrix.loadRolloutMatrix({ configPath: LOCAL_STORES_JSON, source: 'config' });
  assert.ok(localOnly.stores.length >= 23);
  for (const s of localOnly.stores) {
    assert.equal(s.catalogMatched, true, `Lokalny sklep ${s.id} nie został rozpoznany w katalogu 43!`);
    assert.equal(s.configuredInLocalJson, true);
  }
});

test('StoreSmokeMatrix: heurystyka klasyfikuje nieznane przyszłe sklepy (Fala 10+) oraz poprawnie parsuje filtry tierów', () => {
  const shopifyNew = matrix.classifyStore({
    id: 'future_shopify_eu',
    name: 'Future Shopify EU',
    layer: 'eu_retail',
    country: 'NL',
    currency: 'EUR',
    extraction: 'shopify_json+json_ld+html',
    urls: ['https://future.example/collections/sale/products.json'],
  });
  assert.equal(shopifyNew.tier, 1);
  assert.equal(shopifyNew.catalogMatched, false);

  const sfccNew = matrix.classifyStore({
    id: 'future_sfcc_eu',
    name: 'Future SFCC EU',
    layer: 'eu_retail',
    country: 'DE',
    currency: 'EUR',
    extraction: 'sfcc_html+json_ld',
    urls: ['https://sfcc.example/sale'],
  });
  assert.equal(sfccNew.tier, 2);

  const resaleNew = matrix.classifyStore({
    id: 'future_resale_pl',
    name: 'Future Resale PL',
    layer: 'pl_resale',
    country: 'PL',
    currency: 'PLN',
    extraction: 'vinted_api_json+html',
    urls: ['https://resale.example/api'],
  });
  assert.equal(resaleNew.tier, 3);

  assert.deepEqual([...matrix.parseTierFilter('1')], [1]);
  assert.deepEqual([...matrix.parseTierFilter('tier1,tier2')].sort(), [1, 2]);
  assert.deepEqual([...matrix.parseTierFilter('all')].sort(), [1, 2, 3]);
  assert.deepEqual([...matrix.parseTierFilter('')].sort(), [1, 2, 3]);
});

test('StoreSmokeMatrix: tryb --dry-run (domyślny) wykonuje ZERO zapytań sieciowych, wyłapuje ostrzeżenia rate-limit i buduje 1-wierszową komendę Tier 1', async () => {
  let networkCalls = 0;
  const throwingFetch = async () => {
    networkCalls++;
    throw new Error('dry-run MUST NOT call fetch!');
  };

  // 1. Filtr --tier=1 w dry-run
  const reportT1 = await matrix.runSmokeDiagnostics({
    configPath: LOCAL_STORES_JSON,
    tiers: '1',
    dryRun: true,
    fetchFn: throwingFetch,
  });
  assert.equal(networkCalls, 0, 'Tryb --dry-run nie może wysłać żadnego zapytania HTTP');
  assert.equal(reportT1.mode, 'dry-run');
  assert.equal(reportT1.results.length, 20);
  assert.ok(reportT1.results.every((r) => r.tier === 1 && r.urlValid && r.probe === null));
  assert.ok(reportT1.commands.tier1MasterCommand.startsWith('python3 -m scrapers.runner --stores '));
  assert.equal(reportT1.commands.tier1MasterCsv.split(',').length, 20);
  assert.ok(reportT1.commands.tier1MasterCsv.includes('asphaltgold_eu'));
  assert.ok(reportT1.commands.tier1MasterCsv.includes('distance_pl'));
  assert.ok(!reportT1.commands.tier1MasterCsv.includes('zalando_pl'));
  assert.ok(!reportT1.commands.tier1MasterCsv.includes('vinted_pl'));

  // 2. Pełny raport wykrywa ostrzeżenia rate-limit (np. sizeer_pl 1000 ms < min Tier 2 1200 ms)
  const reportAll = await matrix.runSmokeDiagnostics({
    configPath: LOCAL_STORES_JSON,
    tiers: 'all',
    dryRun: true,
    fetchFn: throwingFetch,
  });
  assert.equal(reportAll.results.length, 43);
  const sizeer = reportAll.results.find((r) => r.id === 'sizeer_pl');
  assert.ok(sizeer && sizeer.warnings.some((w) => w.includes('poniżej zalecanego minimum')));

  // 3. Filtr po warstwie eu_retail + Tier 1
  const euT1 = await matrix.runSmokeDiagnostics({
    configPath: LOCAL_STORES_JSON,
    tiers: '1',
    layers: 'eu_retail',
    dryRun: true,
    fetchFn: throwingFetch,
  });
  assert.equal(euT1.results.length, 12);
  assert.ok(euT1.results.every((r) => r.layer === 'eu_retail' && r.tier === 1));
});

test('StoreSmokeMatrix: live smoke probe (z mock fetch) rozróżnia JSON, JSON-LD, 429, blokadę WAF/CAPTCHA (STOP bez ponowień) i sugeruje zmianę tiera', async () => {
  const mockConfig = {
    stores: [
      { id: 'asphaltgold_eu', urls: ['https://www.asphaltgold.com/collections/sale/products.json?limit=100'], rateLimitMs: 1100 },
      { id: 'distance_pl', urls: ['https://distance.pl/wyprzedaz'], rateLimitMs: 1000 },
      { id: 'solebox_eu', urls: ['https://www.solebox.com/en_EU/c/sale/footwear'], rateLimitMs: 1400 },
      { id: 'footlocker_eu', urls: ['https://www.footlocker.eu/en/category/sale/shoes.html'], rateLimitMs: 2000 },
      { id: 'sns_eu', urls: ['https://www.sneakersnstuff.com/collections/sale/products.json?limit=100'], rateLimitMs: 1200 },
      { id: 'sportano_pl', urls: ['https://sportano.pl/wyprzedaz/buty-sportowe'], rateLimitMs: 1000 },
    ],
  };

  const callsPerUrl = new Map();
  const mockFetch = async (url) => {
    callsPerUrl.set(url, (callsPerUrl.get(url) || 0) + 1);
    if (url.includes('asphaltgold')) {
      return {
        status: 200,
        headers: { 'content-type': 'application/json' },
        text: async () => JSON.stringify({ products: [{ id: 1 }, { id: 2 }, { id: 3 }] }),
      };
    }
    if (url.includes('distance.pl')) {
      return {
        status: 200,
        headers: { 'content-type': 'text/html; charset=utf-8' },
        text: async () => '<html><head><script type="application/ld+json">{"@type":"ItemList"}</script></head><body>OK</body></html>',
      };
    }
    if (url.includes('solebox')) {
      return {
        status: 429,
        headers: { 'retry-after': '15' },
        text: async () => 'Too Many Requests',
      };
    }
    if (url.includes('footlocker')) {
      return {
        status: 403,
        headers: { 'x-datadome': 'protected' },
        text: async () => '<html><body>DataDome blocked</body></html>',
      };
    }
    if (url.includes('sneakersnstuff')) {
      // Symulacja: sklep Tier 1 nagle dostał Cloudflare challenge -> sugeruj przeniesienie do Tier 3!
      return {
        status: 200,
        headers: { 'content-type': 'text/html' },
        text: async () => '<html><title>Just a moment...</title><div class="cf-challenge">Checking browser</div></html>',
      };
    }
    throw new Error('Request aborted: timeout');
  };

  const liveReport = await matrix.runSmokeDiagnostics({
    configObj: mockConfig,
    source: 'config',
    tiers: 'all',
    dryRun: false,
    concurrency: 2,
    fetchFn: mockFetch,
  });

  assert.equal(liveReport.mode, 'live-smoke');
  assert.equal(liveReport.probeStats.passed, 2);
  assert.equal(liveReport.probeStats.blockedWaf, 2);
  assert.equal(liveReport.probeStats.rateLimited, 1);
  assert.equal(liveReport.probeStats.failed, 1);

  const byId = new Map(liveReport.results.map((r) => [r.id, r]));
  assert.equal(byId.get('asphaltgold_eu').probe.verdict, 'PASS_DIRECT_JSON');
  assert.equal(byId.get('asphaltgold_eu').probe.structuredItemsHint, 3);
  assert.equal(byId.get('distance_pl').probe.verdict, 'PASS_DIRECT_HTML_JSONLD');
  assert.equal(byId.get('solebox_eu').probe.verdict, 'WARN_RATE_LIMITED');
  assert.equal(byId.get('footlocker_eu').probe.verdict, 'BLOCKED_WAF_CHALLENGE');
  assert.equal(byId.get('footlocker_eu').probe.wafDetected, 'DataDome');
  assert.equal(byId.get('sns_eu').probe.verdict, 'BLOCKED_WAF_CHALLENGE');
  assert.equal(byId.get('sns_eu').probe.suggestedTier, 3);
  assert.equal(byId.get('sportano_pl').probe.verdict, 'FAIL_TIMEOUT');

  // Każdy URL musiał być wywołany DOKŁADNIE RAZ (zero ponowień / zero obchodzenia WAF!)
  for (const [url, count] of callsPerUrl.entries()) {
    assert.equal(count, 1, `Sklep ${url} został odpytany ${count} razy zamiast 1!`);
  }
  assert.ok(liveReport.probeStats.reclassificationHints.some((h) => h.id === 'sns_eu' && h.suggestedTier === 3));
});

test('StoreSmokeMatrix: redactProxyUrl maskuje poświadczenia i nigdy nie ujawnia haseł w raporcie ani Markdownie', async () => {
  assert.equal(
    matrix.redactProxyUrl('http://reseller_user:SuperSecretPass99!@gate.proxy.example:8080'),
    'http://***:***@gate.proxy.example:8080'
  );
  assert.equal(
    matrix.redactProxyUrl('socks5://u:p@10.0.0.5:1080'),
    'socks5://***:***@10.0.0.5:1080'
  );
  assert.equal(matrix.redactProxyUrl(''), '');

  const report = await matrix.runSmokeDiagnostics({
    configPath: LOCAL_STORES_JSON,
    tiers: '3',
    dryRun: true,
    env: {
      PROXY_URL: 'http://my_login:ULTRA_SECRET_TOKEN_XYZ@proxy.example:9000',
      PLAYWRIGHT_ENABLED: 'true',
    },
  });

  const serialized = JSON.stringify(report);
  const md = matrix.formatMatrixMarkdown(report);
  assert.equal(report.summary.proxyConfigured, true);
  assert.equal(report.summary.proxyRedacted, 'http://***:***@proxy.example:9000');
  assert.ok(!serialized.includes('ULTRA_SECRET_TOKEN_XYZ'), 'Hasło proxy nie może trafić do JSON!');
  assert.ok(!serialized.includes('my_login'), 'Login proxy nie może trafić do JSON!');
  assert.ok(!md.includes('ULTRA_SECRET_TOKEN_XYZ'), 'Hasło proxy nie może trafić do Markdown!');
});

test('StoreSmokeMatrix: raport Markdown zawiera wszystkie 3 sekcje tierów, 43 sklepy oraz gotową komendę Tier 1', async () => {
  const report = await matrix.runSmokeDiagnostics({
    configPath: LOCAL_STORES_JSON,
    tiers: 'all',
    dryRun: true,
  });
  const md = matrix.formatMatrixMarkdown(report);
  assert.ok(md.includes('# 🛡️ Perełki Anti-Bot Rollout Matrix'));
  assert.ok(md.includes('## 🚀 Jedno polecenie na natychmiastowy start'));
  assert.ok(md.includes('## Tier 1 — Direct HTTP / JSON-LD (Day-1 Ready) (20)'));
  assert.ok(md.includes('## Tier 2 — Header / Cookie / Locale Tuning (13)'));
  assert.ok(md.includes('## Tier 3 — Playwright / Residential Egress / Manual Feed (10)'));
  assert.ok(md.includes('python3 -m scrapers.runner --stores '));

  // Weryfikacja zgodności dokumentacji AG_ANTIBOT_PROXY_GUIDE.md z katalogiem 43 sklepów
  const guidePath = path.join(REPO_ROOT, 'AG_ANTIBOT_PROXY_GUIDE.md');
  assert.ok(fs.existsSync(guidePath), 'Brak pliku AG_ANTIBOT_PROXY_GUIDE.md');
  const guideText = fs.readFileSync(guidePath, 'utf8');
  for (const s of matrix.MASTER_43_STORE_CATALOG) {
    assert.ok(guideText.includes(`\`${s.id}\``), `AG_ANTIBOT_PROXY_GUIDE.md musi dokumentować sklep ${s.id}`);
  }
});

test('Shopify 429 pauses other catalog probes without suppressing independent stores', async () => {
  const config = JSON.parse(fs.readFileSync(LOCAL_STORES_JSON, 'utf8'));
  config.stores = config.stores.filter(x => ['sns_eu','asphaltgold_eu','intersport_pl'].includes(x.id));
  const calls = [];
  const report = await matrix.runSmokeDiagnostics({
    source: 'config', configObj: config, dryRun: false, concurrency: 3,
    fetchFn: async url => {
      calls.push(url);
      return url.includes('products.json') ?
        { status: 429, headers:{'retry-after':'90'}, text:async()=>'' } :
        { status: 200, headers:{'content-type':'text/html'}, text:async()=>'<html>Sale</html>' };
    },
  });
  assert.equal(calls.length, 2);
  assert.equal(report.probeStats.skipped, 1);
  assert.equal(report.results.find(x=>x.probe?.httpStatus===429).probe.retryAfter,'90');
  assert.ok(calls.some(url=>url.includes('intersport.pl')));
});

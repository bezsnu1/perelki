'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const movers = require('../scripts/market_movers.js');
const vault = require('../scripts/vault_backup.js');

const DAY_MS = 86400 * 1000;
const NOW_MS = Date.parse('2026-12-25T12:00:00Z');
const daysAgo = (d) => NOW_MS - d * DAY_MS;

// ============================================================================
// 1. TIME-SERIES MARKET MOVERS (7d / 30d / 90d, TRENDY, VOLATILITY SCORE, RAPORTY)
// ============================================================================

test('MarketMovers: wykrywa trendy 7d/30d/90d (STRONG_UPTREND, STRONG_DOWNTREND, SIDEWAYS, DIP_BUY) i regresję OLS', () => {
  const dataset = {
    series: {
      // 1. AJ4 Military Black — konsekwentny silny trend wzrostowy na 90d / 30d / 7d
      'DH6927-111': [
        { tsMs: daysAgo(90), price: 1100, store: 'stockx' },
        { tsMs: daysAgo(60), price: 1180, store: 'stockx' },
        { tsMs: daysAgo(30), price: 1250, store: 'stockx' },
        { tsMs: daysAgo(14), price: 1320, store: 'vinted' },
        { tsMs: daysAgo(7), price: 1360, store: 'vinted' },
        { tsMs: daysAgo(0), price: 1480, store: 'vinted' },
      ],
      // 2. Nike Dunk Low Panda — silny spadek (restocki) na 90d / 30d / 7d
      'DD1391-100': [
        { tsMs: daysAgo(90), price: 520, store: 'vinted' },
        { tsMs: daysAgo(60), price: 490, store: 'vinted' },
        { tsMs: daysAgo(30), price: 455, store: 'vinted' },
        { tsMs: daysAgo(14), price: 430, store: 'vinted' },
        { tsMs: daysAgo(7), price: 410, store: 'vinted' },
        { tsMs: daysAgo(0), price: 365, store: 'vinted' },
      ],
      // 3. Nike AF1 Triple White — płaski, ultra-stabilny rynek (SIDEWAYS + LOW volatility)
      'CW2288-111': [
        { tsMs: daysAgo(90), price: 425, store: 'vinted' },
        { tsMs: daysAgo(60), price: 428, store: 'vinted' },
        { tsMs: daysAgo(30), price: 426, store: 'vinted' },
        { tsMs: daysAgo(14), price: 430, store: 'vinted' },
        { tsMs: daysAgo(7), price: 428, store: 'vinted' },
        { tsMs: daysAgo(0), price: 430, store: 'vinted' },
      ],
      // 4. Asics Gel-Kayano 14 — 30d wzrost (+11%), 7d chwilowa korekta (-6%) => DIP_BUY!
      '1201A019-108': [
        { tsMs: daysAgo(90), price: 740, store: 'stockx' },
        { tsMs: daysAgo(30), price: 780, store: 'stockx' },
        { tsMs: daysAgo(14), price: 890, store: 'stockx' },
        { tsMs: daysAgo(7), price: 920, store: 'vinted' },
        { tsMs: daysAgo(0), price: 865, store: 'vinted' },
      ],
    },
  };

  const report = movers.buildWeeklyMoversReport(dataset, { nowMs: NOW_MS });
  assert.equal(report.totalSkusAnalyzed, 4);
  assert.equal(report.reportDate, '2026-12-25');

  const bySku = new Map(report.allSkus.map((s) => [s.sku, s]));
  const aj4 = bySku.get('DH6927-111');
  const dunk = bySku.get('DD1391-100');
  const af1 = bySku.get('CW2288-111');
  const kayano = bySku.get('1201A019-108');

  // AJ4: silny wzrost we wszystkich 3 oknach + dodatni OLS
  assert.equal(aj4.trendDirection, 'STRONG_UPTREND');
  assert.ok(aj4.change7dPct > 8);
  assert.ok(aj4.change30dPct > 15);
  assert.ok(aj4.change90dPct > 30);
  assert.ok(aj4.slopePctPerWeek > 1.5);
  assert.equal(report.topGainers7d[0].sku, 'DH6927-111');
  assert.equal(report.topGainers30d[0].sku, 'DH6927-111');
  assert.equal(report.topGainers90d[0].sku, 'DH6927-111');

  // Dunk Panda: silny spadek we wszystkich 3 oknach + ujemny OLS
  assert.equal(dunk.trendDirection, 'STRONG_DOWNTREND');
  assert.ok(dunk.change7dPct < -10);
  assert.ok(dunk.change30dPct < -15);
  assert.ok(dunk.change90dPct < -25);
  assert.ok(dunk.slopePctPerWeek < -1.5);
  assert.equal(report.topLosers7d[0].sku, 'DD1391-100');
  assert.equal(report.topLosers90d[0].sku, 'DD1391-100');

  // AF1: stabilny ruch boczny + niska zmienność
  assert.equal(af1.trendDirection, 'SIDEWAYS');
  assert.equal(af1.volatility.volatilityGrade, 'LOW');
  assert.equal(af1.signalCode, 'STABLE_FLIP');
  assert.equal(report.mostStable[0].sku, 'CW2288-111');

  // Kayano 14: 30d trend wzrostowy, ale 7d korekta => alert DIP_BUY!
  assert.ok(kayano.change30dPct > 8);
  assert.ok(kayano.change7dPct < -5);
  assert.equal(kayano.signalCode, 'DIP_BUY');
  assert.ok(report.dipBuyAlerts.some((x) => x.sku === '1201A019-108'));
});

test('MarketMovers: Volatility Score (0–100) poprawnie rozróżnia rynek stabilny, umiarkowany i ekstremalny whipsaw', () => {
  const calm = movers.computeVolatilityScore([
    { price: 420 }, { price: 422 }, { price: 419 }, { price: 421 }, { price: 420 },
  ]);
  const moderate = movers.computeVolatilityScore([
    { price: 500 }, { price: 545 }, { price: 515 }, { price: 580 }, { price: 560 },
  ]);
  const chaotic = movers.computeVolatilityScore([
    { price: 620 }, { price: 310 }, { price: 600 }, { price: 295 }, { price: 640 }, { price: 280 },
  ]);

  assert.equal(calm.volatilityGrade, 'LOW');
  assert.ok(calm.volatilityScore < 15);
  assert.equal(moderate.volatilityGrade, 'MODERATE');
  assert.ok(moderate.volatilityScore >= 25 && moderate.volatilityScore < 55);
  assert.equal(chaotic.volatilityGrade, 'EXTREME');
  assert.ok(chaotic.volatilityScore >= 85);
  assert.ok(chaotic.cvPct > moderate.cvPct && moderate.cvPct > calm.cvPct);
});

test('MarketMovers: formatuje Weekly Market Movers (Markdown, Telegram ≤4000 znaków z escapowaniem HTML, Discord Embed) + mock wysyłki', async () => {
  const input = {
    snapshots: [
      {
        timestamp: new Date(daysAgo(30)).toISOString(),
        offers: [
          { sku: 'U9060MAC', brand: 'New Balance', title: 'NB 9060 <Sea> & |Salt|', pricePln: 620 },
          { sku: 'B75806', brand: 'adidas', title: 'adidas Samba OG', pricePln: 460 },
        ],
      },
      {
        timestamp: new Date(daysAgo(7)).toISOString(),
        offers: [
          { sku: 'U9060MAC', brand: 'New Balance', title: 'NB 9060 <Sea> & |Salt|', pricePln: 680 },
          { sku: 'B75806', brand: 'adidas', title: 'adidas Samba OG', pricePln: 420 },
        ],
      },
      {
        timestamp: new Date(daysAgo(0)).toISOString(),
        offers: [
          { sku: 'U9060MAC', brand: 'New Balance', title: 'NB 9060 <Sea> & |Salt|', pricePln: 760 },
          { sku: 'B75806', brand: 'adidas', title: 'adidas Samba OG', pricePln: 365 },
        ],
      },
    ],
  };

  const report = movers.buildWeeklyMoversReport(input, { nowMs: NOW_MS });
  const md = movers.formatMoversMarkdown(report);
  const tg = movers.formatMoversTelegram(report);
  const dc = movers.formatMoversDiscord(report);

  // Markdown: wszystkie sekcje + escape pipe `|` w tabelach
  assert.ok(md.includes('# 📈 Perełki Weekly Market Movers — 2026-12-25'));
  assert.ok(md.includes('## 🚀 Top Wzrosty'));
  assert.ok(md.includes('## 🔻 Top Spadki'));
  assert.ok(md.includes('## ⚡ Najwyższa Zmienność'));
  assert.ok(!md.includes('|Salt|'), 'Pipe w tytule musi być zastąpiony w tabeli Markdown');

  // Telegram: poprawne escapowanie HTML + limit ≤ 4000 znaków
  assert.ok(tg.includes('&lt;Sea&gt; &amp; |Salt|'));
  assert.ok(tg.length <= 4000);

  // Discord: poprawne pola Embed (każde ≤ 1024 znaki)
  assert.equal(dc.username, 'Perelki Market Movers');
  assert.equal(dc.embeds.length, 1);
  assert.equal(dc.embeds[0].fields.length, 3);
  for (const f of dc.embeds[0].fields) {
    assert.ok(f.value.length <= 1024);
  }

  // Mock wysyłki bez sieci (weryfikacja odczytu wyłącznie z env)
  const sentCalls = [];
  const mockFetch = async (url, init) => {
    sentCalls.push({ url, body: JSON.parse(init.body) });
    return { ok: true, status: 200 };
  };
  const skipRes = await movers.sendMoversReport(report, {}, { fetchFn: mockFetch });
  assert.equal(skipRes.telegram.skipped, true);
  assert.equal(skipRes.discord.skipped, true);
  assert.equal(sentCalls.length, 0);

  const deliverRes = await movers.sendMoversReport(
    report,
    { TELEGRAM_BOT_TOKEN: 'TEST_TOKEN', TELEGRAM_CHAT_ID: '12345', DISCORD_WEBHOOK_URL: 'https://discord.example/hook' },
    { fetchFn: mockFetch }
  );
  assert.equal(deliverRes.telegram.ok, true);
  assert.equal(deliverRes.discord.ok, true);
  assert.equal(sentCalls.length, 2);
  assert.equal(sentCalls[0].body.parse_mode, 'HTML');

  // Wczytanie realnego pliku `data/sku_price_cache.json` z repozytorium
  const liveCache = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'sku_price_cache.json'), 'utf8'));
  const liveReport = movers.buildWeeklyMoversReport(liveCache);
  assert.ok(liveReport.totalSkusInput > 50);
  assert.ok(liveReport.totalSkusAnalyzed > 10);
});

// ============================================================================
// 2. VAULT BACKUP, SHA-256 VERIFY & SAFE RESTORE (--dry-run)
// ============================================================================

function setupMockWorkspace() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'perelki-vault-test-'));
  const dataDir = path.join(tmpRoot, 'data');
  fs.mkdirSync(dataDir, { recursive: true });

  const fixtures = {
    'data/sku_resell_cache.json': { version: 1, skus: { 'Nike|DD1391100': { sku: 'DD1391-100', observations: [{ ts: 1798100000, price: 420 }] } } },
    'data/flip_portfolio.json': { version: '1.0.0', items: [{ id: 'f1', sku: 'DH6927-111', buyPricePln: 950, sellPricePln: 1380 }] },
    'data/alert_history.json': { version: 1, alerts: [{ id: 'a1', sku: 'U9060MAC', sentAt: '2026-12-24T10:00:00Z' }] },
    'data/store_prices.json': { 'DD1391-100': { minPln: 289, store: 'bstn_eu' } },
    'data/lens_live.json': { offer_1: { matched_urls: [{ store: 'ws2.pl', price: 499 }] } },
  };
  for (const [rel, obj] of Object.entries(fixtures)) {
    fs.writeFileSync(path.join(tmpRoot, rel), `${JSON.stringify(obj, null, 2)}\n`, 'utf8');
  }
  return { tmpRoot, backupDir: path.join(tmpRoot, 'backups'), fixtures };
}

test('VaultBackup: tworzy spójną kopię wszystkich 5 kluczowych baz JSON z SHA-256, weryfikuje integralność i obsługuje retencję', () => {
  const { tmpRoot, backupDir } = setupMockWorkspace();
  try {
    const bk = vault.createBackup({
      rootDir: tmpRoot,
      backupDir,
      label: 'weekly',
      now: new Date('2026-12-25T10:00:00Z'),
    });
    assert.equal(bk.ok, true);
    assert.equal(bk.fileCount, 5);
    assert.equal(bk.missingTargets.length, 0);
    assert.match(bk.bundleSha256, /^[a-f0-9]{64}$/);
    assert.ok(fs.existsSync(bk.manifestPath));

    // Weryfikacja SHA-256 i manifestu
    const ver = vault.verifyBackup(bk.snapshotDir);
    assert.equal(ver.ok, true);
    assert.equal(ver.verifiedCount, 5);
    assert.equal(ver.failedCount, 0);
    assert.equal(ver.tamperedManifest, false);
    assert.equal(ver.orphanFiles.length, 0);

    // Rotacja retencji (keep 2 z 3 utworzonych snapshotów)
    vault.createBackup({ rootDir: tmpRoot, backupDir, label: 'run2', now: new Date('2026-12-25T11:00:00Z') });
    const bk3 = vault.createBackup({ rootDir: tmpRoot, backupDir, label: 'run3', retentionCount: 2, now: new Date('2026-12-25T12:00:00Z') });
    assert.equal(bk3.prunedSnapshots.length, 1);
    const listed = vault.listBackups(backupDir);
    assert.equal(listed.length, 2);
    assert.equal(listed[0].label, 'run3');

    // Odrzuca tworzenie backupu jeśli źródłowy JSON jest uszkodzony!
    fs.writeFileSync(path.join(tmpRoot, 'data/flip_portfolio.json'), '{broken json', 'utf8');
    assert.throws(
      () => vault.createBackup({ rootDir: tmpRoot, backupDir, label: 'corrupt' }),
      /Invalid JSON/
    );
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
  }
});

test('VaultBackup: wykrywa manipulację plikiem (1-bajtowy SHA-256 mismatch), manipulację manifestem, brak pliku, osierocony plik i path traversal', () => {
  const { tmpRoot, backupDir } = setupMockWorkspace();
  try {
    const bk = vault.createBackup({ rootDir: tmpRoot, backupDir, label: 'tamper' });
    const snap = bk.snapshotDir;

    // 1. 1-bajtowa podmiana danych w skopiowanym pliku -> SHA256_MISMATCH + blokada restore!
    const pfCopy = path.join(snap, 'files/data/flip_portfolio.json');
    const origContent = fs.readFileSync(pfCopy, 'utf8');
    fs.writeFileSync(pfCopy, origContent.replace('1380', '9999'), 'utf8');

    const v1 = vault.verifyBackup(snap);
    assert.equal(v1.ok, false);
    assert.equal(v1.corruptCount, 1);
    assert.ok(v1.details.some((d) => d.status === 'SHA256_MISMATCH'));

    const rBlocked = vault.restoreBackup(snap, { rootDir: tmpRoot, dryRun: false });
    assert.equal(rBlocked.ok, false);
    assert.equal(rBlocked.aborted, true);
    assert.equal(rBlocked.reason, 'VERIFICATION_FAILED');

    // Przywróć kopię pliku, żeby przetestować kolejne wektory
    fs.writeFileSync(pfCopy, origContent, 'utf8');
    assert.equal(vault.verifyBackup(snap).ok, true);

    // 2. Dodanie nieautoryzowanego pliku w `files/` -> wykryte jako orphanFiles
    const orphanPath = path.join(snap, 'files/data/injected.json');
    fs.writeFileSync(orphanPath, '{"evil":true}', 'utf8');
    const vOrphan = vault.verifyBackup(snap);
    assert.equal(vOrphan.ok, false);
    assert.equal(vOrphan.orphanFiles.length, 1);
    fs.unlinkSync(orphanPath);

    // 3. Manipulacja manifestem (usunięcie wpisu bez ponownego podpisu bundleSha256)
    const manifestPath = path.join(snap, 'manifest.json');
    const origManifestText = fs.readFileSync(manifestPath, 'utf8');
    const tampered = JSON.parse(origManifestText);
    tampered.entries.pop();
    fs.writeFileSync(manifestPath, JSON.stringify(tampered, null, 2), 'utf8');
    const vManifest = vault.verifyBackup(snap);
    assert.equal(vManifest.ok, false);
    assert.equal(vManifest.tamperedManifest, true);

    // 4. Path traversal w manifeście (nawet z przeliczonym bundleSha256!) -> zablokowane!
    const evilManifest = JSON.parse(origManifestText);
    evilManifest.entries[0].relativePath = '../../etc/evil.json';
    evilManifest.bundleSha256 = vault.computeBundleSha256(evilManifest.entries);
    fs.writeFileSync(manifestPath, JSON.stringify(evilManifest, null, 2), 'utf8');
    const vTrav = vault.verifyBackup(snap);
    assert.equal(vTrav.ok, false);
    assert.ok(vTrav.details.some((d) => d.status === 'UNSAFE_PATH'));
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
  }
});

test('VaultBackup: restore --dry-run nie dotyka dysku, a pełny restore tworzy pre-restore backup i odtwarza pliki 1:1 co do bajtu', () => {
  const { tmpRoot, backupDir } = setupMockWorkspace();
  try {
    const origPortfolioSha = vault.sha256File(path.join(tmpRoot, 'data/flip_portfolio.json'));
    const origAlertsSha = vault.sha256File(path.join(tmpRoot, 'data/alert_history.json'));

    const bk = vault.createBackup({ rootDir: tmpRoot, backupDir, label: 'golden' });

    // Symuluj awarię na produkcji: nadpisanie portfela i skasowanie historii alertów!
    const modifiedPf = JSON.stringify({ version: '1.0.0', items: [{ id: 'broken_edit' }] });
    fs.writeFileSync(path.join(tmpRoot, 'data/flip_portfolio.json'), modifiedPf, 'utf8');
    fs.unlinkSync(path.join(tmpRoot, 'data/alert_history.json'));

    // 1. Dry-run: musi pokazać dokładny plan (1 CREATE, 1 OVERWRITE, 3 UNCHANGED) i NIE zmieniać żadnego pliku!
    const dry = vault.restoreBackup(bk.snapshotDir, { rootDir: tmpRoot, dryRun: true });
    assert.equal(dry.ok, true);
    assert.equal(dry.dryRun, true);
    assert.equal(dry.wouldCreateCount, 1);
    assert.equal(dry.wouldOverwriteCount, 1);
    assert.equal(dry.unchangedCount, 3);
    assert.equal(dry.restoredCount, 0);
    assert.equal(fs.existsSync(path.join(tmpRoot, 'data/alert_history.json')), false, 'dry-run nie może tworzyć plików');
    assert.equal(fs.readFileSync(path.join(tmpRoot, 'data/flip_portfolio.json'), 'utf8'), modifiedPf, 'dry-run nie może nadpisywać plików');

    // 2. Selektywny restore (--only flip_portfolio) + automatyczny pre-restore backup
    const partial = vault.restoreBackup(bk.snapshotDir, {
      rootDir: tmpRoot,
      dryRun: false,
      onlyTargets: ['flip_portfolio'],
      preRestoreBackup: true,
    });
    assert.equal(partial.ok, true);
    assert.equal(partial.restoredCount, 1);
    assert.ok(partial.preRestoreSnapshotDir && fs.existsSync(partial.preRestoreSnapshotDir));
    assert.equal(vault.verifyBackup(partial.preRestoreSnapshotDir).ok, true);
    assert.equal(vault.sha256File(path.join(tmpRoot, 'data/flip_portfolio.json')), origPortfolioSha);
    assert.equal(fs.existsSync(path.join(tmpRoot, 'data/alert_history.json')), false, 'selektywny restore nie może ruszać innych celów');

    // 3. Pełny restore odtwarza brakujący `alert_history.json`, resztę raportuje jako UNCHANGED
    const full = vault.restoreBackup(bk.snapshotDir, { rootDir: tmpRoot, dryRun: false });
    assert.equal(full.ok, true);
    assert.equal(full.restoredCount, 1);
    assert.equal(full.unchangedCount, 4);
    assert.equal(vault.sha256File(path.join(tmpRoot, 'data/alert_history.json')), origAlertsSha);
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true });
  }
});

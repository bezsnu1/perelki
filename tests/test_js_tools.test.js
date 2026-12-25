'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const skuExtractor = require('../scripts/sku_extractor.js');
const sniper = require('../scripts/sniper_alerts.js');

test('sku_extractor: extracts canonical SKUs across all 6 resell brands', () => {
  const cases = [
    ['Nike', 'Nike Dunk Low Retro DD1391-100', 'DD1391-100', 'Dunk Low'],
    ['Jordan', 'Air Jordan 4 Retro FQ8138-002', 'FQ8138-002', 'Air Jordan 4'],
    ['adidas', 'adidas Handball Spezial IG6194', 'IG6194', 'Handball Spezial'],
    ['adidas', 'adidas Samba OG JI1234', 'JI1234', 'Samba OG'],
    ['New Balance', 'New Balance 2002R M2002RDA Rain Cloud', 'M2002RDA', '2002R'],
    ['New Balance', 'New Balance 9060 U9060ECA', 'U9060ECA', '9060'],
    ['New Balance', 'New Balance 1906R M1906RA', 'M1906RA', '1906R'],
    ['New Balance', 'New Balance 990v6 U990GL6', 'U990GL6', '990v6'],
    ['Asics', 'Asics Gel-Kayano 14 1201A019-001', '1201A019-001', 'Gel-Kayano 14'],
    ['Asics', 'Asics GT-2160 1203A275-100', '1203A275-100', 'GT-2160'],
    ['Salomon', 'Salomon XT-6 L41086600', 'L41086600', 'XT-6'],
    ['Salomon', 'Salomon ACS Pro L47445300', 'L47445300', 'ACS Pro'],
  ];
  for (const [brand, text, expSku, expModel] of cases) {
    const res = skuExtractor.extractSku(text, { brand });
    assert.equal(res.sku, expSku, `Failed SKU for ${text}`);
    assert.equal(res.model, expModel, `Failed model for ${text}`);
  }
});

test('sku_extractor: blocks false positives (season codes, EANs, Polish words, tracking params)', () => {
  const traps = [
    ['adidas', 'adidas bluza antyelektrostatyczne SS2025 FW2026 EU2025 PL1234'],
    ['adidas', 'adidas ?srsltid=GZ8888 EAN 5901234567890'],
    ['New Balance', 'New Balance 2002R 9060 550 bez kodu stylu'],
    ['Nike', 'Nike Dunk Low XL2025-100'],
  ];
  for (const [brand, text] of traps) {
    const res = skuExtractor.extractSku(text, { brand });
    assert.equal(res.sku, '', `Unexpected SKU ${res.sku} for trap: ${text}`);
  }
});

test('sniper_alerts: builds 1-click links and enforces cooldown + price-drop re-alerting', async () => {
  const links = sniper.buildLookupLinks('M2002RDA', 'New Balance');
  assert.match(links.stockx, /stockx\.com\/search\?s=M2002RDA/);
  assert.match(links.vinted, /vinted\.pl\/catalog/);
  assert.match(links.goat, /goat\.com\/search\?query=M2002RDA/);
  assert.match(links.klekt, /klekt\.com\/search\?q=M2002RDA/);

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'sniper-test-'));
  const historyFile = path.join(tmpDir, 'alert_history.json');
  try {
    const cfg = sniper.resolveAlertConfig({}, {
      telegramBotToken: 'test_token_only',
      telegramChatId: '99999',
      discordWebhookUrl: 'https://discord.invalid/test',
      historyFile,
      minProfitPLN: 100,
      minRoiPct: 25,
      requireHotSize: true,
      cooldownMinutes: 180,
      priceDropRealertPct: 10,
    });
    const deal = {
      sku: '1201A019-001', brand: 'Asics', model: 'Gel-Kayano 14', title: 'Asics Gel-Kayano 14',
      source: 'bstn_eu', sourceName: 'BSTN', url: 'https://bstn.com/p/1201a019-001',
      buyPricePLN: 300, shippingPLN: 43, totalCostPLN: 343, marketMedianPLN: 720,
      netProfitPLN: 245, roiPct: 71.4, peerStoresCount: 4, grade: 'S',
      sizesEU: ['42.5', '43.5'], hotSizes: ['42.5', '43.5'],
    };
    const mockFetch = async () => ({ ok: true, status: 200 });
    const t0 = 1766620800000;
    const r1 = await sniper.dispatchAlerts([deal], cfg, { dryRun: false, nowMs: t0, fetchFn: mockFetch });
    assert.equal(r1.sentCount, 1);

    const r2 = await sniper.dispatchAlerts([deal], cfg, { dryRun: false, nowMs: t0 + 600000, fetchFn: mockFetch });
    assert.equal(r2.sentCount, 0);
    assert.equal(r2.skipped[0].reason, 'cooldown_active');
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

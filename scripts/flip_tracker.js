#!/usr/bin/env node
'use strict';

/**
 * Perelki Resell Master — Flip Portfolio & Profit Tracker (`scripts/flip_tracker.js`).
 *
 * Tracks purchased resell inventory and realized flips:
 *   - Purchase metadata: purchaseDate, sku, brand, model, colorway, sizeEU, sourceStore, buyPricePLN, buyShippingPLN
 *   - Sale metadata: platform (Vinted / OLX / Allegro / Allegro Lokalnie / StockX / GOAT / Klekt),
 *     feePLN (auto-computed from platform preset or custom override), sellShippingPLN, sellPricePLN, soldDate
 *   - Analytics: netProfitPLN, roiPct, holdDays, monthlySummary, topModels, topStores, platformBreakdown
 *   - Atomic JSON persistence (default: data/flip_portfolio.json, gitignored) + CSV export
 *   - Zero external npm dependencies (pure Node.js 22).
 */

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

let skuExtractor = null;
try {
  skuExtractor = require('./sku_extractor.js');
} catch {
  skuExtractor = null;
}

const DEFAULT_PORTFOLIO_FILE = 'data/flip_portfolio.json';

const VALID_STATUSES = new Set(['in_stock', 'listed', 'sold', 'returned']);

/**
 * Accurate fee presets for all supported resell platforms.
 */
const PLATFORM_FEES = {
  Vinted: { commissionPct: 0.0, capPLN: null, fixedFeePLN: 0.0, defaultShippingPLN: 0.0 },
  OLX: { commissionPct: 0.0, capPLN: null, fixedFeePLN: 0.0, defaultShippingPLN: 0.0 },
  Allegro: { commissionPct: 0.105, capPLN: null, fixedFeePLN: 4.99, defaultShippingPLN: 0.0 },
  'Allegro Lokalnie': { commissionPct: 0.079, capPLN: 50.0, fixedFeePLN: 3.0, defaultShippingPLN: 0.0 },
  StockX: { commissionPct: 0.125, capPLN: null, fixedFeePLN: 0.0, defaultShippingPLN: 35.0 }, // 9.5% + 3% processing
  GOAT: { commissionPct: 0.124, capPLN: null, fixedFeePLN: 22.0, defaultShippingPLN: 40.0 },  // 9.5% + 2.9% cashout + $5
  Klekt: { commissionPct: 0.14, capPLN: null, fixedFeePLN: 0.0, defaultShippingPLN: 25.0 },
};

const PLATFORM_ALIASES = {
  vinted: 'Vinted',
  'vinted pl': 'Vinted',
  olx: 'OLX',
  'olx pl': 'OLX',
  allegro: 'Allegro',
  allegro_lokalnie: 'Allegro Lokalnie',
  'allegro lokalnie': 'Allegro Lokalnie',
  stockx: 'StockX',
  goat: 'GOAT',
  klekt: 'Klekt',
};

function round2(n) {
  return Math.round((Number(n) + Number.EPSILON) * 100) / 100;
}

function round1(n) {
  return Math.round((Number(n) + Number.EPSILON) * 10) / 10;
}

function normalizePlatform(raw) {
  if (!raw) return '';
  const key = String(raw).trim().toLowerCase();
  return PLATFORM_ALIASES[key] || String(raw).trim();
}

function normalizeIsoDate(raw, fallbackNow = new Date()) {
  if (!raw) {
    return fallbackNow.toISOString().slice(0, 10);
  }
  const s = String(raw).trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s;
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) {
    throw new Error(`Invalid date value: ${raw}`);
  }
  return d.toISOString().slice(0, 10);
}

function calculateHoldDays(purchaseDate, soldDate) {
  if (!purchaseDate || !soldDate) return null;
  const p = Date.parse(`${purchaseDate}T00:00:00Z`);
  const s = Date.parse(`${soldDate}T00:00:00Z`);
  if (!Number.isFinite(p) || !Number.isFinite(s)) return null;
  return Math.max(0, Math.round((s - p) / 86400000));
}

function estimatePlatformFee(platform, sellPricePLN) {
  const norm = normalizePlatform(platform);
  const sell = Number(sellPricePLN || 0);
  if (!norm || !PLATFORM_FEES[norm] || sell <= 0) return 0;
  const rule = PLATFORM_FEES[norm];
  let variable = sell * rule.commissionPct;
  if (rule.capPLN !== null && variable > rule.capPLN) {
    variable = rule.capPLN;
  }
  return round2(variable + rule.fixedFeePLN);
}

function recomputeFlipMetrics(entry) {
  const buyPricePLN = round2(Math.max(0, Number(entry.buyPricePLN || 0)));
  const buyShippingPLN = round2(Math.max(0, Number(entry.buyShippingPLN || 0)));
  const totalBuyCostPLN = round2(buyPricePLN + buyShippingPLN);
  const status = VALID_STATUSES.has(entry.status) ? entry.status : 'in_stock';
  const platform = normalizePlatform(entry.platform || '');

  let sellPricePLN = entry.sellPricePLN !== null && entry.sellPricePLN !== undefined && entry.sellPricePLN !== ''
    ? round2(Math.max(0, Number(entry.sellPricePLN)))
    : null;
  let feePLN = entry.feePLN !== null && entry.feePLN !== undefined && entry.feePLN !== ''
    ? round2(Math.max(0, Number(entry.feePLN)))
    : null;
  let sellShippingPLN = entry.sellShippingPLN !== null && entry.sellShippingPLN !== undefined && entry.sellShippingPLN !== ''
    ? round2(Math.max(0, Number(entry.sellShippingPLN)))
    : 0;
  let soldDate = entry.soldDate ? normalizeIsoDate(entry.soldDate) : null;

  let netProfitPLN = null;
  let roiPct = null;
  let holdDays = null;

  if (status === 'sold' && sellPricePLN !== null) {
    if (feePLN === null) {
      feePLN = estimatePlatformFee(platform, sellPricePLN);
    }
    netProfitPLN = round2(sellPricePLN - feePLN - sellShippingPLN - totalBuyCostPLN);
    roiPct = totalBuyCostPLN > 0 ? round1((netProfitPLN / totalBuyCostPLN) * 100) : 0;
    holdDays = calculateHoldDays(entry.purchaseDate, soldDate);
  } else if (status === 'returned') {
    sellPricePLN = buyPricePLN;
    feePLN = 0;
    netProfitPLN = round2(-buyShippingPLN - sellShippingPLN);
    roiPct = totalBuyCostPLN > 0 ? round1((netProfitPLN / totalBuyCostPLN) * 100) : 0;
    holdDays = calculateHoldDays(entry.purchaseDate, soldDate);
  }

  let sku = String(entry.sku || '').trim().toUpperCase();
  let brand = String(entry.brand || '').trim();
  let model = String(entry.model || '').trim();
  if (skuExtractor && (sku || brand || model)) {
    const info = skuExtractor.extractSku({ sku, brand, title: `${brand} ${model} ${sku}`.trim() });
    if (info.sku) sku = info.sku;
    if (!brand && info.brand) brand = info.brand;
    if (!model && info.model) model = info.model;
  }

  return {
    id: String(entry.id || `flip_${Date.now()}_${crypto.randomBytes(3).toString('hex')}`),
    purchaseDate: normalizeIsoDate(entry.purchaseDate),
    sku,
    brand,
    model,
    colorway: String(entry.colorway || '').trim(),
    sizeEU: String(entry.sizeEU || '').trim(),
    sourceStore: String(entry.sourceStore || '').trim(),
    buyPricePLN,
    buyShippingPLN,
    totalBuyCostPLN,
    status,
    platform,
    sellPricePLN,
    feePLN: feePLN === null ? 0 : feePLN,
    sellShippingPLN,
    soldDate,
    netProfitPLN,
    roiPct,
    holdDays,
    notes: String(entry.notes || '').trim(),
    updatedAt: entry.updatedAt || new Date().toISOString(),
  };
}

function computePortfolioStats(entries) {
  const list = (Array.isArray(entries) ? entries : []).map(recomputeFlipMetrics);
  const sold = list.filter(x => x.status === 'sold' && x.netProfitPLN !== null);
  const active = list.filter(x => x.status === 'in_stock' || x.status === 'listed');
  const returned = list.filter(x => x.status === 'returned');

  const totalRevenuePLN = round2(sold.reduce((acc, x) => acc + Number(x.sellPricePLN || 0), 0));
  const totalCostSoldPLN = round2(sold.reduce((acc, x) => acc + x.totalBuyCostPLN, 0));
  const totalFeesPLN = round2(sold.reduce((acc, x) => acc + Number(x.feePLN || 0), 0));
  const totalSellShippingPLN = round2(sold.reduce((acc, x) => acc + Number(x.sellShippingPLN || 0), 0));
  const totalNetProfitPLN = round2(sold.reduce((acc, x) => acc + Number(x.netProfitPLN || 0), 0));
  const returnedLossPLN = round2(returned.reduce((acc, x) => acc + Number(x.netProfitPLN || 0), 0));
  const capitalInvestedActivePLN = round2(active.reduce((acc, x) => acc + x.totalBuyCostPLN, 0));

  const avgProfitPerFlipPLN = sold.length ? round2(totalNetProfitPLN / sold.length) : 0;
  const weightedRoiPct = totalCostSoldPLN > 0 ? round1((totalNetProfitPLN / totalCostSoldPLN) * 100) : 0;
  const avgRoiPct = sold.length ? round1(sold.reduce((a, x) => a + Number(x.roiPct || 0), 0) / sold.length) : 0;

  const holdList = sold.map(x => x.holdDays).filter(d => d !== null && Number.isFinite(d));
  const avgHoldDays = holdList.length ? round1(holdList.reduce((a, b) => a + b, 0) / holdList.length) : 0;
  const profitableCount = sold.filter(x => x.netProfitPLN > 0).length;
  const winRatePct = sold.length ? round1((profitableCount / sold.length) * 100) : 0;

  // Monthly summary grouped by soldDate YYYY-MM
  const monthMap = new Map();
  for (const x of sold) {
    const month = (x.soldDate || x.purchaseDate || 'unknown').slice(0, 7);
    const cur = monthMap.get(month) || {
      month, soldCount: 0, revenuePLN: 0, costPLN: 0, feesPLN: 0, shippingPLN: 0, netProfitPLN: 0, holdSum: 0, holdN: 0,
    };
    cur.soldCount += 1;
    cur.revenuePLN = round2(cur.revenuePLN + Number(x.sellPricePLN || 0));
    cur.costPLN = round2(cur.costPLN + x.totalBuyCostPLN);
    cur.feesPLN = round2(cur.feesPLN + Number(x.feePLN || 0));
    cur.shippingPLN = round2(cur.shippingPLN + Number(x.sellShippingPLN || 0));
    cur.netProfitPLN = round2(cur.netProfitPLN + Number(x.netProfitPLN || 0));
    if (x.holdDays !== null) {
      cur.holdSum += x.holdDays;
      cur.holdN += 1;
    }
    monthMap.set(month, cur);
  }
  const monthlySummary = [...monthMap.values()]
    .map(m => ({
      month: m.month,
      soldCount: m.soldCount,
      revenuePLN: m.revenuePLN,
      costPLN: m.costPLN,
      feesPLN: m.feesPLN,
      shippingPLN: m.shippingPLN,
      netProfitPLN: m.netProfitPLN,
      roiPct: m.costPLN > 0 ? round1((m.netProfitPLN / m.costPLN) * 100) : 0,
      avgHoldDays: m.holdN > 0 ? round1(m.holdSum / m.holdN) : 0,
    }))
    .sort((a, b) => b.month.localeCompare(a.month));

  // Ranking of most profitable models
  const modelMap = new Map();
  for (const x of sold) {
    const label = `${x.brand || 'Inne'} ${x.model || x.sku || 'Nieznany'}`.trim();
    const cur = modelMap.get(label) || {
      modelKey: label, brand: x.brand, model: x.model || x.sku, soldCount: 0, costPLN: 0, totalNetProfitPLN: 0, holdSum: 0, holdN: 0,
    };
    cur.soldCount += 1;
    cur.costPLN = round2(cur.costPLN + x.totalBuyCostPLN);
    cur.totalNetProfitPLN = round2(cur.totalNetProfitPLN + Number(x.netProfitPLN || 0));
    if (x.holdDays !== null) {
      cur.holdSum += x.holdDays;
      cur.holdN += 1;
    }
    modelMap.set(label, cur);
  }
  const topModels = [...modelMap.values()]
    .map(m => ({
      modelKey: m.modelKey,
      brand: m.brand,
      model: m.model,
      soldCount: m.soldCount,
      totalNetProfitPLN: m.totalNetProfitPLN,
      avgProfitPLN: round2(m.totalNetProfitPLN / m.soldCount),
      roiPct: m.costPLN > 0 ? round1((m.totalNetProfitPLN / m.costPLN) * 100) : 0,
      avgHoldDays: m.holdN > 0 ? round1(m.holdSum / m.holdN) : 0,
    }))
    .sort((a, b) => b.totalNetProfitPLN - a.totalNetProfitPLN || b.roiPct - a.roiPct);

  // Ranking of most profitable purchase stores
  const storeMap = new Map();
  for (const x of sold) {
    const store = x.sourceStore || 'Nieznany sklep';
    const cur = storeMap.get(store) || {
      store, soldCount: 0, costPLN: 0, totalNetProfitPLN: 0, holdSum: 0, holdN: 0,
    };
    cur.soldCount += 1;
    cur.costPLN = round2(cur.costPLN + x.totalBuyCostPLN);
    cur.totalNetProfitPLN = round2(cur.totalNetProfitPLN + Number(x.netProfitPLN || 0));
    if (x.holdDays !== null) {
      cur.holdSum += x.holdDays;
      cur.holdN += 1;
    }
    storeMap.set(store, cur);
  }
  const topStores = [...storeMap.values()]
    .map(s => ({
      store: s.store,
      soldCount: s.soldCount,
      totalNetProfitPLN: s.totalNetProfitPLN,
      avgProfitPLN: round2(s.totalNetProfitPLN / s.soldCount),
      roiPct: s.costPLN > 0 ? round1((s.totalNetProfitPLN / s.costPLN) * 100) : 0,
      avgHoldDays: s.holdN > 0 ? round1(s.holdSum / s.holdN) : 0,
    }))
    .sort((a, b) => b.totalNetProfitPLN - a.totalNetProfitPLN || b.roiPct - a.roiPct);

  // Platform breakdown
  const platMap = new Map();
  for (const x of sold) {
    const plat = x.platform || 'Inna';
    const cur = platMap.get(plat) || {
      platform: plat, soldCount: 0, revenuePLN: 0, costPLN: 0, totalFeesPLN: 0, totalNetProfitPLN: 0,
    };
    cur.soldCount += 1;
    cur.revenuePLN = round2(cur.revenuePLN + Number(x.sellPricePLN || 0));
    cur.costPLN = round2(cur.costPLN + x.totalBuyCostPLN);
    cur.totalFeesPLN = round2(cur.totalFeesPLN + Number(x.feePLN || 0));
    cur.totalNetProfitPLN = round2(cur.totalNetProfitPLN + Number(x.netProfitPLN || 0));
    platMap.set(plat, cur);
  }
  const platformBreakdown = [...platMap.values()]
    .map(p => ({
      platform: p.platform,
      soldCount: p.soldCount,
      revenuePLN: p.revenuePLN,
      totalFeesPLN: p.totalFeesPLN,
      totalNetProfitPLN: p.totalNetProfitPLN,
      roiPct: p.costPLN > 0 ? round1((p.totalNetProfitPLN / p.costPLN) * 100) : 0,
    }))
    .sort((a, b) => b.totalNetProfitPLN - a.totalNetProfitPLN);

  return {
    totalPairs: list.length,
    soldCount: sold.length,
    inStockCount: list.filter(x => x.status === 'in_stock').length,
    listedCount: list.filter(x => x.status === 'listed').length,
    returnedCount: returned.length,
    capitalInvestedActivePLN,
    totalRevenuePLN,
    totalCostSoldPLN,
    totalFeesPLN,
    totalSellShippingPLN,
    totalNetProfitPLN,
    netProfitAfterReturnsPLN: round2(totalNetProfitPLN + returnedLossPLN),
    avgProfitPerFlipPLN,
    weightedRoiPct,
    avgRoiPct,
    avgHoldDays,
    winRatePct,
    monthlySummary,
    topModels,
    topStores,
    platformBreakdown,
  };
}

function csvEscape(val) {
  if (val === null || val === undefined) return '';
  if (typeof val === 'number') {
    return Number.isFinite(val) ? String(val) : '';
  }
  let s = String(val);
  if (/^[\t\r\n ]*[=+\-@]|^[\t\r]/.test(s) && !/^-?\d+(?:\.\d+)?$/.test(s.trim())) {
    s = `'${s}`;
  }
  if (/[",\r\n]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

function exportPortfolioCsv(entries) {
  const cols = [
    'id', 'purchaseDate', 'sku', 'brand', 'model', 'sizeEU', 'sourceStore',
    'buyPricePLN', 'buyShippingPLN', 'totalBuyCostPLN', 'status', 'platform',
    'sellPricePLN', 'feePLN', 'sellShippingPLN', 'soldDate', 'netProfitPLN', 'roiPct', 'holdDays', 'notes',
  ];
  const rows = [cols.join(',')];
  for (const raw of entries || []) {
    const item = recomputeFlipMetrics(raw);
    rows.push(cols.map(c => csvEscape(item[c])).join(','));
  }
  return `${rows.join('\n')}\n`;
}

class FlipPortfolio {
  constructor(filePath = DEFAULT_PORTFOLIO_FILE) {
    this.filePath = filePath;
    this.items = [];
    this.load();
  }

  load() {
    try {
      if (this.filePath && fs.existsSync(this.filePath)) {
        const parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf8'));
        const arr = Array.isArray(parsed) ? parsed : (Array.isArray(parsed.items) ? parsed.items : []);
        this.items = arr.map(recomputeFlipMetrics);
      }
    } catch {
      this.items = [];
    }
    return this.items;
  }

  save() {
    if (!this.filePath) return;
    const dir = path.dirname(this.filePath);
    fs.mkdirSync(dir, { recursive: true });
    const tmp = `${this.filePath}.tmp`;
    const payload = {
      version: '1.0.0',
      updatedAt: new Date().toISOString(),
      items: this.items,
      stats: this.stats(),
    };
    fs.writeFileSync(tmp, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
    fs.renameSync(tmp, this.filePath);
  }

  addPurchase(input) {
    const item = recomputeFlipMetrics({
      status: 'in_stock',
      ...input,
      updatedAt: new Date().toISOString(),
    });
    this.items.push(item);
    return item;
  }

  recordSale(id, saleInput) {
    const idx = this.items.findIndex(x => x.id === id);
    if (idx === -1) {
      throw new Error(`Flip entry not found: ${id}`);
    }
    const existing = this.items[idx];
    const platform = normalizePlatform(saleInput.platform || existing.platform || 'Vinted');
    const sellPricePLN = Number(saleInput.sellPricePLN);
    if (!Number.isFinite(sellPricePLN) || sellPricePLN <= 0) {
      throw new Error('sellPricePLN must be a positive number');
    }
    const feePLN = saleInput.feePLN !== undefined && saleInput.feePLN !== null && saleInput.feePLN !== ''
      ? Number(saleInput.feePLN)
      : estimatePlatformFee(platform, sellPricePLN);
    const sellShippingPLN = saleInput.sellShippingPLN !== undefined && saleInput.sellShippingPLN !== null && saleInput.sellShippingPLN !== ''
      ? Number(saleInput.sellShippingPLN)
      : (PLATFORM_FEES[platform] ? PLATFORM_FEES[platform].defaultShippingPLN : 0);

    const updated = recomputeFlipMetrics({
      ...existing,
      status: 'sold',
      platform,
      sellPricePLN,
      feePLN,
      sellShippingPLN,
      soldDate: normalizeIsoDate(saleInput.soldDate),
      notes: saleInput.notes !== undefined ? saleInput.notes : existing.notes,
      updatedAt: new Date().toISOString(),
    });
    this.items[idx] = updated;
    return updated;
  }

  markReturned(id, { returnShippingPLN = 0, soldDate = null, notes = undefined } = {}) {
    const idx = this.items.findIndex(x => x.id === id);
    if (idx === -1) {
      throw new Error(`Flip entry not found: ${id}`);
    }
    const existing = this.items[idx];
    const updated = recomputeFlipMetrics({
      ...existing,
      status: 'returned',
      sellShippingPLN: Number(returnShippingPLN || 0),
      soldDate: normalizeIsoDate(soldDate),
      notes: notes !== undefined ? notes : existing.notes,
      updatedAt: new Date().toISOString(),
    });
    this.items[idx] = updated;
    return updated;
  }

  remove(id) {
    const before = this.items.length;
    this.items = this.items.filter(x => x.id !== id);
    return this.items.length < before;
  }

  stats() {
    return computePortfolioStats(this.items);
  }

  /**
   * Export realized sales as high-confidence `sold_real` observations compatible with scanner/sku_cache.py.
   */
  toSoldObservations() {
    return this.items
      .filter(x => x.status === 'sold' && x.sku && x.brand && Number(x.sellPricePLN) > 0)
      .map(x => ({
        brand: x.brand,
        sku: x.sku,
        price: x.sellPricePLN,
        source: 'sold_real',
        kind: 'resale_pl',
        store: x.platform || 'sold_real',
        ts: Math.floor(Date.parse(`${x.soldDate || x.purchaseDate}T12:00:00Z`) / 1000),
      }));
  }

  exportCsv() {
    return exportPortfolioCsv(this.items);
  }
}

function parseCliArgs(argv) {
  const opts = {};
  const positional = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const k = a.slice(2);
      const next = argv[i + 1];
      if (next !== undefined && !next.startsWith('--')) {
        opts[k] = next;
        i++;
      } else {
        opts[k] = true;
      }
    } else {
      positional.push(a);
    }
  }
  return { cmd: positional[0] || 'stats', opts };
}

module.exports = {
  DEFAULT_PORTFOLIO_FILE,
  PLATFORM_FEES,
  VALID_STATUSES,
  normalizePlatform,
  normalizeIsoDate,
  calculateHoldDays,
  estimatePlatformFee,
  recomputeFlipMetrics,
  computePortfolioStats,
  exportPortfolioCsv,
  FlipPortfolio,
};

if (require.main === module) {
  const { cmd, opts } = parseCliArgs(process.argv.slice(2));
  const file = opts.file || process.env.FLIP_PORTFOLIO_FILE || DEFAULT_PORTFOLIO_FILE;
  const portfolio = new FlipPortfolio(file);

  if (cmd === 'add') {
    const added = portfolio.addPurchase({
      purchaseDate: opts.date,
      sku: opts.sku || '',
      brand: opts.brand || '',
      model: opts.model || '',
      colorway: opts.colorway || '',
      sizeEU: opts.size || '',
      sourceStore: opts.store || '',
      buyPricePLN: Number(opts.buy || 0),
      buyShippingPLN: Number(opts['buy-shipping'] || 0),
      status: opts.status || 'in_stock',
      notes: opts.notes || '',
    });
    portfolio.save();
    process.stdout.write(`${JSON.stringify(added, null, 2)}\n`);
  } else if (cmd === 'sell') {
    const updated = portfolio.recordSale(opts.id, {
      platform: opts.platform || 'Vinted',
      sellPricePLN: Number(opts.sell || 0),
      feePLN: opts.fee !== undefined ? Number(opts.fee) : undefined,
      sellShippingPLN: opts.shipping !== undefined ? Number(opts.shipping) : undefined,
      soldDate: opts.date,
      notes: opts.notes,
    });
    portfolio.save();
    process.stdout.write(`${JSON.stringify(updated, null, 2)}\n`);
  } else if (cmd === 'return') {
    const updated = portfolio.markReturned(opts.id, {
      returnShippingPLN: Number(opts.shipping || 0),
      soldDate: opts.date,
      notes: opts.notes,
    });
    portfolio.save();
    process.stdout.write(`${JSON.stringify(updated, null, 2)}\n`);
  } else if (cmd === 'list') {
    process.stdout.write(`${JSON.stringify(portfolio.items, null, 2)}\n`);
  } else if (cmd === 'export-csv') {
    const csv = portfolio.exportCsv();
    if (opts.out) {
      fs.writeFileSync(opts.out, csv, 'utf8');
      process.stdout.write(`Exported ${portfolio.items.length} flips to ${opts.out}\n`);
    } else {
      process.stdout.write(csv);
    }
  } else if (cmd === 'stats') {
    process.stdout.write(`${JSON.stringify(portfolio.stats(), null, 2)}\n`);
  } else {
    console.error('Usage: node scripts/flip_tracker.js <add|sell|return|list|stats|export-csv> [options]');
    process.exit(2);
  }
}

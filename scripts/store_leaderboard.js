#!/usr/bin/env node
/**
 * Perelki Wave 4 — Leaderboard Sklepów i Marek (Win-Rate & ROI Analytics)
 * (`scripts/store_leaderboard.js`).
 *
 * Łączy dane z dwóch źródeł:
 *   1. Historia skanów / feed okazji (`deals` / `arbitrage` / `offers`) — mierzy:
 *      - Scan Win-Rate % (odsetek prawdziwych perełek z min. zyskiem i ROI bez ryzyk/fejków/bricków),
 *      - średni i medianowy ROI %, średni zysk netto PLN, udział rozmiarów HOT,
 *      - odsetek pułapek / odrzuconych ofert (Trap Rate %).
 *   2. Zrealizowane flipy z portfolio (`flip_tracker.js` / `data/flip_portfolio.json`) — mierzy:
 *      - Realized Win-Rate %, łączny realny zysk netto PLN, ważone ROI %, średni czas obrotu (holdDays).
 *
 * Wylicza złożony indeks skuteczności `efficiencyScore` (0–100) z wygładzaniem próby,
 * generuje rankingi: `storesLeaderboard`, `brandsLeaderboard` oraz `bestCombos` (Sklep × Marka).
 *
 * Zero zewnętrznych zależności npm (Node.js CommonJS + UMD `globalThis.PerelkiLeaderboard` + CLI).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiLeaderboard = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const DEFAULT_CONFIG = {
    minWinProfitPln: 80,
    minWinRoiPct: 25,
    smoothingPrior: 2, // Wygładzanie próby, by 1 przypadkowy strzał nie wyprzedzał 15 stabilnych okazji
    topCombosLimit: 10,
  };

  function r2(n) {
    return Math.round((Number(n) + Number.EPSILON) * 100) / 100;
  }

  function r1(n) {
    return Math.round((Number(n) + Number.EPSILON) * 10) / 10;
  }

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '') return fallback;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function median(nums) {
    const arr = nums.filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
    if (!arr.length) return 0;
    const mid = Math.floor(arr.length / 2);
    return arr.length % 2 ? arr[mid] : (arr[mid - 1] + arr[mid]) / 2;
  }

  function canonicalBrand(raw) {
    const s = String(raw || '').trim();
    if (!s) return 'Inne';
    const low = s.toLowerCase();
    if (low.includes('jordan')) return 'Jordan';
    if (low.includes('nike')) return 'Nike';
    if (low.includes('adidas')) return 'adidas';
    if (low.includes('new balance') || low === 'nb') return 'New Balance';
    if (low.includes('asics')) return 'Asics';
    if (low.includes('salomon')) return 'Salomon';
    return s;
  }

  function canonicalStoreKey(rawName, rawId) {
    const name = String(rawName || rawId || '').trim();
    const id = String(rawId || rawName || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    return {
      key: id || 'unknown_store',
      label: name || id || 'Nieznany sklep',
    };
  }

  function isDealRiskyOrTrap(d) {
    if (!d || typeof d !== 'object') return true;
    if (d.isRisky === true || d.is_risky === true || d.is_blocked === true) return true;
    const verdict = String(d.antiFakeVerdict || d.verdict || '').toUpperCase();
    if (verdict === 'LIKELY_FAKE' || verdict === 'HIGH_RISK') return true;
    if (num(d.antiFakeRiskScore ?? d.risk_score, 0) >= 50) return true;
    return false;
  }

  function isDealHotSize(d) {
    const tier = String(d.sizeTier || d.size_tier || '').toUpperCase();
    if (tier === 'HOT') return true;
    if (tier === 'BRICK') return false;
    return Array.isArray(d.hotSizes) && d.hotSizes.length > 0;
  }

  function createBucket(key, label, extra = {}) {
    return {
      key,
      label,
      ...extra,
      scannedCount: 0,
      winDealsCount: 0,
      riskyBlockedCount: 0,
      hotDealsCount: 0,
      winProfits: [],
      winRois: [],
      allRois: [],
      bestDealPln: 0,
      bestDealRoiPct: 0,
      bestDealSku: '',
      bestDealTitle: '',
      realizedSoldCount: 0,
      realizedProfitableCount: 0,
      realizedReturnedCount: 0,
      realizedTotalCostPln: 0,
      realizedTotalProfitPln: 0,
      realizedHoldDays: [],
    };
  }

  function addScanToBucket(b, deal, cfg) {
    b.scannedCount += 1;
    const profit = num(deal.netProfitPLN ?? deal.net_profit_pln ?? deal.profitPLN, 0);
    const roi = num(deal.roiPct ?? deal.roi_pct, 0);
    const risky = isDealRiskyOrTrap(deal);
    const tier = String(deal.sizeTier || deal.size_tier || '').toUpperCase();
    const hot = isDealHotSize(deal);

    if (Number.isFinite(roi)) b.allRois.push(roi);
    if (risky || tier === 'BRICK') {
      if (risky) b.riskyBlockedCount += 1;
    }

    const isWin = !risky && tier !== 'BRICK' && profit >= cfg.minWinProfitPln && roi >= cfg.minWinRoiPct;
    if (isWin) {
      b.winDealsCount += 1;
      b.winProfits.push(profit);
      b.winRois.push(roi);
      if (hot) b.hotDealsCount += 1;
      if (profit > b.bestDealPln) {
        b.bestDealPln = r2(profit);
        b.bestDealRoiPct = r1(roi);
        b.bestDealSku = String(deal.sku || deal.styleCode || '');
        b.bestDealTitle = String(deal.title || `${deal.brand || ''} ${deal.model || ''}`.trim());
      }
    }
  }

  function addFlipToBucket(b, flip) {
    const status = String(flip.status || 'sold').toLowerCase();
    if (status === 'returned') {
      b.realizedReturnedCount += 1;
      return;
    }
    if (status !== 'sold') return;

    const buyCost = flip.totalBuyCostPLN != null
      ? Math.max(0, num(flip.totalBuyCostPLN, 0))
      : Math.max(0, num(flip.buyPricePLN, 0) + num(flip.buyShippingPLN, 0));
    const sellPrice = Math.max(0, num(flip.sellPricePLN, 0));
    const fee = Math.max(0, num(flip.feePLN, 0));
    const ship = Math.max(0, num(flip.sellShippingPLN, 0));
    const profit = flip.netProfitPLN != null && flip.netProfitPLN !== ''
      ? r2(num(flip.netProfitPLN, 0))
      : r2(sellPrice - fee - ship - buyCost);

    b.realizedSoldCount += 1;
    if (profit > 0) b.realizedProfitableCount += 1;
    b.realizedTotalCostPln = r2(b.realizedTotalCostPln + buyCost);
    b.realizedTotalProfitPln = r2(b.realizedTotalProfitPln + profit);

    const hold = flip.holdDays != null ? num(flip.holdDays, null) : null;
    if (hold !== null && hold >= 0) {
      b.realizedHoldDays.push(hold);
    }

    if (profit > b.bestDealPln) {
      b.bestDealPln = profit;
      b.bestDealRoiPct = buyCost > 0 ? r1((profit / buyCost) * 100) : 0;
      b.bestDealSku = String(flip.sku || '');
      b.bestDealTitle = String(`${flip.brand || ''} ${flip.model || ''}`.trim() || flip.sku || '');
    }
  }

  function finalizeBucket(b, cfg) {
    const k = cfg.smoothingPrior;
    const scanWinRatePct = b.scannedCount > 0 ? r1((b.winDealsCount / b.scannedCount) * 100) : 0;
    const smoothedScanWinRate = b.scannedCount > 0 ? (b.winDealsCount / (b.scannedCount + k)) * 100 : 0;
    const trapRatePct = b.scannedCount > 0 ? r1((b.riskyBlockedCount / b.scannedCount) * 100) : 0;
    const hotSizeSharePct = b.winDealsCount > 0 ? r1((b.hotDealsCount / b.winDealsCount) * 100) : 0;

    const avgScanProfitPln = b.winProfits.length
      ? r2(b.winProfits.reduce((a, x) => a + x, 0) / b.winProfits.length)
      : 0;
    const avgScanRoiPct = b.winRois.length
      ? r1(b.winRois.reduce((a, x) => a + x, 0) / b.winRois.length)
      : 0;
    const medianScanRoiPct = r1(median(b.winRois));

    const realizedDenom = b.realizedSoldCount + b.realizedReturnedCount;
    const realizedWinRatePct = realizedDenom > 0 ? r1((b.realizedProfitableCount / realizedDenom) * 100) : 0;
    const realizedWeightedRoiPct = b.realizedTotalCostPln > 0
      ? r1((b.realizedTotalProfitPln / b.realizedTotalCostPln) * 100)
      : 0;
    const realizedAvgProfitPln = b.realizedSoldCount > 0
      ? r2(b.realizedTotalProfitPln / b.realizedSoldCount)
      : 0;
    const avgHoldDays = b.realizedHoldDays.length
      ? r1(b.realizedHoldDays.reduce((a, x) => a + x, 0) / b.realizedHoldDays.length)
      : null;

    // Złożony indeks skuteczności 0–100 (łączy jakość skanów, realne flipy, ROI, wolumen i karę za pułapki)
    const hasScan = b.scannedCount > 0;
    const hasRealized = b.realizedSoldCount > 0;

    let scanScore = 0;
    if (hasScan) {
      const winPart = clamp(smoothedScanWinRate * 0.45, 0, 38);
      const roiPart = clamp(avgScanRoiPct * 0.55, 0, 28);
      const profitPart = clamp(avgScanProfitPln / 10, 0, 20);
      const hotPart = clamp(hotSizeSharePct * 0.14, 0, 14);
      const trapPenalty = clamp(trapRatePct * 0.45, 0, 30);
      scanScore = clamp(winPart + roiPart + profitPart + hotPart - trapPenalty, 0, 100);
    }

    let realizedScore = 0;
    if (hasRealized) {
      const smoothedRealWin = (b.realizedProfitableCount / (realizedDenom + 1)) * 100;
      const winPart = clamp(smoothedRealWin * 0.40, 0, 36);
      const roiPart = clamp(realizedWeightedRoiPct * 0.55, 0, 32);
      const profitPart = clamp(realizedAvgProfitPln / 10, 0, 22);
      const speedBonus = avgHoldDays !== null ? clamp((20 - avgHoldDays) * 0.5, 0, 10) : 5;
      realizedScore = clamp(winPart + roiPart + profitPart + speedBonus, 0, 100);
    }

    let efficiencyScore = 0;
    if (hasScan && hasRealized) {
      efficiencyScore = Math.round(scanScore * 0.45 + realizedScore * 0.55);
    } else if (hasRealized) {
      efficiencyScore = Math.round(realizedScore);
    } else {
      efficiencyScore = Math.round(scanScore);
    }

    let grade = 'C';
    if (efficiencyScore >= 75) grade = 'S';
    else if (efficiencyScore >= 58) grade = 'A';
    else if (efficiencyScore >= 40) grade = 'B';

    let badgePl = 'OBSERWUJ';
    if (trapRatePct >= 40 && b.scannedCount >= 3) badgePl = '⚠️ DUŻO PUŁAPEK';
    else if (grade === 'S') badgePl = '🏆 TOP PEREŁKI';
    else if (grade === 'A') badgePl = '💎 WYSOKIE ROI';
    else if (grade === 'B') badgePl = '✅ SOLIDNE';

    return {
      key: b.key,
      label: b.label,
      ...(b.storeLabel ? { storeLabel: b.storeLabel, brandLabel: b.brandLabel } : {}),
      efficiencyScore,
      grade,
      badgePl,
      scannedCount: b.scannedCount,
      winDealsCount: b.winDealsCount,
      scanWinRatePct,
      riskyBlockedCount: b.riskyBlockedCount,
      trapRatePct,
      hotSizeSharePct,
      avgScanProfitPln,
      avgScanRoiPct,
      medianScanRoiPct,
      realizedSoldCount: b.realizedSoldCount,
      realizedReturnedCount: b.realizedReturnedCount,
      realizedWinRatePct,
      realizedTotalProfitPln: b.realizedTotalProfitPln,
      realizedAvgProfitPln,
      realizedWeightedRoiPct,
      avgHoldDays,
      bestDealPln: b.bestDealPln,
      bestDealRoiPct: b.bestDealRoiPct,
      bestDealSku: b.bestDealSku,
      bestDealTitle: b.bestDealTitle,
    };
  }

  function sortRanked(list) {
    return list.sort((a, b) =>
      (b.efficiencyScore - a.efficiencyScore) ||
      (b.realizedTotalProfitPln - a.realizedTotalProfitPln) ||
      (b.winDealsCount - a.winDealsCount) ||
      (b.avgScanRoiPct - a.avgScanRoiPct)
    );
  }

  /**
   * Buduje kompletny Leaderboard Sklepów, Marek i połączeń Sklep × Marka.
   *
   * @param {object} input - `{ deals: [...], portfolio: [...] }`
   * @param {object} [opts] - konfiguracja progów perełki (minWinProfitPln, minWinRoiPct)
   */
  function buildLeaderboard(input = {}, opts = {}) {
    const cfg = { ...DEFAULT_CONFIG, ...opts };
    const deals = Array.isArray(input.deals)
      ? input.deals
      : (Array.isArray(input.arbitrage) ? input.arbitrage : []);
    const portfolio = Array.isArray(input.portfolio)
      ? input.portfolio
      : (input.portfolio && Array.isArray(input.portfolio.items) ? input.portfolio.items : []);

    const storeBuckets = new Map();
    const brandBuckets = new Map();
    const comboBuckets = new Map();

    const getBucket = (map, key, label, extra) => {
      if (!map.has(key)) map.set(key, createBucket(key, label, extra));
      return map.get(key);
    };

    for (const d of deals) {
      if (!d || typeof d !== 'object') continue;
      const st = canonicalStoreKey(d.sourceName || d.source_name || d.storeName, d.source || d.store_id || d.sourceStore);
      const brand = canonicalBrand(d.brand);
      addScanToBucket(getBucket(storeBuckets, st.key, st.label), d, cfg);
      addScanToBucket(getBucket(brandBuckets, brand.toLowerCase(), brand), d, cfg);
      addScanToBucket(
        getBucket(comboBuckets, `${st.key}::${brand.toLowerCase()}`, `${st.label} × ${brand}`, { storeLabel: st.label, brandLabel: brand }),
        d,
        cfg
      );
    }

    for (const f of portfolio) {
      if (!f || typeof f !== 'object') continue;
      const st = canonicalStoreKey(f.sourceStore || f.source_store || f.store, f.source || f.sourceStore);
      const brand = canonicalBrand(f.brand);
      addFlipToBucket(getBucket(storeBuckets, st.key, st.label), f);
      addFlipToBucket(getBucket(brandBuckets, brand.toLowerCase(), brand), f);
      addFlipToBucket(
        getBucket(comboBuckets, `${st.key}::${brand.toLowerCase()}`, `${st.label} × ${brand}`, { storeLabel: st.label, brandLabel: brand }),
        f
      );
    }

    const storesLeaderboard = sortRanked([...storeBuckets.values()].map((b) => finalizeBucket(b, cfg)));
    const brandsLeaderboard = sortRanked([...brandBuckets.values()].map((b) => finalizeBucket(b, cfg)));
    const bestCombos = sortRanked(
      [...comboBuckets.values()]
        .map((b) => finalizeBucket(b, cfg))
        .filter((x) => x.winDealsCount > 0 || x.realizedSoldCount > 0)
    ).slice(0, cfg.topCombosLimit);

    return {
      generatedAt: new Date().toISOString(),
      config: {
        minWinProfitPln: cfg.minWinProfitPln,
        minWinRoiPct: cfg.minWinRoiPct,
      },
      totals: {
        dealsAnalyzed: deals.length,
        portfolioItemsAnalyzed: portfolio.length,
        storesRanked: storesLeaderboard.length,
        brandsRanked: brandsLeaderboard.length,
        topStore: storesLeaderboard[0] ? storesLeaderboard[0].label : null,
        topBrand: brandsLeaderboard[0] ? brandsLeaderboard[0].label : null,
      },
      storesLeaderboard,
      brandsLeaderboard,
      bestCombos,
    };
  }

  return {
    DEFAULT_CONFIG,
    canonicalBrand,
    buildLeaderboard,
  };
});

// Tryb CLI (Node.js):
// node scripts/store_leaderboard.js --deals data/multistore_deals.json --portfolio data/flip_portfolio.json
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const fs = require('node:fs');
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const dealsPath = get('--deals');
  const portfolioPath = get('--portfolio');
  if (!dealsPath && !portfolioPath) {
    console.log('Użycie: node scripts/store_leaderboard.js [--deals data/multistore_deals.json] [--portfolio data/flip_portfolio.json]');
    process.exit(0);
  }
  let deals = [];
  let portfolio = [];
  if (dealsPath && fs.existsSync(dealsPath)) {
    const raw = JSON.parse(fs.readFileSync(dealsPath, 'utf8'));
    deals = Array.isArray(raw) ? raw : (raw.arbitrage || raw.deals || raw.offers || []);
  }
  if (portfolioPath && fs.existsSync(portfolioPath)) {
    const raw = JSON.parse(fs.readFileSync(portfolioPath, 'utf8'));
    portfolio = Array.isArray(raw) ? raw : (raw.items || []);
  }
  console.log(JSON.stringify(api.buildLeaderboard({ deals, portfolio }), null, 2));
}

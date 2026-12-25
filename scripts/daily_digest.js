#!/usr/bin/env node
'use strict';

/**
 * Perelki Resell Master — Daily Resell Market Digest (`scripts/daily_digest.js`).
 *
 * Generates a concise daily market report in Markdown, Telegram HTML, Discord Embeds, or JSON:
 *   1. Top 10 najbardziej zyskownych perełek z ostatnich 24h (net profit, ROI%, Anti-Fake Score, Optimal Platform, HOT sizes)
 *   2. Największe spadki cen per SKU (porównanie z poprzednim skanem lub rynkową medianą / ceną katalogową)
 *   3. Raport zdrowia wszystkich 23 sklepów (zielony/żółty/czerwony, top sklepy dające perełki, sklepy wymagające naprawy)
 *   4. Statystyki z Flip Portfolio Trackera (realny zysk netto, ROI%, czas obrotu, zamrożony kapitał, top modele i sklepy)
 *
 * Security:
 *   - ZERO hardcoded tokens or webhooks. Reads secrets strictly from `.env` / process.env when `--send` is used.
 *   - Zero external npm dependencies (pure Node.js 22).
 */

const fs = require('node:fs');
const path = require('node:path');

const flipTracker = require('./flip_tracker.js');
const sniper = require('./sniper_alerts.js');

const ERROR_HINTS_PL = {
  http_403: 'Blokada anty-bot / Cloudflare 403 — zwiększ rateLimitMs lub sprawdź endpoint JSON/API',
  http_429: 'Przekroczony limit zapytań 429 — zwiększ rateLimitMs w config/stores.json',
  timeout: 'Timeout połączenia — sprawdź dostępność domeny lub zwiększ SCRAPER_TIMEOUT_SEC',
  zero_offers: 'HTTP 200 ale 0 ofert — sprawdź czy selektory HTML/JSON nie zmieniły się lub wyprzedaż nie wygasła',
  parse_error: 'Błąd parsowania odpowiedzi — zaktualizuj adapter sklepu',
  http_5xx: 'Błąd serwera sklepu (5xx) — tymczasowa awaria po stronie sklepu',
  network_error: 'Błąd sieci/DNS — zweryfikuj domenę i łączność',
  circuit_open: 'Sklep w tymczasowym cooldownie Circuit Breaker (0 ms skip — nie blokuje pozostałych 32 sklepów, automatyczny probe po wygaśnięciu)',
};

function round2(n) {
  return Math.round((Number(n || 0) + Number.EPSILON) * 100) / 100;
}

function round1(n) {
  return Math.round((Number(n || 0) + Number.EPSILON) * 10) / 10;
}

function escapeHtml(raw) {
  return String(raw ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function readJsonSafe(filePath, fallback = null) {
  if (!filePath || !fs.existsSync(filePath)) return fallback;
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return fallback;
  }
}

function isWithinHours(isoTs, nowMs, windowHours) {
  if (!isoTs || !windowHours || windowHours <= 0) return true;
  const t = Date.parse(String(isoTs));
  if (!Number.isFinite(t)) return true;
  return (nowMs - t) <= windowHours * 3600 * 1000 && (t - nowMs) <= 3600 * 1000;
}

function normalizeDealProfit(d) {
  if (d.bestNetProfitPLN !== undefined && d.bestNetProfitPLN !== null) {
    return {
      profit: Number(d.bestNetProfitPLN),
      roi: Number(d.bestRoiPct ?? d.roiPct ?? 0),
      platform: d.bestPlatformLabel || d.bestPlatform || 'Vinted PL',
    };
  }
  return {
    profit: Number(d.netProfitPLN ?? d.net_profit_pln ?? 0),
    roi: Number(d.roiPct ?? d.roi_pct ?? 0),
    platform: d.bestPlatformLabel || d.resell_platform || 'Vinted PL',
  };
}

/**
 * Build structured Daily Resell Market Digest object.
 */
function buildDigestData(
  {
    dealsSnapshot = {},
    previousSnapshot = null,
    healthData = null,
    portfolioData = null,
    priceDiffData = null,
  } = {},
  {
    nowMs = Date.now(),
    windowHours = 24,
    topLimit = 10,
    dropLimit = 10,
  } = {},
) {
  const arbitrage = Array.isArray(dealsSnapshot)
    ? dealsSnapshot
    : (Array.isArray(dealsSnapshot.arbitrage) ? dealsSnapshot.arbitrage : []);
  const offers = Array.isArray(dealsSnapshot.offers) ? dealsSnapshot.offers : [];
  const health = healthData || dealsSnapshot.health || { stores: [], green: 0, yellow: 0, red: 0, totalStores: 0, totalOffers: 0 };
  const rawPriceDiff = priceDiffData || (!Array.isArray(dealsSnapshot) && dealsSnapshot.priceDiff) || null;

  // Build set of blocked Anti-Fake keys so fakes never leak into Digest or Diff alerts
  const blockedKeys = new Set();
  for (const d of arbitrage) {
    if (d && (d.antiFakeBlocked || Number(d.antiFakeRiskScore ?? 0) >= 50)) {
      const k = `${String(d.source || '').toLowerCase()}|${String(d.sku || d.styleCode || '').toUpperCase().replace(/[^A-Z0-9]/g, '')}`;
      blockedKeys.add(k);
    }
  }
  const isDiffEventClean = ev => {
    if (!ev) return false;
    if (ev.antiFakeBlocked || Number(ev.antiFakeRiskScore ?? 0) >= 50 || ev.isRisky) return false;
    const k = `${String(ev.source || '').toLowerCase()}|${String(ev.sku || '').toUpperCase().replace(/[^A-Z0-9]/g, '')}`;
    return !blockedKeys.has(k);
  };

  // 1. Top 10 Most Profitable Deals from the last 24h (excluding blocked fakes, risky traps & BRICK-only sizes)
  const cleanAll = arbitrage.filter(
    d => d
      && !d.isRisky
      && !d.antiFakeBlocked
      && Number(d.antiFakeRiskScore ?? 0) < 50
      && String(d.sizeTier || '').toUpperCase() !== 'BRICK'
  );
  const recent = cleanAll.filter(d => isWithinHours(d.fetchedAt, nowMs, windowHours));
  const pool = recent.length > 0 ? recent : cleanAll;

  const top10Deals = pool
    .map(d => {
      const pf = normalizeDealProfit(d);
      return {
        sku: d.sku || d.styleCode || '',
        brand: d.brand || '',
        model: d.model || '',
        title: d.title || `${d.brand || ''} ${d.model || ''}`.trim(),
        source: d.source || '',
        sourceName: d.sourceName || d.source || '',
        url: d.url || '',
        totalCostPLN: round2(d.totalCostPLN ?? d.buyPricePLN ?? d.pricePLN ?? 0),
        marketMedianPLN: round2(d.marketMedianPLN ?? d.resaleReferencePLN ?? 0),
        netProfitPLN: round2(pf.profit),
        roiPct: round1(pf.roi),
        bestPlatformLabel: pf.platform,
        resellScore: Number(d.resellScore ?? 0),
        sizeTier: d.sizeTier || 'UNKNOWN',
        hotSizes: Array.isArray(d.hotSizes) ? d.hotSizes : [],
        antiFakeVerdict: d.antiFakeVerdict || 'SAFE',
        antiFakeScore: d.antiFakeScore !== undefined ? Number(d.antiFakeScore) : 100,
        diffEventType: d.diffEventType || '',
        sniperTag: d.sniperTag || '',
        priceDrop24hPct: Number(d.priceDrop24hPct || 0),
        restockedHotSizes: Array.isArray(d.restockedHotSizes) ? d.restockedHotSizes : [],
        grade: d.grade || 'A',
        fetchedAt: d.fetchedAt || '',
        lookupLinks: d.lookupLinks || sniper.buildLookupLinks(d.sku || '', d.brand || '', d.title || ''),
      };
    })
    .sort((a, b) => (b.netProfitPLN - a.netProfitPLN) || (b.resellScore - a.resellScore) || (b.roiPct - a.roiPct))
    .slice(0, topLimit);

  // 1b. Price-Drop (>=25% / PRICE_ERROR) & HOT Size Restock events from price_diff_tracker.js
  const rawEvents = (rawPriceDiff && Array.isArray(rawPriceDiff.events)) ? rawPriceDiff.events.filter(isDiffEventClean) : [];
  const priceErrorAlerts = rawEvents
    .filter(e => e.eventType === 'PRICE_ERROR' || e.eventType === 'SHARP_DROP_24H')
    .map(e => ({
      eventType: e.eventType,
      priority: e.priority || 'P1_HIGH',
      sniperTag: e.sniperTag || (e.eventType === 'PRICE_ERROR' ? '🚨 PRICE_ERROR' : '⚡ SHARP_DROP_24H'),
      sku: e.sku || '',
      brand: e.brand || '',
      model: e.model || '',
      title: e.title || `${e.brand || ''} ${e.model || ''}`.trim(),
      sourceName: e.sourceName || e.source || '',
      url: e.url || '',
      currentPricePLN: round2(e.totalCostPLN ?? e.currentPricePLN ?? 0),
      previousPeak24hPLN: round2(e.previousPricePLN ?? e.previousPeak24hPLN ?? 0),
      dropPLN: round2(e.dropPln24h ?? 0),
      dropPct: round1(e.dropPct24h ?? 0),
      hotSizes: Array.isArray(e.hotSizes) ? e.hotSizes : [],
      estimatedNetProfitPLN: e.estimatedNetProfitPLN != null ? round2(e.estimatedNetProfitPLN) : null,
      summaryPl: e.summaryPl || '',
    }));

  const hotSizeRestocks = rawEvents
    .filter(e => e.eventType === 'HOT_SIZE_RESTOCK')
    .map(e => ({
      eventType: 'HOT_SIZE_RESTOCK',
      priority: e.priority || 'P1_HIGH',
      sniperTag: e.sniperTag || '🔥 HOT_SIZE_RESTOCK',
      sku: e.sku || '',
      brand: e.brand || '',
      model: e.model || '',
      title: e.title || `${e.brand || ''} ${e.model || ''}`.trim(),
      sourceName: e.sourceName || e.source || '',
      url: e.url || '',
      totalCostPLN: round2(e.totalCostPLN ?? e.currentPricePLN ?? 0),
      restockedHotSizes: Array.isArray(e.restockedHotSizes) ? e.restockedHotSizes : [],
      wasCompletelySoldOut: Boolean(e.wasCompletelySoldOut),
      belowTargetBuy: Boolean(e.belowTargetBuy),
      estimatedNetProfitPLN: e.estimatedNetProfitPLN != null ? round2(e.estimatedNetProfitPLN) : null,
      summaryPl: e.summaryPl || '',
    }));

  const priceDiffSummary = {
    priceErrors: rawEvents.filter(e => e.eventType === 'PRICE_ERROR').length,
    sharpDrops24h: rawEvents.filter(e => e.eventType === 'SHARP_DROP_24H').length,
    hotSizeRestocks: hotSizeRestocks.length,
    newDropDeals: rawEvents.filter(e => e.eventType === 'NEW_DROP_DEAL').length,
    totalEvents: rawEvents.length,
  };

  // 2. Biggest Price Drops per SKU (price_diff 24h errors/drops > previous snapshot > market median / RRP)
  const prevMinBySku = new Map();
  if (previousSnapshot) {
    const prevAll = [
      ...(Array.isArray(previousSnapshot.arbitrage) ? previousSnapshot.arbitrage : []),
      ...(Array.isArray(previousSnapshot.offers) ? previousSnapshot.offers : []),
    ];
    for (const p of prevAll) {
      const sku = String(p.sku || p.styleCode || '').trim().toUpperCase();
      const cost = Number(p.totalCostPLN ?? p.pricePLN ?? 0);
      if (!sku || cost <= 0) continue;
      const cur = prevMinBySku.get(sku);
      if (cur === undefined || cost < cur) prevMinBySku.set(sku, cost);
    }
  }

  const dropPriority = src => {
    if (src === 'price_error_24h') return 0;
    if (src === 'sharp_drop_24h') return 1;
    if (src === 'vs_prev_24h') return 2;
    return 3;
  };

  const dropBySku = new Map();
  // Seed from canonical 24h Price-Drop tracker first
  for (const pe of priceErrorAlerts) {
    const sku = String(pe.sku || '').trim().toUpperCase();
    if (!sku || pe.dropPct < 10) continue;
    const dropSource = pe.eventType === 'PRICE_ERROR' ? 'price_error_24h' : 'sharp_drop_24h';
    const prevBest = dropBySku.get(sku);
    const isBetter = !prevBest
      || dropPriority(dropSource) < dropPriority(prevBest.dropSource)
      || (dropSource === prevBest.dropSource && pe.dropPct > prevBest.dropPct);
    if (isBetter) {
      dropBySku.set(sku, {
        sku,
        brand: pe.brand,
        model: pe.model,
        title: pe.title,
        sourceName: pe.sourceName,
        url: pe.url,
        currentPricePLN: pe.currentPricePLN,
        referencePricePLN: pe.previousPeak24hPLN,
        dropPLN: pe.dropPLN,
        dropPct: pe.dropPct,
        dropSource,
      });
    }
  }

  const candidatesForDrops = [...cleanAll, ...offers.filter(o => o && o.sku)];
  for (const item of candidatesForDrops) {
    const sku = String(item.sku || item.styleCode || '').trim().toUpperCase();
    const curCost = Number(item.totalCostPLN ?? item.pricePLN ?? 0);
    if (!sku || curCost <= 0) continue;

    let refPrice = 0;
    let dropSource = 'vs_retail';
    if (prevMinBySku.has(sku) && prevMinBySku.get(sku) > curCost) {
      refPrice = prevMinBySku.get(sku);
      dropSource = 'vs_prev_24h';
    } else {
      const mMed = Number(item.marketMedianPLN || 0);
      const orig = Number(item.originalPricePLN || 0);
      refPrice = Math.max(mMed, orig);
      dropSource = mMed >= orig && mMed > 0 ? 'vs_market_median' : 'vs_rrp';
    }
    if (refPrice <= curCost) continue;
    const dropPLN = round2(refPrice - curCost);
    const dropPct = round1(((refPrice - curCost) / refPrice) * 100);
    if (dropPct < 10) continue;

    const prevBest = dropBySku.get(sku);
    const isBetter = !prevBest
      || dropPriority(dropSource) < dropPriority(prevBest.dropSource)
      || (dropSource === prevBest.dropSource && (dropPct > prevBest.dropPct || (dropPct === prevBest.dropPct && dropPLN > prevBest.dropPLN)));
    if (isBetter) {
      dropBySku.set(sku, {
        sku,
        brand: item.brand || '',
        model: item.model || '',
        title: item.title || `${item.brand || ''} ${item.model || ''}`.trim(),
        sourceName: item.sourceName || item.source || '',
        url: item.url || '',
        currentPricePLN: round2(curCost),
        referencePricePLN: round2(refPrice),
        dropPLN,
        dropPct,
        dropSource,
      });
    }
  }
  const biggestPriceDrops = [...dropBySku.values()]
    .sort((a, b) => (dropPriority(a.dropSource) - dropPriority(b.dropSource)) || (b.dropPct - a.dropPct) || (b.dropPLN - a.dropPLN))
    .slice(0, dropLimit);

  // 3. Health Report for all 33 stores (best gem producers + stores needing repair)
  const storesList = Array.isArray(health.stores) ? health.stores : [];
  const gemsByStore = new Map();
  for (const d of cleanAll) {
    const id = d.source || 'unknown';
    const cur = gemsByStore.get(id) || {
      storeId: id,
      storeName: d.sourceName || id,
      layer: d.layer || 'pl_retail',
      gemsCount: 0,
      totalPotentialProfitPLN: 0,
    };
    cur.gemsCount += 1;
    cur.totalPotentialProfitPLN = round2(cur.totalPotentialProfitPLN + normalizeDealProfit(d).profit);
    gemsByStore.set(id, cur);
  }
  const healthById = new Map(storesList.map(s => [s.storeId, s]));
  const topDealStores = [...gemsByStore.values()]
    .map(s => ({
      ...s,
      offersCount: Number((healthById.get(s.storeId) || {}).offersCount || 0),
      status: (healthById.get(s.storeId) || {}).status || 'green',
    }))
    .sort((a, b) => (b.gemsCount - a.gemsCount) || (b.totalPotentialProfitPLN - a.totalPotentialProfitPLN))
    .slice(0, 8);

  const needsRepair = storesList
    .filter(s => s.status === 'red' || s.status === 'yellow' || s.circuitState === 'open')
    .map(s => ({
      storeId: s.storeId,
      storeName: s.storeName || s.storeId,
      layer: s.layer || '',
      status: s.status,
      circuitState: s.circuitState || 'closed',
      cooldownRemainingMin: Number(s.cooldownRemainingMin || 0),
      httpStatus: Number(s.httpStatus || 0),
      errorType: s.errorType || 'unknown',
      offersCount: Number(s.offersCount || 0),
      consecutiveFailures: Number(s.consecutiveFailures || 0),
      actionHintPl: ERROR_HINTS_PL[s.errorType] || s.errorMessage || 'Zweryfikuj logi adaptera sklepu',
    }))
    .sort((a, b) => (a.status === 'red' ? 0 : 1) - (b.status === 'red' ? 0 : 1) || b.consecutiveFailures - a.consecutiveFailures);

  const storeHealthReport = {
    totalStores: Number(health.totalStores || storesList.length),
    green: Number(health.green || storesList.filter(s => s.status === 'green').length),
    yellow: Number(health.yellow || storesList.filter(s => s.status === 'yellow').length),
    red: Number(health.red || storesList.filter(s => s.status === 'red').length),
    circuitOpen: Number(health.circuitOpen || storesList.filter(s => s.circuitState === 'open' || s.skippedByCircuit).length),
    totalOffers: Number(health.totalOffers || offers.length),
    topDealStores,
    needsRepair,
  };

  // 4. Flip Portfolio Tracker stats
  const pfItems = Array.isArray(portfolioData)
    ? portfolioData
    : (portfolioData && Array.isArray(portfolioData.items) ? portfolioData.items : []);
  const portfolioSummary = flipTracker.computePortfolioStats(pfItems);

  const dateStr = new Date(nowMs).toISOString().slice(0, 10);
  return {
    date: dateStr,
    generatedAt: new Date(nowMs).toISOString(),
    windowHours,
    totalScannedDeals: arbitrage.length,
    antiFakeBlockedCount: arbitrage.filter(d => d && (d.antiFakeBlocked || Number(d.antiFakeRiskScore ?? 0) >= 50)).length,
    top10Deals,
    priceDiffSummary,
    priceErrorAlerts,
    hotSizeRestocks,
    biggestPriceDrops,
    storeHealthReport,
    portfolioSummary,
  };
}

function mdCell(raw) {
  return String(raw ?? '').replace(/\|/g, '/').replace(/[\r\n]+/g, ' ').trim();
}

function formatDigestMarkdown(digest) {
  const h = digest.storeHealthReport;
  const pf = digest.portfolioSummary;
  const pds = digest.priceDiffSummary || { priceErrors: 0, sharpDrops24h: 0, hotSizeRestocks: 0, newDropDeals: 0 };
  const lines = [
    `# 📊 Perełki Daily Resell Market Digest — ${digest.date}`,
    '',
    `> Zakres: ostatnie **${digest.windowHours}h** | Przeanalizowane okazje arbitrażowe: **${digest.totalScannedDeals}** | Zablokowane fake'i: **${digest.antiFakeBlockedCount}** | Price-Drop/Restock: 🚨 **${pds.priceErrors}** błędów / ⚡ **${pds.sharpDrops24h}** spadków ≥25% / 🔥 **${pds.hotSizeRestocks}** restocków HOT | Zdrowie sklepów: 🟢 **${h.green}** / 🟡 **${h.yellow}** / 🔴 **${h.red}**${h.circuitOpen ? ` / ⏸ **${h.circuitOpen}** cooldown` : ''} (łącznie **${h.totalStores}** sklepów, **${h.totalOffers}** ofert)`,
    '',
    '## 🏆 Top 10 Najbardziej Zyskownych Perełek (24h)',
    '',
  ];

  if (digest.top10Deals.length) {
    lines.push('| # | SKU | Model | Sklep zakupu | Koszt | Optymalna platforma | Zysk netto | ROI | Score | Anti-Fake | Rozmiary HOT |');
    lines.push('|---:|---|---|---|---:|---|---:|---:|---:|---|---|');
    digest.top10Deals.forEach((d, idx) => {
      const sizes = d.hotSizes.length ? d.hotSizes.slice(0, 4).join(', ') : d.sizeTier;
      const diffBadge = d.sniperTag ? ` (${d.sniperTag})` : '';
      lines.push(
        `| ${idx + 1} | \`${mdCell(d.sku || '-')}\` | ${mdCell(`${d.brand} ${d.model || d.title}${diffBadge}`)} | ${mdCell(d.sourceName)} | ${Math.round(d.totalCostPLN)} zł | **${mdCell(d.bestPlatformLabel)}** | **+${Math.round(d.netProfitPLN)} zł** | +${Math.round(d.roiPct)}% | ${d.resellScore}/100 | ${mdCell(d.antiFakeVerdict)} (${d.antiFakeScore}%) | ${mdCell(sizes)} |`
      );
    });
  } else {
    lines.push('_Brak czystych perełek spełniających progi w ostatnich 24h._');
  }

  if ((digest.priceErrorAlerts && digest.priceErrorAlerts.length) || (digest.hotSizeRestocks && digest.hotSizeRestocks.length)) {
    lines.push('', '## ⚡ Błędy Cenowe (≥25% / 24h) & Restocki Rozmiarów HOT', '');
    if (digest.priceErrorAlerts && digest.priceErrorAlerts.length) {
      lines.push('### 🚨 Gwałtowne spadki cen / Price Errors (24h):');
      for (const pe of digest.priceErrorAlerts.slice(0, 8)) {
        lines.push(`- ${pe.sniperTag} \`${mdCell(pe.sku || '-')}\` **${mdCell(`${pe.brand} ${pe.model || pe.title}`)}** (${mdCell(pe.sourceName)}): **${Math.round(pe.currentPricePLN)} zł** (z ${Math.round(pe.previousPeak24hPLN)} zł, **-${pe.dropPct}%**)`);
      }
    }
    if (digest.hotSizeRestocks && digest.hotSizeRestocks.length) {
      lines.push('', '### 🔥 Restocki rozmiarów HOT (Top 50 Benchmarks):');
      for (const rs of digest.hotSizeRestocks.slice(0, 8)) {
        lines.push(`- ${rs.sniperTag} \`${mdCell(rs.sku || '-')}\` **${mdCell(`${rs.brand} ${rs.model || rs.title}`)}** (${mdCell(rs.sourceName)}): rozmiary **${mdCell(rs.restockedHotSizes.join(', '))}** za **${Math.round(rs.totalCostPLN)} zł**${rs.belowTargetBuy ? ' (≤ Target Buy!)' : ''}`);
      }
    }
  }

  lines.push('', '## 📉 Największe Spadki Cen per SKU', '');
  if (digest.biggestPriceDrops.length) {
    lines.push('| SKU | Model | Sklep | Obecna cena | Cena ref. | Spadek | Źródło |');
    lines.push('|---|---|---|---:|---:|---:|---|');
    for (const dr of digest.biggestPriceDrops) {
      const srcLabel = dr.dropSource === 'price_error_24h'
        ? '🚨 PRICE_ERROR'
        : (dr.dropSource === 'sharp_drop_24h'
          ? '⚡ 24h ≥25%'
          : (dr.dropSource === 'vs_prev_24h' ? '24h drop' : (dr.dropSource === 'vs_market_median' ? 'vs rynek' : 'vs RRP')));
      lines.push(
        `| \`${mdCell(dr.sku)}\` | ${mdCell(`${dr.brand} ${dr.model || dr.title}`)} | ${mdCell(dr.sourceName)} | **${Math.round(dr.currentPricePLN)} zł** | ${Math.round(dr.referencePricePLN)} zł | **-${Math.round(dr.dropPLN)} zł (-${dr.dropPct}%)** | ${srcLabel} |`
      );
    }
  } else {
    lines.push('_Brak istotnych spadków cen (>10%) w bieżącym oknie._');
  }

  lines.push('', `## 🩺 Raport Zdrowia Sklepów (${h.totalStores} źródeł)`, '');
  lines.push(`- 🟢 **OK:** ${h.green} | 🟡 **Uwaga (0 ofert / partial):** ${h.yellow} | 🔴 **Błąd (403 / timeout):** ${h.red} | ⏸ **Circuit Breaker Cooldown:** ${h.circuitOpen || 0}`);
  if (h.topDealStores.length) {
    lines.push('', '### Najlepsze sklepy (najwięcej perełek):');
    for (const s of h.topDealStores) {
      lines.push(`- **${s.storeName}** — **${s.gemsCount}** perełek (łączny potencjał **+${Math.round(s.totalPotentialProfitPLN)} zł**, ${s.offersCount} ofert)`);
    }
  }
  if (h.needsRepair.length) {
    lines.push('', '### ⚠️ Sklepy wymagające naprawy / uwagi:');
    for (const r of h.needsRepair) {
      const icon = r.circuitState === 'open' ? '⏸' : (r.status === 'red' ? '🔴' : '🟡');
      const cbExtra = r.circuitState === 'open' ? `, cooldown ${r.cooldownRemainingMin} min` : '';
      lines.push(`- ${icon} **${r.storeName}** (\`${r.storeId}\`) — \`${r.errorType}\` (HTTP ${r.httpStatus}, awarie z rzędu: ${r.consecutiveFailures}${cbExtra}) → ${r.actionHintPl}`);
    }
  } else {
    lines.push('', '✅ Wszystkie monitorowane sklepy działają na zielono.');
  }

  lines.push('', '## 💼 Flip Portfolio Tracker — Statystyki', '');
  lines.push(`- **Realny zysk netto:** **${pf.totalNetProfitPLN >= 0 ? '+' : ''}${Math.round(pf.totalNetProfitPLN)} zł** (po zwrotach: ${Math.round(pf.netProfitAfterReturnsPLN)} zł)`);
  lines.push(`- **Sprzedane pary:** ${pf.soldCount} | **Win Rate:** ${pf.winRatePct}% | **Ważone ROI:** ${pf.weightedRoiPct}% | **Średni czas obrotu:** ${pf.avgHoldDays} dni`);
  lines.push(`- **Zamrożony kapitał (In Stock / Listed):** ${Math.round(pf.capitalInvestedActivePLN)} zł (${pf.inStockCount + pf.listedCount} par)`);
  if (pf.topModels.length) {
    lines.push(`- **Top model:** **${pf.topModels[0].modelKey}** (+${Math.round(pf.topModels[0].totalNetProfitPLN)} zł, ${pf.topModels[0].soldCount} szt.)`);
  }
  if (pf.topStores.length) {
    lines.push(`- **Top sklep zakupu:** **${pf.topStores[0].store}** (+${Math.round(pf.topStores[0].totalNetProfitPLN)} zł, ${pf.topStores[0].soldCount} szt.)`);
  }
  if (pf.monthlySummary.length) {
    const m = pf.monthlySummary[0];
    lines.push(`- **Ostatni miesiąc (${m.month}):** +${Math.round(m.netProfitPLN)} zł netto (${m.soldCount} par, ROI ${m.roiPct}%)`);
  }

  return `${lines.join('\n')}\n`;
}

function formatDigestTelegram(digest) {
  const h = digest.storeHealthReport;
  const pf = digest.portfolioSummary;
  const pds = digest.priceDiffSummary || { priceErrors: 0, sharpDrops24h: 0, hotSizeRestocks: 0 };
  const lines = [
    `📊 <b>PEREŁKI DAILY DIGEST — ${escapeHtml(digest.date)}</b>`,
    `Sklepy (${h.totalStores}): 🟢 ${h.green} | 🟡 ${h.yellow} | 🔴 ${h.red} • Fake zablok.: 🛡️ ${digest.antiFakeBlockedCount}`,
    `Diff 24h: 🚨 ${pds.priceErrors} Price-Error | ⚡ ${pds.sharpDrops24h} Drop ≥25% | 🔥 ${pds.hotSizeRestocks} Restock HOT`,
    '',
    '🏆 <b>TOP PEREŁKI (24h):</b>',
  ];
  if (digest.top10Deals.length) {
    digest.top10Deals.slice(0, 10).forEach((d, idx) => {
      lines.push(
        `${idx + 1}. <b>${escapeHtml(d.brand)} ${escapeHtml(d.model || d.title)}</b> [<code>${escapeHtml(d.sku || '-')}</code>]\n`
        + `   💸 ${Math.round(d.totalCostPLN)} zł (${escapeHtml(d.sourceName)}) → 🎯 <b>${escapeHtml(d.bestPlatformLabel)}</b>: <b>+${Math.round(d.netProfitPLN)} zł (+${Math.round(d.roiPct)}%)</b> • 🛡️ ${escapeHtml(d.antiFakeVerdict)} ${d.antiFakeScore}%`
      );
    });
  } else {
    lines.push('Brak nowych perełek w ostatnich 24h.');
  }

  if (digest.hotSizeRestocks && digest.hotSizeRestocks.length) {
    lines.push('', '🔥 <b>RESTOCKI ROZMIARÓW HOT:</b>');
    digest.hotSizeRestocks.slice(0, 5).forEach(rs => {
      lines.push(`• <code>${escapeHtml(rs.sku || '-')}</code> ${escapeHtml(rs.brand)} ${escapeHtml(rs.model)}: <b>${escapeHtml(rs.restockedHotSizes.join(', '))}</b> (${escapeHtml(rs.sourceName)}, ${Math.round(rs.totalCostPLN)} zł)`);
    });
  }

  if (digest.biggestPriceDrops.length) {
    lines.push('', '📉 <b>NAJWIĘKSZE SPADKI SKU:</b>');
    digest.biggestPriceDrops.slice(0, 5).forEach(dr => {
      lines.push(`• <code>${escapeHtml(dr.sku)}</code> ${escapeHtml(dr.brand)} ${escapeHtml(dr.model)}: <b>${Math.round(dr.currentPricePLN)} zł</b> (było ${Math.round(dr.referencePricePLN)} zł, <b>-${dr.dropPct}%</b>)`);
    });
  }

  lines.push('', '🩺 <b>ZDROWIE SKLEPÓW:</b>');
  if (h.topDealStores.length) {
    lines.push(`Top źródła: ${h.topDealStores.slice(0, 3).map(s => `${escapeHtml(s.storeName)} (${s.gemsCount})`).join(', ')}`);
  }
  if (h.needsRepair.length) {
    lines.push(`⚠️ Do naprawy (${h.needsRepair.length}): ${h.needsRepair.slice(0, 5).map(r => `${escapeHtml(r.storeName)} [${escapeHtml(r.errorType)}]`).join(', ')}`);
  } else {
    lines.push('✅ Wszystkie sklepy zdrowe!');
  }

  lines.push(
    '',
    '💼 <b>FLIP PORTFOLIO:</b>',
    `Zysk netto: <b>${pf.totalNetProfitPLN >= 0 ? '+' : ''}${Math.round(pf.totalNetProfitPLN)} zł</b> • ROI: <b>${pf.weightedRoiPct}%</b> • Obrót: <b>${pf.avgHoldDays}d</b> • Magazyn: ${Math.round(pf.capitalInvestedActivePLN)} zł`,
  );

  // Enforce Telegram's 4096-char safe cap
  const full = lines.join('\n');
  return full.length > 4000 ? `${full.slice(0, 3980)}\n… (skrócono)` : full;
}

function formatDigestDiscord(digest) {
  const h = digest.storeHealthReport;
  const pf = digest.portfolioSummary;
  const pds = digest.priceDiffSummary || { priceErrors: 0, sharpDrops24h: 0, hotSizeRestocks: 0 };

  const topText = digest.top10Deals.length
    ? digest.top10Deals.slice(0, 10).map((d, i) =>
      `**${i + 1}.** \`${d.sku || '-'}\` **${d.brand} ${d.model || d.title}** — ${Math.round(d.totalCostPLN)} zł (${d.sourceName}) → **${d.bestPlatformLabel}** **+${Math.round(d.netProfitPLN)} zł** (+${Math.round(d.roiPct)}%) • 🛡️${d.antiFakeScore}%`
    ).join('\n').slice(0, 1020)
    : 'Brak czystych perełek w ostatnich 24h.';

  const dropText = digest.biggestPriceDrops.length
    ? digest.biggestPriceDrops.slice(0, 6).map(dr =>
      `• \`${dr.sku}\` ${dr.brand} ${dr.model}: **${Math.round(dr.currentPricePLN)} zł** (z ${Math.round(dr.referencePricePLN)} zł, **-${dr.dropPct}%**)`
    ).join('\n').slice(0, 1020)
    : 'Brak spadków >10%.';

  const restockText = (digest.hotSizeRestocks && digest.hotSizeRestocks.length)
    ? digest.hotSizeRestocks.slice(0, 5).map(rs =>
      `• ${rs.sniperTag} \`${rs.sku || '-'}\` **${rs.brand} ${rs.model}** (${rs.sourceName}): **${rs.restockedHotSizes.join(', ')}** — ${Math.round(rs.totalCostPLN)} zł`
    ).join('\n').slice(0, 1020)
    : 'Brak nowych restocków HOT w tym oknie.';

  const repairText = h.needsRepair.length
    ? h.needsRepair.slice(0, 6).map(r => `${r.status === 'red' ? '🔴' : '🟡'} **${r.storeName}** — \`${r.errorType}\` (HTTP ${r.httpStatus})`).join('\n').slice(0, 1020)
    : '✅ Wszystkie sklepy działają poprawnie.';

  const pfText = [
    `💰 Zysk netto: **${pf.totalNetProfitPLN >= 0 ? '+' : ''}${Math.round(pf.totalNetProfitPLN)} zł** (ROI **${pf.weightedRoiPct}%**)`,
    `📦 Sprzedane: **${pf.soldCount}** | Śr. obrót: **${pf.avgHoldDays} dni** | Magazyn: **${Math.round(pf.capitalInvestedActivePLN)} zł**`,
    pf.topModels.length ? `🥇 Top model: **${pf.topModels[0].modelKey}** (+${Math.round(pf.topModels[0].totalNetProfitPLN)} zł)` : null,
    pf.topStores.length ? `🏪 Top sklep: **${pf.topStores[0].store}** (+${Math.round(pf.topStores[0].totalNetProfitPLN)} zł)` : null,
  ].filter(Boolean).join('\n').slice(0, 1020);

  return {
    username: 'Perelki Daily Digest',
    embeds: [
      {
        title: `📊 Perełki Daily Resell Market Digest — ${digest.date}`,
        color: pds.priceErrors > 0 ? 0xef4444 : (h.red > 3 ? 0xf59e0b : 0x10b981),
        description: `Okno: **${digest.windowHours}h** | Sklepy (${h.totalStores}): 🟢 **${h.green}** 🟡 **${h.yellow}** 🔴 **${h.red}** | Ofert: **${h.totalOffers}** | Fake zablok.: **${digest.antiFakeBlockedCount}** | 🚨 **${pds.priceErrors}** Err / ⚡ **${pds.sharpDrops24h}** Drop / 🔥 **${pds.hotSizeRestocks}** Restock`,
        fields: [
          { name: '🏆 Top 10 Perełek (24h)', value: topText, inline: false },
          { name: '🔥 Restocki Rozmiarów HOT', value: restockText, inline: false },
          { name: '📉 Największe Spadki Cen SKU', value: dropText, inline: false },
          { name: '🩺 Sklepy Wymagające Naprawy', value: repairText, inline: false },
          { name: '💼 Flip Portfolio Tracker', value: pfText, inline: false },
        ],
        footer: { text: `Perelki Unified Resell Master v8 • ${h.totalStores || 43} Sklepy • Daily Digest` },
        timestamp: digest.generatedAt,
      },
    ],
  };
}

async function sendDigest(digest, env = process.env, { fetchFn = fetch } = {}) {
  const results = { telegram: { ok: false, skipped: true }, discord: { ok: false, skipped: true } };
  if (env.TELEGRAM_BOT_TOKEN && env.TELEGRAM_CHAT_ID) {
    const resp = await fetchFn(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        chat_id: env.TELEGRAM_CHAT_ID,
        text: formatDigestTelegram(digest),
        parse_mode: 'HTML',
        disable_web_page_preview: true,
      }),
    });
    results.telegram = { ok: Boolean(resp && resp.ok), skipped: false, status: resp ? resp.status : 0 };
  }
  if (env.DISCORD_WEBHOOK_URL) {
    const resp = await fetchFn(env.DISCORD_WEBHOOK_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(formatDigestDiscord(digest)),
    });
    results.discord = { ok: Boolean(resp && resp.ok), skipped: false, status: resp ? resp.status : 0 };
  }
  return results;
}

module.exports = {
  ERROR_HINTS_PL,
  buildDigestData,
  formatDigestMarkdown,
  formatDigestTelegram,
  formatDigestDiscord,
  sendDigest,
};

if (require.main === module) {
  (async () => {
    const args = process.argv.slice(2);
    if (args.includes('--help') || args.includes('-h')) {
      process.stdout.write(
        'Usage: node scripts/daily_digest.js [options]\n'
        + '  --deals <path>      Deals snapshot JSON (default: data/multistore_deals.json)\n'
        + '  --prev <path>       Previous deals snapshot JSON for 24h SKU price drops\n'
        + '  --diff <path>       Optional Price-Drop/Restock diff JSON from price_diff_tracker.js\n'
        + '  --health <path>     Store health JSON (default: data/store_health.json)\n'
        + '  --portfolio <path>  Flip Portfolio JSON (default: $FLIP_PORTFOLIO_FILE or data/flip_portfolio.json)\n'
        + '  --format <fmt>      markdown | telegram | discord | json (default: markdown)\n'
        + '  --hours <n>         Time window in hours (default: 24)\n'
        + '  --out <path>        Write rendered digest to file\n'
        + '  --env <path>        Path to .env file (default: .env)\n'
        + '  --send              Send Telegram/Discord digest using credentials from .env\n',
      );
      return;
    }
    const getArg = (flag, fallback = '') => {
      const i = args.indexOf(flag);
      return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
    };

    sniper.loadEnvFile(getArg('--env', '.env'));

    const dealsFile = getArg('--deals', 'data/multistore_deals.json');
    const prevFile = getArg('--prev', '');
    const diffFile = getArg('--diff', '');
    const healthFile = getArg('--health', 'data/store_health.json');
    const portfolioFile = getArg('--portfolio', process.env.FLIP_PORTFOLIO_FILE || 'data/flip_portfolio.json');
    const format = getArg('--format', 'markdown').toLowerCase();
    const outFile = getArg('--out', '');
    const hours = Number(getArg('--hours', '24')) || 24;
    const doSend = args.includes('--send');

    const digest = buildDigestData({
      dealsSnapshot: readJsonSafe(dealsFile, {}) || {},
      previousSnapshot: prevFile ? readJsonSafe(prevFile, null) : null,
      priceDiffData: diffFile ? readJsonSafe(diffFile, null) : null,
      healthData: readJsonSafe(healthFile, null),
      portfolioData: readJsonSafe(portfolioFile, { items: [] }),
    }, { windowHours: hours });

    let rendered = '';
    if (format === 'telegram') rendered = formatDigestTelegram(digest);
    else if (format === 'discord') rendered = JSON.stringify(formatDigestDiscord(digest), null, 2);
    else if (format === 'json') rendered = JSON.stringify(digest, null, 2);
    else rendered = formatDigestMarkdown(digest);

    if (outFile) {
      fs.mkdirSync(path.dirname(outFile), { recursive: true });
      fs.writeFileSync(outFile, rendered, 'utf8');
    } else {
      process.stdout.write(`${rendered}\n`);
    }

    if (doSend) {
      const delivery = await sendDigest(digest, process.env);
      process.stderr.write(`Digest delivery: ${JSON.stringify(delivery)}\n`);
    }
  })().catch(err => {
    console.error(err.message || err);
    process.exit(1);
  });
}

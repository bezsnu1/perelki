#!/usr/bin/env node
/**
 * Perelki Wave 3 — Price-Drop & Restock Diff Engine (`scripts/price_diff_tracker.js`).
 *
 * Porównuje bieżący skan ofert ze snapshotami historycznymi i automatycznie wykrywa:
 *   1. PRICE_ERROR / SHARP_DROP_24H — nagłe błędy cenowe i gwałtowne spadki ceny ≥ 25% w oknie 24h.
 *   2. HOT_SIZE_RESTOCK             — restocki wyprzedanych rozmiarów HOT (męskie EU 42–45,
 *                                     damskie EU 37.5–40, unisex obie pule, odzież M/L/XL)
 *                                     dla modeli z bazy `data/resell_benchmarks.json`.
 *   3. NEW_DROP_DEAL                — pierwsze pojawienie się nowej przeceny (lub pierwsze wejście
 *                                     produktu z pełnej ceny na wyprzedaż) z priorytetowym tagiem Sniper.
 *
 * Zero zewnętrznych zależności npm (czysty Node.js 22 CommonJS + UMD `globalThis.PerelkiPriceDiffTracker` + CLI).
 * Generuje gotową kolejkę `sniperQueue` w formacie kompatybilnym z `scripts/sniper_alerts.js`.
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiPriceDiffTracker = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const fs = typeof require === 'function' ? require('node:fs') : null;
  const path = typeof require === 'function' ? require('node:path') : null;

  const DEFAULT_CONFIG = {
    sharpDropPct: 25,           // Minimalny spadek ceny w oknie 24h dla SHARP_DROP_24H (%)
    priceErrorDropPct: 45,      // Spadek w 24h uznawany automatycznie za błąd cenowy (%)
    minDropPln: 20,             // Minimalny spadek kwotowy (PLN), by odsiać szum przy tanich rzeczach
    priceErrorMinDropPln: 50,   // Minimalny spadek kwotowy (PLN) dla PRICE_ERROR
    dropWindowHours: 24,        // Okno czasowe detekcji nagłych spadków (domyślnie 24h)
    minNewDropDiscountPct: 20,  // Minimalna przecena (%) dla NEW_DROP_DEAL
    requireBenchmarkForRestock: true, // Domyślnie restocki HOT filtrujemy do modeli z resell_benchmarks.json
    maxHistoryEntriesPerOffer: 60,
    maxHistoryAgeDays: 14,
    resaleFeePct: 0.09,         // Orientacyjna marża kosztów (Vinted negocjacje + ryczałt 3%) gdy brak wyceny
    snapshotFile: 'data/price_snapshots.json',
    benchmarksFile: 'data/resell_benchmarks.json',
  };

  const PRIORITY_RANK = {
    P0_CRITICAL: 0,
    P1_HIGH: 1,
    P2_MEDIUM: 2,
    P3_LOW: 3,
  };

  const HOT_APPAREL_SET = new Set(['M', 'L', 'XL']);

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '') return fallback;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  }

  function r2(val) {
    return Math.round((Number(val) + Number.EPSILON) * 100) / 100;
  }

  function normText(txt) {
    return String(txt || '')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/ł/g, 'l')
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();
  }

  function normSku(sku) {
    return String(sku || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  }

  function expandAliases(t) {
    return ` ${t} `
      .replace(/\baj\s*([1-9]\d?)\b/g, ' air jordan $1 ')
      .replace(/\baf\s*1\b/g, ' air force 1 ')
      .replace(/\bam\s*(90|95|97|1)\b/g, ' air max $1 ')
      .replace(/\bnb\s*(9060|2002r?|1906r?|530|550|990)\b/g, ' new balance $1 ')
      .replace(/\bp\s*6000\b/g, ' p6000 ')
      .replace(/\bxt\s*([46])\b/g, ' xt $1 ')
      .replace(/\bgt\s*2160\b/g, ' gt 2160 ')
      .replace(/\s+/g, ' ');
  }

  /**
   * Parsuje token rozmiaru EU (w tym ułamki adidas 1/3 i 2/3, np. "42 2/3", "38 2/3", "EU 43.5")
   * na wartość liczbową do oceny przedziałów HOT (42–45 męskie / 37.5–40 damskie).
   */
  function parseSizeEuNumber(sizeStr) {
    const raw = String(sizeStr || '')
      .replace(/⅓/g, ' 1/3')
      .replace(/⅔/g, ' 2/3')
      .replace(/½/g, '.5')
      .replace(/,/g, '.')
      .trim();
    const mFrac = raw.match(/^(?:EU|EUR|FR)?\s*(\d{2})\s+([12])\/3$/i);
    if (mFrac) {
      return Number(mFrac[1]) + Number(mFrac[2]) / 3;
    }
    const mDec = raw.match(/^(?:EU|EUR|FR)?\s*(\d{2}(?:\.\d)?)$/i);
    if (mDec) {
      return Number(mDec[1]);
    }
    return null;
  }

  function canonicalSizeToken(sizeStr) {
    const raw = String(sizeStr || '')
      .replace(/⅓/g, ' 1/3')
      .replace(/⅔/g, ' 2/3')
      .replace(/½/g, '.5')
      .replace(/,/g, '.')
      .replace(/^(?:EU|EUR|FR)\s*/i, '')
      .replace(/\s+/g, ' ')
      .trim()
      .toUpperCase();
    if (!raw) return '';
    if (HOT_APPAREL_SET.has(raw) || /^(?:XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$/.test(raw)) {
      return raw;
    }
    const mFrac = raw.match(/^(\d{2})\s+([12]\/3)$/);
    if (mFrac) return `${mFrac[1]} ${mFrac[2]}`;
    const mDec = raw.match(/^(\d{2}(?:\.\d)?)$/);
    if (mDec) {
      const n = Number(mDec[1]);
      return Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : n.toFixed(1);
    }
    return raw;
  }

  /**
   * Zwraca true, jeśli rozmiar należy do płynnej puli HOT:
   *  - męskie: EU 42–45 (w tym 42 2/3, 43 1/3, 44 2/3, 45 1/3),
   *  - damskie: EU 37.5–40 (w tym 37 1/3? nie — od 37.5 do 40.5 włącznie z 38 2/3, 39 1/3, 40 2/3),
   *  - unisex: obie pule (EU 37.5–40 oraz EU 42–45),
   *  - odzież: M, L, XL.
   */
  function isHotSize(sizeStr, { gender = 'u', category = 'footwear' } = {}) {
    const tok = canonicalSizeToken(sizeStr);
    if (!tok) return false;
    if (category === 'apparel' || HOT_APPAREL_SET.has(tok)) {
      return HOT_APPAREL_SET.has(tok);
    }
    const eu = parseSizeEuNumber(tok);
    if (eu === null) return false;
    const g = String(gender || 'u').toLowerCase();
    const isMenHot = eu >= 42.0 - 1e-6 && eu <= 45.4;
    const isWomenHot = eu >= 37.5 - 1e-6 && eu <= 40.7;
    if (g === 'm') return isMenHot;
    if (g === 'w') return isWomenHot;
    return isMenHot || isWomenHot;
  }

  function extractOfferSizes(offer) {
    const raw = offer.sizesEU || offer.sizes_eu || offer.sizes || [];
    if (!Array.isArray(raw)) return [];
    const seen = new Set();
    const out = [];
    for (const s of raw) {
      const tok = canonicalSizeToken(s);
      if (tok && !seen.has(tok)) {
        seen.add(tok);
        out.push(tok);
      }
    }
    return out;
  }

  function inferGender(offer, benchmarkEntry) {
    if (benchmarkEntry && benchmarkEntry.gender) return String(benchmarkEntry.gender).toLowerCase();
    const g = String(offer.gender || '').toLowerCase();
    if (['m', 'w', 'u'].includes(g)) return g;
    const title = String(offer.title || offer.model || '');
    if (/\b(?:women'?s?|wmns|damski\w*|kobiety|\(w\))\b/i.test(title)) return 'w';
    return 'u';
  }

  function inferCategory(offer, benchmarkEntry) {
    if (benchmarkEntry && benchmarkEntry.category) return String(benchmarkEntry.category).toLowerCase();
    if (offer.category) return String(offer.category).toLowerCase();
    const title = String(offer.title || offer.model || '');
    if (/\b(?:hoodie|sweatshirt|bluza|kurtk\w*|jacket|fleece|pants?|joggers?|t-?shirt)\b/i.test(title)) {
      return 'apparel';
    }
    return 'footwear';
  }

  function offerKey(offer) {
    const source = String(offer.source || offer.store_id || offer.store || 'unknown').trim().toLowerCase();
    const sku = normSku(offer.sku || offer.styleCode || offer.style_code || '');
    if (sku) return `${source}|${sku}`;
    const url = String(offer.url || '').trim().toLowerCase().replace(/[?#].*$/, '');
    if (url) return `${source}|url:${url}`;
    return `${source}|title:${normText(offer.title || `${offer.brand || ''} ${offer.model || ''}`)}`;
  }

  function loadBenchmarks(customPath) {
    if (!fs || !path) return null;
    const p = customPath || path.join(__dirname, '..', 'data', 'resell_benchmarks.json');
    try {
      if (!fs.existsSync(p)) return null;
      return JSON.parse(fs.readFileSync(p, 'utf8'));
    } catch {
      return null;
    }
  }

  /**
   * Dopasowuje ofertę do modelu z `data/resell_benchmarks.json` po dokładnym SKU / alt_skus
   * albo po jednoznacznym dopasowaniu marki + modelu + kolorystyki.
   */
  function matchBenchmark(offer, benchmarksData) {
    const models = Array.isArray(benchmarksData) ? benchmarksData : (benchmarksData && benchmarksData.models) || [];
    if (!models.length || !offer) return null;

    const targetSku = normSku(offer.sku || offer.styleCode || offer.style_code || '');
    if (targetSku) {
      for (const m of models) {
        if (normSku(m.sku) === targetSku) return { entry: m, matchType: 'exact_sku' };
        if ((m.alt_skus || []).some((a) => normSku(a) === targetSku)) return { entry: m, matchType: 'alt_sku' };
      }
    }

    const titleRaw = `${offer.brand || ''} ${offer.model || ''} ${offer.colorway || ''} ${offer.title || ''}`.trim();
    const qText = expandAliases(normText(titleRaw));
    const qBrand = normText(offer.brand || '');
    if (!qText.trim()) return null;

    const OPTIONAL = new Set(['w', 'wmns', 'og', 'pro', 'retro', '07', 'essential', 'full', 'zip', 'rs', 'wb', 'tn', 'zoom', 'hoodie']);
    let best = null;
    let bestScore = 0;

    for (const m of models) {
      const mBrand = normText(m.brand);
      if (qBrand && qBrand !== mBrand && !(qBrand === 'nike' && mBrand === 'jordan') && !(qBrand === 'jordan' && mBrand === 'nike')) {
        continue;
      }
      const mModel = expandAliases(normText(m.model)).trim();
      const rawTokens = mModel.split(' ').filter((w) => w.length >= 2 || /^\d+$/.test(w));
      const coreTokens = rawTokens.filter((w) => !OPTIONAL.has(w) && !(mBrand === 'jordan' && w === 'air'));
      if (!coreTokens.length) continue;

      const hits = coreTokens.filter((w) => qText.includes(` ${w} `)).length;
      if (hits < coreTokens.length) continue;

      const brandPresent = qText.includes(` ${mBrand} `) || (mBrand === 'jordan' && qText.includes(' jordan '));
      const numericOnly = coreTokens.every((w) => /^\d+r?$/.test(w));
      if (numericOnly && !brandPresent && qBrand !== mBrand) continue;

      let score = coreTokens.length * 12 + (brandPresent ? 8 : 0);
      const cwTokens = normText(m.colorway).split(' ').filter((w) => w.length >= 3);
      for (const cw of cwTokens) {
        if (qText.includes(` ${cw} `)) score += 6;
      }
      for (const cut of ['high', 'mid', 'low', 'sb', 'indoor', 'protection', 'wb', 'og']) {
        const inM = rawTokens.includes(cut);
        const inQ = qText.includes(` ${cut} `);
        if (inM && inQ) score += 7;
        else if (inM !== inQ && ['high', 'mid', 'low', 'sb', 'protection'].includes(cut)) score -= 18;
      }
      if (score > bestScore) {
        bestScore = score;
        best = m;
      }
    }

    return best && bestScore >= 16 ? { entry: best, matchType: 'title_match' } : null;
  }

  function resolveOfferPricing(offer, benchmarkEntry) {
    const pricePLN = Math.max(0, num(offer.pricePLN ?? offer.price_pln ?? offer.price, 0));
    const shippingPLN = Math.max(0, num(offer.shippingPLN ?? offer.shipping_pln, 0));
    const totalCostPLN = num(offer.totalCostPLN ?? offer.total_cost_pln, 0) > 0
      ? r2(num(offer.totalCostPLN ?? offer.total_cost_pln, 0))
      : r2(pricePLN + shippingPLN);
    const originalPricePLN = num(offer.originalPricePLN ?? offer.original_price_pln ?? offer.rrpPLN, 0);
    let discountPct = num(offer.discountPct ?? offer.discount_pct, 0);
    if (discountPct <= 0 && originalPricePLN > pricePLN && pricePLN > 0) {
      discountPct = Math.round((1 - pricePLN / originalPricePLN) * 1000) / 10;
    }

    const hotBench = benchmarkEntry && benchmarkEntry.sizes ? benchmarkEntry.sizes.HOT : null;
    const marketRef = num(offer.marketMedianPLN ?? offer.resaleReferencePLN, 0) || (hotBench ? num(hotBench.market_resale_pln, 0) : 0);
    const estNetProfit = num(offer.netProfitPLN ?? offer.net_profit_pln, null);
    let netProfitPLN = estNetProfit;
    let roiPct = num(offer.roiPct ?? offer.roi_pct, null);
    if (netProfitPLN === null && marketRef > 0 && totalCostPLN > 0) {
      const estNetProceeds = marketRef * (1 - DEFAULT_CONFIG.resaleFeePct) - 8;
      netProfitPLN = r2(estNetProceeds - totalCostPLN);
      roiPct = Math.round((1000 * netProfitPLN) / totalCostPLN) / 10;
    }

    return {
      pricePLN: r2(pricePLN),
      shippingPLN: r2(shippingPLN),
      totalCostPLN,
      originalPricePLN: originalPricePLN > 0 ? r2(originalPricePLN) : null,
      discountPct: Math.round(discountPct * 10) / 10,
      marketResalePLN: marketRef > 0 ? r2(marketRef) : null,
      breakEvenBuyPLN: hotBench ? num(hotBench.break_even_buy_pln, null) : null,
      targetBuyPLN: hotBench ? num(hotBench.target_buy_pln, null) : null,
      estimatedNetProfitPLN: netProfitPLN !== null ? r2(netProfitPLN) : null,
      estimatedRoiPct: roiPct !== null ? Math.round(roiPct * 10) / 10 : null,
    };
  }

  function buildLookupLinks(sku, brand = '', title = '') {
    const cleanSku = String(sku || '').trim();
    const qMarket = encodeURIComponent(cleanSku || `${brand} ${title}`.trim());
    const qVinted = encodeURIComponent(cleanSku ? `${brand} ${cleanSku}`.trim() : `${brand} ${title}`.trim());
    return {
      stockx: `https://stockx.com/search?s=${qMarket}`,
      vinted: `https://www.vinted.pl/catalog?search_text=${qVinted}&status_ids[]=6&status_ids[]=1`,
      goat: `https://www.goat.com/search?query=${qMarket}`,
      klekt: `https://www.klekt.com/search?q=${qMarket}`,
    };
  }

  function buildSniperDeal(offer, pricing, hotSizes, primaryEvent, allEventTypes, benchmarkEntry) {
    const sku = String(offer.sku || offer.styleCode || (benchmarkEntry ? benchmarkEntry.sku : '') || '').trim();
    const brand = String(offer.brand || (benchmarkEntry ? benchmarkEntry.brand : '') || '').trim();
    const model = String(offer.model || (benchmarkEntry ? benchmarkEntry.model : '') || '').trim();
    const title = String(offer.title || `${brand} ${model}`.trim());

    let grade = 'B';
    if (primaryEvent.priority === 'P0_CRITICAL') grade = 'S';
    else if (primaryEvent.priority === 'P1_HIGH') grade = 'A';

    return {
      sku,
      styleCode: sku,
      brand,
      model,
      title,
      source: offer.source || offer.store_id || '',
      sourceName: offer.sourceName || offer.source || '',
      url: offer.url || '',
      imageUrl: offer.imageUrl || '',
      pricePLN: pricing.pricePLN,
      buyPricePLN: pricing.pricePLN,
      shippingPLN: pricing.shippingPLN,
      totalCostPLN: pricing.totalCostPLN,
      originalPricePLN: pricing.originalPricePLN,
      discountPct: pricing.discountPct,
      sizesEU: extractOfferSizes(offer),
      hotSizes,
      sizeTier: hotSizes.length > 0 ? 'HOT' : 'MID',
      marketMedianPLN: pricing.marketResalePLN || pricing.originalPricePLN || 0,
      netProfitPLN: pricing.estimatedNetProfitPLN ?? 0,
      roiPct: pricing.estimatedRoiPct ?? 0,
      grade,
      sniperPriority: primaryEvent.priority,
      priorityRank: PRIORITY_RANK[primaryEvent.priority] ?? 2,
      sniperTag: primaryEvent.sniperTag,
      diffEventType: primaryEvent.eventType,
      diffEventTypes: allEventTypes,
      restockedHotSizes: primaryEvent.restockedHotSizes || [],
      priceDrop24hPct: primaryEvent.dropPct24h || 0,
      benchmarkId: benchmarkEntry ? benchmarkEntry.id : null,
      lookupLinks: buildLookupLinks(sku, brand, title),
    };
  }

  /**
   * Główna bezstanowa funkcja porównująca bieżący skan z poprzednim stanem snapshotów.
   * Zwraca listę wykrytych zdarzeń (PRICE_ERROR, SHARP_DROP_24H, HOT_SIZE_RESTOCK, NEW_DROP_DEAL),
   * priorytetową kolejkę `sniperQueue` oraz zaktualizowany `nextState` gotowy do zapisu.
   */
  function diffSnapshots(currentOffers, previousState = null, opts = {}) {
    const cfg = { ...DEFAULT_CONFIG, ...opts };
    const rawNow = opts.nowMs;
    const nowMs = (
      rawNow !== undefined
      && rawNow !== null
      && rawNow !== ''
      && Number.isFinite(Number(rawNow))
      && Number(rawNow) > 0
    ) ? Math.trunc(Number(rawNow)) : Date.now();
    const nowIso = new Date(nowMs).toISOString();
    const windowMs = cfg.dropWindowHours * 3600 * 1000;
    const maxAgeMs = cfg.maxHistoryAgeDays * 24 * 3600 * 1000;

    const benchmarks = opts.benchmarks !== undefined ? opts.benchmarks : loadBenchmarks(cfg.benchmarksFile);

    const prevOffers = previousState && typeof previousState === 'object' && !Array.isArray(previousState)
      ? (previousState.offers && typeof previousState.offers === 'object' && !Array.isArray(previousState.offers)
        ? previousState.offers
        : previousState)
      : {};

    // Skopiuj poprzedni stan jako niemutowalny baseline (aby duplikaty tego samego klucza w JEDNYM skanie
    // nie porównywały się ze sobą nawzajem, generując fałszywe PRICE_ERROR / SHARP_DROP_24H).
    const baselineOffers = {};
    const nextOffers = {};
    for (const [k, rec] of Object.entries(prevOffers)) {
      if (!rec || typeof rec !== 'object' || Array.isArray(rec)) continue;
      if (rec.lastSeenMs && nowMs - Number(rec.lastSeenMs) > maxAgeMs) continue;
      const cloned = {
        ...rec,
        lastSizesEU: Array.isArray(rec.lastSizesEU) ? [...rec.lastSizesEU] : [],
        priceHistory: Array.isArray(rec.priceHistory) ? rec.priceHistory.map((h) => ({ ...h })) : [],
      };
      baselineOffers[k] = cloned;
      nextOffers[k] = {
        ...cloned,
        lastSizesEU: [...cloned.lastSizesEU],
        priceHistory: cloned.priceHistory.map((h) => ({ ...h })),
      };
    }

    const events = [];
    const sniperQueue = [];
    const seenCurrentKeys = new Set();

    // Zdeduplikuj duplikaty tego samego klucza w ramach pojedynczego skanu (np. nakładające się strony paginacji):
    // zachowaj najtańszą poprawną ofertę i sumę rozmiarów EU.
    const rawOfferList = Array.isArray(currentOffers) ? currentOffers : [];
    const dedupByKey = new Map();
    for (const offer of rawOfferList) {
      if (!offer || typeof offer !== 'object' || Array.isArray(offer)) continue;
      const key = offerKey(offer);
      const price = Math.max(0, num(offer.pricePLN ?? offer.price_pln ?? offer.price, 0));
      const existing = dedupByKey.get(key);
      if (!existing) {
        dedupByKey.set(key, offer);
      } else {
        const prevPrice = Math.max(0, num(existing.pricePLN ?? existing.price_pln ?? existing.price, 0));
        const mergedSizes = [...new Set([...extractOfferSizes(existing), ...extractOfferSizes(offer)])];
        const chosen = (price > 0 && (prevPrice <= 0 || price < prevPrice)) ? offer : existing;
        dedupByKey.set(key, { ...chosen, sizesEU: mergedSizes });
      }
    }
    const offerList = [...dedupByKey.values()];

    for (const offer of offerList) {
      const key = offerKey(offer);
      seenCurrentKeys.add(key);

      const prev = baselineOffers[key] || null;
      const benchMatch = matchBenchmark(offer, benchmarks);
      const benchEntry = benchMatch ? benchMatch.entry : null;
      const gender = inferGender(offer, benchEntry);
      const category = inferCategory(offer, benchEntry);

      const currSizes = extractOfferSizes(offer);
      const currHotSizes = currSizes.filter((s) => isHotSize(s, { gender, category }));
      const pricing = resolveOfferPricing(offer, benchEntry);
      if (pricing.pricePLN <= 0) continue;

      const offerEvents = [];

      // ----------------------------------------------------------------
      // DETEKTOR 1: Nagły błąd cenowy / gwałtowny spadek ceny ≥ 25% w 24h
      // ----------------------------------------------------------------
      let refPrice24h = 0;
      let refTimestampMs = null;

      if (prev) {
        const recentPoints = (prev.priceHistory || []).filter(
          (pt) => pt && Number(pt.pricePLN) > 0 && nowMs - Number(pt.tsMs || 0) <= windowMs && Number(pt.tsMs || 0) <= nowMs
        );
        if (
          prev.lastPricePLN > 0
          && prev.lastSeenMs
          && Number(prev.lastSeenMs) <= nowMs
          && nowMs - Number(prev.lastSeenMs) <= windowMs
        ) {
          recentPoints.push({ tsMs: Number(prev.lastSeenMs), pricePLN: Number(prev.lastPricePLN) });
        }
        for (const pt of recentPoints) {
          if (Number(pt.pricePLN) > refPrice24h) {
            refPrice24h = Number(pt.pricePLN);
            refTimestampMs = Number(pt.tsMs);
          }
        }
      }

      if (refPrice24h > pricing.pricePLN) {
        const dropPln24h = r2(refPrice24h - pricing.pricePLN);
        const dropPct24h = Math.round(((refPrice24h - pricing.pricePLN) / refPrice24h) * 1000) / 10;

        const belowDeepTarget = Boolean(
          pricing.targetBuyPLN && pricing.totalCostPLN <= pricing.targetBuyPLN * 0.65
        );
        const extremeRetailCut = pricing.discountPct >= 70;
        const isPriceError =
          (dropPct24h >= cfg.priceErrorDropPct && dropPln24h >= cfg.priceErrorMinDropPln) ||
          (dropPct24h >= cfg.sharpDropPct && dropPln24h >= cfg.minDropPln && (belowDeepTarget || extremeRetailCut));

        if (isPriceError) {
          offerEvents.push({
            eventType: 'PRICE_ERROR',
            priority: 'P0_CRITICAL',
            priorityRank: PRIORITY_RANK.P0_CRITICAL,
            sniperTag: '🚨 PRICE_ERROR',
            key,
            sku: offer.sku || offer.styleCode || (benchEntry ? benchEntry.sku : ''),
            brand: offer.brand || (benchEntry ? benchEntry.brand : ''),
            model: offer.model || (benchEntry ? benchEntry.model : ''),
            title: offer.title || '',
            source: offer.source || '',
            sourceName: offer.sourceName || offer.source || '',
            url: offer.url || '',
            previousPricePLN: r2(refPrice24h),
            currentPricePLN: pricing.pricePLN,
            totalCostPLN: pricing.totalCostPLN,
            dropPln24h,
            dropPct24h,
            windowHours: cfg.dropWindowHours,
            refTimestampAt: refTimestampMs ? new Date(refTimestampMs).toISOString() : null,
            hotSizes: currHotSizes,
            benchmark: benchEntry ? {
              id: benchEntry.id,
              sku: benchEntry.sku,
              marketResalePLN: pricing.marketResalePLN,
              breakEvenBuyPLN: pricing.breakEvenBuyPLN,
              targetBuyPLN: pricing.targetBuyPLN,
            } : null,
            estimatedNetProfitPLN: pricing.estimatedNetProfitPLN,
            estimatedRoiPct: pricing.estimatedRoiPct,
            summaryPl: `🚨 BŁĄD CENOWY -${dropPct24h}% w 24h (${refPrice24h} → ${pricing.pricePLN} zł, -${dropPln24h} zł) w ${offer.sourceName || offer.source || 'sklepie'}`,
          });
        } else if (dropPct24h >= cfg.sharpDropPct && dropPln24h >= cfg.minDropPln) {
          offerEvents.push({
            eventType: 'SHARP_DROP_24H',
            priority: 'P1_HIGH',
            priorityRank: PRIORITY_RANK.P1_HIGH,
            sniperTag: '⚡ SHARP_DROP_24H',
            key,
            sku: offer.sku || offer.styleCode || (benchEntry ? benchEntry.sku : ''),
            brand: offer.brand || (benchEntry ? benchEntry.brand : ''),
            model: offer.model || (benchEntry ? benchEntry.model : ''),
            title: offer.title || '',
            source: offer.source || '',
            sourceName: offer.sourceName || offer.source || '',
            url: offer.url || '',
            previousPricePLN: r2(refPrice24h),
            currentPricePLN: pricing.pricePLN,
            totalCostPLN: pricing.totalCostPLN,
            dropPln24h,
            dropPct24h,
            windowHours: cfg.dropWindowHours,
            refTimestampAt: refTimestampMs ? new Date(refTimestampMs).toISOString() : null,
            hotSizes: currHotSizes,
            benchmark: benchEntry ? {
              id: benchEntry.id,
              sku: benchEntry.sku,
              marketResalePLN: pricing.marketResalePLN,
              breakEvenBuyPLN: pricing.breakEvenBuyPLN,
              targetBuyPLN: pricing.targetBuyPLN,
            } : null,
            estimatedNetProfitPLN: pricing.estimatedNetProfitPLN,
            estimatedRoiPct: pricing.estimatedRoiPct,
            summaryPl: `⚡ Gwałtowny spadek -${dropPct24h}% w 24h (${refPrice24h} → ${pricing.pricePLN} zł, -${dropPln24h} zł) w ${offer.sourceName || offer.source || 'sklepie'}`,
          });
        }
      }

      // ----------------------------------------------------------------
      // DETEKTOR 2: Restock wyprzedanych rozmiarów HOT (EU 42–45 / 37.5–40)
      //             dla modeli z data/resell_benchmarks.json
      // ----------------------------------------------------------------
      const eligibleForRestock = Boolean(prev) && (!cfg.requireBenchmarkForRestock || Boolean(benchEntry));
      if (eligibleForRestock && currSizes.length > 0) {
        const prevSizesSet = new Set((prev.lastSizesEU || []).map(canonicalSizeToken).filter(Boolean));
        const restockedAllSizes = currSizes.filter((s) => !prevSizesSet.has(s));
        const restockedHotSizes = restockedAllSizes.filter((s) => isHotSize(s, { gender, category }));

        if (restockedHotSizes.length > 0) {
          const wasCompletelySoldOut = prevSizesSet.size === 0;
          const belowTarget = Boolean(pricing.targetBuyPLN && pricing.totalCostPLN <= pricing.targetBuyPLN);
          const belowBreakEven = Boolean(pricing.breakEvenBuyPLN && pricing.totalCostPLN <= pricing.breakEvenBuyPLN);

          let priority = 'P2_MEDIUM';
          let sniperTag = '♻️ HOT_SIZE_RESTOCK';
          if (belowTarget) {
            priority = 'P0_CRITICAL';
            sniperTag = '🔥 HOT_RESTOCK_BELOW_TARGET';
          } else if (belowBreakEven || (benchEntry && benchEntry.demand_tier === 'S')) {
            priority = 'P1_HIGH';
            sniperTag = '🔥 HOT_SIZE_RESTOCK';
          }

          offerEvents.push({
            eventType: 'HOT_SIZE_RESTOCK',
            priority,
            priorityRank: PRIORITY_RANK[priority],
            sniperTag,
            key,
            sku: offer.sku || offer.styleCode || (benchEntry ? benchEntry.sku : ''),
            brand: offer.brand || (benchEntry ? benchEntry.brand : ''),
            model: offer.model || (benchEntry ? benchEntry.model : ''),
            title: offer.title || '',
            source: offer.source || '',
            sourceName: offer.sourceName || offer.source || '',
            url: offer.url || '',
            currentPricePLN: pricing.pricePLN,
            totalCostPLN: pricing.totalCostPLN,
            previousSizesEU: [...prevSizesSet],
            currentSizesEU: currSizes,
            restockedAllSizes,
            restockedHotSizes,
            wasCompletelySoldOut,
            belowTargetBuy: belowTarget,
            belowBreakEvenBuy: belowBreakEven,
            benchmark: benchEntry ? {
              id: benchEntry.id,
              sku: benchEntry.sku,
              demandTier: benchEntry.demand_tier,
              marketResalePLN: pricing.marketResalePLN,
              breakEvenBuyPLN: pricing.breakEvenBuyPLN,
              targetBuyPLN: pricing.targetBuyPLN,
            } : null,
            estimatedNetProfitPLN: pricing.estimatedNetProfitPLN,
            estimatedRoiPct: pricing.estimatedRoiPct,
            summaryPl: `🔥 RESTOCK rozmiarów HOT [${restockedHotSizes.join(', ')}]${wasCompletelySoldOut ? ' (po pełnym sold-out)' : ''} dla ${benchEntry ? `${benchEntry.brand} ${benchEntry.model}` : offer.title} za ${pricing.totalCostPLN} zł`,
          });
        }
      }

      // ----------------------------------------------------------------
      // DETEKTOR 3: Pierwsze pojawienie się nowej przeceny (NEW_DROP_DEAL)
      // ----------------------------------------------------------------
      const isDiscountedNow =
        pricing.discountPct >= cfg.minNewDropDiscountPct ||
        Boolean(pricing.targetBuyPLN && pricing.totalCostPLN <= pricing.targetBuyPLN);

      const isBrandNewDeal = !prev && isDiscountedNow;
      const isFirstTimeMarkdown = Boolean(prev) && !prev.hadDiscountBefore && isDiscountedNow;

      if (isBrandNewDeal || isFirstTimeMarkdown) {
        const belowTarget = Boolean(pricing.targetBuyPLN && pricing.totalCostPLN <= pricing.targetBuyPLN);
        const belowBreakEven = Boolean(pricing.breakEvenBuyPLN && pricing.totalCostPLN <= pricing.breakEvenBuyPLN);

        let priority = 'P2_MEDIUM';
        let sniperTag = '🆕 NEW_DROP_DEAL';
        if (benchEntry && currHotSizes.length > 0 && belowTarget) {
          priority = 'P0_CRITICAL';
          sniperTag = '🎯 SNIPER_NEW_DROP_S';
        } else if (currHotSizes.length > 0 && (pricing.discountPct >= 30 || belowBreakEven || (pricing.estimatedNetProfitPLN || 0) >= 80)) {
          priority = 'P1_HIGH';
          sniperTag = '🎯 NEW_DROP_DEAL';
        }

        offerEvents.push({
          eventType: 'NEW_DROP_DEAL',
          priority,
          priorityRank: PRIORITY_RANK[priority],
          sniperTag,
          triggerReason: isBrandNewDeal ? 'first_seen_on_sale' : 'first_markdown_from_retail',
          key,
          sku: offer.sku || offer.styleCode || (benchEntry ? benchEntry.sku : ''),
          brand: offer.brand || (benchEntry ? benchEntry.brand : ''),
          model: offer.model || (benchEntry ? benchEntry.model : ''),
          title: offer.title || '',
          source: offer.source || '',
          sourceName: offer.sourceName || offer.source || '',
          url: offer.url || '',
          currentPricePLN: pricing.pricePLN,
          originalPricePLN: pricing.originalPricePLN,
          totalCostPLN: pricing.totalCostPLN,
          discountPct: pricing.discountPct,
          hotSizes: currHotSizes,
          belowTargetBuy: belowTarget,
          belowBreakEvenBuy: belowBreakEven,
          benchmark: benchEntry ? {
            id: benchEntry.id,
            sku: benchEntry.sku,
            demandTier: benchEntry.demand_tier,
            marketResalePLN: pricing.marketResalePLN,
            breakEvenBuyPLN: pricing.breakEvenBuyPLN,
            targetBuyPLN: pricing.targetBuyPLN,
          } : null,
          estimatedNetProfitPLN: pricing.estimatedNetProfitPLN,
          estimatedRoiPct: pricing.estimatedRoiPct,
          summaryPl: `${sniperTag}: ${offer.title || `${offer.brand} ${offer.model}`} za ${pricing.totalCostPLN} zł (-${pricing.discountPct}%${currHotSizes.length ? `, HOT: ${currHotSizes.join(', ')}` : ''})`,
        });
      }

      if (offerEvents.length > 0) {
        offerEvents.sort((a, b) => a.priorityRank - b.priorityRank);
        events.push(...offerEvents);
        const primary = offerEvents[0];
        const allTypes = [...new Set(offerEvents.map((e) => e.eventType))];
        sniperQueue.push(buildSniperDeal(offer, pricing, currHotSizes, primary, allTypes, benchEntry));
      }

      // ----------------------------------------------------------------
      // AKTUALIZACJA SNAPSHOTU OFERTY
      // ----------------------------------------------------------------
      const history = prev && Array.isArray(prev.priceHistory) ? [...prev.priceHistory] : [];
      const lastPt = history[history.length - 1];
      if (!lastPt || Number(lastPt.pricePLN) !== pricing.pricePLN || nowMs - Number(lastPt.tsMs || 0) >= 30 * 60 * 1000) {
        history.push({
          tsMs: nowMs,
          ts: nowIso,
          pricePLN: pricing.pricePLN,
          totalCostPLN: pricing.totalCostPLN,
          discountPct: pricing.discountPct,
        });
      }
      const trimmedHistory = history
        .filter((h) => nowMs - Number(h.tsMs || 0) <= maxAgeMs)
        .slice(-cfg.maxHistoryEntriesPerOffer);

      nextOffers[key] = {
        key,
        sku: offer.sku || offer.styleCode || (prev ? prev.sku : '') || '',
        brand: offer.brand || (prev ? prev.brand : '') || '',
        model: offer.model || (prev ? prev.model : '') || '',
        title: offer.title || (prev ? prev.title : '') || '',
        source: offer.source || (prev ? prev.source : '') || '',
        sourceName: offer.sourceName || (prev ? prev.sourceName : '') || '',
        url: offer.url || (prev ? prev.url : '') || '',
        gender,
        category,
        firstSeenMs: prev ? Number(prev.firstSeenMs || nowMs) : nowMs,
        firstSeenAt: prev ? prev.firstSeenAt || nowIso : nowIso,
        lastSeenMs: nowMs,
        lastSeenAt: nowIso,
        lastPricePLN: pricing.pricePLN,
        lastTotalCostPLN: pricing.totalCostPLN,
        lastOriginalPricePLN: pricing.originalPricePLN,
        lastDiscountPct: pricing.discountPct,
        minPricePLN: prev && prev.minPricePLN ? Math.min(Number(prev.minPricePLN), pricing.pricePLN) : pricing.pricePLN,
        maxPricePLN: prev && prev.maxPricePLN ? Math.max(Number(prev.maxPricePLN), pricing.pricePLN) : pricing.pricePLN,
        lastSizesEU: currSizes,
        hadDiscountBefore: Boolean((prev && prev.hadDiscountBefore) || isDiscountedNow),
        priceHistory: trimmedHistory,
      };
    }

    // Jeśli oferta z poprzedniego skanu zniknęła z bieżącego skanu w tym samym sklepie, możemy opcjonalnie oznaczyć jej rozmiary jako OOS
    // (włączane flagą `markMissingAsOutOfStock: true` gdy skanujemy pełny katalog sklepu).
    if (opts.markMissingAsOutOfStock) {
      const scannedSources = new Set(offerList.map((o) => String(o.source || o.store_id || '').toLowerCase()).filter(Boolean));
      for (const [k, rec] of Object.entries(nextOffers)) {
        if (!seenCurrentKeys.has(k) && scannedSources.has(String(rec.source || '').toLowerCase())) {
          rec.lastSizesEU = [];
        }
      }
    }

    events.sort((a, b) => a.priorityRank - b.priorityRank || (b.dropPct24h || 0) - (a.dropPct24h || 0));
    sniperQueue.sort((a, b) => a.priorityRank - b.priorityRank || (b.netProfitPLN || 0) - (a.netProfitPLN || 0));

    const summary = {
      scannedOffers: offerList.length,
      trackedTotal: Object.keys(nextOffers).length,
      totalEvents: events.length,
      priceErrors: events.filter((e) => e.eventType === 'PRICE_ERROR').length,
      sharpDrops24h: events.filter((e) => e.eventType === 'SHARP_DROP_24H').length,
      hotSizeRestocks: events.filter((e) => e.eventType === 'HOT_SIZE_RESTOCK').length,
      newDropDeals: events.filter((e) => e.eventType === 'NEW_DROP_DEAL').length,
      p0CriticalCount: events.filter((e) => e.priority === 'P0_CRITICAL').length,
      p1HighCount: events.filter((e) => e.priority === 'P1_HIGH').length,
      sniperQueueCount: sniperQueue.length,
    };

    return {
      generatedAt: nowIso,
      summary,
      events,
      sniperQueue,
      nextState: {
        version: 1,
        updatedAt: nowIso,
        updatedMs: nowMs,
        offers: nextOffers,
      },
    };
  }

  /**
   * Trwały magazyn snapshotów cenowych i rozmiarowych (atomowy zapis JSON).
   */
  class PriceSnapshotStore {
    constructor(filePath = DEFAULT_CONFIG.snapshotFile) {
      this.filePath = filePath;
      this.state = { version: 1, updatedAt: null, updatedMs: 0, offers: {} };
      this.load();
    }

    load() {
      if (!fs || !this.filePath) return this.state;
      try {
        if (fs.existsSync(this.filePath)) {
          const parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf8'));
          if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
            this.state = {
              version: parsed.version || 1,
              updatedAt: parsed.updatedAt || null,
              updatedMs: Number.isFinite(Number(parsed.updatedMs)) ? Number(parsed.updatedMs) : 0,
              offers: parsed.offers && typeof parsed.offers === 'object' && !Array.isArray(parsed.offers) ? parsed.offers : {},
            };
          } else {
            throw new Error('Snapshot JSON root is not an object');
          }
        }
      } catch (err) {
        try {
          if (fs.existsSync(this.filePath)) {
            const quarantine = `${this.filePath}.corrupt.${Date.now()}`;
            fs.copyFileSync(this.filePath, quarantine);
            if (typeof process !== 'undefined' && process.stderr) {
              process.stderr.write(`[price_diff_tracker] Corrupt snapshot quarantined to ${quarantine}: ${err && err.message ? err.message : err}\n`);
            }
          }
        } catch { /* ignore quarantine error */ }
        this.state = { version: 1, updatedAt: null, updatedMs: 0, offers: {} };
      }
      return this.state;
    }

    processScan(currentOffers, opts = {}) {
      const result = diffSnapshots(currentOffers, this.state, opts);
      this.state = result.nextState;
      return result;
    }

    save() {
      if (!fs || !path || !this.filePath) return;
      const dir = path.dirname(this.filePath);
      fs.mkdirSync(dir, { recursive: true });
      const payload = `${JSON.stringify(this.state, null, 2)}\n`;
      const tmp = `${this.filePath}.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2, 8)}.tmp`;
      let fd = null;
      try {
        fd = fs.openSync(tmp, 'w', 0o644);
        fs.writeSync(fd, payload, null, 'utf8');
        fs.fsyncSync(fd);
        fs.closeSync(fd);
        fd = null;
        fs.renameSync(tmp, this.filePath);
      } catch (err) {
        if (fd !== null) {
          try { fs.closeSync(fd); } catch { /* ignore */ }
        }
        try { if (fs.existsSync(tmp)) fs.unlinkSync(tmp); } catch { /* ignore */ }
        throw err;
      }
    }
  }

  return {
    DEFAULT_CONFIG,
    PRIORITY_RANK,
    parseSizeEuNumber,
    canonicalSizeToken,
    isHotSize,
    offerKey,
    loadBenchmarks,
    matchBenchmark,
    diffSnapshots,
    PriceSnapshotStore,
  };
});

// Tryb CLI (Node.js):
// node scripts/price_diff_tracker.js --input data/multistore_deals.json --snapshots data/price_snapshots.json [--save]
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const fs = require('node:fs');
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const inputPath = get('--input');
  if (!inputPath) {
    console.log(
      'Użycie: node scripts/price_diff_tracker.js --input <offers.json> [--snapshots data/price_snapshots.json] [--benchmarks data/resell_benchmarks.json] [--save] [--mark-missing-oos]'
    );
    process.exit(0);
  }
  const snapshotsPath = get('--snapshots', api.DEFAULT_CONFIG.snapshotFile);
  const benchmarksPath = get('--benchmarks', api.DEFAULT_CONFIG.benchmarksFile);
  const saveFlag = args.includes('--save');
  const markMissingOos = args.includes('--mark-missing-oos');

  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  } catch (err) {
    console.error(`[price_diff_tracker] Failed to read/parse --input ${inputPath}: ${err.message}`);
    process.exit(1);
  }
  const offers = Array.isArray(raw) ? raw : (raw && typeof raw === 'object' ? (raw.offers || raw.deals || raw.arbitrage || []) : []);
  const store = new api.PriceSnapshotStore(snapshotsPath);
  const res = store.processScan(offers, {
    benchmarks: api.loadBenchmarks(benchmarksPath),
    markMissingAsOutOfStock: markMissingOos,
  });
  if (saveFlag) {
    store.save();
  }
  console.log(JSON.stringify({
    generatedAt: res.generatedAt,
    summary: res.summary,
    events: res.events,
    sniperQueue: res.sniperQueue,
  }, null, 2));
}

#!/usr/bin/env node
/**
 * Perelki Wave 5 — One-Click Resell Quick-Flip Live Evaluator (`scripts/quick_flip_evaluator.js`).
 *
 * Łączy wszystkie silniki analityczne projektu w jedną błyskawiczną kartę decyzji:
 *   **KUP / NEGOCJUJ / OMIŃ**
 *
 * Dla dowolnej oferty (Vinted, OLX, Allegro Lokalnie, eobuwie, BSTN, END, Footpatrol, size?, itd.)
 * wylicza w jednym kroku:
 *   1. Pełny koszt lądowania w Polsce (PLN/EUR/GBP + wysyłka + cło/VAT/agencja celna UK DDU vs 0% cła UE).
 *   2. Płynność rozmiaru EU / odzieży (HOT / MID / BRICK) z szacowanym czasem sprzedaży.
 *   3. Próg Break-Even & Target Buy Price z bazy Top 50 (`data/resell_benchmarks.json`) lub z ręcznej ceny rynku.
 *   4. Dokładny Net Profit PLN & ROI % na WSZYSTKICH 6 platformach (Vinted, OLX, Allegro Lokalnie, StockX, GOAT, Klekt).
 *   5. Wieloczynnikowy skan Anti-Fake (0–100, blokada replik/scamu/niezgodnego SKU/anomalii cenowych P2P).
 *   6. Konkretną kwotę kontroferty (`suggestedOfferPln`) przy werdykcie NEGOCJUJ.
 *
 * Zero zewnętrznych zależności npm (Node.js CommonJS + UMD `globalThis.PerelkiQuickFlip` + CLI).
 */
'use strict';

(function (root, factory) {
  let platformFees = null;
  let antifake = null;
  let importCalc = null;
  let brandSizeMatrix = null;
  if (typeof require === 'function') {
    try { platformFees = require('./platform_fees.js'); } catch { platformFees = null; }
    try { antifake = require('./antifake_detector.js'); } catch { antifake = null; }
    try { importCalc = require('./import_cost_calc.js'); } catch { importCalc = null; }
    try { brandSizeMatrix = require('./brand_size_matrix.js'); } catch { brandSizeMatrix = null; }
  } else if (root) {
    platformFees = root.PerelkiPlatformFees || null;
    antifake = root.PerelkiAntiFake || null;
    importCalc = root.PerelkiImportCalc || null;
    brandSizeMatrix = root.PerelkiBrandSizeMatrix || null;
  }
  const api = factory(platformFees, antifake, importCalc, brandSizeMatrix);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiQuickFlip = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (platformFees, antifake, importCalc, brandSizeMatrix) {
  const TIER_TARGETS = {
    HOT: { minProfitPln: 70, minRoiPct: 25, estDaysDefault: 5, labelPl: 'HOT (szybka rotacja)' },
    MID: { minProfitPln: 80, minRoiPct: 30, estDaysDefault: 14, labelPl: 'MID (umiarkowana rotacja)' },
    BRICK: { minProfitPln: 95, minRoiPct: 40, estDaysDefault: 50, labelPl: 'BRICK (wolna rotacja — wymaga głębokiej przeceny)' },
  };

  // Mapowanie hostów z URL oferty na znane profile sklepów / platform P2P
  const HOST_TO_SOURCE = [
    { match: 'vinted.', store: 'vinted', platform: 'vinted', isP2P: true, defaultCurrency: 'PLN' },
    { match: 'olx.', store: 'olx', platform: 'olx', isP2P: true, defaultCurrency: 'PLN' },
    { match: 'allegrolokalnie.', store: 'allegro_lokalnie', platform: 'allegro_lokalnie', isP2P: true, defaultCurrency: 'PLN' },
    { match: 'footpatrol.', store: 'footpatrol_uk', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'GBP' },
    { match: 'size.co.uk', store: 'size_uk', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'GBP' },
    { match: 'offspring.co.uk', store: 'offspring_uk', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'GBP' },
    { match: 'endclothing.com', store: 'end_clothing_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'bstn.com', store: 'bstn_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'sneakersnstuff.com', store: 'sns_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'sivasdescalzo.com', store: 'svd_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'asphaltgold.com', store: 'asphaltgold_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'solebox.com', store: 'solebox_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'afew-store.com', store: 'afew_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: '43einhalb.com', store: 'einhalb43_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'overkillshop.com', store: 'overkill_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'nakedcph.com', store: 'naked_cph_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'eu.kith.com', store: 'kith_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'courir.com', store: 'courir_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'footshop.eu', store: 'footshop_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'queens.global', store: 'queens_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'sneakerbaas.com', store: 'sneakerbaas_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'shinzo.paris', store: 'shinzo_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'slamjam.com', store: 'slamjam_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'footlocker.', store: 'footlocker_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'asos.com', store: 'asos_eu', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'EUR' },
    { match: 'eobuwie.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'modivo.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'sizeer.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'jdsports.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'zalando-lounge.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'zalando.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'nike.com', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'adidas.', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'prm.com', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'ws2.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'worldbox.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'distance.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'sportano.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'intersport.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'halfprice.eu', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'skstore.eu', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'ataf.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'warsawsneakerstore.com', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'chmielna20.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'runcolors.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'basketzone.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
    { match: 'footshop.pl', store: 'pl_domestic', platform: 'authorized_retail', isP2P: false, defaultCurrency: 'PLN' },
  ];

  const P2P_SET = new Set(['vinted', 'olx', 'allegro_lokalnie', 'p2p']);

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

  function extractHost(urlStr) {
    const raw = String(urlStr || '').trim().toLowerCase();
    if (!raw) return '';
    try {
      const u = raw.includes('://') ? new URL(raw) : new URL(`https://${raw}`);
      return u.hostname.replace(/^www\./, '');
    } catch {
      return raw.replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0];
    }
  }

  function resolveSourceContext(input) {
    const host = extractHost(input.url || input.domain || '');
    const explicitSource = String(input.source || input.store || input.platform || '').trim().toLowerCase();
    const explicitCur = String(input.currency || '').trim().toUpperCase();

    let matchedHost = null;
    if (host) {
      matchedHost = HOST_TO_SOURCE.find((h) => host === h.match || host.includes(h.match)) || null;
      // END. Clothing UK (/gb/) w GBP -> UK_DDU, END. EU (/eu/) w EUR -> UK_DDP
      if (matchedHost && matchedHost.store === 'end_clothing_eu') {
        const uLow = String(input.url || '').toLowerCase();
        if (explicitCur === 'GBP' || uLow.includes('/gb/') || uLow.includes('/uk/')) {
          matchedHost = { ...matchedHost, store: 'end_clothing_uk', defaultCurrency: 'GBP' };
        }
      }
    }

    const isExplicitP2P = P2P_SET.has(explicitSource);
    const storeId = explicitSource && !isExplicitP2P
      ? explicitSource
      : (matchedHost ? matchedHost.store : (isExplicitP2P ? explicitSource : (explicitCur === 'GBP' ? 'footpatrol_uk' : (explicitCur === 'EUR' ? 'bstn_eu' : 'pl_domestic'))));

    const isP2P = isExplicitP2P || Boolean(matchedHost && matchedHost.isP2P && !explicitSource);
    const antiFakePlatform = isP2P
      ? (isExplicitP2P ? explicitSource : matchedHost.platform)
      : 'authorized_retail';

    const currency = explicitCur || (matchedHost ? matchedHost.defaultCurrency : (
      importCalc && importCalc.resolveStoreProfile(storeId)
        ? importCalc.resolveStoreProfile(storeId).currency
        : 'PLN'
    ));

    return {
      host,
      storeId: isP2P ? 'pl_domestic' : storeId,
      displaySource: input.sourceName || (matchedHost ? matchedHost.store : (explicitSource || host || 'Sklep własny')),
      isP2P,
      antiFakePlatform,
      currency,
    };
  }

  /**
   * Klasyfikuje rozmiar (EU, US, UK, CM, JP, ułamki 1/3 i 2/3, WMNS, GS/Youth lub odzież)
   * z wykorzystaniem brand-specific matrycy rozmiarówek (`brand_size_matrix.js`).
   */
  function classifySizeLiquidity(sizeRaw, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const { gender = 'u', category = 'footwear', brand = '', sku = '', title = '' } = safeOpts;

    if (brandSizeMatrix && typeof brandSizeMatrix.classifyBrandSizeLiquidity === 'function') {
      const bmRes = brandSizeMatrix.classifyBrandSizeLiquidity(sizeRaw, {
        gender,
        category,
        brand,
        sku,
        title,
      });
      return {
        sizeNormalized: bmRes.sizeNormalized,
        sizeEuNum: bmRes.sizeEuNum,
        tier: bmRes.tier,
        liquidityCode: bmRes.liquidityCode,
        isYouthGS: bmRes.isYouthGS,
        brand: bmRes.brand,
        brandLabel: bmRes.brandLabel,
        gender: bmRes.gender,
        labelPl: bmRes.labelPl,
        estSellDays: bmRes.estSellDays,
        conversion: bmRes.conversion,
        warningsPl: bmRes.warningsPl || [],
      };
    }

    const raw = String(sizeRaw || '')
      .replace(/⅓/g, ' 1/3')
      .replace(/⅔/g, ' 2/3')
      .replace(/½/g, '.5')
      .replace(/,/g, '.')
      .replace(/^(?:EU|EUR|FR)\s*/i, '')
      .replace(/\s+/g, ' ')
      .trim()
      .toUpperCase();

    if (!raw) {
      return { sizeNormalized: '', sizeEuNum: null, tier: 'MID', liquidityCode: 'MID', isYouthGS: false, labelPl: TIER_TARGETS.MID.labelPl, estSellDays: 14, warningsPl: [] };
    }

    if (category === 'apparel' || /^(?:XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$/.test(raw)) {
      let tier = 'BRICK';
      if (['M', 'L', 'XL'].includes(raw)) tier = 'HOT';
      else if (['S', 'XXL', '2XL'].includes(raw)) tier = 'MID';
      return { sizeNormalized: raw, sizeEuNum: null, tier, liquidityCode: tier, isYouthGS: false, labelPl: TIER_TARGETS[tier].labelPl, estSellDays: TIER_TARGETS[tier].estDaysDefault, warningsPl: [] };
    }

    let eu = null;
    const mFrac = raw.match(/^(\d{2})\s+([12])\/3$/);
    if (mFrac) {
      eu = Number(mFrac[1]) + Number(mFrac[2]) / 3;
    } else {
      const mNum = raw.match(/^(\d{2}(?:\.\d)?)$/);
      if (mNum) eu = Number(mNum[1]);
    }

    if (eu === null) {
      return { sizeNormalized: raw, sizeEuNum: null, tier: 'MID', liquidityCode: 'MID', isYouthGS: false, labelPl: TIER_TARGETS.MID.labelPl, estSellDays: 14, warningsPl: [] };
    }

    const g = String(gender || 'u').toLowerCase();
    let tier = 'BRICK';
    if (g === 'w') {
      if (eu >= 37.5 - 1e-6 && eu <= 40.7) tier = 'HOT';
      else if ((eu >= 36.5 - 1e-6 && eu < 37.5) || (eu > 40.7 && eu <= 42.1)) tier = 'MID';
    } else if (g === 'm') {
      if (eu >= 42.0 - 1e-6 && eu <= 45.4) tier = 'HOT';
      else if ((eu >= 40.0 - 1e-6 && eu < 42.0) || (eu > 45.4 && eu <= 46.7)) tier = 'MID';
    } else {
      if ((eu >= 37.5 - 1e-6 && eu <= 40.7) || (eu >= 42.0 - 1e-6 && eu <= 45.4)) tier = 'HOT';
      else if ((eu >= 36.5 - 1e-6 && eu < 37.5) || (eu > 40.7 && eu < 42.0) || (eu > 45.4 && eu <= 46.7)) tier = 'MID';
    }

    return {
      sizeNormalized: raw,
      sizeEuNum: r2(eu),
      tier,
      liquidityCode: tier,
      isYouthGS: false,
      labelPl: TIER_TARGETS[tier].labelPl,
      estSellDays: TIER_TARGETS[tier].estDaysDefault,
      warningsPl: [],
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

  let _cachedBenchmarks = null;
  function getBenchmarks(opts) {
    if (opts && opts.benchmarks !== undefined) return opts.benchmarks;
    if (_cachedBenchmarks) return _cachedBenchmarks;
    if (platformFees && typeof platformFees.loadBenchmarks === 'function') {
      _cachedBenchmarks = platformFees.loadBenchmarks();
    }
    return _cachedBenchmarks;
  }

  /**
   * Główna funkcja oceny 1-klikowej (Quick-Flip Live Evaluator).
   * Zwraca kompletną kartę decyzji: KUP / NEGOCJUJ / OMIŃ.
   */
  function evaluateQuickFlip(rawInput = {}, rawOpts = {}) {
    const input = rawInput && typeof rawInput === 'object' ? rawInput : {};
    const opts = rawOpts && typeof rawOpts === 'object' ? rawOpts : {};
    const src = resolveSourceContext(input);
    const benchmarks = getBenchmarks(opts);

    const priceNative = Math.max(0, num(input.price ?? input.buyPrice ?? input.priceNative, 0));
    const title = String(input.title || '').replace(/\0/g, '').trim();
    const description = String(input.description || '').replace(/\0/g, '').trim();
    const explicitSku = String(input.sku || input.styleCode || '').replace(/\0/g, '').trim().toUpperCase();
    const extractedSku = explicitSku || (antifake ? antifake.extractSkuFromText(`${title} ${description}`) : '');
    const condition = String(input.condition || 'DS').toUpperCase();
    const taxMode = String(input.taxMode || opts.taxMode || 'ryczalt_3');

    // 1. Wyszukanie modelu w bazie Top 50 (data/resell_benchmarks.json)
    let benchMatch = null;
    if (benchmarks && platformFees && typeof platformFees.findBenchmark === 'function') {
      benchMatch = platformFees.findBenchmark(benchmarks, {
        sku: extractedSku,
        title,
        brand: input.brand || '',
      });
    }
    const benchEntry = benchMatch ? benchMatch.entry : null;

    const categoryRaw = String(input.category || (benchEntry ? benchEntry.category : '') || '').toLowerCase();
    const resellCategory = categoryRaw === 'apparel' ? 'apparel' : 'footwear';
    const importCategory = categoryRaw || 'footwear';
    const resolvedBrand = String(input.brand || (benchEntry ? benchEntry.brand : '') || '');
    const gender = String(input.gender || (benchEntry ? benchEntry.gender : '') || (/\b(women|wmns|damski|\(w\))\b/i.test(title) ? 'w' : 'u')).toLowerCase();

    // 2. Płynność i konwersja rozmiaru per marka (HOT / MID / BRICK / YOUTH_GS)
    const sizeInfo = classifySizeLiquidity(input.size ?? input.sizeEU ?? input.size_eu, {
      gender,
      category: resellCategory,
      brand: resolvedBrand,
      sku: extractedSku,
      title,
    });
    const benchTier = benchEntry && benchEntry.sizes ? benchEntry.sizes[sizeInfo.tier] : null;
    if (benchTier && benchTier.est_sell_days && !sizeInfo.isYouthGS) {
      sizeInfo.estSellDays = benchTier.est_sell_days;
    }

    // 3. Koszt importu / lądowania w Polsce (PLN/EUR/GBP + cło UK >150 EUR + 23% VAT + agencja)
    const importOpts = {
      store: src.storeId,
      currency: src.currency,
      priceNative,
      category: importCategory,
      shippingNative: input.shippingNative != null ? input.shippingNative : (src.isP2P ? num(input.shippingPln ?? 12, 12) : undefined),
      ddpIncluded: input.ddpIncluded,
      isVatPayerJdg: Boolean(input.isVatPayerJdg),
      ukVatRemovedAtCheckout: Boolean(input.ukVatRemovedAtCheckout),
      cardFxSpreadPct: input.cardFxSpreadPct,
      fxRates: opts.fxRates,
    };
    let importCost = null;
    let unsupportedCurrencyError = '';
    if (importCalc) {
      try {
        importCost = importCalc.calculateImportCost(importOpts);
      } catch (err) {
        unsupportedCurrencyError = String(err && err.message ? err.message : err);
      }
    }
    if (!importCost) {
      const fx = src.currency === 'GBP' ? 5.05 : (src.currency === 'EUR' ? 4.30 : (src.currency === 'USD' ? 4.00 : 1.0));
      importCost = {
        storeId: src.storeId,
        storeName: src.displaySource,
        zone: src.currency === 'PLN' ? 'PL' : 'EU',
        currency: src.currency,
        fxRate: fx,
        goodsPln: r2(priceNative * fx),
        shippingPln: src.isP2P ? num(input.shippingPln ?? 12, 12) : 0,
        customsDutyPln: 0,
        importVatPln: 0,
        courierClearanceFeePln: 0,
        totalImportExtrasPln: 0,
        effectiveLandedCostPln: r2(priceNative * fx),
        warningPl: unsupportedCurrencyError ? `Nieobsługiwana waluta (${src.currency}) — przelicz cenę na PLN / EUR / GBP / USD.` : '',
      };
    }

    // 4. Szacowana cena rynkowa odsprzedaży (ręczna lub z resell_benchmarks.json per rozmiar HOT/MID/BRICK)
    const manualResalePln = num(input.resalePricePln ?? input.marketMedianPln ?? input.salePricePln, 0);
    const benchResalePln = benchTier ? num(benchTier.market_resale_pln, 0) : 0;
    const marketResalePln = manualResalePln > 0 ? r2(manualResalePln) : r2(benchResalePln);
    const marketSource = manualResalePln > 0
      ? 'manual'
      : (benchResalePln > 0 ? `benchmark:${benchEntry.id}:${sizeInfo.tier}` : 'none');

    // 5. Kalkulacja Net Profit & ROI na WSZYSTKICH 6 platformach resellu PL/EU
    const returnRiskOrigin = input.returnRiskOrigin || (src.isP2P ? 'local' : (importCost.zone === 'PL' ? 'pl' : (importCost.zone === 'EU' ? 'de_cz' : 'eu')));
    const tierReq = TIER_TARGETS[sizeInfo.tier] || TIER_TARGETS.MID;

    let platformComparison = null;
    let bestPlatform = null;
    let dynamicThresholds = null;

    if (platformFees && marketResalePln > 0) {
      platformComparison = platformFees.compareAllPlatforms({
        buyPricePln: importCost.effectiveLandedCostPln,
        inboundShippingPln: 0, // już uwzględnione w effectiveLandedCostPln
        buyCurrency: 'PLN',
        salePricePln: marketResalePln,
        platformPrices: input.platformPrices,
        category: resellCategory,
        condition,
        taxMode,
        returnRiskOrigin,
        stockxLevel: num(input.stockxLevel, 1),
        goatSellerRating: num(input.goatSellerRating, 95),
      });
      bestPlatform = platformComparison.ranked[0] || null;
      if (bestPlatform) {
        dynamicThresholds = platformFees.solveBuyThresholds(bestPlatform.platform, {
          salePricePln: bestPlatform.gross_sale_pln,
          category: resellCategory,
          condition,
          taxMode,
          returnRiskOrigin,
          stockxLevel: num(input.stockxLevel, 1),
          goatSellerRating: num(input.goatSellerRating, 95),
          targetProfitPln: tierReq.minProfitPln,
          targetRoiPct: tierReq.minRoiPct,
        });
      }
    }

    const breakEvenBuyPln = dynamicThresholds
      ? dynamicThresholds.break_even_buy_pln
      : (benchTier ? benchTier.break_even_buy_pln : 0);
    const targetBuyPln = dynamicThresholds
      ? dynamicThresholds.target_buy_pln
      : (benchTier ? benchTier.target_buy_pln : 0);

    // 6. Skan Anti-Fake (pełny dla P2P: Vinted/OLX/Allegro Lokalnie; brak fałszywych kar dla autoryzowanych sklepów)
    const antiFakeReport = antifake
      ? antifake.analyzeListing(
          {
            title: title || (benchEntry ? `${benchEntry.brand} ${benchEntry.model} ${benchEntry.colorway}` : ''),
            description,
            brand: input.brand || (benchEntry ? benchEntry.brand : ''),
            sku: extractedSku,
            price_pln: importCost.goodsPln,
            market_median_pln: marketResalePln || undefined,
            size: sizeInfo.sizeNormalized,
            size_tier: sizeInfo.tier,
            condition,
            platform: src.antiFakePlatform,
            url: input.url || '',
            seller: input.seller,
            photos: input.photos,
          },
          { benchmarks }
        )
      : { risk_score: 0, verdict: 'SAFE', is_blocked: false, flags: [], recommended_checks: [], summary_pl: '' };

    // 7. Silnik karty decyzji: KUP / NEGOCJUJ / OMIŃ
    const landedPln = importCost.effectiveLandedCostPln;
    const netProfitPln = bestPlatform ? bestPlatform.net_profit_pln : 0;
    const roiPct = bestPlatform ? bestPlatform.roi_pct : 0;

    // Oblicz sugerowaną cenę zakupu produktu (bez kosztów dostawy/importu) potrzebną do osiągnięcia targetBuyPln
    const nonGoodsOverheadPln = r2(Math.max(0, landedPln - importCost.goodsPln));
    const suggestedOfferPln = targetBuyPln > 0 ? Math.max(1, Math.floor(targetBuyPln - nonGoodsOverheadPln)) : 0;

    let decision = 'OMIŃ';
    let decisionCode = 'SKIP';
    let color = 'red';
    let reasonCode = 'ABOVE_BREAK_EVEN';
    const reasonsPl = [];

    if (antiFakeReport.is_blocked) {
      decision = 'OMIŃ';
      decisionCode = 'SKIP';
      color = 'red';
      reasonCode = 'ANTIFAKE_BLOCKED';
      reasonsPl.push(`Blokada Anti-Fake (${antiFakeReport.risk_score}/100, ${antiFakeReport.verdict}): wykryto krytyczne sygnały podróbki, repliki lub niespójnego SKU.`);
    } else if (unsupportedCurrencyError) {
      decision = 'OMIŃ';
      decisionCode = 'SKIP';
      color = 'red';
      reasonCode = 'UNSUPPORTED_CURRENCY';
      reasonsPl.push(`Nieobsługiwana waluta (${src.currency}): przelicz kwotę na PLN, EUR, GBP lub USD przed oceną opłacalności.`);
    } else if (sizeInfo.isYouthGS && manualResalePln <= 0) {
      decision = 'OMIŃ';
      decisionCode = 'SKIP';
      color = 'red';
      reasonCode = 'GS_YOUTH_TRAP';
      reasonsPl.push(`Pułapka rozmiarówki GS / Youth (${sizeInfo.conversion && sizeInfo.conversion.usLabel ? sizeInfo.conversion.usLabel : sizeInfo.sizeNormalized} • EU ${sizeInfo.sizeNormalized || '?'}): nie wyceniaj GS po cenach dorosłego modelu! Wpisz ręcznie realną cenę odsprzedaży GS jeśli chcesz przeliczyć marżę.`);
    } else if (marketResalePln <= 0 || !bestPlatform) {
      decision = 'OMIŃ';
      decisionCode = 'SKIP';
      color = 'red';
      reasonCode = 'MISSING_MARKET_PRICE';
      reasonsPl.push('Brak ceny odniesienia dla tego modelu w bazie Top 50 — wpisz szacowaną cenę sprzedaży lub sprawdź linki StockX / Vinted.');
    } else if (netProfitPln >= tierReq.minProfitPln && roiPct >= tierReq.minRoiPct && landedPln <= (breakEvenBuyPln || Infinity)) {
      decision = 'KUP';
      decisionCode = 'BUY';
      color = 'green';
      reasonCode = antiFakeReport.verdict === 'CAUTION' ? 'BUY_WITH_LC' : 'STRONG_BUY';
      reasonsPl.push(
        `Spełnia próg ${sizeInfo.tier}: realny zysk +${netProfitPln} zł (ROI ${roiPct}%) na ${bestPlatform.platform_label}, czas obrotu ~${sizeInfo.estSellDays} dni.`
      );
      if (antiFakeReport.verdict === 'CAUTION') {
        reasonsPl.push(`Uwaga Anti-Fake (${antiFakeReport.risk_score}/100): przed płatnością zrób szybki Legit Check (${antiFakeReport.recommended_checks[0] || 'metka + pudełko'}).`);
      }
    } else if (netProfitPln > 0) {
      // Poniżej Break-Even (zysk > 0), ale marża za cienka albo rozmiar BRICK wymaga głębszego rabatu -> NEGOCJUJ!
      decision = 'NEGOCJUJ';
      decisionCode = 'NEGOTIATE';
      color = 'yellow';
      reasonCode = sizeInfo.tier === 'BRICK' ? 'BRICK_NEEDS_DISCOUNT' : 'THIN_MARGIN';
      reasonsPl.push(
        `Zysk +${netProfitPln} zł (ROI ${roiPct}%) jest poniżej celu dla rozmiaru ${sizeInfo.tier} (min. +${tierReq.minProfitPln} zł i ${tierReq.minRoiPct}% ROI).`
      );
      if (suggestedOfferPln > 0 && suggestedOfferPln < importCost.goodsPln) {
        reasonsPl.push(`Zaproponuj max ${suggestedOfferPln} zł (łącznie ≤ ${targetBuyPln} zł z wysyłką), aby wejść w strefę KUP.`);
      }
    } else {
      // Strata (powyżej Break-Even): sprawdź, czy na P2P wystarczy realistyczna negocjacja ≤20%, czy twardo OMIŃ
      const overTargetPct = targetBuyPln > 0 ? ((landedPln - targetBuyPln) / landedPln) * 100 : 100;
      const ukCustomsKilled = importCost.isNonEuDdu && importCost.totalImportExtrasPln > 0 &&
        (importCost.goodsPln + importCost.shippingPln) <= breakEvenBuyPln && landedPln > breakEvenBuyPln;

      if (src.isP2P && suggestedOfferPln > 0 && overTargetPct <= 22) {
        decision = 'NEGOCJUJ';
        decisionCode = 'NEGOTIATE';
        color = 'yellow';
        reasonCode = 'P2P_NEGOTIABLE_TO_TARGET';
        reasonsPl.push(`Obecna cena (${landedPln} zł) przekracza próg opłacalności (${breakEvenBuyPln} zł), ale mieści się w zasięgu negocjacji na ${src.displaySource}.`);
        reasonsPl.push(`Zaproponuj ${suggestedOfferPln} zł — przy tej cenie osiągniesz docelowe +${tierReq.minProfitPln} zł i ≥${tierReq.minRoiPct}% ROI.`);
      } else {
        decision = 'OMIŃ';
        decisionCode = 'SKIP';
        color = 'red';
        reasonCode = ukCustomsKilled ? 'UK_CUSTOMS_KILLED_MARGIN' : 'ABOVE_BREAK_EVEN';
        if (ukCustomsKilled) {
          reasonsPl.push(
            `Cło i VAT z UK (+${importCost.totalImportExtrasPln} zł) zabiły marżę — pełny koszt lądowania ${landedPln} zł przekracza Break-Even ${breakEvenBuyPln} zł!`
          );
        } else {
          reasonsPl.push(
            `Koszt całkowity ${landedPln} zł przekracza Break-Even ${breakEvenBuyPln} zł (szac. wynik ${netProfitPln} zł, ROI ${roiPct}%).`
          );
        }
      }
    }

    if (Array.isArray(sizeInfo.warningsPl) && sizeInfo.warningsPl.length) {
      for (const w of sizeInfo.warningsPl) {
        if (!reasonsPl.includes(w)) reasonsPl.push(w);
      }
    }

    // Złożony Quick-Flip Score (0–100)
    let quickScore = 0;
    if (!antiFakeReport.is_blocked && !(sizeInfo.isYouthGS && manualResalePln <= 0) && marketResalePln > 0 && bestPlatform) {
      const profitPts = clamp((netProfitPln / 200) * 35, 0, 35);
      const roiPts = clamp((roiPct / 50) * 30, 0, 30);
      const sizePts = sizeInfo.tier === 'HOT' ? 20 : (sizeInfo.tier === 'MID' ? 12 : 3);
      const safePts = clamp(((100 - antiFakeReport.risk_score) / 100) * 15, 0, 15);
      quickScore = Math.round(clamp(profitPts + roiPts + sizePts + safePts, 0, 100));
    }

    const displayTitle = title || (benchEntry ? `${benchEntry.brand} ${benchEntry.model} (${benchEntry.colorway})` : (extractedSku || 'Oferta resell'));
    const headlinePl = `${decision} [${quickScore}/100] • ${displayTitle} • Koszt ${landedPln} zł → ${bestPlatform ? `${bestPlatform.platform_label} ${netProfitPln >= 0 ? '+' : ''}${netProfitPln} zł (${roiPct}% ROI)` : 'brak wyceny'} • Rozmiar ${sizeInfo.tier}`;

    return {
      decision,
      decisionCode,
      color,
      reasonCode,
      quickScore,
      cautionRequired: antiFakeReport.verdict === 'CAUTION',
      headlinePl,
      reasonsPl,
      suggestedOfferPln: decision === 'NEGOCJUJ' ? suggestedOfferPln : null,
      input: {
        title: displayTitle,
        sku: extractedSku || null,
        brand: input.brand || (benchEntry ? benchEntry.brand : ''),
        priceNative,
        currency: src.currency,
        source: src.displaySource,
        isP2P: src.isP2P,
        url: input.url || '',
        condition,
        taxMode,
      },
      sizeLiquidity: sizeInfo,
      importCost,
      benchmark: benchEntry ? {
        id: benchEntry.id,
        brand: benchEntry.brand,
        model: benchEntry.model,
        colorway: benchEntry.colorway,
        sku: benchEntry.sku,
        matchType: benchMatch.match_type,
        demandTier: benchEntry.demand_tier,
        fakeRiskLevel: benchEntry.fake_risk_level,
        marketResalePln: benchTier ? benchTier.market_resale_pln : null,
        breakEvenBuyPln: benchTier ? benchTier.break_even_buy_pln : null,
        targetBuyPln: benchTier ? benchTier.target_buy_pln : null,
      } : null,
      thresholds: {
        marketResalePln,
        marketSource,
        breakEvenBuyPln,
        targetBuyPln,
        marginBelowBreakEvenPln: breakEvenBuyPln > 0 ? r2(breakEvenBuyPln - landedPln) : null,
        marginBelowTargetPln: targetBuyPln > 0 ? r2(targetBuyPln - landedPln) : null,
      },
      bestPlatform: bestPlatform ? {
        platform: bestPlatform.platform,
        platformLabel: bestPlatform.platform_label,
        netProfitPln: bestPlatform.net_profit_pln,
        roiPct: bestPlatform.roi_pct,
        effectiveSalePln: bestPlatform.effective_sale_pln,
        totalSellingCostsPln: bestPlatform.total_selling_costs_pln,
        taxPln: bestPlatform.tax_pln,
      } : null,
      allPlatforms: platformComparison ? platformComparison.ranked : [],
      ineligiblePlatforms: platformComparison ? platformComparison.ineligible : [],
      antiFake: {
        riskScore: antiFakeReport.risk_score,
        verdict: antiFakeReport.verdict,
        isBlocked: antiFakeReport.is_blocked,
        flags: antiFakeReport.flags,
        recommendedChecks: antiFakeReport.recommended_checks,
        summaryPl: antiFakeReport.summary_pl,
      },
      lookupLinks: buildLookupLinks(extractedSku, input.brand || (benchEntry ? benchEntry.brand : ''), displayTitle),
    };
  }

  return {
    TIER_TARGETS,
    HOST_TO_SOURCE,
    resolveSourceContext,
    classifySizeLiquidity,
    buildLookupLinks,
    evaluateQuickFlip,
  };
});

// Tryb CLI (Node.js):
// node scripts/quick_flip_evaluator.js --price 135 --currency GBP --source footpatrol_uk --sku DH6927-111 --size 43
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const price = Number(get('--price', 0));
  if (!price) {
    console.log('Użycie: node scripts/quick_flip_evaluator.js --price <kwota> [--currency PLN|EUR|GBP] [--source vinted|olx|bstn_eu|footpatrol_uk|end_clothing_eu|...] [--sku <SKU>] [--size <EU>] [--title "<tytuł>"] [--resale <PLN>]');
    process.exit(0);
  }
  const res = api.evaluateQuickFlip({
    price,
    currency: get('--currency', ''),
    source: get('--source', ''),
    sku: get('--sku', ''),
    size: get('--size', ''),
    title: get('--title', ''),
    description: get('--desc', ''),
    url: get('--url', ''),
    condition: get('--condition', 'DS'),
    taxMode: get('--tax', 'ryczalt_3'),
    resalePricePln: Number(get('--resale', 0)) || undefined,
  });
  console.log(JSON.stringify(res, null, 2));
}

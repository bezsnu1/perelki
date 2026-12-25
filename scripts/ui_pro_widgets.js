#!/usr/bin/env node
/**
 * Perelki Pro Command Center — Reusable UI Widgets & Sniper Enrichment
 * (`scripts/ui_pro_widgets.js`).
 *
 * Moduł UMD (`globalThis.PerelkiUiProWidgets`) bez żadnych zależności npm.
 * Działa w Node.js (`require('./scripts/ui_pro_widgets.js')`) oraz 100% offline w przeglądarce.
 *
 * Eksportuje:
 *   1. `STORE_BRAND_COVERAGE` — pokrycie 6 marek resellu dla wszystkich 43 sklepów PL/EU.
 *   2. `computeSniperCardEnrichment(deal, { benchmarks })` — pigułka Hold-vs-Flip,
 *      mapa rozmiarów EU/US/UK/CM oraz status cła/importu UK/EU.
 *   3. `mountCapitalAllocator(containerEl, { deals, benchmarks, defaultBudget, defaultStrategy })`
 *      — interaktywny Alokator Kapitału Knapsack 0-1 (live feed lub symulacja 18 okazji z Top 150 SKU).
 *   4. `mountNdg2026Bar(containerEl, { portfolioItems, year })` — pasek limitu NDG 2026
 *      (10 813,50 zł / kwartał) z progami 70%/85%/95%/100%, licznikiem DAC7 i symulatorem.
 *   5. `mountStoreCoverageMatrix(containerEl, { storeCatalog, onCopyCommand })` — filtrowalna
 *      macierz wszystkich 43 sklepów PL/EU (Marka, Tier 1/2/3, Warstwa) + 1-klik komenda Tier 1.
 *   6. `mountWatchlist150(containerEl, { benchmarks, onSelectSku })` — wyszukiwalna Watchlista Top 150 SKU.
 */
'use strict';

(function (root, factory) {
  function resolveDeps() {
    let capitalAllocator = null;
    let holdAdvisor = null;
    let brandSizeMatrix = null;
    let storeSmokeMatrix = null;
    let resellTaxPl = null;
    let importCalc = null;
    let platformFees = null;

    if (typeof require === 'function') {
      try { capitalAllocator = require('./capital_allocator.js'); } catch { capitalAllocator = null; }
      try { holdAdvisor = require('./hold_vs_flip_advisor.js'); } catch { holdAdvisor = null; }
      try { brandSizeMatrix = require('./brand_size_matrix.js'); } catch { brandSizeMatrix = null; }
      try { storeSmokeMatrix = require('./store_smoke_matrix.js'); } catch { storeSmokeMatrix = null; }
      try { resellTaxPl = require('./resell_tax_pl.js'); } catch { resellTaxPl = null; }
      try { importCalc = require('./import_cost_calc.js'); } catch { importCalc = null; }
      try { platformFees = require('./platform_fees.js'); } catch { platformFees = null; }
    }
    if (root) {
      capitalAllocator = root.PerelkiCapitalAllocator || capitalAllocator;
      holdAdvisor = root.PerelkiHoldVsFlip || holdAdvisor;
      brandSizeMatrix = root.PerelkiBrandSizeMatrix || brandSizeMatrix;
      storeSmokeMatrix = root.PerelkiStoreSmokeMatrix || storeSmokeMatrix;
      resellTaxPl = root.PerelkiResellTaxPL || root.PerelkiTaxPL || resellTaxPl;
      importCalc = root.PerelkiImportCalc || importCalc;
      platformFees = root.PerelkiPlatformFees || platformFees;
    }
    return {
      capitalAllocator,
      holdAdvisor,
      brandSizeMatrix,
      storeSmokeMatrix,
      resellTaxPl,
      importCalc,
      platformFees,
    };
  }

  const api = factory(resolveDeps);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiUiProWidgets = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (resolveDeps) {
  const RESELL_BRANDS = ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'];
  const ALL_SIX_BRANDS = ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'];

  // ============================================================================
  // 1. POKRYCIE MAREK DLA WSZYSTKICH 43 SKLEPÓW Z `store_smoke_matrix.js`
  // ============================================================================

  const STORE_BRAND_COVERAGE = {
    // Tier 1 — EU Shopify JSON (8)
    sns_eu: [...ALL_SIX_BRANDS],
    asphaltgold_eu: [...ALL_SIX_BRANDS],
    afew_eu: [...ALL_SIX_BRANDS],
    overkill_eu: [...ALL_SIX_BRANDS],
    naked_cph_eu: [...ALL_SIX_BRANDS],
    kith_eu: [...ALL_SIX_BRANDS],
    sneakerbaas_eu: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    slamjam_eu: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],

    // Tier 1 — EU Direct SSR / JSON-LD (4)
    einhalb43_eu: [...ALL_SIX_BRANDS],
    footshop_eu: [...ALL_SIX_BRANDS],
    queens_eu: [...ALL_SIX_BRANDS],
    shinzo_eu: [...ALL_SIX_BRANDS],

    // Tier 1 — PL Direct Retail SSR / JSON-LD (8)
    distance_pl: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    sportano_pl: ['Nike', 'adidas', 'Asics', 'Salomon'],
    intersport_pl: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    skstore_pl: ['Nike', 'Jordan', 'adidas'],
    ataf_pl: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    chmielna20_pl: [...ALL_SIX_BRANDS],
    runcolors_pl: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    basketzone_pl: ['Nike', 'Jordan', 'adidas', 'New Balance'],

    // Tier 2 — PL Retail Header/Cookie Tuning (8)
    eobuwie_pl: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    modivo_pl: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    sizeer_pl: [...ALL_SIX_BRANDS],
    jdsports_pl: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    prm_com: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],
    ws2_pl: [...ALL_SIX_BRANDS],
    worldbox_pl: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    halfprice_pl: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],

    // Tier 2 — EU Retail Header/Cookie Tuning (5)
    bstn_eu: [...ALL_SIX_BRANDS],
    svd_eu: [...ALL_SIX_BRANDS],
    solebox_eu: [...ALL_SIX_BRANDS],
    courir_eu: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    asos_eu: ['Nike', 'adidas', 'New Balance', 'Asics', 'Salomon'],

    // Tier 3 — PL Retail Enterprise WAF (3)
    zalando_pl: [...ALL_SIX_BRANDS],
    nike_pl: ['Nike', 'Jordan'],
    adidas_pl: ['adidas'],

    // Tier 3 — EU/UK Retail Enterprise WAF (4)
    end_clothing_eu: [...ALL_SIX_BRANDS],
    footlocker_eu: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics'],
    footpatrol_uk: [...ALL_SIX_BRANDS],
    size_uk: [...ALL_SIX_BRANDS],

    // Tier 3 — PL Secondary Marketplaces (3)
    vinted_pl: [...ALL_SIX_BRANDS],
    olx_pl: [...ALL_SIX_BRANDS],
    allegro_lokalnie_pl: [...ALL_SIX_BRANDS],
  };

  // Fallback katalog minimalny (używany tylko gdyby store_smoke_matrix.js nie był wstrzyknięty)
  const FALLBACK_43_STORES = Object.keys(STORE_BRAND_COVERAGE).map((id) => {
    const isResale = ['vinted_pl', 'olx_pl', 'allegro_lokalnie_pl'].includes(id);
    const isEu = id.endsWith('_eu') || id.endsWith('_uk');
    const isUk = id.endsWith('_uk') || id === 'end_clothing_eu' || id === 'asos_eu';
    const tier1Ids = new Set([
      'sns_eu', 'asphaltgold_eu', 'afew_eu', 'overkill_eu', 'naked_cph_eu', 'kith_eu',
      'sneakerbaas_eu', 'slamjam_eu', 'einhalb43_eu', 'footshop_eu', 'queens_eu', 'shinzo_eu',
      'distance_pl', 'sportano_pl', 'intersport_pl', 'skstore_pl', 'ataf_pl', 'chmielna20_pl',
      'runcolors_pl', 'basketzone_pl',
    ]);
    const tier2Ids = new Set([
      'eobuwie_pl', 'modivo_pl', 'sizeer_pl', 'jdsports_pl', 'prm_com', 'ws2_pl', 'worldbox_pl',
      'halfprice_pl', 'bstn_eu', 'svd_eu', 'solebox_eu', 'courir_eu', 'asos_eu',
    ]);
    const tier = tier1Ids.has(id) ? 1 : (tier2Ids.has(id) ? 2 : 3);
    const isDdu = id === 'footpatrol_uk' || id === 'size_uk';
    return {
      id,
      name: id.replace(/_/g, ' ').toUpperCase(),
      layer: isResale ? 'pl_resale' : (isEu ? 'eu_retail' : 'pl_retail'),
      country: isUk ? 'GB' : (isEu ? 'EU' : 'PL'),
      currency: isDdu ? 'GBP' : (isEu ? 'EUR' : 'PLN'),
      extraction: tier === 1 ? 'json_ld+html' : (tier === 2 ? 'ssr_json+html' : 'spa_waf'),
      defaultRateLimitMs: tier === 1 ? 1100 : (tier === 2 ? 1300 : 1900),
      tier,
      sampleUrl: '',
      customsNote: isDdu
        ? 'UK DDU (GBP) — dolicz VAT 23%, cło >150 EUR i agencję DHL!'
        : (isUk ? 'UK DDP — VAT i cło wliczone' : (isEu ? 'UE — 0% cła' : 'PL krajowy — 0% cła, 0% FX')),
    };
  });

  // Fallback 6 modeli na wypadek braku data/resell_benchmarks.json w surowym szablonie
  const FALLBACK_BENCHMARK_MODELS = [
    {
      id: 'nike-dunk-low-panda', brand: 'Nike', model: 'Dunk Low Retro', colorway: 'White / Black (Panda)',
      sku: 'DD1391-100', alt_skus: ['DD1503-101'], retail_pln: 499, demand_tier: 'S', fake_risk_level: 'extreme',
      best_platform_hint: 'vinted',
      sizes: {
        HOT: { size_range: 'EU 37.5–40 / 42–45', market_resale_pln: 420, break_even_buy_pln: 365, target_buy_pln: 294, est_sell_days: 4 },
        MID: { size_range: 'EU 36.5–37, 40.5–41.5, 45.5–46', market_resale_pln: 385, break_even_buy_pln: 334, target_buy_pln: 256, est_sell_days: 12 },
        BRICK: { size_range: 'EU ≤36, ≥47', market_resale_pln: 310, break_even_buy_pln: 267, target_buy_pln: 175, est_sell_days: 50 },
      },
    },
    {
      id: 'jordan-4-military-black', brand: 'Jordan', model: 'Air Jordan 4 Retro', colorway: 'Military Black',
      sku: 'DH6927-111', alt_skus: [], retail_pln: 999, demand_tier: 'S', fake_risk_level: 'extreme',
      best_platform_hint: 'stockx',
      sizes: {
        HOT: { size_range: 'EU 42–45', market_resale_pln: 1480, break_even_buy_pln: 1255, target_buy_pln: 1004, est_sell_days: 4 },
        MID: { size_range: 'EU 40–41.5, 45.5–46', market_resale_pln: 1320, break_even_buy_pln: 1118, target_buy_pln: 860, est_sell_days: 10 },
        BRICK: { size_range: 'EU ≤39, ≥47', market_resale_pln: 1050, break_even_buy_pln: 882, target_buy_pln: 630, est_sell_days: 38 },
      },
    },
    {
      id: 'adidas-samba-og-white', brand: 'adidas', model: 'Samba OG', colorway: 'Cloud White / Core Black',
      sku: 'B75806', alt_skus: [], retail_pln: 499, demand_tier: 'S', fake_risk_level: 'high',
      best_platform_hint: 'vinted',
      sizes: {
        HOT: { size_range: 'EU 38–40 2/3, 42–44 2/3', market_resale_pln: 455, break_even_buy_pln: 396, target_buy_pln: 317, est_sell_days: 4 },
        MID: { size_range: 'EU 36 2/3–37 1/3, 41 1/3, 45 1/3', market_resale_pln: 410, break_even_buy_pln: 356, target_buy_pln: 274, est_sell_days: 11 },
        BRICK: { size_range: 'EU ≤36, ≥46 2/3', market_resale_pln: 320, break_even_buy_pln: 275, target_buy_pln: 185, est_sell_days: 45 },
      },
    },
    {
      id: 'nb-2002r-rain-cloud', brand: 'New Balance', model: '2002R Protection Pack', colorway: 'Rain Cloud',
      sku: 'M2002RDA', alt_skus: [], retail_pln: 749, demand_tier: 'S', fake_risk_level: 'high',
      best_platform_hint: 'vinted',
      sizes: {
        HOT: { size_range: 'EU 42–45', market_resale_pln: 840, break_even_buy_pln: 742, target_buy_pln: 593, est_sell_days: 4 },
        MID: { size_range: 'EU 40–41.5, 45.5–46.5', market_resale_pln: 760, break_even_buy_pln: 670, target_buy_pln: 515, est_sell_days: 10 },
        BRICK: { size_range: 'EU ≤39, ≥47', market_resale_pln: 610, break_even_buy_pln: 534, target_buy_pln: 380, est_sell_days: 42 },
      },
    },
    {
      id: 'asics-gel-kayano-14-cream-black', brand: 'Asics', model: 'Gel-Kayano 14', colorway: 'Cream / Black Metallic',
      sku: '1201A019-108', alt_skus: [], retail_pln: 699, demand_tier: 'S', fake_risk_level: 'high',
      best_platform_hint: 'vinted',
      sizes: {
        HOT: { size_range: 'EU 42–45', market_resale_pln: 880, break_even_buy_pln: 778, target_buy_pln: 622, est_sell_days: 4 },
        MID: { size_range: 'EU 40–41.5, 46', market_resale_pln: 790, break_even_buy_pln: 697, target_buy_pln: 536, est_sell_days: 10 },
        BRICK: { size_range: 'EU ≤39, ≥47', market_resale_pln: 620, break_even_buy_pln: 543, target_buy_pln: 388, est_sell_days: 42 },
      },
    },
    {
      id: 'salomon-xt-6-black-phantom', brand: 'Salomon', model: 'XT-6', colorway: 'Black / Black / Phantom',
      sku: 'L41086600', alt_skus: [], retail_pln: 799, demand_tier: 'S', fake_risk_level: 'high',
      best_platform_hint: 'vinted',
      sizes: {
        HOT: { size_range: 'EU 42–45 1/3', market_resale_pln: 780, break_even_buy_pln: 688, target_buy_pln: 550, est_sell_days: 5 },
        MID: { size_range: 'EU 40–41 1/3, 46', market_resale_pln: 710, break_even_buy_pln: 625, target_buy_pln: 481, est_sell_days: 12 },
        BRICK: { size_range: 'EU ≤39, ≥47 1/3', market_resale_pln: 560, break_even_buy_pln: 489, target_buy_pln: 349, est_sell_days: 45 },
      },
    },
  ];

  // ============================================================================
  // POMOCNIKI OGÓLNE (ZERO ZALEŻNOŚCI, BEZPIECZNE ESCAPING XSS)
  // ============================================================================

  function esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function r2(n) {
    return Math.round((Number(n || 0) + Number.EPSILON) * 100) / 100;
  }

  function r1(n) {
    return Math.round((Number(n || 0) + Number.EPSILON) * 10) / 10;
  }

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '' || typeof val === 'boolean') return fallback;
    const n = Number(String(val).replace(',', '.').replace(/\s+/g, ''));
    return Number.isFinite(n) ? n : fallback;
  }

  function fmtPln(n, decimals = 0) {
    const v = Number(n);
    if (!Number.isFinite(v)) return '—';
    const fixed = decimals > 0 ? v.toFixed(decimals).replace('.', ',') : String(Math.round(v));
    const parts = fixed.split(',');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
    return `${parts.join(',')} zł`;
  }

  function normalizeBenchmarksModels(benchmarks) {
    if (Array.isArray(benchmarks) && benchmarks.length) return benchmarks;
    if (benchmarks && Array.isArray(benchmarks.models) && benchmarks.models.length) return benchmarks.models;
    return FALLBACK_BENCHMARK_MODELS;
  }

  function normalizeBenchmarksObj(benchmarks) {
    if (benchmarks && Array.isArray(benchmarks.models) && benchmarks.models.length) return benchmarks;
    if (Array.isArray(benchmarks) && benchmarks.length) return { count: benchmarks.length, models: benchmarks };
    return { count: FALLBACK_BENCHMARK_MODELS.length, models: FALLBACK_BENCHMARK_MODELS };
  }

  function mapStoreToQuickFlipSource(sourceId, layer) {
    const src = String(sourceId || '').toLowerCase().trim();
    if (!src) return layer === 'eu_retail' ? 'bstn_eu' : 'pl_domestic';
    if (src === 'vinted_pl' || src === 'vinted') return 'vinted';
    if (src === 'olx_pl' || src === 'olx') return 'olx';
    if (src === 'allegro_lokalnie_pl' || src === 'allegro_lokalnie') return 'allegro_lokalnie';
    if (src.endsWith('_uk') || src.endsWith('_eu')) return src;
    if (layer === 'pl_retail' || src.endsWith('_pl') || src === 'prm_com') return 'pl_domestic';
    return src;
  }

  function buildQuickFlipHref(params = {}) {
    const sp = new URLSearchParams();
    if (params.price && Number(params.price) > 0) sp.set('price', String(r2(params.price)));
    if (params.currency) sp.set('currency', String(params.currency).toUpperCase());
    if (params.sku) sp.set('sku', String(params.sku).toUpperCase().trim());
    if (params.size) sp.set('size', String(params.size).trim());
    if (params.source) sp.set('source', String(params.source).trim());
    if (params.title) sp.set('title', String(params.title).trim().slice(0, 140));
    if (params.url && /^https?:\/\//i.test(String(params.url))) sp.set('url', String(params.url).slice(0, 500));
    const qs = sp.toString();
    return qs ? `quick_flip.html?${qs}` : 'quick_flip.html';
  }

  function copyTextSafe(text, onDone) {
    const val = String(text || '');
    if (!val) return;
    const nav = typeof navigator !== 'undefined' ? navigator : null;
    if (nav && nav.clipboard && typeof nav.clipboard.writeText === 'function') {
      nav.clipboard.writeText(val).then(() => {
        if (typeof onDone === 'function') onDone(true, val);
      }).catch(() => {
        fallbackCopyDom(val, onDone);
      });
    } else {
      fallbackCopyDom(val, onDone);
    }
  }

  function fallbackCopyDom(text, onDone) {
    if (typeof document === 'undefined' || !document.body) {
      if (typeof onDone === 'function') onDone(false, text);
      return;
    }
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    document.body.removeChild(ta);
    if (typeof onDone === 'function') onDone(ok, text);
  }

  // ============================================================================
  // 2. SNIPER CARD ENRICHMENT: HOLD-VS-FLIP + ROZMIARY EU/US/UK/CM + CŁO UK/EU
  // ============================================================================

  function computeCustomsBadge(deal, deps) {
    const src = String((deal && (deal.source || deal.store)) || '').toLowerCase().trim();
    const layer = String((deal && deal.layer) || '').toLowerCase().trim();
    const currency = String((deal && deal.currency) || '').toUpperCase().trim();
    const url = String((deal && deal.url) || '').toLowerCase();

    let zone = '';
    if (deps && deps.importCalc && typeof deps.importCalc.resolveStoreProfile === 'function' && src) {
      const prof = deps.importCalc.resolveStoreProfile(src);
      if (prof && prof.zone) zone = String(prof.zone).toUpperCase();
    }

    const looksUkDdu = zone === 'UK_DDU'
      || ['footpatrol_uk', 'size_uk', 'end_clothing_uk', 'offspring_uk'].includes(src)
      || (currency === 'GBP' && zone !== 'UK_DDP' && !src.includes('_eu'))
      || /footpatrol\.com|size\.co\.uk|offspring\.co\.uk/.test(url);

    if (looksUkDdu) {
      return {
        statusCode: 'UK_DDU',
        labelPl: 'UK DDU +VAT/cło!',
        badgeClass: 'tag-customs-ddu',
        isDdu: true,
        notePl: 'Wysyłka z UK (DDU): dolicz 23% VAT PL, agencję celną (55–75 zł) i cło 8–16,9% powyżej 150 EUR!',
      };
    }

    const looksUkDdp = zone === 'UK_DDP'
      || ['end_clothing_eu', 'asos_eu'].includes(src)
      || /endclothing\.com\/eu|asos\.com\/pl/.test(url);

    if (looksUkDdp) {
      return {
        statusCode: 'UK_DDP',
        labelPl: 'UK DDP',
        badgeClass: 'tag-customs-ddp',
        isDdu: false,
        notePl: 'UK DDP (cło i VAT w cenie koszyka EUR) — 0 zł dopłat u kuriera w Polsce.',
      };
    }

    const isPl = layer === 'pl_retail' || layer === 'pl_resale' || src.endsWith('_pl') || src === 'prm_com' || currency === 'PLN';
    return {
      statusCode: isPl ? 'PL_DOMESTIC' : 'EU_ZERO_DUTY',
      labelPl: '0% cła PL/UE',
      badgeClass: 'tag-customs-eu',
      isDdu: false,
      notePl: isPl
        ? 'Sklep / rynek PL — 0% cła, 0% przewalutowania FX.'
        : 'Jednolity Rynek UE — 0% cła i 0 zł opłat celnych przy dostawie do PL.',
    };
  }

  function computeSizeMapEnrichment(deal, deps) {
    const hotSizes = Array.isArray(deal && deal.hotSizes) ? deal.hotSizes.filter(Boolean) : [];
    const sizesEU = Array.isArray(deal && deal.sizesEU) ? deal.sizesEU.filter(Boolean) : [];
    const rawSize = String(
      hotSizes[0]
      || sizesEU[0]
      || (deal && (deal.sizeEU || deal.size || deal.sizeSample))
      || ''
    ).trim();

    const brand = String((deal && deal.brand) || '').trim();
    const sku = String((deal && (deal.sku || deal.styleCode)) || '').trim().toUpperCase();
    const title = String((deal && (deal.title || deal.model)) || '').trim();
    const gender = String((deal && deal.gender) || '').trim();

    if (!rawSize) {
      return {
        eu: '',
        usLabel: '',
        uk: null,
        cm: null,
        brandLabel: brand || 'Universal',
        tier: String((deal && deal.sizeTier) || 'MID').toUpperCase(),
        summaryText: '',
      };
    }

    if (deps && deps.brandSizeMatrix && typeof deps.brandSizeMatrix.convertSize === 'function') {
      const conv = deps.brandSizeMatrix.convertSize(rawSize, { brand, sku, title, gender });
      const liq = typeof deps.brandSizeMatrix.classifyBrandSizeLiquidity === 'function'
        ? deps.brandSizeMatrix.classifyBrandSizeLiquidity(rawSize, { brand, sku, title, gender })
        : null;

      if (conv && conv.valid && !conv.isApparel && conv.eu) {
        const parts = [`EU ${conv.eu}`];
        if (conv.usLabel) parts.push(conv.usLabel);
        if (conv.uk !== null && conv.uk !== undefined) parts.push(`UK ${conv.uk}`);
        if (conv.cm !== null && conv.cm !== undefined) parts.push(`${conv.cm} cm`);
        return {
          eu: String(conv.eu),
          usLabel: conv.usLabel || (conv.us != null ? `US ${conv.us}` : ''),
          uk: conv.uk != null ? conv.uk : null,
          cm: conv.cm != null ? conv.cm : null,
          brandLabel: conv.brandLabel || brand || 'Sneakers',
          tier: (liq && liq.liquidityCode) || String((deal && deal.sizeTier) || 'MID').toUpperCase(),
          summaryText: parts.join(' • '),
        };
      }
    }

    // Deterministyczny fallback EU -> US/UK/CM (gdy brand_size_matrix.js nie jest załadowany)
    const cleanNum = num(rawSize.replace(/\s+1\/3/, '.33').replace(/\s+2\/3/, '.67'), NaN);
    if (!Number.isFinite(cleanNum) || cleanNum < 35 || cleanNum > 50) {
      return {
        eu: rawSize,
        usLabel: '',
        uk: null,
        cm: null,
        brandLabel: brand || 'Sneakers',
        tier: String((deal && deal.sizeTier) || 'MID').toUpperCase(),
        summaryText: `EU ${rawSize}`,
      };
    }
    const approxUs = r1(Math.max(3.5, cleanNum - 33.5));
    const isAdidasOrNb = /adidas|new balance|salomon/i.test(brand);
    const approxUk = r1(Math.max(3.0, approxUs - (isAdidasOrNb ? 0.5 : 1.0)));
    const approxCm = r1(22.0 + (approxUs - 4.0) * 0.85);
    const tier = (cleanNum >= 41 && cleanNum <= 45.5) || (cleanNum >= 37.5 && cleanNum <= 40.5)
      ? 'HOT'
      : (cleanNum <= 36 || cleanNum >= 47 ? 'BRICK' : 'MID');

    return {
      eu: rawSize,
      usLabel: `US ${approxUs}`,
      uk: approxUk,
      cm: approxCm,
      brandLabel: brand || 'Sneakers',
      tier: String((deal && deal.sizeTier) || tier).toUpperCase(),
      summaryText: `EU ${rawSize} • US ${approxUs} • UK ${approxUk} • ${approxCm} cm`,
    };
  }

  function mapHoldActionMeta(actionCode) {
    const code = String(actionCode || 'QUICK_FLIP').toUpperCase();
    if (code === 'LONG_HOLD') {
      return { actionCode: 'LONG_HOLD', labelPl: '💎 LONG HOLD (6m+)', pillClass: 'tag-hold-long' };
    }
    if (code === 'SHORT_HOLD') {
      return { actionCode: 'SHORT_HOLD', labelPl: '⏳ SHORT HOLD (1–3m)', pillClass: 'tag-hold-short' };
    }
    if (code === 'PASS') {
      return { actionCode: 'PASS', labelPl: '⛔ PASS / RYZYKO', pillClass: 'tag-hold-pass' };
    }
    return { actionCode: 'QUICK_FLIP', labelPl: '⚡ QUICK FLIP', pillClass: 'tag-hold-quick' };
  }

  function computeHoldPillEnrichment(deal, benchmarks, sizeMap, deps, opts = {}) {
    const buyCostPln = Math.max(
      1,
      num(deal && (deal.totalCostPLN ?? deal.buyCostPln ?? deal.buyPricePLN ?? deal.pricePLN), 0)
    );
    const currentNetProfitPln = num(
      deal && (deal.bestNetProfitPLN ?? deal.netProfitPLN ?? deal.netProfitPln),
      0
    );
    const marketResalePln = num(
      deal && (deal.marketMedianPLN ?? deal.marketResalePln ?? deal.originalPricePLN),
      0
    );
    const sku = String((deal && (deal.sku || deal.styleCode)) || '').trim().toUpperCase();
    const brand = String((deal && deal.brand) || '').trim();
    const title = String((deal && (deal.title || deal.model)) || '').trim();
    const model = String((deal && deal.model) || '').trim();
    const estSellDays = num(
      deal && (deal.estSellDays || (deal.benchmarkMatch && deal.benchmarkMatch.estSellDays)),
      0
    );
    const quarter = (opts && opts.quarter) || (deal && deal.quarter) || undefined;
    const capitalCostAnnualPct = (opts && opts.capitalCostAnnualPct !== undefined)
      ? opts.capitalCostAnnualPct
      : (deal && deal.capitalCostAnnualPct !== undefined ? deal.capitalCostAnnualPct : undefined);

    if (deps && deps.holdAdvisor && typeof deps.holdAdvisor.adviseHoldVsFlip === 'function') {
      try {
        const res = deps.holdAdvisor.adviseHoldVsFlip({
          sku,
          brand,
          title,
          model,
          size: sizeMap.eu || '43',
          sizeTier: (deal && deal.sizeTier) || sizeMap.tier || 'MID',
          condition: (deal && deal.condition) || 'DS',
          buyCostPln,
          marketResalePln: marketResalePln > 0 ? marketResalePln : undefined,
          currentNetProfitPln,
          estSellDays: estSellDays > 0 ? estSellDays : undefined,
          quarter,
          capitalCostAnnualPct,
        }, { benchmarks: benchmarks ? normalizeBenchmarksObj(benchmarks) : undefined });

        const code = currentNetProfitPln < 0 && res.recommendation === 'QUICK_FLIP'
          ? 'PASS'
          : (res.recommendation || 'QUICK_FLIP');
        const meta = mapHoldActionMeta(code);
        const activeScen = (res.scenarios && res.scenarios[res.recommendation]) || (res.scenarios && res.scenarios.QUICK_FLIP) || null;
        return {
          actionCode: meta.actionCode,
          labelPl: meta.labelPl,
          pillClass: meta.pillClass,
          annualizedRoiPct: activeScen ? r1(activeScen.annualizedRoiPct) : r1((currentNetProfitPln / buyCostPln) * 100 * 30),
          expectedGainPln: activeScen ? r2(activeScen.economicNetProfitPln ?? activeScen.netProfitPln) : r2(currentNetProfitPln),
          reasonPl: (Array.isArray(res.reasonsPl) && res.reasonsPl[0]) || res.summaryPl || '',
        };
      } catch {
        // fallback poniżej
      }
    }

    // Deterministyczny fallback bez hold_vs_flip_advisor.js
    const roiPct = buyCostPln > 0 ? (currentNetProfitPln / buyCostPln) * 100 : 0;
    const sellDays = estSellDays > 0 ? estSellDays : (sizeMap.tier === 'HOT' ? 5 : 14);
    const annRoi = r1(roiPct * (365 / Math.max(7, sellDays + 3)));
    const hay = `${brand} ${model} ${title} ${sku}`.toLowerCase();
    const isCollectorHold = /jordan\s*4|\baj4\b|protection pack|kayano\s*14|lost\s*&\s*found/.test(hay);
    const isGrRestock = /dunk\s*low|panda|grey fog|samba|gazelle|550|530/.test(hay);

    let code = 'QUICK_FLIP';
    let expectedGainPln = r2(currentNetProfitPln);
    let reasonPl = `Szybka rotacja (~${sellDays} dni) daje Annualized ROI ${annRoi}% — sprzedaj od razu i obracaj kapitałem.`;
    if (currentNetProfitPln <= 0) {
      code = 'PASS';
      reasonPl = 'Brak dodatniej marży netto — odpuść lub negocjuj cenę zakupu.';
    } else if (isCollectorHold && !isGrRestock && sizeMap.tier === 'HOT' && roiPct < 42) {
      code = 'LONG_HOLD';
      expectedGainPln = r2(currentNetProfitPln + buyCostPln * 0.14);
      reasonPl = 'Limitowana sylwetka kolekcjonerska w rozmiarze HOT — potencjał wzrostu DS na 6+ mies.';
    } else if (/xt-6|9060|jordan\s*1\s*low|sb\s*dunk/.test(hay) && sizeMap.tier === 'HOT' && roiPct < 28) {
      code = 'SHORT_HOLD';
      expectedGainPln = r2(currentNetProfitPln + buyCostPln * 0.08);
      reasonPl = 'Sezonowy katalizator popytu na 1–3 mies. w rozmiarze HOT.';
    }
    const meta = mapHoldActionMeta(code);
    return {
      actionCode: meta.actionCode,
      labelPl: meta.labelPl,
      pillClass: meta.pillClass,
      annualizedRoiPct: annRoi,
      expectedGainPln,
      reasonPl,
    };
  }

  /**
   * Wzbogaca pojedynczą kartę Sniper Deal Card o:
   *  - pigułkę Hold-vs-Flip,
   *  - konwersję rozmiarów EU / US / UK / CM,
   *  - etykietę cła / importu UK/EU,
   *  - link 1-klik do `quick_flip.html?...`.
   */
  function computeSniperCardEnrichment(deal, opts = {}) {
    const safeDeal = deal && typeof deal === 'object' ? deal : {};
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const deps = resolveDeps();

    const sizeMap = computeSizeMapEnrichment(safeDeal, deps);
    const hold = computeHoldPillEnrichment(safeDeal, safeOpts.benchmarks || null, sizeMap, deps, safeOpts);
    const customs = computeCustomsBadge(safeDeal, deps);

    const buyNative = num(safeDeal.rawPrice ?? safeDeal.buyPricePLN ?? safeDeal.pricePLN ?? safeDeal.totalCostPLN, 0);
    const currency = String(safeDeal.currency || 'PLN').toUpperCase();
    const quickFlipUrl = buildQuickFlipHref({
      price: buyNative > 0 ? buyNative : num(safeDeal.totalCostPLN, 0),
      currency,
      sku: safeDeal.sku || safeDeal.styleCode || '',
      size: sizeMap.eu || '',
      source: mapStoreToQuickFlipSource(safeDeal.source || safeDeal.store, safeDeal.layer),
      title: safeDeal.title || `${safeDeal.brand || ''} ${safeDeal.model || ''}`.trim(),
      url: safeDeal.url || '',
    });

    return {
      hold,
      sizeMap,
      customs,
      importLabel: customs.labelPl,
      importBadgeClass: customs.badgeClass,
      quickFlipUrl,
    };
  }

  // ============================================================================
  // 3. INTERAKTYWNY ALOKATOR KAPITAŁU (KNAPSACK 0-1 + SYMULACJA 18 OKAZJI TOP 150)
  // ============================================================================

  function buildSimulatedDealsFromBenchmarks(benchmarks) {
    const models = normalizeBenchmarksModels(benchmarks);
    // Wybierz realistyczną, zdywersyfikowaną pulę 18 okazji z Top 150 (wszystkie 6 marek!)
    const byBrand = new Map();
    for (const b of RESELL_BRANDS) byBrand.set(b, []);
    for (const m of models) {
      if (m && m.sizes && m.sizes.HOT && m.sizes.HOT.target_buy_pln > 0) {
        const list = byBrand.get(m.brand) || [];
        list.push(m);
        byBrand.set(m.brand, list);
      }
    }

    const picked = [];
    const seenSkus = new Set();
    let round = 0;
    while (picked.length < 18 && round < 10) {
      let added = false;
      for (const b of RESELL_BRANDS) {
        const arr = byBrand.get(b) || [];
        if (arr[round] && !seenSkus.has(arr[round].sku)) {
          picked.push(arr[round]);
          seenSkus.add(arr[round].sku);
          added = true;
          if (picked.length >= 18) break;
        }
      }
      if (!added) break;
      round += 1;
    }

    // Jeśli mniej niż 18 (np. przy minimalnym fallbacku), dopchaj wariantami rozmiarowymi/sklepowymi
    const simStores = ['BSTN (DE)', 'eobuwie.pl', 'Asphaltgold (DE)', 'Sizeer PL', 'SNS (EU)', 'WS2.pl', 'AFEW (DE)', 'Sportano.pl', 'Footshop (CZ)'];
    const hotEuByBrand = {
      Nike: ['42.5', '43', '44', '42'],
      Jordan: ['43', '44', '42.5', '44.5'],
      adidas: ['42 2/3', '43 1/3', '44', '42'],
      'New Balance': ['43', '44', '42.5', '44.5'],
      Asics: ['43.5', '44', '42.5', '44.5'],
      Salomon: ['43 1/3', '44', '42 2/3', '44 2/3'],
    };

    const result = [];
    const totalNeeded = Math.min(18, Math.max(picked.length, 18));
    for (let i = 0; i < totalNeeded; i++) {
      const m = picked[i % picked.length];
      if (!m) break;
      const isTrapFake = i === totalNeeded - 1;
      const isTrapBrick = i === totalNeeded - 2;
      const isMidDeal = i % 5 === 4 && !isTrapFake && !isTrapBrick;

      const tierKey = isTrapBrick ? 'BRICK' : (isMidDeal ? 'MID' : 'HOT');
      const szObj = (m.sizes && (m.sizes[tierKey] || m.sizes.HOT)) || {
        market_resale_pln: 600,
        break_even_buy_pln: 520,
        target_buy_pln: 410,
        est_sell_days: 5,
      };
      const sizesPool = hotEuByBrand[m.brand] || ['43', '44'];
      const sizeEu = isTrapBrick ? '47.5' : (isMidDeal ? '41' : sizesPool[i % sizesPool.length]);
      // Realistyczna cena zakupu (lekko poniżej target_buy_pln dla okazji, ekstremalnie niska dla pułapki fake)
      const discMult = isTrapFake ? 0.35 : (0.86 + (i % 5) * 0.03);
      const buyCostPln = Math.max(120, Math.round(szObj.target_buy_pln * discMult));
      const marketResalePln = Math.round(szObj.market_resale_pln);
      const estNetProfit = Math.max(
        45,
        Math.round((szObj.break_even_buy_pln || marketResalePln * 0.87) - buyCostPln)
      );

      result.push({
        id: `sim_top150_${i + 1}`,
        sku: m.sku,
        brand: m.brand,
        model: m.model,
        title: `${m.brand} ${m.model} — ${m.colorway}${isTrapFake ? ' (P2P bez paragonu — PUŁAPKA)' : ''}`,
        store: isTrapFake ? 'Vinted.pl (P2P)' : simStores[i % simStores.length],
        source: isTrapFake ? 'vinted_pl' : 'bstn_eu',
        size: sizeEu,
        sizeTier: tierKey,
        condition: 'DS',
        buyCostPln,
        marketResalePln,
        netProfitPln: estNetProfit,
        estSellDays: szObj.est_sell_days || (tierKey === 'HOT' ? 5 : 14),
        antiFakeRiskScore: isTrapFake ? 88 : 0,
        antiFakeBlocked: isTrapFake,
        isSimulated: true,
      });
    }
    return result;
  }

  function buildAllocatorCandidates(deals, benchmarks) {
    const rawList = Array.isArray(deals) ? deals : [];
    const usable = rawList
      .filter((d) => d && typeof d === 'object' && num(d.totalCostPLN ?? d.buyCostPln ?? d.buyPricePLN ?? d.pricePLN, 0) > 0)
      .map((d, idx) => {
        const hotSizes = Array.isArray(d.hotSizes) ? d.hotSizes : [];
        const sizesEU = Array.isArray(d.sizesEU) ? d.sizesEU : [];
        const sizePick = String(hotSizes[0] || sizesEU[0] || d.sizeEU || d.size || '43').trim();
        const buyCostPln = r2(num(d.totalCostPLN ?? d.buyCostPln ?? d.buyPricePLN ?? d.pricePLN, 0));
        const netProfitPln = r2(num(d.bestNetProfitPLN ?? d.netProfitPLN ?? d.netProfitPln, 0));
        return {
          id: String(d.id || `feed_${idx + 1}_${d.sku || 'nosku'}`),
          sku: String(d.sku || d.styleCode || '').trim().toUpperCase(),
          brand: String(d.brand || 'Inna').trim(),
          model: String(d.model || '').trim(),
          title: String(d.title || `${d.brand || ''} ${d.model || d.sku || ''}`).trim(),
          store: String(d.sourceName || d.store || d.source || 'sklep').trim(),
          source: String(d.source || '').trim(),
          size: sizePick,
          sizeTier: String(d.sizeTier || (hotSizes.length ? 'HOT' : 'MID')).toUpperCase(),
          condition: String(d.condition || 'DS').toUpperCase(),
          buyCostPln,
          marketResalePln: r2(num(d.marketMedianPLN ?? d.marketResalePln ?? d.originalPricePLN, 0)),
          netProfitPln,
          estSellDays: num(d.estSellDays || (d.benchmarkMatch && d.benchmarkMatch.estSellDays), 0) || undefined,
          antiFakeRiskScore: num(d.antiFakeRiskScore, d.antiFakeBlocked ? 85 : 0),
          antiFakeBlocked: Boolean(d.antiFakeBlocked || d.isRisky),
        };
      });

    const hasProfitableLive = usable.some((x) => !x.antiFakeBlocked && x.sizeTier !== 'BRICK' && x.netProfitPln > 0);
    if (usable.length > 0 && hasProfitableLive) {
      return { sourceMode: 'live_feed', candidates: usable };
    }
    return {
      sourceMode: 'benchmark_sim',
      candidates: buildSimulatedDealsFromBenchmarks(benchmarks),
    };
  }

  function fallbackOptimizeBasket(rawOffers, opts = {}) {
    const budgetPln = Math.max(0, r2(num(opts.budgetPln, 5000)));
    const strategy = String(opts.strategy || 'balanced');
    const excludeBrick = strategy !== 'growth_hold';

    const eligible = [];
    const rejected = [];
    for (let i = 0; i < rawOffers.length; i++) {
      const it = rawOffers[i];
      if (it.antiFakeBlocked || num(it.antiFakeRiskScore, 0) > 49) {
        rejected.push({ id: it.id, sku: it.sku, title: it.title, buyCostPln: it.buyCostPln, reasonCode: 'ANTIFAKE_BLOCKED', reasonPl: 'Zablokowane przez Anti-Fake.' });
        continue;
      }
      if (excludeBrick && it.sizeTier === 'BRICK') {
        rejected.push({ id: it.id, sku: it.sku, title: it.title, buyCostPln: it.buyCostPln, reasonCode: 'BRICK_EXCLUDED', reasonPl: 'Rozmiar BRICK wykluczony dla płynności gotówki.' });
        continue;
      }
      if (num(it.netProfitPln, 0) <= 0 || num(it.buyCostPln, 0) <= 0) {
        rejected.push({ id: it.id, sku: it.sku, title: it.title, buyCostPln: it.buyCostPln, reasonCode: 'LOW_PROFIT_OR_ROI', reasonPl: 'Zysk netto <= 0 zł.' });
        continue;
      }
      const roiPct = r1((it.netProfitPln / it.buyCostPln) * 100);
      const estSellDays = it.estSellDays || (it.sizeTier === 'HOT' ? 5 : 14);
      eligible.push({
        ...it,
        sizeCode: it.sizeTier || 'HOT',
        plannedProfitPln: it.netProfitPln,
        roiPct,
        estSellDays,
        holdRecommendation: strategy === 'growth_hold' ? 'SHORT_HOLD' : 'QUICK_FLIP',
        annualizedRoiPct: r1(roiPct * (365 / Math.max(7, estSellDays + 3))),
      });
    }

    // Prosty dokładny 0-1 DP po zysku (dla małego fallbacku)
    const capUnit = Math.max(1, Math.floor(budgetPln / 10));
    const sorted = [...eligible].sort((a, b) => (b.netProfitPln / b.buyCostPln) - (a.netProfitPln / a.buyCostPln));
    const greedy = [];
    let gSpend = 0;
    let gProfit = 0;
    for (const it of sorted) {
      if (gSpend + it.buyCostPln <= budgetPln) {
        greedy.push(it);
        gSpend += it.buyCostPln;
        gProfit += it.netProfitPln;
      }
    }

    // Branch-and-bound lekki na max 18 elementów
    const items = sorted.slice(0, 18);
    let bestProfit = gProfit;
    let bestPick = greedy.slice();
    function dfs(idx, spend, prof, pick) {
      if (prof > bestProfit) {
        bestProfit = prof;
        bestPick = pick.slice();
      }
      if (idx >= items.length || capUnit <= 0) return;
      let remBound = prof;
      let remBudget = budgetPln - spend;
      for (let j = idx; j < items.length && remBudget > 0; j++) {
        if (items[j].buyCostPln <= remBudget) {
          remBound += items[j].netProfitPln;
          remBudget -= items[j].buyCostPln;
        } else {
          remBound += items[j].netProfitPln * (remBudget / items[j].buyCostPln);
          remBudget = 0;
        }
      }
      if (remBound <= bestProfit + 0.01) return;
      const cur = items[idx];
      if (spend + cur.buyCostPln <= budgetPln) {
        pick.push(cur);
        dfs(idx + 1, spend + cur.buyCostPln, prof + cur.netProfitPln, pick);
        pick.pop();
      }
      dfs(idx + 1, spend, prof, pick);
    }
    dfs(0, 0, 0, []);

    const totalCostPln = r2(bestPick.reduce((s, x) => s + x.buyCostPln, 0));
    const totalProfitPln = r2(bestPick.reduce((s, x) => s + x.netProfitPln, 0));
    const roi = totalCostPln > 0 ? r1((totalProfitPln / totalCostPln) * 100) : 0;
    const avgDays = bestPick.length ? r1(bestPick.reduce((s, x) => s + x.estSellDays, 0) / bestPick.length) : 0;
    const hotSpend = bestPick.filter((x) => x.sizeCode === 'HOT').reduce((s, x) => s + x.buyCostPln, 0);
    const brands = new Set(bestPick.map((x) => x.brand));

    return {
      strategy,
      summaryPl: `Budżet ${budgetPln} zł: wybrano ${bestPick.length} par za ${totalCostPln} zł -> Zysk netto +${totalProfitPln} zł`,
      warningsPl: [],
      metrics: {
        selectedCount: bestPick.length,
        eligibleCount: eligible.length,
        rejectedCount: rejected.length,
        totalCostPln,
        remainingCashPln: r2(Math.max(0, budgetPln - totalCostPln)),
        capitalUtilizationPct: budgetPln > 0 ? r1((totalCostPln / budgetPln) * 100) : 0,
        totalImmediateNetProfitPln: totalProfitPln,
        totalExpectedNetProfitPln: totalProfitPln,
        portfolioRoiPct: roi,
        weightedAvgSellDays: avgDays,
        annualizedPortfolioRoiPct: avgDays > 0 ? r1(roi * (365 / Math.max(7, avgDays + 3))) : 0,
        hotSizeSharePct: totalCostPln > 0 ? r1((hotSpend / totalCostPln) * 100) : 0,
      },
      diversification: {
        uniqueBrandsCount: brands.size,
        hhiBrandIndex: brands.size ? Math.round(10000 / brands.size) : 0,
      },
      optimization: {
        algorithm: 'fallback_branch_and_bound',
        extraProfitVsGreedyPln: r2(totalProfitPln - gProfit),
      },
      selected: bestPick,
      rejected,
    };
  }

  function mountCapitalAllocator(containerEl, opts = {}) {
    if (!containerEl) return null;
    const state = {
      deals: Array.isArray(opts.deals) ? opts.deals : [],
      benchmarks: opts.benchmarks || null,
      budgetPln: Math.max(200, num(opts.defaultBudget, 5000)),
      strategy: String(opts.defaultStrategy || 'balanced'),
      lastResult: null,
    };

    const BUDGET_PRESETS = [2000, 5000, 10000, 20000];
    const STRATEGIES = [
      { id: 'fast_cashflow', label: '⚡ Szybki Cashflow' },
      { id: 'balanced', label: '⚖️ Zbalansowany' },
      { id: 'growth_hold', label: '💎 Wzrost / DS Hold' },
    ];

    function runAllocation() {
      const deps = resolveDeps();
      const { sourceMode, candidates } = buildAllocatorCandidates(state.deals, state.benchmarks);
      const benchObj = normalizeBenchmarksObj(state.benchmarks);
      let res;
      if (deps.capitalAllocator && typeof deps.capitalAllocator.optimizeBasket === 'function') {
        res = deps.capitalAllocator.optimizeBasket(candidates, {
          budgetPln: state.budgetPln,
          strategy: state.strategy,
          benchmarks: benchObj,
        });
      } else {
        res = fallbackOptimizeBasket(candidates, {
          budgetPln: state.budgetPln,
          strategy: state.strategy,
        });
      }
      state.lastResult = { ...res, sourceMode, candidatePoolSize: candidates.length };
      return state.lastResult;
    }

    function buildBodyHtml(res) {
      const m = res.metrics || {};
      const div = res.diversification || {};
      const opt = res.optimization || {};
      const extraGreedy = num(opt.extraProfitVsGreedyPln, 0);

      const selectedRows = (res.selected || []).map((it) => {
        const holdMeta = mapHoldActionMeta(it.holdRecommendation);
        const qfHref = buildQuickFlipHref({
          price: it.buyCostPln,
          currency: 'PLN',
          sku: it.sku || '',
          size: it.size || '',
          source: mapStoreToQuickFlipSource(it.source || it.store, ''),
          title: it.title || `${it.brand} ${it.model || ''}`,
        });
        return `
          <tr>
            <td><span class="pro-mono">${esc(it.sku || '—')}</span></td>
            <td><b>${esc(it.brand)}</b> ${esc(it.title || it.model || '')}<br><span class="pro-sub">${esc(it.store || '')}</span></td>
            <td><span class="tag tag-size-${esc(it.sizeCode || 'HOT')}">${esc(it.sizeCode || 'HOT')} ${esc(it.size || '43')}</span></td>
            <td>${fmtPln(it.buyCostPln)}</td>
            <td style="color:var(--green);font-weight:800;">+${fmtPln(it.plannedProfitPln ?? it.netProfitPln)}<br><span class="pro-sub">${r1(it.roiPct)}% ROI • ~${it.estSellDays}d</span></td>
            <td><span class="tag ${esc(holdMeta.pillClass)}">${esc(holdMeta.labelPl)}</span></td>
            <td><a class="btn pro-btn-sm" href="${esc(qfHref)}">⚡ Quick-Flip</a></td>
          </tr>`;
      }).join('');

      const rejectedList = (res.rejected || []).slice(0, 8);
      const rejectedHtml = rejectedList.length
        ? `
          <div class="pro-traps-box">
            <div class="pro-traps-title">🛡️ Odrzucone pułapki i filtry bezpieczeństwa (${res.rejected.length})</div>
            <div class="pro-traps-list">
              ${rejectedList.map((r) => `
                <div class="pro-trap-item">
                  <span class="tag tag-af-HIGH_RISK">${esc(r.reasonCode || 'REJECTED')}</span>
                  <b>${esc(r.sku || r.title || r.id)}</b> — <span>${esc(r.reasonPl || '')}</span>
                </div>`).join('')}
            </div>
          </div>`
        : '';

      const warnHtml = (res.warningsPl && res.warningsPl.length)
        ? `<div class="fin-banner warning">${esc(res.warningsPl.join(' • '))}</div>`
        : '';

      return `
        <div class="pf-kpis" style="margin-top:12px;">
          <div class="pf-kpi-card">
            <div class="metric-label">Zysk netto koszyka</div>
            <div class="pf-kpi-val" style="color:var(--green)">+${fmtPln(m.totalExpectedNetProfitPln || 0)}</div>
            <div class="metric-sub">${m.selectedCount || 0} par za ${fmtPln(m.totalCostPln || 0)}</div>
          </div>
          <div class="pf-kpi-card">
            <div class="metric-label">ROI % / Annualized ROI</div>
            <div class="pf-kpi-val" style="color:var(--blue)">+${r1(m.portfolioRoiPct || 0)}%</div>
            <div class="metric-sub">Annualized: <b>${r1(m.annualizedPortfolioRoiPct || 0)}%/rok</b></div>
          </div>
          <div class="pf-kpi-card">
            <div class="metric-label">Wykorzystanie budżetu</div>
            <div class="pf-kpi-val">${r1(m.capitalUtilizationPct || 0)}%</div>
            <div class="metric-sub">Rezerwa: ${fmtPln(m.remainingCashPln || 0)} • ${div.uniqueBrandsCount || 0} marek</div>
          </div>
          <div class="pf-kpi-card">
            <div class="metric-label">Obrót / HOT / vs Greedy</div>
            <div class="pf-kpi-val">~${r1(m.weightedAvgSellDays || 0)} dni</div>
            <div class="metric-sub">HOT: <b>${r1(m.hotSizeSharePct || 0)}%</b> • Knapsack vs Greedy: <b style="color:${extraGreedy >= 0 ? 'var(--green)' : 'var(--yellow)'}">${extraGreedy >= 0 ? '+' : ''}${fmtPln(extraGreedy)}</b></div>
          </div>
        </div>
        ${warnHtml}
        <div class="table-wrap" style="margin-top:10px;">
          ${selectedRows
            ? `<table>
                <thead><tr><th>SKU</th><th>Model / Sklep</th><th>Rozmiar HOT</th><th>Koszt zakupu</th><th>Zysk netto</th><th>Strategia Hold/Flip</th><th>Akcja</th></tr></thead>
                <tbody>${selectedRows}</tbody>
              </table>`
            : `<div class="empty">Żadna bezpieczna okazja nie mieści się w budżecie ${fmtPln(state.budgetPln)}. Zwiększ budżet (np. 2 000 zł+).</div>`}
        </div>
        ${rejectedHtml}`;
    }

    function buildSourceBadge(res) {
      return res.sourceMode === 'live_feed'
        ? `<span class="tag tag-score">⚡ Feed na żywo (${res.candidatePoolSize} okazji)</span>`
        : `<span class="tag tag-bench">📊 Symulacja z bazy Top 150 SKU (${res.candidatePoolSize} okazji)</span>`;
    }

    function updateDynamic() {
      const res = runAllocation();
      const bodyEl = containerEl.querySelector('[data-alloc-body]');
      if (!bodyEl) {
        mountShell();
        return;
      }
      bodyEl.innerHTML = buildBodyHtml(res);
      const titleEl = containerEl.querySelector('[data-alloc-title]');
      if (titleEl) titleEl.textContent = `💰 Mam budżet ${fmtPln(state.budgetPln)} → optymalny koszyk par dla max zysku (Knapsack 0-1)`;
      const badgeEl = containerEl.querySelector('[data-alloc-source]');
      if (badgeEl) badgeEl.innerHTML = buildSourceBadge(res);
      containerEl.querySelectorAll('[data-alloc-preset]').forEach((btn) => {
        const val = num(btn.getAttribute('data-alloc-preset'), 0);
        btn.classList.toggle('active', Math.abs(state.budgetPln - val) < 1);
      });
      containerEl.querySelectorAll('[data-alloc-strategy]').forEach((btn) => {
        const isAct = (btn.getAttribute('data-alloc-strategy') || '') === state.strategy;
        btn.classList.toggle('active', isAct);
        btn.classList.toggle('hot', isAct);
      });
    }

    function mountShell() {
      const res = runAllocation();
      const presetBtns = BUDGET_PRESETS.map((val) => {
        const active = Math.abs(state.budgetPln - val) < 1;
        return `<button type="button" class="pill ${active ? 'active' : ''}" data-alloc-preset="${val}">${fmtPln(val)}</button>`;
      }).join('');
      const strategyBtns = STRATEGIES.map((s) => `
        <button type="button" class="pill ${state.strategy === s.id ? 'hot active' : ''}" data-alloc-strategy="${esc(s.id)}">${esc(s.label)}</button>
      `).join('');

      containerEl.innerHTML = `
        <div class="panel-box pro-allocator-box">
          <div class="pro-head-row">
            <h3 style="margin:0;" data-alloc-title>💰 Mam budżet ${fmtPln(state.budgetPln)} → optymalny koszyk par dla max zysku (Knapsack 0-1)</h3>
            <span data-alloc-source>${buildSourceBadge(res)}</span>
          </div>
          <div class="pro-alloc-controls">
            <label class="pro-field-inline">
              <span>Budżet (PLN)</span>
              <input type="number" id="allocBudgetInput" class="input" min="200" max="200000" step="100" value="${Math.round(state.budgetPln)}" style="max-width:160px;">
            </label>
            <div class="pills" aria-label="Szybkie budżety">${presetBtns}</div>
            <div class="pills" aria-label="Strategia alokacji">${strategyBtns}</div>
          </div>
          <div data-alloc-body>${buildBodyHtml(res)}</div>
        </div>`;

      const inp = containerEl.querySelector('#allocBudgetInput');
      if (inp) {
        inp.addEventListener('input', (e) => {
          const val = Math.max(0, num(e.target.value, 0));
          if (val >= 0) {
            state.budgetPln = val;
            updateDynamic();
          }
        });
      }
      containerEl.querySelectorAll('[data-alloc-preset]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.budgetPln = num(btn.getAttribute('data-alloc-preset'), 5000);
          if (inp) inp.value = String(Math.round(state.budgetPln));
          updateDynamic();
        });
      });
      containerEl.querySelectorAll('[data-alloc-strategy]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.strategy = btn.getAttribute('data-alloc-strategy') || 'balanced';
          updateDynamic();
        });
      });
    }

    mountShell();
    return {
      rerender: updateDynamic,
      updateDeals(newDeals) {
        state.deals = Array.isArray(newDeals) ? newDeals : [];
        updateDynamic();
      },
      getState: () => ({ ...state }),
      getLastResult: () => state.lastResult,
    };
  }

  // ============================================================================
  // 4. PASEK LIMITU NDG 2026 (10 813,50 zł / KWARTAŁ) + DAC7 + SYMULATOR
  // ============================================================================

  function computeNdg2026Metrics(portfolioItems, year = 2026, extraSimPln = 0) {
    const deps = resolveDeps();
    const targetYear = Number(year) || 2026;
    const extraRev = Math.max(0, r2(num(extraSimPln, 0)));
    const items = Array.isArray(portfolioItems) ? portfolioItems : [];

    const nowIso = new Date().toISOString().slice(0, 10);
    const defaultQ = `${targetYear}-Q${Math.ceil(Number(nowIso.slice(5, 7)) / 3)}`;

    let limitPln = targetYear >= 2026 ? 10813.5 : 3499.5;
    let periodLabel = defaultQ;
    let baseRevenuePln = 0;
    let baseSalesCount = 0;
    let maxDac7Tx = 0;
    let maxDac7Rev = 0;
    let dac7TriggeredCount = 0;
    let dac7TopPlatform = 'Brak sprzedaży';
    const dac7MaxTxLimit = 30;
    const dac7MaxRevPln = 8600; // 2 000 EUR × 4.30 PLN

    if (deps.resellTaxPl && typeof deps.resellTaxPl.analyzeResellerFinances === 'function') {
      try {
        const rep = deps.resellTaxPl.analyzeResellerFinances(items, {
          year: targetYear,
          limitMode: targetYear >= 2026 ? 'quarterly' : 'monthly',
        });
        if (rep && rep.ndgStatus) {
          const ns = rep.ndgStatus;
          const activeObj = targetYear >= 2026 ? (ns.activeQuarter || ns.activeMonth) : (ns.activeMonth || ns.activeQuarter);
          limitPln = num(ns.limitPln, limitPln);
          periodLabel = ns.activePeriodLabel || (activeObj && activeObj.period) || periodLabel;
          baseRevenuePln = num(ns.revenuePln, 0);
          baseSalesCount = num(activeObj && activeObj.salesCount, 0);
        }
        const dac7Arr = Array.isArray(rep && rep.dac7ByPlatform) ? rep.dac7ByPlatform : [];
        dac7TriggeredCount = dac7Arr.filter((p) => p.dac7Triggered).length;
        for (const p of dac7Arr) {
          if (p.salesCount > maxDac7Tx || p.revenuePln > maxDac7Rev) {
            maxDac7Tx = Math.max(maxDac7Tx, p.salesCount || 0);
            maxDac7Rev = Math.max(maxDac7Rev, p.revenuePln || 0);
            dac7TopPlatform = p.platform || dac7TopPlatform;
          }
        }
      } catch {
        // fallback poniżej
      }
    } else {
      const soldYear = items.filter((x) => {
        if (!x || x.status !== 'sold' || num(x.sellPricePLN, 0) <= 0) return false;
        const d = String(x.soldDate || x.purchaseDate || '').slice(0, 4);
        return Number(d) === targetYear;
      });
      const qMap = new Map();
      const pMap = new Map();
      for (const s of soldYear) {
        const ym = String(s.soldDate || s.purchaseDate || nowIso).slice(0, 7);
        const m = ym.match(/^(\d{4})-(\d{2})$/);
        const qk = m ? `${m[1]}-Q${Math.ceil(Number(m[2]) / 3)}` : defaultQ;
        const cur = qMap.get(qk) || { period: qk, n: 0, rev: 0 };
        cur.n += 1;
        cur.rev = r2(cur.rev + num(s.sellPricePLN, 0));
        qMap.set(qk, cur);

        const pl = String(s.platform || 'Vinted');
        const pc = pMap.get(pl) || { platform: pl, n: 0, rev: 0 };
        pc.n += 1;
        pc.rev = r2(pc.rev + num(s.sellPricePLN, 0));
        pMap.set(pl, pc);
      }
      const periods = [...qMap.values()].sort((a, b) => b.period.localeCompare(a.period));
      if (periods[0]) {
        periodLabel = periods[0].period;
        baseRevenuePln = periods[0].rev;
        baseSalesCount = periods[0].n;
      }
      for (const p of pMap.values()) {
        if (p.n >= dac7MaxTxLimit || p.rev > dac7MaxRevPln) dac7TriggeredCount += 1;
        if (p.n > maxDac7Tx || p.rev > maxDac7Rev) {
          maxDac7Tx = Math.max(maxDac7Tx, p.n);
          maxDac7Rev = Math.max(maxDac7Rev, p.rev);
          dac7TopPlatform = p.platform;
        }
      }
    }

    const projectedRevenuePln = r2(baseRevenuePln + extraRev);
    const utilizationPct = limitPln > 0 ? r1((projectedRevenuePln / limitPln) * 100) : 0;
    const remainingPln = r2(Math.max(0, limitPln - projectedRevenuePln));
    const overLimitPln = r2(Math.max(0, projectedRevenuePln - limitPln));

    let barClass = '';
    let severity = 'ok';
    let badge = '✅ BEZPIECZNIE';
    let statusMsg = `Możesz jeszcze bezpiecznie sprzedać za ${fmtPln(remainingPln, 2)} w kwartale ${periodLabel}.`;

    if (utilizationPct >= 100) {
      barClass = 'crit';
      severity = 'critical';
      badge = '🚨 PRZEKROCZONO 100%';
      statusMsg = `PRZEKROCZONO limit NDG o ${fmtPln(overLimitPln, 2)}! Masz 7 dni na rejestrację JDG w CEIDG.`;
    } else if (utilizationPct >= 95) {
      barClass = 'crit';
      severity = 'danger';
      badge = '🔴 ALARM ≥95%';
      statusMsg = `Krytycznie blisko progu (${utilizationPct}%) — zostało tylko ${fmtPln(remainingPln, 2)}!`;
    } else if (utilizationPct >= 85) {
      barClass = 'danger';
      severity = 'high';
      badge = '🟠 UWAGA ≥85%';
      statusMsg = `Wykorzystano ${utilizationPct}% limitu — zapas tylko ${fmtPln(remainingPln, 2)}. Kontroluj wystawki!`;
    } else if (utilizationPct >= 70) {
      barClass = 'warn';
      severity = 'warning';
      badge = '⚠️ OSTRZEŻENIE ≥70%';
      statusMsg = `Przekroczono próg 70% (${utilizationPct}%) — zostało ${fmtPln(remainingPln, 2)} w tym kwartale.`;
    }

    return {
      year: targetYear,
      periodLabel,
      limitPln,
      baseRevenuePln,
      baseSalesCount,
      extraSimPln: extraRev,
      projectedRevenuePln,
      utilizationPct,
      remainingPln,
      overLimitPln,
      barClass,
      severity,
      badge,
      statusMsg,
      dac7: {
        maxTx: maxDac7Tx,
        maxTxLimit: dac7MaxTxLimit,
        maxRevPln: r2(maxDac7Rev + extraRev),
        maxRevLimitPln: dac7MaxRevPln,
        topPlatform: dac7TopPlatform,
        triggeredCount: dac7TriggeredCount,
        willTriggerWithSim: dac7TriggeredCount > 0 || (maxDac7Rev + extraRev) > dac7MaxRevPln,
      },
    };
  }

  function mountNdg2026Bar(containerEl, opts = {}) {
    if (!containerEl) return null;
    const state = {
      portfolioItems: Array.isArray(opts.portfolioItems) ? opts.portfolioItems : [],
      year: Number(opts.year) || 2026,
      simAddRev: 0,
      simInputId: opts.simInputId || 'ndgSimAddRev',
    };

    function buildVisualHtml(m) {
      const fillWidth = Math.min(100, Math.max(0, m.utilizationPct));
      const dac7BadgeCls = m.dac7.willTriggerWithSim ? 'tag-af-CAUTION' : 'tag-af-SAFE';
      const dac7Text = m.dac7.willTriggerWithSim
        ? `⚠️ DAC7: ${m.dac7.maxTx}/30 szt. • ${fmtPln(m.dac7.maxRevPln)} / 2 000 €`
        : `✅ DAC7: ${m.dac7.maxTx}/30 szt. • ${fmtPln(m.dac7.maxRevPln)} / 2 000 €`;

      return `
        <div class="pro-head-row">
          <h3 style="margin:0;">🇵🇱 Pasek Limitu NDG ${m.year} (${esc(m.periodLabel)} • Limit ${fmtPln(m.limitPln, 2)} / kw.)</h3>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
            <span class="tag ${dac7BadgeCls}" title="Próg raportowania platform DAC7 do KAS: 30 transakcji lub 2 000 EUR rocznie">${esc(dac7Text)}</span>
            <span class="tag ${m.severity === 'ok' ? 'tag-af-SAFE' : (m.severity === 'warning' ? 'tag-af-CAUTION' : 'tag-af-HIGH_RISK')}">${esc(m.badge)} (${m.utilizationPct}%)</span>
          </div>
        </div>

        <div class="pro-ndg-summary">
          <span>Przychód bazowy: <b>${fmtPln(m.baseRevenuePln, 2)}</b> (${m.baseSalesCount} szt.)</span>
          ${m.extraSimPln > 0 ? `<span style="color:var(--blue);">+ Symulacja: <b>+${fmtPln(m.extraSimPln)}</b> = <b>${fmtPln(m.projectedRevenuePln, 2)}</b></span>` : ''}
          <span>Zapas kwartału: <b style="color:${m.remainingPln > 0 ? 'var(--green)' : 'var(--red)'}">${fmtPln(m.remainingPln, 2)}</b></span>
        </div>

        <div class="pro-ndg-track-wrap" aria-label="Wykorzystanie limitu NDG ${m.year}">
          <div class="ndg-bar-track pro-ndg-track">
            <div class="ndg-bar-fill ${esc(m.barClass)}" style="width:${fillWidth}%;"></div>
            <span class="pro-ndg-tick" style="left:70%;" title="Próg 70%: ${fmtPln(m.limitPln * 0.7)}"></span>
            <span class="pro-ndg-tick" style="left:85%;" title="Próg 85%: ${fmtPln(m.limitPln * 0.85)}"></span>
            <span class="pro-ndg-tick" style="left:95%;" title="Próg 95%: ${fmtPln(m.limitPln * 0.95)}"></span>
          </div>
          <div class="pro-ndg-ticks-labels">
            <span style="left:0%;">0%</span>
            <span style="left:70%;color:var(--yellow);">70%</span>
            <span style="left:85%;color:#fb923c;">85%</span>
            <span style="left:95%;color:var(--red);">95%</span>
            <span style="right:0%;left:auto;transform:none;color:var(--red);font-weight:800;">100%</span>
          </div>
        </div>`;
    }

    function buildBannerHtml(m) {
      return `<div class="fin-banner ${esc(m.severity)}" style="margin-top:8px;">${esc(m.badge)} — ${esc(m.statusMsg)}</div>`;
    }

    function updateDynamic() {
      const m = computeNdg2026Metrics(state.portfolioItems, state.year, state.simAddRev);
      const visEl = containerEl.querySelector('[data-ndg-visual]');
      const banEl = containerEl.querySelector('[data-ndg-banner]');
      if (!visEl || !banEl) {
        mountShell();
        return;
      }
      visEl.innerHTML = buildVisualHtml(m);
      banEl.innerHTML = buildBannerHtml(m);
    }

    function mountShell() {
      const m = computeNdg2026Metrics(state.portfolioItems, state.year, state.simAddRev);
      containerEl.innerHTML = `
        <div class="panel-box pro-ndg-widget">
          <div data-ndg-visual>${buildVisualHtml(m)}</div>
          <div class="pro-ndg-sim-row">
            <label for="${esc(state.simInputId)}" style="font-size:12px;font-weight:700;color:var(--muted);">
              🧮 Symuluj dodatkowe sprzedaże (+X zł):
            </label>
            <input type="range" class="pro-range" data-ndg-range min="0" max="12000" step="100" value="${Math.min(12000, Math.round(state.simAddRev))}">
            <input type="number" id="${esc(state.simInputId)}" class="input" min="0" max="50000" step="50" value="${Math.round(state.simAddRev)}" style="max-width:130px;min-height:34px;padding:5px 8px;">
            <button type="button" class="btn pro-btn-sm" data-ndg-reset>Reset 0 zł</button>
          </div>
          <div data-ndg-banner>${buildBannerHtml(m)}</div>
        </div>`;

      const numInput = containerEl.querySelector(`#${state.simInputId}`);
      const rangeInput = containerEl.querySelector('[data-ndg-range]');
      const resetBtn = containerEl.querySelector('[data-ndg-reset]');

      if (rangeInput) {
        rangeInput.addEventListener('input', (e) => {
          state.simAddRev = Math.max(0, num(e.target.value, 0));
          if (numInput) numInput.value = String(Math.round(state.simAddRev));
          updateDynamic();
        });
      }
      if (numInput) {
        numInput.addEventListener('input', (e) => {
          state.simAddRev = Math.max(0, num(e.target.value, 0));
          if (rangeInput) rangeInput.value = String(Math.min(12000, Math.round(state.simAddRev)));
          updateDynamic();
        });
      }
      if (resetBtn) {
        resetBtn.addEventListener('click', () => {
          state.simAddRev = 0;
          if (numInput) numInput.value = '0';
          if (rangeInput) rangeInput.value = '0';
          updateDynamic();
        });
      }
    }

    mountShell();
    return {
      rerender: updateDynamic,
      updatePortfolio(newItems) {
        state.portfolioItems = Array.isArray(newItems) ? newItems : [];
        updateDynamic();
      },
      getState: () => ({ ...state }),
    };
  }

  // ============================================================================
  // 5. MACIERZ POKRYCIA 43 SKLEPÓW PL/EU (MARKI + TIER 1/2/3 + WARSTWY + 1-KLIK CMD)
  // ============================================================================

  function resolveMaster43Catalog(storeCatalog) {
    if (Array.isArray(storeCatalog) && storeCatalog.length) return storeCatalog;
    const deps = resolveDeps();
    if (deps.storeSmokeMatrix && Array.isArray(deps.storeSmokeMatrix.MASTER_43_STORE_CATALOG)) {
      return deps.storeSmokeMatrix.MASTER_43_STORE_CATALOG;
    }
    return FALLBACK_43_STORES;
  }

  function buildTier1CommandForStores(stores) {
    const deps = resolveDeps();
    const t1 = stores.filter((s) => Number(s.tier) === 1);
    if (deps.storeSmokeMatrix && typeof deps.storeSmokeMatrix.buildRunnerCommand === 'function') {
      return deps.storeSmokeMatrix.buildRunnerCommand(t1);
    }
    const csv = t1.map((s) => s.id).join(',');
    return csv ? `python3 -m scrapers.runner --stores ${csv}` : '';
  }

  function mountStoreCoverageMatrix(containerEl, opts = {}) {
    if (!containerEl) return null;
    const rawCatalog = resolveMaster43Catalog(opts.storeCatalog);
    const catalog = rawCatalog.map((s) => ({
      ...s,
      brands: Array.isArray(s.brands) && s.brands.length
        ? s.brands
        : (STORE_BRAND_COVERAGE[s.id] || ALL_SIX_BRANDS),
    }));

    const state = {
      search: '',
      brand: '',
      tier: 0, // 0 = all, 1, 2, 3
      layer: '', // '' | pl_retail | eu_retail | pl_resale
    };

    const countByTier = {
      1: catalog.filter((s) => Number(s.tier) === 1).length,
      2: catalog.filter((s) => Number(s.tier) === 2).length,
      3: catalog.filter((s) => Number(s.tier) === 3).length,
    };
    const tier1Cmd = buildTier1CommandForStores(catalog);

    function getFiltered() {
      const q = state.search.trim().toLowerCase();
      return catalog.filter((s) => {
        if (state.tier && Number(s.tier) !== state.tier) return false;
        if (state.layer && s.layer !== state.layer) return false;
        if (state.brand && !(s.brands || []).includes(state.brand)) return false;
        if (q) {
          const hay = `${s.id} ${s.name} ${s.country} ${s.currency} ${s.extraction} ${s.customsNote || ''} ${(s.brands || []).join(' ')}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    }

    function layerBadge(layer) {
      if (layer === 'pl_retail') return '<span class="tag tag-best-plat">🇵🇱 PL Retail</span>';
      if (layer === 'eu_retail') return '<span class="tag tag-bench">🇪🇺 EU Retail</span>';
      return '<span class="tag tag-af-CAUTION">♻️ PL Resale</span>';
    }

    function tierBadge(tier) {
      if (Number(tier) === 1) return '<span class="tag tag-af-SAFE">🟢 Tier 1 Direct</span>';
      if (Number(tier) === 2) return '<span class="tag tag-af-CAUTION">🟡 Tier 2 Header</span>';
      return '<span class="tag tag-af-HIGH_RISK">🔴 Tier 3 WAF/JS</span>';
    }

    function customsCell(s) {
      const note = String(s.customsNote || '');
      if (/DDU/i.test(note) || s.currency === 'GBP') {
        return `<span class="tag tag-customs-ddu" title="${esc(note)}">UK DDU +VAT/cło!</span>`;
      }
      if (/DDP/i.test(note)) {
        return `<span class="tag tag-customs-ddp" title="${esc(note)}">UK DDP</span>`;
      }
      return `<span class="tag tag-customs-eu" title="${esc(note)}">0% cła PL/UE</span>`;
    }

    function render() {
      const list = getFiltered();

      const brandPills = [''].concat(RESELL_BRANDS).map((b) => `
        <button type="button" class="pill ${state.brand === b ? 'active' : ''}" data-sc-brand="${esc(b)}" data-brand="${esc(b)}">${b ? esc(b) : 'Wszystkie marki'}</button>
      `).join('');

      const tierPills = [
        { val: 0, label: `Wszystkie (${catalog.length})`, cls: '' },
        { val: 1, label: `🟢 Tier 1 Direct HTTP (${countByTier[1]})`, cls: 'hot' },
        { val: 2, label: `🟡 Tier 2 Header/Cookie (${countByTier[2]})`, cls: 'shield' },
        { val: 3, label: `🔴 Tier 3 Playwright/Proxy (${countByTier[3]})`, cls: '' },
      ].map((t) => `
        <button type="button" class="pill ${t.cls} ${state.tier === t.val ? 'active' : ''}" data-sc-tier="${t.val}" data-tier="${t.val}">${esc(t.label)}</button>
      `).join('');

      const layerPills = [
        { val: '', label: 'Wszystkie warstwy' },
        { val: 'pl_retail', label: '🇵🇱 PL Retail' },
        { val: 'eu_retail', label: '🇪🇺 EU Retail' },
        { val: 'pl_resale', label: '♻️ PL Resale' },
      ].map((l) => `
        <button type="button" class="pill ${state.layer === l.val ? 'active' : ''}" data-sc-layer="${esc(l.val)}">${esc(l.label)}</button>
      `).join('');

      const rows = list.map((s) => {
        const brandTags = (s.brands || []).map((b) => `<span class="pro-mini-brand">${esc(b)}</span>`).join('');
        const storeTitle = s.sampleUrl
          ? `<a href="${esc(s.sampleUrl)}" target="_blank" rel="noopener noreferrer" style="text-decoration:underline;text-decoration-color:rgba(56,189,248,.4);">${esc(s.name)} ↗</a>`
          : esc(s.name);
        return `
          <tr data-tier-row="${Number(s.tier || 0)}">
            <td><b>${storeTitle}</b><br><span class="pro-mono">${esc(s.id)}</span></td>
            <td>${layerBadge(s.layer)}<br><span class="pro-sub">${esc(s.country || '—')} / ${esc(s.currency || 'PLN')}</span></td>
            <td>${tierBadge(s.tier)}</td>
            <td><div class="pro-brand-wrap">${brandTags}</div></td>
            <td><span class="pro-mono">${esc(s.extraction || 'html')}</span></td>
            <td>${Number(s.defaultRateLimitMs || s.rateLimitMs || 1200)} ms</td>
            <td>${customsCell(s)}</td>
          </tr>`;
      }).join('');

      containerEl.innerHTML = `
        <div class="panel-box pro-stores-box">
          <div class="pro-head-row">
            <h3 style="margin:0;">🏪 Macierz Pokrycia ${catalog.length} Sklepów PL / EU (Anti-Bot Tier 1 / 2 / 3)</h3>
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
              <span class="pro-sub" style="font-weight:700;">Dopasowano: <b>${list.length}</b> / ${catalog.length}</span>
              <button type="button" class="btn btn-buy pro-btn-sm" data-sc-copy-tier1>📋 Kopiuj komendę Tier 1 (${countByTier[1]} sklepów)</button>
            </div>
          </div>

          <div class="pro-filter-stack">
            <div class="filter-row">
              <input type="search" class="input" data-sc-search placeholder="Szukaj sklepu (np. BSTN, Sportano, UK, Shopify, Tier)..." value="${esc(state.search)}" autocomplete="off">
            </div>
            <div class="pills" aria-label="Filtr marki">${brandPills}</div>
            <div class="pills" aria-label="Filtr Tier">${tierPills}</div>
            <div class="pills" aria-label="Filtr warstwy">${layerPills}</div>
          </div>

          <div class="table-wrap" style="margin-top:10px;">
            ${rows
              ? `<table>
                  <thead><tr><th>Sklep</th><th>Warstwa / Kraj</th><th>Tier</th><th>Marki</th><th>Ekstrakcja</th><th>Rate Limit</th><th>Cło / Import PL</th></tr></thead>
                  <tbody>${rows}</tbody>
                </table>`
              : '<div class="empty">Brak sklepów pasujących do wybranych filtrów.</div>'}
          </div>
        </div>`;

      const searchInp = containerEl.querySelector('[data-sc-search]');
      if (searchInp) {
        searchInp.addEventListener('input', (e) => {
          state.search = e.target.value;
          const pos = searchInp.selectionStart;
          render();
          const fresh = containerEl.querySelector('[data-sc-search]');
          if (fresh) {
            fresh.focus();
            if (typeof pos === 'number') {
              try { fresh.setSelectionRange(pos, pos); } catch {}
            }
          }
        });
      }
      containerEl.querySelectorAll('[data-sc-brand]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.brand = btn.getAttribute('data-sc-brand') || '';
          render();
        });
      });
      containerEl.querySelectorAll('[data-sc-tier]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.tier = Number(btn.getAttribute('data-sc-tier') || 0);
          render();
        });
      });
      containerEl.querySelectorAll('[data-sc-layer]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.layer = btn.getAttribute('data-sc-layer') || '';
          render();
        });
      });
      const copyBtn = containerEl.querySelector('[data-sc-copy-tier1]');
      if (copyBtn) {
        copyBtn.addEventListener('click', () => {
          copyTextSafe(tier1Cmd, () => {
            if (typeof opts.onCopyCommand === 'function') opts.onCopyCommand(tier1Cmd);
          });
        });
      }
    }

    render();
    return {
      rerender: render,
      getFilteredStores: getFiltered,
      getTier1Command: () => tier1Cmd,
    };
  }

  // ============================================================================
  // 6. WYSZUKIWALNA WATCHLISTA TOP 150 SKU (`mountWatchlist150`)
  // ============================================================================

  function mountWatchlist150(containerEl, opts = {}) {
    if (!containerEl) return null;
    const models = normalizeBenchmarksModels(opts.benchmarks);
    const isFallbackData = !(opts.benchmarks && ((Array.isArray(opts.benchmarks) && opts.benchmarks.length) || (Array.isArray(opts.benchmarks.models) && opts.benchmarks.models.length)));

    const state = {
      search: '',
      brand: '',
      tier: '', // '' | S | A | B
      sort: 'tier', // tier | resell_desc | target_asc | speed_asc | margin_desc
    };

    const tierRank = { S: 0, A: 1, B: 2, C: 3 };

    function getFiltered() {
      const q = state.search.trim().toLowerCase();
      const filtered = models.filter((m) => {
        if (!m || typeof m !== 'object') return false;
        if (state.brand && m.brand !== state.brand) return false;
        if (state.tier && String(m.demand_tier || '').toUpperCase() !== state.tier) return false;
        if (q) {
          const alts = Array.isArray(m.alt_skus) ? m.alt_skus.join(' ') : '';
          const hay = `${m.sku || ''} ${alts} ${m.brand || ''} ${m.model || ''} ${m.colorway || ''} ${m.best_platform_hint || ''}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      filtered.sort((a, b) => {
        const ah = (a.sizes && a.sizes.HOT) || {};
        const bh = (b.sizes && b.sizes.HOT) || {};
        if (state.sort === 'resell_desc') return num(bh.market_resale_pln) - num(ah.market_resale_pln);
        if (state.sort === 'target_asc') return num(ah.target_buy_pln, 99999) - num(bh.target_buy_pln, 99999);
        if (state.sort === 'speed_asc') return num(ah.est_sell_days, 99) - num(bh.est_sell_days, 99);
        if (state.sort === 'margin_desc') {
          const ma = num(ah.break_even_buy_pln) - num(ah.target_buy_pln);
          const mb = num(bh.break_even_buy_pln) - num(bh.target_buy_pln);
          return mb - ma;
        }
        const td = (tierRank[a.demand_tier] ?? 9) - (tierRank[b.demand_tier] ?? 9);
        if (td !== 0) return td;
        return num(bh.market_resale_pln) - num(ah.market_resale_pln);
      });
      return filtered;
    }

    function fakeRiskBadge(level) {
      const lv = String(level || 'medium').toLowerCase();
      if (lv === 'extreme') return '<span class="tag tag-af-HIGH_RISK">🚨 EXTREME</span>';
      if (lv === 'high') return '<span class="tag tag-af-CAUTION">⚠️ HIGH</span>';
      if (lv === 'low') return '<span class="tag tag-af-SAFE">🛡️ LOW</span>';
      return '<span class="tag tag-grade-B">🔍 MEDIUM</span>';
    }

    function demandBadge(tier) {
      const t = String(tier || 'A').toUpperCase();
      if (t === 'S') return '<span class="tag tag-grade-S">TIER S</span>';
      if (t === 'A') return '<span class="tag tag-grade-A">TIER A</span>';
      return '<span class="tag tag-grade-B">TIER B</span>';
    }

    function render() {
      const list = getFiltered();
      const brandCounts = new Map();
      for (const m of models) {
        brandCounts.set(m.brand, (brandCounts.get(m.brand) || 0) + 1);
      }

      const brandPills = [''].concat(RESELL_BRANDS).map((b) => {
        const cnt = b ? (brandCounts.get(b) || 0) : models.length;
        return `<button type="button" class="pill ${state.brand === b ? 'active' : ''}" data-wl-brand="${esc(b)}">${b ? `${esc(b)} (${cnt})` : `Wszystkie (${cnt})`}</button>`;
      }).join('');

      const tierPills = [
        { val: '', label: 'Wszystkie Tiery' },
        { val: 'S', label: '🔥 Tier S' },
        { val: 'A', label: '⭐ Tier A' },
        { val: 'B', label: '📦 Tier B' },
      ].map((t) => `
        <button type="button" class="pill ${t.val === 'S' ? 'hot' : ''} ${state.tier === t.val ? 'active' : ''}" data-wl-tier="${esc(t.val)}">${esc(t.label)}</button>
      `).join('');

      const rows = list.map((m, idx) => {
        const hot = (m.sizes && m.sizes.HOT) || {};
        const mid = (m.sizes && m.sizes.MID) || {};
        const brick = (m.sizes && m.sizes.BRICK) || {};
        const alts = Array.isArray(m.alt_skus) && m.alt_skus.length ? `Alt: ${m.alt_skus.slice(0, 2).join(', ')}` : '';
        return `
          <tr>
            <td>
              <span class="pro-mono" style="font-weight:800;">${esc(m.sku)}</span>
              ${alts ? `<br><span class="pro-sub">${esc(alts)}</span>` : ''}
            </td>
            <td>
              ${demandBadge(m.demand_tier)} <b>${esc(m.brand)} ${esc(m.model)}</b>
              <br><span class="pro-sub">${esc(m.colorway || '')} • Retail ${fmtPln(m.retail_pln)} • 🎯 ${esc(m.best_platform_hint || 'vinted')}</span>
            </td>
            <td>
              <b style="color:var(--green);">HOT ${fmtPln(hot.market_resale_pln)}</b>
              <br><span class="pro-sub">MID ${fmtPln(mid.market_resale_pln)} • BRICK ${fmtPln(brick.market_resale_pln)}</span>
            </td>
            <td><b>${fmtPln(hot.break_even_buy_pln)}</b></td>
            <td style="color:var(--green);font-weight:800;">≤ ${fmtPln(hot.target_buy_pln)}</td>
            <td><b>~${hot.est_sell_days || '?'} dni</b></td>
            <td>${fakeRiskBadge(m.fake_risk_level)}</td>
            <td><button type="button" class="btn btn-buy pro-btn-sm" data-wl-eval="${idx}">⚡ Oceń</button></td>
          </tr>`;
      }).join('');

      containerEl.innerHTML = `
        <div class="panel-box pro-watchlist-box">
          <div class="pro-head-row">
            <h3 style="margin:0;">📋 Watchlista Top ${models.length} SKU Resell Bible 2026</h3>
            <span class="pro-sub" style="font-weight:700;">
              Wyświetlono <b>${list.length}</b> z ${models.length} SKU
              ${isFallbackData ? ' (tryb podglądu szablonu)' : ''}
            </span>
          </div>

          <div class="pro-filter-stack">
            <div class="filter-row">
              <input type="search" class="input" data-wl-search placeholder="Szukaj SKU (np. DD1391-100, M2002RDA, L41086600), modelu, kolorystyki..." value="${esc(state.search)}" autocomplete="off">
              <select class="select" data-wl-sort aria-label="Sortowanie Watchlisty">
                <option value="tier" ${state.sort === 'tier' ? 'selected' : ''}>Sort: Tier S→B + Resell ↓</option>
                <option value="resell_desc" ${state.sort === 'resell_desc' ? 'selected' : ''}>Sort: Najwyższy Resell HOT ↓</option>
                <option value="target_asc" ${state.sort === 'target_asc' ? 'selected' : ''}>Sort: Najniższy Target Buy ↑</option>
                <option value="speed_asc" ${state.sort === 'speed_asc' ? 'selected' : ''}>Sort: Najszybsza rotacja ↑</option>
                <option value="margin_desc" ${state.sort === 'margin_desc' ? 'selected' : ''}>Sort: Największy bufor marży ↓</option>
              </select>
            </div>
            <div class="pills" aria-label="Marki Watchlisty">${brandPills}</div>
            <div class="pills" aria-label="Tiery Watchlisty">${tierPills}</div>
          </div>

          <div class="table-wrap" style="margin-top:10px;">
            ${rows
              ? `<table>
                  <thead><tr><th>SKU</th><th>Model / Kolorystyka</th><th>Resell HOT / MID / BRICK</th><th>Break-Even</th><th>Target Buy</th><th>Rotacja</th><th>Ryzyko Fake</th><th>Akcja</th></tr></thead>
                  <tbody>${rows}</tbody>
                </table>`
              : '<div class="empty">Brak SKU pasujących do wyszukiwania.</div>'}
          </div>
        </div>`;

      const searchInp = containerEl.querySelector('[data-wl-search]');
      if (searchInp) {
        searchInp.addEventListener('input', (e) => {
          state.search = e.target.value;
          const pos = searchInp.selectionStart;
          render();
          const fresh = containerEl.querySelector('[data-wl-search]');
          if (fresh) {
            fresh.focus();
            if (typeof pos === 'number') {
              try { fresh.setSelectionRange(pos, pos); } catch {}
            }
          }
        });
      }
      const sortSel = containerEl.querySelector('[data-wl-sort]');
      if (sortSel) {
        sortSel.addEventListener('change', (e) => {
          state.sort = e.target.value;
          render();
        });
      }
      containerEl.querySelectorAll('[data-wl-brand]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.brand = btn.getAttribute('data-wl-brand') || '';
          render();
        });
      });
      containerEl.querySelectorAll('[data-wl-tier]').forEach((btn) => {
        btn.addEventListener('click', () => {
          state.tier = btn.getAttribute('data-wl-tier') || '';
          render();
        });
      });
      containerEl.querySelectorAll('[data-wl-eval]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const model = list[Number(btn.getAttribute('data-wl-eval'))];
          if (!model) return;
          if (typeof opts.onSelectSku === 'function') {
            opts.onSelectSku(model);
          } else if (typeof window !== 'undefined' && window.location) {
            const hot = (model.sizes && model.sizes.HOT) || {};
            window.location.href = buildQuickFlipHref({
              sku: model.sku,
              price: hot.target_buy_pln || model.retail_pln || '',
              currency: 'PLN',
              size: '43',
              title: `${model.brand} ${model.model} ${model.colorway || ''}`,
            });
          }
        });
      });
    }

    render();
    return {
      rerender: render,
      getFilteredModels: getFiltered,
    };
  }

  return {
    RESELL_BRANDS,
    STORE_BRAND_COVERAGE,
    buildQuickFlipHref,
    buildSimulatedDealsFromBenchmarks,
    buildAllocatorCandidates,
    computeNdg2026Metrics,
    computeSniperCardEnrichment,
    mountCapitalAllocator,
    mountNdg2026Bar,
    mountStoreCoverageMatrix,
    mountWatchlist150,
  };
});

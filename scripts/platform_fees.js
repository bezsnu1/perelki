/**
 * Realistyczny kalkulator prowizji, podatków i opłat dla 6 platform resellu PL/EU:
 *   1. Vinted PL         (0% prowizji sprzedającego + bufor negocjacji)
 *   2. OLX Polska        (0% prowizji bazowej + wyższy bufor negocjacji / opcjonalne wyróżnienie)
 *   3. Allegro Lokalnie  (7,9% prowizji z limitem 50 zł + dopłata Smart + negocjacje)
 *   4. StockX EU         (poziomy sprzedawcy L1–L5: 9,0%–7,0%, min. 22 zł + 3% processing + UPS EU + FX)
 *   5. GOAT / Alias EU   (9,5%–25% zależnie od ratingu + opłata stała 24 zł + 2,9% cash-out + UPS EU + FX)
 *   6. Klekt / Restocks  (10% prowizji + 2,5% payout + 42 zł wysyłka EU + FX)
 *
 * Obsługuje również polskie formy opodatkowania (brak / prywatnie >6m / ryczałt 3% / NDG PIT 12% /
 * JDG skala 21% / JDG liniowy 23,9%), koszt pakowania, spread FX, bufor ryzyka zwrotu,
 * wyliczanie Break-Even Buy Price i Target Buy Price oraz automatyczny wybór najbardziej
 * zyskownej platformy sprzedaży.
 *
 * Działa w Node.js (CommonJS) oraz w przeglądarce (globalThis.PerelkiPlatformFees).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiPlatformFees = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const STOCKX_LEVELS = {
    1: { commissionPct: 0.09, shippingPln: 35.0, label: 'Level 1 (9,0%)' },
    2: { commissionPct: 0.085, shippingPln: 35.0, label: 'Level 2 (8,5%)' },
    3: { commissionPct: 0.08, shippingPln: 35.0, label: 'Level 3 (8,0%)' },
    4: { commissionPct: 0.075, shippingPln: 22.0, label: 'Level 4 (7,5%)' },
    5: { commissionPct: 0.07, shippingPln: 22.0, label: 'Level 5 (7,0%)' },
  };

  const PLATFORMS = {
    vinted: {
      id: 'vinted',
      label: 'Vinted PL',
      region: 'PL',
      commissionPct: 0.0,
      commissionCapPln: null,
      minCommissionPln: 0.0,
      processingPct: 0.0,
      payoutCashoutPct: 0.0,
      fixedFeePln: 0.0,
      outboundShippingPln: 0.0,
      defaultNegotiationPct: 0.06,
      fxSpreadPct: 0.0,
      requiresDsBox: false,
      acceptsNoBox: true,
      acceptsUsed: true,
      acceptsBGrade: true,
      supportsApparel: true,
      notes: '0% prowizji sprzedającego (ochronę kupujących opłaca kupujący), bufor na negocjacje 6%.',
    },
    olx: {
      id: 'olx',
      label: 'OLX Polska',
      region: 'PL',
      commissionPct: 0.0,
      commissionCapPln: null,
      minCommissionPln: 0.0,
      processingPct: 0.0,
      payoutCashoutPct: 0.0,
      fixedFeePln: 0.0,
      outboundShippingPln: 0.0,
      defaultNegotiationPct: 0.08,
      fxSpreadPct: 0.0,
      requiresDsBox: false,
      acceptsNoBox: true,
      acceptsUsed: true,
      acceptsBGrade: true,
      supportsApparel: true,
      notes: '0% prowizji od sprzedaży, wyższy bufor negocjacji 8% (opcjonalny koszt pakietu/wyróżnienia).',
    },
    allegro_lokalnie: {
      id: 'allegro_lokalnie',
      label: 'Allegro Lokalnie',
      region: 'PL',
      commissionPct: 0.079,
      commissionCapPln: 50.0,
      minCommissionPln: 0.0,
      processingPct: 0.0,
      payoutCashoutPct: 0.0,
      fixedFeePln: 3.99,
      outboundShippingPln: 0.0,
      defaultNegotiationPct: 0.03,
      fxSpreadPct: 0.0,
      requiresDsBox: false,
      acceptsNoBox: true,
      acceptsUsed: true,
      acceptsBGrade: true,
      supportsApparel: true,
      notes: '7,9% prowizji Kup Teraz (max 50 zł) + 3,99 zł średniej dopłaty Smart + 3% bufora negocjacji.',
    },
    stockx: {
      id: 'stockx',
      label: 'StockX EU',
      region: 'EU',
      commissionPct: 0.09,
      commissionCapPln: null,
      minCommissionPln: 22.0,
      processingPct: 0.03,
      payoutCashoutPct: 0.0,
      fixedFeePln: 0.0,
      outboundShippingPln: 35.0,
      defaultNegotiationPct: 0.0,
      fxSpreadPct: 0.015,
      requiresDsBox: true,
      acceptsNoBox: false,
      acceptsUsed: false,
      acceptsBGrade: false,
      supportsApparel: true,
      notes: 'Poziomy L1–L5 (9%–7%, min. 22 zł) + 3% opłaty transakcyjnej + wysyłka UPS EU + 1,5% FX. Tylko DS z pudełkiem.',
    },
    goat: {
      id: 'goat',
      label: 'GOAT / Alias EU',
      region: 'EU',
      commissionPct: 0.095,
      commissionCapPln: null,
      minCommissionPln: 0.0,
      processingPct: 0.0,
      payoutCashoutPct: 0.029,
      fixedFeePln: 24.0,
      outboundShippingPln: 35.0,
      defaultNegotiationPct: 0.0,
      fxSpreadPct: 0.015,
      requiresDsBox: false,
      acceptsNoBox: true,
      acceptsUsed: true,
      acceptsBGrade: true,
      supportsApparel: false,
      notes: '9,5% prowizji (rating ≥90) + 24 zł opłaty stałej + 2,9% cash-out + 35 zł wysyłka EU + 1,5% FX. Akceptuje też Used/No Box.',
    },
    klekt_restocks: {
      id: 'klekt_restocks',
      label: 'Klekt / Restocks EU',
      region: 'EU',
      commissionPct: 0.10,
      commissionCapPln: null,
      minCommissionPln: 0.0,
      processingPct: 0.025,
      payoutCashoutPct: 0.0,
      fixedFeePln: 0.0,
      outboundShippingPln: 42.0,
      defaultNegotiationPct: 0.0,
      fxSpreadPct: 0.015,
      requiresDsBox: true,
      acceptsNoBox: false,
      acceptsUsed: false,
      acceptsBGrade: false,
      supportsApparel: false,
      notes: '10% prowizji konsygnacyjnej + 2,5% opłaty wypłaty + 42 zł wysyłki EU + 1,5% FX. Tylko DS z oryginalnym pudełkiem.',
    },
  };

  const TAX_MODELS = {
    none: { id: 'none', label: 'Bez podatku (brutto przed PIT)', base: 'none', rate: 0.0 },
    private_6m: { id: 'private_6m', label: 'Prywatnie >6 mies. (0% PIT)', base: 'none', rate: 0.0 },
    ryczalt_3: { id: 'ryczalt_3', label: 'JDG Ryczałt 3% (od przychodu)', base: 'revenue', rate: 0.03 },
    ndg_pit12: { id: 'ndg_pit12', label: 'Działalność nierejestrowana (PIT 12% od dochodu)', base: 'profit', rate: 0.12 },
    jdg_skala: { id: 'jdg_skala', label: 'JDG Skala (12% PIT + 9% zdrowotna od dochodu)', base: 'profit', rate: 0.21 },
    jdg_liniowy: { id: 'jdg_liniowy', label: 'JDG Liniowy (19% PIT + 4,9% zdrowotna od dochodu)', base: 'profit', rate: 0.239 },
  };

  const RETURN_RISK_PROFILES = {
    none: { rate: 0.0, min: 0.0, max: 0.0, label: 'brak (0 zł)' },
    pl: { rate: 0.025, min: 2.0, max: 15.0, label: 'niskie — sklep PL (2,5%)' },
    de_cz: { rate: 0.05, min: 4.0, max: 25.0, label: 'średnie — DE/CZ/AT (5%)' },
    eu: { rate: 0.075, min: 6.0, max: 35.0, label: 'wysokie — UE/UK (7,5%)' },
    local: { rate: 0.10, min: 5.0, max: 40.0, label: 'wysokie — ogłoszenie prywatne, brak zwrotu (10%)' },
  };

  function r2(val) {
    const v = Number(val);
    if (!Number.isFinite(v)) return 0;
    return Math.sign(v) * Math.round(Math.abs(v) * 100 + 1e-9) / 100;
  }

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '' || typeof val === 'boolean') return fallback;
    const n = Number(String(val).trim().replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  }

  function conditionMultiplier(condition = 'DS', category = 'footwear') {
    const c = String(condition || 'DS').toUpperCase();
    const isShoe = category === 'footwear' || category === 'shoe';
    const map = {
      DS: 1.0,
      NEW_NO_TAG: 0.9,
      NO_BOX: isShoe ? 0.85 : 0.95,
      B_GRADE: 0.68,
      USED: 0.62,
    };
    return map[c] ?? 1.0;
  }

  function goatCommissionPct(sellerRating = 95) {
    const r = num(sellerRating, 95);
    if (r >= 90) return 0.095;
    if (r >= 70) return 0.15;
    if (r >= 50) return 0.20;
    return 0.25;
  }

  function calcReturnRiskPln(buyPricePln, origin = 'pl') {
    const buy = Math.max(0, num(buyPricePln, 0));
    if (buy <= 0) return 0;
    const prof = RETURN_RISK_PROFILES[origin] || RETURN_RISK_PROFILES.pl;
    if (prof.rate <= 0) return 0;
    return r2(Math.min(prof.max, Math.max(prof.min, buy * prof.rate)));
  }

  function isPlatformEligible(platformId, { condition = 'DS', category = 'footwear' } = {}) {
    const p = PLATFORMS[platformId];
    if (!p) return { eligible: false, reason: 'Nieznana platforma' };
    const cond = String(condition || 'DS').toUpperCase();
    const isApparel = category === 'apparel';
    if (isApparel && !p.supportsApparel) {
      return { eligible: false, reason: `${p.label} obsługuje głównie obuwie (brak wsparcia dla odzieży)` };
    }
    if (p.requiresDsBox && cond !== 'DS') {
      return { eligible: false, reason: `${p.label} wymaga wyłącznie stanu DS z oryginalnym pudełkiem (obecny stan: ${cond})` };
    }
    if (cond === 'NO_BOX' && !p.acceptsNoBox) {
      return { eligible: false, reason: `${p.label} nie akceptuje par bez pudełka` };
    }
    if (cond === 'USED' && !p.acceptsUsed) {
      return { eligible: false, reason: `${p.label} nie akceptuje rzeczy używanych` };
    }
    if (cond === 'B_GRADE' && !p.acceptsBGrade) {
      return { eligible: false, reason: `${p.label} nie akceptuje B-grade / defektów` };
    }
    return { eligible: true, reason: '' };
  }

  /**
   * Oblicza dokładny bilans finansowy (prowizje, opłaty, wysyłka, pakowanie, FX, zwrot, podatek)
   * dla jednej platformy resellu.
   */
  function calculatePlatformNet(platformId, opts = {}) {
    const p = PLATFORMS[platformId];
    if (!p) {
      throw new Error(`Unsupported platform: ${platformId}`);
    }

    const buyPricePln = Math.max(0, num(opts.buyPricePln, 0));
    const inboundShippingPln = Math.max(0, num(opts.inboundShippingPln, 0));
    const buyCurrency = String(opts.buyCurrency || 'PLN').toUpperCase();
    const buyFxSpreadPln = buyCurrency !== 'PLN' ? r2((buyPricePln + inboundShippingPln) * 0.015) : 0.0;

    const category = opts.category === 'apparel' ? 'apparel' : 'footwear';
    const condition = String(opts.condition || 'DS').toUpperCase();
    const salePriceRawPln = Math.max(0, num(opts.salePricePln, 0));
    const applyCondDiscount = opts.salePriceIsConditionAdjusted ? false : true;
    const condMult = applyCondDiscount ? conditionMultiplier(condition, category) : 1.0;
    const effectiveSalePln = r2(salePriceRawPln * condMult);

    const elig = isPlatformEligible(platformId, { condition, category });

    // 1. Prowizja platformy (z uwzględnieniem poziomów StockX i ratingu GOAT).
    let commissionPct = p.commissionPct;
    let outboundShippingPln = effectiveSalePln > 0 ? p.outboundShippingPln : 0.0;
    let levelNote = '';
    if (platformId === 'stockx') {
      const lvl = Math.min(5, Math.max(1, Math.round(num(opts.stockxLevel, 1))));
      const stx = STOCKX_LEVELS[lvl] || STOCKX_LEVELS[1];
      commissionPct = stx.commissionPct;
      outboundShippingPln = effectiveSalePln > 0
        ? (opts.outboundShippingPln != null ? Math.max(0, num(opts.outboundShippingPln, 0)) : stx.shippingPln)
        : 0.0;
      levelNote = stx.label;
    } else if (platformId === 'goat') {
      const rating = num(opts.goatSellerRating, 95);
      commissionPct = goatCommissionPct(rating);
      outboundShippingPln = effectiveSalePln > 0
        ? (opts.outboundShippingPln != null ? Math.max(0, num(opts.outboundShippingPln, 0)) : p.outboundShippingPln)
        : 0.0;
      levelNote = `Rating ${rating} (${Math.round(commissionPct * 1000) / 10}%)`;
    } else if (opts.outboundShippingPln != null) {
      outboundShippingPln = effectiveSalePln > 0 ? Math.max(0, num(opts.outboundShippingPln, 0)) : 0.0;
    }

    let commissionPln = effectiveSalePln * commissionPct;
    if (p.commissionCapPln != null) {
      commissionPln = Math.min(commissionPln, p.commissionCapPln);
    }
    if (effectiveSalePln > 0 && p.minCommissionPln > 0) {
      commissionPln = Math.max(commissionPln, p.minCommissionPln);
    }
    commissionPln = r2(commissionPln);

    // 2. Opłaty transakcyjne, stałe, wypłata (cash-out), opcjonalne wyróżnienie.
    const processingFeePln = r2(effectiveSalePln * p.processingPct);
    const fixedFeeEligible = platformId === 'allegro_lokalnie'
      ? effectiveSalePln >= 45
      : effectiveSalePln > 0;
    const fixedFeePln = fixedFeeEligible ? r2(p.fixedFeePln) : 0.0;
    const listingPromoPln = effectiveSalePln > 0 ? Math.max(0, num(opts.listingPromoPln, 0)) : 0.0;

    // GOAT pobiera 2,9% cash-out od kwoty po potrąceniu prowizji i opłaty stałej.
    const preCashoutBase = Math.max(0, effectiveSalePln - commissionPln - fixedFeePln - outboundShippingPln);
    const payoutCashoutPln = p.payoutCashoutPct > 0 ? r2(preCashoutBase * p.payoutCashoutPct) : 0.0;

    // 3. Bufor negococjacji, przewalutowanie wypłaty FX, pakowanie i ryzyko zwrotu.
    const rawNegPct = opts.negotiationPct != null ? num(opts.negotiationPct, 0) : p.defaultNegotiationPct;
    const negPct = Math.min(1, Math.max(0, rawNegPct));
    const negotiationBufferPln = r2(effectiveSalePln * negPct);
    const payoutBeforeFx = Math.max(
      0,
      effectiveSalePln - commissionPln - processingFeePln - fixedFeePln - payoutCashoutPln - listingPromoPln - negotiationBufferPln - outboundShippingPln
    );
    const payoutFxSpreadPln = p.fxSpreadPct > 0 ? r2(payoutBeforeFx * p.fxSpreadPct) : 0.0;

    const packagingPln = effectiveSalePln > 0
      ? (opts.packagingPln != null
        ? Math.max(0, num(opts.packagingPln, 0))
        : (category === 'footwear' ? (p.region === 'EU' ? 5.0 : 8.0) : 4.5))
      : 0.0;

    const returnRiskOrigin = opts.returnRiskOrigin || 'pl';
    const returnRiskPln = effectiveSalePln > 0 ? calcReturnRiskPln(buyPricePln, returnRiskOrigin) : 0.0;

    const totalBuyCostPln = r2(buyPricePln + inboundShippingPln + buyFxSpreadPln);
    const platformDirectFeesPln = r2(commissionPln + processingFeePln + fixedFeePln + payoutCashoutPln + listingPromoPln);
    const totalSellingCostsPln = r2(
      platformDirectFeesPln + outboundShippingPln + negotiationBufferPln + payoutFxSpreadPln + packagingPln + returnRiskPln
    );

    const payoutNetBeforeTaxPln = r2(effectiveSalePln - platformDirectFeesPln - outboundShippingPln - negotiationBufferPln - payoutFxSpreadPln);
    const profitBeforeTaxPln = effectiveSalePln > 0 ? r2(effectiveSalePln - totalSellingCostsPln - totalBuyCostPln) : 0.0;

    // 4. Podatek (PL).
    const taxKey = TAX_MODELS[opts.taxMode] ? opts.taxMode : 'ryczalt_3';
    const taxCfg = TAX_MODELS[taxKey];
    let taxPln = 0.0;
    if (taxCfg.base === 'revenue' && effectiveSalePln > 0) {
      // Ryczałt 3% liczony od przychodu ze sprzedaży (po rabacie negocjacyjnym).
      const revenueBase = Math.max(0, effectiveSalePln - negotiationBufferPln);
      taxPln = r2(revenueBase * taxCfg.rate);
    } else if (taxCfg.base === 'profit' && profitBeforeTaxPln > 0) {
      taxPln = r2(profitBeforeTaxPln * taxCfg.rate);
    }

    const netProfitPln = effectiveSalePln > 0 ? r2(profitBeforeTaxPln - taxPln) : 0.0;
    const roiPct = totalBuyCostPln > 0 && effectiveSalePln > 0
      ? Math.sign(netProfitPln) * Math.round((Math.abs(netProfitPln) / totalBuyCostPln) * 1000 + 1e-9) / 10
      : 0.0;
    const marginPct = effectiveSalePln > 0
      ? Math.sign(netProfitPln) * Math.round((Math.abs(netProfitPln) / effectiveSalePln) * 1000 + 1e-9) / 10
      : 0.0;

    return {
      platform: platformId,
      platform_label: p.label,
      region: p.region,
      level_note: levelNote,
      eligible: elig.eligible,
      ineligible_reason: elig.reason,
      category,
      condition,
      tax_mode: taxKey,
      tax_label: taxCfg.label,
      buy_price_pln: r2(buyPricePln),
      inbound_shipping_pln: r2(inboundShippingPln),
      buy_fx_spread_pln: buyFxSpreadPln,
      total_buy_cost_pln: totalBuyCostPln,
      gross_sale_pln: r2(salePriceRawPln),
      condition_multiplier: condMult,
      effective_sale_pln: effectiveSalePln,
      commission_pln: commissionPln,
      processing_fee_pln: processingFeePln,
      fixed_fee_pln: fixedFeePln,
      payout_cashout_pln: payoutCashoutPln,
      listing_promo_pln: r2(listingPromoPln),
      platform_direct_fees_pln: platformDirectFeesPln,
      outbound_shipping_pln: r2(outboundShippingPln),
      negotiation_buffer_pln: negotiationBufferPln,
      payout_fx_spread_pln: payoutFxSpreadPln,
      packaging_pln: r2(packagingPln),
      return_risk_origin: returnRiskOrigin,
      return_risk_pln: returnRiskPln,
      total_selling_costs_pln: totalSellingCostsPln,
      payout_net_before_tax_pln: payoutNetBeforeTaxPln,
      profit_before_tax_pln: profitBeforeTaxPln,
      tax_pln: taxPln,
      net_profit_pln: netProfitPln,
      roi_pct: roiPct,
      margin_pct: marginPct,
    };
  }

  /**
   * Porównuje wszystkie 6 platform resellu i automatycznie wskazuje tę, która daje najwyższy realny zysk netto.
   *
   * Obsługuje wspólną cenę sprzedaży (`salePricePln`) LUB indywidualne ceny rynkowe per platforma
   * (`platformPrices: { vinted: 480, stockx: 590, goat: 575, klekt_restocks: 610, ... }`).
   */
  function compareAllPlatforms(opts = {}) {
    const platformPrices = opts.platformPrices && typeof opts.platformPrices === 'object' ? opts.platformPrices : {};
    const baseSale = num(opts.salePricePln, 0);
    const byPlatform = {};
    const allResults = [];

    for (const pid of Object.keys(PLATFORMS)) {
      const pSale = platformPrices[pid] != null ? num(platformPrices[pid], 0) : baseSale;
      const res = calculatePlatformNet(pid, { ...opts, salePricePln: pSale });
      byPlatform[pid] = res;
      allResults.push(res);
    }

    const eligible = allResults
      .filter((x) => x.eligible && x.effective_sale_pln > 0)
      .sort((a, b) =>
        (b.net_profit_pln - a.net_profit_pln)
        || (b.roi_pct - a.roi_pct)
        || (a.total_selling_costs_pln - b.total_selling_costs_pln)
        || ((PLATFORMS[a.platform]?.defaultNegotiationPct || 0) - (PLATFORMS[b.platform]?.defaultNegotiationPct || 0))
      );

    const ineligible = allResults.filter((x) => !x.eligible || x.effective_sale_pln <= 0);
    const best = eligible[0] || null;
    const worst = eligible.length > 1 ? eligible[eligible.length - 1] : best;
    const savingsVsWorst = best && worst ? r2(best.net_profit_pln - worst.net_profit_pln) : 0;

    let recommendation = 'Brak kwalifikującej się platformy sprzedaży dla podanych parametrów.';
    if (best) {
      const sign = best.net_profit_pln >= 0 ? '+' : '';
      const runnerUp = eligible[1];
      const deltaTxt = runnerUp
        ? ` (+${r2(best.net_profit_pln - runnerUp.net_profit_pln)} zł lepiej niż ${runnerUp.platform_label})`
        : '';
      const headline = best.net_profit_pln > 0 ? 'Najwyższy zysk netto' : 'Najmniejsza strata (nieopłacalne)';
      recommendation = `${headline}: ${best.platform_label} → ${sign}${Math.round(best.net_profit_pln)} zł netto (ROI ${best.roi_pct}%)${deltaTxt}.`;
    }

    return {
      profitable: Boolean(best && best.net_profit_pln > 0),
      best_platform: best ? {
        platform: best.platform,
        platform_label: best.platform_label,
        net_profit_pln: best.net_profit_pln,
        roi_pct: best.roi_pct,
        effective_sale_pln: best.effective_sale_pln,
        total_selling_costs_pln: best.total_selling_costs_pln,
        tax_pln: best.tax_pln,
      } : null,
      ranked: eligible,
      ineligible,
      by_platform: byPlatform,
      savings_vs_worst_pln: savingsVsWorst,
      recommendation_pl: recommendation,
    };
  }

  /**
   * Wyznacza maksymalną opłacalną cenę zakupu:
   * - `break_even_buy_pln`: cena zakupu, przy której realny zysk netto = 0 zł (próg rentowności),
   * - `target_buy_pln`: maksymalna cena zakupu gwarantująca min. `targetProfitPln` ORAZ `targetRoiPct`.
   *
   * Używa deterministycznego wyszukiwania binarnego w liczbach całkowitych na dokładnej funkcji `calculatePlatformNet`.
   */
  function solveBuyThresholds(platformId, opts = {}) {
    const sale = Math.max(0, num(opts.salePricePln, 0));
    const targetProfit = Math.max(0, num(opts.targetProfitPln, 70));
    const targetRoi = Math.max(0, num(opts.targetRoiPct, 25));

    if (sale <= 0) {
      return { break_even_buy_pln: 0, target_buy_pln: 0, platform: platformId };
    }

    function bisectMaxBuy(predicate) {
      const maxInt = Math.floor(sale);
      if (maxInt < 1 || !predicate(1)) return 0;
      if (predicate(maxInt)) return maxInt;
      let lo = 1;
      let hi = maxInt;
      while (hi - lo > 1) {
        const mid = Math.floor((lo + hi) / 2);
        if (predicate(mid)) lo = mid;
        else hi = mid;
      }
      return lo;
    }

    const breakEven = bisectMaxBuy((buy) => {
      const r = calculatePlatformNet(platformId, { ...opts, buyPricePln: buy });
      return r.eligible && r.net_profit_pln >= 0;
    });

    const targetBuy = bisectMaxBuy((buy) => {
      const r = calculatePlatformNet(platformId, { ...opts, buyPricePln: buy });
      return r.eligible && r.total_buy_cost_pln > 0 && r.net_profit_pln >= targetProfit && r.roi_pct >= targetRoi;
    });

    return {
      platform: platformId,
      platform_label: PLATFORMS[platformId]?.label || platformId,
      sale_price_pln: r2(sale),
      break_even_buy_pln: breakEven,
      target_buy_pln: targetBuy,
      target_profit_pln: targetProfit,
      target_roi_pct: targetRoi,
    };
  }

  /**
   * Pomocnicza ocena ceny zakupu względem bazy wzorcowej `data/resell_benchmarks.json`.
   */
  function evaluateAgainstBenchmark(benchmarkEntry, buyPricePln, sizeTier = 'HOT', opts = {}) {
    if (!benchmarkEntry || !benchmarkEntry.sizes) {
      return null;
    }
    const tier = ['HOT', 'MID', 'BRICK'].includes(String(sizeTier).toUpperCase())
      ? String(sizeTier).toUpperCase()
      : 'MID';
    const sz = benchmarkEntry.sizes[tier];
    if (!sz) return null;

    const buy = num(buyPricePln, 0);
    if (!Number.isFinite(buy) || buy <= 0) {
      return {
        model: `${benchmarkEntry.brand} ${benchmarkEntry.model}`,
        sku: benchmarkEntry.sku,
        size_tier: tier,
        buy_price_pln: 0,
        benchmark_resale_pln: sz.market_resale_pln,
        target_buy_pln: sz.target_buy_pln,
        break_even_buy_pln: sz.break_even_buy_pln,
        margin_to_target_pln: 0,
        margin_to_break_even_pln: 0,
        action: 'INVALID_INPUT',
        best_platform: null,
        comparison: null,
      };
    }

    const inboundShip = Math.max(0, num(opts.inboundShippingPln, 0));
    const effectiveBuy = r2(buy + inboundShip);
    const marginToBreakEven = r2(sz.break_even_buy_pln - effectiveBuy);
    const marginToTarget = r2(sz.target_buy_pln - effectiveBuy);

    const comparison = compareAllPlatforms({
      buyPricePln: buy,
      salePricePln: sz.market_resale_pln,
      category: benchmarkEntry.category,
      condition: opts.condition || 'DS',
      taxMode: opts.taxMode || 'ryczalt_3',
      returnRiskOrigin: opts.returnRiskOrigin || 'pl',
      inboundShippingPln: inboundShip,
      stockxLevel: opts.stockxLevel || 1,
      goatSellerRating: opts.goatSellerRating || 95,
    });

    const bestNet = comparison.best_platform ? comparison.best_platform.net_profit_pln : -Infinity;
    let action = 'SKIP';
    if (bestNet > 0 && effectiveBuy <= sz.target_buy_pln && tier !== 'BRICK') {
      action = 'STRONG_BUY';
    } else if (bestNet > 0 && effectiveBuy <= sz.target_buy_pln && tier === 'BRICK') {
      action = 'CAUTIOUS_BRICK_BUY';
    } else if (bestNet >= 0 && effectiveBuy <= sz.break_even_buy_pln) {
      action = 'NEGOTIATE_OR_THIN';
    }

    return {
      model: `${benchmarkEntry.brand} ${benchmarkEntry.model}`,
      sku: benchmarkEntry.sku,
      size_tier: tier,
      buy_price_pln: r2(buy),
      benchmark_resale_pln: sz.market_resale_pln,
      break_even_buy_pln: sz.break_even_buy_pln,
      target_buy_pln: sz.target_buy_pln,
      margin_below_break_even_pln: marginToBreakEven,
      margin_below_target_pln: marginToTarget,
      est_sell_days: sz.est_sell_days,
      action,
      best_platform: comparison.best_platform,
      recommendation_pl: comparison.recommendation_pl,
    };
  }

  function _normSku(sku) {
    return String(sku || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  }

  function _normText(txt) {
    return String(txt || '')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/ł/g, 'l')
      .replace(/[^a-z0-9]+/g, ' ')
      .trim();
  }

  function loadBenchmarks(customPath) {
    if (typeof require === 'undefined') return null;
    const fs = require('fs');
    const path = require('path');
    const p = customPath || path.join(__dirname, '..', 'data', 'resell_benchmarks.json');
    try {
      return JSON.parse(fs.readFileSync(p, 'utf8'));
    } catch {
      return null;
    }
  }

  function _expandAliases(normTxt) {
    return ` ${normTxt} `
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
   * Szuka wzorcowego modelu w bazie Top 50 najpierw po dokładnym SKU (lub alt_skus),
   * a następnie po najbardziej precyzyjnym dopasowaniu marki + modelu + kolorystyki.
   */
  function findBenchmark(benchmarksData, { sku = '', title = '', brand = '' } = {}) {
    const models = Array.isArray(benchmarksData) ? benchmarksData : (benchmarksData && benchmarksData.models) || [];
    if (!models.length) return null;

    const targetSku = _normSku(sku);
    if (targetSku) {
      for (const m of models) {
        if (_normSku(m.sku) === targetSku) return { entry: m, match_type: 'exact_sku', colorway_hits: 1 };
        if ((m.alt_skus || []).some((a) => _normSku(a) === targetSku)) return { entry: m, match_type: 'alt_sku', colorway_hits: 1 };
      }
    }

    const qText = _expandAliases(_normText(title));
    const qBrand = _normText(brand);
    if (!qText.trim()) return null;

    const OPTIONAL_DESC = new Set(['w', 'wmns', 'og', 'pro', 'retro', '07', 'essential', 'full', 'zip', 'rs', 'wb', 'tn', 'zoom', 'hoodie']);

    let best = null;
    let bestScore = 0;
    let bestCwHits = 0;
    for (const m of models) {
      const mBrand = _normText(m.brand);
      if (qBrand && qBrand !== mBrand && !(qBrand === 'nike' && mBrand === 'jordan') && !(qBrand === 'jordan' && mBrand === 'nike')) {
        continue;
      }
      const mNormModel = _expandAliases(_normText(m.model)).trim();
      const rawTokens = mNormModel.split(' ').filter((w) => w.length >= 2 || /^\d+$/.test(w));
      const coreTokens = rawTokens.filter((w) => {
        if (OPTIONAL_DESC.has(w)) return false;
        if (mBrand === 'jordan' && w === 'air') return false;
        return true;
      });
      if (!coreTokens.length) continue;

      const modelHits = coreTokens.filter((w) => qText.includes(` ${w} `)).length;
      if (modelHits < coreTokens.length) continue;

      // Jeśli tytuł ma inną markę niż model (np. "Nike 530"), nie dopasowuj NB 530 bez marki lub ze sprzeczną marką.
      const brandPresent = qText.includes(` ${mBrand} `) || (mBrand === 'jordan' && qText.includes(' jordan '));
      const numericOnlyModel = coreTokens.every((w) => /^\d+r?$/.test(w));
      if (numericOnlyModel && !brandPresent && qBrand !== mBrand) {
        continue;
      }

      let score = coreTokens.length * 12 + (brandPresent ? 8 : 0);
      const cwTokens = _normText(m.colorway).split(' ').filter((w) => w.length >= 3);
      let cwHits = 0;
      for (const cw of cwTokens) {
        if (qText.includes(` ${cw} `)) {
          score += 6;
          cwHits += 1;
        }
      }
      // Bonus za zgodność wariantów (High/Mid/Low, SB, Indoor, Protection, WB).
      for (const cut of ['high', 'mid', 'low', 'sb', 'indoor', 'protection', 'wb', 'og']) {
        const inM = rawTokens.includes(cut);
        const inQ = qText.includes(` ${cut} `);
        if (inM && inQ) score += 7;
        else if (inM !== inQ && ['high', 'mid', 'low', 'sb', 'protection'].includes(cut)) score -= 18;
      }
      if (score > bestScore) {
        bestScore = score;
        best = m;
        bestCwHits = cwHits;
      }
    }
    return best && bestScore >= 16 ? { entry: best, match_type: 'title_match', colorway_hits: bestCwHits, score: bestScore } : null;
  }

  return {
    PLATFORMS,
    STOCKX_LEVELS,
    TAX_MODELS,
    RETURN_RISK_PROFILES,
    conditionMultiplier,
    goatCommissionPct,
    isPlatformEligible,
    calculatePlatformNet,
    compareAllPlatforms,
    solveBuyThresholds,
    evaluateAgainstBenchmark,
    loadBenchmarks,
    findBenchmark,
  };
});

// Tryb CLI (Node.js):
// node scripts/platform_fees.js --buy 250 --sale 520 --category footwear --tax ryczalt_3 --stockx-level 1
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def) => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const buy = Number(get('--buy', 0));
  const sale = Number(get('--sale', 0));
  if (!buy || !sale) {
    console.log('Użycie: node scripts/platform_fees.js --buy <PLN> --sale <PLN> [--category footwear|apparel] [--tax ryczalt_3|none|ndg_pit12|jdg_skala|jdg_liniowy] [--condition DS|NO_BOX|USED] [--stockx-level 1..5]');
    process.exit(0);
  }
  const out = api.compareAllPlatforms({
    buyPricePln: buy,
    salePricePln: sale,
    category: get('--category', 'footwear'),
    condition: get('--condition', 'DS'),
    taxMode: get('--tax', 'ryczalt_3'),
    returnRiskOrigin: get('--origin', 'pl'),
    inboundShippingPln: Number(get('--ship', 0)),
    stockxLevel: Number(get('--stockx-level', 1)),
    goatSellerRating: Number(get('--goat-rating', 95)),
  });
  console.log(JSON.stringify(out, null, 2));
}

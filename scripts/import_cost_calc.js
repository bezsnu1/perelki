#!/usr/bin/env node
/**
 * Perelki Wave 4 — Multi-Currency UK/EU Import & Customs Calculator (`scripts/import_cost_calc.js`).
 *
 * Precyzyjnie wylicza pełny koszt lądowania w Polsce (Landed Cost PLN) dla zakupów ze sklepów:
 *   - UK (poza UE, post-Brexit):
 *       * DDU / DAP (np. Footpatrol UK, size? UK, Offspring UK — GBP):
 *         kurs GBP→PLN + wysyłka + spread FX + cło EU powyżej progu 150 EUR
 *         (obuwie syntetyk/siatka 16,9%, obuwie skórzane 8,0%, odzież 12,0%)
 *         + polski VAT importowy 23% od (towar + wysyłka + cło) + opłata agencji celnej kuriera (DHL/UPS/Poczta).
 *       * DDP (np. END. Clothing EU, ASOS EU): VAT i cło rozliczone w koszyku — 0 zł dopłat u kuriera.
 *   - Strefa EUR (Jednolity Rynek UE — BSTN, SNS, SVD, Asphaltgold, AFEW, 43einhalb, Overkill,
 *     Naked CPH, Kith EU, Courir, Solebox, Foot Locker EU):
 *       * 0% cła, 0 zł agencji celnej, 0 zł dopłaty VAT — wyłącznie kurs EUR→PLN + wysyłka + ew. spread FX.
 *   - Sklepy PL: 0% FX, 0% cła, wyłącznie koszt dostawy PL.
 *
 * Automatycznie wpina pełny koszt lądowania w realny Net Profit PLN & ROI % przez `scripts/platform_fees.js`
 * oraz porównuje opłacalność ofert z różnych krajów (np. UK GBP DDU vs DE EUR).
 *
 * Zero zewnętrznych zależności npm (Node.js CommonJS + UMD `globalThis.PerelkiImportCalc` + CLI).
 */
'use strict';

(function (root, factory) {
  let platformFees = null;
  if (typeof require === 'function') {
    try {
      platformFees = require('./platform_fees.js');
    } catch {
      platformFees = null;
    }
  } else if (root && root.PerelkiPlatformFees) {
    platformFees = root.PerelkiPlatformFees;
  }
  const api = factory(platformFees);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiImportCalc = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (platformFees) {
  const DEFAULT_FX_RATES = {
    PLN: 1.0,
    EUR: 4.30,
    GBP: 5.05,
    USD: 4.00,
    SEK: 0.39,
    DKK: 0.58,
    CZK: 0.17,
  };

  // Ustawowe stawki celne UE (TARIC / CN) dla przesyłek spoza UE > 150 EUR
  const EU_DUTY_RATES = {
    footwear: 0.169,           // CN 6402 / 6404 — sneakersy syntetyczne / tekstylne (najczęstsze Nike/NB/Asics/Salomon)
    footwear_synthetic: 0.169,
    footwear_leather: 0.08,    // CN 6403 — obuwie z cholewką ze skóry naturalnej (np. AF1 / AJ1 / Samba)
    apparel: 0.12,             // CN 61 / 62 — odzież (bluzy Tech Fleece, kurtki, spodnie)
    accessories: 0.037,        // czapki / torby / drobne akcesoria
  };

  // Typowe opłaty manipulacyjne za odprawę celną w Polsce (brutto PLN)
  const CARRIER_CLEARANCE_FEES_PLN = {
    dhl: 75.0,
    ups: 65.0,
    fedex: 65.0,
    dpd: 55.0,
    poczta: 18.5,
    none: 0.0,
  };

  const EU_CUSTOMS_DUTY_THRESHOLD_EUR = 150.0;
  const POLISH_IMPORT_VAT_RATE = 0.23;

  // Profile importowe znanych sklepów PL / EU / UK
  const STORE_IMPORT_PROFILES = {
    // --- UK (poza UE, DDU vs DDP) ---
    footpatrol_uk: {
      id: 'footpatrol_uk',
      name: 'Footpatrol (UK -> PL)',
      country: 'GB',
      zone: 'UK_DDU',
      currency: 'GBP',
      shippingNative: 11.99,
      freeShippingFromNative: 150.0,
      ddpIncluded: false,
      carrier: 'dhl',
      notes: 'Wysyłka z UK (DDU/DAP): dolicz 23% VAT PL + agencję celną DHL, a powyżej 150 EUR także cło 8–16,9%!',
    },
    size_uk: {
      id: 'size_uk',
      name: 'size? (UK -> PL)',
      country: 'GB',
      zone: 'UK_DDU',
      currency: 'GBP',
      shippingNative: 9.99,
      freeShippingFromNative: 150.0,
      ddpIncluded: false,
      carrier: 'dhl',
      notes: 'Wysyłka z UK (DDU/DAP): dolicz 23% VAT PL + agencję celną, a powyżej 150 EUR cło EU.',
    },
    end_clothing_uk: {
      id: 'end_clothing_uk',
      name: 'END. Clothing UK (GBP DDU)',
      country: 'GB',
      zone: 'UK_DDU',
      currency: 'GBP',
      shippingNative: 14.95,
      freeShippingFromNative: 250.0,
      ddpIncluded: false,
      carrier: 'fedex',
      notes: 'Zakup ze sklepu UK (GBP) bez DDP — podlega odprawie celnej i 23% VAT przy wjeździe do PL.',
    },
    end_clothing_eu: {
      id: 'end_clothing_eu',
      name: 'END. Clothing EU (EUR DDP)',
      country: 'GB',
      zone: 'UK_DDP',
      currency: 'EUR',
      shippingNative: 14.0,
      freeShippingFromNative: 250.0,
      ddpIncluded: true,
      carrier: 'fedex',
      notes: 'END. EU (checkout /eu w EUR) obejmuje DDP — VAT i cło wliczone w cenę końcową, 0 zł dopłat u kuriera.',
    },
    asos_eu: {
      id: 'asos_eu',
      name: 'ASOS EU / PL (DDP)',
      country: 'GB',
      zone: 'UK_DDP',
      currency: 'EUR',
      shippingNative: 8.0,
      freeShippingFromNative: 60.0,
      ddpIncluded: true,
      carrier: 'none',
      notes: 'ASOS PL/EU realizuje dostawy z magazynu UE / DDP — brak cła i brak dopłaty VAT.',
    },
    offspring_uk: {
      id: 'offspring_uk',
      name: 'Offspring UK (GBP DDU)',
      country: 'GB',
      zone: 'UK_DDU',
      currency: 'GBP',
      shippingNative: 14.99,
      freeShippingFromNative: null,
      ddpIncluded: false,
      carrier: 'ups',
      notes: 'Wysyłka z UK bez DDP — podlega VAT 23% + opłacie UPS oraz cłu powyżej 150 EUR.',
    },

    // --- Strefa EUR / Jednolity Rynek UE (0% cła, 0 zł VAT importowego) ---
    bstn_eu: { id: 'bstn_eu', name: 'BSTN (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 9.99, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    sns_eu: { id: 'sns_eu', name: 'SNS Sneakersnstuff (EU -> PL)', country: 'SE', zone: 'EU', currency: 'EUR', shippingNative: 12.0, freeShippingFromNative: 200.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Szwecja) — 0% cła, VAT w cenie.' },
    svd_eu: { id: 'svd_eu', name: 'SVD Sivasdescalzo (ES -> PL)', country: 'ES', zone: 'EU', currency: 'EUR', shippingNative: 15.0, freeShippingFromNative: 250.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Hiszpania) — 0% cła, VAT w cenie.' },
    asphaltgold_eu: { id: 'asphaltgold_eu', name: 'Asphaltgold (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 9.90, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    solebox_eu: { id: 'solebox_eu', name: 'Solebox (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 12.0, freeShippingFromNative: 200.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    footlocker_eu: { id: 'footlocker_eu', name: 'Foot Locker EU', country: 'EU', zone: 'EU', currency: 'EUR', shippingNative: 9.99, freeShippingFromNative: 120.0, ddpIncluded: true, carrier: 'none', notes: 'UE — 0% cła, VAT w cenie.' },
    courir_eu: { id: 'courir_eu', name: 'Courir (FR/EU -> PL)', country: 'FR', zone: 'EU', currency: 'EUR', shippingNative: 12.0, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Francja) — 0% cła, VAT w cenie.' },
    afew_eu: { id: 'afew_eu', name: 'AFEW Store (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 9.95, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    einhalb43_eu: { id: 'einhalb43_eu', name: '43einhalb (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 9.95, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    overkill_eu: { id: 'overkill_eu', name: 'Overkill Shop (DE -> PL)', country: 'DE', zone: 'EU', currency: 'EUR', shippingNative: 9.90, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Niemcy) — 0% cła, VAT w cenie.' },
    naked_cph_eu: { id: 'naked_cph_eu', name: 'Naked Copenhagen (DK/EU -> PL)', country: 'DK', zone: 'EU', currency: 'EUR', shippingNative: 12.0, freeShippingFromNative: 200.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Dania) — 0% cła, VAT w cenie.' },
    kith_eu: { id: 'kith_eu', name: 'Kith Europe (NL/EU -> PL)', country: 'NL', zone: 'EU', currency: 'EUR', shippingNative: 10.0, freeShippingFromNative: 250.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Holandia) — 0% cła, VAT w cenie.' },
    footshop_eu: { id: 'footshop_eu', name: 'Footshop (CZ/EU -> PL)', country: 'CZ', zone: 'EU', currency: 'EUR', shippingNative: 9.0, freeShippingFromNative: 140.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Czechy) — 0% cła, VAT w cenie, szybka dostawa do PL.' },
    queens_eu: { id: 'queens_eu', name: 'Queens (CZ/EU -> PL)', country: 'CZ', zone: 'EU', currency: 'EUR', shippingNative: 9.0, freeShippingFromNative: 140.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Czechy) — 0% cła, VAT w cenie.' },
    sneakerbaas_eu: { id: 'sneakerbaas_eu', name: 'Sneakerbaas (NL/EU -> PL)', country: 'NL', zone: 'EU', currency: 'EUR', shippingNative: 12.95, freeShippingFromNative: 150.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Holandia) — 0% cła, VAT w cenie.' },
    shinzo_eu: { id: 'shinzo_eu', name: 'Shinzo Paris (FR/EU -> PL)', country: 'FR', zone: 'EU', currency: 'EUR', shippingNative: 15.0, freeShippingFromNative: 200.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Francja) — 0% cła, VAT w cenie.' },
    slamjam_eu: { id: 'slamjam_eu', name: 'Slam Jam (IT/EU -> PL)', country: 'IT', zone: 'EU', currency: 'EUR', shippingNative: 15.0, freeShippingFromNative: 250.0, ddpIncluded: true, carrier: 'none', notes: 'UE (Włochy) — 0% cła, VAT w cenie.' },

    // --- Polska ---
    pl_domestic: { id: 'pl_domestic', name: 'Sklep PL (krajowy)', country: 'PL', zone: 'PL', currency: 'PLN', shippingNative: 0.0, freeShippingFromNative: 0.0, ddpIncluded: true, carrier: 'none', notes: 'Zakup krajowy PL — 0% cła, 0% FX.' },
  };

  const EU_COUNTRY_CODES = new Set([
    'AT', 'BE', 'BG', 'HR', 'CY', 'CZ', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU',
    'IE', 'IT', 'LV', 'LT', 'LU', 'MT', 'NL', 'PL', 'PT', 'RO', 'SK', 'SI', 'ES', 'SE', 'EU',
  ]);

  const STORE_ALIASES = {
    footpatrol: 'footpatrol_uk',
    size: 'size_uk',
    'size?': 'size_uk',
    end: 'end_clothing_eu',
    end_clothing: 'end_clothing_eu',
    end_uk: 'end_clothing_uk',
    asos: 'asos_eu',
    offspring: 'offspring_uk',
    bstn: 'bstn_eu',
    sns: 'sns_eu',
    svd: 'svd_eu',
    asphaltgold: 'asphaltgold_eu',
    solebox: 'solebox_eu',
    courir: 'courir_eu',
    afew: 'afew_eu',
    afew_store: 'afew_eu',
    '43einhalb': 'einhalb43_eu',
    overkill: 'overkill_eu',
    naked: 'naked_cph_eu',
    naked_cph: 'naked_cph_eu',
    kith: 'kith_eu',
    footshop: 'footshop_eu',
    queens: 'queens_eu',
    sneakerbaas: 'sneakerbaas_eu',
    shinzo: 'shinzo_eu',
    slamjam: 'slamjam_eu',
    pl: 'pl_domestic',
  };

  function r2(n) {
    const v = Number(n);
    if (!Number.isFinite(v)) return 0;
    return Math.sign(v) * Math.round(Math.abs(v) * 100 + 1e-9) / 100;
  }

  function r1(n) {
    const v = Number(n);
    if (!Number.isFinite(v)) return 0;
    return Math.sign(v) * Math.round(Math.abs(v) * 10 + 1e-9) / 10;
  }

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '' || typeof val === 'boolean') return fallback;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  }

  function resolveStoreProfile(storeId) {
    if (!storeId) return null;
    const key = String(storeId).trim().toLowerCase();
    return STORE_IMPORT_PROFILES[key] || STORE_IMPORT_PROFILES[STORE_ALIASES[key]] || null;
  }

  /**
   * Oblicza pełny koszt lądowania (Landed Cost PLN) dla oferty ze sklepu UK / EU / US / non-EU / PL.
   */
  function calculateImportCost(opts = {}) {
    const profile = resolveStoreProfile(opts.store || opts.storeId || '');
    const fxRates = { ...DEFAULT_FX_RATES, ...(opts.fxRates || {}) };

    const rawCountry = String(opts.country || (profile ? profile.country : '') || '').trim().toUpperCase();
    let zone = String(opts.zone || (profile ? profile.zone : '') || '').trim().toUpperCase();
    if (!zone) {
      if (rawCountry === 'GB' || rawCountry === 'UK') {
        zone = opts.ddpIncluded ? 'UK_DDP' : 'UK_DDU';
      } else if (rawCountry === 'US' || rawCountry === 'USA') {
        zone = opts.ddpIncluded ? 'US_DDP' : 'US_DDU';
      } else if (rawCountry === 'PL') {
        zone = 'PL';
      } else if (rawCountry && EU_COUNTRY_CODES.has(rawCountry)) {
        zone = 'EU';
      } else if (rawCountry) {
        zone = opts.ddpIncluded ? 'NON_EU_DDP' : 'NON_EU_DDU';
      } else {
        zone = String(opts.currency || '').toUpperCase() === 'PLN' ? 'PL' : 'EU';
      }
    }

    const defaultCurForZone = zone.startsWith('UK')
      ? 'GBP'
      : (zone.startsWith('US') ? 'USD' : (zone === 'PL' ? 'PLN' : 'EUR'));
    const currency = String(opts.currency || (profile ? profile.currency : defaultCurForZone)).toUpperCase();
    const fxRate = num(fxRates[currency], 0);
    if (fxRate <= 0) {
      throw new Error(`Unsupported currency or FX rate: ${currency}`);
    }

    const priceNativeRaw = Math.max(0, num(opts.priceNative ?? opts.price, 0));
    const ukVatStripped = Boolean(opts.ukVatRemovedAtCheckout);
    // Jeśli sklep z UK zdejmuje 20% UK VAT przy eksporcie do PL (cena netto = brutto / 1.20)
    const priceNativeEffective = (zone === 'UK_DDU' && ukVatStripped) ? r2(priceNativeRaw / 1.20) : r2(priceNativeRaw);

    const shippingDefault = profile ? profile.shippingNative : (zone === 'PL' ? 0 : 10);
    const freeFromDefault = profile ? profile.freeShippingFromNative : null;
    const explicitShipping = opts.shippingNative != null;
    const shippingCfg = explicitShipping ? Math.max(0, num(opts.shippingNative, 0)) : shippingDefault;
    const freeFrom = opts.freeShippingFromNative !== undefined
      ? opts.freeShippingFromNative
      : (explicitShipping ? null : freeFromDefault);
    const shippingNative = priceNativeEffective <= 0
      ? 0.0
      : ((freeFrom !== null && freeFrom !== undefined && priceNativeEffective >= Number(freeFrom))
        ? 0.0
        : r2(shippingCfg));

    const goodsPln = r2(priceNativeEffective * fxRate);
    const shippingPln = r2(shippingNative * fxRate);

    // Spread FX banku/karty (domyślnie 0% dla PLN, 0,5% dla walut obcych — np. Revolut/Wise w weekend lub karta wielowalutowa)
    const cardFxSpreadPct = opts.cardFxSpreadPct != null
      ? Math.max(0, num(opts.cardFxSpreadPct, 0))
      : (currency === 'PLN' ? 0 : 0.005);
    const cardFxSpreadPln = r2((goodsPln + shippingPln) * cardFxSpreadPct);

    const ddpIncluded = opts.ddpIncluded !== undefined
      ? Boolean(opts.ddpIncluded)
      : (profile ? Boolean(profile.ddpIncluded) : (zone === 'EU' || zone === 'PL' || zone.endsWith('_DDP')));

    const category = String(opts.category || 'footwear').toLowerCase();
    const isNonEuZone = zone !== 'EU' && zone !== 'PL';
    const isNonEuDdu = isNonEuZone && !ddpIncluded;

    const eurRate = num(fxRates.EUR, 0);
    if (isNonEuDdu && eurRate <= 0) {
      throw new Error(`Invalid EUR FX rate required for 150 EUR customs threshold evaluation: ${fxRates.EUR}`);
    }
    const rawIntrinsicEur = currency === 'EUR' ? priceNativeEffective : (eurRate > 0 ? goodsPln / eurRate : 0);
    const intrinsicValueEur = r2(rawIntrinsicEur);
    const exceedsDutyThreshold = isNonEuDdu && rawIntrinsicEur > EU_CUSTOMS_DUTY_THRESHOLD_EUR + 1e-9;

    let dutyRateFraction = 0.0;
    let customsDutyPln = 0.0;
    let importVatPln = 0.0;
    let courierClearanceFeePln = 0.0;

    if (isNonEuDdu && goodsPln > 0) {
      if (exceedsDutyThreshold) {
        if (opts.dutyRatePct != null) {
          const rawDuty = Math.max(0, num(opts.dutyRatePct, 0));
          dutyRateFraction = rawDuty > 1 ? rawDuty / 100 : rawDuty;
        } else {
          dutyRateFraction = EU_DUTY_RATES[category] ?? EU_DUTY_RATES.footwear;
        }
        // Wartość celna CIF = towar + koszt przesyłki do granicy UE
        customsDutyPln = r2((goodsPln + shippingPln) * dutyRateFraction);
      }
      const vatBasePln = goodsPln + shippingPln + customsDutyPln;
      importVatPln = r2(vatBasePln * POLISH_IMPORT_VAT_RATE);

      const carrierKey = String(opts.carrier || (profile ? profile.carrier : 'dhl')).toLowerCase();
      courierClearanceFeePln = opts.courierClearanceFeePln != null
        ? Math.max(0, num(opts.courierClearanceFeePln, 0))
        : (CARRIER_CLEARANCE_FEES_PLN[carrierKey] ?? CARRIER_CLEARANCE_FEES_PLN.dhl);
    }

    const totalImportExtrasPln = r2(customsDutyPln + importVatPln + courierClearanceFeePln);
    const grossLandedCostPln = r2(goodsPln + shippingPln + cardFxSpreadPln + totalImportExtrasPln);

    // Czynny podatnik VAT na JDG może odliczyć importowy VAT 23% (w NDG i JDG zwolnionej z VAT — VAT importowy jest kosztem!)
    const isVatPayerJdg = Boolean(opts.isVatPayerJdg);
    const recoverableVatPln = isVatPayerJdg ? importVatPln : 0.0;
    const effectiveLandedCostPln = r2(grossLandedCostPln - recoverableVatPln);
    const landedOverheadPct = goodsPln > 0 ? r1(((effectiveLandedCostPln - goodsPln) / goodsPln) * 100) : 0;

    const originLabel = zone.startsWith('UK') ? 'UK' : (zone.startsWith('US') ? 'USA' : 'spoza UE');
    let warningPl = '';
    if (isNonEuDdu && exceedsDutyThreshold) {
      warningPl = `⚠️ Przesyłka z ${originLabel} (DDU) > 150 EUR (${intrinsicValueEur} €): doliczono cło ${(dutyRateFraction * 100).toFixed(1)}% (${customsDutyPln} zł) + 23% VAT (${importVatPln} zł) + odprawę (${courierClearanceFeePln} zł) = +${totalImportExtrasPln} zł!`;
    } else if (isNonEuDdu) {
      warningPl = `ℹ️ Przesyłka z ${originLabel} (DDU) ≤ 150 EUR (${intrinsicValueEur} €): 0% cła, ale doliczono 23% VAT PL (${importVatPln} zł) + odprawę kuriera (${courierClearanceFeePln} zł) = +${totalImportExtrasPln} zł.`;
    } else if (isNonEuZone && ddpIncluded) {
      warningPl = `✅ Sklep ${originLabel} w trybie DDP — VAT i cło rozliczone w cenie koszyka (0 zł dopłat przy doręczeniu).`;
    } else if (zone === 'EU') {
      warningPl = '✅ Jednolity Rynek UE (strefa EUR) — 0% cła, 0 zł agencji celnej, VAT w cenie.';
    } else {
      warningPl = '✅ Zakup krajowy PL — brak opłat celnych i walutowych.';
    }

    return {
      storeId: profile ? profile.id : (opts.store || opts.storeId || 'custom'),
      storeName: profile ? profile.name : (opts.storeName || opts.store || 'Sklep własny'),
      zone,
      currency,
      fxRate,
      category,
      ddpIncluded,
      isNonEuDdu,
      priceNative: priceNativeEffective,
      shippingNative,
      goodsPln,
      shippingPln,
      cardFxSpreadPln,
      intrinsicValueEur,
      dutyThresholdEur: EU_CUSTOMS_DUTY_THRESHOLD_EUR,
      exceedsDutyThreshold,
      dutyRatePct: r1(dutyRateFraction * 100),
      customsDutyPln,
      importVatPln,
      courierClearanceFeePln,
      totalImportExtrasPln,
      grossLandedCostPln,
      isVatPayerJdg,
      recoverableVatPln,
      effectiveLandedCostPln,
      landedOverheadPct,
      warningPl,
    };
  }

  /**
   * Automatycznie wpina wyliczony Landed Cost PLN w realny Net Profit & ROI %
   * na wybranej platformie sprzedaży (albo na najlepszej spośród 6 platform z `scripts/platform_fees.js`).
   */
  function calculateImportedResellProfit(opts = {}) {
    const imp = calculateImportCost(opts);
    const salePricePln = Math.max(0, num(opts.salePricePln ?? opts.marketResalePln, 0));
    const resellCategory = imp.category === 'apparel' ? 'apparel' : 'footwear';
    const returnRiskOrigin = opts.returnRiskOrigin || (imp.zone === 'PL' ? 'pl' : (imp.zone === 'EU' ? 'de_cz' : 'eu'));
    const taxMode = opts.taxMode || 'ryczalt_3';
    const condition = opts.condition || 'DS';

    let platformResult = null;
    let comparison = null;

    if (platformFees) {
      const feeOpts = {
        buyPricePln: imp.effectiveLandedCostPln,
        inboundShippingPln: 0, // już uwzględnione w effectiveLandedCostPln!
        buyCurrency: 'PLN',    // FX już policzone w effectiveLandedCostPln!
        salePricePln,
        platformPrices: opts.platformPrices,
        category: resellCategory,
        condition,
        taxMode,
        returnRiskOrigin,
        stockxLevel: opts.stockxLevel || 1,
        goatSellerRating: opts.goatSellerRating || 95,
      };
      if (opts.sellPlatform && platformFees.PLATFORMS[opts.sellPlatform]) {
        const specific = platformFees.calculatePlatformNet(opts.sellPlatform, feeOpts);
        platformResult = specific.eligible !== false ? specific : null;
      } else {
        comparison = platformFees.compareAllPlatforms(feeOpts);
        platformResult = comparison.ranked[0] || null;
      }
    } else if (salePricePln > 0) {
      // Fallback bez platform_fees.js (np. standalone w przeglądarce)
      const estFees = r2(salePricePln * 0.09 + 8);
      const netProfit = r2(salePricePln - estFees - imp.effectiveLandedCostPln);
      platformResult = {
        platform: opts.sellPlatform || 'vinted',
        platform_label: 'Vinted PL (est.)',
        eligible: true,
        net_profit_pln: netProfit,
        roi_pct: imp.effectiveLandedCostPln > 0 ? r1((netProfit / imp.effectiveLandedCostPln) * 100) : 0,
      };
    }

    const netProfitPln = platformResult ? platformResult.net_profit_pln : 0;
    const roiPct = platformResult ? platformResult.roi_pct : 0;

    return {
      importCost: imp,
      salePricePln: r2(salePricePln),
      bestPlatform: platformResult ? platformResult.platform : null,
      bestPlatformLabel: platformResult ? platformResult.platform_label : '',
      netProfitPln,
      roiPct,
      profitable: netProfitPln > 0,
      platformBreakdown: platformResult,
      allPlatforms: comparison ? comparison.ranked : null,
      summaryPl: `${imp.storeName}: koszt lądowania ${imp.effectiveLandedCostPln} zł (w tym cło/VAT/odprawa: ${imp.totalImportExtrasPln} zł) → sprzedaż ${salePricePln} zł (${platformResult ? platformResult.platform_label : '-'}) → zysk netto ${netProfitPln >= 0 ? '+' : ''}${netProfitPln} zł (ROI ${roiPct}%).`,
    };
  }

  /**
   * Porównuje listę ofert zakupu tego samego modelu z różnych sklepów (np. UK DDU vs UK DDP vs DE EUR vs PL)
   * i szereguje od najwyższego realnego zysku netto po cłach i VAT.
   */
  function compareImportOffers(candidates = [], commonOpts = {}) {
    const evaluated = (Array.isArray(candidates) ? candidates : []).map((c) =>
      calculateImportedResellProfit({ ...commonOpts, ...c })
    );
    evaluated.sort((a, b) => (b.netProfitPln - a.netProfitPln) || (a.importCost.effectiveLandedCostPln - b.importCost.effectiveLandedCostPln));
    const best = evaluated[0] || null;
    const worst = evaluated.length > 1 ? evaluated[evaluated.length - 1] : best;
    return {
      bestOffer: best,
      savingsVsWorstPln: best && worst ? r2(best.netProfitPln - worst.netProfitPln) : 0,
      ranked: evaluated,
    };
  }

  return {
    DEFAULT_FX_RATES,
    EU_DUTY_RATES,
    CARRIER_CLEARANCE_FEES_PLN,
    EU_CUSTOMS_DUTY_THRESHOLD_EUR,
    POLISH_IMPORT_VAT_RATE,
    STORE_IMPORT_PROFILES,
    resolveStoreProfile,
    calculateImportCost,
    calculateImportedResellProfit,
    compareImportOffers,
  };
});

// Tryb CLI (Node.js):
// node scripts/import_cost_calc.js --store footpatrol_uk --price 135 --category footwear --sale 980
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const price = Number(get('--price', 0));
  if (!price) {
    console.log('Użycie: node scripts/import_cost_calc.js --store <footpatrol_uk|size_uk|end_clothing_eu|bstn_eu|sns_eu|svd_eu|asphaltgold_eu> --price <kwota> [--category footwear|footwear_leather|apparel] [--sale <PLN>] [--ddp]');
    process.exit(0);
  }
  const opts = {
    store: get('--store', 'bstn_eu'),
    priceNative: price,
    category: get('--category', 'footwear'),
    salePricePln: Number(get('--sale', 0)),
    isVatPayerJdg: args.includes('--vat-payer'),
  };
  if (args.includes('--ddp')) opts.ddpIncluded = true;
  if (args.includes('--ddu')) opts.ddpIncluded = false;
  const out = opts.salePricePln > 0 ? api.calculateImportedResellProfit(opts) : api.calculateImportCost(opts);
  console.log(JSON.stringify(out, null, 2));
}

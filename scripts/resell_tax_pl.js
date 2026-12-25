#!/usr/bin/env node
/**
 * Perelki Wave 4 — Ewidencja Resellera PL / Limit Działalności Nierejestrowanej (NDG) & JDG
 * (`scripts/resell_tax_pl.js`).
 *
 * Funkcje:
 *   1. Śledzenie przychodu miesięcznego i kwartalnego względem aktualnego limitu
 *      działalności nierejestrowanej (NDG) w Polsce:
 *        - Rok 2026+ (nowelizacja Prawa Przedsiębiorców): limit kwartalny 225% płacy minimalnej
 *          (2026: 4 806 zł × 225% = 10 813,50 zł / kwartał).
 *        - Rok 2025 (tryb historyczny): limit miesięczny 75% płacy minimalnej
 *          (2025: 4 666 zł × 75% = 3 499,50 zł / miesiąc).
 *      Progi alertów: 70% (WARNING_70), 85% (CRITICAL_85), 95% (DANGER_95), >=100% (LIMIT_EXCEEDED).
 *   2. Monitoring progu DAC7 (30 transakcji lub 2 000 EUR/rok per platforma) oraz
 *      progu zwolnienia podmiotowego z VAT (200 000 zł w 2025 / 240 000 zł od 2026).
 *   3. Porównywarka opodatkowania PL: NDG (PIT-36 12%) vs JDG Ryczałt 3% (handel)
 *      vs JDG Skala (12% + 9% zdrowotna) vs JDG Liniowy (19% + 4,9% zdrowotna).
 *   4. Eksport uproszczonej ewidencji sprzedaży do CSV / Excel-ready UTF-8 BOM (`\uFEFF`)
 *      z ochroną przed CSV Formula Injection, gotowy dla księgowej lub PIT-36.
 *
 * Zero zewnętrznych zależności npm (Node.js CommonJS + UMD `globalThis.PerelkiTaxPL` + CLI).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiTaxPL = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const fs = typeof require === 'function' ? require('node:fs') : null;
  const path = typeof require === 'function' ? require('node:path') : null;

  const UTF8_BOM = '\uFEFF';

  // Parametry ustawowe PL per rok podatkowy (można nadpisać przez opts).
  const YEAR_PRESETS = {
    2025: {
      year: 2025,
      minWagePln: 4666,
      limitMode: 'monthly',
      monthlyMultiplier: 0.75,    // 75% × 4666 = 3 499,50 zł / mies.
      quarterlyMultiplier: 2.25,  // referencyjnie 3 × miesięczny = 10 498,50 zł
      vatExemptionPln: 200000,
      taxFreeAllowancePln: 30000,
      healthRyczaltMonthly: { tier1: 461.66, tier2: 769.43, tier3: 1384.97 },
      minHealthMonthlyPln: 314.96,
      liniowyHealthCapPln: 12900,
    },
    2026: {
      year: 2026,
      minWagePln: 4806,
      limitMode: 'quarterly',
      monthlyMultiplier: 0.75,    // orientacyjnie 3 604,50 zł / mies.
      quarterlyMultiplier: 2.25,  // ustawowo od 2026: 225% × 4806 = 10 813,50 zł / kwartał
      vatExemptionPln: 240000,
      taxFreeAllowancePln: 30000,
      healthRyczaltMonthly: { tier1: 498.35, tier2: 830.58, tier3: 1495.04 },
      minHealthMonthlyPln: 432.54,
      liniowyHealthCapPln: 14100,
    },
  };

  const DAC7_LIMITS = {
    maxTransactionsPerYear: 30,
    maxRevenueEurPerYear: 2000,
    defaultEurPln: 4.30,
  };

  const ALERT_THRESHOLDS = {
    warning: 70,
    critical: 85,
    danger: 95,
    exceeded: 100,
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

  function resolveYearConfig(year = 2026, overrides = {}) {
    const y = Number(year) || 2026;
    const base = YEAR_PRESETS[y] || (y >= 2026 ? { ...YEAR_PRESETS[2026], year: y } : { ...YEAR_PRESETS[2025], year: y });
    const minWagePln = overrides.minWagePln != null ? num(overrides.minWagePln, base.minWagePln) : base.minWagePln;
    const limitMode = overrides.limitMode === 'monthly' || overrides.limitMode === 'quarterly'
      ? overrides.limitMode
      : base.limitMode;
    const monthlyLimitPln = overrides.monthlyLimitPln != null
      ? r2(overrides.monthlyLimitPln)
      : r2(minWagePln * base.monthlyMultiplier);
    const quarterlyLimitPln = overrides.quarterlyLimitPln != null
      ? r2(overrides.quarterlyLimitPln)
      : r2(minWagePln * base.quarterlyMultiplier);
    const activeLimitPln = limitMode === 'quarterly' ? quarterlyLimitPln : monthlyLimitPln;

    return {
      ...base,
      minWagePln,
      limitMode,
      monthlyLimitPln,
      quarterlyLimitPln,
      activeLimitPln,
      vatExemptionPln: overrides.vatExemptionPln != null ? num(overrides.vatExemptionPln, base.vatExemptionPln) : base.vatExemptionPln,
    };
  }

  function formatLocalDate(d) {
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return `${yyyy}-${mm}-${dd}`;
  }

  function todayPlIso() {
    try {
      return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Warsaw' }).format(new Date());
    } catch {
      return formatLocalDate(new Date());
    }
  }

  function isValidYmd(yyyy, mm, dd) {
    if (!Number.isInteger(yyyy) || !Number.isInteger(mm) || !Number.isInteger(dd)) return false;
    if (yyyy < 1970 || yyyy > 2100 || mm < 1 || mm > 12 || dd < 1 || dd > 31) return false;
    const dt = new Date(Date.UTC(yyyy, mm - 1, dd));
    return dt.getUTCFullYear() === yyyy && (dt.getUTCMonth() + 1) === mm && dt.getUTCDate() === dd;
  }

  function parseIsoDate(raw) {
    if (raw instanceof Date) {
      return Number.isNaN(raw.getTime()) ? '' : formatLocalDate(raw);
    }
    const s = String(raw || '').trim();
    if (!s) return '';
    const m = s.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:$|T|\s)/);
    if (m) {
      const yyyy = Number(m[1]);
      const mm = Number(m[2]);
      const dd = Number(m[3]);
      if (!isValidYmd(yyyy, mm, dd)) return '';
      return `${String(yyyy).padStart(4, '0')}-${String(mm).padStart(2, '0')}-${String(dd).padStart(2, '0')}`;
    }
    const d = new Date(s);
    if (!Number.isNaN(d.getTime())) return formatLocalDate(d);
    return '';
  }

  function quarterOfMonth(ym) {
    const m = String(ym || '').match(/^(\d{4})-(\d{2})$/);
    if (!m) return 'unknown';
    const mo = Number(m[2]);
    if (!Number.isInteger(mo) || mo < 1 || mo > 12) return 'unknown';
    const q = Math.ceil(mo / 3);
    return `${m[1]}-Q${q}`;
  }

  function classifyLimitAlert(utilizationPct, periodLabel = 'okresu', { isExceeded = null } = {}) {
    const rawPct = Number(utilizationPct) || 0;
    const exceeded = isExceeded !== null ? Boolean(isExceeded) : rawPct > ALERT_THRESHOLDS.exceeded;
    const pct = (!exceeded && r1(rawPct) >= 100 && rawPct < 100) ? 99.9 : r1(rawPct);
    if (exceeded) {
      return {
        level: 'LIMIT_EXCEEDED',
        severity: 'critical',
        thresholdPct: 100,
        badge: '🚨 PRZEKROCZONO 100%',
        messagePl: `PRZEKROCZONO limit NDG dla ${periodLabel} (${pct}%)! Zgodnie z ustawą masz 7 dni na rejestrację JDG w CEIDG.`,
      };
    }
    if (pct >= ALERT_THRESHOLDS.danger) {
      return {
        level: 'DANGER_95',
        severity: 'danger',
        thresholdPct: 95,
        badge: '🔴 ALARM ≥95%',
        messagePl: `Osiągnięto ${pct}% limitu NDG w ${periodLabel} — wstrzymaj wystawianie ofert lub zaplanuj rejestrację JDG!`,
      };
    }
    if (pct >= ALERT_THRESHOLDS.critical) {
      return {
        level: 'CRITICAL_85',
        severity: 'high',
        thresholdPct: 85,
        badge: '🟠 UWAGA ≥85%',
        messagePl: `Wykorzystano ${pct}% limitu NDG w ${periodLabel} — bardzo mały zapas przychodu, rozważ przesunięcie sprzedaży na kolejny okres.`,
      };
    }
    if (pct >= ALERT_THRESHOLDS.warning) {
      return {
        level: 'WARNING_70',
        severity: 'warning',
        thresholdPct: 70,
        badge: '⚠️ OSTRZEŻENIE ≥70%',
        messagePl: `Wykorzystano ${pct}% limitu NDG w ${periodLabel} — monitoruj przychód należny ze sprzedaży.`,
      };
    }
    return {
      level: 'OK',
      severity: 'ok',
      thresholdPct: 0,
      badge: '✅ BEZPIECZNIE',
      messagePl: `Bezpieczne wykorzystanie limitu NDG w ${periodLabel} (${pct}%).`,
    };
  }

  /**
   * Normalizuje dowolny wpis z Flip Portfolio (`flip_tracker.js`) lub ręcznej listy sprzedaży
   * do ujednoliconego rekordu ewidencji sprzedaży PL.
   */
  function normalizeSaleRecord(raw) {
    if (!raw || typeof raw !== 'object') return null;
    const status = String(raw.status || 'sold').toLowerCase();
    // Do ewidencji sprzedaży i limitu NDG wchodzą wyłącznie transakcje sprzedane (wykluczamy in_stock, listed, returned).
    if (status !== 'sold') return null;

    const saleDate = parseIsoDate(raw.soldDate || raw.saleDate || raw.date || raw.data);
    const sellPricePLN = r2(Math.max(0, num(raw.sellPricePLN ?? raw.sell_price_pln ?? raw.salePricePLN ?? raw.pricePLN, 0)));
    if (sellPricePLN <= 0) return null;

    const buyBase = Math.max(0, num(raw.buyPricePLN ?? raw.buy_price_pln, 0));
    const buyShip = Math.max(0, num(raw.buyShippingPLN ?? raw.buy_shipping_pln, 0));
    const buyCustoms = Math.max(0, num(raw.importDutyAndVatPLN ?? raw.customsPLN, 0));
    const totalBuyCostPLN = raw.totalBuyCostPLN != null
      ? r2(Math.max(0, num(raw.totalBuyCostPLN, 0)))
      : r2(buyBase + buyShip + buyCustoms);

    const feePLN = r2(Math.max(0, num(raw.feePLN ?? raw.fee_pln ?? raw.commissionPLN, 0)));
    const sellShippingPLN = r2(Math.max(0, num(raw.sellShippingPLN ?? raw.sell_shipping_pln, 0)));
    const netProfitPLN = raw.netProfitPLN != null && raw.netProfitPLN !== ''
      ? r2(num(raw.netProfitPLN, 0))
      : r2(sellPricePLN - feePLN - sellShippingPLN - totalBuyCostPLN);
    const roiPct = totalBuyCostPLN > 0 ? r1((netProfitPLN / totalBuyCostPLN) * 100) : 0;

    const brand = String(raw.brand || '').trim();
    const model = String(raw.model || '').trim();
    const sizeEU = String(raw.sizeEU || raw.size_eu || raw.size || '').trim();
    const sku = String(raw.sku || raw.styleCode || '').trim().toUpperCase();
    const description = String(
      raw.description || raw.opis || raw.title || `${brand} ${model}${sizeEU ? ` EU ${sizeEU}` : ''}`.trim() || sku || 'Towar resell'
    ).trim();

    return {
      id: String(raw.id || ''),
      saleDate: saleDate || todayPlIso(),
      purchaseDate: parseIsoDate(raw.purchaseDate || raw.purchase_date || '') || '',
      sku,
      brand,
      model,
      sizeEU,
      description,
      sourceStore: String(raw.sourceStore || raw.source_store || raw.source || '').trim(),
      platform: String(raw.platform || 'Vinted').trim(),
      buyPricePLN: totalBuyCostPLN,
      feePLN,
      sellShippingPLN,
      sellPricePLN,
      netProfitPLN,
      roiPct,
      receiptRef: String(raw.receiptRef || raw.invoiceNo || raw.notes || '').trim(),
    };
  }

  /**
   * Porównuje szacowane obciążenie podatkowe + składkę zdrowotną dla 4 najpopularniejszych
   * form rozliczeń resellera w Polsce.
   */
  function comparePolishTaxRegimes({
    annualRevenuePln = 0,
    annualCostPln = 0,
    year = 2026,
    monthsActive = 12,
    fitsNdgLimit = true,
    hasOtherEmploymentIncome = false,
  } = {}) {
    const cfg = resolveYearConfig(year);
    const rev = Math.max(0, num(annualRevenuePln, 0));
    const cost = Math.max(0, num(annualCostPln, 0));
    const income = Math.max(0, r2(rev - cost));
    const months = Math.max(1, Math.min(12, Math.round(num(monthsActive, 12))));

    // 1. Działalność nierejestrowana (PIT-36 wg skali: 12% do 120k minus kwota zmniejszająca 3600 zł, 32% > 120k; 0 zł zdrowotnej!)
    const taxReduction = hasOtherEmploymentIncome ? 0 : r2(cfg.taxFreeAllowancePln * 0.12);
    const pitByScaleGross = income <= 120000
      ? income * 0.12
      : (120000 * 0.12 + (income - 120000) * 0.32);
    const ndgPit = r2(Math.max(0, pitByScaleGross - taxReduction));
    const ndgTotal = ndgPit;

    // 2. JDG Ryczałt 3% (handel) + składka zdrowotna wg progu przychodu (<60k / 60-300k / >300k)
    const ryczaltTax = r2(rev * 0.03);
    const hr = cfg.healthRyczaltMonthly;
    const ryczaltHealthPerMonth = rev <= 60000 ? hr.tier1 : (rev <= 300000 ? hr.tier2 : hr.tier3);
    const ryczaltHealth = r2(ryczaltHealthPerMonth * months);
    // Na ryczałcie można odliczyć 50% składki zdrowotnej od przychodu (uproszczony zysk podatkowy ~3% * 50% zdrowotnej).
    const ryczaltTaxAdjusted = r2(Math.max(0, rev - ryczaltHealth * 0.5) * 0.03);
    const ryczaltTotal = r2(ryczaltTaxAdjusted + ryczaltHealth);

    // 3. JDG Skala podatkowa (art. 27 ust. 1 PIT: 12% do 120k - 3600 zł, 10 800 + 32% nadwyżki ponad 120k + 9% zdrowotna)
    const skalaPit = r2(Math.max(0, pitByScaleGross - taxReduction));
    const skalaHealth = r2(Math.max(income * 0.09, cfg.minHealthMonthlyPln * months));
    const skalaTotal = r2(skalaPit + skalaHealth);

    // 4. JDG Podatek liniowy (19% od dochodu + 4,9% zdrowotna, limit odliczenia zdrowotnej wg roku: 12 900 w 2025 / 14 100 w 2026)
    const linHealth = r2(Math.max(income * 0.049, cfg.minHealthMonthlyPln * months));
    const linHealthCap = cfg.liniowyHealthCapPln || 14100;
    const linHealthDeduct = Math.min(linHealth, linHealthCap);
    const linPit = r2(Math.max(0, income - linHealthDeduct) * 0.19);
    const linTotal = r2(linPit + linHealth);

    const regimes = [
      {
        id: 'ndg_pit12',
        label: 'Działalność nierejestrowana (PIT-36 skala 12%)',
        eligible: fitsNdgLimit,
        ineligibleReason: fitsNdgLimit ? '' : 'Przekroczono ustawowy limit przychodu NDG — wymagana rejestracja JDG.',
        taxPln: ndgPit,
        healthPln: 0,
        totalBurdenPln: ndgTotal,
        netAfterTaxPln: r2(income - ndgTotal),
        effectiveRatePct: income > 0 ? r1((ndgTotal / income) * 100) : 0,
      },
      {
        id: 'jdg_ryczalt_3',
        label: 'JDG Ryczałt 3% (handel) + zdrowotna',
        eligible: true,
        ineligibleReason: '',
        taxPln: ryczaltTaxAdjusted,
        healthPln: ryczaltHealth,
        totalBurdenPln: ryczaltTotal,
        netAfterTaxPln: r2(income - ryczaltTotal),
        effectiveRatePct: income > 0 ? r1((ryczaltTotal / income) * 100) : 0,
        note: `Ryczałt 3% od przychodu (przed odliczeniem 50% zdrowotnej: ${ryczaltTax} zł).`,
      },
      {
        id: 'jdg_skala',
        label: 'JDG Skala podatkowa (12%/32% + 9% zdrowotna)',
        eligible: true,
        ineligibleReason: '',
        taxPln: skalaPit,
        healthPln: skalaHealth,
        totalBurdenPln: skalaTotal,
        netAfterTaxPln: r2(income - skalaTotal),
        effectiveRatePct: income > 0 ? r1((skalaTotal / income) * 100) : 0,
      },
      {
        id: 'jdg_liniowy',
        label: 'JDG Podatek liniowy (19% + 4,9% zdrowotna)',
        eligible: true,
        ineligibleReason: '',
        taxPln: linPit,
        healthPln: linHealth,
        totalBurdenPln: linTotal,
        netAfterTaxPln: r2(income - linTotal),
        effectiveRatePct: income > 0 ? r1((linTotal / income) * 100) : 0,
      },
    ];

    const eligibleRegimes = regimes.filter((r) => r.eligible).sort((a, b) => a.totalBurdenPln - b.totalBurdenPln);
    const recommended = eligibleRegimes[0] || regimes[1];

    return {
      year: cfg.year,
      annualRevenuePln: r2(rev),
      annualCostPln: r2(cost),
      annualIncomePln: income,
      recommendedId: recommended.id,
      recommendedLabel: recommended.label,
      regimes,
    };
  }

  /**
   * Główna funkcja analityczna ewidencji resellera PL:
   * wylicza przychód miesięczny i kwartalny vs limit NDG (z alertami 70%/85%/95%/>100%),
   * status DAC7 per platforma, limit VAT oraz porównanie form opodatkowania JDG.
   */
  function analyzeResellerFinances(entries, opts = {}) {
    const rawList = Array.isArray(entries)
      ? entries
      : (entries && Array.isArray(entries.items) ? entries.items : []);
    const sales = rawList
      .map(normalizeSaleRecord)
      .filter(Boolean)
      .sort((a, b) => a.saleDate.localeCompare(b.saleDate));

    const explicitRefDate = parseIsoDate(opts.referenceDate || '');
    const defaultRefDate = explicitRefDate || (sales.length ? sales[sales.length - 1].saleDate : todayPlIso());
    const targetYear = Number(opts.year) || Number(defaultRefDate.slice(0, 4)) || 2026;
    const cfg = resolveYearConfig(targetYear, opts);

    const yearSales = sales.filter((s) => Number(s.saleDate.slice(0, 4)) === cfg.year);
    const yearRefDate = explicitRefDate && Number(explicitRefDate.slice(0, 4)) === cfg.year
      ? explicitRefDate
      : (yearSales.length ? yearSales[yearSales.length - 1].saleDate : `${cfg.year}-01-01`);
    const activeMonth = opts.month || yearRefDate.slice(0, 7);
    const activeQuarter = opts.quarter || quarterOfMonth(activeMonth);

    // Agregacja miesięczna
    const monthMap = new Map();
    const quarterMap = new Map();
    const platformMap = new Map();

    for (const s of yearSales) {
      const ym = s.saleDate.slice(0, 7);
      const qk = quarterOfMonth(ym);

      const m = monthMap.get(ym) || {
        period: ym, salesCount: 0, revenuePln: 0, buyCostPln: 0, feesPln: 0, shippingPln: 0, netProfitPln: 0,
      };
      m.salesCount += 1;
      m.revenuePln = r2(m.revenuePln + s.sellPricePLN);
      m.buyCostPln = r2(m.buyCostPln + s.buyPricePLN);
      m.feesPln = r2(m.feesPln + s.feePLN);
      m.shippingPln = r2(m.shippingPln + s.sellShippingPLN);
      m.netProfitPln = r2(m.netProfitPln + s.netProfitPLN);
      monthMap.set(ym, m);

      const q = quarterMap.get(qk) || {
        period: qk, salesCount: 0, revenuePln: 0, buyCostPln: 0, feesPln: 0, shippingPln: 0, netProfitPln: 0,
      };
      q.salesCount += 1;
      q.revenuePln = r2(q.revenuePln + s.sellPricePLN);
      q.buyCostPln = r2(q.buyCostPln + s.buyPricePLN);
      q.feesPln = r2(q.feesPln + s.feePLN);
      q.shippingPln = r2(q.shippingPln + s.sellShippingPLN);
      q.netProfitPln = r2(q.netProfitPln + s.netProfitPLN);
      quarterMap.set(qk, q);

      const pKey = s.platform || 'Inna';
      const p = platformMap.get(pKey) || { platform: pKey, salesCount: 0, revenuePln: 0, feesPln: 0, netProfitPln: 0 };
      p.salesCount += 1;
      p.revenuePln = r2(p.revenuePln + s.sellPricePLN);
      p.feesPln = r2(p.feesPln + s.feePLN);
      p.netProfitPln = r2(p.netProfitPln + s.netProfitPLN);
      platformMap.set(pKey, p);
    }

    const monthlyBreakdown = [...monthMap.values()]
      .sort((a, b) => a.period.localeCompare(b.period))
      .map((m) => {
        const isExceeded = cfg.monthlyLimitPln > 0 && m.revenuePln > cfg.monthlyLimitPln + 1e-9;
        const rawPct = cfg.monthlyLimitPln > 0 ? (m.revenuePln / cfg.monthlyLimitPln) * 100 : 0;
        const pct = (!isExceeded && m.revenuePln < cfg.monthlyLimitPln && r1(rawPct) >= 100) ? 99.9 : r1(rawPct);
        const alert = classifyLimitAlert(pct, `miesiąca ${m.period}`, { isExceeded });
        return {
          ...m,
          limitPln: cfg.monthlyLimitPln,
          remainingPln: r2(Math.max(0, cfg.monthlyLimitPln - m.revenuePln)),
          overLimitPln: isExceeded ? r2(m.revenuePln - cfg.monthlyLimitPln) : 0,
          utilizationPct: pct,
          alert,
        };
      });

    const quarterlyBreakdown = [...quarterMap.values()]
      .sort((a, b) => a.period.localeCompare(b.period))
      .map((q) => {
        const isExceeded = cfg.quarterlyLimitPln > 0 && q.revenuePln > cfg.quarterlyLimitPln + 1e-9;
        const rawPct = cfg.quarterlyLimitPln > 0 ? (q.revenuePln / cfg.quarterlyLimitPln) * 100 : 0;
        const pct = (!isExceeded && q.revenuePln < cfg.quarterlyLimitPln && r1(rawPct) >= 100) ? 99.9 : r1(rawPct);
        const alert = classifyLimitAlert(pct, `kwartału ${q.period}`, { isExceeded });
        return {
          ...q,
          limitPln: cfg.quarterlyLimitPln,
          remainingPln: r2(Math.max(0, cfg.quarterlyLimitPln - q.revenuePln)),
          overLimitPln: isExceeded ? r2(q.revenuePln - cfg.quarterlyLimitPln) : 0,
          utilizationPct: pct,
          alert,
        };
      });

    // Aktywny okres do głównego statusu NDG
    const activeMonthObj = monthlyBreakdown.find((m) => m.period === activeMonth) || {
      period: activeMonth,
      salesCount: 0,
      revenuePln: 0,
      buyCostPln: 0,
      feesPln: 0,
      shippingPln: 0,
      netProfitPln: 0,
      limitPln: cfg.monthlyLimitPln,
      remainingPln: cfg.monthlyLimitPln,
      overLimitPln: 0,
      utilizationPct: 0,
      alert: classifyLimitAlert(0, `miesiąca ${activeMonth}`, { isExceeded: false }),
    };

    const activeQuarterObj = quarterlyBreakdown.find((q) => q.period === activeQuarter) || {
      period: activeQuarter,
      salesCount: 0,
      revenuePln: 0,
      buyCostPln: 0,
      feesPln: 0,
      shippingPln: 0,
      netProfitPln: 0,
      limitPln: cfg.quarterlyLimitPln,
      remainingPln: cfg.quarterlyLimitPln,
      overLimitPln: 0,
      utilizationPct: 0,
      alert: classifyLimitAlert(0, `kwartału ${activeQuarter}`, { isExceeded: false }),
    };

    const primaryPeriod = cfg.limitMode === 'quarterly' ? activeQuarterObj : activeMonthObj;
    const anyPeriodExceeded = cfg.limitMode === 'quarterly'
      ? quarterlyBreakdown.some((q) => q.overLimitPln > 0)
      : monthlyBreakdown.some((m) => m.overLimitPln > 0);

    // DAC7 per platforma (próg: >= 30 sprzedaży LUB > 2000 EUR rocznie)
    const rawEurRate = num(opts.eurPlnRate, DAC7_LIMITS.defaultEurPln);
    const eurRate = rawEurRate > 0 ? rawEurRate : DAC7_LIMITS.defaultEurPln;
    const dac7ThresholdPln = r2(DAC7_LIMITS.maxRevenueEurPerYear * eurRate);
    const dac7ByPlatform = [...platformMap.values()].map((p) => {
      const txPct = r1((p.salesCount / DAC7_LIMITS.maxTransactionsPerYear) * 100);
      const revPct = dac7ThresholdPln > 0 ? r1((p.revenuePln / dac7ThresholdPln) * 100) : 0;
      const triggered = p.salesCount >= DAC7_LIMITS.maxTransactionsPerYear || p.revenuePln > dac7ThresholdPln;
      return {
        ...p,
        dac7MaxTransactions: DAC7_LIMITS.maxTransactionsPerYear,
        dac7ThresholdPln,
        txUtilizationPct: txPct,
        revenueUtilizationPct: revPct,
        dac7Triggered: triggered,
        statusLabel: triggered
          ? '📋 DAC7 PRZEKROCZONY — platforma przekaże raport roczny do KAS'
          : (txPct >= 70 || revPct >= 70 ? '⚠️ Zbliżasz się do progu raportowania DAC7' : '✅ Poniżej progu DAC7'),
      };
    });

    // Podsumowanie roczne + VAT + porównanie JDG
    const annualRevenuePln = r2(yearSales.reduce((a, s) => a + s.sellPricePLN, 0));
    const annualBuyCostPln = r2(yearSales.reduce((a, s) => a + s.buyPricePLN, 0));
    const annualFeesAndShipPln = r2(yearSales.reduce((a, s) => a + s.feePLN + s.sellShippingPLN, 0));
    const annualTotalCostPln = r2(annualBuyCostPln + annualFeesAndShipPln);
    const annualNetProfitPln = r2(yearSales.reduce((a, s) => a + s.netProfitPLN, 0));
    const vatUtilizationPct = cfg.vatExemptionPln > 0 ? r1((annualRevenuePln / cfg.vatExemptionPln) * 100) : 0;

    const monthsActive = opts.monthsActive != null ? num(opts.monthsActive, 12) : 12;
    const taxComparison = comparePolishTaxRegimes({
      annualRevenuePln,
      annualCostPln: annualTotalCostPln,
      year: cfg.year,
      monthsActive,
      fitsNdgLimit: !anyPeriodExceeded,
      hasOtherEmploymentIncome: Boolean(opts.hasOtherEmploymentIncome),
    });

    return {
      year: cfg.year,
      config: cfg,
      ndgStatus: {
        limitMode: cfg.limitMode,
        activePeriodLabel: primaryPeriod.period,
        revenuePln: primaryPeriod.revenuePln,
        limitPln: primaryPeriod.limitPln,
        remainingPln: primaryPeriod.remainingPln,
        overLimitPln: primaryPeriod.overLimitPln,
        utilizationPct: primaryPeriod.utilizationPct,
        alert: primaryPeriod.alert,
        anyPeriodExceeded,
        mustRegisterJdg: anyPeriodExceeded,
        activeMonth: activeMonthObj,
        activeQuarter: activeQuarterObj,
      },
      annualSummary: {
        salesCount: yearSales.length,
        revenuePln: annualRevenuePln,
        buyCostPln: annualBuyCostPln,
        feesAndShippingPln: annualFeesAndShipPln,
        netProfitPln: annualNetProfitPln,
        roiPct: annualBuyCostPln > 0 ? r1((annualNetProfitPln / annualBuyCostPln) * 100) : 0,
        vatExemptionPln: cfg.vatExemptionPln,
        vatUtilizationPct,
        vatThresholdExceeded: annualRevenuePln > cfg.vatExemptionPln + 1e-9,
      },
      monthlyBreakdown,
      quarterlyBreakdown,
      dac7ByPlatform,
      taxComparison,
      sales: yearSales,
    };
  }

  /**
   * Neutralizuje CSV Formula Injection (pola tekstowe zaczynające się od opcjonalnych spacji/nowych linii + =, +, -, @, \t, \r)
   * oraz bezpiecznie escapuje znaki specjalne zgodnie z RFC-4180.
   */
  function csvCell(val, { delimiter = ';', isNumeric = false, decimalComma = true } = {}) {
    if (val === null || val === undefined) return '';
    if (isNumeric && typeof val === 'number' && Number.isFinite(val)) {
      const formatted = val.toFixed(2);
      return decimalComma ? formatted.replace('.', ',') : formatted;
    }
    let s = String(val);
    if (!isNumeric && /^[\t\r\n ]*[=+\-@]|^[\t\r]/.test(s)) {
      s = `'${s}`;
    }
    const mustQuote = s.includes(delimiter) || s.includes('"') || s.includes('\n') || s.includes('\r');
    return mustQuote ? `"${s.replace(/"/g, '""')}"` : s;
  }

  /**
   * Eksportuje ewidencję sprzedaży PL do czystego CSV gotowego pod Microsoft Excel (UTF-8 BOM `\uFEFF`,
   * domyślnie separator `;` i polski przecinek dziesiętny) dla księgowej lub PIT-36.
   */
  function exportSalesLedgerCsv(entries, opts = {}) {
    const delimiter = opts.delimiter || ';';
    const decimalComma = opts.decimalComma !== false;
    const includeBom = opts.includeBom !== false;
    const includeSummaryRow = opts.includeSummaryRow !== false;
    const lineEnding = opts.crlf !== false ? '\r\n' : '\n';

    const rawList = Array.isArray(entries)
      ? entries
      : (entries && Array.isArray(entries.items) ? entries.items : []);
    let sales = rawList.map(normalizeSaleRecord).filter(Boolean);
    if (opts.year) {
      const y = Number(opts.year);
      sales = sales.filter((s) => Number(s.saleDate.slice(0, 4)) === y);
    }
    if (opts.month) {
      sales = sales.filter((s) => s.saleDate.slice(0, 7) === String(opts.month));
    }
    if (opts.quarter) {
      sales = sales.filter((s) => quarterOfMonth(s.saleDate.slice(0, 7)) === String(opts.quarter));
    }
    sales.sort((a, b) => a.saleDate.localeCompare(b.saleDate));

    const headers = [
      'Lp.',
      'Data sprzedaży',
      'SKU',
      'Opis',
      'Cena zakupu (PLN)',
      'Platforma',
      'Prowizja (PLN)',
      'Wysyłka sprzedawcy (PLN)',
      'Cena sprzedaży (PLN)',
      'Zysk netto (PLN)',
      'ROI (%)',
      'Sklep zakupu',
    ];

    const rows = [headers.map((h) => csvCell(h, { delimiter })).join(delimiter)];
    let sumBuy = 0;
    let sumFee = 0;
    let sumShip = 0;
    let sumSell = 0;
    let sumProfit = 0;

    sales.forEach((s, idx) => {
      sumBuy = r2(sumBuy + s.buyPricePLN);
      sumFee = r2(sumFee + s.feePLN);
      sumShip = r2(sumShip + s.sellShippingPLN);
      sumSell = r2(sumSell + s.sellPricePLN);
      sumProfit = r2(sumProfit + s.netProfitPLN);

      const line = [
        String(idx + 1),
        csvCell(s.saleDate, { delimiter }),
        csvCell(s.sku, { delimiter }),
        csvCell(s.description, { delimiter }),
        csvCell(s.buyPricePLN, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.platform, { delimiter }),
        csvCell(s.feePLN, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.sellShippingPLN, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.sellPricePLN, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.netProfitPLN, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.roiPct, { delimiter, isNumeric: true, decimalComma }),
        csvCell(s.sourceStore, { delimiter }),
      ].join(delimiter);
      rows.push(line);
    });

    if (includeSummaryRow && sales.length > 0) {
      const totalRoi = sumBuy > 0 ? r1((sumProfit / sumBuy) * 100) : 0;
      rows.push([
        '',
        'SUMA',
        '',
        `Liczba transakcji: ${sales.length}`,
        csvCell(sumBuy, { delimiter, isNumeric: true, decimalComma }),
        '',
        csvCell(sumFee, { delimiter, isNumeric: true, decimalComma }),
        csvCell(sumShip, { delimiter, isNumeric: true, decimalComma }),
        csvCell(sumSell, { delimiter, isNumeric: true, decimalComma }),
        csvCell(sumProfit, { delimiter, isNumeric: true, decimalComma }),
        csvCell(totalRoi, { delimiter, isNumeric: true, decimalComma }),
        '',
      ].join(delimiter));
    }

    const body = rows.join(lineEnding) + lineEnding;
    return includeBom ? `${UTF8_BOM}${body}` : body;
  }

  function writeSalesLedgerCsv(filePath, entries, opts = {}) {
    if (!fs || !path) throw new Error('File system not available');
    const csv = exportSalesLedgerCsv(entries, opts);
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    fs.writeFileSync(filePath, csv, 'utf8');
    return { filePath, bytes: Buffer.byteLength(csv, 'utf8') };
  }

  return {
    UTF8_BOM,
    YEAR_PRESETS,
    DAC7_LIMITS,
    ALERT_THRESHOLDS,
    resolveYearConfig,
    quarterOfMonth,
    classifyLimitAlert,
    normalizeSaleRecord,
    comparePolishTaxRegimes,
    analyzeResellerFinances,
    exportSalesLedgerCsv,
    writeSalesLedgerCsv,
  };
});

// Tryb CLI (Node.js):
// node scripts/resell_tax_pl.js --input data/flip_portfolio.json --year 2026 [--export-csv ewidencja_2026.csv]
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
    console.log('Użycie: node scripts/resell_tax_pl.js --input <flip_portfolio.json> [--year 2026] [--mode quarterly|monthly] [--export-csv <sciezka.csv>]');
    process.exit(0);
  }
  const raw = JSON.parse(fs.readFileSync(inputPath, 'utf8'));
  const year = Number(get('--year', 2026));
  const limitMode = get('--mode', '');
  const opts = { year };
  if (limitMode) opts.limitMode = limitMode;
  const report = api.analyzeResellerFinances(raw, opts);
  const csvOut = get('--export-csv', '');
  if (csvOut) {
    api.writeSalesLedgerCsv(csvOut, raw, opts);
  }
  console.log(JSON.stringify(report, null, 2));
}

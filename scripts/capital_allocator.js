#!/usr/bin/env node
/**
 * Perelki Wave 7 — Reseller Capital Allocator & Knapsack Portfolio Optimizer
 * (`scripts/capital_allocator.js`).
 *
 * Mając budżet (np. 2 000 / 5 000 / 10 000 zł) oraz listę bieżących okazji ze skanera,
 * rozwiązuje wielowymiarowy problem plecakowy 0-1 (Exact Branch-and-Bound z górnym oszacowaniem
 * ułamkowym), maksymalizując realny zysk netto (PLN) oraz płynność rozmiarów (HOT > MID),
 * przy jednoczesnym rygorystycznym egzekwowaniu ograniczeń dywersyfikacji i ryzyka:
 *   - brak lokowania kapitału w oferty zablokowane przez Anti-Fake (risk >= 50) lub pułapki GS/Youth,
 *   - limit koncentracji na jedną markę (`maxSharePerBrandPct`),
 *   - limit koncentracji na jeden kod SKU (`maxSharePerSkuPct` + `maxUnitsPerSku`),
 *   - limit zamrożenia w Long Hold (`maxLongHoldSharePct`) dla utrzymania płynnego cashflow,
 *   - domyślna blokada (lub ścisły limit) rozmiarów BRICK,
 *   - opcjonalna poduszka gotówkowa (`reserveCashPct`) oraz porównanie z naiwnym algorytmem zachłannym.
 *
 * Zero zewnętrznych zależności npm (CommonJS + UMD `globalThis.PerelkiCapitalAllocator` + CLI).
 */
'use strict';

(function (root, factory) {
  let brandSizeMatrix = null;
  let holdAdvisor = null;
  let platformFees = null;
  if (typeof require === 'function') {
    try { brandSizeMatrix = require('./brand_size_matrix.js'); } catch { brandSizeMatrix = null; }
    try { holdAdvisor = require('./hold_vs_flip_advisor.js'); } catch { holdAdvisor = null; }
    try { platformFees = require('./platform_fees.js'); } catch { platformFees = null; }
  } else if (root) {
    brandSizeMatrix = root.PerelkiBrandSizeMatrix || null;
    holdAdvisor = root.PerelkiHoldVsFlip || null;
    platformFees = root.PerelkiPlatformFees || null;
  }
  const api = factory(brandSizeMatrix, holdAdvisor, platformFees);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiCapitalAllocator = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (brandSizeMatrix, holdAdvisor, platformFees) {
  const DEFAULT_BUDGET_TIERS = [2000, 5000, 10000];

  const STRATEGY_PROFILES = {
    fast_cashflow: {
      id: 'fast_cashflow',
      labelPl: 'Szybki obrót gotówki (mały budżet / max velocity)',
      capitalCostAnnualPct: 30,
      maxSharePerBrandPct: 55,
      maxSharePerSkuPct: 45,
      maxUnitsPerSku: 2,
      maxLongHoldSharePct: 15,
      maxBrickSharePct: 0,
      excludeBrick: true,
      liquidityWeight: 0.32,
      velocityWeight: 0.28,
      profitWeight: 1.0,
    },
    balanced: {
      id: 'balanced',
      labelPl: 'Zbalansowany (max zysk netto + płynność HOT + dywersyfikacja)',
      capitalCostAnnualPct: 18,
      maxSharePerBrandPct: 50,
      maxSharePerSkuPct: 40,
      maxUnitsPerSku: 2,
      maxLongHoldSharePct: 35,
      maxBrickSharePct: 0,
      excludeBrick: true,
      liquidityWeight: 0.22,
      velocityWeight: 0.16,
      profitWeight: 1.0,
    },
    growth_hold: {
      id: 'growth_hold',
      labelPl: 'Wzrost kapitału (dopuszczony większy udział DS Hold)',
      capitalCostAnnualPct: 12,
      maxSharePerBrandPct: 55,
      maxSharePerSkuPct: 45,
      maxUnitsPerSku: 3,
      maxLongHoldSharePct: 65,
      maxBrickSharePct: 15,
      excludeBrick: false,
      liquidityWeight: 0.12,
      velocityWeight: 0.08,
      profitWeight: 1.0,
    },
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

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function num(val, fallback = 0) {
    if (val === undefined || val === null || val === '' || typeof val === 'boolean') return fallback;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  }

  function canonicalBrandLabel(brandRaw, sku = '', title = '') {
    const raw = String(brandRaw || '').trim();
    if (brandSizeMatrix && typeof brandSizeMatrix.detectKnownBrand === 'function') {
      const id = brandSizeMatrix.detectKnownBrand(raw, { sku, title });
      if (id) {
        const low = `${raw} ${title}`.toLowerCase();
        if (id === 'nike' && /jordan|\baj\s*[134]\b/i.test(low)) return 'Jordan';
        const labels = {
          nike: 'Nike',
          adidas: 'adidas',
          new_balance: 'New Balance',
          asics: 'Asics',
          salomon: 'Salomon',
        };
        if (labels[id]) return labels[id];
      }
    }
    return raw || 'Inna';
  }

  /**
   * Normalizuje, wzbogaca (matryca marek + Hold-vs-Flip + płynność) i filtruje kandydatów.
   * Odrzuca fejki, pułapki GS, oferty ze stratą oraz (domyślnie) rozmiary BRICK.
   */
  function prepareCandidateOffers(rawOffers, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const profile = STRATEGY_PROFILES[safeOpts.strategy] || STRATEGY_PROFILES.balanced;
    const excludeBrick = safeOpts.excludeBrick !== undefined ? Boolean(safeOpts.excludeBrick) : profile.excludeBrick;
    const allowYouthGS = Boolean(safeOpts.allowYouthGS);
    const allowUsed = Boolean(safeOpts.allowUsed);
    const maxAntiFakeRisk = clamp(num(safeOpts.maxAntiFakeRisk, 49), 0, 100);
    const minNetProfitPln = num(safeOpts.minNetProfitPln, 1);
    const minRoiPct = num(safeOpts.minRoiPct, 0);
    const quarter = safeOpts.quarter || undefined;
    const capitalCostAnnualPct = num(safeOpts.capitalCostAnnualPct, profile.capitalCostAnnualPct);

    const list = Array.isArray(rawOffers) ? rawOffers : [];
    const eligible = [];
    const rejected = [];

    for (let idx = 0; idx < list.length; idx++) {
      const raw = list[idx];
      if (!raw || typeof raw !== 'object') {
        rejected.push({ index: idx, id: `offer_${idx}`, reasonCode: 'INVALID_OBJECT', reasonPl: 'Nieprawidłowy rekord oferty.' });
        continue;
      }

      const id = String(raw.id || `offer_${idx + 1}`);
      const title = String(raw.title || raw.model || raw.sku || `Oferta #${idx + 1}`).replace(/\0/g, '').trim();
      const sku = String(raw.sku || raw.styleCode || '').replace(/\0/g, '').trim().toUpperCase();
      const condition = String(raw.condition || 'DS').trim().toUpperCase();
      const buyCostPln = r2(num(raw.buyCostPln ?? raw.effectiveLandedCostPln ?? raw.totalCostPLN ?? raw.buyPricePln ?? raw.pricePLN ?? raw.price, 0));
      const antiFakeRiskScore = clamp(num(raw.antiFakeRiskScore ?? (raw.antiFake && raw.antiFake.riskScore), 0), 0, 100);
      const antiFakeBlocked = Boolean(raw.antiFakeBlocked || (raw.antiFake && raw.antiFake.isBlocked));

      // 1. Filtry twarde bezpieczeństwa
      if (antiFakeBlocked || antiFakeRiskScore > maxAntiFakeRisk) {
        rejected.push({
          index: idx, id, sku, title, buyCostPln,
          reasonCode: 'ANTIFAKE_BLOCKED',
          reasonPl: `Odrzucono przez Anti-Fake (ryzyko ${antiFakeRiskScore}/100 > limit ${maxAntiFakeRisk}).`,
        });
        continue;
      }
      if (!allowUsed && condition === 'USED') {
        rejected.push({
          index: idx, id, sku, title, buyCostPln,
          reasonCode: 'USED_EXCLUDED',
          reasonPl: 'Odrzucono ofertę używaną (USED) — alokator domyślnie inwestuje w nowe pary DS.',
        });
        continue;
      }
      if (buyCostPln <= 0) {
        rejected.push({
          index: idx, id, sku, title, buyCostPln,
          reasonCode: 'INVALID_COST',
          reasonPl: 'Brak dodatniego kosztu zakupu (buyCostPln <= 0).',
        });
        continue;
      }

      const brand = canonicalBrandLabel(raw.brand, sku, title);

      // 2. Klasyfikacja rozmiaru per marka
      let sizeCode = String(raw.sizeTier || raw.liquidityCode || '').trim().toUpperCase();
      let sizeNormalized = String(raw.size || raw.sizeEU || (Array.isArray(raw.hotSizes) && raw.hotSizes[0]) || (Array.isArray(raw.sizesEU) && raw.sizesEU[0]) || '').trim();
      let isYouthGS = Boolean(raw.isYouthGS);

      if (brandSizeMatrix && (sizeNormalized || !sizeCode)) {
        const liq = brandSizeMatrix.classifyBrandSizeLiquidity(sizeNormalized || '43', {
          brand,
          sku,
          title,
          gender: raw.gender || '',
        });
        if (!sizeCode) sizeCode = liq.liquidityCode;
        sizeNormalized = liq.sizeNormalized || sizeNormalized;
        isYouthGS = isYouthGS || liq.isYouthGS || sizeCode === 'YOUTH_GS';
      }
      if (!['HOT', 'MID', 'BRICK', 'YOUTH_GS'].includes(sizeCode)) sizeCode = 'MID';

      if (isYouthGS && !allowYouthGS) {
        rejected.push({
          index: idx, id, sku, title, buyCostPln, sizeCode: 'YOUTH_GS',
          reasonCode: 'YOUTH_GS_EXCLUDED',
          reasonPl: `Wykluczono rozmiarówkę GS/Youth (${sizeNormalized || 'GS'}) — ryzyko błędnej wyceny dorosłym benchmarkiem.`,
        });
        continue;
      }
      if (sizeCode === 'BRICK' && excludeBrick) {
        rejected.push({
          index: idx, id, sku, title, buyCostPln, sizeCode: 'BRICK',
          reasonCode: 'BRICK_EXCLUDED',
          reasonPl: `Wykluczono rozmiar BRICK (${sizeNormalized || 'BRICK'}) — niska płynność zamraża kapitał.`,
        });
        continue;
      }

      // 3. Wyliczenie / pobranie zysku netto PLN i rekomendacji Hold-vs-Flip
      const rawNet = raw.netProfitPln ?? raw.netProfitPLN ?? raw.bestNetProfitPLN;
      let netProfitPln = rawNet !== undefined && rawNet !== null && rawNet !== ''
        ? r2(num(rawNet, 0))
        : null;
      const marketResalePln = r2(num(
        raw.marketResalePln ?? raw.resalePricePln ?? raw.marketMedianPLN ?? raw.resaleReferencePLN,
        0,
      ));

      let holdReport = null;
      if (holdAdvisor && typeof holdAdvisor.adviseHoldVsFlip === 'function') {
        holdReport = holdAdvisor.adviseHoldVsFlip({
          sku,
          brand,
          title,
          model: raw.model || '',
          silhouette: raw.silhouette || '',
          size: sizeNormalized,
          sizeTier: sizeCode,
          condition,
          buyCostPln,
          marketResalePln: marketResalePln > 0 ? marketResalePln : undefined,
          currentNetProfitPln: netProfitPln !== null ? netProfitPln : undefined,
          estSellDays: num(raw.estSellDays, 0) || undefined,
          quarter,
          capitalCostAnnualPct,
        }, { benchmarks: safeOpts.benchmarks });
        if (netProfitPln === null) {
          netProfitPln = holdReport.input.currentNetProfitPln;
        }
      } else if (netProfitPln === null) {
        netProfitPln = marketResalePln > 0 ? r2(marketResalePln * 0.88 - buyCostPln) : 0;
      }

      const roiPct = r1((netProfitPln / buyCostPln) * 100);
      if (netProfitPln < minNetProfitPln || roiPct < minRoiPct) {
        rejected.push({
          index: idx, id, sku, title, buyCostPln, netProfitPln, roiPct,
          reasonCode: 'LOW_PROFIT_OR_ROI',
          reasonPl: `Zysk netto (${netProfitPln} zł, ROI ${roiPct}%) poniżej progu (min. ${minNetProfitPln} zł / ${minRoiPct}% ROI).`,
        });
        continue;
      }

      const estSellDays = Math.max(2, Math.round(
        num(raw.estSellDays, 0)
        || (holdReport ? holdReport.liquidity.estSellDays : (sizeCode === 'HOT' ? 5 : (sizeCode === 'MID' ? 14 : 45)))
      ));
      const liquidityScore = holdReport
        ? holdReport.liquidity.liquidityScore
        : (sizeCode === 'HOT' ? 88 : (sizeCode === 'MID' ? 62 : 25));

      const holdRecommendation = String(raw.holdRecommendation || (holdReport ? holdReport.recommendation : 'QUICK_FLIP')).toUpperCase();
      const isLongHold = holdRecommendation === 'LONG_HOLD';

      // W trybie growth_hold uwzględniamy część premii z rekomendowanego horyzontu (po koszcie kapitału),
      // w pozostałych trybach optymalizujemy przede wszystkim zysk netto bazowy + płynność HOT + szybkość obrotu!
      const plannedProfitPln = (safeOpts.strategy === 'growth_hold' && holdReport && holdReport.scenarios[holdRecommendation])
        ? Math.max(netProfitPln, holdReport.scenarios[holdRecommendation].economicNetProfitPln)
        : netProfitPln;

      // Funkcja użyteczności plecakowej: realny zysk netto (główna oś) + premia za płynność HOT i prędkość obrotu - korekta ryzyka Anti-Fake
      const sizeMult = sizeCode === 'HOT' ? 1.0 + profile.liquidityWeight : (sizeCode === 'MID' ? 1.0 : 0.62);
      const velocityMult = 1.0 + profile.velocityWeight * clamp(10 / Math.max(3, estSellDays), 0.15, 1.5);
      const safetyMult = 1.0 - (antiFakeRiskScore / 100) * 0.35;
      const utilityScore = r2(plannedProfitPln * profile.profitWeight * sizeMult * velocityMult * safetyMult);

      const maxQty = clamp(Math.floor(num(raw.quantity ?? raw.availableQty, 1)), 1, 5);
      const skuKey = sku || `${brand}:${title.toLowerCase().slice(0, 32)}`;

      for (let q = 0; q < maxQty; q++) {
        eligible.push({
          id: maxQty > 1 ? `${id}#${q + 1}` : id,
          sourceId: id,
          sku: sku || null,
          skuKey,
          brand,
          title,
          store: String(raw.store || raw.source || 'sklep'),
          size: sizeNormalized,
          sizeCode,
          condition,
          buyCostPln,
          netProfitPln,
          plannedProfitPln: r2(plannedProfitPln),
          roiPct,
          estSellDays,
          liquidityScore,
          antiFakeRiskScore,
          holdRecommendation,
          isLongHold,
          annualizedRoiPct: r1(roiPct * (365 / Math.max(7, estSellDays + 3))),
          utilityScore,
          utilityPerPln: utilityScore / buyCostPln,
        });
      }
    }

    return { eligible, rejected };
  }

  /**
   * Oblicza zachłanną bazę odniesienia (sortowanie malejące po ROI % przy tych samych ograniczeniach),
   * aby pokazać realną przewagę optymalizatora plecakowego (`knapsackLiftPln`).
   */
  function runGreedyBaseline(items, limits) {
    const sorted = [...items].sort((a, b) => (b.roiPct - a.roiPct) || (b.netProfitPln - a.netProfitPln));
    const chosen = [];
    let spend = 0;
    let longHoldSpend = 0;
    let brickSpend = 0;
    const brandSpend = new Map();
    const skuSpend = new Map();
    const skuCount = new Map();

    for (const it of sorted) {
      if (chosen.length >= limits.maxItems) break;
      if (spend + it.buyCostPln > limits.deployableBudgetPln + 1e-6) continue;
      if ((brandSpend.get(it.brand) || 0) + it.buyCostPln > limits.maxBrandSpendPln + 1e-6) continue;
      if ((skuSpend.get(it.skuKey) || 0) + it.buyCostPln > limits.maxSkuSpendPln + 1e-6) continue;
      if ((skuCount.get(it.skuKey) || 0) + 1 > limits.maxUnitsPerSku) continue;
      if (it.isLongHold && longHoldSpend + it.buyCostPln > limits.maxLongHoldSpendPln + 1e-6) continue;
      if (it.sizeCode === 'BRICK' && brickSpend + it.buyCostPln > limits.maxBrickSpendPln + 1e-6) continue;

      chosen.push(it);
      spend += it.buyCostPln;
      if (it.isLongHold) longHoldSpend += it.buyCostPln;
      if (it.sizeCode === 'BRICK') brickSpend += it.buyCostPln;
      brandSpend.set(it.brand, (brandSpend.get(it.brand) || 0) + it.buyCostPln);
      skuSpend.set(it.skuKey, (skuSpend.get(it.skuKey) || 0) + it.buyCostPln);
      skuCount.set(it.skuKey, (skuCount.get(it.skuKey) || 0) + 1);
    }

    const totalProfit = r2(chosen.reduce((s, x) => s + x.plannedProfitPln, 0));
    const totalCost = r2(spend);
    return {
      selectedIds: chosen.map((x) => x.id),
      selectedCount: chosen.length,
      totalCostPln: totalCost,
      totalExpectedNetProfitPln: totalProfit,
      portfolioRoiPct: totalCost > 0 ? r1((totalProfit / totalCost) * 100) : 0,
    };
  }

  /**
   * Dokładny solver Branch-and-Bound dla wielowymiarowego problemu plecakowego 0-1
   * z limitem budżetu, dywersyfikacją marek/SKU, limitem Long Hold i BRICK.
   */
  function solveKnapsackBranchAndBound(items, limits) {
    // Ogranicz zbiór wejściowy do top 32 najlepszych Pareto-kandydatów ze stratyfikacją per marka
    // (zapobiega zagłodzeniu pozostałych marek, gdy jedna marka zdominuje top gęstości a ma limit 50%!)
    let pool = items;
    if (items.length > 32) {
      const byBrand = new Map();
      for (const it of items) {
        const arr = byBrand.get(it.brand) || [];
        arr.push(it);
        byBrand.set(it.brand, arr);
      }
      for (const arr of byBrand.values()) {
        arr.sort((a, b) => (b.utilityPerPln - a.utilityPerPln) || (b.plannedProfitPln - a.plannedProfitPln));
      }
      const brandsOrdered = [...byBrand.keys()].sort(
        (a, b) => (byBrand.get(b)[0].utilityPerPln - byBrand.get(a)[0].utilityPerPln)
      );
      const seen = new Set();
      pool = [];
      // Runda round-robin po markach, zachowując realny limit budżetu per marka
      let added = true;
      let depth = 0;
      while (pool.length < 32 && added) {
        added = false;
        for (const b of brandsOrdered) {
          const arr = byBrand.get(b);
          if (depth < arr.length && pool.length < 32) {
            const cand = arr[depth];
            if (!seen.has(cand.id)) {
              seen.add(cand.id);
              pool.push(cand);
              added = true;
            }
          }
        }
        depth++;
      }
      // Uzupełnij top zyskiem absolutnym jeśli zostało miejsce
      if (pool.length < 32) {
        const byProfit = [...items].sort((a, b) => b.plannedProfitPln - a.plannedProfitPln);
        for (const it of byProfit) {
          if (!seen.has(it.id) && pool.length < 32) {
            seen.add(it.id);
            pool.push(it);
          }
        }
      }
    }

    // Sortuj malejąco po gęstości użyteczności (utility / cost) — kluczowe dla ostrego górnego oszacowania B&B
    const sorted = [...pool].sort((a, b) => (b.utilityPerPln - a.utilityPerPln) || (b.plannedProfitPln - a.plannedProfitPln));
    const n = sorted.length;

    const brandSpend = new Map();
    const skuSpend = new Map();
    const skuCount = new Map();
    const current = [];

    let bestScore = -1;
    let bestProfit = -1;
    let bestSelection = [];
    let nodesVisited = 0;
    const MAX_NODES = 65000;

    // Provably admissible górne oszacowanie B&B:
    //   UB = currentScore
    //      + Dantzig fractional knapsack bound po samych dodatnich it.utilityScore
    //      + niezależne górne ograniczenie liczby nowych marek (k najtańszych nowych marek mieszczących się w remBudget) * brandDiversityBonus
    function upperBound(startIdx, remBudget, currentScore) {
      let bound = currentScore;
      let rem = remBudget;
      const minCostByUnseenBrand = new Map();

      for (let i = startIdx; i < n; i++) {
        const it = sorted[i];
        if (it.utilityScore > 0 && rem > 1e-6) {
          if (it.buyCostPln <= rem) {
            bound += it.utilityScore;
            rem -= it.buyCostPln;
          } else {
            bound += it.utilityPerPln * rem;
            rem = 0;
          }
        }
        if ((brandSpend.get(it.brand) || 0) === 0 && (it.utilityScore > 0 || it.plannedProfitPln > 0)) {
          const prevMin = minCostByUnseenBrand.get(it.brand);
          if (prevMin === undefined || it.buyCostPln < prevMin) {
            minCostByUnseenBrand.set(it.brand, it.buyCostPln);
          }
        }
      }

      if (limits.brandDiversityBonus > 0 && minCostByUnseenBrand.size > 0) {
        const brandCosts = [...minCostByUnseenBrand.values()].sort((a, b) => a - b);
        const maxSlots = Math.max(0, limits.maxItems - current.length);
        let brandRem = remBudget;
        let maxNewBrands = 0;
        for (const c of brandCosts) {
          if (maxNewBrands >= maxSlots) break;
          if (c <= brandRem + 1e-6) {
            brandRem -= c;
            maxNewBrands++;
          } else {
            break;
          }
        }
        bound += maxNewBrands * limits.brandDiversityBonus;
      }

      return bound;
    }

    function dfs(idx, remBudget, curScore, curProfit, curLongHold, curBrick) {
      nodesVisited++;
      if (curScore > bestScore + 1e-6 || (Math.abs(curScore - bestScore) <= 1e-6 && curProfit > bestProfit)) {
        bestScore = curScore;
        bestProfit = curProfit;
        bestSelection = current.slice();
      }
      if (idx >= n || current.length >= limits.maxItems || nodesVisited >= MAX_NODES) return;

      // Przycinanie (zachowuje gałęzie równe bestScore z potencjalnie wyższym zyskiem tie-break!)
      const ub = upperBound(idx, remBudget, curScore);
      if (ub < bestScore - 1e-6) return;

      const it = sorted[idx];

      // Gałąź 1: Weź ofertę `it` (jeśli spełnia wszystkie ograniczenia i ma nieujemną użyteczność / zysk)
      const bUsed = brandSpend.get(it.brand) || 0;
      const sUsed = skuSpend.get(it.skuKey) || 0;
      const sCnt = skuCount.get(it.skuKey) || 0;
      const nextLong = curLongHold + (it.isLongHold ? it.buyCostPln : 0);
      const nextBrick = curBrick + (it.sizeCode === 'BRICK' ? it.buyCostPln : 0);

      if (
        (it.utilityScore > 0 || it.plannedProfitPln > 0) &&
        it.buyCostPln <= remBudget + 1e-6 &&
        bUsed + it.buyCostPln <= limits.maxBrandSpendPln + 1e-6 &&
        sUsed + it.buyCostPln <= limits.maxSkuSpendPln + 1e-6 &&
        sCnt + 1 <= limits.maxUnitsPerSku &&
        (!it.isLongHold || nextLong <= limits.maxLongHoldSpendPln + 1e-6) &&
        (it.sizeCode !== 'BRICK' || nextBrick <= limits.maxBrickSpendPln + 1e-6)
      ) {
        // Delikatny bonus za wprowadzenie nowej marki do koszyka (premiuje dywersyfikację)
        const divBonus = bUsed === 0 ? limits.brandDiversityBonus : 0;
        brandSpend.set(it.brand, bUsed + it.buyCostPln);
        skuSpend.set(it.skuKey, sUsed + it.buyCostPln);
        skuCount.set(it.skuKey, sCnt + 1);
        current.push(it);

        dfs(idx + 1, remBudget - it.buyCostPln, curScore + it.utilityScore + divBonus, curProfit + it.plannedProfitPln, nextLong, nextBrick);

        current.pop();
        brandSpend.set(it.brand, bUsed);
        skuSpend.set(it.skuKey, sUsed);
        skuCount.set(it.skuKey, sCnt);
      }

      // Gałąź 2: Pomiń ofertę `it`
      dfs(idx + 1, remBudget, curScore, curProfit, curLongHold, curBrick);
    }

    dfs(0, limits.deployableBudgetPln, 0, 0, 0, 0);

    return {
      selected: bestSelection,
      objectiveScore: r2(bestScore),
      nodesVisited,
      exhaustive: pool.length === items.length && nodesVisited < MAX_NODES,
    };
  }

  /**
   * Główna funkcja optymalizacji koszyka zakupowego pod zadany budżet (np. 2000 / 5000 / 10000 zł).
   */
  function optimizeBasket(rawOffers, rawOpts = {}) {
    const opts = rawOpts && typeof rawOpts === 'object' ? rawOpts : {};
    const profile = STRATEGY_PROFILES[opts.strategy] || STRATEGY_PROFILES.balanced;
    const budgetPln = Math.max(0, r2(num(opts.budgetPln ?? opts.budget, 5000)));
    const reserveCashPct = clamp(num(opts.reserveCashPct, 0), 0, 50);
    const reserveCashPln = r2(budgetPln * (reserveCashPct / 100));
    const deployableBudgetPln = r2(Math.max(0, budgetPln - reserveCashPln));

    const { eligible, rejected } = prepareCandidateOffers(rawOffers, opts);
    const warningsPl = [];

    const affordable = eligible.filter((it) => it.buyCostPln <= deployableBudgetPln + 1e-6);

    // Wykryj realną liczbę dostępnych (mieszczących się w budżecie!) marek i SKU
    const uniqueBrands = new Set(affordable.map((x) => x.brand));
    const uniqueSkus = new Set(affordable.map((x) => x.skuKey));

    let maxSharePerBrandPct = clamp(num(opts.maxSharePerBrandPct ?? opts.maxBrandSharePct, profile.maxSharePerBrandPct), 10, 100);
    let maxSharePerSkuPct = clamp(num(opts.maxSharePerSkuPct, profile.maxSharePerSkuPct), 10, 100);
    const maxUnitsPerSku = Math.max(1, Math.floor(num(opts.maxUnitsPerSku, profile.maxUnitsPerSku)));
    const maxLongHoldSharePct = clamp(num(opts.maxLongHoldSharePct, profile.maxLongHoldSharePct), 0, 100);
    const maxBrickSharePct = clamp(num(opts.maxBrickSharePct, profile.maxBrickSharePct), 0, 100);
    const maxItems = Math.max(1, Math.floor(num(opts.maxItems, 25)));

    if (uniqueBrands.size === 1 && maxSharePerBrandPct < 100 && opts.strictSingleBrandCap !== true) {
      warningsPl.push(`Wszystkie kwalifikujące się okazje w budżecie pochodzą z jednej marki (${[...uniqueBrands][0]}) — automatycznie poluzowano limit marki do 100%.`);
      maxSharePerBrandPct = 100;
    }
    if (uniqueSkus.size === 1 && maxSharePerSkuPct < 100 && opts.strictSingleSkuCap !== true) {
      maxSharePerSkuPct = 100;
    }

    const limits = {
      deployableBudgetPln,
      maxBrandSpendPln: r2(deployableBudgetPln * (maxSharePerBrandPct / 100)),
      maxSkuSpendPln: r2(deployableBudgetPln * (maxSharePerSkuPct / 100)),
      maxUnitsPerSku,
      maxLongHoldSpendPln: r2(deployableBudgetPln * (maxLongHoldSharePct / 100)),
      maxBrickSpendPln: r2(deployableBudgetPln * (maxBrickSharePct / 100)),
      maxItems,
      brandDiversityBonus: clamp(deployableBudgetPln * 0.004, 8, 50),
    };

    const greedyBaseline = runGreedyBaseline(affordable, limits);
    const solved = solveKnapsackBranchAndBound(affordable, limits);

    // Posortuj wybrany koszyk czytelnie: najwyższy zysk netto i płynność na górze
    const selected = [...solved.selected].sort((a, b) => (b.plannedProfitPln - a.plannedProfitPln) || (b.liquidityScore - a.liquidityScore));
    const selectedIdSet = new Set(selected.map((x) => x.id));
    const unselectedEligible = eligible.filter((x) => !selectedIdSet.has(x.id));

    // Metryki portfela i dywersyfikacji
    const totalCostPln = r2(selected.reduce((s, x) => s + x.buyCostPln, 0));
    const totalImmediateNetProfitPln = r2(selected.reduce((s, x) => s + x.netProfitPln, 0));
    const totalExpectedNetProfitPln = r2(selected.reduce((s, x) => s + x.plannedProfitPln, 0));
    const remainingCashPln = r2(Math.max(0, budgetPln - totalCostPln));
    const capitalUtilizationPct = deployableBudgetPln > 0 ? r1((totalCostPln / deployableBudgetPln) * 100) : 0;
    const portfolioRoiPct = totalCostPln > 0 ? r1((totalExpectedNetProfitPln / totalCostPln) * 100) : 0;

    // Ważony kosztem czas sprzedaży i roczne ROI portfela
    const weightedAvgSellDays = totalCostPln > 0
      ? r1(selected.reduce((s, x) => s + x.estSellDays * x.buyCostPln, 0) / totalCostPln)
      : 0;
    const weightedAvgLiquidityScore = totalCostPln > 0
      ? Math.round(selected.reduce((s, x) => s + x.liquidityScore * x.buyCostPln, 0) / totalCostPln)
      : 0;
    const effectiveCycleDays = Math.max(7, weightedAvgSellDays + 3);
    const annualizedPortfolioRoiPct = totalCostPln > 0
      ? r1(portfolioRoiPct * (365 / effectiveCycleDays))
      : 0;

    // Rozkład marek & indeks koncentracji HHI (0–10 000, liczony z niezaokrąglonych udziałów)
    const brandMap = new Map();
    for (const it of selected) {
      const cur = brandMap.get(it.brand) || { brand: it.brand, count: 0, spendPln: 0, profitPln: 0 };
      cur.count += 1;
      cur.spendPln = r2(cur.spendPln + it.buyCostPln);
      cur.profitPln = r2(cur.profitPln + it.plannedProfitPln);
      brandMap.set(it.brand, cur);
    }
    const brandBreakdown = [...brandMap.values()]
      .map((b) => ({
        ...b,
        sharePct: totalCostPln > 0 ? r1((b.spendPln / totalCostPln) * 100) : 0,
      }))
      .sort((a, b) => b.spendPln - a.spendPln);

    const hhiBrandIndex = totalCostPln > 0
      ? Math.round(
          brandBreakdown.reduce((s, b) => {
            const rawShare = (b.spendPln / totalCostPln) * 100;
            return s + (rawShare * rawShare);
          }, 0)
        )
      : 0;
    const maxBrandSharePct = brandBreakdown.length ? brandBreakdown[0].sharePct : 0;
    const diversificationGrade = brandBreakdown.length === 0
      ? 'NONE'
      : (brandBreakdown.length === 1
        ? 'CONCENTRATED'
        : (hhiBrandIndex <= 2800 ? 'EXCELLENT' : (hhiBrandIndex <= 4500 ? 'GOOD' : 'MODERATE')));

    // Rozkład rozmiarów (HOT / MID / BRICK) i strategii (QUICK_FLIP / SHORT_HOLD / LONG_HOLD)
    const hotSizeCount = selected.filter((x) => x.sizeCode === 'HOT').length;
    const midSizeCount = selected.filter((x) => x.sizeCode === 'MID').length;
    const brickSizeCount = selected.filter((x) => x.sizeCode === 'BRICK').length;
    const hotSpendPln = r2(selected.filter((x) => x.sizeCode === 'HOT').reduce((s, x) => s + x.buyCostPln, 0));
    const hotSizeSharePct = totalCostPln > 0 ? r1((hotSpendPln / totalCostPln) * 100) : 0;

    const strategyBreakdown = {
      QUICK_FLIP: { count: 0, spendPln: 0, sharePct: 0 },
      SHORT_HOLD: { count: 0, spendPln: 0, sharePct: 0 },
      LONG_HOLD: { count: 0, spendPln: 0, sharePct: 0 },
    };
    for (const it of selected) {
      const bucket = strategyBreakdown[it.holdRecommendation] || strategyBreakdown.QUICK_FLIP;
      bucket.count += 1;
      bucket.spendPln = r2(bucket.spendPln + it.buyCostPln);
    }
    for (const k of Object.keys(strategyBreakdown)) {
      strategyBreakdown[k].sharePct = totalCostPln > 0 ? r1((strategyBreakdown[k].spendPln / totalCostPln) * 100) : 0;
    }

    const extraProfitVsGreedyPln = r2(totalExpectedNetProfitPln - greedyBaseline.totalExpectedNetProfitPln);
    if (selected.length === 0 && budgetPln > 0) {
      warningsPl.push(`Żadna bezpieczna okazja nie mieści się w dostępnym budżecie ${deployableBudgetPln} zł i limitach dywersyfikacji.`);
    }

    const summaryPl = selected.length > 0
      ? `Budżet ${budgetPln} zł (${profile.id}): wybrano ${selected.length} par za ${totalCostPln} zł (${capitalUtilizationPct}% wykorzystania) → Szac. zysk netto +${totalExpectedNetProfitPln} zł (ROI ${portfolioRoiPct}%, Annualized ${annualizedPortfolioRoiPct}%) • HOT ${hotSizeSharePct}% • Marki: ${brandBreakdown.length} (HHI ${hhiBrandIndex})`
      : `Budżet ${budgetPln} zł: brak par spełniających kryteria zysku i bezpieczeństwa.`;

    return {
      strategy: profile.id,
      strategyLabelPl: profile.labelPl,
      summaryPl,
      warningsPl,
      constraints: {
        budgetPln,
        reserveCashPct,
        reserveCashPln,
        deployableBudgetPln,
        maxSharePerBrandPct,
        maxSharePerSkuPct,
        maxUnitsPerSku,
        maxLongHoldSharePct,
        maxBrickSharePct,
      },
      metrics: {
        selectedCount: selected.length,
        eligibleCount: eligible.length,
        rejectedCount: rejected.length,
        totalCostPln,
        remainingCashPln,
        capitalUtilizationPct,
        totalImmediateNetProfitPln,
        totalExpectedNetProfitPln,
        portfolioRoiPct,
        weightedAvgSellDays,
        weightedAvgLiquidityScore,
        annualizedPortfolioRoiPct,
        hotSizeCount,
        midSizeCount,
        brickSizeCount,
        hotSizeSharePct,
      },
      diversification: {
        uniqueBrandsCount: brandBreakdown.length,
        maxBrandSharePct,
        hhiBrandIndex,
        grade: diversificationGrade,
        brandBreakdown,
        strategyBreakdown,
      },
      optimization: {
        algorithm: 'exact_branch_and_bound_knapsack',
        nodesVisited: solved.nodesVisited,
        exhaustive: solved.exhaustive,
        objectiveScore: solved.objectiveScore,
        greedyBaseline,
        extraProfitVsGreedyPln,
      },
      selected,
      unselectedEligible,
      rejected,
    };
  }

  /**
   * Symulator wielu progów budżetowych (domyślnie: 2 000 / 5 000 / 10 000 zł) na jednej liście okazji.
   */
  function simulateBudgetTiers(rawOffers, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const budgets = Array.isArray(safeOpts.budgets) && safeOpts.budgets.length
      ? safeOpts.budgets
      : DEFAULT_BUDGET_TIERS;

    const tiers = budgets.map((b) => {
      const budgetPln = Math.max(0, r2(num(b, 0)));
      const res = optimizeBasket(rawOffers, { ...safeOpts, budgetPln });
      return {
        budgetPln,
        selectedCount: res.metrics.selectedCount,
        totalCostPln: res.metrics.totalCostPln,
        remainingCashPln: res.metrics.remainingCashPln,
        capitalUtilizationPct: res.metrics.capitalUtilizationPct,
        totalExpectedNetProfitPln: res.metrics.totalExpectedNetProfitPln,
        portfolioRoiPct: res.metrics.portfolioRoiPct,
        annualizedPortfolioRoiPct: res.metrics.annualizedPortfolioRoiPct,
        weightedAvgSellDays: res.metrics.weightedAvgSellDays,
        hotSizeSharePct: res.metrics.hotSizeSharePct,
        uniqueBrandsCount: res.diversification.uniqueBrandsCount,
        hhiBrandIndex: res.diversification.hhiBrandIndex,
        extraProfitVsGreedyPln: res.optimization.extraProfitVsGreedyPln,
        result: res,
      };
    });

    return {
      strategy: (STRATEGY_PROFILES[safeOpts.strategy] || STRATEGY_PROFILES.balanced).id,
      budgets: tiers.map((t) => t.budgetPln),
      tiers,
    };
  }

  return {
    DEFAULT_BUDGET_TIERS,
    STRATEGY_PROFILES,
    prepareCandidateOffers,
    optimizeBasket,
    simulateBudgetTiers,
  };
});

// Tryb CLI:
// node scripts/capital_allocator.js --budget 5000 --file deals.json [--strategy balanced|fast_cashflow|growth_hold]
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const fs = require('node:fs');
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const filePath = get('--file', '');
  if (!filePath) {
    console.log('Użycie: node scripts/capital_allocator.js --file <okazje.json> [--budget 5000 | --simulate 2000,5000,10000] [--strategy fast_cashflow|balanced|growth_hold]');
    process.exit(0);
  }
  const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
  const offers = Array.isArray(raw) ? raw : (raw.offers || raw.deals || []);
  const sim = get('--simulate', '');
  if (sim) {
    const budgets = sim.split(',').map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n > 0);
    console.log(JSON.stringify(api.simulateBudgetTiers(offers, { budgets, strategy: get('--strategy', 'balanced') }), null, 2));
  } else {
    const budgetPln = Number(get('--budget', 5000)) || 5000;
    console.log(JSON.stringify(api.optimizeBasket(offers, { budgetPln, strategy: get('--strategy', 'balanced') }), null, 2));
  }
}

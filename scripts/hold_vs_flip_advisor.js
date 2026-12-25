#!/usr/bin/env node
/**
 * Perelki Wave 7 — Deadstock Hold-vs-Flip Forecaster & Market Liquidity Analyzer
 * (`scripts/hold_vs_flip_advisor.js`).
 *
 * Na podstawie:
 *   - kodu SKU i bazy Top 50 (`data/resell_benchmarks.json`),
 *   - marki i sylwetki (AJ1 High/Low/Mid, AJ3, AJ4, Dunk Low / SB Dunk, NB 2002R / 9060 / 1906R,
 *     Asics Gel-Kayano 14 / Gel-NYC, Salomon XT-6 / XT-4 / ACS Pro, adidas Samba / Gazelle / Yeezy Slide),
 *   - rozmiaru EU/US/UK (`brand_size_matrix.js` -> HOT / MID / BRICK / YOUTH_GS),
 *   - aktualnego zysku netto PLN i kosztu zakupu,
 *   - bieżącego kwartału Q1–Q4 (sezonowość popytu) oraz kosztu zamrożenia kapitału (%/rok),
 *
 * wylicza pełną analizę płynności rynku oraz jednoznaczną rekomendację:
 *   **QUICK FLIP TERAZ** vs **SHORT HOLD (1–3 mies.)** vs **LONG HOLD (6+ mies.)**
 * wraz z prognozą oczekiwanego ROI rocznego (**Annualized ROI %**) i zysku ekonomicznego
 * po odjęciu kosztu kapitału oraz ryzyka restocku.
 *
 * Zero zewnętrznych zależności npm (CommonJS + UMD `globalThis.PerelkiHoldVsFlip` + CLI).
 */
'use strict';

(function (root, factory) {
  let platformFees = null;
  let brandSizeMatrix = null;
  if (typeof require === 'function') {
    try { platformFees = require('./platform_fees.js'); } catch { platformFees = null; }
    try { brandSizeMatrix = require('./brand_size_matrix.js'); } catch { brandSizeMatrix = null; }
  } else if (root) {
    platformFees = root.PerelkiPlatformFees || null;
    brandSizeMatrix = root.PerelkiBrandSizeMatrix || null;
  }
  const api = factory(platformFees, brandSizeMatrix);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiHoldVsFlip = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (platformFees, brandSizeMatrix) {
  // ==========================================================================
  // 1. PROFILE APRECJACJI, SEZONOWOŚCI (Q1–Q4) I RYZYKA RESTOCKU PER SYLWETKA
  // ==========================================================================

  const RESTOCK_RISK_DRAG = {
    very_low: { shortPct: 0.005, longPct: 0.015, labelPl: 'Bardzo niskie (brak restocków / model wycofany)' },
    low: { shortPct: 0.015, longPct: 0.04, labelPl: 'Niskie (limitowany retro / kolaboracja)' },
    medium: { shortPct: 0.035, longPct: 0.09, labelPl: 'Średnie (możliwe okazjonalne restocki)' },
    high: { shortPct: 0.07, longPct: 0.16, labelPl: 'Wysokie (częste restocki GR — ryzyko spadku ceny)' },
    extreme: { shortPct: 0.11, longPct: 0.24, labelPl: 'Ekstremalne (comiesięczne restocki — trzymanie niszczy marżę!)' },
  };

  const SILHOUETTE_PROFILES = {
    aj4_retro: {
      id: 'aj4_retro',
      labelPl: 'Air Jordan 4 Retro',
      brand: 'Jordan',
      annualAppreciationPct: 24,
      restockRisk: 'low',
      baseLiquidityScore: 94,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.94, Q2: 1.00, Q3: 1.06, Q4: 1.14 },
      peakQuarter: 'Q4',
      notesPl: 'Kultowa sylwetka kolekcjonerska — DS pary w rozmiarach HOT historycznie zyskują najmocniej na horyzoncie 6–12 mies. i w Q4.',
    },
    aj1_high_og: {
      id: 'aj1_high_og',
      labelPl: 'Air Jordan 1 Retro High OG',
      brand: 'Jordan',
      annualAppreciationPct: 20,
      restockRisk: 'low',
      baseLiquidityScore: 88,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.93, Q2: 0.99, Q3: 1.05, Q4: 1.13 },
      peakQuarter: 'Q4',
      notesPl: 'Klasyczne wydania High OG (zwłaszcza L&F / OG colorways) dobrze znoszą długi hold w stanie DS OG All.',
    },
    aj1_low_og: {
      id: 'aj1_low_og',
      labelPl: 'Air Jordan 1 Retro Low OG',
      brand: 'Jordan',
      annualAppreciationPct: 15,
      restockRisk: 'low',
      baseLiquidityScore: 90,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.94, Q2: 1.10, Q3: 1.08, Q4: 0.98 },
      peakQuarter: 'Q2',
      notesPl: 'Silny sezon wiosna/lato (Q2–Q3); kupione w dołku Q1/Q4 świetnie pracują na Short Hold 1–3 mies.',
    },
    aj3_retro: {
      id: 'aj3_retro',
      labelPl: 'Air Jordan 3 Retro',
      brand: 'Jordan',
      annualAppreciationPct: 19,
      restockRisk: 'low',
      baseLiquidityScore: 87,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.95, Q2: 1.00, Q3: 1.05, Q4: 1.12 },
      peakQuarter: 'Q4',
      notesPl: 'Limitowane edycje OG/Reimagined utrzymują niską podaż DS i stabilnie rosną w skali 6–12 mies.',
    },
    aj1_mid: {
      id: 'aj1_mid',
      labelPl: 'Air Jordan 1 Mid',
      brand: 'Jordan',
      annualAppreciationPct: 3,
      restockRisk: 'high',
      baseLiquidityScore: 76,
      baseSellDaysHot: 6,
      seasonality: { Q1: 0.97, Q2: 1.02, Q3: 1.03, Q4: 1.04 },
      peakQuarter: 'Q4',
      notesPl: 'Regularne restocki Nike — trzymanie blokuje gotówkę bez premii cenowej. Preferuj szybki obrót.',
    },
    dunk_low_gr: {
      id: 'dunk_low_gr',
      labelPl: 'Nike Dunk Low Retro (GR)',
      brand: 'Nike',
      annualAppreciationPct: -2,
      restockRisk: 'extreme',
      baseLiquidityScore: 95,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.97, Q2: 1.04, Q3: 1.03, Q4: 1.00 },
      peakQuarter: 'Q2',
      notesPl: 'UWAGA: masowe, częste restocki Nike (Panda/Grey Fog) — ceny GR nie rosną przy trzymaniu! ZAWSZE Quick Flip.',
    },
    sb_dunk: {
      id: 'sb_dunk',
      labelPl: 'Nike SB Dunk Low Pro',
      brand: 'Nike',
      annualAppreciationPct: 13,
      restockRisk: 'medium',
      baseLiquidityScore: 91,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.95, Q2: 1.08, Q3: 1.06, Q4: 1.01 },
      peakQuarter: 'Q2',
      notesPl: 'Wysoka płynność i mocny sezon Q2/Q3; warianty inline (Gum) obracaj szybko, limitowane kolaboracje można trzymać.',
    },
    nb_2002r_pp: {
      id: 'nb_2002r_pp',
      labelPl: 'New Balance 2002R Protection Pack',
      brand: 'New Balance',
      annualAppreciationPct: 19,
      restockRisk: 'low',
      baseLiquidityScore: 89,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.95, Q2: 1.01, Q3: 1.06, Q4: 1.11 },
      peakQuarter: 'Q4',
      notesPl: 'Kultowa seria Protection Pack (Rain Cloud) — wysoka retencja wartości DS, dobra pod Short/Long Hold w rozmiarach HOT.',
    },
    nb_2002r_gr: {
      id: 'nb_2002r_gr',
      labelPl: 'New Balance 2002R (GR)',
      brand: 'New Balance',
      annualAppreciationPct: 5,
      restockRisk: 'medium',
      baseLiquidityScore: 82,
      baseSellDaysHot: 6,
      seasonality: { Q1: 0.95, Q2: 1.05, Q3: 1.06, Q4: 1.01 },
      peakQuarter: 'Q3',
      notesPl: 'Stabilny popyt lifestyle, ale częstsza dostępność GR premiuje szybki flip zamiast długiego mrożenia kapitału.',
    },
    nb_9060: {
      id: 'nb_9060',
      labelPl: 'New Balance 9060',
      brand: 'New Balance',
      annualAppreciationPct: 9,
      restockRisk: 'medium',
      baseLiquidityScore: 93,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.93, Q2: 1.05, Q3: 1.07, Q4: 1.09 },
      peakQuarter: 'Q4',
      notesPl: 'Bestsellerowa płynność (4 dni obrotu w HOT). W Q1 można rozważyć krótki hold pod Q2; w sezonie Q2–Q4 najlepiej rotować gotówką.',
    },
    nb_1906r: {
      id: 'nb_1906r',
      labelPl: 'New Balance 1906R / 530 / 550',
      brand: 'New Balance',
      annualAppreciationPct: 6,
      restockRisk: 'high',
      baseLiquidityScore: 85,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.94, Q2: 1.07, Q3: 1.06, Q4: 0.98 },
      peakQuarter: 'Q2',
      notesPl: 'Bardzo szybka rotacja na Vinted/OLX, ale wysokie ryzyko restocków w sklepach EU — optymalny jest Quick Flip.',
    },
    asics_kayano_14: {
      id: 'asics_kayano_14',
      labelPl: 'Asics Gel-Kayano 14',
      brand: 'Asics',
      annualAppreciationPct: 18,
      restockRisk: 'low',
      baseLiquidityScore: 92,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.92, Q2: 1.11, Q3: 1.09, Q4: 0.99 },
      peakQuarter: 'Q2',
      notesPl: 'Topowy model mesh-runner z krótkimi partiami kolorystyk (Cream/Metallic Plum). Silny skok Q1 → Q2/Q3 (Short Hold) i solidny Long Hold.',
    },
    asics_runner_gr: {
      id: 'asics_runner_gr',
      labelPl: 'Asics Gel-NYC / Gel-1130 / GT-2160',
      brand: 'Asics',
      annualAppreciationPct: 8,
      restockRisk: 'medium',
      baseLiquidityScore: 86,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.93, Q2: 1.08, Q3: 1.07, Q4: 0.99 },
      peakQuarter: 'Q2',
      notesPl: 'Mocny sezon wiosna–lato; przy zakupie zimą (Q1) warto rozważyć Short Hold, w Q2–Q4 lepiej szybko obracać.',
    },
    salomon_xt6: {
      id: 'salomon_xt6',
      labelPl: 'Salomon XT-6 / XT-4 / ACS Pro',
      brand: 'Salomon',
      annualAppreciationPct: 13,
      restockRisk: 'medium',
      baseLiquidityScore: 89,
      baseSellDaysHot: 5,
      seasonality: { Q1: 0.97, Q2: 0.93, Q3: 1.09, Q4: 1.13 },
      peakQuarter: 'Q4',
      notesPl: 'Wyraźna sezonowość gorpcore: najtańsze zakupy w Q2 (lato), szczyt popytu i cen w Q3–Q4 (jesień/zima). Idealne pod Short Hold z Q2 → Q3/Q4.',
    },
    adidas_terrace: {
      id: 'adidas_terrace',
      labelPl: 'adidas Samba / Gazelle / Spezial / Campus',
      brand: 'adidas',
      annualAppreciationPct: 3,
      restockRisk: 'high',
      baseLiquidityScore: 93,
      baseSellDaysHot: 3,
      seasonality: { Q1: 0.94, Q2: 1.08, Q3: 1.06, Q4: 0.98 },
      peakQuarter: 'Q2',
      notesPl: 'Ekspresowa rotacja (3–4 dni), ale stałe restocki adidas. Zdecydowanie Quick Flip zamiast mrożenia kapitału.',
    },
    yeezy_slide: {
      id: 'yeezy_slide',
      labelPl: 'adidas Yeezy Slide',
      brand: 'adidas',
      annualAppreciationPct: 17,
      restockRisk: 'very_low',
      baseLiquidityScore: 91,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.91, Q2: 1.15, Q3: 1.12, Q4: 0.94 },
      peakQuarter: 'Q2',
      notesPl: 'Zakończona produkcja (brak oficjalnych restocków) i potężny szczyt Q2/Q3 — zakup zimą/jesienią idealny pod Short Hold do wiosny.',
    },
    nike_classic_gr: {
      id: 'nike_classic_gr',
      labelPl: 'Nike Air Force 1 / Air Max / Vomero / P-6000',
      brand: 'Nike',
      annualAppreciationPct: 4,
      restockRisk: 'high',
      baseLiquidityScore: 87,
      baseSellDaysHot: 4,
      seasonality: { Q1: 0.96, Q2: 1.04, Q3: 1.03, Q4: 1.02 },
      peakQuarter: 'Q2',
      notesPl: 'Modele całoroczne w ciągłej dystrybucji — przewagą jest szybki obrót gotówki (Quick Flip), nie długie trzymanie.',
    },
    generic_sneaker: {
      id: 'generic_sneaker',
      labelPl: 'Sneakersy (profil uniwersalny)',
      brand: '',
      annualAppreciationPct: 5,
      restockRisk: 'medium',
      baseLiquidityScore: 72,
      baseSellDaysHot: 7,
      seasonality: { Q1: 0.96, Q2: 1.02, Q3: 1.03, Q4: 1.05 },
      peakQuarter: 'Q4',
      notesPl: 'Profil bazowy — bez przewagi kolekcjonerskiej priorytetem jest szybka rotacja kapitału.',
    },
  };

  const QUARTER_ORDER = ['Q1', 'Q2', 'Q3', 'Q4'];

  const SIZE_HOLD_MODIFIERS = {
    HOT: { appreciationMult: 1.10, exitDaysMult: 1.0, liquidityBonus: 12, maxLiquidityScore: 100, holdAllowed: true },
    MID: { appreciationMult: 0.90, exitDaysMult: 2.2, liquidityBonus: -10, maxLiquidityScore: 84, holdAllowed: true },
    BRICK: { appreciationMult: 0.50, exitDaysMult: 5.5, liquidityBonus: -38, maxLiquidityScore: 48, holdAllowed: false },
    YOUTH_GS: { appreciationMult: 0.45, exitDaysMult: 4.0, liquidityBonus: -34, maxLiquidityScore: 52, holdAllowed: false },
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

  function normalizeQuarter(qRaw) {
    if (typeof qRaw === 'number' && qRaw >= 1 && qRaw <= 4) {
      return `Q${Math.round(qRaw)}`;
    }
    const s = String(qRaw || '').trim().toUpperCase();
    if (/^Q[1-4]$/.test(s)) return s;
    if (/^[1-4]$/.test(s)) return `Q${s}`;
    // Domyślnie na podstawie daty (lub Q1 jako bezpieczny fallback)
    const month = new Date().getUTCMonth() + 1;
    return `Q${Math.ceil(month / 3)}`;
  }

  function advanceQuarter(quarter, steps = 1) {
    const idx = QUARTER_ORDER.indexOf(normalizeQuarter(quarter));
    return QUARTER_ORDER[(idx + steps + 40) % 4];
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
   * Rozpoznaje sylwetkę resellu na podstawie SKU, tytułu, marki i dopasowania z Top 50.
   */
  function detectSilhouette({ sku = '', title = '', model = '', brand = '', silhouette = '', benchEntry = null } = {}) {
    const explicit = String(silhouette || '').trim().toLowerCase();
    if (explicit && SILHOUETTE_PROFILES[explicit]) {
      return SILHOUETTE_PROFILES[explicit];
    }

    const skuUp = String(sku || (benchEntry ? benchEntry.sku : '') || '').trim().toUpperCase();
    const blob = `${brand || (benchEntry ? benchEntry.brand : '')} ${model || (benchEntry ? benchEntry.model : '')} ${title || ''} ${benchEntry ? benchEntry.colorway : ''} ${skuUp}`.toLowerCase();

    // 1. Air Jordan 4 / 3 / 1 High / 1 Low / 1 Mid
    if (/\b(?:aj\s*4|jordan\s*4|air\s+jordan\s*4)\b/i.test(blob) || /^(?:DH6927|FV5029|FQ8138|308497|CT8527|BQ7669)-/.test(skuUp)) {
      return SILHOUETTE_PROFILES.aj4_retro;
    }
    if (/\b(?:aj\s*3|jordan\s*3|air\s+jordan\s*3)\b/i.test(blob) || /^(?:DN3707|CT8532|DM0967)-/.test(skuUp)) {
      return SILHOUETTE_PROFILES.aj3_retro;
    }
    if (/\b(?:aj\s*1|jordan\s*1|air\s+jordan\s*1)\b/i.test(blob) || /^(?:DZ5485|555088|CZ0790|DV0991|DQ8426|554724)-/.test(skuUp)) {
      if (/\bmid\b/i.test(blob) || /^(?:DV0991|DQ8426|554724)-/.test(skuUp)) return SILHOUETTE_PROFILES.aj1_mid;
      if (/\blow\b/i.test(blob) || /^CZ0790-/.test(skuUp)) return SILHOUETTE_PROFILES.aj1_low_og;
      return SILHOUETTE_PROFILES.aj1_high_og;
    }

    // 2. Nike SB Dunk vs GR Dunk Low
    if (/\bsb\s+dunk\b/i.test(blob) || /^(?:CD2563|BQ6817|FJ1674|HF3704)-/.test(skuUp)) {
      return SILHOUETTE_PROFILES.sb_dunk;
    }
    if (/\bdunk\b/i.test(blob) || /^(?:DD1391|DD1503|DV0833|HF5441)-/.test(skuUp)) {
      return SILHOUETTE_PROFILES.dunk_low_gr;
    }

    // 3. New Balance: 2002R Protection Pack vs 2002R GR vs 9060 vs 1906R/530/550
    if (/protection\s*pack/i.test(blob) || /^M2002RD[A-Z]$/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.nb_2002r_pp;
    }
    if (/\b2002r\b/i.test(blob) || /^(?:M2002|ML2002)/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.nb_2002r_gr;
    }
    if (/\b9060\b/i.test(blob) || /^U9060/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.nb_9060;
    }
    if (/\b(?:1906r?|530|550)\b/i.test(blob) || /^(?:M1906|MR530|BB550)/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.nb_1906r;
    }

    // 4. Asics: Gel-Kayano 14 vs inne runnery
    if (/kayano\s*14/i.test(blob) || /^(?:1201A019|1202A056|1203A537)-/.test(skuUp)) {
      return SILHOUETTE_PROFILES.asics_kayano_14;
    }
    if (/\basics\b|gel[\s-]*(?:nyc|1130|quantum|nimbus)|gt[\s-]*2160/i.test(blob) || /^\d{4}[A-Z]\d{3}-\d{3}$/.test(skuUp)) {
      return SILHOUETTE_PROFILES.asics_runner_gr;
    }

    // 5. Salomon: XT-6 / XT-4 / ACS Pro
    if (/\bsalomon\b|\bxt[\s-]*[46]\b|acs\s*pro/i.test(blob) || /^L\d{8}$/.test(skuUp)) {
      return SILHOUETTE_PROFILES.salomon_xt6;
    }

    // 6. adidas: Yeezy Slide vs Terrace (Samba/Gazelle/Spezial/Campus)
    if (/yeezy\s*slide/i.test(blob) || /^(?:HQ6448|GZ5554|FZ5896|ID2350)$/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.yeezy_slide;
    }
    if (/\b(?:samba|gazelle|spezial|campus|sl\s*72|adidas)\b/i.test(blob) || /^(?:B7580|HQ87|IE70|IF64|BD76|IG21)/i.test(skuUp)) {
      return SILHOUETTE_PROFILES.adidas_terrace;
    }

    // 7. Nike Classics (AF1, Air Max, Vomero, P-6000, Tech Fleece)
    if (/\b(?:air\s*force|af1|air\s*max|vomero|p-?6000|tech\s*fleece|nike)\b/i.test(blob)) {
      return SILHOUETTE_PROFILES.nike_classic_gr;
    }

    return SILHOUETTE_PROFILES.generic_sneaker;
  }

  /**
   * Analizator płynności rynkowej oferty (Market Liquidity Score 0–100 + szacowany czas sprzedaży).
   */
  function analyzeMarketLiquidity({
    silhouetteProfile,
    sizeCode = 'HOT',
    demandTier = 'A',
    quarter = 'Q1',
    condition = 'DS',
    benchEstDays = null,
  } = {}) {
    const prof = silhouetteProfile || SILHOUETTE_PROFILES.generic_sneaker;
    const szMod = SIZE_HOLD_MODIFIERS[sizeCode] || SIZE_HOLD_MODIFIERS.MID;
    const q = normalizeQuarter(quarter);
    const seasonalMult = (prof.seasonality && prof.seasonality[q]) || 1.0;

    const tierBonus = demandTier === 'S' ? 8 : (demandTier === 'A' ? 2 : (demandTier === 'B' ? -8 : -16));
    const seasonalBonus = Math.round((seasonalMult - 1.0) * 60);
    const condPenalty = condition === 'DS' ? 0 : (condition === 'NO_BOX' ? -12 : (condition === 'USED' ? -22 : -8));
    const maxCap = Math.max(20, (szMod.maxLiquidityScore || 100) + condPenalty);

    const liquidityScore = Math.round(clamp(
      prof.baseLiquidityScore + szMod.liquidityBonus + tierBonus + seasonalBonus + condPenalty,
      5,
      maxCap
    ));

    const baseDays = benchEstDays && benchEstDays > 0
      ? benchEstDays
      : Math.round(prof.baseSellDaysHot * szMod.exitDaysMult);
    // Wyższy popyt sezonowy przyspiesza sprzedaż, dołek lekko wydłuża
    const estSellDays = Math.max(2, Math.round(baseDays / clamp(seasonalMult, 0.85, 1.20)));

    let liquidityGrade = 'LOW';
    let liquidityLabelPl = 'Niska płynność (ryzyko długiego zamrożenia)';
    if (liquidityScore >= 82) {
      liquidityGrade = 'ULTRA_HIGH';
      liquidityLabelPl = 'Bardzo wysoka płynność (ekspresowy obrót)';
    } else if (liquidityScore >= 65) {
      liquidityGrade = 'HIGH';
      liquidityLabelPl = 'Wysoka płynność';
    } else if (liquidityScore >= 45) {
      liquidityGrade = 'MODERATE';
      liquidityLabelPl = 'Umiarkowana płynność';
    }

    return {
      liquidityScore,
      liquidityGrade,
      liquidityLabelPl,
      estSellDays,
      quarter: q,
      seasonalMultiplier: seasonalMult,
      isPeakSeason: q === prof.peakQuarter || seasonalMult >= 1.08,
      isOffSeasonDip: seasonalMult <= 0.95,
      restockRisk: prof.restockRisk,
      restockRiskLabelPl: RESTOCK_RISK_DRAG[prof.restockRisk].labelPl,
    };
  }

  /**
   * Szacuje zysk netto po opłatach platformy dla prognozowanej ceny sprzedaży.
   */
  function estimateNetProfitForSalePrice({
    buyCostPln,
    salePricePln,
    platform = 'vinted',
    taxMode = 'ryczalt_3',
    condition = 'DS',
    fallbackNetMarginRatio = 0.88,
  }) {
    if (platformFees && typeof platformFees.calculatePlatformNet === 'function') {
      const calc = platformFees.calculatePlatformNet(platform, {
        buyPricePln: buyCostPln,
        inboundShippingPln: 0,
        salePricePln,
        condition,
        taxMode,
      });
      if (calc && calc.eligible) {
        return {
          netProfitPln: r2(calc.net_profit_pln),
          roiPct: r1(calc.roi_pct),
          sellingCostsPln: r2(calc.total_selling_costs_pln + calc.tax_pln),
        };
      }
    }
    const netProceeds = salePricePln * fallbackNetMarginRatio;
    const netProfit = netProceeds - buyCostPln;
    const roi = buyCostPln > 0 ? (netProfit / buyCostPln) * 100 : 0;
    return {
      netProfitPln: r2(netProfit),
      roiPct: r1(roi),
      sellingCostsPln: r2(salePricePln - netProceeds),
    };
  }

  /**
   * Główna funkcja doradcza: QUICK FLIP TERAZ vs SHORT HOLD (1–3 mies.) vs LONG HOLD (6+ mies.).
   */
  function adviseHoldVsFlip(rawInput = {}, rawOpts = {}) {
    const input = rawInput && typeof rawInput === 'object' ? rawInput : {};
    const opts = rawOpts && typeof rawOpts === 'object' ? rawOpts : {};
    const benchmarks = getBenchmarks(opts);

    const sku = String(input.sku || input.styleCode || '').replace(/\0/g, '').trim().toUpperCase();
    const title = String(input.title || '').replace(/\0/g, '').trim();
    const model = String(input.model || '').replace(/\0/g, '').trim();
    const brandInput = String(input.brand || '').replace(/\0/g, '').trim();
    const condition = String(input.condition || 'DS').trim().toUpperCase();
    const quarter = normalizeQuarter(input.quarter || opts.quarter);
    const capitalCostAnnualPct = clamp(num(input.capitalCostAnnualPct ?? opts.capitalCostAnnualPct, 18), 0, 120);
    const storagePlnPerMonth = clamp(num(input.storagePlnPerMonth ?? opts.storagePlnPerMonth, 2), 0, 50);
    const taxMode = String(input.taxMode || opts.taxMode || 'ryczalt_3');

    // 1. Wyszukanie modelu w bazie Top 50 (opcjonalnie)
    let benchMatch = null;
    if (benchmarks && platformFees && typeof platformFees.findBenchmark === 'function') {
      benchMatch = platformFees.findBenchmark(benchmarks, { sku, title: title || model, brand: brandInput });
    }
    const benchEntry = benchMatch ? benchMatch.entry : null;
    const resolvedBrand = brandInput || (benchEntry ? benchEntry.brand : '');

    // 2. Klasyfikacja rozmiaru per marka (`brand_size_matrix.js`)
    let sizeCode = String(input.sizeTier || '').trim().toUpperCase();
    let sizeNormalized = String(input.size || input.sizeEU || '').trim();
    let isYouthGS = false;
    let sizeConversion = null;

    if (brandSizeMatrix && (sizeNormalized || !sizeCode)) {
      const liq = brandSizeMatrix.classifyBrandSizeLiquidity(sizeNormalized || '43', {
        brand: resolvedBrand,
        sku,
        title: title || model || (benchEntry ? `${benchEntry.brand} ${benchEntry.model}` : ''),
        gender: input.gender || (benchEntry ? benchEntry.gender : ''),
      });
      if (!sizeCode) sizeCode = liq.liquidityCode; // HOT | MID | BRICK | YOUTH_GS
      sizeNormalized = liq.sizeNormalized || sizeNormalized;
      isYouthGS = liq.isYouthGS || sizeCode === 'YOUTH_GS';
      sizeConversion = liq.conversion;
    }
    if (!['HOT', 'MID', 'BRICK', 'YOUTH_GS'].includes(sizeCode)) {
      sizeCode = 'MID';
    }
    const benchTierKey = sizeCode === 'YOUTH_GS' ? 'BRICK' : sizeCode;
    const benchTier = benchEntry && benchEntry.sizes ? benchEntry.sizes[benchTierKey] : null;

    // 3. Wykrycie sylwetki i analiza płynności rynkowej
    const profile = detectSilhouette({
      sku,
      title,
      model,
      brand: resolvedBrand,
      silhouette: input.silhouette,
      benchEntry,
    });
    const demandTier = String(input.demandTier || (benchEntry ? benchEntry.demand_tier : 'A')).toUpperCase();
    const liquidity = analyzeMarketLiquidity({
      silhouetteProfile: profile,
      sizeCode,
      demandTier,
      quarter,
      condition,
      benchEstDays: num(input.estSellDays, 0) || (benchTier ? benchTier.est_sell_days : null),
    });

    // 4. Ustalenie bazy kosztowej, ceny rynkowej i obecnego zysku netto PLN
    const rawMarketResale = num(input.marketResalePln ?? input.resalePricePln, 0);
    const marketResalePln = (rawMarketResale > 0 ? rawMarketResale : 0)
      || (benchTier ? num(benchTier.market_resale_pln, 0) : 0);

    const rawBuyInput = num(input.buyCostPln ?? input.buyPricePln ?? input.landedCostPln, 0);
    const buyCostPln = Math.max(
      1,
      (rawBuyInput > 0 ? rawBuyInput : 0)
        || (benchTier ? num(benchTier.target_buy_pln, 0) : 0)
        || (marketResalePln > 0 ? r2(marketResalePln * 0.72) : 400)
    );

    const preferredPlatform = String(input.platform || (benchEntry ? benchEntry.best_platform_hint : 'vinted')).toLowerCase();
    const explicitNetProfit = input.currentNetProfitPln !== undefined && input.currentNetProfitPln !== null && input.currentNetProfitPln !== ''
      ? num(input.currentNetProfitPln, null)
      : null;

    let quickNetProfitPln = 0;
    const condFactor = (explicitNetProfit === null && condition !== 'DS' && platformFees && typeof platformFees.conditionMultiplier === 'function')
      ? platformFees.conditionMultiplier(condition, profile.category || 'footwear')
      : 1.0;
    let effectiveMarketResalePln = r2(marketResalePln * condFactor);
    if (explicitNetProfit !== null) {
      quickNetProfitPln = r2(explicitNetProfit);
      if (effectiveMarketResalePln <= 0) {
        effectiveMarketResalePln = r2((buyCostPln + Math.max(0, quickNetProfitPln)) / 0.89);
      }
    } else if (effectiveMarketResalePln > 0) {
      const est = estimateNetProfitForSalePrice({
        buyCostPln,
        salePricePln: effectiveMarketResalePln,
        platform: preferredPlatform,
        taxMode,
        condition,
        salePriceIsConditionAdjusted: condFactor !== 1.0,
      });
      quickNetProfitPln = est.netProfitPln;
    }

    const szMod = SIZE_HOLD_MODIFIERS[sizeCode] || SIZE_HOLD_MODIFIERS.MID;
    const riskDrag = RESTOCK_RISK_DRAG[profile.restockRisk] || RESTOCK_RISK_DRAG.medium;

    // 5. Budowa 3 horyzontów: QUICK_FLIP vs SHORT_HOLD (1–3 mies.) vs LONG_HOLD (6+ mies.)
    const currentSeasonMult = (profile.seasonality && profile.seasonality[quarter]) || 1.0;

    // --- Scenariusz A: QUICK FLIP TERAZ ---
    const quickCycleDays = Math.max(7, liquidity.estSellDays + 3); // realny cykl: dostawa + sprzedaż + wypłata
    const quickRoiPct = r1((quickNetProfitPln / buyCostPln) * 100);
    const quickAnnualizedRoiPct = r1(quickRoiPct * (365 / quickCycleDays));
    const quickCapCostPln = r2(buyCostPln * (capitalCostAnnualPct / 100) * (quickCycleDays / 365));
    const quickEconProfitPln = r2(quickNetProfitPln - quickCapCostPln);

    // --- Scenariusz B: SHORT HOLD (1–3 mies., celuje w Q+1 lub ~75 dni) ---
    const shortMonths = clamp(num(input.shortHoldMonths ?? opts.shortHoldMonths, 2.5), 1, 3);
    const shortDays = Math.round(shortMonths * 30) + Math.min(14, liquidity.estSellDays);
    const nextQuarter = advanceQuarter(quarter, 1);
    const nextSeasonMult = (profile.seasonality && profile.seasonality[nextQuarter]) || 1.0;
    const shortSeasonalFactor = nextSeasonMult / currentSeasonMult;
    const shortApprecFactor = 1 + ((profile.annualAppreciationPct / 100) * (shortMonths / 12) * szMod.appreciationMult);
    const shortCondMult = condition === 'DS' ? 1.0 : 0.94;
    const shortProjResalePln = r2(effectiveMarketResalePln * shortApprecFactor * shortSeasonalFactor * (1 - riskDrag.shortPct) * shortCondMult);
    // Jeśli nie podano ręcznego zysku, przelicz dokładny zysk netto przez platform_fees.js (zamiast sztywnego 0.88!)
    let shortGrossNetProfitPln;
    if (explicitNetProfit === null && shortProjResalePln > 0) {
      shortGrossNetProfitPln = estimateNetProfitForSalePrice({
        buyCostPln,
        salePricePln: shortProjResalePln,
        platform: preferredPlatform,
        taxMode,
        condition,
        salePriceIsConditionAdjusted: true,
      }).netProfitPln;
    } else {
      const shortNetDeltaPln = r2((shortProjResalePln - effectiveMarketResalePln) * 0.88);
      shortGrossNetProfitPln = r2(quickNetProfitPln + shortNetDeltaPln);
    }
    const shortCapCostPln = r2(buyCostPln * (capitalCostAnnualPct / 100) * (shortDays / 365));
    const shortStoragePln = r2(storagePlnPerMonth * shortMonths);
    const shortEconProfitPln = r2(shortGrossNetProfitPln - shortCapCostPln - shortStoragePln);
    const shortRoiPct = r1((shortGrossNetProfitPln / buyCostPln) * 100);
    const shortEconRoiPct = r1((shortEconProfitPln / buyCostPln) * 100);
    const shortAnnualizedRoiPct = r1(shortEconRoiPct * (365 / shortDays));

    // --- Scenariusz C: LONG HOLD (6–12 mies., domyślnie 9 mies., celuje w szczyt sezonowy lub dokładny horyzont) ---
    const hasExplicitLongMonths = (input.longHoldMonths != null && input.longHoldMonths !== '')
      || (opts.longHoldMonths != null && opts.longHoldMonths !== '');
    const longMonths = clamp(num(input.longHoldMonths ?? opts.longHoldMonths, 9), 6, 18);
    const longDays = Math.round(longMonths * 30) + Math.min(20, liquidity.estSellDays);
    const longTargetQuarter = hasExplicitLongMonths
      ? advanceQuarter(quarter, Math.round(longMonths / 3))
      : (profile.peakQuarter || advanceQuarter(quarter, 3));
    const longTargetSeasonMult = (profile.seasonality && profile.seasonality[longTargetQuarter]) || 1.05;
    const longSeasonalFactor = longTargetSeasonMult / currentSeasonMult;
    const longApprecFactor = 1 + ((profile.annualAppreciationPct / 100) * (longMonths / 12) * szMod.appreciationMult);
    const longCondMult = condition === 'DS' ? 1.0 : 0.88;
    const longProjResalePln = r2(effectiveMarketResalePln * longApprecFactor * longSeasonalFactor * (1 - riskDrag.longPct) * longCondMult);
    let longGrossNetProfitPln;
    if (explicitNetProfit === null && longProjResalePln > 0) {
      longGrossNetProfitPln = estimateNetProfitForSalePrice({
        buyCostPln,
        salePricePln: longProjResalePln,
        platform: preferredPlatform,
        taxMode,
        condition,
        salePriceIsConditionAdjusted: true,
      }).netProfitPln;
    } else {
      const longNetDeltaPln = r2((longProjResalePln - effectiveMarketResalePln) * 0.88);
      longGrossNetProfitPln = r2(quickNetProfitPln + longNetDeltaPln);
    }
    const longCapCostPln = r2(buyCostPln * (capitalCostAnnualPct / 100) * (longDays / 365));
    const longStoragePln = r2(storagePlnPerMonth * longMonths);
    const longEconProfitPln = r2(longGrossNetProfitPln - longCapCostPln - longStoragePln);
    const longRoiPct = r1((longGrossNetProfitPln / buyCostPln) * 100);
    const longEconRoiPct = r1((longEconProfitPln / buyCostPln) * 100);
    const longAnnualizedRoiPct = r1(longEconRoiPct * (365 / longDays));

    const scenarios = {
      QUICK_FLIP: {
        horizonCode: 'QUICK_FLIP',
        labelPl: 'QUICK FLIP TERAZ',
        holdMonths: 0,
        cycleDays: quickCycleDays,
        targetQuarter: quarter,
        projectedResalePln: r2(effectiveMarketResalePln),
        projectedNetProfitPln: quickNetProfitPln,
        capitalCostPln: quickCapCostPln,
        storageCostPln: 0,
        economicNetProfitPln: quickEconProfitPln,
        roiPct: quickRoiPct,
        annualizedRoiPct: quickAnnualizedRoiPct,
      },
      SHORT_HOLD: {
        horizonCode: 'SHORT_HOLD',
        labelPl: 'SHORT HOLD (1–3 mies.)',
        holdMonths: shortMonths,
        cycleDays: shortDays,
        targetQuarter: nextQuarter,
        seasonalLiftPct: r1((shortSeasonalFactor - 1) * 100),
        projectedResalePln: shortProjResalePln,
        projectedNetProfitPln: shortGrossNetProfitPln,
        capitalCostPln: shortCapCostPln,
        storageCostPln: shortStoragePln,
        economicNetProfitPln: shortEconProfitPln,
        incrementalProfitPln: r2(shortEconProfitPln - quickEconProfitPln),
        roiPct: shortRoiPct,
        economicRoiPct: shortEconRoiPct,
        annualizedRoiPct: shortAnnualizedRoiPct,
      },
      LONG_HOLD: {
        horizonCode: 'LONG_HOLD',
        labelPl: 'LONG HOLD (6+ mies.)',
        holdMonths: longMonths,
        cycleDays: longDays,
        targetQuarter: longTargetQuarter,
        seasonalLiftPct: r1((longSeasonalFactor - 1) * 100),
        projectedResalePln: longProjResalePln,
        projectedNetProfitPln: longGrossNetProfitPln,
        capitalCostPln: longCapCostPln,
        storageCostPln: longStoragePln,
        economicNetProfitPln: longEconProfitPln,
        incrementalProfitPln: r2(longEconProfitPln - quickEconProfitPln),
        roiPct: longRoiPct,
        economicRoiPct: longEconRoiPct,
        annualizedRoiPct: longAnnualizedRoiPct,
      },
    };

    const fmtSigned = (v) => `${v >= 0 ? '+' : ''}${v}`;

    // 6. Silnik decyzji: QUICK_FLIP vs SHORT_HOLD vs LONG_HOLD
    let recommendation = 'QUICK_FLIP';
    let recommendationLabelPl = 'QUICK FLIP TERAZ';
    let confidence = 82;
    const reasonsPl = [];
    const risksPl = [];

    const canHold = condition === 'DS'
      && szMod.holdAllowed
      && !isYouthGS
      && !['high', 'extreme'].includes(profile.restockRisk);

    if (condition !== 'DS') {
      risksPl.push(`Stan towaru "${condition}" (nie-DS): wyłącznie pary Deadstock z oryginalnym pudełkiem budują premię przy holdzie.`);
      reasonsPl.push(`Sprzedaj od razu — stan ${condition} traci na czasie zamiast zyskiwać.`);
      confidence = 94;
    } else if (isYouthGS || sizeCode === 'BRICK') {
      risksPl.push(`Rozmiar ${sizeCode} (${sizeNormalized || '?'}): słaba płynność i niska aprecjacja — mrożenie kapitału nie ma uzasadnienia.`);
      reasonsPl.push(`Szybkie upłynnienie (Quick Flip) uwalnia gotówkę z rozmiaru ${sizeCode} pod bardziej płynne pary HOT.`);
      confidence = 91;
    } else if (profile.restockRisk === 'extreme' || profile.restockRisk === 'high') {
      risksPl.push(`Ryzyko restocku ${profile.restockRisk.toUpperCase()}: ${RESTOCK_RISK_DRAG[profile.restockRisk].labelPl}.`);
      reasonsPl.push(
        `${profile.labelPl} daje potężny zysk z rotacji gotówki (Annualized ROI ${quickAnnualizedRoiPct}% przy ~${liquidity.estSellDays} dniach obrotu) — trzymanie grozi kolejnym restockiem.`
      );
      confidence = 93;
    } else if (capitalCostAnnualPct >= 30 && quickNetProfitPln >= 70 && quickRoiPct >= 18) {
      risksPl.push(`Wysoki koszt kapitału (${capitalCostAnnualPct}%/rok): przy aktywnym obrocie małe budżety zarabiają wielokrotnie więcej na szybkiej rotacji.`);
      reasonsPl.push(
        `Quick Flip teraz daje ${fmtSigned(quickNetProfitPln)} zł (${quickRoiPct}% ROI, Annualized ROI ${quickAnnualizedRoiPct}%) i pozwala szybko obrócić gotówkę ponownie.`
      );
      confidence = 87;
    } else if (canHold) {
      const shortInc = scenarios.SHORT_HOLD.incrementalProfitPln;
      const longInc = scenarios.LONG_HOLD.incrementalProfitPln;
      const shortCatalyst = shortSeasonalFactor >= 1.07; // mocny sezon w kolejnym kwartale (+7%+)
      const longCollector = ['low', 'very_low'].includes(profile.restockRisk)
        && profile.annualAppreciationPct >= 16
        && sizeCode === 'HOT';

      // Czy LONG HOLD wyraźnie bije SHORT HOLD i QUICK FLIP (i jest realnie zyskowny > 0)?
      const longQualifies = longCollector
        && longEconProfitPln > 0
        && longGrossNetProfitPln > 0
        && longInc >= Math.max(95, buyCostPln * 0.14)
        && longEconProfitPln > shortEconProfitPln + 45
        && longAnnualizedRoiPct >= Math.max(16, capitalCostAnnualPct * 0.9)
        && !(quickRoiPct >= 45 && quickAnnualizedRoiPct >= 600);

      // Czy SHORT HOLD (1–3 mies.) łapie silny katalizator sezonowy (i jest realnie zyskowny > 0)?
      const shortQualifies = shortEconProfitPln > 0
        && shortGrossNetProfitPln > 0
        && shortInc >= Math.max(45, buyCostPln * 0.065)
        && (shortCatalyst || shortAnnualizedRoiPct >= 35)
        && shortEconProfitPln > quickEconProfitPln + 40
        && !(quickRoiPct >= 50 && !shortCatalyst);

      if (longQualifies && (!shortCatalyst || longInc >= shortInc * 1.65)) {
        recommendation = 'LONG_HOLD';
        recommendationLabelPl = 'LONG HOLD (6+ mies.)';
        confidence = clamp(Math.round(74 + Math.min(20, longInc / 15)), 70, 95);
        reasonsPl.push(
          `${profile.labelPl} w rozmiarze HOT (${sizeNormalized || 'HOT'}) i stanie DS ma niskie ryzyko restocku oraz prognozowaną aprecjację +${profile.annualAppreciationPct}%/rok.`
        );
        reasonsPl.push(
          `Po ${longMonths} mies. (cel ${longTargetQuarter}) szacowany zysk ekonomiczny po koszcie kapitału (${longCapCostPln} zł) wynosi ${fmtSigned(longEconProfitPln)} zł (dodatkowe ${fmtSigned(longInc)} zł względem flipa teraz; Annualized ROI ${longAnnualizedRoiPct}%).`
        );
      } else if (shortQualifies) {
        recommendation = 'SHORT_HOLD';
        recommendationLabelPl = 'SHORT HOLD (1–3 mies.)';
        confidence = clamp(Math.round(72 + Math.min(20, (shortSeasonalFactor - 1) * 140)), 68, 93);
        reasonsPl.push(
          `Wyraźny katalizator sezonowy ${quarter} → ${nextQuarter} (${fmtSigned(scenarios.SHORT_HOLD.seasonalLiftPct)}% popytu dla ${profile.labelPl}).`
        );
        reasonsPl.push(
          `Przytrzymanie przez ~${shortMonths} mies. zwiększa zysk ekonomiczny o ${fmtSigned(shortInc)} zł (do ${fmtSigned(shortEconProfitPln)} zł, Annualized ROI ${shortAnnualizedRoiPct}% po koszcie kapitału ${shortCapCostPln} zł).`
        );
      } else {
        recommendation = 'QUICK_FLIP';
        recommendationLabelPl = 'QUICK FLIP TERAZ';
        confidence = 85;
        reasonsPl.push(
          `Obecny wynik ${fmtSigned(quickNetProfitPln)} zł (${quickRoiPct}% ROI) przy ~${liquidity.estSellDays} dniach sprzedaży daje Annualized ROI ${quickAnnualizedRoiPct}% — premia z mrożenia kapitału nie uzasadnia holda.`
        );
      }

      if (profile.restockRisk === 'medium') {
        risksPl.push('Średnie ryzyko restocku: monitoruj dropy w sklepach EU i ustaw alert na spadek ceny o ≥10%.');
      }
      if (shortSeasonalFactor < 0.97 && recommendation !== 'LONG_HOLD') {
        risksPl.push(`Kolejny kwartał (${nextQuarter}) jest sezonowo słabszy dla tej sylwetki (${scenarios.SHORT_HOLD.seasonalLiftPct}%).`);
      }
    }

    const activeScenario = scenarios[recommendation];
    const summaryPl = `${recommendationLabelPl} • ${profile.labelPl} (${sizeCode}${sizeNormalized ? ` EU ${sizeNormalized}` : ''}) • Teraz: ${fmtSigned(quickNetProfitPln)} zł (${quickAnnualizedRoiPct}%/rok) → Rekomendowany horyzont (${activeScenario.holdMonths} mies.): ${fmtSigned(activeScenario.economicNetProfitPln)} zł netto ekon. (${activeScenario.annualizedRoiPct}%/rok)`;

    return {
      recommendation,
      recommendationLabelPl,
      confidence,
      summaryPl,
      reasonsPl,
      risksPl,
      input: {
        sku: sku || null,
        brand: resolvedBrand || profile.brand,
        title: title || (benchEntry ? `${benchEntry.brand} ${benchEntry.model} (${benchEntry.colorway})` : profile.labelPl),
        silhouette: profile.id,
        silhouetteLabelPl: profile.labelPl,
        sizeNormalized,
        sizeCode,
        isYouthGS,
        condition,
        quarter,
        buyCostPln: r2(buyCostPln),
        marketResalePln: r2(effectiveMarketResalePln),
        currentNetProfitPln: quickNetProfitPln,
        capitalCostAnnualPct,
        storagePlnPerMonth,
      },
      liquidity,
      sizeConversion,
      scenarios,
      annualizedRoiComparison: {
        QUICK_FLIP: quickAnnualizedRoiPct,
        SHORT_HOLD: shortAnnualizedRoiPct,
        LONG_HOLD: longAnnualizedRoiPct,
      },
      profileNotesPl: profile.notesPl,
    };
  }

  return {
    SILHOUETTE_PROFILES,
    RESTOCK_RISK_DRAG,
    SIZE_HOLD_MODIFIERS,
    QUARTER_ORDER,
    normalizeQuarter,
    advanceQuarter,
    detectSilhouette,
    analyzeMarketLiquidity,
    adviseHoldVsFlip,
  };
});

// Tryb CLI:
// node scripts/hold_vs_flip_advisor.js --sku DH6927-111 --size 43 --buy 980 --profit 240 --quarter Q3
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const sku = get('--sku', '');
  const title = get('--title', '');
  if (!sku && !title) {
    console.log('Użycie: node scripts/hold_vs_flip_advisor.js --sku <SKU> [--title "<model>"] [--size 43] [--buy <PLN>] [--profit <PLN>] [--quarter Q1|Q2|Q3|Q4] [--capcost 18]');
    process.exit(0);
  }
  const res = api.adviseHoldVsFlip({
    sku,
    title,
    brand: get('--brand', ''),
    size: get('--size', '43'),
    buyCostPln: Number(get('--buy', 0)) || undefined,
    currentNetProfitPln: get('--profit', '') !== '' ? Number(get('--profit')) : undefined,
    marketResalePln: Number(get('--resale', 0)) || undefined,
    quarter: get('--quarter', ''),
    condition: get('--condition', 'DS'),
    capitalCostAnnualPct: get('--capcost', '') !== '' ? Number(get('--capcost')) : 18,
  });
  console.log(JSON.stringify(res, null, 2));
}

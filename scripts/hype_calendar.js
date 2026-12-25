#!/usr/bin/env node
/**
 * Perelki Wave 7 — Seasonal Hype Calendar (Q1–Q4) & EU Size-Value Heatmap
 * (`scripts/hype_calendar.js`).
 *
 * Moduł UMD (Node.js CommonJS + przeglądarka `globalThis.PerelkiHypeCalendar` + CLI),
 * zero zewnętrznych zależności npm, zero zakodowanych sekretów.
 *
 * Pomaga resellerowi w dwóch kluczowych decyzjach:
 *   1. KIEDY KUPOWAĆ I SPRZEDAWAĆ (Q1–Q4): sezonowe szczyty popytu (wiosna, lato,
 *      Back-to-School sierpień–wrzesień, Q4 prezenty / sezon jesień-zima Gore-Tex)
 *      oraz dołki wyprzedażowe idealne pod akumulację stocku.
 *   2. JAKIE ROZMIARY EU KUPOWAĆ (Heatmap EU 35.5 → 48.5): realny mnożnik ceny odsprzedaży,
 *      płynność 0–100 i czas obrotu (dni) osobno dla sylwetek Unisex, Męskich i Damskich/Terrace.
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiHypeCalendar = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const QUARTER_META = {
    Q1: {
      id: 'Q1',
      months: [1, 2, 3],
      labelPl: 'Q1 (Sty–Mar) · Wyprzedaże zimowe & wczesna wiosna',
      shortPl: 'Q1 Zimowe Sale',
      catalystsPl: ['Styczniowe wyprzedaże outletowe (najlepsze ceny zakupu na wiosnę)', 'Walentynki (damskie rozmiary 37.5–40)', 'Marzec: start popytu na lekkie runnersy i terrace'],
    },
    Q2: {
      id: 'Q2',
      months: [4, 5, 6],
      labelPl: 'Q2 (Kwi–Cze) · Szczyt wiosenno-letni (Runners / Terrace / Dunk)',
      shortPl: 'Q2 Szczyt Wiosna',
      catalystsPl: ['Kwiecień–maj: szczyt płynności Samba, Kayano 14, NB 2002R, 1906R, Dunk Low', 'Komunie / matury / festiwale', 'Czerwiec: letnie wyprzedaże Salomon XT-6 (idealna akumulacja na Q4!)'],
    },
    Q3: {
      id: 'Q3',
      months: [7, 8, 9],
      labelPl: 'Q3 (Lip–Wrz) · Summer Sale (Lip) → Back-to-School (Sie–Wrz)',
      shortPl: 'Q3 Back-to-School',
      catalystsPl: ['Lipiec: Summer Sale w sklepach EU (BSTN, SNS, SVD, AFEW) — najlepsza akumulacja pod BTS', 'Sierpień–wrzesień: ogromny pik Back-to-School (Campus 00s, NB 9060, Dunk, AJ4)', 'Wrzesień: start popytu na zamsz (2002R) i wodoodporne Salomon XT-6'],
    },
    Q4: {
      id: 'Q4',
      months: [10, 11, 12],
      labelPl: 'Q4 (Paź–Gru) · Jesień/Zima, Black Friday & Szczyt Prezentowy',
      shortPl: 'Q4 Prezenty & Zima',
      catalystsPl: ['Październik–listopad: szczyt Salomon XT-6 / GTX i zamszowych AJ4 / NB 9060', 'Black Friday / Cyber Week: okno zakupowe na rok kolejny', 'Grudzień (1–18.12): maksymalne ceny prezentowe AJ4, NB 9060, Dunk, Campus 00s'],
    },
  };

  const MONTH_NAMES_PL = [
    '', 'Styczeń', 'Luty', 'Marzec', 'Kwiecień', 'Maj', 'Czerwiec',
    'Lipiec', 'Sierpień', 'Wrzesień', 'Październik', 'Listopad', 'Grudzień',
  ];

  // Wspólna siatka rozmiarów EU (35.5 → 48.5) do mapy ciepła
  const EU_SIZE_GRID = [
    '35.5', '36', '36.5', '37.5', '38', '38.5', '39', '40', '40.5',
    '41', '42', '42.5', '43', '44', '44.5', '45', '45.5', '46', '47', '47.5', '48.5',
  ];

  // Profile krzywej wartości rozmiarów (mnożnik względem ceny bazowej HOT=1.00)
  const SIZE_PROFILES = {
    mens_street: {
      labelPl: 'Męskie / Streetwear (HOT: EU 42–45)',
      hot: new Set(['42', '42.5', '43', '44', '44.5', '45']),
      peak: new Set(['42.5', '43', '44']),
      mid: new Set(['40', '40.5', '41', '45.5', '46']),
      wmnsBonus: new Set(['38', '38.5', '39']),
    },
    unisex_hype: {
      labelPl: 'Unisex Hype (HOT: EU 37.5–40 oraz 42–45)',
      hot: new Set(['37.5', '38', '38.5', '39', '40', '42', '42.5', '43', '44', '44.5', '45']),
      peak: new Set(['38', '38.5', '42.5', '43', '44']),
      mid: new Set(['36.5', '40.5', '41', '45.5', '46']),
      wmnsBonus: new Set(['38', '38.5', '39']),
    },
    wmns_terrace: {
      labelPl: 'Damskie / Terrace (HOT: EU 37.5–40.5 + wybrane 42–44)',
      hot: new Set(['37.5', '38', '38.5', '39', '40', '40.5', '42', '42.5', '43']),
      peak: new Set(['37.5', '38', '38.5', '39', '40']),
      mid: new Set(['36', '36.5', '41', '44', '44.5', '45']),
      wmnsBonus: new Set(['37.5', '38', '38.5', '39', '40']),
    },
    tech_runner: {
      labelPl: 'Tech Runner / Trail (HOT: EU 41–45 + 38–39)',
      hot: new Set(['38', '38.5', '39', '41', '42', '42.5', '43', '44', '44.5', '45']),
      peak: new Set(['42', '42.5', '43', '44']),
      mid: new Set(['37.5', '40', '40.5', '45.5', '46']),
      wmnsBonus: new Set(['38', '38.5']),
    },
  };

  /**
   * 10 kluczowych sylwetek resellu (wszystkie 6 marek).
   * `monthlyDemand` = indeks popytu 0–100 dla miesięcy 1..12 (indeks 0 = Styczeń).
   */
  const SILHOUETTES = [
    {
      id: 'nike_dunk_low',
      brand: 'Nike',
      name: 'Nike Dunk Low (Retro / SB / GR)',
      sampleSkus: ['DD1391-100', 'DD1503-101', 'HF3704-003'],
      sizeProfile: 'unisex_hype',
      monthlyDemand: [64, 66, 78, 88, 91, 84, 76, 94, 93, 82, 86, 90],
      bestBuyQuarters: ['Q1'],
      bestSellQuarters: ['Q2', 'Q3', 'Q4'],
      brandSizingTipPl: 'Nike TTS — w Dunk Low WMNS (DD1503) poluj na EU 37.5–40; w męskich EU 42–44.5. Unikaj EU ≤36 i ≥47.',
      strategyPl: 'Akumuluj na styczniowych wyprzedażach i lipcowym Summer Sale; największy obrót w kwietniu–maju i na Back-to-School (sierpień–wrzesień).',
    },
    {
      id: 'jordan_1',
      brand: 'Jordan',
      name: 'Air Jordan 1 (High OG / Low OG)',
      sampleSkus: ['DZ5485-612', 'CZ0790-106', '553558-136'],
      sizeProfile: 'mens_street',
      monthlyDemand: [68, 70, 79, 86, 87, 81, 74, 89, 91, 88, 90, 93],
      bestBuyQuarters: ['Q1', 'Q2'],
      bestSellQuarters: ['Q3', 'Q4'],
      brandSizingTipPl: 'Jordan TTS — High OG sprzedają się najlepiej w EU 42.5–45 (zawsze sprawdzaj czy to NIE jest tańszy Mid/GS!). Low OG mocne też w EU 38–40.',
      strategyPl: 'High OG kupuj tanio latem (czerwiec–lipiec) pod wrzesień–grudzień; Low OG sprzedawaj w oknie kwiecień–sierpień.',
    },
    {
      id: 'jordan_4',
      brand: 'Jordan',
      name: 'Air Jordan 4 Retro (Military / Bred / SB)',
      sampleSkus: ['DH6927-111', 'FV5029-006', 'FQ8138-001'],
      sizeProfile: 'unisex_hype',
      monthlyDemand: [78, 76, 84, 89, 88, 82, 80, 93, 95, 92, 96, 98],
      bestBuyQuarters: ['Q1'],
      bestSellQuarters: ['Q3', 'Q4'],
      brandSizingTipPl: 'AJ4 ma wąski toebox — kupujący często biorą 0,5 rozmiaru większe, dlatego EU 43, 44 i 44.5 rotują błyskawicznie. UWAGA: wysoki fake-risk na P2P!',
      strategyPl: 'Najwyższa płynność w całym roku, absolutny szczyt marży w Q3 Back-to-School oraz listopadzie–grudniu (prezenty). Na Vinted/OLX zawsze wymagaj dowodu zakupu.',
    },
    {
      id: 'nb_2002r',
      brand: 'New Balance',
      name: 'New Balance 2002R (Protection Pack / GR)',
      sampleSkus: ['M2002RDA', 'M2002RDE', 'M2002RST'],
      sizeProfile: 'tech_runner',
      monthlyDemand: [66, 68, 82, 92, 91, 80, 72, 88, 95, 93, 84, 78],
      bestBuyQuarters: ['Q1', 'Q2'],
      bestSellQuarters: ['Q2', 'Q3'],
      brandSizingTipPl: 'NB 2002R TTS (EU 42 = US 8.5, EU 43 = US 9.5, EU 44 = US 10). Najwyższe przebicie na Protection Pack w EU 42–44.5.',
      strategyPl: 'Zamszowe 2002R osiągają dwa mocne szczyty: sucha wiosna (kwiecień–maj) i wczesna jesień (wrzesień–październik). Kupuj na wyprzedażach BSTN/SNS/HalfPrice w styczniu i lipcu.',
    },
    {
      id: 'nb_9060',
      brand: 'New Balance',
      name: 'New Balance 9060',
      sampleSkus: ['U9060MAC', 'U9060ECA', 'U9060BLK'],
      sizeProfile: 'unisex_hype',
      monthlyDemand: [71, 73, 84, 90, 88, 82, 78, 95, 96, 93, 94, 95],
      bestBuyQuarters: ['Q1'],
      bestSellQuarters: ['Q3', 'Q4'],
      brandSizingTipPl: 'NB 9060 to absolutny król Unisex: zarówno damskie EU 37.5–40, jak i męskie EU 42–44.5 schodzą w 3–5 dni. Kolory neutralne (szary/beż/czarny) trzymają cenę cały rok.',
      strategyPl: 'Każdy spadek poniżej 480 zł w rozmiarach HOT (EU 38–40, 42–44.5) w Q1/lipcu to niemal pewny flip na sierpień–grudzień.',
    },
    {
      id: 'nb_1906r',
      brand: 'New Balance',
      name: 'New Balance 1906R / 990v6',
      sampleSkus: ['M1906RA', 'M1906REE', 'M990GL6'],
      sizeProfile: 'tech_runner',
      monthlyDemand: [63, 66, 81, 93, 94, 90, 84, 90, 86, 76, 70, 68],
      bestBuyQuarters: ['Q4', 'Q1'],
      bestSellQuarters: ['Q2', 'Q3'],
      brandSizingTipPl: 'Siateczkowe 1906R TTS — kluczowe EU 41.5–45. 990v6 potrafią wypadać minimalnie większe (często wybierane 42–44).',
      strategyPl: 'Przewiewny mesh runner — najlepszy okres sprzedaży to kwiecień–sierpień. Zimą (listopad–luty) sklepy EU często przeceniają je o 35–45%: idealny moment na skup!',
    },
    {
      id: 'asics_kayano14',
      brand: 'Asics',
      name: 'Asics Gel-Kayano 14 / Gel-NYC / GT-2160',
      sampleSkus: ['1201A019-108', '1203A383-020', '1203A275-100'],
      sizeProfile: 'tech_runner',
      monthlyDemand: [64, 67, 83, 95, 97, 94, 88, 93, 90, 78, 70, 66],
      bestBuyQuarters: ['Q4', 'Q1'],
      bestSellQuarters: ['Q2', 'Q3'],
      brandSizingTipPl: 'Asics ma specyficzną rozmiarówkę EU (brak 41 — jest 40.5, 41.5, 42, 42.5, 43.5, 44, 44.5, 45). Zawsze weryfikuj cm/US! HOT: EU 38–39.5 oraz 42–44.5.',
      strategyPl: 'Najgorętszy wiosenno-letni metallic runner 2025/2026. Zimą wyprzedaże w Europie (Asphaltgold, AFEW, BSTN) pozwalają kupić 200+ zł taniej przed kwietniowym wystrzałem.',
    },
    {
      id: 'salomon_xt6',
      brand: 'Salomon',
      name: 'Salomon XT-6 / XT-6 Gore-Tex / ACS Pro',
      sampleSkus: ['L41086600', 'L47450600', 'L47179800'],
      sizeProfile: 'tech_runner',
      monthlyDemand: [89, 84, 78, 70, 62, 58, 60, 74, 90, 96, 97, 94],
      bestBuyQuarters: ['Q2'],
      bestSellQuarters: ['Q4', 'Q1'],
      brandSizingTipPl: 'Salomon używa ułamków jak adidas (42 2/3, 43 1/3, 44, 44 2/3) i ma wąski fason — kupujący biorą +0.5 rozmiaru. HOT: EU 42 2/3 – 45 1/3 oraz 38–40.',
      strategyPl: 'Idealny kontr-sezonowy flip! Skupuj XT-6 i wersje Gore-Tex w maju–lipcu (letnie wyprzedaże -40% w Sportano/PRM/BSTN) i sprzedawaj od września do stycznia w szczycie deszczowo-zimowym.',
    },
    {
      id: 'adidas_terrace',
      brand: 'adidas',
      name: 'adidas Samba OG / Gazelle Indoor / Handball Spezial',
      sampleSkus: ['B75806', 'B75807', 'JI2060', 'BD7633'],
      sizeProfile: 'wmns_terrace',
      monthlyDemand: [62, 66, 85, 96, 98, 94, 86, 92, 88, 76, 68, 66],
      bestBuyQuarters: ['Q4', 'Q1'],
      bestSellQuarters: ['Q2', 'Q3'],
      brandSizingTipPl: 'adidas stosuje ułamki EU `1/3` i `2/3` (`38 2/3`, `39 1/3`, `42 2/3`, `43 1/3`). W Samba/Gazelle/Spezial największy popyt to DAMSKIE `37 1/3 – 40 2/3` (Naked CPH, Zalando, eobuwie)!',
      strategyPl: 'Największy wiosenno-letni bestseller w Europie. Akumuluj w listopadzie–lutym na wyprzedażach adidas Outlet / eobuwie; szczyt marży marzec–czerwiec.',
    },
    {
      id: 'adidas_campus',
      brand: 'adidas',
      name: 'adidas Campus 00s',
      sampleSkus: ['HQ8708', 'HQ8707', 'GY0042'],
      sizeProfile: 'wmns_terrace',
      monthlyDemand: [68, 70, 78, 82, 76, 70, 74, 95, 96, 89, 91, 93],
      bestBuyQuarters: ['Q1', 'Q2'],
      bestSellQuarters: ['Q3', 'Q4'],
      brandSizingTipPl: 'Campus 00s ma gruby język — kupujący wybierają TTS lub +1/3. Absolutne HOT: EU `37 1/3 – 40 2/3` oraz `42 – 43 1/3`.',
      strategyPl: 'Klasyczny model Back-to-School & Q4 prezenty. Kupuj na wyprzedażach maj–lipiec i wypuszczaj od połowy sierpnia do połowy grudnia.',
    },
  ];

  function r2(n) {
    return Math.round(Number(n || 0) * 100) / 100;
  }

  function quarterOfMonth(month) {
    const m = Math.max(1, Math.min(12, Math.trunc(Number(month) || 1)));
    if (m <= 3) return 'Q1';
    if (m <= 6) return 'Q2';
    if (m <= 9) return 'Q3';
    return 'Q4';
  }

  function nextQuarter(q) {
    const order = ['Q1', 'Q2', 'Q3', 'Q4'];
    const idx = order.indexOf(q);
    return order[(idx + 1) % 4];
  }

  function quarterAvgDemand(silhouette, quarterId) {
    const months = QUARTER_META[quarterId].months;
    const sum = months.reduce((acc, m) => acc + silhouette.monthlyDemand[m - 1], 0);
    return Math.round(sum / months.length);
  }

  function demandToPriceMultiplier(demand) {
    // 55 -> 0.88x, 80 -> 1.00x, 98 -> 1.14x
    return r2(Math.max(0.85, Math.min(1.18, 1 + ((Number(demand) - 80) * 0.0072))));
  }

  function classifyTimingAction(currentDemand, nextDemand) {
    const uplift = nextDemand - currentDemand;
    if (currentDemand >= 88) {
      return {
        code: 'PEAK_SELL',
        badgePl: '🔥 SZCZYT — SPRZEDAWAJ',
        color: 'green',
        advicePl: 'Maksymalny popyt i najszybsza rotacja — wystawiaj stock po pełnej cenie rynkowej.',
      };
    }
    if (currentDemand <= 72 && uplift >= 10) {
      return {
        code: 'ACCUMULATE',
        badgePl: '🛒 AKUMULUJ (DOŁEK)',
        color: 'blue',
        advicePl: `Okno zakupowe przed nadchodzącym wzrostem (+${uplift} pkt popytu w kolejnym kwartale).`,
      };
    }
    if (currentDemand >= 78) {
      return {
        code: 'STRONG_SELL',
        badgePl: '🟢 DOBRY POPYT',
        color: 'green',
        advicePl: 'Solidny popyt — kupuj rozmiary HOT z min. 25% ROI i obracaj na bieżąco.',
      };
    }
    return {
      code: 'SELECTIVE',
      badgePl: '🟡 SELEKTYWNIE',
      color: 'yellow',
      advicePl: 'Poza głównym szczytem — wchodź tylko w błędy cenowe lub najlepsze rozmiary HOT (≥35% ROI).',
    };
  }

  function getSilhouette(idOrQuery) {
    const q = String(idOrQuery || '').trim().toLowerCase();
    if (!q) return null;
    return SILHOUETTES.find((s) =>
      s.id === q
      || s.name.toLowerCase().includes(q)
      || s.brand.toLowerCase() === q
      || s.sampleSkus.some((sku) => sku.toLowerCase() === q),
    ) || null;
  }

  /**
   * Zwraca pełną mapę opłacalności rozmiarów EU (35.5 → 48.5) dla wybranej sylwetki.
   */
  function getSizeValueHeatmap(silhouetteId = 'nike_dunk_low') {
    const sil = getSilhouette(silhouetteId) || SILHOUETTES[0];
    const prof = SIZE_PROFILES[sil.sizeProfile] || SIZE_PROFILES.unisex_hype;

    const cells = EU_SIZE_GRID.map((sz) => {
      const n = Number(sz);
      let tier = 'BRICK';
      let valueMultiplier = 0.78;
      let liquidityScore = 24;
      let estSellDays = 42;
      let heatColor = 'brick';

      if (prof.peak.has(sz)) {
        tier = 'HOT';
        valueMultiplier = 1.07;
        liquidityScore = 95;
        estSellDays = 4;
        heatColor = 'hot';
      } else if (prof.hot.has(sz)) {
        tier = 'HOT';
        valueMultiplier = 1.02;
        liquidityScore = 84;
        estSellDays = 7;
        heatColor = 'warm';
      } else if (prof.mid.has(sz)) {
        tier = 'MID';
        valueMultiplier = 0.92;
        liquidityScore = 58;
        estSellDays = 16;
        heatColor = 'mid';
      } else if (n <= 36 || n >= 47.5) {
        tier = 'BRICK';
        valueMultiplier = 0.72;
        liquidityScore = 16;
        estSellDays = 55;
        heatColor = 'brick';
      } else {
        tier = 'BRICK';
        valueMultiplier = 0.80;
        liquidityScore = 30;
        estSellDays = 36;
        heatColor = 'cold';
      }

      if (prof.wmnsBonus.has(sz) && sil.sizeProfile === 'wmns_terrace') {
        valueMultiplier = r2(Math.min(1.10, valueMultiplier + 0.02));
        liquidityScore = Math.min(98, liquidityScore + 3);
      }

      return {
        sizeEu: sz,
        tier,
        valueMultiplier: r2(valueMultiplier),
        premiumPct: Math.round((valueMultiplier - 1) * 100),
        liquidityScore,
        estSellDays,
        heatColor,
      };
    });

    const peakCell = cells.reduce((best, c) => (c.liquidityScore > best.liquidityScore ? c : best), cells[0]);
    return {
      silhouetteId: sil.id,
      brand: sil.brand,
      name: sil.name,
      profileId: sil.sizeProfile,
      profileLabelPl: prof.labelPl,
      brandSizingTipPl: sil.brandSizingTipPl,
      peakSizeEu: peakCell.sizeEu,
      hotSizes: cells.filter((c) => c.tier === 'HOT').map((c) => c.sizeEu),
      midSizes: cells.filter((c) => c.tier === 'MID').map((c) => c.sizeEu),
      brickSizes: cells.filter((c) => c.tier === 'BRICK').map((c) => c.sizeEu),
      cells,
    };
  }

  /**
   * Zwraca pełny obraz sezonowy dla wskazanego miesiąca (1–12) lub kwartału (Q1–Q4).
   */
  function getSeasonalSnapshot({ month = null, quarter = null, date = null } = {}) {
    const hasValidMonth = month !== null && month !== undefined && Number.isFinite(Number(month))
      && Number(month) >= 1 && Number(month) <= 12;
    const normalizedQuarter = quarter && QUARTER_META[String(quarter).toUpperCase()]
      ? String(quarter).toUpperCase()
      : null;

    let activeMonth;
    let activeQuarter;
    let useQuarterMode = false;

    if (hasValidMonth) {
      activeMonth = Math.trunc(Number(month));
      activeQuarter = quarterOfMonth(activeMonth);
    } else if (normalizedQuarter) {
      const qMonths = QUARTER_META[normalizedQuarter].months;
      activeMonth = qMonths[1]; // środkowy miesiąc kwartału
      activeQuarter = normalizedQuarter;
      useQuarterMode = true;
    } else {
      const parsed = date ? new Date(date) : new Date();
      const validDate = Number.isNaN(parsed.getTime()) ? new Date() : parsed;
      activeMonth = validDate.getUTCMonth() + 1;
      activeQuarter = quarterOfMonth(activeMonth);
    }

    const upcomingQuarter = nextQuarter(activeQuarter);

    const matrix = SILHOUETTES.map((sil) => {
      const qScores = {
        Q1: quarterAvgDemand(sil, 'Q1'),
        Q2: quarterAvgDemand(sil, 'Q2'),
        Q3: quarterAvgDemand(sil, 'Q3'),
        Q4: quarterAvgDemand(sil, 'Q4'),
      };
      const currentDemand = useQuarterMode ? qScores[activeQuarter] : sil.monthlyDemand[activeMonth - 1];
      const nextDemand = qScores[upcomingQuarter];
      const action = classifyTimingAction(currentDemand, nextDemand);
      const peakQuarter = Object.entries(qScores).sort((a, b) => b[1] - a[1])[0][0];
      const lowQuarter = Object.entries(qScores).sort((a, b) => a[1] - b[1])[0][0];

      return {
        id: sil.id,
        brand: sil.brand,
        name: sil.name,
        sampleSkus: sil.sampleSkus,
        sizeProfile: sil.sizeProfile,
        currentDemand,
        nextQuarterDemand: nextDemand,
        upcomingUplift: nextDemand - currentDemand,
        priceMultiplier: demandToPriceMultiplier(currentDemand),
        quarters: qScores,
        peakQuarter,
        lowQuarter,
        bestBuyQuarters: sil.bestBuyQuarters,
        bestSellQuarters: sil.bestSellQuarters,
        action,
        strategyPl: sil.strategyPl,
        brandSizingTipPl: sil.brandSizingTipPl,
      };
    });

    const sellNow = matrix
      .filter((m) => m.action.code === 'PEAK_SELL' || m.action.code === 'STRONG_SELL')
      .sort((a, b) => b.currentDemand - a.currentDemand);

    const accumulateNow = matrix
      .filter((m) => m.action.code === 'ACCUMULATE')
      .sort((a, b) => b.upcomingUplift - a.upcomingUplift);

    const selective = matrix
      .filter((m) => m.action.code === 'SELECTIVE')
      .sort((a, b) => b.currentDemand - a.currentDemand);

    return {
      activeMonth,
      activeMonthNamePl: MONTH_NAMES_PL[activeMonth],
      activeQuarter,
      upcomingQuarter,
      quarterMeta: QUARTER_META[activeQuarter],
      upcomingQuarterMeta: QUARTER_META[upcomingQuarter],
      sellNow,
      accumulateNow,
      selective,
      quarterlyMatrix: matrix,
    };
  }

  /**
   * Łączy mnożnik sezonowy (miesiąc/kwartał) z mnożnikiem rozmiaru EU dla konkretnej pary.
   */
  function evaluateSeasonalTiming({ silhouette = 'nike_dunk_low', sizeEu = '43', month = null, baseResalePln = 0 } = {}) {
    const sil = getSilhouette(silhouette) || SILHOUETTES[0];
    const snap = getSeasonalSnapshot({ month });
    const row = snap.quarterlyMatrix.find((r) => r.id === sil.id);
    const heatmap = getSizeValueHeatmap(sil.id);

    // Normalizuj prefiksy EU/EUR/FR oraz ułamki adidas/Salomon (⅓, ⅔, ½, "37 1/3" -> 37.333 -> najbliższy slot 37.5)
    const rawStr = String(sizeEu || '')
      .replace(/⅓/g, ' 1/3')
      .replace(/⅔/g, ' 2/3')
      .replace(/½/g, '.5')
      .replace(/(\d{2})\s+1\/2\b/g, '$1.5')
      .replace(/^(?:EU|EUR|FR)\s*[:=]?\s*/i, '')
      .replace(/\s*(?:EU|EUR|FR)$/i, '')
      .replace(',', '.')
      .replace(/\s+/g, ' ')
      .trim();
    let normNum = rawStr !== '' ? Number(rawStr) : NaN;
    if (!Number.isFinite(normNum)) {
      const frac = rawStr.match(/(\d{2})\s*([12])\/3/);
      if (frac) normNum = Number(frac[1]) + (frac[2] === '2' ? 2 / 3 : 1 / 3);
    }
    let cell = heatmap.cells.find((c) => c.sizeEu === rawStr);
    if (!cell && Number.isFinite(normNum)) {
      cell = heatmap.cells.reduce((best, c) =>
        Math.abs(Number(c.sizeEu) - normNum) < Math.abs(Number(best.sizeEu) - normNum) ? c : best,
      heatmap.cells[0]);
    }
    if (!cell) cell = heatmap.cells.find((c) => c.sizeEu === '43') || heatmap.cells[0];

    const combinedMultiplier = r2(row.priceMultiplier * cell.valueMultiplier);
    const projectedResalePln = baseResalePln > 0 ? Math.round(Number(baseResalePln) * combinedMultiplier) : null;

    return {
      silhouetteId: sil.id,
      silhouetteName: sil.name,
      month: snap.activeMonth,
      quarter: snap.activeQuarter,
      sizeEu: cell.sizeEu,
      sizeTier: cell.tier,
      seasonalDemand: row.currentDemand,
      seasonalMultiplier: row.priceMultiplier,
      sizeMultiplier: cell.valueMultiplier,
      combinedMultiplier,
      projectedResalePln,
      estSellDays: cell.estSellDays,
      action: row.action,
      brandSizingTipPl: sil.brandSizingTipPl,
    };
  }

  function formatMarkdownReport({ month = null, quarter = null, silhouetteId = 'nike_dunk_low' } = {}) {
    const snap = getSeasonalSnapshot({ month, quarter });
    const hm = getSizeValueHeatmap(silhouetteId);
    const lines = [
      `# 📅 Perełki Seasonal Hype Calendar — ${snap.activeMonthNamePl} (${snap.activeQuarter})`,
      '',
      `**Kontekst kwartału:** ${snap.quarterMeta.labelPl}`,
      '',
      '## Macierz Popytu Q1–Q4 (0–100)',
      '| Sylwetka | Marka | Q1 | Q2 | Q3 | Q4 | Teraz | Akcja |',
      '|---|---|---:|---:|---:|---:|---:|---|',
    ];
    for (const r of snap.quarterlyMatrix) {
      lines.push(`| ${r.name} | ${r.brand} | ${r.quarters.Q1} | ${r.quarters.Q2} | ${r.quarters.Q3} | ${r.quarters.Q4} | **${r.currentDemand}** (${r.priceMultiplier}×) | ${r.action.badgePl} |`);
    }
    lines.push('');
    lines.push(`## 🔥 Mapa Opłacalności Rozmiarów EU — ${hm.name}`);
    lines.push(`- **Profil:** ${hm.profileLabelPl}`);
    lines.push(`- **HOT:** ${hm.hotSizes.join(', ')}`);
    lines.push(`- **MID:** ${hm.midSizes.join(', ')}`);
    lines.push(`- **BRICK:** ${hm.brickSizes.join(', ')}`);
    lines.push(`- **Wskazówka rozmiarowa:** ${hm.brandSizingTipPl}`);
    return lines.join('\n');
  }

  return {
    QUARTER_META,
    MONTH_NAMES_PL,
    EU_SIZE_GRID,
    SIZE_PROFILES,
    SILHOUETTES,
    quarterOfMonth,
    getSilhouette,
    getSizeValueHeatmap,
    getSeasonalSnapshot,
    evaluateSeasonalTiming,
    formatMarkdownReport,
  };
});

// Tryb CLI (Node.js):
// node scripts/hype_calendar.js [--month 9 | --quarter Q3] [--silhouette nb_9060] [--json | --markdown]
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  if (args.includes('--help') || args.includes('-h')) {
    console.log(
      'Perełki Seasonal Hype Calendar & EU Size-Value Heatmap\n'
      + 'Użycie: node scripts/hype_calendar.js [--month 1..12] [--quarter Q1..Q4] [--silhouette <id>] [--json | --markdown]\n',
    );
    process.exit(0);
  }
  const get = (flag, def = '') => {
    const i = args.indexOf(flag);
    return i >= 0 && args[i + 1] != null ? args[i + 1] : def;
  };
  const month = get('--month') ? Number(get('--month')) : null;
  const quarter = get('--quarter') || null;
  const silhouetteId = get('--silhouette', 'nike_dunk_low');

  if (args.includes('--json')) {
    console.log(JSON.stringify({
      snapshot: api.getSeasonalSnapshot({ month, quarter }),
      heatmap: api.getSizeValueHeatmap(silhouetteId),
    }, null, 2));
  } else {
    console.log(api.formatMarkdownReport({ month, quarter, silhouetteId }));
  }
}

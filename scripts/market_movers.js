#!/usr/bin/env node
/**
 * Perelki Wave 8 — Time-Series Market Movers & Volatility Analyzer (`scripts/market_movers.js`).
 *
 * Analizuje historyczne snapshoty cen per SKU w oknach **7d / 30d / 90d**:
 *   - obsługuje zarówno `data/sku_price_cache.json` / `data/sku_resell_cache.json` (`skus[k].observations[]`),
 *     jak i listy snapshotów cenowych (`[{ ts/timestamp/date, sku, pricePln }, ...]`),
 *   - wykrywa trendy rosnące / spadające / konsolidacje i odbicia (zmiana % 7d/30d/90d + regresja liniowa OLS),
 *   - oblicza wieloczynnikowy **Volatility Score (0–100)** (CV% + rozpiętość High-Low + średni skok między obserwacjami),
 *   - generuje gotowy raport **„Weekly Market Movers”** w formatach:
 *     **Markdown**, **Telegram HTML** (≤ 4000 znaków), **Discord Embeds** oraz **JSON**.
 *
 * Bezpieczeństwo:
 *   - ZERO zahardkodowanych tokenów / webhooków (przy `--send` czyta wyłącznie ze zmiennych środowiskowych).
 *   - Zero zewnętrznych zależności npm (CommonJS + UMD `globalThis.PerelkiMarketMovers` + CLI).
 */
'use strict';

(function (root, factory) {
  let fs = null;
  let path = null;
  let platformFees = null;
  let sniper = null;
  if (typeof require === 'function') {
    try { fs = require('node:fs'); } catch { fs = null; }
    try { path = require('node:path'); } catch { path = null; }
    try { platformFees = require('./platform_fees.js'); } catch { platformFees = null; }
    try { sniper = require('./sniper_alerts.js'); } catch { sniper = null; }
  } else if (root) {
    platformFees = root.PerelkiPlatformFees || null;
  }
  const api = factory(fs, path, platformFees, sniper);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiMarketMovers = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (fs, path, platformFees, sniper) {
  const DAY_MS = 86400 * 1000;
  const WINDOWS_DAYS = [7, 30, 90];

  const TREND_LABELS_PL = {
    STRONG_UPTREND: '🚀 Silny trend wzrostowy',
    UPTREND: '📈 Trend wzrostowy',
    SIDEWAYS: '➡️ Konsolidacja (stabilny)',
    DOWNTREND: '📉 Trend spadkowy',
    STRONG_DOWNTREND: '🔻 Silny spadek / przecena',
    INSUFFICIENT_DATA: '⚪ Za mało danych historycznych',
  };

  const VOLATILITY_LABELS_PL = {
    LOW: 'Niska zmienność (stabilny rynek)',
    MODERATE: 'Umiarkowana zmienność',
    HIGH: 'Wysoka zmienność (wymaga ostrożności)',
    EXTREME: 'Ekstremalna zmienność (restocki / skoki cen)',
  };

  function r2(n) {
    const v = Number(n || 0);
    if (!Number.isFinite(v)) return 0;
    return Math.sign(v) * Math.round(Math.abs(v) * 100 + 1e-9) / 100;
  }

  function r1(n) {
    const v = Number(n || 0);
    if (!Number.isFinite(v)) return 0;
    return Math.sign(v) * Math.round(Math.abs(v) * 10 + 1e-9) / 10;
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function escapeHtml(raw) {
    return String(raw ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function mdCell(raw) {
    return String(raw ?? '').replace(/\|/g, '/').replace(/[\r\n]+/g, ' ').trim();
  }

  function toTimestampMs(val) {
    if (val === null || val === undefined || val === '' || typeof val === 'boolean') return null;
    if (typeof val === 'number') {
      if (!Number.isFinite(val) || val <= 0) return null;
      // Unix sekundy (< 1e11) vs milisekundy
      return val < 1e11 ? Math.round(val * 1000) : Math.round(val);
    }
    const s = String(val).trim();
    if (!s) return null;
    if (/^\d+(?:\.\d+)?$/.test(s)) {
      const n = Number(s);
      return Number.isFinite(n) && n > 0 ? (n < 1e11 ? Math.round(n * 1000) : Math.round(n)) : null;
    }
    const parsed = Date.parse(s);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function toPositivePrice(val) {
    if (val === null || val === undefined || val === '' || typeof val === 'boolean') return 0;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) && n > 0 ? r2(n) : 0;
  }

  function median(sortedArr) {
    if (!sortedArr.length) return 0;
    const mid = Math.floor(sortedArr.length / 2);
    return sortedArr.length % 2 === 1
      ? sortedArr[mid]
      : (sortedArr[mid - 1] + sortedArr[mid]) / 2;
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
   * Normalizuje dowolne źródło historii cen do mapy `sku -> { sku, brand, title, points: [{ tsMs, price, store, source, weight }] }`.
   * Obsługuje:
   *   1. `sku_price_cache.json` / `sku_resell_cache.json` (`{ skus: { key: { sku, display_sku, brand, title_sample, observations: [...] } } }`)
   *   2. Tablicę obserwacji (`[{ sku, price / pricePln, ts / timestamp / date, brand, title, store }, ...]`)
   *   3. Listę snapshotów skanów (`{ snapshots: [{ timestamp, offers / deals / prices: [...] }] }`)
   *   4. Mapę szeregów per SKU (`{ series: { "DD1391-100": [{ ts, price }, ...] } }`)
   */
  function normalizePriceSeries(input, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const benchmarks = getBenchmarks(safeOpts);
    const bySku = new Map();

    function addPoint(skuRaw, point, meta = {}) {
      const skuDisplay = String(skuRaw || '').replace(/\0/g, '').trim().toUpperCase();
      const skuKey = skuDisplay.replace(/[^A-Z0-9]/g, '');
      const price = toPositivePrice(point.price ?? point.pricePln ?? point.pricePLN ?? point.medianPln ?? point.resalePln);
      const tsMs = toTimestampMs(point.tsMs ?? point.ts ?? point.timestamp ?? point.date ?? point.fetchedAt ?? meta.fallbackTs);
      if (!skuKey || price <= 0 || tsMs === null) return;

      let rec = bySku.get(skuKey);
      if (!rec) {
        let brand = String(meta.brand || point.brand || '').trim();
        let title = String(meta.title || point.title || point.model || '').trim();
        if (benchmarks && platformFees && typeof platformFees.findBenchmark === 'function' && (!brand || !title)) {
          const m = platformFees.findBenchmark(benchmarks, { sku: skuDisplay, title, brand });
          if (m && m.entry) {
            if (!brand) brand = m.entry.brand;
            if (!title) title = `${m.entry.brand} ${m.entry.model} (${m.entry.colorway})`;
          }
        }
        rec = {
          sku: skuDisplay,
          brand: brand || 'Inna',
          title: title || skuDisplay,
          points: [],
        };
        bySku.set(skuKey, rec);
      } else {
        if (!rec.sku.includes('-') && skuDisplay.includes('-')) rec.sku = skuDisplay;
        if (rec.brand === 'Inna' && (meta.brand || point.brand)) rec.brand = String(meta.brand || point.brand).trim();
        if (rec.title === rec.sku && (meta.title || point.title)) rec.title = String(meta.title || point.title).trim();
      }

      rec.points.push({
        tsMs,
        price,
        store: String(point.store || point.sourceName || point.source || '').trim(),
        source: String(point.source || point.kind || 'snapshot').trim(),
        weight: Number.isFinite(Number(point.weight)) && Number(point.weight) > 0 ? Number(point.weight) : 1.0,
      });
    }

    function ingest(source) {
      if (!source) return;
      if (Array.isArray(source)) {
        for (const item of source) {
          if (!item || typeof item !== 'object') continue;
          if (Array.isArray(item.observations)) {
            const sku = item.display_sku || item.sku || item.styleCode;
            for (const ob of item.observations) {
              if (ob && typeof ob === 'object') {
                addPoint(sku, ob, { brand: item.brand, title: item.title_sample || item.title });
              }
            }
          } else if (Array.isArray(item.offers) || Array.isArray(item.deals) || Array.isArray(item.prices)) {
            const snapTs = item.timestamp ?? item.ts ?? item.generatedAt ?? item.date;
            const list = item.offers || item.deals || item.prices || [];
            for (const ofItem of list) {
              if (ofItem && typeof ofItem === 'object') {
                addPoint(ofItem.sku || ofItem.styleCode, ofItem, { fallbackTs: snapTs, brand: ofItem.brand, title: ofItem.title || ofItem.model });
              }
            }
          } else {
            addPoint(item.display_sku || item.sku || item.styleCode, item, { brand: item.brand, title: item.title || item.model });
          }
        }
        return;
      }

      if (typeof source === 'object') {
        // Format 1: sku_price_cache.json / sku_resell_cache.json
        if (source.skus && typeof source.skus === 'object' && !Array.isArray(source.skus)) {
          for (const [key, entry] of Object.entries(source.skus)) {
            if (!entry || typeof entry !== 'object') continue;
            const sku = entry.display_sku || entry.sku || (key.includes('|') ? key.split('|')[1] : key);
            const obs = Array.isArray(entry.observations) ? entry.observations : [];
            for (const ob of obs) {
              if (ob && typeof ob === 'object') {
                addPoint(sku, ob, { brand: entry.brand, title: entry.title_sample || entry.title });
              }
            }
          }
        }
        // Format 2: { snapshots: [...] }
        if (Array.isArray(source.snapshots)) {
          ingest(source.snapshots);
        }
        // Format 3: { series: { SKU: [...] } }
        if (source.series && typeof source.series === 'object' && !Array.isArray(source.series)) {
          for (const [sku, pts] of Object.entries(source.series)) {
            if (!Array.isArray(pts)) continue;
            for (const pt of pts) {
              if (pt && typeof pt === 'object') addPoint(sku, pt);
            }
          }
        }
        // Format 4: { observations: [...] } lub { records: [...] }
        if (Array.isArray(source.observations)) ingest(source.observations);
        if (Array.isArray(source.records)) ingest(source.records);
      }
    }

    ingest(input);

    // Sortuj chronologicznie i deduplikuj identyczne punkty
    for (const rec of bySku.values()) {
      rec.points.sort((a, b) => (a.tsMs - b.tsMs) || (a.price - b.price));
      const dedup = [];
      const seen = new Set();
      for (const p of rec.points) {
        const k = `${p.tsMs}|${p.price}|${String(p.store || '').toLowerCase()}`;
        if (!seen.has(k)) {
          seen.add(k);
          dedup.push(p);
        }
      }
      rec.points = dedup;
    }

    return bySku;
  }

  /**
   * Wylicza wieloczynnikowy Volatility Score (0–100) dla szeregu cenowego.
   * Łączy współczynnik zmienności (CV%), rozpiętość High-Low (% mediany) oraz średni absolutny skok krok-do-kroku.
   */
  function computeVolatilityScore(points) {
    const validPts = Array.isArray(points) ? points.filter((p) => p && Number.isFinite(Number(p.price)) && Number(p.price) > 0) : [];
    if (validPts.length < 2) {
      return {
        volatilityScore: 0,
        volatilityGrade: 'LOW',
        volatilityLabelPl: VOLATILITY_LABELS_PL.LOW,
        cvPct: 0,
        rangePct: 0,
        avgStepPct: 0,
        stdDevPln: 0,
      };
    }

    const prices = validPts.map((p) => Number(p.price));
    const mean = prices.reduce((s, v) => s + v, 0) / prices.length;
    const variance = prices.reduce((s, v) => s + ((v - mean) ** 2), 0) / prices.length;
    const stdDev = Math.sqrt(variance);
    const cvPct = mean > 0 ? (stdDev / mean) * 100 : 0;

    const sorted = [...prices].sort((a, b) => a - b);
    const med = median(sorted);
    const minP = sorted[0];
    const maxP = sorted[sorted.length - 1];
    const rangePct = med > 0 ? ((maxP - minP) / med) * 100 : 0;

    let stepSum = 0;
    let stepCount = 0;
    for (let i = 1; i < validPts.length; i++) {
      const prev = Number(validPts[i - 1].price);
      const cur = Number(validPts[i].price);
      if (prev > 0) {
        stepSum += (Math.abs(cur - prev) / prev) * 100;
        stepCount++;
      }
    }
    const avgStepPct = stepCount > 0 ? stepSum / stepCount : 0;

    // Kalibracja 0–100:
    //   CV 20% -> ~40 pkt; Range 50% -> ~35 pkt; AvgStep 15% -> ~25 pkt
    const cvPts = clamp((cvPct / 22) * 42, 0, 42);
    const rangePts = clamp((rangePct / 55) * 33, 0, 33);
    const stepPts = clamp((avgStepPct / 18) * 25, 0, 25);
    const score = Math.round(clamp(cvPts + rangePts + stepPts, 0, 100));

    let grade = 'LOW';
    if (score >= 80) grade = 'EXTREME';
    else if (score >= 55) grade = 'HIGH';
    else if (score >= 25) grade = 'MODERATE';

    return {
      volatilityScore: score,
      volatilityGrade: grade,
      volatilityLabelPl: VOLATILITY_LABELS_PL[grade],
      cvPct: r1(cvPct),
      rangePct: r1(rangePct),
      avgStepPct: r1(avgStepPct),
      stdDevPln: r2(stdDev),
    };
  }

  /**
   * Oblicza statystyki dla pojedynczego okna czasowego (7d / 30d / 90d).
   */
  function computeWindowStats(points, nowMs, windowDays) {
    const startMs = nowMs - windowDays * DAY_MS;
    const inWindow = points.filter((p) => p.tsMs >= startMs && p.tsMs <= nowMs + 3600 * 1000);
    if (inWindow.length === 0) {
      return {
        windowDays,
        hasData: false,
        hasTrendSpan: false,
        obsCount: 0,
        startPricePln: null,
        endPricePln: null,
        minPricePln: null,
        maxPricePln: null,
        medianPricePln: null,
        changePln: null,
        changePct: null,
      };
    }

    // Punkt bazowy na początku okna: jeśli istnieje punkt tuż przed startMs (do 35% długości okna wstecz),
    // wybierz najbliższy do startMs, aby dokładnie uchwycić zmianę w pełnym oknie!
    const lookbackToleranceMs = Math.max(2, Math.round(windowDays * 0.35)) * DAY_MS;
    const beforeCandidates = points.filter((p) => p.tsMs < startMs && p.tsMs >= startMs - lookbackToleranceMs);
    const anchorPoint = beforeCandidates.length ? beforeCandidates[beforeCandidates.length - 1] : inWindow[0];

    // Dynamiczna szerokość kubełka mediany (max 24h dla wielodniowych szeregów; <= span/4 dla krótkich serii intraday),
    // dzięki czemu kubełek początkowy i końcowy nigdy na siebie nie nachodzą!
    const latestTs = inWindow[inWindow.length - 1].tsMs;
    const spanMs = Math.max(0, latestTs - anchorPoint.tsMs);
    const bucketMs = spanMs >= 4 * DAY_MS ? DAY_MS : Math.floor(spanMs / 4);

    const recentBucket = inWindow.filter((p) => p.tsMs >= latestTs - bucketMs).map((p) => p.price).sort((a, b) => a - b);
    const endPrice = r2(median(recentBucket));

    const startBucket = points
      .filter((p) => p.tsMs >= anchorPoint.tsMs && p.tsMs <= anchorPoint.tsMs + bucketMs)
      .map((p) => p.price)
      .sort((a, b) => a - b);
    const startPrice = r2(median(startBucket));

    const allPrices = inWindow.map((p) => p.price).sort((a, b) => a - b);
    // Wymagaj realnej rozpiętości czasowej >= 1h (jednorazowy skan 2 sklepów w tej samej minucie NIE tworzy trendu 7d/30d!)
    const hasTrendSpan = spanMs >= 3600 * 1000 && (inWindow.length >= 2 || beforeCandidates.length > 0);
    const changePln = hasTrendSpan && startPrice > 0 ? r2(endPrice - startPrice) : 0;
    const changePct = hasTrendSpan && startPrice > 0 ? r1(((endPrice - startPrice) / startPrice) * 100) : 0;

    return {
      windowDays,
      hasData: true,
      hasTrendSpan,
      obsCount: inWindow.length,
      startPricePln: startPrice,
      endPricePln: endPrice,
      minPricePln: r2(allPrices[0]),
      maxPricePln: r2(allPrices[allPrices.length - 1]),
      medianPricePln: r2(median(allPrices)),
      changePln,
      changePct,
    };
  }

  /**
   * Regresja liniowa OLS (nachylenie w % zmiany ceny na tydzień).
   */
  function computeWeeklySlopePct(points) {
    if (!Array.isArray(points) || points.length < 2) return 0;
    const t0 = points[0].tsMs;
    const tLast = points[points.length - 1].tsMs;
    // Wymagaj co najmniej 6h rozpiętości czasowej, aby uniknąć eksplozji nachylenia z pojedynczego skanu
    if (tLast - t0 < 6 * 3600 * 1000) return 0;
    const xs = points.map((p) => (p.tsMs - t0) / (7 * DAY_MS)); // w tygodniach
    const ys = points.map((p) => p.price);
    const n = xs.length;
    const meanX = xs.reduce((s, v) => s + v, 0) / n;
    const meanY = ys.reduce((s, v) => s + v, 0) / n;
    if (meanY <= 0) return 0;
    let num = 0;
    let den = 0;
    for (let i = 0; i < n; i++) {
      const dx = xs[i] - meanX;
      num += dx * (ys[i] - meanY);
      den += dx * dx;
    }
    if (den <= 1e-9) return 0;
    const slopePlnPerWeek = num / den;
    return r2((slopePlnPerWeek / meanY) * 100);
  }

  /**
   * Analizuje pełną historię pojedynczego SKU (7d / 30d / 90d, trend, OLS, Volatility Score, sygnał działania).
   */
  function analyzeSkuSeries(seriesEntry, { nowMs } = {}) {
    const rawPts = Array.isArray(seriesEntry.points) ? seriesEntry.points : [];
    const refNowMs = Number.isFinite(nowMs) ? nowMs : (rawPts.length ? rawPts[rawPts.length - 1].tsMs : Date.now());
    // Odfiltruj przyszłe punkty w backtestach (zapobiega look-ahead leakage!)
    const pts = Number.isFinite(nowMs) ? rawPts.filter((p) => p.tsMs <= refNowMs + 3600 * 1000) : rawPts;

    const w7 = computeWindowStats(pts, refNowMs, 7);
    const w30 = computeWindowStats(pts, refNowMs, 30);
    const w90 = computeWindowStats(pts, refNowMs, 90);

    const activePts = pts.filter((p) => p.tsMs >= refNowMs - 90 * DAY_MS && p.tsMs <= refNowMs + 3600 * 1000);
    const vol = computeVolatilityScore(activePts.length >= 2 ? activePts : pts);
    const slopePctPerWeek = computeWeeklySlopePct(activePts.length >= 2 ? activePts : pts);

    const latestPoint = pts.length ? pts[pts.length - 1] : null;
    const currentPricePln = w7.hasData
      ? w7.endPricePln
      : (w30.hasData ? w30.endPricePln : (w90.hasData ? w90.endPricePln : (latestPoint ? latestPoint.price : 0)));

    // Klasyfikacja trendu (priorytet: świeże załamanie 30d/7d bije przestarzały wzrost 90d!)
    const c7 = w7.hasData && w7.hasTrendSpan ? w7.changePct : null;
    const c30 = w30.hasData && w30.hasTrendSpan ? w30.changePct : null;
    const c90 = w90.hasData && w90.hasTrendSpan ? w90.changePct : null;
    const primaryChange = c30 !== null ? c30 : (c7 !== null ? c7 : c90);

    let trendDirection = 'INSUFFICIENT_DATA';
    if (pts.length >= 2 && primaryChange !== null) {
      const strongDown = (c7 !== null && c7 <= -7 && (c30 === null || c30 <= -3))
        || (c30 !== null && c30 <= -11)
        || (c90 !== null && c90 <= -18 && slopePctPerWeek < -0.8 && (c30 === null || c30 < 5));
      const strongUp = (c7 !== null && c7 >= 7 && (c30 === null || c30 >= 3))
        || (c30 !== null && c30 >= 11)
        || (c90 !== null && c90 >= 18 && slopePctPerWeek > 0.8 && (c30 === null || c30 > -5));

      if (strongDown) trendDirection = 'STRONG_DOWNTREND';
      else if (strongUp) trendDirection = 'STRONG_UPTREND';
      else if (primaryChange >= 3.0 || (c7 !== null && c7 >= 3.5 && slopePctPerWeek > 0.2)) trendDirection = 'UPTREND';
      else if (primaryChange <= -3.0 || (c7 !== null && c7 <= -3.5 && slopePctPerWeek < -0.2)) trendDirection = 'DOWNTREND';
      else trendDirection = 'SIDEWAYS';
    }

    // Wykrycie sygnału rynkowego / okazji (DIP_BUY, BREAKOUT, RESTOCK_CRASH, STABLE_FLIP)
    let signalCode = 'WATCH';
    let actionSignalPl = 'Obserwuj rynek';
    if (trendDirection === 'STRONG_UPTREND') {
      signalCode = 'MOMENTUM_BULL';
      actionSignalPl = 'Silny popyt — trzymaj DS lub podnieś ceny ofertowe (+5–10%)';
    } else if (c30 !== null && c30 >= 5 && c7 !== null && c7 <= -4) {
      signalCode = 'DIP_BUY';
      actionSignalPl = 'Korekta w trendzie wzrostowym — dobra strefa polowania na dołek (Dip Buy)';
    } else if (trendDirection === 'STRONG_DOWNTREND') {
      signalCode = vol.volatilityScore >= 55 ? 'RESTOCK_CRASH' : 'DEEP_DISCOUNT';
      actionSignalPl = vol.volatilityScore >= 55
        ? 'Gwałtowny spadek + wysoka zmienność (prawdopodobny restock) — unikaj holda!'
        : 'Głęboki spadek cen — kupuj wyłącznie z dużym marginesem pod szybki flip';
    } else if (trendDirection === 'UPTREND') {
      signalCode = 'STEADY_GAIN';
      actionSignalPl = 'Zdrowy wzrost — korzystne dla Short Hold i sprzedaży bez obniżek';
    } else if (trendDirection === 'DOWNTREND') {
      signalCode = 'SOFTENING';
      actionSignalPl = 'Rynek mięknie — skróć czas obrotu (Quick Flip), obniż Target Buy';
    } else if (trendDirection === 'SIDEWAYS') {
      signalCode = vol.volatilityScore < 25 ? 'STABLE_FLIP' : 'CHOPPY_RANGE';
      actionSignalPl = vol.volatilityScore < 25
        ? 'Stabilne ceny — idealne, przewidywalne środowisko pod Quick Flip'
        : 'Ruch boczny z dużymi wahaniami — kupuj przy dolnej bandzie zakresu';
    }

    // Momentum Score (-100 do +100) do szybkiego rankingu
    const m7 = c7 !== null ? c7 * 2.2 : 0;
    const m30 = c30 !== null ? c30 * 1.4 : 0;
    const m90 = c90 !== null ? c90 * 0.6 : 0;
    const momentumScore = Math.round(clamp(m7 + m30 + m90, -100, 100));

    return {
      sku: seriesEntry.sku,
      brand: seriesEntry.brand,
      title: seriesEntry.title,
      currentPricePln,
      totalObservations: pts.length,
      firstSeenAt: pts.length ? new Date(pts[0].tsMs).toISOString() : '',
      lastSeenAt: latestPoint ? new Date(latestPoint.tsMs).toISOString() : '',
      windows: {
        d7: w7,
        d30: w30,
        d90: w90,
      },
      change7dPct: c7,
      change30dPct: c30,
      change90dPct: c90,
      slopePctPerWeek,
      trendDirection,
      trendLabelPl: TREND_LABELS_PL[trendDirection],
      momentumScore,
      volatility: vol,
      volatilityScore: vol.volatilityScore,
      signalCode,
      actionSignalPl,
    };
  }

  /**
   * Analizuje całą bazę snapshotów i buduje kompletny raport „Weekly Market Movers”.
   */
  function buildWeeklyMoversReport(input, opts = {}) {
    const safeOpts = opts && typeof opts === 'object' ? opts : {};
    const rawLimit = Number(safeOpts.limit);
    const limit = Number.isFinite(rawLimit) && rawLimit >= 1 ? Math.floor(rawLimit) : 10;
    const rawMinObs = Number(safeOpts.minObservations);
    const minObs = Number.isFinite(rawMinObs) && rawMinObs >= 1 ? Math.floor(rawMinObs) : 2;

    const seriesMap = normalizePriceSeries(input, safeOpts);

    // Wyznacz `nowMs`: jawnie podane albo max timestamp w danych (żeby historyczne testy były w 100% deterministyczne!)
    let refNowMs = toTimestampMs(safeOpts.nowMs ?? safeOpts.asOf);
    if (refNowMs === null) {
      let maxTs = 0;
      for (const entry of seriesMap.values()) {
        if (entry.points.length) {
          const lastTs = entry.points[entry.points.length - 1].tsMs;
          if (lastTs > maxTs) maxTs = lastTs;
        }
      }
      refNowMs = maxTs > 0 ? maxTs : Date.now();
    }

    const allSkus = [];
    let totalObservations = 0;
    for (const entry of seriesMap.values()) {
      totalObservations += entry.points.length;
      if (entry.points.length < minObs) continue;
      allSkus.push(analyzeSkuSeries(entry, { nowMs: refNowMs }));
    }

    const byWindow = (field, dir) => allSkus
      .filter((x) => x[field] !== null && (dir === 'up' ? x[field] > 0 : x[field] < 0))
      .sort((a, b) => (dir === 'up' ? b[field] - a[field] : a[field] - b[field]))
      .slice(0, limit);

    const topGainers7d = byWindow('change7dPct', 'up');
    const topLosers7d = byWindow('change7dPct', 'down');
    const topGainers30d = byWindow('change30dPct', 'up');
    const topLosers30d = byWindow('change30dPct', 'down');
    const topGainers90d = byWindow('change90dPct', 'up');
    const topLosers90d = byWindow('change90dPct', 'down');

    const mostVolatile = [...allSkus]
      .sort((a, b) => (b.volatilityScore - a.volatilityScore) || (b.totalObservations - a.totalObservations))
      .slice(0, limit);
    const mostStable = [...allSkus]
      .filter((x) => x.totalObservations >= 3)
      .sort((a, b) => (a.volatilityScore - b.volatilityScore) || (b.totalObservations - a.totalObservations))
      .slice(0, limit);

    const dipBuyAlerts = allSkus
      .filter((x) => x.signalCode === 'DIP_BUY' || (x.change7dPct !== null && x.change7dPct <= -8 && x.volatilityScore < 65))
      .sort((a, b) => (a.change7dPct ?? 0) - (b.change7dPct ?? 0))
      .slice(0, limit);

    // Sentyment całego rynku
    const valid7 = allSkus.map((x) => x.change7dPct).filter((v) => v !== null);
    const valid30 = allSkus.map((x) => x.change30dPct).filter((v) => v !== null);
    const avg7dPct = valid7.length ? r1(valid7.reduce((s, v) => s + v, 0) / valid7.length) : 0;
    const avg30dPct = valid30.length ? r1(valid30.reduce((s, v) => s + v, 0) / valid30.length) : 0;
    const avgVolatilityScore = allSkus.length
      ? Math.round(allSkus.reduce((s, x) => s + x.volatilityScore, 0) / allSkus.length)
      : 0;

    const upCount = allSkus.filter((x) => x.trendDirection === 'STRONG_UPTREND' || x.trendDirection === 'UPTREND').length;
    const downCount = allSkus.filter((x) => x.trendDirection === 'STRONG_DOWNTREND' || x.trendDirection === 'DOWNTREND').length;
    const sidewaysCount = allSkus.filter((x) => x.trendDirection === 'SIDEWAYS').length;

    let marketSentiment = 'NEUTRAL';
    let marketSentimentPl = '➡️ Neutralny / selektywny';
    if (avg7dPct >= 2.5 || (upCount > downCount * 1.4 && avg30dPct >= 2)) {
      marketSentiment = 'BULLISH';
      marketSentimentPl = '🟢 Byczy (ceny rosną — sprzyja sprzedaży i Short Hold)';
    } else if (avg7dPct <= -2.5 || (downCount > upCount * 1.4 && avg30dPct <= -2)) {
      marketSentiment = 'BEARISH';
      marketSentimentPl = '🔴 Niedźwiedzi (przeceny — poluj na okazje, skracaj hold)';
    }

    const generatedAt = new Date(refNowMs).toISOString();
    return {
      reportDate: generatedAt.slice(0, 10),
      generatedAt,
      totalSkusInput: seriesMap.size,
      totalSkusAnalyzed: allSkus.length,
      totalObservations,
      windowsDays: WINDOWS_DAYS,
      marketOverview: {
        marketSentiment,
        marketSentimentPl,
        avg7dPct,
        avg30dPct,
        avgVolatilityScore,
        upCount,
        downCount,
        sidewaysCount,
      },
      topGainers7d,
      topLosers7d,
      topGainers30d,
      topLosers30d,
      topGainers90d,
      topLosers90d,
      mostVolatile,
      mostStable,
      dipBuyAlerts,
      allSkus: [...allSkus].sort((a, b) => Math.abs(b.momentumScore) - Math.abs(a.momentumScore)),
    };
  }

  function fmtPct(v) {
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—';
    const n = Number(v);
    return `${n > 0 ? '+' : ''}${n}%`;
  }

  /**
   * Formatuje raport „Weekly Market Movers” w Markdown (GFM).
   */
  function formatMoversMarkdown(report) {
    const mo = report.marketOverview;
    const lines = [
      `# 📈 Perełki Weekly Market Movers — ${report.reportDate}`,
      '',
      `> Sentyment rynku: **${mo.marketSentimentPl}** | Śr. zmiana 7d: **${fmtPct(mo.avg7dPct)}** | 30d: **${fmtPct(mo.avg30dPct)}** | Śr. Volatility: **${mo.avgVolatilityScore}/100** | Przeanalizowane SKU: **${report.totalSkusAnalyzed}** (↑ ${mo.upCount} / ➡️ ${mo.sidewaysCount} / ↓ ${mo.downCount})`,
      '',
      '## 🚀 Top Wzrosty (Gainers — 7d / 30d / 90d)',
      '',
    ];

    const gainers = report.topGainers7d.length ? report.topGainers7d : report.topGainers30d;
    if (gainers.length) {
      lines.push('| # | SKU | Model | Cena teraz | 7d | 30d | 90d | Volatility | Trend & Sygnał |');
      lines.push('|---:|---|---|---:|---:|---:|---:|---:|---|');
      gainers.forEach((m, idx) => {
        lines.push(
          `| ${idx + 1} | \`${mdCell(m.sku)}\` | ${mdCell(m.title)} | **${Math.round(m.currentPricePln)} zł** | **${fmtPct(m.change7dPct)}** | ${fmtPct(m.change30dPct)} | ${fmtPct(m.change90dPct)} | ${m.volatilityScore}/100 (${m.volatility.volatilityGrade}) | ${mdCell(m.trendLabelPl)} |`
        );
      });
    } else {
      lines.push('_Brak wyraźnych wzrostów w bieżącym oknie czasowym._');
    }

    lines.push('', '## 🔻 Top Spadki & Okazje Zakupowe (Losers — 7d / 30d / 90d)', '');
    const losers = report.topLosers7d.length ? report.topLosers7d : report.topLosers30d;
    if (losers.length) {
      lines.push('| # | SKU | Model | Cena teraz | 7d | 30d | 90d | Volatility | Rekomendacja |');
      lines.push('|---:|---|---|---:|---:|---:|---:|---:|---|');
      losers.forEach((m, idx) => {
        lines.push(
          `| ${idx + 1} | \`${mdCell(m.sku)}\` | ${mdCell(m.title)} | **${Math.round(m.currentPricePln)} zł** | **${fmtPct(m.change7dPct)}** | ${fmtPct(m.change30dPct)} | ${fmtPct(m.change90dPct)} | ${m.volatilityScore}/100 (${m.volatility.volatilityGrade}) | ${mdCell(m.actionSignalPl)} |`
        );
      });
    } else {
      lines.push('_Brak istotnych spadków w bieżącym oknie czasowym._');
    }

    lines.push('', '## ⚡ Najwyższa Zmienność Rynkowa (Volatility Score 0–100)', '');
    if (report.mostVolatile.length) {
      lines.push('| SKU | Model | Volatility | CV % | Rozpiętość High–Low | Trend |');
      lines.push('|---|---|---:|---:|---:|---|');
      report.mostVolatile.slice(0, 8).forEach((m) => {
        lines.push(
          `| \`${mdCell(m.sku)}\` | ${mdCell(m.title)} | **${m.volatilityScore}/100** (${m.volatility.volatilityGrade}) | ${m.volatility.cvPct}% | ${m.volatility.rangePct}% | ${mdCell(m.trendLabelPl)} |`
        );
      });
    } else {
      lines.push('_Brak danych zmienności._');
    }

    if (report.dipBuyAlerts.length) {
      lines.push('', '## 🎯 Alerty Dip-Buy (Korekta w trendzie / głębszy dołek)', '');
      for (const d of report.dipBuyAlerts.slice(0, 6)) {
        lines.push(`- **\`${mdCell(d.sku)}\`** ${mdCell(d.title)} — teraz **${Math.round(d.currentPricePln)} zł** (7d: **${fmtPct(d.change7dPct)}**, 30d: ${fmtPct(d.change30dPct)}, Vol: ${d.volatilityScore}/100) → ${mdCell(d.actionSignalPl)}`);
      }
    }

    return `${lines.join('\n')}\n`;
  }

  /**
   * Formatuje raport „Weekly Market Movers” dla Telegrama (HTML, bezpieczny limit ≤ 4000 znaków).
   */
  function formatMoversTelegram(report) {
    const mo = report.marketOverview;
    const lines = [
      `📈 <b>PEREŁKI WEEKLY MARKET MOVERS — ${escapeHtml(report.reportDate)}</b>`,
      `Sentyment: <b>${escapeHtml(mo.marketSentimentPl)}</b>`,
      `Śr. 7d: <b>${escapeHtml(fmtPct(mo.avg7dPct))}</b> • 30d: <b>${escapeHtml(fmtPct(mo.avg30dPct))}</b> • Vol: <b>${mo.avgVolatilityScore}/100</b> (↑${mo.upCount} / →${mo.sidewaysCount} / ↓${mo.downCount})`,
      '',
      '🚀 <b>TOP WZROSTY (7d / 30d):</b>',
    ];

    const gainers = (report.topGainers7d.length ? report.topGainers7d : report.topGainers30d).slice(0, 6);
    if (gainers.length) {
      gainers.forEach((m, i) => {
        lines.push(
          `${i + 1}. <code>${escapeHtml(m.sku)}</code> <b>${escapeHtml(m.title)}</b>\n`
          + `   💰 ${Math.round(m.currentPricePln)} zł | 7d: <b>${escapeHtml(fmtPct(m.change7dPct))}</b> | 30d: ${escapeHtml(fmtPct(m.change30dPct))} | Vol: ${m.volatilityScore}/100`
        );
      });
    } else {
      lines.push('Brak wyraźnych wzrostów.');
    }

    lines.push('', '🔻 <b>TOP SPADKI / OKAZJE (7d / 30d):</b>');
    const losers = (report.topLosers7d.length ? report.topLosers7d : report.topLosers30d).slice(0, 6);
    if (losers.length) {
      losers.forEach((m, i) => {
        lines.push(
          `${i + 1}. <code>${escapeHtml(m.sku)}</code> <b>${escapeHtml(m.title)}</b>\n`
          + `   💸 ${Math.round(m.currentPricePln)} zł | 7d: <b>${escapeHtml(fmtPct(m.change7dPct))}</b> | 30d: ${escapeHtml(fmtPct(m.change30dPct))} | Vol: ${m.volatilityScore}/100`
        );
      });
    } else {
      lines.push('Brak większych spadków.');
    }

    if (report.mostVolatile.length) {
      lines.push('', '⚡ <b>NAJWYŻSZA ZMIENNOŚĆ:</b>');
      report.mostVolatile.slice(0, 4).forEach((m) => {
        lines.push(`• <code>${escapeHtml(m.sku)}</code> ${escapeHtml(m.title)} — Vol <b>${m.volatilityScore}/100</b> (${escapeHtml(m.volatility.volatilityGrade)})`);
      });
    }

    const full = lines.join('\n');
    return full.length > 4000 ? `${full.slice(0, 3980)}\n… (skrócono)` : full;
  }

  /**
   * Formatuje raport „Weekly Market Movers” jako Discord Webhook Embeds payload.
   */
  function formatMoversDiscord(report) {
    const mo = report.marketOverview;
    const gainers = (report.topGainers7d.length ? report.topGainers7d : report.topGainers30d).slice(0, 6);
    const losers = (report.topLosers7d.length ? report.topLosers7d : report.topLosers30d).slice(0, 6);

    const gainersText = gainers.length
      ? gainers.map((m, i) => `**${i + 1}.** \`${m.sku}\` **${m.title}** — ${Math.round(m.currentPricePln)} zł | 7d **${fmtPct(m.change7dPct)}** | 30d ${fmtPct(m.change30dPct)} | Vol ${m.volatilityScore}/100`).join('\n').slice(0, 1020)
      : 'Brak wzrostów w bieżącym oknie.';

    const losersText = losers.length
      ? losers.map((m, i) => `**${i + 1}.** \`${m.sku}\` **${m.title}** — ${Math.round(m.currentPricePln)} zł | 7d **${fmtPct(m.change7dPct)}** | 30d ${fmtPct(m.change30dPct)} | Vol ${m.volatilityScore}/100`).join('\n').slice(0, 1020)
      : 'Brak spadków w bieżącym oknie.';

    const volText = report.mostVolatile.length
      ? report.mostVolatile.slice(0, 5).map((m) => `• \`${m.sku}\` **${m.title}** — **${m.volatilityScore}/100** (${m.volatility.volatilityGrade}, zakres ${m.volatility.rangePct}%)`).join('\n').slice(0, 1020)
      : 'Brak danych zmienności.';

    const color = mo.marketSentiment === 'BULLISH' ? 0x10b981 : (mo.marketSentiment === 'BEARISH' ? 0xef4444 : 0x38bdf8);

    return {
      username: 'Perelki Market Movers',
      embeds: [
        {
          title: `📈 Perełki Weekly Market Movers — ${report.reportDate}`,
          color,
          description: `Sentyment: **${mo.marketSentimentPl}**\nŚr. 7d: **${fmtPct(mo.avg7dPct)}** | 30d: **${fmtPct(mo.avg30dPct)}** | Śr. Volatility: **${mo.avgVolatilityScore}/100** | SKU: **${report.totalSkusAnalyzed}**`,
          fields: [
            { name: '🚀 Top Wzrosty (Gainers)', value: gainersText, inline: false },
            { name: '🔻 Top Spadki / Okazje (Losers)', value: losersText, inline: false },
            { name: '⚡ Najwyższa Zmienność (Volatility)', value: volText, inline: false },
          ],
          footer: { text: 'Perelki Resell Engine Wave 8 • Weekly Market Movers (7d/30d/90d)' },
          timestamp: report.generatedAt,
        },
      ],
    };
  }

  /**
   * Wysyła raport na Telegram i/lub Discord z użyciem wyłącznie zmiennych środowiskowych (zero sekretów w kodzie).
   */
  async function sendMoversReport(report, env = process.env, { fetchFn = fetch } = {}) {
    const results = { telegram: { ok: false, skipped: true }, discord: { ok: false, skipped: true } };
    if (env && env.TELEGRAM_BOT_TOKEN && env.TELEGRAM_CHAT_ID) {
      const resp = await fetchFn(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          chat_id: env.TELEGRAM_CHAT_ID,
          text: formatMoversTelegram(report),
          parse_mode: 'HTML',
          disable_web_page_preview: true,
        }),
      });
      results.telegram = { ok: Boolean(resp && resp.ok), skipped: false, status: resp ? resp.status : 0 };
    }
    if (env && env.DISCORD_WEBHOOK_URL) {
      const resp = await fetchFn(env.DISCORD_WEBHOOK_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(formatMoversDiscord(report)),
      });
      results.discord = { ok: Boolean(resp && resp.ok), skipped: false, status: resp ? resp.status : 0 };
    }
    return results;
  }

  return {
    WINDOWS_DAYS,
    TREND_LABELS_PL,
    VOLATILITY_LABELS_PL,
    normalizePriceSeries,
    computeVolatilityScore,
    computeWindowStats,
    computeWeeklySlopePct,
    analyzeSkuSeries,
    buildWeeklyMoversReport,
    formatMoversMarkdown,
    formatMoversTelegram,
    formatMoversDiscord,
    sendMoversReport,
  };
});

// Tryb CLI:
// node scripts/market_movers.js --input data/sku_price_cache.json --format markdown|telegram|discord|json [--out report.md] [--send]
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const fs = require('node:fs');
  const path = require('node:path');
  const api = module.exports;
  let sniper = null;
  try { sniper = require('./sniper_alerts.js'); } catch { sniper = null; }

  (async () => {
    const args = process.argv.slice(2);
    if (args.includes('--help') || args.includes('-h')) {
      console.log(
        'Użycie: node scripts/market_movers.js [opcje]\n'
        + '  --input <path>   Plik JSON z historią cen (domyślnie: data/sku_price_cache.json)\n'
        + '  --format <fmt>   markdown | telegram | discord | json (domyślnie: markdown)\n'
        + '  --limit <n>      Liczba pozycji w sekcjach Top (domyślnie: 10)\n'
        + '  --min-obs <n>    Minimalna liczba obserwacji SKU (domyślnie: 2)\n'
        + '  --out <path>     Zapisz raport do pliku\n'
        + '  --env <path>     Plik .env (dla --send)\n'
        + '  --send           Wyślij raport na Telegram / Discord z credentiali w .env'
      );
      return;
    }
    const getArg = (flag, fallback = '') => {
      const i = args.indexOf(flag);
      return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
    };

    if (sniper && typeof sniper.loadEnvFile === 'function') {
      sniper.loadEnvFile(getArg('--env', '.env'));
    }

    const inputPath = getArg('--input', 'data/sku_price_cache.json');
    const format = getArg('--format', 'markdown').toLowerCase();
    const limit = Number(getArg('--limit', '10')) || 10;
    const minObs = Number(getArg('--min-obs', '2')) || 2;
    const outFile = getArg('--out', '');
    const doSend = args.includes('--send');

    const raw = fs.existsSync(inputPath) ? JSON.parse(fs.readFileSync(inputPath, 'utf8')) : {};
    const report = api.buildWeeklyMoversReport(raw, { limit, minObservations: minObs });

    let rendered = '';
    if (format === 'telegram') rendered = api.formatMoversTelegram(report);
    else if (format === 'discord') rendered = JSON.stringify(api.formatMoversDiscord(report), null, 2);
    else if (format === 'json') rendered = JSON.stringify(report, null, 2);
    else rendered = api.formatMoversMarkdown(report);

    if (outFile) {
      fs.mkdirSync(path.dirname(path.resolve(outFile)), { recursive: true });
      fs.writeFileSync(outFile, rendered, 'utf8');
    } else {
      process.stdout.write(`${rendered}\n`);
    }

    if (doSend) {
      const delivery = await api.sendMoversReport(report, process.env);
      process.stderr.write(`Movers delivery: ${JSON.stringify(delivery)}\n`);
    }
  })().catch((err) => {
    console.error(err.message || err);
    process.exit(1);
  });
}

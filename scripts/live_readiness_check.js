#!/usr/bin/env node
'use strict';

/**
 * Perelki Wave 7 — Live Readiness Switchboard (`scripts/live_readiness_check.js`).
 *
 * Jedna komenda (`npm run check:live-ready`) weryfikująca gotowość produkcyjną przed
 * pierwszym żywym skanem po mergu do `main`:
 *   1. `.env` & sekrety (Telegram / Discord / kursy FX / progi Sniper) — BEZ wypisywania wartości tokenów!
 *   2. Format wszystkich 33 sklepów w `config/stores.json` (warstwy, waluty, URL-e HTTPS, rateLimitMs).
 *   3. Progi i aktualny stan Per-Store Circuit Breakera (`scripts/circuit_breaker.js` + `data/circuit_breaker.json`).
 *   4. Integralność Top 150 Benchmarks (`data/resell_benchmarks.json`), cache SKU i `.gitignore`.
 *   5. Bezpieczny podgląd wiadomości alertu Sniper w trybie `--dry-run` (Telegram HTML + Discord Embed,
 *      ZERO zapytań sieciowych, ZERO modyfikacji `data/alert_history.json`).
 *   6. Jasny werdykt końcowy: `GO` / `GO_WITH_WARNINGS` / `NO-GO` + lista konkretnych działań.
 *
 * Pure Node.js 22 (zero zewnętrznych zależności npm, zero zakodowanych sekretów).
 */

const fs = require('node:fs');
const path = require('node:path');

const sniper = require('./sniper_alerts.js');
const cb = require('./circuit_breaker.js');

const ROOT = path.resolve(__dirname, '..');

const SUPPORTED_BRANDS = new Set(['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon']);
const VALID_LAYERS = new Set(['pl_retail', 'eu_retail', 'pl_resale']);
const VALID_CURRENCIES = new Set(['PLN', 'EUR', 'GBP', 'USD', 'CZK', 'SEK', 'DKK']);

const FX_BOUNDS = {
  FX_EUR_PLN: { min: 3.5, max: 6.0, defaultVal: 4.30 },
  FX_GBP_PLN: { min: 4.0, max: 7.0, defaultVal: 5.05 },
  FX_USD_PLN: { min: 3.0, max: 5.5, defaultVal: 4.00 },
  FX_CZK_PLN: { min: 0.12, max: 0.28, defaultVal: 0.17 },
  FX_SEK_PLN: { min: 0.28, max: 0.55, defaultVal: 0.39 },
  FX_DKK_PLN: { min: 0.45, max: 0.85, defaultVal: 0.58 },
};

const TELEGRAM_TOKEN_RX = /^\d{6,12}:[A-Za-z0-9_-]{20,}$/;
const TELEGRAM_CHAT_ID_RX = /^(?:-?\d{5,20}|@[A-Za-z0-9_]{4,})$/;
const DISCORD_WEBHOOK_RX = /^https:\/\/(?:(?:canary|ptb)\.)?discord(?:app)?\.com\/api\/webhooks\/\d{15,25}\/[A-Za-z0-9_-]{20,}$/;

const SAMPLE_DRY_RUN_DEAL = {
  sku: 'M2002RDA',
  styleCode: 'M2002RDA',
  brand: 'New Balance',
  model: '2002R Protection Pack Rain Cloud',
  title: 'New Balance 2002R Protection Pack Rain Cloud M2002RDA',
  source: 'bstn_eu',
  sourceName: 'BSTN (DE -> PL)',
  url: 'https://www.bstn.com/eu_pl/p/new-balance-m2002rda',
  buyPricePLN: 482,
  shippingPLN: 0,
  totalCostPLN: 482,
  marketMedianPLN: 810,
  resaleReferencePLN: 810,
  peerStoresCount: 4,
  netProfitPLN: 256,
  bestNetProfitPLN: 256,
  roiPct: 53.1,
  bestRoiPct: 53.1,
  bestPlatform: 'vinted',
  bestPlatformLabel: 'Vinted PL',
  grade: 'S',
  resellScore: 89,
  sizeTier: 'HOT',
  sizesEU: ['42', '42.5', '43', '44'],
  hotSizes: ['42', '42.5', '43', '44'],
  restockedHotSizes: ['42.5', '43'],
  priceDrop24hPct: 32,
  priceDrop24hPLN: 228,
  diffEventType: 'HOT_SIZE_RESTOCK',
  sniperTag: '🔥 RESTOCK HOT',
  sniperPriority: 'P0_CRITICAL',
  antiFakeVerdict: 'SAFE',
  antiFakeScore: 96,
  antiFakeBlocked: false,
  isRisky: false,
};

function maskPresence(val) {
  const s = String(val || '').trim();
  if (!s) return 'UNSET';
  return `SET (masked, len=${s.length})`;
}

function loadMergedEnv(envPath, baseEnv = process.env) {
  const fileExists = Boolean(envPath && fs.existsSync(envPath));
  const fromFile = fileExists ? sniper.parseEnvText(fs.readFileSync(envPath, 'utf8')) : {};
  const merged = { ...fromFile };
  for (const [k, v] of Object.entries(baseEnv || {})) {
    if (v !== undefined && v !== '') {
      merged[k] = v;
    }
  }
  return { fileExists, fromFileKeys: Object.keys(fromFile), env: merged };
}

/**
 * 1. Walidacja `.env`, kanałów alertów (Telegram/Discord), kursów FX i progów Sniper.
 */
function checkEnvReadiness({ envPath = path.join(ROOT, '.env'), baseEnv = process.env } = {}) {
  const { fileExists, env } = loadMergedEnv(envPath, baseEnv);
  const errors = [];
  const warnings = [];
  const details = {};

  if (!fileExists) {
    warnings.push(`Brak pliku ${path.relative(ROOT, envPath) || '.env'} — użyto zmiennych środowiskowych i wartości domyślnych (skopiuj .env.example → .env).`);
  }

  // Telegram
  const tgToken = String(env.TELEGRAM_BOT_TOKEN || '').trim();
  const tgChat = String(env.TELEGRAM_CHAT_ID || '').trim();
  let telegramState = 'disabled';
  if (tgToken && tgChat) {
    if (!TELEGRAM_TOKEN_RX.test(tgToken)) {
      errors.push('TELEGRAM_BOT_TOKEN ma niepoprawny format (oczekiwano `<digits>:<alphanumeric>` z @BotFather).');
      telegramState = 'invalid';
    } else if (!TELEGRAM_CHAT_ID_RX.test(tgChat)) {
      errors.push('TELEGRAM_CHAT_ID ma niepoprawny format (oczekiwano ID liczbowego lub `@nazwa_kanalu`).');
      telegramState = 'invalid';
    } else {
      telegramState = 'ready';
    }
  } else if (tgToken || tgChat) {
    errors.push('Telegram częściowo skonfigurowany — wymagane są OBA pola: TELEGRAM_BOT_TOKEN i TELEGRAM_CHAT_ID.');
    telegramState = 'partial';
  }

  // Discord
  const discordUrl = String(env.DISCORD_WEBHOOK_URL || '').trim();
  let discordState = 'disabled';
  if (discordUrl) {
    if (!DISCORD_WEBHOOK_RX.test(discordUrl)) {
      errors.push('DISCORD_WEBHOOK_URL ma niepoprawny format (oczekiwano `https://discord.com/api/webhooks/<id>/<token>`).');
      discordState = 'invalid';
    } else {
      discordState = 'ready';
    }
  }

  const activeChannels = [
    ...(telegramState === 'ready' ? ['Telegram'] : []),
    ...(discordState === 'ready' ? ['Discord'] : []),
  ];
  if (activeChannels.length === 0 && errors.length === 0) {
    warnings.push('Żaden kanał live-alertów (Telegram/Discord) nie jest skonfigurowany — skaner i dashboard zadziałają, ale Sniper nie wyśle powiadomień.');
  }

  // Kursy walut FX
  const fxSummary = {};
  for (const [key, bounds] of Object.entries(FX_BOUNDS)) {
    const raw = env[key];
    if (raw === undefined || raw === '') {
      fxSummary[key] = { value: bounds.defaultVal, source: 'default', ok: true };
      continue;
    }
    const parsed = Number(String(raw).replace(',', '.'));
    if (!Number.isFinite(parsed) || parsed < bounds.min || parsed > bounds.max) {
      errors.push(`${key}=${raw} poza bezpiecznym zakresem [${bounds.min}, ${bounds.max}] (sprawdź separator dziesiętny!).`);
      fxSummary[key] = { value: raw, source: 'env', ok: false };
    } else {
      fxSummary[key] = { value: parsed, source: 'env', ok: true };
    }
  }

  // Progi Sniper
  const numericChecks = [
    ['SNIPER_MIN_PROFIT_PLN', 0, 5000, 100],
    ['SNIPER_MIN_ROI_PCT', 0, 500, 25],
    ['SNIPER_MIN_RESELL_SCORE', 0, 100, 65],
    ['SNIPER_COOLDOWN_MINUTES', 0, 10080, 360],
    ['SNIPER_PRICE_DROP_REALERT_PCT', 1, 90, 10],
  ];
  const thresholds = {};
  for (const [key, min, max, fallback] of numericChecks) {
    const raw = env[key];
    if (raw === undefined || raw === '') {
      thresholds[key] = fallback;
      continue;
    }
    const v = Number(String(raw).replace(',', '.'));
    if (!Number.isFinite(v) || v < min || v > max) {
      errors.push(`${key}=${raw} poza dozwolonym zakresem [${min}, ${max}].`);
    } else {
      thresholds[key] = v;
    }
  }

  // Enabled brands
  const rawBrands = String(env.ENABLED_BRANDS || '').trim();
  const enabledBrands = rawBrands
    ? rawBrands.split(',').map((b) => b.trim()).filter(Boolean)
    : Array.from(SUPPORTED_BRANDS);
  const unknownBrands = enabledBrands.filter((b) => !SUPPORTED_BRANDS.has(b));
  if (unknownBrands.length) {
    warnings.push(`Nieznane marki w ENABLED_BRANDS: ${unknownBrands.join(', ')} (obsługiwane: ${Array.from(SUPPORTED_BRANDS).join(', ')}).`);
  }

  details.envFileExists = fileExists;
  details.telegram = { state: telegramState, token: maskPresence(tgToken), chatId: maskPresence(tgChat) };
  details.discord = { state: discordState, webhook: maskPresence(discordUrl) };
  details.activeAlertChannels = activeChannels;
  details.fxRates = fxSummary;
  details.thresholds = thresholds;
  details.enabledBrands = enabledBrands;

  const status = errors.length > 0 ? 'FAIL' : (warnings.length > 0 ? 'WARN' : 'PASS');
  return { id: 'env', name: 'Zmienne .env, kanały alertów & kursy FX', status, errors, warnings, details, resolvedEnv: env };
}

/**
 * 2. Walidacja konfiguracji wszystkich 33 sklepów (`config/stores.json`).
 */
function checkStoresConfig({ configPath = path.join(ROOT, 'config', 'stores.json'), expectedCount = 43 } = {}) {
  const errors = [];
  const warnings = [];
  if (!fs.existsSync(configPath)) {
    return {
      id: 'stores',
      name: 'Konfiguracja 43 sklepów (config/stores.json)',
      status: 'FAIL',
      errors: [`Brak pliku konfiguracji sklepów: ${configPath}`],
      warnings,
      details: { total: 0 },
    };
  }

  let parsed;
  try {
    parsed = JSON.parse(fs.readFileSync(configPath, 'utf8'));
  } catch (err) {
    return {
      id: 'stores',
      name: 'Konfiguracja 43 sklepów (config/stores.json)',
      status: 'FAIL',
      errors: [`Niepoprawny JSON w ${configPath}: ${err.message}`],
      warnings,
      details: { total: 0 },
    };
  }

  const stores = Array.isArray(parsed.stores) ? parsed.stores : [];
  if (stores.length !== expectedCount) {
    errors.push(`Oczekiwano dokładnie ${expectedCount} sklepów w config/stores.json, znaleziono ${stores.length}.`);
  }

  const seenIds = new Set();
  const layers = { pl_retail: 0, eu_retail: 0, pl_resale: 0 };
  let enabledCount = 0;

  for (const s of stores) {
    const sid = String(s && s.id || '').trim();
    if (!sid) {
      errors.push('Wykryto sklep bez pola `id`.');
      continue;
    }
    if (seenIds.has(sid)) {
      errors.push(`Duplikat store id: ${sid}`);
    }
    seenIds.add(sid);

    if (!s.name) errors.push(`Sklep ${sid}: brak nazwy (name).`);
    if (!s.adapter) errors.push(`Sklep ${sid}: brak pola adapter.`);
    if (!s.extraction) errors.push(`Sklep ${sid}: brak pola extraction.`);
    if (!VALID_LAYERS.has(s.layer)) {
      errors.push(`Sklep ${sid}: nieznana warstwa "${s.layer}".`);
    } else {
      layers[s.layer] += 1;
    }
    if (!VALID_CURRENCIES.has(s.currency)) {
      errors.push(`Sklep ${sid}: nieznana waluta "${s.currency}".`);
    }
    if (!Number.isFinite(Number(s.rateLimitMs)) || Number(s.rateLimitMs) <= 0) {
      errors.push(`Sklep ${sid}: niepoprawne rateLimitMs=${s.rateLimitMs}.`);
    }
    if (!Number.isFinite(Number(s.shippingCost)) || Number(s.shippingCost) < 0) {
      errors.push(`Sklep ${sid}: niepoprawne shippingCost=${s.shippingCost}.`);
    }
    const urls = Array.isArray(s.urls) ? s.urls : [];
    if (urls.length === 0 || urls.some((u) => !/^https:\/\//i.test(String(u)))) {
      errors.push(`Sklep ${sid}: brak poprawnych adresów https:// w polu urls.`);
    }
    if (s.enabled !== false) enabledCount += 1;
  }

  if (enabledCount === 0 && stores.length > 0) {
    errors.push('Wszystkie sklepy w config/stores.json są wyłączone (enabled=false).');
  } else if (enabledCount < stores.length) {
    warnings.push(`${stores.length - enabledCount} z ${stores.length} sklepów jest ręcznie wyłączonych (enabled=false).`);
  }

  const status = errors.length > 0 ? 'FAIL' : (warnings.length > 0 ? 'WARN' : 'PASS');
  return {
    id: 'stores',
    name: 'Konfiguracja 43 sklepów (config/stores.json)',
    status,
    errors,
    warnings,
    details: { total: stores.length, enabled: enabledCount, layers, storeIds: Array.from(seenIds) },
  };
}

/**
 * 3. Walidacja progów i stanu Per-Store Circuit Breakera.
 */
function checkCircuitBreakerReadiness({
  cbPath = path.join(ROOT, 'data', 'circuit_breaker.json'),
  totalConfigured = 43,
} = {}) {
  const errors = [];
  const warnings = [];
  const cfg = cb.DEFAULT_CONFIG;

  // Walidacja progów i backoffu
  for (const key of ['http_403', 'http_429', 'timeout', 'zero_offers', 'default']) {
    const th = Number(cfg.thresholds[key]);
    const cd = Number(cfg.baseCooldownMinutes[key]);
    if (!Number.isInteger(th) || th < 1 || th > 20) {
      errors.push(`Circuit Breaker: niepoprawny próg thresholds.${key}=${th}.`);
    }
    if (!Number.isFinite(cd) || cd < 5 || cd > cfg.maxCooldownMinutes) {
      errors.push(`Circuit Breaker: niepoprawny cooldown baseCooldownMinutes.${key}=${cd}.`);
    }
  }
  if (!(cfg.backoffMultiplier >= 1 && cfg.maxCooldownMinutes >= 60)) {
    errors.push('Circuit Breaker: niepoprawna konfiguracja backoffMultiplier / maxCooldownMinutes.');
  }
  if (!(cfg.massOutageRatio > 0 && cfg.massOutageRatio <= 1)) {
    errors.push(`Circuit Breaker: niepoprawny massOutageRatio=${cfg.massOutageRatio}.`);
  }

  let stateFileExists = false;
  let summary = { open: 0, halfOpen: 0, closed: totalConfigured, openStores: [], massOutageDetected: false };
  if (cbPath && fs.existsSync(cbPath)) {
    stateFileExists = true;
    try {
      // Zweryfikuj czystość JSON przed wczytaniem przez CircuitBreakerStore
      JSON.parse(fs.readFileSync(cbPath, 'utf8'));
      const store = new cb.CircuitBreakerStore(cbPath);
      summary = store.summary({ totalConfigured });
      if (summary.massOutageDetected) {
        errors.push(`Circuit Breaker wykrył masową awarię (${summary.open}/${totalConfigured} sklepów w cooldownie >= ${Math.round(cfg.massOutageRatio * 100)}%) — sprawdź sieć lub uruchom \`npm run circuit:reset -- --all\`.`);
      } else if (summary.open > 0) {
        warnings.push(`${summary.open} sklep(ów) aktualnie w cooldownie Circuit Breakera (${summary.openStores.map((s) => `${s.storeId}:${s.remainingMin}m`).join(', ')}). Pozostałe ${totalConfigured - summary.open} sklepy skanują się normalnie.`);
      }
    } catch (err) {
      errors.push(`Uszkodzony plik stanu Circuit Breakera (${cbPath}): ${err.message}`);
    }
  }

  const status = errors.length > 0 ? 'FAIL' : (warnings.length > 0 ? 'WARN' : 'PASS');
  return {
    id: 'circuit_breaker',
    name: 'Progi i stan Per-Store Circuit Breakera',
    status,
    errors,
    warnings,
    details: {
      stateFileExists,
      thresholds: cfg.thresholds,
      baseCooldownMinutes: cfg.baseCooldownMinutes,
      maxCooldownMinutes: cfg.maxCooldownMinutes,
      massOutageRatio: cfg.massOutageRatio,
      open: summary.open,
      halfOpen: summary.halfOpen,
      closed: summary.closed,
      massOutageDetected: Boolean(summary.massOutageDetected),
    },
  };
}

/**
 * 4. Integralność Top 150 Benchmarks, cache SKU oraz ochrony `.gitignore`.
 */
function checkCoreDataReadiness({
  benchmarksPath = path.join(ROOT, 'data', 'resell_benchmarks.json'),
  skuCachePath = path.join(ROOT, 'data', 'sku_price_cache.json'),
  gitignorePath = path.join(ROOT, '.gitignore'),
} = {}) {
  const errors = [];
  const warnings = [];
  let benchmarkCount = 0;
  let skuCacheEntries = 0;

  try {
    const raw = JSON.parse(fs.readFileSync(benchmarksPath, 'utf8'));
    const models = Array.isArray(raw.models) ? raw.models : [];
    benchmarkCount = models.length;
    if (benchmarkCount < 150) {
      errors.push(`Oczekiwano >= 150 modeli w resell_benchmarks.json, znaleziono ${benchmarkCount}.`);
    }
  } catch (err) {
    errors.push(`Błąd odczytu Top 150 Benchmarks (${benchmarksPath}): ${err.message}`);
  }

  if (fs.existsSync(skuCachePath)) {
    try {
      const cache = JSON.parse(fs.readFileSync(skuCachePath, 'utf8'));
      skuCacheEntries = Object.keys(cache.skus || cache.entries || cache || {}).length;
    } catch (err) {
      errors.push(`Uszkodzony plik SKU cache (${skuCachePath}): ${err.message}`);
    }
  } else {
    warnings.push('Brak pliku data/sku_price_cache.json (zostanie utworzony automatycznie przy pierwszym skanie).');
  }

  if (fs.existsSync(gitignorePath)) {
    const gi = fs.readFileSync(gitignorePath, 'utf8');
    for (const mustIgnore of ['.env', 'data/circuit_breaker.json']) {
      if (!gi.includes(mustIgnore)) {
        errors.push(`.gitignore nie chroni pliku ${mustIgnore} — ryzyko wypchnięcia sekretów/stanu na publiczne repo!`);
      }
    }
  } else {
    errors.push(`Brak pliku .gitignore (${gitignorePath}) — ryzyko wypchnięcia .env i plików stanu na publiczne repo!`);
  }

  const status = errors.length > 0 ? 'FAIL' : (warnings.length > 0 ? 'WARN' : 'PASS');
  return {
    id: 'core_data',
    name: 'Top 150 Benchmarks, SKU Cache & ochrona .gitignore',
    status,
    errors,
    warnings,
    details: { benchmarkCount, skuCacheEntries },
  };
}

/**
 * 5. Podgląd wiadomości alertu Sniper w trybie `--dry-run` (ZERO wysyłki sieciowej).
 */
async function generateSniperDryRunPreview({
  dealsPath = path.join(ROOT, 'data', 'multistore_deals.json'),
  resolvedEnv = process.env,
} = {}) {
  const errors = [];
  const warnings = [];
  let deals = [];
  let syntheticSample = false;

  if (dealsPath && fs.existsSync(dealsPath)) {
    try {
      const raw = JSON.parse(fs.readFileSync(dealsPath, 'utf8'));
      deals = Array.isArray(raw) ? raw : (raw.arbitrage || raw.deals || raw.offers || []);
    } catch (err) {
      warnings.push(`Nie udało się wczytać ${dealsPath} (${err.message}) — wygenerowano podgląd na próbnej okazji.`);
    }
  }

  if (!deals.length) {
    deals = [SAMPLE_DRY_RUN_DEAL];
    syntheticSample = true;
  }

  const alertCfg = sniper.resolveAlertConfig(resolvedEnv, {
    historyFile: path.join(ROOT, '.tmp_nonexistent_readiness_history.json'),
  });

  // Bezpieczny dry-run z izolowaną, pustą ścieżką historii (nie wykonuje sieci ani zapisu na dysk)
  let dryRunResult;
  try {
    dryRunResult = await sniper.dispatchAlerts(deals, alertCfg, { dryRun: true });
  } catch (err) {
    errors.push(`Błąd generatora dry-run Sniper Alerts: ${err.message}`);
    return {
      id: 'sniper_dry_run',
      name: 'Podgląd alertu Sniper (--dry-run)',
      status: 'FAIL',
      errors,
      warnings,
      details: { syntheticSample },
    };
  }

  const firstSent = dryRunResult.sent && dryRunResult.sent[0] ? dryRunResult.sent[0] : null;
  const previewDeal = firstSent
    ? (deals.find((d) => (d.sku || d.styleCode) === firstSent.sku) || deals[0])
    : SAMPLE_DRY_RUN_DEAL;

  const telegramPreview = (firstSent && firstSent.telegramPreview)
    || sniper.formatTelegramMessage(previewDeal, { priceDropPct: Number(previewDeal.priceDrop24hPct || 0) });
  const discordPreview = (firstSent && firstSent.discordPreview)
    || sniper.formatDiscordPayload(previewDeal, { priceDropPct: Number(previewDeal.priceDrop24hPct || 0) });

  if (!telegramPreview || !discordPreview || !Array.isArray(discordPreview.embeds) || !discordPreview.embeds.length) {
    errors.push('Nie udało się wyrenderować podglądu Telegram/Discord dla alertu Sniper.');
  }

  const status = errors.length > 0 ? 'FAIL' : (warnings.length > 0 ? 'WARN' : 'PASS');
  return {
    id: 'sniper_dry_run',
    name: 'Podgląd alertu Sniper (--dry-run)',
    status,
    errors,
    warnings,
    details: {
      dryRun: true,
      syntheticSample,
      dealsEvaluated: deals.length,
      matchedThresholds: dryRunResult.matchedThresholds || 0,
      previewSku: previewDeal.sku || previewDeal.styleCode || '',
      channelsPlanned: firstSent ? firstSent.channels : ['dry_run'],
      telegramHtml: telegramPreview,
      discordEmbed: discordPreview.embeds ? discordPreview.embeds[0] : null,
    },
  };
}

/**
 * Główny silnik Live Readiness Switchboard.
 */
async function runLiveReadinessCheck(options = {}) {
  const {
    envPath = path.join(ROOT, '.env'),
    baseEnv = process.env,
    configPath = path.join(ROOT, 'config', 'stores.json'),
    cbPath = path.join(ROOT, 'data', 'circuit_breaker.json'),
    benchmarksPath = path.join(ROOT, 'data', 'resell_benchmarks.json'),
    skuCachePath = path.join(ROOT, 'data', 'sku_price_cache.json'),
    gitignorePath = path.join(ROOT, '.gitignore'),
    dealsPath = path.join(ROOT, 'data', 'multistore_deals.json'),
    strict = false,
  } = options;

  const envCheck = checkEnvReadiness({ envPath, baseEnv });
  const storesCheck = checkStoresConfig({ configPath });
  const cbCheck = checkCircuitBreakerReadiness({ cbPath, totalConfigured: storesCheck.details.total || 43 });
  const dataCheck = checkCoreDataReadiness({ benchmarksPath, skuCachePath, gitignorePath });
  const sniperCheck = await generateSniperDryRunPreview({ dealsPath, resolvedEnv: envCheck.resolvedEnv });

  // Usuń surowe `resolvedEnv` z obiektu wyjściowego (ochrona przed przypadkowym serializowaniem sekretów!)
  const safeEnvCheck = {
    id: envCheck.id,
    name: envCheck.name,
    status: envCheck.status,
    errors: envCheck.errors,
    warnings: envCheck.warnings,
    details: envCheck.details,
  };

  const checks = [safeEnvCheck, storesCheck, cbCheck, dataCheck, sniperCheck];
  const failCount = checks.filter((c) => c.status === 'FAIL').length;
  const warnCount = checks.filter((c) => c.status === 'WARN').length;
  const passCount = checks.filter((c) => c.status === 'PASS').length;

  let verdict = 'GO';
  let verdictLabelPl = '🟢 GO — SYSTEM W PEŁNI GOTOWY DO ŻYWEGO SKANU I ALERTÓW';
  if (failCount > 0 || (strict && warnCount > 0)) {
    verdict = 'NO-GO';
    verdictLabelPl = failCount > 0
      ? '🔴 NO-GO — NAPRAW KRYTYCZNE BŁĘDY PRZED URUCHOMIENIEM SKANU'
      : '🔴 NO-GO (TRYB STRICT) — UZUPEŁNIJ OSTRZEŻENIA PRZED STARTEM LIVE';
  } else if (warnCount > 0) {
    verdict = 'GO_WITH_WARNINGS';
    verdictLabelPl = '🟡 GO (Z OSTRZEŻENIAMI) — SKANER GOTOWY; SPRAWDŹ OPCJONALNE KANAŁY ALERTÓW';
  }

  const actionItems = [];
  for (const c of checks) {
    for (const e of c.errors) actionItems.push(`[BLOKER] ${e}`);
    for (const w of c.warnings) actionItems.push(`[UWAGA] ${w}`);
  }

  return {
    version: '7.0.0',
    checkedAt: new Date().toISOString(),
    strict: Boolean(strict),
    verdict,
    go: verdict === 'GO' || verdict === 'GO_WITH_WARNINGS',
    verdictLabelPl,
    summary: { pass: passCount, warn: warnCount, fail: failCount, total: checks.length },
    checks,
    actionItems,
  };
}

function formatReadinessReport(report) {
  const icon = (st) => (st === 'PASS' ? '✅' : (st === 'WARN' ? '⚠️' : '❌'));
  const lines = [
    '==============================================================================',
    '🚦 PEREŁKI LIVE READINESS SWITCHBOARD (v7 — Pre-Flight GO / NO-GO)',
    '==============================================================================',
    `Werdykt: ${report.verdictLabelPl}`,
    `Wynik bramek: ✅ ${report.summary.pass} PASS | ⚠️ ${report.summary.warn} WARN | ❌ ${report.summary.fail} FAIL`,
    '',
  ];

  for (const c of report.checks) {
    lines.push(`${icon(c.status)} [${c.status}] ${c.name}`);
    if (c.id === 'env') {
      lines.push(`   • .env: ${c.details.envFileExists ? 'wykryty' : 'brak (użyto defaults/env)'} | Telegram: ${c.details.telegram.state} (${c.details.telegram.token}) | Discord: ${c.details.discord.state} (${c.details.discord.webhook})`);
      lines.push(`   • Kursy FX: EUR=${c.details.fxRates.FX_EUR_PLN.value} | GBP=${c.details.fxRates.FX_GBP_PLN.value} | USD=${c.details.fxRates.FX_USD_PLN.value}`);
      lines.push(`   • Progi Sniper: minProfit=${c.details.thresholds.SNIPER_MIN_PROFIT_PLN} zł | minROI=${c.details.thresholds.SNIPER_MIN_ROI_PCT}% | minScore=${c.details.thresholds.SNIPER_MIN_RESELL_SCORE} | cooldown=${c.details.thresholds.SNIPER_COOLDOWN_MINUTES}m`);
    } else if (c.id === 'stores') {
      const l = c.details.layers || {};
      lines.push(`   • Sklepy: ${c.details.total} skonfigurowanych / ${c.details.enabled} aktywnych (PL retail=${l.pl_retail || 0}, EU→PL=${l.eu_retail || 0}, PL resale=${l.pl_resale || 0})`);
    } else if (c.id === 'circuit_breaker') {
      lines.push(`   • Progi trip: 403=${c.details.thresholds.http_403} (${c.details.baseCooldownMinutes.http_403}m) | 429=${c.details.thresholds.http_429} (${c.details.baseCooldownMinutes.http_429}m) | timeout=${c.details.thresholds.timeout} (${c.details.baseCooldownMinutes.timeout}m) | 0-ofert=${c.details.thresholds.zero_offers} (${c.details.baseCooldownMinutes.zero_offers}m) | max=${c.details.maxCooldownMinutes}m`);
      lines.push(`   • Stan live: 🟢 ${c.details.closed} CLOSED | 🔄 ${c.details.halfOpen} HALF_OPEN | ⏸ ${c.details.open} OPEN`);
    } else if (c.id === 'core_data') {
      lines.push(`   • Top Benchmarks: ${c.details.benchmarkCount} modeli | SKU Cache: ${c.details.skuCacheEntries} wpisów`);
    } else if (c.id === 'sniper_dry_run') {
      lines.push(`   • Tryb: DRY-RUN (0 zapytań sieciowych) | Źródło: ${c.details.syntheticSample ? 'próbna okazja demonstracyjna' : 'data/multistore_deals.json'} | SKU: ${c.details.previewSku}`);
    }
    for (const e of c.errors) lines.push(`   ❌ ${e}`);
    for (const w of c.warnings) lines.push(`   ⚠️  ${w}`);
  }

  const sniperCheck = report.checks.find((c) => c.id === 'sniper_dry_run');
  if (sniperCheck && sniperCheck.details && sniperCheck.details.telegramHtml) {
    lines.push('');
    lines.push('--- 📨 Podgląd alertu Sniper (--dry-run, Telegram HTML) ---------------------');
    lines.push(sniperCheck.details.telegramHtml);
    lines.push('------------------------------------------------------------------------------');
  }

  if (report.actionItems.length) {
    lines.push('');
    lines.push('📋 Lista kontrolna przed uruchomieniem live:');
    for (const item of report.actionItems) {
      lines.push(`   - ${item}`);
    }
  }
  return lines.join('\n');
}

function getArg(args, flag, fallback = '') {
  const i = args.indexOf(flag);
  return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
}

if (require.main === module) {
  const args = process.argv.slice(2);
  if (args.includes('--help') || args.includes('-h')) {
    console.log(
      'Perełki Live Readiness Switchboard (v7)\n'
      + 'Użycie: node scripts/live_readiness_check.js [opcje]\n\n'
      + 'Opcje:\n'
      + '  --env <plik>        Ścieżka do pliku .env (domyślnie .env)\n'
      + '  --config <plik>     Ścieżka do config/stores.json\n'
      + '  --cb <plik>         Ścieżka do data/circuit_breaker.json\n'
      + '  --deals <plik>      Ścieżka do data/multistore_deals.json dla podglądu dry-run\n'
      + '  --strict            Traktuj ostrzeżenia (np. brak kanałów alertów) jako NO-GO\n'
      + '  --json              Wypisz wynik jako czysty JSON\n',
    );
    process.exit(0);
  }

  const opts = {
    envPath: path.resolve(ROOT, getArg(args, '--env', '.env')),
    configPath: path.resolve(ROOT, getArg(args, '--config', 'config/stores.json')),
    cbPath: path.resolve(ROOT, getArg(args, '--cb', 'data/circuit_breaker.json')),
    dealsPath: path.resolve(ROOT, getArg(args, '--deals', 'data/multistore_deals.json')),
    strict: args.includes('--strict'),
  };

  runLiveReadinessCheck(opts)
    .then((report) => {
      if (args.includes('--json')) {
        process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
      } else {
        process.stdout.write(`${formatReadinessReport(report)}\n`);
      }
      process.exit(report.verdict === 'NO-GO' ? 1 : 0);
    })
    .catch((err) => {
      console.error(`Live Readiness Check failed: ${err.message}`);
      process.exit(1);
    });
}

module.exports = {
  SUPPORTED_BRANDS,
  FX_BOUNDS,
  SAMPLE_DRY_RUN_DEAL,
  maskPresence,
  checkEnvReadiness,
  checkStoresConfig,
  checkCircuitBreakerReadiness,
  checkCoreDataReadiness,
  generateSniperDryRunPreview,
  runLiveReadinessCheck,
  formatReadinessReport,
};

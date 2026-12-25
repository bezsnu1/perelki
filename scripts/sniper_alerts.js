#!/usr/bin/env node
'use strict';

/**
 * Perelki Multi-Store Resell v2 — Real-Time Sniper Alerts (Telegram Bot + Discord Webhook).
 *
 * Security:
 *   - ZERO hardcoded tokens, chat IDs, or webhook URLs.
 *   - Reads secrets strictly from process.env or local `.env` (gitignored).
 *
 * Features:
 *   - Filters deals by minimum net profit PLN, minimum ROI %, HOT EU/apparel sizes, and enabled brands.
 *   - Deduplication + cooldown persisted atomically in `data/alert_history.json`
 *     with automatic re-alerting when price drops by >= SNIPER_PRICE_DROP_REALERT_PCT%.
 *   - 1-click SKU lookup links for StockX, Vinted PL, GOAT, and Klekt.
 *   - Zero external npm dependencies (uses Node.js 22 native fetch).
 */

const fs = require('node:fs');
const path = require('node:path');

const DEFAULT_HOT_SIZES = new Set([
  '41', '41 1/3', '41.5', '42', '42.5', '42 2/3',
  '43', '43 1/3', '43.5', '44', '44.5', '44 2/3', '45', '45 1/3',
  'M', 'L', 'XL',
]);

const DEFAULT_CONFIG = {
  minProfitPLN: 100,
  minRoiPct: 25,
  minResellScore: 0,
  requireHotSize: true,
  allowRisky: false,
  cooldownMinutes: 360,
  priceDropRealertPct: 10,
  historyFile: 'data/alert_history.json',
  enabledBrands: ['Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'],
};

/**
 * Safely parse a `.env` file without mutating existing process.env keys.
 */
function parseEnvText(content) {
  const out = {};
  for (const rawLine of String(content || '').split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const eqIdx = line.indexOf('=');
    if (eqIdx <= 0) continue;
    const key = line.slice(0, eqIdx).trim();
    let val = line.slice(eqIdx + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    out[key] = val;
  }
  return out;
}

function loadEnvFile(envPath = '.env', targetEnv = process.env) {
  if (!envPath || !fs.existsSync(envPath)) return {};
  const parsed = parseEnvText(fs.readFileSync(envPath, 'utf8'));
  for (const [k, v] of Object.entries(parsed)) {
    if (targetEnv[k] === undefined || targetEnv[k] === '') {
      targetEnv[k] = v;
    }
  }
  return parsed;
}

function resolveAlertConfig(env = process.env, overrides = {}) {
  const num = (val, fallback) => {
    if (val === undefined || val === null || val === '') return fallback;
    const n = Number(String(val).replace(',', '.'));
    return Number.isFinite(n) ? n : fallback;
  };
  const bool = (val, fallback) => {
    if (val === undefined || val === null || val === '') return fallback;
    const s = String(val).trim().toLowerCase();
    if (['1', 'true', 'yes', 'on'].includes(s)) return true;
    if (['0', 'false', 'no', 'off'].includes(s)) return false;
    return fallback;
  };
  const brands = env.ENABLED_BRANDS
    ? env.ENABLED_BRANDS.split(',').map(s => s.trim()).filter(Boolean)
    : DEFAULT_CONFIG.enabledBrands;

  return {
    telegramBotToken: env.TELEGRAM_BOT_TOKEN || '',
    telegramChatId: env.TELEGRAM_CHAT_ID || '',
    discordWebhookUrl: env.DISCORD_WEBHOOK_URL || '',
    minProfitPLN: num(env.SNIPER_MIN_PROFIT_PLN, DEFAULT_CONFIG.minProfitPLN),
    minRoiPct: num(env.SNIPER_MIN_ROI_PCT, DEFAULT_CONFIG.minRoiPct),
    minResellScore: num(env.SNIPER_MIN_RESELL_SCORE, DEFAULT_CONFIG.minResellScore),
    requireHotSize: bool(env.SNIPER_REQUIRE_HOT_SIZE, DEFAULT_CONFIG.requireHotSize),
    allowRisky: bool(env.SNIPER_ALLOW_RISKY, DEFAULT_CONFIG.allowRisky),
    cooldownMinutes: num(env.SNIPER_COOLDOWN_MINUTES, DEFAULT_CONFIG.cooldownMinutes),
    priceDropRealertPct: num(env.SNIPER_PRICE_DROP_REALERT_PCT, DEFAULT_CONFIG.priceDropRealertPct),
    historyFile: env.SNIPER_HISTORY_FILE || DEFAULT_CONFIG.historyFile,
    enabledBrands: brands,
    ...overrides,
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

function escapeHtml(raw) {
  return String(raw ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function getHotSizes(deal) {
  if (Array.isArray(deal.restockedHotSizes) && deal.restockedHotSizes.length) {
    const base = Array.isArray(deal.hotSizes) ? deal.hotSizes.map(String) : [];
    return [...new Set([...deal.restockedHotSizes.map(String), ...base])];
  }
  if (Array.isArray(deal.hotSizes) && deal.hotSizes.length) {
    return deal.hotSizes.map(String);
  }
  const sizes = Array.isArray(deal.sizesEU) ? deal.sizesEU : [];
  return sizes.map(String).filter(s => DEFAULT_HOT_SIZES.has(s));
}

function dealKey(deal) {
  const sku = String(deal.sku || deal.styleCode || '').trim().toUpperCase();
  const src = String(deal.source || 'unknown').trim().toLowerCase();
  if (sku) return `${sku}|${src}`;
  return `${src}|${String(deal.url || deal.title || '').trim().toLowerCase()}`;
}

/**
 * Merge standard arbitrage deals with `price_diff_tracker.js` sniperQueue / events,
 * deduplicating by `SKU|source` while always preserving Anti-Fake safety fields.
 */
function mergeDealsWithPriceDiff(deals = [], priceDiff = null) {
  const merged = new Map();
  for (const d of (Array.isArray(deals) ? deals : [])) {
    if (!d || typeof d !== 'object') continue;
    merged.set(dealKey(d), { ...d });
  }
  const queue = Array.isArray(priceDiff)
    ? priceDiff
    : (priceDiff && Array.isArray(priceDiff.sniperQueue) ? priceDiff.sniperQueue : []);

  for (const q of queue) {
    if (!q || typeof q !== 'object') continue;
    const k = dealKey(q);
    const existing = merged.get(k);
    if (existing) {
      merged.set(k, {
        ...existing,
        diffEventType: q.diffEventType || existing.diffEventType || '',
        diffEventTypes: q.diffEventTypes || existing.diffEventTypes || [],
        sniperPriority: q.sniperPriority || existing.sniperPriority || '',
        sniperTag: q.sniperTag || existing.sniperTag || '',
        priceDrop24hPct: Number(q.priceDrop24hPct || existing.priceDrop24hPct || 0),
        priceDrop24hPLN: Number(q.priceDrop24hPLN || existing.priceDrop24hPLN || 0),
        restockedHotSizes: Array.isArray(q.restockedHotSizes) && q.restockedHotSizes.length
          ? q.restockedHotSizes
          : (existing.restockedHotSizes || []),
        diffSummaryPl: q.diffSummaryPl || existing.diffSummaryPl || '',
        // Never allow a diff queue item to clear an Anti-Fake block
        antiFakeBlocked: Boolean(existing.antiFakeBlocked || q.antiFakeBlocked),
        antiFakeRiskScore: Math.max(Number(existing.antiFakeRiskScore || 0), Number(q.antiFakeRiskScore || 0)),
        isRisky: Boolean(existing.isRisky || q.isRisky),
      });
    } else {
      merged.set(k, { ...q });
    }
  }
  return [...merged.values()];
}

function filterAlertableDeals(deals, config = DEFAULT_CONFIG) {
  const cfg = { ...DEFAULT_CONFIG, ...config };
  const allowedBrands = new Set((cfg.enabledBrands || []).map(b => String(b).toLowerCase()));

  return (Array.isArray(deals) ? deals : []).filter(deal => {
    if (!deal || typeof deal !== 'object') return false;
    const afRisk = Number(deal.antiFakeRiskScore ?? 0);
    if (!cfg.allowRisky && (deal.isRisky === true || deal.is_risky === true || deal.antiFakeBlocked === true || afRisk >= 50)) {
      return false;
    }

    const brand = String(deal.brand || '').toLowerCase();
    if (allowedBrands.size && brand && !allowedBrands.has(brand)) return false;

    const profit = Number(deal.bestNetProfitPLN ?? deal.netProfitPLN ?? deal.net_profit_pln ?? deal.profitPLN ?? 0);
    const roi = Number(deal.bestRoiPct ?? deal.roiPct ?? deal.roi_pct ?? 0);
    const isCriticalPriceError = deal.diffEventType === 'PRICE_ERROR' || deal.sniperPriority === 'P0_CRITICAL';

    if (!Number.isFinite(profit) || profit < cfg.minProfitPLN) return false;
    if (!Number.isFinite(roi) || roi < cfg.minRoiPct) return false;

    if (cfg.minResellScore > 0 && !isCriticalPriceError) {
      const score = Number(deal.resellScore ?? deal.resell_score ?? 0);
      if (!Number.isFinite(score) || score < cfg.minResellScore) return false;
    }

    const sizeTier = String(deal.sizeTier || deal.size_tier || '').toUpperCase();
    if (cfg.requireHotSize) {
      if (sizeTier === 'BRICK') return false;
      const hot = getHotSizes(deal);
      if (hot.length === 0 && sizeTier !== 'HOT') return false;
    }
    return true;
  });
}

class AlertHistoryStore {
  constructor(filePath = DEFAULT_CONFIG.historyFile) {
    this.filePath = filePath;
    this.entries = {};
    this.load();
  }

  load() {
    try {
      if (this.filePath && fs.existsSync(this.filePath)) {
        const parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf8'));
        this.entries = (parsed && typeof parsed.entries === 'object') ? parsed.entries : (parsed && typeof parsed === 'object' ? parsed : {});
      }
    } catch {
      this.entries = {};
    }
    return this.entries;
  }

  shouldAlert(deal, { nowMs = Date.now(), cooldownMinutes = 360, priceDropRealertPct = 10 } = {}) {
    const key = dealKey(deal);
    const prev = this.entries[key];
    const currentPrice = Number(deal.totalCostPLN ?? deal.buyPricePLN ?? deal.pricePLN ?? 0);
    if (!prev) {
      return { allow: true, reason: 'new_deal', key };
    }
    // Immediate re-alert when a tracked SKU gets a fresh HOT size restock not alerted before
    const restocked = Array.isArray(deal.restockedHotSizes) ? deal.restockedHotSizes.map(String) : [];
    const prevRestocked = new Set(Array.isArray(prev.lastRestockedHotSizes) ? prev.lastRestockedHotSizes.map(String) : []);
    if (restocked.length > 0 && restocked.some(sz => !prevRestocked.has(sz))) {
      return { allow: true, reason: 'hot_size_restock', restockedHotSizes: restocked, key };
    }
    const elapsedMin = (nowMs - Number(prev.lastAlertMs || 0)) / 60000;
    if (elapsedMin >= cooldownMinutes) {
      return { allow: true, reason: 'cooldown_expired', key };
    }
    const prevPrice = Number(prev.lastPricePLN || 0);
    if (prevPrice > 0 && currentPrice > 0) {
      const dropPct = ((prevPrice - currentPrice) / prevPrice) * 100;
      if (dropPct >= priceDropRealertPct) {
        return { allow: true, reason: 'price_drop', dropPct: Math.round(dropPct * 10) / 10, key };
      }
    }
    if (deal.diffEventType === 'PRICE_ERROR' && prev.lastDiffEventType !== 'PRICE_ERROR') {
      return { allow: true, reason: 'price_error', dropPct: Number(deal.priceDrop24hPct || 0), key };
    }
    return { allow: false, reason: 'cooldown_active', remainingMin: Math.ceil(cooldownMinutes - elapsedMin), key };
  }

  markAlerted(deal, { nowMs = Date.now(), channels = [] } = {}) {
    const key = dealKey(deal);
    const price = Number(deal.totalCostPLN ?? deal.buyPricePLN ?? deal.pricePLN ?? 0);
    this.entries[key] = {
      sku: deal.sku || deal.styleCode || '',
      source: deal.source || '',
      lastPricePLN: price,
      lastProfitPLN: Number(deal.bestNetProfitPLN ?? deal.netProfitPLN ?? 0),
      lastDiffEventType: deal.diffEventType || '',
      lastRestockedHotSizes: Array.isArray(deal.restockedHotSizes) ? deal.restockedHotSizes.map(String) : [],
      lastAlertMs: nowMs,
      lastAlertAt: new Date(nowMs).toISOString(),
      channels,
    };
    return this.entries[key];
  }

  prune(maxAgeDays = 14, nowMs = Date.now()) {
    const cutoff = nowMs - maxAgeDays * 24 * 60 * 60 * 1000;
    for (const [k, rec] of Object.entries(this.entries)) {
      if (!rec || Number(rec.lastAlertMs || 0) < cutoff) {
        delete this.entries[k];
      }
    }
  }

  save() {
    if (!this.filePath) return;
    const dir = path.dirname(this.filePath);
    fs.mkdirSync(dir, { recursive: true });
    const tmp = `${this.filePath}.tmp`;
    const payload = {
      updatedAt: new Date().toISOString(),
      entries: this.entries,
    };
    fs.writeFileSync(tmp, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
    fs.renameSync(tmp, this.filePath);
  }
}

function formatTelegramMessage(deal, { priceDropPct = 0 } = {}) {
  const sku = deal.sku || deal.styleCode || 'BRAK-SKU';
  const links = deal.lookupLinks || buildLookupLinks(sku, deal.brand, deal.title);
  const hotSizes = getHotSizes(deal);
  const allSizes = Array.isArray(deal.sizesEU) ? deal.sizesEU : [];
  const restockedHot = Array.isArray(deal.restockedHotSizes) ? deal.restockedHotSizes : [];
  const diffDropPct = Number(deal.priceDrop24hPct || 0);
  const effectiveDropPct = priceDropPct > 0 ? priceDropPct : diffDropPct;
  const grade = deal.grade || 'A';
  const scoreVal = Number(deal.resellScore ?? deal.resell_score ?? 0);
  const sizeTier = String(deal.sizeTier || deal.size_tier || (hotSizes.length ? 'HOT' : '')).toUpperCase();
  const scoreBadge = scoreVal > 0 ? ` • 🏆 ${scoreVal}/100` : '';
  const headerPrefix = priceDropPct > 0
    ? `🔥 <b>PRICE DROP -${priceDropPct}%</b> | SNIPER [${escapeHtml(grade)}]${scoreBadge}`
    : (deal.sniperTag
      ? `<b>${escapeHtml(deal.sniperTag)}</b> | SNIPER [${escapeHtml(grade)}]${scoreBadge}`
      : `🎯 <b>PEREŁKA SNIPER [${escapeHtml(grade)}]${scoreBadge}</b>`);

  const buyPrice = Number(deal.buyPricePLN ?? deal.pricePLN ?? 0).toFixed(0);
  const ship = Number(deal.shippingPLN ?? 0).toFixed(0);
  const total = Number(deal.totalCostPLN ?? deal.pricePLN ?? 0).toFixed(0);
  const market = Number(deal.marketMedianPLN ?? deal.resaleReferencePLN ?? 0).toFixed(0);
  const profit = Number(deal.bestNetProfitPLN ?? deal.netProfitPLN ?? 0).toFixed(0);
  const roi = Number(deal.bestRoiPct ?? deal.roiPct ?? 0).toFixed(0);
  const bestPlat = deal.bestPlatformLabel || deal.bestPlatform || '';
  const afVerdict = deal.antiFakeVerdict || '';
  const afSafety = deal.antiFakeScore !== undefined ? Number(deal.antiFakeScore) : null;

  const lines = [
    headerPrefix,
    `<b>${escapeHtml(deal.title || `${deal.brand} ${deal.model}`.trim())}</b>`,
    `🏷️ Marka: <b>${escapeHtml(deal.brand || '')}</b>${deal.model ? ` • ${escapeHtml(deal.model)}` : ''}`,
    `🔑 SKU: <code>${escapeHtml(sku)}</code>`,
    `🏪 Sklep: <b>${escapeHtml(deal.sourceName || deal.source || '')}</b>`,
    `💸 Koszt: <b>${total} zł</b> (${buyPrice} zł + ${ship} zł wysyłka)`,
    `📊 Rynek (${deal.peerStoresCount || 1} sklepów): <b>${market} zł</b>`,
    `💰 Zysk netto: <b>+${profit} zł</b> (<b>+${roi}% ROI</b>)${bestPlat ? ` • 🎯 <b>${escapeHtml(bestPlat)}</b>` : ''}`,
    `👟 Rozmiary${sizeTier ? ` [${escapeHtml(sizeTier)}]` : ' HOT'}: <b>${escapeHtml(hotSizes.length ? hotSizes.join(', ') : (allSizes.slice(0, 8).join(', ') || 'brak'))}</b>`,
  ];
  if (effectiveDropPct >= 25) {
    const dropPlnTxt = Number(deal.priceDrop24hPLN || 0) > 0 ? ` (-${Math.round(Number(deal.priceDrop24hPLN))} zł)` : '';
    lines.push(`⚡ Spadek 24h: <b>-${effectiveDropPct}%${dropPlnTxt}</b>${deal.sniperPriority ? ` • <b>${escapeHtml(deal.sniperPriority)}</b>` : ''}`);
  }
  if (restockedHot.length) {
    lines.push(`🔥 Restock HOT: <b>${escapeHtml(restockedHot.join(', '))}</b>`);
  }
  if (afVerdict) {
    lines.push(`🛡️ Anti-Fake: <b>${escapeHtml(afVerdict)}${afSafety !== null ? ` (${afSafety}/100)` : ''}</b>`);
  }
  lines.push(
    '',
    `🛒 <a href="${escapeHtml(deal.url || '')}">KUP TERAZ</a> | `
      + `<a href="${escapeHtml(links.stockx)}">StockX</a> • `
      + `<a href="${escapeHtml(links.vinted)}">Vinted</a> • `
      + `<a href="${escapeHtml(links.goat)}">GOAT</a> • `
      + `<a href="${escapeHtml(links.klekt)}">Klekt</a>`,
  );
  return lines.join('\n');
}

function formatDiscordPayload(deal, { priceDropPct = 0 } = {}) {
  const sku = deal.sku || deal.styleCode || 'BRAK-SKU';
  const links = deal.lookupLinks || buildLookupLinks(sku, deal.brand, deal.title);
  const hotSizes = getHotSizes(deal);
  const restockedHot = Array.isArray(deal.restockedHotSizes) ? deal.restockedHotSizes : [];
  const diffDropPct = Number(deal.priceDrop24hPct || 0);
  const effectiveDropPct = priceDropPct > 0 ? priceDropPct : diffDropPct;
  const grade = deal.grade || 'A';
  const scoreVal = Number(deal.resellScore ?? deal.resell_score ?? 0);
  const sizeTier = String(deal.sizeTier || deal.size_tier || (hotSizes.length ? 'HOT' : 'N/A')).toUpperCase();
  const colorMap = { S: 0x10b981, A: 0x22c55e, B: 0xf59e0b, C: 0x64748b };
  const buyPrice = Number(deal.buyPricePLN ?? deal.pricePLN ?? 0).toFixed(0);
  const ship = Number(deal.shippingPLN ?? 0).toFixed(0);
  const total = Number(deal.totalCostPLN ?? deal.pricePLN ?? 0).toFixed(0);
  const market = Number(deal.marketMedianPLN ?? deal.resaleReferencePLN ?? 0).toFixed(0);
  const profit = Number(deal.bestNetProfitPLN ?? deal.netProfitPLN ?? 0).toFixed(0);
  const roi = Number(deal.bestRoiPct ?? deal.roiPct ?? 0).toFixed(0);
  const bestPlat = deal.bestPlatformLabel || deal.bestPlatform || 'Vinted PL';
  const afVerdict = deal.antiFakeVerdict || 'SAFE';
  const afSafety = deal.antiFakeScore !== undefined ? `${deal.antiFakeScore}/100` : 'OK';

  const prefix = priceDropPct > 0
    ? `🔥 PRICE DROP -${priceDropPct}% | `
    : (deal.sniperTag ? `${deal.sniperTag} | ` : '🎯 ');
  const scoreTag = scoreVal > 0 ? ` [${scoreVal}/100]` : '';
  const fields = [
    { name: '🔑 SKU', value: `\`${sku}\``, inline: true },
    { name: '🏪 Sklep', value: String(deal.sourceName || deal.source || '-'), inline: true },
    { name: '💸 Koszt całkowity', value: `**${total} zł** (${buyPrice} + ${ship} wys.)`, inline: true },
    { name: '📊 Rynek / Arbitraż', value: `**${market} zł** (${deal.peerStoresCount || 1} porównań)`, inline: true },
    { name: '💰 Zysk netto / ROI', value: `**+${profit} zł** (**+${roi}%**)`, inline: true },
    { name: '🎯 Optymalna platforma', value: String(bestPlat), inline: true },
    { name: `👟 Rozmiary (${sizeTier})`, value: hotSizes.length ? hotSizes.join(', ') : 'brak', inline: true },
    { name: '🛡️ Anti-Fake', value: `${afVerdict} (${afSafety})`, inline: true },
  ];
  if (effectiveDropPct >= 25 || restockedHot.length) {
    const parts = [];
    if (effectiveDropPct >= 25) parts.push(`⚡ **-${effectiveDropPct}%** w 24h`);
    if (restockedHot.length) parts.push(`🔥 Restock HOT: **${restockedHot.join(', ')}**`);
    fields.push({ name: '🚨 Price-Drop / Restock', value: parts.join(' • '), inline: false });
  }
  fields.push({
    name: '🔎 1-Klik Research',
    value: `[StockX](${links.stockx}) • [Vinted PL](${links.vinted}) • [GOAT](${links.goat}) • [Klekt](${links.klekt})`,
    inline: false,
  });

  const embedColor = deal.diffEventType === 'PRICE_ERROR'
    ? 0xef4444
    : (restockedHot.length ? 0xf59e0b : (colorMap[grade] || 0x22c55e));

  const embed = {
    title: `${prefix}[${grade}]${scoreTag} ${deal.title || `${deal.brand} ${deal.model}`.trim()}`.slice(0, 250),
    url: deal.url || undefined,
    color: embedColor,
    fields,
    footer: { text: 'Perelki Unified Resell Master Sniper v8 (43 Sklepy)' },
    timestamp: new Date().toISOString(),
  };
  if (deal.imageUrl) {
    embed.thumbnail = { url: deal.imageUrl };
  }
  return {
    username: 'Perelki Resell Sniper',
    embeds: [embed],
  };
}

async function sendTelegramAlert(deal, config, { fetchFn = fetch, priceDropPct = 0 } = {}) {
  if (!config.telegramBotToken || !config.telegramChatId) {
    return { ok: false, skipped: true, reason: 'missing_telegram_env' };
  }
  const url = `https://api.telegram.org/bot${config.telegramBotToken}/sendMessage`;
  const resp = await fetchFn(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: config.telegramChatId,
      text: formatTelegramMessage(deal, { priceDropPct }),
      parse_mode: 'HTML',
      disable_web_page_preview: false,
    }),
  });
  return { ok: Boolean(resp && resp.ok), status: resp ? resp.status : 0 };
}

async function sendDiscordAlert(deal, config, { fetchFn = fetch, priceDropPct = 0 } = {}) {
  if (!config.discordWebhookUrl) {
    return { ok: false, skipped: true, reason: 'missing_discord_env' };
  }
  const resp = await fetchFn(config.discordWebhookUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(formatDiscordPayload(deal, { priceDropPct })),
  });
  return { ok: Boolean(resp && resp.ok), status: resp ? resp.status : 0 };
}

async function dispatchAlerts(deals, config, { dryRun = true, nowMs = Date.now(), fetchFn = fetch, priceDiff = null } = {}) {
  const cfg = { ...DEFAULT_CONFIG, ...config };
  const history = new AlertHistoryStore(cfg.historyFile);
  history.prune(14, nowMs);

  const combinedDeals = priceDiff ? mergeDealsWithPriceDiff(deals, priceDiff) : deals;
  const candidates = filterAlertableDeals(combinedDeals, cfg);
  const sent = [];
  const skipped = [];

  for (const deal of candidates) {
    const decision = history.shouldAlert(deal, {
      nowMs,
      cooldownMinutes: cfg.cooldownMinutes,
      priceDropRealertPct: cfg.priceDropRealertPct,
    });
    if (!decision.allow) {
      skipped.push({ key: decision.key, sku: deal.sku, reason: decision.reason, remainingMin: decision.remainingMin });
      continue;
    }

    const priceDropPct = decision.dropPct || 0;
    const channels = [];
    if (dryRun) {
      if (cfg.telegramBotToken && cfg.telegramChatId) channels.push('telegram(dry)');
      if (cfg.discordWebhookUrl) channels.push('discord(dry)');
      if (!channels.length) channels.push('dry_run');
      sent.push({
        key: decision.key,
        sku: deal.sku,
        reason: decision.reason,
        diffEventType: deal.diffEventType || '',
        channels,
        telegramPreview: formatTelegramMessage(deal, { priceDropPct }),
        discordPreview: formatDiscordPayload(deal, { priceDropPct }),
      });
    } else {
      const tg = await sendTelegramAlert(deal, cfg, { fetchFn, priceDropPct });
      if (tg.ok) channels.push('telegram');
      const dc = await sendDiscordAlert(deal, cfg, { fetchFn, priceDropPct });
      if (dc.ok) channels.push('discord');
      if (channels.length) {
        history.markAlerted(deal, { nowMs, channels });
        sent.push({ key: decision.key, sku: deal.sku, reason: decision.reason, diffEventType: deal.diffEventType || '', channels });
      } else {
        skipped.push({ key: decision.key, sku: deal.sku, reason: 'no_channel_delivered' });
      }
    }
  }

  if (!dryRun && sent.length) {
    history.save();
  }
  return {
    checked: Array.isArray(combinedDeals) ? combinedDeals.length : 0,
    matchedThresholds: candidates.length,
    sentCount: sent.length,
    skippedCount: skipped.length,
    sent,
    skipped,
  };
}

module.exports = {
  DEFAULT_CONFIG,
  DEFAULT_HOT_SIZES,
  parseEnvText,
  loadEnvFile,
  resolveAlertConfig,
  buildLookupLinks,
  getHotSizes,
  dealKey,
  mergeDealsWithPriceDiff,
  filterAlertableDeals,
  AlertHistoryStore,
  formatTelegramMessage,
  formatDiscordPayload,
  sendTelegramAlert,
  sendDiscordAlert,
  dispatchAlerts,
};

if (require.main === module) {
  (async () => {
    const args = process.argv.slice(2);
    if (args.includes('--help') || args.includes('-h')) {
      process.stdout.write(
        'Usage: node scripts/sniper_alerts.js [options]\n'
        + '  --input, -i <path>  Deals JSON (default: data/multistore_deals.json)\n'
        + '  --diff <path>       Optional Price-Drop/Restock diff JSON from price_diff_tracker.js\n'
        + '  --env <path>        Path to .env file (default: .env)\n'
        + '  --dry-run           Preview matching alerts without sending (default)\n'
        + '  --send              Send Telegram/Discord alerts using credentials from .env\n',
      );
      return;
    }
    let inputFile = 'data/multistore_deals.json';
    let diffFile = '';
    let envFile = '.env';
    let dryRun = true;
    for (let i = 0; i < args.length; i++) {
      if ((args[i] === '--input' || args[i] === '-i') && args[i + 1]) inputFile = args[++i];
      else if (args[i] === '--diff' && args[i + 1]) diffFile = args[++i];
      else if (args[i] === '--env' && args[i + 1]) envFile = args[++i];
      else if (args[i] === '--send') dryRun = false;
      else if (args[i] === '--dry-run') dryRun = true;
    }
    loadEnvFile(envFile);
    const config = resolveAlertConfig(process.env);
    if (!fs.existsSync(inputFile)) {
      console.error(`Input deals file not found: ${inputFile}`);
      process.exit(1);
    }
    const raw = JSON.parse(fs.readFileSync(inputFile, 'utf8'));
    const deals = Array.isArray(raw) ? raw : (raw.arbitrage || raw.deals || []);
    let priceDiff = (!Array.isArray(raw) && raw.priceDiff) ? raw.priceDiff : null;
    if (diffFile && fs.existsSync(diffFile)) {
      priceDiff = JSON.parse(fs.readFileSync(diffFile, 'utf8'));
    }
    const result = await dispatchAlerts(deals, config, { dryRun, priceDiff });
    process.stdout.write(`${JSON.stringify({
      dryRun,
      checked: result.checked,
      matchedThresholds: result.matchedThresholds,
      sentCount: result.sentCount,
      skippedCount: result.skippedCount,
    }, null, 2)}\n`);
  })().catch(err => {
    console.error(err.message || err);
    process.exit(1);
  });
}

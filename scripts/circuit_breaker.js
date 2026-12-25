#!/usr/bin/env node
/**
 * Perelki Unified Resell Master v9 — Per-Store Circuit Breaker & Graceful Degradation (`scripts/circuit_breaker.js`).
 *
 * Chroni cykliczne skany 43 sklepów (lokalnie i w GitHub Actions):
 *   - Gdy dowolny sklep zwraca powtarzające się błędy 403 / 429 / timeout / 5xx / 0 ofert,
 *     automatycznie przechodzi w tymczasowy stan `OPEN` (cooldown z backoffem wykładniczym),
 *     NIE blokując ani nie opóźniając pozostałych 42 sklepów.
 *   - Po upływie cooldownu sklep przechodzi w stan `HALF_OPEN` (1 lekki probe bez retry).
 *     Sukces przywraca `CLOSED`; porażka natychmiast wydłuża cooldown (max 6h).
 *   - Proaktywna ochrona mass-outage: gdy >=65% batcha (min. 5 sklepów) pada na błędach
 *     transportowych (network_error / timeout bez odpowiedzi HTTP), przerywa trippowanie,
 *     chroniąc 43 sklepy przed fałszywym cooldownem podczas awarii sieci runnera.
 *   - Atomowy zapis stanu w `data/circuit_breaker.json` + pełne statystyki dla Health Dashboardu i Daily Digestu.
 *
 * Zero zewnętrznych zależności npm (czysty Node.js 22 CommonJS + UMD `globalThis.PerelkiCircuitBreaker` + CLI).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiCircuitBreaker = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const fs = typeof require === 'function' ? require('node:fs') : null;
  const path = typeof require === 'function' ? require('node:path') : null;

  const STATES = Object.freeze({
    CLOSED: 'closed',
    OPEN: 'open',
    HALF_OPEN: 'half_open',
  });

  const DEFAULT_CONFIG = Object.freeze({
    stateFile: 'data/circuit_breaker.json',
    // Progi kolejnych błędów wyzwalających stan OPEN (per kategoria błędu)
    thresholds: {
      http_403: 2,
      blocked: 2,
      http_429: 2,
      timeout: 3,
      network_error: 3,
      http_5xx: 3,
      parse_error: 4,
      zero_offers: 4,
      default: 3,
    },
    // Bazowy czas cooldownu (w minutach) — rośnie wykładniczo x2 per kolejny trip, max maxCooldownMinutes
    baseCooldownMinutes: {
      http_403: 60,
      blocked: 60,
      http_429: 45,
      timeout: 30,
      network_error: 30,
      http_5xx: 30,
      parse_error: 90,
      zero_offers: 90,
      default: 45,
    },
    maxCooldownMinutes: 360, // Maksymalnie 6 godzin cooldownu (zawsze auto-odzyskuje się samo)
    backoffMultiplier: 2,
    massOutageRatio: 0.65,   // Ostrzeżenie / ochrona gdy >=65% sklepów naraz w OPEN lub błędach transportowych
    probeMaxUrls: 1,
    probeMaxRetries: 0,
  });

  function isPlainObject(val) {
    return Boolean(val) && typeof val === 'object' && !Array.isArray(val);
  }

  function safeNowMs(nowMs) {
    if (nowMs === undefined || nowMs === null || nowMs === '') return Date.now();
    const n = Number(nowMs);
    if (!Number.isFinite(n) || n <= 0) return Date.now();
    return Math.trunc(n);
  }

  function mergeConfig(custom = {}) {
    const src = isPlainObject(custom) ? custom : {};
    return {
      ...DEFAULT_CONFIG,
      ...src,
      thresholds: { ...DEFAULT_CONFIG.thresholds, ...(isPlainObject(src.thresholds) ? src.thresholds : {}) },
      baseCooldownMinutes: { ...DEFAULT_CONFIG.baseCooldownMinutes, ...(isPlainObject(src.baseCooldownMinutes) ? src.baseCooldownMinutes : {}) },
    };
  }

  function normalizeErrorType(errorType, httpStatus = 0) {
    const raw = String(errorType || '').trim().toLowerCase();
    const status = Number(httpStatus || 0);
    // Sprawdź wyraźne znaczniki WAF/anti-bot ZANIM zaklasyfikujesz jako generyczne 403
    if (
      raw === 'blocked'
      || raw.includes('cloudflare')
      || raw.includes('captcha')
      || raw.includes('datadome')
      || raw.includes('perimeterx')
      || raw.includes('akamai')
    ) return 'blocked';
    if (raw === 'http_403' || status === 403) return 'http_403';
    if (raw === 'http_429' || status === 429) return 'http_429';
    if (raw === 'timeout' || raw.includes('timed_out') || raw.includes('etimedout')) return 'timeout';
    if (raw === 'http_5xx' || (status >= 500 && status <= 599)) return 'http_5xx';
    if (raw === 'zero_offers') return 'zero_offers';
    if (raw === 'parse_error') return 'parse_error';
    if (
      raw === 'network_error'
      || raw.includes('econnreset')
      || raw.includes('enotfound')
      || raw.includes('eai_again')
      || status === 0
    ) return raw && raw !== 'none' ? raw : 'network_error';
    return raw || 'default';
  }

  function isTransportError(outcome) {
    if (!isFailureOutcome(outcome)) return false;
    const status = Number(outcome.httpStatus || 0);
    if (status > 0) return false;
    const err = normalizeErrorType(outcome.errorType, status);
    return err === 'network_error' || err === 'timeout';
  }

  function isFailureOutcome(outcome) {
    if (!isPlainObject(outcome)) return false;
    if (outcome.skippedByCircuit || outcome.errorType === 'circuit_open') return false;
    const status = String(outcome.status || '').toLowerCase();
    const err = String(outcome.errorType || 'none').toLowerCase();
    const urlsOk = outcome.urlsOk !== undefined && outcome.urlsOk !== null ? Number(outcome.urlsOk) : null;
    if (outcome.ok === true) return false;
    if (outcome.ok === false) return true;
    if (status === 'red') return true;
    if (urlsOk === 0) return true;
    if (err && err !== 'none' && err !== 'circuit_open') {
      // Partial success with real offers is degraded but NOT a breaker failure
      if (Number(outcome.offersCount || 0) > 0 && status !== 'red') return false;
      return true;
    }
    return false;
  }

  function thresholdFor(errorType, cfg) {
    const k = normalizeErrorType(errorType);
    const val = Number(cfg.thresholds[k] ?? cfg.thresholds.default ?? 3);
    return Number.isFinite(val) && val >= 1 ? Math.trunc(val) : 3;
  }

  function computeCooldownMinutes(errorType, tripCount, cfg) {
    const k = normalizeErrorType(errorType);
    const base = Number(cfg.baseCooldownMinutes[k] ?? cfg.baseCooldownMinutes.default ?? 45);
    const exp = Math.max(0, Number(tripCount || 1) - 1);
    const mult = Math.pow(Number(cfg.backoffMultiplier || 2), exp);
    return Math.min(Number(cfg.maxCooldownMinutes || 360), Math.round(base * mult));
  }

  function defaultStoreRecord(storeId, storeName = '', layer = '') {
    return {
      storeId: String(storeId),
      storeName: String(storeName || storeId),
      layer: String(layer || ''),
      state: STATES.CLOSED,
      consecutiveFailures: 0,
      tripCount: 0,
      totalTrips: 0,
      totalFailures: 0,
      totalSuccesses: 0,
      totalSkippedScans: 0,
      lastErrorType: 'none',
      lastHttpStatus: 0,
      lastErrorMessage: '',
      openedAt: '',
      openedMs: 0,
      cooldownMinutes: 0,
      cooldownUntilMs: 0,
      cooldownUntilAt: '',
      lastFailureAt: '',
      lastSuccessAt: '',
      lastProbeAt: '',
    };
  }

  function sanitizeStoreRecord(storeId, raw) {
    const base = defaultStoreRecord(storeId);
    if (!isPlainObject(raw)) return base;
    const state = Object.values(STATES).includes(raw.state) ? raw.state : STATES.CLOSED;
    return {
      ...base,
      ...raw,
      storeId: String(raw.storeId || storeId),
      storeName: String(raw.storeName || storeId),
      layer: String(raw.layer || ''),
      state,
      consecutiveFailures: Math.max(0, Number.isFinite(Number(raw.consecutiveFailures)) ? Math.trunc(Number(raw.consecutiveFailures)) : 0),
      tripCount: Math.max(0, Number.isFinite(Number(raw.tripCount)) ? Math.trunc(Number(raw.tripCount)) : 0),
      totalTrips: Math.max(0, Number.isFinite(Number(raw.totalTrips)) ? Math.trunc(Number(raw.totalTrips)) : 0),
      totalFailures: Math.max(0, Number.isFinite(Number(raw.totalFailures)) ? Math.trunc(Number(raw.totalFailures)) : 0),
      totalSuccesses: Math.max(0, Number.isFinite(Number(raw.totalSuccesses)) ? Math.trunc(Number(raw.totalSuccesses)) : 0),
      totalSkippedScans: Math.max(0, Number.isFinite(Number(raw.totalSkippedScans)) ? Math.trunc(Number(raw.totalSkippedScans)) : 0),
      lastErrorType: String(raw.lastErrorType || 'none'),
      lastHttpStatus: Number.isFinite(Number(raw.lastHttpStatus)) ? Math.trunc(Number(raw.lastHttpStatus)) : 0,
      lastErrorMessage: String(raw.lastErrorMessage || '').slice(0, 240),
      openedMs: Number.isFinite(Number(raw.openedMs)) ? Number(raw.openedMs) : 0,
      cooldownMinutes: Math.max(0, Number.isFinite(Number(raw.cooldownMinutes)) ? Number(raw.cooldownMinutes) : 0),
      cooldownUntilMs: Number.isFinite(Number(raw.cooldownUntilMs)) ? Number(raw.cooldownUntilMs) : 0,
    };
  }

  function effectiveState(rec, nowMs = Date.now(), maxCooldownMinutes = DEFAULT_CONFIG.maxCooldownMinutes) {
    if (!isPlainObject(rec)) return STATES.CLOSED;
    const now = safeNowMs(nowMs);
    if (rec.state === STATES.OPEN) {
      const openedMs = Number(rec.openedMs || 0);
      const untilMs = Number(rec.cooldownUntilMs || 0);
      const maxWindowMs = Math.max(1, Number(maxCooldownMinutes || DEFAULT_CONFIG.maxCooldownMinutes)) * 60000;
      // Ochrona przed cofniętym zegarem (NTP clock skew) lub uszkodzonym przyszłym cooldownUntilMs:
      // zamiast blokować sklep w nieskończoność, pozwól na lekki probe HALF_OPEN.
      if (!Number.isFinite(untilMs) || untilMs <= 0) return STATES.HALF_OPEN;
      if (openedMs > 0 && now < openedMs - 60000) return STATES.HALF_OPEN;
      if (untilMs - now > maxWindowMs + 60000) return STATES.HALF_OPEN;
      if (untilMs > now) {
        return STATES.OPEN;
      }
      return STATES.HALF_OPEN;
    }
    return Object.values(STATES).includes(rec.state) ? rec.state : STATES.CLOSED;
  }

  function remainingCooldownMinutes(rec, nowMs = Date.now(), maxCooldownMinutes = DEFAULT_CONFIG.maxCooldownMinutes) {
    if (!isPlainObject(rec) || effectiveState(rec, nowMs, maxCooldownMinutes) !== STATES.OPEN) return 0;
    const now = safeNowMs(nowMs);
    const diffMs = Number(rec.cooldownUntilMs || 0) - now;
    if (!Number.isFinite(diffMs) || diffMs <= 0) return 0;
    return Math.min(
      Math.max(1, Number(maxCooldownMinutes || DEFAULT_CONFIG.maxCooldownMinutes)),
      Math.max(1, Math.ceil(diffMs / 60000)),
    );
  }

  function statusLabelPl(state, remainingMin, lastErrorType) {
    if (state === STATES.OPEN) {
      return `⏸ COOLDOWN ${remainingMin} min (${lastErrorType || 'błąd'})`;
    }
    if (state === STATES.HALF_OPEN) {
      return `🔄 PROBE (test powrotu po ${lastErrorType || 'błędzie'})`;
    }
    return '✅ AKTYWNY (CLOSED)';
  }

  /**
   * Trwały, per-sklepowy Circuit Breaker dla wszystkich 43 sklepów.
   */
  class CircuitBreakerStore {
    constructor(filePath = DEFAULT_CONFIG.stateFile, config = {}) {
      this.filePath = filePath;
      this.cfg = mergeConfig(config);
      this.state = {
        version: 1,
        updatedAt: null,
        updatedMs: 0,
        stores: {},
      };
      this.load();
    }

    load() {
      if (!fs || !this.filePath) return this.state;
      try {
        if (fs.existsSync(this.filePath)) {
          const parsed = JSON.parse(fs.readFileSync(this.filePath, 'utf8'));
          if (isPlainObject(parsed)) {
            const cleanStores = {};
            if (isPlainObject(parsed.stores)) {
              for (const [sid, rawRec] of Object.entries(parsed.stores)) {
                if (!sid || !isPlainObject(rawRec)) continue;
                cleanStores[sid] = sanitizeStoreRecord(sid, rawRec);
              }
            }
            this.state = {
              version: Number(parsed.version || 1) || 1,
              updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : null,
              updatedMs: Number.isFinite(Number(parsed.updatedMs)) ? Number(parsed.updatedMs) : 0,
              stores: cleanStores,
            };
          } else {
            this.state = { version: 1, updatedAt: null, updatedMs: 0, stores: {} };
          }
        }
      } catch {
        this.state = { version: 1, updatedAt: null, updatedMs: 0, stores: {} };
      }
      return this.state;
    }

    save(nowMs = Date.now()) {
      if (!fs || !path || !this.filePath) return;
      const now = safeNowMs(nowMs);
      this.state.updatedMs = now;
      this.state.updatedAt = new Date(now).toISOString();
      const dir = path.dirname(this.filePath);
      fs.mkdirSync(dir, { recursive: true });
      const payload = `${JSON.stringify(this.state, null, 2)}\n`;
      const tmp = `${this.filePath}.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2, 8)}.tmp`;
      let fd = null;
      try {
        fd = fs.openSync(tmp, 'w', 0o644);
        fs.writeSync(fd, payload, null, 'utf8');
        fs.fsyncSync(fd);
        fs.closeSync(fd);
        fd = null;
        fs.renameSync(tmp, this.filePath);
      } catch (err) {
        if (fd !== null) {
          try { fs.closeSync(fd); } catch { /* ignore */ }
        }
        try { if (fs.existsSync(tmp)) fs.unlinkSync(tmp); } catch { /* ignore */ }
        throw err;
      }
    }

    getRecord(storeId, storeName = '', layer = '') {
      const id = String(storeId);
      if (!isPlainObject(this.state.stores[id])) {
        this.state.stores[id] = defaultStoreRecord(id, storeName, layer);
      } else {
        if (storeName) this.state.stores[id].storeName = String(storeName);
        if (layer) this.state.stores[id].layer = String(layer);
      }
      return this.state.stores[id];
    }

    /**
     * Sprawdza czy sklep powinien zostać przeskanowany w tym cyklu.
     *  - CLOSED    → allow: true,  isProbe: false
     *  - HALF_OPEN → allow: true,  isProbe: true  (1 lekki probe po cooldownie)
     *  - OPEN      → allow: false, isProbe: false (pominięty w 0 ms, nie blokuje pozostałych 42 sklepów!)
     */
    shouldScanStore(storeId, { nowMs = Date.now(), recordSkip = false } = {}) {
      const id = String(storeId);
      const now = safeNowMs(nowMs);
      const rawRec = this.state.stores[id];
      const rec = isPlainObject(rawRec) ? rawRec : null;
      const eff = effectiveState(rec, now, this.cfg.maxCooldownMinutes);
      const rem = remainingCooldownMinutes(rec, now, this.cfg.maxCooldownMinutes);

      if (eff === STATES.OPEN && rec) {
        if (recordSkip) {
          rec.totalSkippedScans = Number(rec.totalSkippedScans || 0) + 1;
        }
        return {
          storeId: id,
          allow: false,
          isProbe: false,
          state: STATES.OPEN,
          reason: 'circuit_open_cooldown',
          remainingMin: rem,
          cooldownUntilAt: rec.cooldownUntilAt || '',
          cooldownUntilMs: Number(rec.cooldownUntilMs || 0),
          consecutiveFailures: Number(rec.consecutiveFailures || 0),
          tripCount: Number(rec.tripCount || 0),
          lastErrorType: rec.lastErrorType || 'unknown',
          lastHttpStatus: Number(rec.lastHttpStatus || 0),
          lastErrorMessage: rec.lastErrorMessage || '',
          statusLabelPl: statusLabelPl(STATES.OPEN, rem, rec.lastErrorType),
        };
      }

      if (eff === STATES.HALF_OPEN) {
        return {
          storeId: id,
          allow: true,
          isProbe: true,
          probeMaxUrls: this.cfg.probeMaxUrls,
          probeMaxRetries: this.cfg.probeMaxRetries,
          state: STATES.HALF_OPEN,
          reason: 'cooldown_expired_probe',
          remainingMin: 0,
          cooldownUntilAt: rec ? (rec.cooldownUntilAt || '') : '',
          cooldownUntilMs: 0,
          consecutiveFailures: rec ? Number(rec.consecutiveFailures || 0) : 0,
          tripCount: rec ? Number(rec.tripCount || 0) : 0,
          lastErrorType: rec ? (rec.lastErrorType || 'none') : 'none',
          lastHttpStatus: rec ? Number(rec.lastHttpStatus || 0) : 0,
          lastErrorMessage: rec ? (rec.lastErrorMessage || '') : '',
          statusLabelPl: statusLabelPl(STATES.HALF_OPEN, 0, rec ? rec.lastErrorType : ''),
        };
      }

      return {
        storeId: id,
        allow: true,
        isProbe: false,
        state: STATES.CLOSED,
        reason: 'healthy',
        remainingMin: 0,
        cooldownUntilAt: '',
        cooldownUntilMs: 0,
        consecutiveFailures: rec ? Number(rec.consecutiveFailures || 0) : 0,
        tripCount: rec ? Number(rec.tripCount || 0) : 0,
        lastErrorType: rec ? (rec.lastErrorType || 'none') : 'none',
        lastHttpStatus: rec ? Number(rec.lastHttpStatus || 0) : 0,
        lastErrorMessage: rec ? (rec.lastErrorMessage || '') : '',
        statusLabelPl: statusLabelPl(STATES.CLOSED, 0, ''),
      };
    }

    /**
     * Dzieli listę 43 sklepów na: active (normalny skan), probes (HALF_OPEN) oraz skipped (OPEN cooldown).
     */
    partitionStores(storeIds, { nowMs = Date.now(), recordSkips = false } = {}) {
      const now = safeNowMs(nowMs);
      const decisions = {};
      const active = [];
      const probes = [];
      const skipped = [];
      for (const sid of (Array.isArray(storeIds) ? storeIds : [])) {
        const d = this.shouldScanStore(sid, { nowMs: now, recordSkip: recordSkips });
        decisions[d.storeId] = d;
        if (!d.allow) skipped.push(d.storeId);
        else if (d.isProbe) probes.push(d.storeId);
        else active.push(d.storeId);
      }
      return {
        decisions,
        active,
        probes,
        skipped,
        summary: this.summary({ nowMs: now, totalConfigured: (Array.isArray(storeIds) ? storeIds.length : 0) }),
      };
    }

    /**
     * Rejestruje wynik skanu pojedynczego sklepu (sukces → CLOSED, powtarzalna awaria → OPEN z backoffem).
     */
    recordOutcome(outcome, { nowMs = Date.now() } = {}) {
      if (!isPlainObject(outcome) || !outcome.storeId) return null;
      const now = safeNowMs(nowMs);
      const rec = this.getRecord(outcome.storeId, outcome.storeName || '', outcome.layer || '');
      const nowIso = new Date(now).toISOString();

      if (outcome.skippedByCircuit || outcome.errorType === 'circuit_open') {
        rec.totalSkippedScans = Number(rec.totalSkippedScans || 0) + 1;
        return this.shouldScanStore(rec.storeId, { nowMs: now });
      }

      const prevEff = effectiveState(rec, now, this.cfg.maxCooldownMinutes);
      if (prevEff === STATES.HALF_OPEN) {
        rec.lastProbeAt = nowIso;
      }

      if (!isFailureOutcome(outcome)) {
        // Sukces! Pełny reset stanu circuit breakera
        rec.state = STATES.CLOSED;
        rec.consecutiveFailures = 0;
        rec.tripCount = 0;
        rec.totalSuccesses = Number(rec.totalSuccesses || 0) + 1;
        rec.lastErrorType = 'none';
        rec.lastHttpStatus = Number(outcome.httpStatus || 200);
        rec.lastErrorMessage = '';
        rec.cooldownMinutes = 0;
        rec.cooldownUntilMs = 0;
        rec.cooldownUntilAt = '';
        rec.lastSuccessAt = nowIso;
        return this.shouldScanStore(rec.storeId, { nowMs: now });
      }

      // Awaria sklepu (403 / 429 / timeout / 5xx / 0 ofert / parse_error)
      const errType = normalizeErrorType(outcome.errorType, outcome.httpStatus);
      const threshold = thresholdFor(errType, this.cfg);
      rec.totalFailures = Number(rec.totalFailures || 0) + 1;
      rec.lastErrorType = errType;
      rec.lastHttpStatus = Number(outcome.httpStatus || 0);
      rec.lastErrorMessage = String(outcome.errorMessage || '').slice(0, 240);
      rec.lastFailureAt = nowIso;

      // Jeśli sklep jest JUŻ w aktywnym cooldownie (OPEN), nie eskaluj wielokrotnie tripCount / cooldownu
      // przy zduplikowanym lub równoległym evencie z tego samego okna.
      if (prevEff === STATES.OPEN) {
        return this.shouldScanStore(rec.storeId, { nowMs: now });
      }

      rec.consecutiveFailures = Number(rec.consecutiveFailures || 0) + 1;

      // Jeśli zawiódł probe w HALF_OPEN albo osiągnięto próg błędów → otwórz obwód (OPEN) z backoffem!
      if (prevEff === STATES.HALF_OPEN || rec.consecutiveFailures >= threshold) {
        rec.tripCount = Number(rec.tripCount || 0) + 1;
        rec.totalTrips = Number(rec.totalTrips || 0) + 1;
        const cooldownMin = computeCooldownMinutes(errType, rec.tripCount, this.cfg);
        rec.state = STATES.OPEN;
        rec.openedAt = nowIso;
        rec.openedMs = now;
        rec.cooldownMinutes = cooldownMin;
        rec.cooldownUntilMs = now + cooldownMin * 60 * 1000;
        rec.cooldownUntilAt = new Date(rec.cooldownUntilMs).toISOString();
      } else {
        rec.state = STATES.CLOSED;
      }

      return this.shouldScanStore(rec.storeId, { nowMs: now });
    }

    recordBatch(outcomes = [], { nowMs = Date.now(), totalConfigured = 0, massOutageAborted = false } = {}) {
      const now = safeNowMs(nowMs);
      const list = Array.isArray(outcomes) ? outcomes : [];
      const activeOutcomes = list.filter((o) => isPlainObject(o) && o.storeId && !o.skippedByCircuit && o.errorType !== 'circuit_open');
      const transportFailures = activeOutcomes.filter((o) => isTransportError(o));
      const transportRatio = activeOutcomes.length > 0 ? transportFailures.length / activeOutcomes.length : 0;
      const ratioThreshold = Number(this.cfg.massOutageRatio || 0.65);

      const runnerTransportOutage = Boolean(massOutageAborted)
        || (activeOutcomes.length >= 5 && transportFailures.length >= 5 && transportRatio >= ratioThreshold);

      if (runnerTransportOutage) {
        // Proaktywny guard: awaria sieci/DNS po stronie runnera — NIE trippujemy sklepów w cooldown!
        const baseSummary = this.summary({ nowMs: now, totalConfigured });
        return {
          updated: {},
          massOutageAborted: true,
          transportFailureRatio: Math.round(transportRatio * 1000) / 1000,
          summary: {
            ...baseSummary,
            massOutageDetected: true,
            massOutageAborted: true,
          },
        };
      }

      const updated = {};
      for (const o of list) {
        const dec = this.recordOutcome(o, { nowMs: now });
        if (dec) updated[dec.storeId] = dec;
      }
      return {
        updated,
        massOutageAborted: false,
        summary: this.summary({ nowMs: now, totalConfigured }),
      };
    }

    forceOpen(storeId, { errorType = 'http_403', cooldownMinutes = 60, errorMessage = 'Manual cooldown', nowMs = Date.now() } = {}) {
      const now = safeNowMs(nowMs);
      const rec = this.getRecord(storeId);
      const nowIso = new Date(now).toISOString();
      const mins = Math.max(1, Math.min(this.cfg.maxCooldownMinutes, Number(cooldownMinutes || 60)));
      rec.state = STATES.OPEN;
      rec.tripCount = Math.max(1, Number(rec.tripCount || 0) + 1);
      rec.totalTrips = Number(rec.totalTrips || 0) + 1;
      rec.lastErrorType = normalizeErrorType(errorType);
      rec.lastErrorMessage = String(errorMessage).slice(0, 240);
      rec.openedAt = nowIso;
      rec.openedMs = now;
      rec.cooldownMinutes = mins;
      rec.cooldownUntilMs = now + mins * 60 * 1000;
      rec.cooldownUntilAt = new Date(rec.cooldownUntilMs).toISOString();
      return this.shouldScanStore(storeId, { nowMs: now });
    }

    resetStore(storeId) {
      const id = String(storeId);
      if (isPlainObject(this.state.stores[id])) {
        const prev = this.state.stores[id];
        this.state.stores[id] = defaultStoreRecord(id, prev.storeName, prev.layer);
      } else {
        delete this.state.stores[id];
      }
      return true;
    }

    resetAll() {
      this.state.stores = {};
      return true;
    }

    summary({ nowMs = Date.now(), totalConfigured = 0 } = {}) {
      const now = safeNowMs(nowMs);
      const entries = Object.values(this.state.stores).filter((r) => isPlainObject(r));
      let closed = 0;
      let open = 0;
      let halfOpen = 0;
      let totalSkippedScans = 0;
      const openStores = [];
      const halfOpenStores = [];

      for (const rec of entries) {
        const eff = effectiveState(rec, now, this.cfg.maxCooldownMinutes);
        totalSkippedScans += Number(rec.totalSkippedScans || 0);
        if (eff === STATES.OPEN) {
          open++;
          const rem = remainingCooldownMinutes(rec, now, this.cfg.maxCooldownMinutes);
          openStores.push({
            storeId: rec.storeId,
            storeName: rec.storeName || rec.storeId,
            layer: rec.layer || '',
            state: STATES.OPEN,
            lastErrorType: rec.lastErrorType,
            lastHttpStatus: Number(rec.lastHttpStatus || 0),
            consecutiveFailures: Number(rec.consecutiveFailures || 0),
            tripCount: Number(rec.tripCount || 0),
            remainingMin: rem,
            cooldownUntilAt: rec.cooldownUntilAt || '',
            statusLabelPl: statusLabelPl(STATES.OPEN, rem, rec.lastErrorType),
          });
        } else if (eff === STATES.HALF_OPEN) {
          halfOpen++;
          halfOpenStores.push({
            storeId: rec.storeId,
            storeName: rec.storeName || rec.storeId,
            layer: rec.layer || '',
            state: STATES.HALF_OPEN,
            lastErrorType: rec.lastErrorType,
            tripCount: Number(rec.tripCount || 0),
            statusLabelPl: statusLabelPl(STATES.HALF_OPEN, 0, rec.lastErrorType),
          });
        } else {
          closed++;
        }
      }

      const denom = Math.max(Number(totalConfigured || 0), entries.length, 1);
      const openRatio = Math.round((open / denom) * 1000) / 1000;
      const massOutageDetected = open >= 5 && openRatio >= Number(this.cfg.massOutageRatio || 0.65);

      openStores.sort((a, b) => b.remainingMin - a.remainingMin || a.storeId.localeCompare(b.storeId));
      return {
        generatedAt: new Date(now).toISOString(),
        trackedStores: entries.length,
        closed,
        open,
        halfOpen,
        totalSkippedScans,
        openRatio,
        massOutageDetected,
        massOutageAborted: false,
        openStores,
        halfOpenStores,
      };
    }
  }

  return {
    STATES,
    DEFAULT_CONFIG,
    mergeConfig,
    normalizeErrorType,
    isFailureOutcome,
    thresholdFor,
    computeCooldownMinutes,
    effectiveState,
    remainingCooldownMinutes,
    statusLabelPl,
    CircuitBreakerStore,
  };
});

// Tryb CLI:
//   node scripts/circuit_breaker.js status [--state data/circuit_breaker.json] [--json]
//   node scripts/circuit_breaker.js reset [--store <id> | --all] [--state data/circuit_breaker.json]
//   node scripts/circuit_breaker.js trip --store <id> [--error http_403] [--minutes 60]
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const cmd = args[0] && !args[0].startsWith('--') ? args[0] : 'status';
  const getArg = (flag, fallback = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] && !args[idx + 1].startsWith('--') ? args[idx + 1] : fallback;
  };

  if (args.includes('--help') || args.includes('-h') || cmd === 'help') {
    process.stdout.write(
      'Perelki Per-Store Circuit Breaker CLI\n'
      + 'Usage:\n'
      + '  node scripts/circuit_breaker.js status [--state data/circuit_breaker.json] [--json]\n'
      + '  node scripts/circuit_breaker.js reset [--store <storeId> | --all] [--state data/circuit_breaker.json]\n'
      + '  node scripts/circuit_breaker.js trip --store <storeId> [--error http_403] [--minutes 60]\n',
    );
    process.exit(0);
  }

  const statePath = getArg('--state', api.DEFAULT_CONFIG.stateFile);
  const store = new api.CircuitBreakerStore(statePath);
  const asJson = args.includes('--json');

  if (cmd === 'reset') {
    const sid = getArg('--store', '');
    if (sid) {
      store.resetStore(sid);
      store.save();
      process.stdout.write(asJson ? `${JSON.stringify({ ok: true, reset: sid })}\n` : `✅ Zresetowano Circuit Breaker dla sklepu: ${sid}\n`);
    } else {
      store.resetAll();
      store.save();
      process.stdout.write(asJson ? `${JSON.stringify({ ok: true, reset: 'all' })}\n` : '✅ Zresetowano Circuit Breaker dla wszystkich sklepów.\n');
    }
    process.exit(0);
  }

  if (cmd === 'trip') {
    const sid = getArg('--store', '');
    if (!sid) {
      console.error('Missing required --store <storeId>');
      process.exit(1);
    }
    const dec = store.forceOpen(sid, {
      errorType: getArg('--error', 'http_403'),
      cooldownMinutes: Number(getArg('--minutes', '60')) || 60,
    });
    store.save();
    process.stdout.write(`${JSON.stringify(dec, null, 2)}\n`);
    process.exit(0);
  }

  const sum = store.summary();
  if (asJson) {
    process.stdout.write(`${JSON.stringify(sum, null, 2)}\n`);
  } else {
    process.stdout.write(`🔌 Perełki Circuit Breaker Status (śledzone: ${sum.trackedStores} | ✅ CLOSED: ${sum.closed} | 🔄 HALF_OPEN: ${sum.halfOpen} | ⏸ OPEN: ${sum.open} | Pominięte skany: ${sum.totalSkippedScans})\n`);
    if (sum.massOutageDetected) {
      process.stdout.write('   🚨 UWAGA: Wykryto masową awarię (>=65% sklepów w OPEN) — sprawdź sieć runnera!\n');
    }
    for (const s of sum.openStores) {
      process.stdout.write(`   ⏸ ${s.storeName} (${s.storeId}) — ${s.statusLabelPl} [trip #${s.tripCount}, do ${s.cooldownUntilAt}]\n`);
    }
    for (const s of sum.halfOpenStores) {
      process.stdout.write(`   🔄 ${s.storeName} (${s.storeId}) — ${s.statusLabelPl}\n`);
    }
    if (!sum.openStores.length && !sum.halfOpenStores.length) {
      process.stdout.write('   ✅ Wszystkie sklepy aktywne — brak sklepów w cooldownie.\n');
    }
  }
}

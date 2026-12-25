#!/usr/bin/env node
/**
 * Perelki Wave 8 — Vault Backup, Integrity Verify & Safe Restore CLI (`scripts/vault_backup.js`).
 *
 * Tworzy spójne, weryfikowalne kryptograficznie (SHA-256) kopie zapasowe kluczowych baz danych JSON:
 *   - `sku_resell_cache` (`data/sku_resell_cache.json` oraz `data/sku_price_cache.json`)
 *   - `flip_portfolio`   (`data/flip_portfolio.json` lub `$FLIP_PORTFOLIO_FILE`)
 *   - `alert_history`    (`data/alert_history.json` oraz `data/sent_alerts.json`)
 *   - `store_prices`     (`data/store_prices.json`)
 *   - `lens_live`        (`data/lens_live.json`)
 *
 * Komendy CLI:
 *   - `backup`                  — waliduje JSON, liczy SHA-256 każdego pliku + `bundleSha256` manifestu, zapisuje atomowo snapshot
 *   - `verify <snapshotDir>`    — weryfikuje `bundleSha256` (wykrywa manipulację manifestem), SHA-256 każdego pliku, rozmiar, JSON i nieznane pliki
 *   - `restore <snapshotDir>`   — najpierw wymusza `verify` (blokuje przywracanie uszkodzonej kopii!), obsługuje `--dry-run`, pre-restore backup i atomowy zapis
 *   - `list`                    — listuje dostępne snapshoty w katalogu kopii zapasowych
 *
 * Bezpieczeństwo:
 *   - Ochrona przed path traversal (`..`, ścieżki absolutne uciekające poza `rootDir`/`snapshotDir`).
 *   - Atomowy zapis plików (`.vault-tmp-*` + `renameSync`) i poweryfikacja SHA-256 po odtworzeniu.
 *   - Zero zewnętrznych zależności npm (czysty Node.js 22: `node:fs`, `node:path`, `node:crypto`).
 */
'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const SCHEMA_VERSION = 1;

/**
 * Kluczowe grupy danych JSON chronione przez Vault.
 * Każda grupa obsługuje zarówno nazwę kanoniczną, jak i wariant używany w bieżącym repozytorium.
 */
const DEFAULT_VAULT_TARGETS = {
  sku_resell_cache: ['data/sku_resell_cache.json', 'data/sku_price_cache.json'],
  flip_portfolio: ['data/flip_portfolio.json'],
  alert_history: ['data/alert_history.json', 'data/sent_alerts.json'],
  store_prices: ['data/store_prices.json'],
  lens_live: ['data/lens_live.json'],
};

function sha256Buffer(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

function sha256File(filePath) {
  return sha256Buffer(fs.readFileSync(filePath));
}

function normalizeRelPosix(relPath) {
  const raw = String(relPath || '');
  if (!raw || raw.includes('\0') || raw.startsWith('/') || raw.startsWith('\\') || path.isAbsolute(raw)) {
    throw new Error(`Unsafe relative path rejected (path traversal guard): ${relPath}`);
  }
  const clean = raw.replace(/\\/g, '/');
  const norm = path.posix.normalize(clean);
  if (!norm || norm === '.' || norm.startsWith('..') || norm.startsWith('/')) {
    throw new Error(`Unsafe relative path rejected (path traversal guard): ${relPath}`);
  }
  return norm;
}

function resolveInsideRoot(rootDir, relPath) {
  const safeRel = normalizeRelPosix(relPath);
  const absRoot = path.resolve(rootDir);
  const absTarget = path.resolve(absRoot, safeRel);
  const relCheck = path.relative(absRoot, absTarget);
  if (relCheck.startsWith('..') || path.isAbsolute(relCheck)) {
    throw new Error(`Path escapes root directory: ${relPath}`);
  }
  return { safeRel, absTarget };
}

function assertRealPathInside(baseDir, targetPath, { allowMissingTarget = false } = {}) {
  const absBase = path.resolve(baseDir);
  const realBase = fs.existsSync(absBase) ? fs.realpathSync(absBase) : absBase;
  const absTarget = path.resolve(targetPath);

  // Sprawdź każdy istniejący komponent ścieżki pod kątem symlinków (ochrona przed symlink traversal)
  const rel = path.relative(absBase, absTarget);
  if (rel.startsWith('..') || path.isAbsolute(rel)) {
    throw new Error(`Path escapes root directory: ${targetPath}`);
  }
  const parts = rel.split(path.sep).filter(Boolean);
  let cursor = absBase;
  for (let i = 0; i < parts.length; i++) {
    cursor = path.join(cursor, parts[i]);
    if (!fs.existsSync(cursor)) {
      if (allowMissingTarget) break;
      return false;
    }
    const st = fs.lstatSync(cursor);
    if (st.isSymbolicLink()) {
      throw new Error(`Symlink rejected inside vault boundary: ${parts.slice(0, i + 1).join('/')}`);
    }
  }
  if (fs.existsSync(absTarget)) {
    const realTarget = fs.realpathSync(absTarget);
    if (realTarget !== realBase && !realTarget.startsWith(realBase + path.sep)) {
      throw new Error(`Resolved path escapes root directory: ${targetPath}`);
    }
  }
  return true;
}

function atomicWriteBuffer(targetPath, buf) {
  const abs = path.resolve(targetPath);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  const tmp = `${abs}.vault-tmp-${process.pid}-${Date.now()}-${crypto.randomBytes(3).toString('hex')}`;
  try {
    const fd = fs.openSync(tmp, 'w', 0o644);
    try {
      fs.writeSync(fd, buf, 0, buf.length);
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
    fs.renameSync(tmp, abs);
  } catch (err) {
    try { if (fs.existsSync(tmp)) fs.unlinkSync(tmp); } catch { /* ignore */ }
    throw err;
  }
}

function summarizeJsonValue(parsed) {
  if (Array.isArray(parsed)) {
    return { rootType: 'array', recordCount: parsed.length };
  }
  if (parsed && typeof parsed === 'object') {
    const keys = Object.keys(parsed);
    let recordCount = keys.length;
    if (parsed.skus && typeof parsed.skus === 'object') recordCount = Object.keys(parsed.skus).length;
    else if (Array.isArray(parsed.items)) recordCount = parsed.items.length;
    else if (Array.isArray(parsed.alerts)) recordCount = parsed.alerts.length;
    else if (Array.isArray(parsed.history)) recordCount = parsed.history.length;
    return { rootType: 'object', topKeys: keys.slice(0, 10), recordCount };
  }
  return { rootType: typeof parsed, recordCount: 0 };
}

/**
 * Deterministyczny podpis SHA-256 całego manifestu (chroni przed manipulacją listą plików, ścieżką backupu lub hashami w manifest.json).
 */
function computeBundleSha256(entries) {
  const canonical = [...(entries || [])]
    .map((e) => {
      const bRel = e.backupRelativePath || `files/${e.relativePath}`;
      const jv = e.jsonValid !== false ? '1' : '0';
      return `${e.targetKey}|${e.relativePath}|${bRel}|${jv}|${e.bytes}|${e.sha256}`;
    })
    .sort()
    .join('\n');
  return sha256Buffer(Buffer.from(canonical, 'utf8'));
}

function formatSnapshotStamp(dateObj) {
  const iso = dateObj.toISOString(); // YYYY-MM-DDTHH:MM:SS.sssZ
  return `${iso.slice(0, 4)}${iso.slice(5, 7)}${iso.slice(8, 10)}-${iso.slice(11, 13)}${iso.slice(14, 16)}${iso.slice(17, 19)}`;
}

function isRegularFileInsideRoot(absRoot, absTarget) {
  if (!fs.existsSync(absTarget)) return false;
  try {
    assertRealPathInside(absRoot, absTarget, { allowMissingTarget: false });
    const st = fs.lstatSync(absTarget);
    return !st.isSymbolicLink() && st.isFile();
  } catch {
    return false;
  }
}

function discoverTargetFiles(rootDir, { targets = DEFAULT_VAULT_TARGETS, extraFiles = [], env = {} } = {}) {
  const absRoot = path.resolve(rootDir);
  const found = [];
  const missingTargets = [];
  const seenRel = new Set();

  for (const [targetKey, candidatesRaw] of Object.entries(targets || DEFAULT_VAULT_TARGETS)) {
    const candidates = Array.isArray(candidatesRaw) ? [...candidatesRaw] : [String(candidatesRaw)];
    // Obsługa opcjonalnej ścieżki portfela z ENV (tylko jeśli leży wewnątrz rootDir)
    if (targetKey === 'flip_portfolio' && env && env.FLIP_PORTFOLIO_FILE) {
      const relFromRoot = path.relative(absRoot, path.resolve(absRoot, env.FLIP_PORTFOLIO_FILE));
      if (relFromRoot && !relFromRoot.startsWith('..') && !path.isAbsolute(relFromRoot)) {
        candidates.unshift(relFromRoot.replace(/\\/g, '/'));
      }
    }

    let matchedAny = false;
    for (const rel of candidates) {
      let resolved;
      try {
        resolved = resolveInsideRoot(absRoot, rel);
      } catch {
        continue;
      }
      if (seenRel.has(resolved.safeRel)) {
        matchedAny = true;
        continue;
      }
      if (isRegularFileInsideRoot(absRoot, resolved.absTarget)) {
        seenRel.add(resolved.safeRel);
        found.push({ targetKey, relativePath: resolved.safeRel, absPath: resolved.absTarget });
        matchedAny = true;
      }
    }
    if (!matchedAny) {
      missingTargets.push({ targetKey, searchedPaths: candidates });
    }
  }

  for (const extra of extraFiles || []) {
    const resolved = resolveInsideRoot(absRoot, extra);
    if (seenRel.has(resolved.safeRel)) continue;
    if (isRegularFileInsideRoot(absRoot, resolved.absTarget)) {
      seenRel.add(resolved.safeRel);
      found.push({ targetKey: 'extra', relativePath: resolved.safeRel, absPath: resolved.absTarget });
    } else {
      missingTargets.push({ targetKey: 'extra', searchedPaths: [resolved.safeRel] });
    }
  }

  return { found, missingTargets };
}

/**
 * Tworzy spójną kopię zapasową z walidacją JSON i sumami kontrolnymi SHA-256.
 */
function createBackup({
  rootDir = process.cwd(),
  backupDir = null,
  snapshotDir = null,
  targets = DEFAULT_VAULT_TARGETS,
  extraFiles = [],
  label = 'manual',
  allowInvalidJson = false,
  retentionCount = 0,
  now = new Date(),
  env = {},
} = {}) {
  const absRoot = path.resolve(rootDir);
  const absBackupRoot = path.resolve(backupDir || path.join(absRoot, 'backups'));
  const dateObj = now instanceof Date ? now : new Date(now);
  const { found, missingTargets } = discoverTargetFiles(absRoot, { targets, extraFiles, env });

  // 1. Odczytaj i zwaliduj wszystkie źródła PRZED zapisem (spójność transakcyjna — brak częściowo zepsutych kopii!)
  const staged = [];
  for (const item of found) {
    const rawBuf = fs.readFileSync(item.absPath);
    const st = fs.statSync(item.absPath);
    const sha256 = sha256Buffer(rawBuf);
    let jsonValid = false;
    let recordSummary = null;
    try {
      const text = rawBuf.toString('utf8').replace(/^\ufeff/, '');
      const parsed = JSON.parse(text);
      jsonValid = true;
      recordSummary = summarizeJsonValue(parsed);
    } catch (err) {
      if (!allowInvalidJson) {
        throw new Error(`Invalid JSON in source file "${item.relativePath}" — backup aborted to prevent saving corrupt data: ${err.message}`);
      }
      recordSummary = { rootType: 'invalid_json', error: err.message };
    }
    staged.push({
      targetKey: item.targetKey,
      relativePath: item.relativePath,
      backupRelativePath: `files/${item.relativePath}`,
      bytes: rawBuf.length,
      sha256,
      jsonValid,
      recordSummary,
      mtimeIso: st.mtime.toISOString(),
      buffer: rawBuf,
    });
  }

  const entries = staged.map(({ buffer: _b, ...meta }) => meta);
  const bundleSha256 = computeBundleSha256(entries);
  const shortHash = bundleSha256.slice(0, 8);
  const safeLabel = String(label || 'manual').replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 24);
  const folderName = `vault-${formatSnapshotStamp(dateObj)}${safeLabel ? `-${safeLabel}` : ''}-${shortHash}`;
  const targetSnapshotDir = path.resolve(snapshotDir || path.join(absBackupRoot, folderName));

  fs.mkdirSync(targetSnapshotDir, { recursive: true });

  // 2. Atomowo skopiuj pliki danych do `files/<relativePath>`
  for (const item of staged) {
    const dest = resolveInsideRoot(targetSnapshotDir, item.backupRelativePath).absTarget;
    atomicWriteBuffer(dest, item.buffer);
  }

  // 3. Zapisz manifest.json atomowo
  const manifest = {
    schemaVersion: SCHEMA_VERSION,
    createdAt: dateObj.toISOString(),
    label: safeLabel || 'manual',
    hashAlgorithm: 'sha256',
    fileCount: entries.length,
    totalBytes: entries.reduce((s, e) => s + e.bytes, 0),
    bundleSha256,
    entries,
    missingTargets,
  };
  const manifestPath = path.join(targetSnapshotDir, 'manifest.json');
  atomicWriteBuffer(manifestPath, Buffer.from(`${JSON.stringify(manifest, null, 2)}\n`, 'utf8'));

  // 4. Opcjonalna rotacja starych snapshotów (`retentionCount > 0`)
  const prunedSnapshots = [];
  if (retentionCount > 0 && !snapshotDir && fs.existsSync(absBackupRoot)) {
    const existing = listBackups(absBackupRoot);
    if (existing.length > retentionCount) {
      const toRemove = existing.slice(retentionCount);
      for (const old of toRemove) {
        if (path.resolve(old.snapshotDir) !== targetSnapshotDir) {
          fs.rmSync(old.snapshotDir, { recursive: true, force: true });
          prunedSnapshots.push(old.name);
        }
      }
    }
  }

  return {
    ok: true,
    snapshotDir: targetSnapshotDir,
    manifestPath,
    bundleSha256,
    fileCount: entries.length,
    totalBytes: manifest.totalBytes,
    entries,
    missingTargets,
    prunedSnapshots,
  };
}

function collectFilesRecursive(baseDir, currentDir = baseDir, acc = { files: [], symlinks: [] }) {
  if (!fs.existsSync(currentDir)) return acc;
  for (const dirent of fs.readdirSync(currentDir, { withFileTypes: true })) {
    const full = path.join(currentDir, dirent.name);
    const rel = path.relative(baseDir, full).replace(/\\/g, '/');
    if (dirent.isSymbolicLink()) {
      acc.symlinks.push(rel);
    } else if (dirent.isDirectory()) {
      collectFilesRecursive(baseDir, full, acc);
    } else if (dirent.isFile()) {
      acc.files.push(rel);
    }
  }
  return acc;
}

/**
 * Weryfikuje pełną integralność kryptograficzną snapshotu:
 *   - struktura `manifest.json` i podpis `bundleSha256`,
 *   - obecność, rozmiar, SHA-256 i poprawność JSON każdego pliku z manifestu,
 *   - brak nieoczekiwanych (osieroconych) plików/symlinków w `files/` oraz brak path traversal.
 */
function verifyBackup(snapshotDir) {
  const absSnap = path.resolve(snapshotDir);
  const manifestPath = path.join(absSnap, 'manifest.json');
  const errors = [];
  const details = [];

  if (!fs.existsSync(manifestPath)) {
    return {
      ok: false,
      snapshotDir: absSnap,
      verifiedCount: 0,
      failedCount: 0,
      missingCount: 0,
      corruptCount: 0,
      tamperedManifest: true,
      orphanFiles: [],
      errors: ['Brak pliku manifest.json w katalogu kopii zapasowej.'],
      details: [],
    };
  }

  let manifest;
  try {
    const stMan = fs.lstatSync(manifestPath);
    if (stMan.isSymbolicLink() || !stMan.isFile()) {
      throw new Error('manifest.json must be a regular file');
    }
    manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  } catch (err) {
    return {
      ok: false,
      snapshotDir: absSnap,
      verifiedCount: 0,
      failedCount: 0,
      missingCount: 0,
      corruptCount: 1,
      tamperedManifest: true,
      orphanFiles: [],
      errors: [`Uszkodzony manifest.json: ${err.message}`],
      details: [],
    };
  }

  if (!manifest || !Array.isArray(manifest.entries) || typeof manifest.bundleSha256 !== 'string') {
    return {
      ok: false,
      snapshotDir: absSnap,
      verifiedCount: 0,
      failedCount: 0,
      missingCount: 0,
      corruptCount: 1,
      tamperedManifest: true,
      orphanFiles: [],
      errors: ['Nieprawidłowy schemat manifest.json (brak entries lub bundleSha256).'],
      details: [],
    };
  }

  const expectedBundle = computeBundleSha256(manifest.entries);
  const tamperedManifest = expectedBundle !== manifest.bundleSha256;
  if (tamperedManifest) {
    errors.push(`Naruszenie spójności manifest.json (bundleSha256 mismatch: oczekiwano ${manifest.bundleSha256}, obliczono ${expectedBundle}).`);
  }

  let verifiedCount = 0;
  let failedCount = 0;
  let missingCount = 0;
  let corruptCount = 0;
  const expectedBackupRel = new Set();
  const seenRelativePaths = new Set();

  for (const entry of manifest.entries) {
    let safeRel;
    let absBackupFile;
    try {
      if (!entry || typeof entry !== 'object') {
        throw new Error('Invalid manifest entry object');
      }
      safeRel = normalizeRelPosix(entry.relativePath);
      if (seenRelativePaths.has(safeRel)) {
        throw new Error(`Duplicate relativePath entry in manifest: ${safeRel}`);
      }
      seenRelativePaths.add(safeRel);
      const bRel = entry.backupRelativePath || `files/${safeRel}`;
      const res = resolveInsideRoot(absSnap, bRel);
      if (!res.safeRel.startsWith('files/')) {
        throw new Error(`backupRelativePath must stay inside files/: ${res.safeRel}`);
      }
      absBackupFile = res.absTarget;
      expectedBackupRel.add(res.safeRel);
    } catch (err) {
      failedCount++;
      errors.push(`Niebezpieczna ścieżka w manifeście: ${entry && entry.relativePath} (${err.message})`);
      details.push({ relativePath: entry && entry.relativePath, status: 'UNSAFE_PATH', ok: false, error: err.message });
      continue;
    }

    if (!fs.existsSync(absBackupFile)) {
      failedCount++;
      missingCount++;
      errors.push(`Brak pliku w kopii zapasowej: ${safeRel}`);
      details.push({ targetKey: entry.targetKey, relativePath: safeRel, status: 'MISSING', ok: false });
      continue;
    }

    try {
      assertRealPathInside(absSnap, absBackupFile, { allowMissingTarget: false });
      const stFile = fs.lstatSync(absBackupFile);
      if (stFile.isSymbolicLink() || !stFile.isFile()) {
        throw new Error(`Backup entry is not a regular file (symlink/directory blocked): ${safeRel}`);
      }
    } catch (err) {
      failedCount++;
      corruptCount++;
      errors.push(`Niebezpieczny wpis w kopii zapasowej (${safeRel}): ${err.message}`);
      details.push({ targetKey: entry.targetKey, relativePath: safeRel, status: 'UNSAFE_PATH', ok: false, error: err.message });
      continue;
    }

    const buf = fs.readFileSync(absBackupFile);
    const actualSha = sha256Buffer(buf);
    const expectedShaStr = typeof entry.sha256 === 'string' ? entry.sha256 : '';
    const sizeMatch = buf.length === entry.bytes;
    const hashMatch = Boolean(expectedShaStr) && actualSha === expectedShaStr;

    let jsonOk = true;
    let jsonErr = '';
    if (entry.jsonValid !== false) {
      try {
        JSON.parse(buf.toString('utf8').replace(/^\ufeff/, ''));
      } catch (err) {
        jsonOk = false;
        jsonErr = err.message;
      }
    }

    if (!hashMatch || !sizeMatch || !jsonOk) {
      failedCount++;
      corruptCount++;
      const reason = !hashMatch
        ? `SHA-256 mismatch (oczekiwano ${expectedShaStr ? expectedShaStr.slice(0, 12) : '<invalid>'}..., jest ${actualSha.slice(0, 12)}...)`
        : (!sizeMatch ? `Niezgodny rozmiar (${buf.length}B vs ${entry.bytes}B)` : `Uszkodzony JSON (${jsonErr})`);
      errors.push(`Plik uszkodzony (${safeRel}): ${reason}`);
      details.push({
        targetKey: entry.targetKey,
        relativePath: safeRel,
        status: !hashMatch ? 'SHA256_MISMATCH' : (!sizeMatch ? 'SIZE_MISMATCH' : 'INVALID_JSON'),
        ok: false,
        expectedSha256: expectedShaStr || null,
        actualSha256: actualSha,
        error: reason,
      });
    } else {
      verifiedCount++;
      details.push({
        targetKey: entry.targetKey,
        relativePath: safeRel,
        status: 'OK',
        ok: true,
        bytes: buf.length,
        sha256: actualSha,
      });
    }
  }

  // Wykryj osierocone (nieautoryzowane) pliki lub symlinki w `files/`
  const filesDir = path.join(absSnap, 'files');
  const collected = collectFilesRecursive(absSnap, filesDir);
  const orphanFiles = collected.files.filter((rel) => !expectedBackupRel.has(rel));
  if (collected.symlinks.length > 0) {
    errors.push(`Wykryto niedozwolone symlinki w kopii zapasowej (${collected.symlinks.length}): ${collected.symlinks.join(', ')}`);
  }
  if (orphanFiles.length > 0) {
    errors.push(`Wykryto nieznane pliki poza manifestem (${orphanFiles.length}): ${orphanFiles.join(', ')}`);
  }

  const ok = !tamperedManifest && failedCount === 0 && orphanFiles.length === 0 && collected.symlinks.length === 0;
  return {
    ok,
    snapshotDir: absSnap,
    createdAt: manifest.createdAt || '',
    label: manifest.label || '',
    bundleSha256: manifest.bundleSha256,
    verifiedCount,
    failedCount,
    missingCount,
    corruptCount,
    tamperedManifest,
    orphanFiles,
    symlinksDetected: collected.symlinks,
    errors,
    details,
  };
}

/**
 * Przywraca dane ze zweryfikowanego snapshotu (z obsługą `--dry-run`, filtru `--only` i opcjonalnego pre-restore backupu).
 */
function restoreBackup(snapshotDir, {
  rootDir = process.cwd(),
  dryRun = false,
  onlyTargets = null,
  preRestoreBackup = true,
  preRestoreBackupDir = null,
} = {}) {
  const absSnap = path.resolve(snapshotDir);
  const absRoot = path.resolve(rootDir);

  // 1. Twarda bramka integralności — NIGDY nie odtwarzaj uszkodzonej lub zmanipulowanej kopii!
  const verification = verifyBackup(absSnap);
  if (!verification.ok) {
    return {
      ok: false,
      aborted: true,
      dryRun: Boolean(dryRun),
      reason: 'VERIFICATION_FAILED',
      errors: verification.errors,
      verification,
      plan: [],
      restoredCount: 0,
      unchangedCount: 0,
      preRestoreSnapshotDir: null,
    };
  }

  const manifest = JSON.parse(fs.readFileSync(path.join(absSnap, 'manifest.json'), 'utf8'));
  const targetFilter = Array.isArray(onlyTargets) && onlyTargets.length
    ? new Set(onlyTargets.map((t) => String(t).trim()).filter(Boolean))
    : null;

  const plan = [];
  for (const entry of manifest.entries) {
    if (targetFilter && !targetFilter.has(entry.targetKey) && !targetFilter.has(entry.relativePath)) {
      continue;
    }
    const { safeRel, absTarget } = resolveInsideRoot(absRoot, entry.relativePath);
    assertRealPathInside(absRoot, absTarget, { allowMissingTarget: true });
    const srcPath = resolveInsideRoot(absSnap, entry.backupRelativePath || `files/${safeRel}`).absTarget;
    assertRealPathInside(absSnap, srcPath, { allowMissingTarget: false });

    let action = 'CREATE';
    let liveSha256 = null;
    let liveBytes = 0;
    if (fs.existsSync(absTarget)) {
      const stTarget = fs.lstatSync(absTarget);
      if (stTarget.isSymbolicLink() || !stTarget.isFile()) {
        throw new Error(`Refusing to overwrite symlink or non-file target: ${safeRel}`);
      }
      const liveBuf = fs.readFileSync(absTarget);
      liveSha256 = sha256Buffer(liveBuf);
      liveBytes = liveBuf.length;
      action = liveSha256 === entry.sha256 ? 'UNCHANGED' : 'OVERWRITE';
    }

    plan.push({
      targetKey: entry.targetKey,
      relativePath: safeRel,
      srcPath,
      destPath: absTarget,
      action,
      backupBytes: entry.bytes,
      backupSha256: entry.sha256,
      liveBytes,
      liveSha256,
    });
  }

  const toApply = plan.filter((p) => p.action === 'CREATE' || p.action === 'OVERWRITE');
  const unchangedCount = plan.filter((p) => p.action === 'UNCHANGED').length;

  // Tryb --dry-run: ZERO zapisu na dysk, pełny raport różnic!
  if (dryRun) {
    return {
      ok: true,
      aborted: false,
      dryRun: true,
      snapshotDir: absSnap,
      rootDir: absRoot,
      verification,
      wouldRestoreCount: toApply.length,
      wouldCreateCount: plan.filter((p) => p.action === 'CREATE').length,
      wouldOverwriteCount: plan.filter((p) => p.action === 'OVERWRITE').length,
      unchangedCount,
      restoredCount: 0,
      preRestoreSnapshotDir: null,
      plan: plan.map(({ srcPath: _s, destPath: _d, ...pub }) => pub),
    };
  }

  // Opcjonalna kopia bezpieczeństwa bieżących plików przed nadpisaniem
  let preRestoreSnapshotDir = null;
  const overwriteTargets = plan.filter((p) => p.action === 'OVERWRITE');
  if (preRestoreBackup && overwriteTargets.length > 0) {
    const preOut = preRestoreBackupDir || path.join(path.dirname(absSnap), '.pre-restore-backups');
    const preRes = createBackup({
      rootDir: absRoot,
      backupDir: preOut,
      targets: {},
      extraFiles: overwriteTargets.map((p) => p.relativePath),
      label: 'pre-restore',
      allowInvalidJson: true,
    });
    preRestoreSnapshotDir = preRes.snapshotDir;
  }

  // Atomowe odtworzenie plików + poweryfikacja SHA-256 na dysku
  let restoredCount = 0;
  for (const item of toApply) {
    assertRealPathInside(absRoot, item.destPath, { allowMissingTarget: true });
    assertRealPathInside(absSnap, item.srcPath, { allowMissingTarget: false });
    const buf = fs.readFileSync(item.srcPath);
    atomicWriteBuffer(item.destPath, buf);
    const writtenSha = sha256File(item.destPath);
    if (writtenSha !== item.backupSha256) {
      throw new Error(`Post-restore SHA-256 verification failed for ${item.relativePath}`);
    }
    restoredCount++;
  }

  return {
    ok: true,
    aborted: false,
    dryRun: false,
    snapshotDir: absSnap,
    rootDir: absRoot,
    verification,
    restoredCount,
    unchangedCount,
    preRestoreSnapshotDir,
    plan: plan.map(({ srcPath: _s, destPath: _d, ...pub }) => pub),
  };
}

/**
 * Listuje wszystkie snapshoty w katalogu kopii zapasowych (od najnowszego).
 */
function listBackups(backupDir) {
  const absDir = path.resolve(backupDir);
  if (!fs.existsSync(absDir)) return [];
  const items = [];
  for (const dirent of fs.readdirSync(absDir, { withFileTypes: true })) {
    if (!dirent.isDirectory() || !dirent.name.startsWith('vault-')) continue;
    const snapPath = path.join(absDir, dirent.name);
    const manifestPath = path.join(snapPath, 'manifest.json');
    if (!fs.existsSync(manifestPath)) continue;
    try {
      const m = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
      items.push({
        name: dirent.name,
        snapshotDir: snapPath,
        createdAt: m.createdAt || '',
        label: m.label || '',
        fileCount: Number(m.fileCount || (Array.isArray(m.entries) ? m.entries.length : 0)),
        totalBytes: Number(m.totalBytes || 0),
        bundleSha256: m.bundleSha256 || '',
      });
    } catch {
      items.push({
        name: dirent.name,
        snapshotDir: snapPath,
        createdAt: '',
        label: 'CORRUPT_MANIFEST',
        fileCount: 0,
        totalBytes: 0,
        bundleSha256: '',
      });
    }
  }
  return items.sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)) || b.name.localeCompare(a.name));
}

module.exports = {
  SCHEMA_VERSION,
  DEFAULT_VAULT_TARGETS,
  sha256Buffer,
  sha256File,
  computeBundleSha256,
  discoverTargetFiles,
  createBackup,
  verifyBackup,
  restoreBackup,
  listBackups,
};

// Tryb CLI:
// node scripts/vault_backup.js backup [--root .] [--out-dir backups] [--label weekly] [--keep 10]
// node scripts/vault_backup.js verify <snapshotDir>
// node scripts/vault_backup.js restore <snapshotDir> [--root .] [--dry-run] [--only sku_resell_cache,flip_portfolio]
// node scripts/vault_backup.js list [--out-dir backups]
if (require.main === module) {
  const args = process.argv.slice(2);
  const cmd = (args[0] || '').toLowerCase();

  const getArg = (flag, fallback = '') => {
    const i = args.indexOf(flag);
    return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
  };

  if (!cmd || cmd === '--help' || cmd === '-h') {
    console.log(
      'Perelki Vault Backup & Restore CLI (SHA-256)\n'
      + 'Użycie:\n'
      + '  node scripts/vault_backup.js backup [--root .] [--out-dir backups] [--label manual] [--keep 10] [--extra a.json,b.json]\n'
      + '  node scripts/vault_backup.js verify <snapshotDir>\n'
      + '  node scripts/vault_backup.js restore <snapshotDir> [--root .] [--dry-run] [--only sku_resell_cache,flip_portfolio] [--no-pre-backup]\n'
      + '  node scripts/vault_backup.js list [--out-dir backups]'
    );
    process.exit(0);
  }

  try {
    if (cmd === 'backup') {
      const rootDir = getArg('--root', process.cwd());
      const backupDir = getArg('--out-dir', path.join(rootDir, 'backups'));
      const label = getArg('--label', 'manual');
      const keep = Number(getArg('--keep', '0')) || 0;
      const extraRaw = getArg('--extra', '');
      const extraFiles = extraRaw ? extraRaw.split(',').map((s) => s.trim()).filter(Boolean) : [];
      const res = createBackup({ rootDir, backupDir, label, retentionCount: keep, extraFiles, env: process.env });
      console.log(JSON.stringify(res, null, 2));
      process.exit(0);
    } else if (cmd === 'verify') {
      const snap = args[1] && !args[1].startsWith('--') ? args[1] : getArg('--snapshot', '');
      if (!snap) throw new Error('Podaj ścieżkę snapshotu: node scripts/vault_backup.js verify <snapshotDir>');
      const res = verifyBackup(snap);
      console.log(JSON.stringify(res, null, 2));
      process.exit(res.ok ? 0 : 1);
    } else if (cmd === 'restore') {
      const snap = args[1] && !args[1].startsWith('--') ? args[1] : getArg('--snapshot', '');
      if (!snap) throw new Error('Podaj ścieżkę snapshotu: node scripts/vault_backup.js restore <snapshotDir> [--dry-run]');
      const rootDir = getArg('--root', process.cwd());
      const dryRun = args.includes('--dry-run');
      const onlyRaw = getArg('--only', '');
      const onlyTargets = onlyRaw ? onlyRaw.split(',').map((s) => s.trim()).filter(Boolean) : null;
      const preRestoreBackup = !args.includes('--no-pre-backup');
      const res = restoreBackup(snap, { rootDir, dryRun, onlyTargets, preRestoreBackup });
      console.log(JSON.stringify(res, null, 2));
      process.exit(res.ok ? 0 : 1);
    } else if (cmd === 'list') {
      const outDir = getArg('--out-dir', path.join(process.cwd(), 'backups'));
      console.log(JSON.stringify(listBackups(outDir), null, 2));
      process.exit(0);
    } else {
      throw new Error(`Nieznana komenda: ${cmd}. Użyj backup | verify | restore | list.`);
    }
  } catch (err) {
    console.error(`Vault error: ${err.message || err}`);
    process.exit(1);
  }
}

#!/usr/bin/env node
/**
 * Generator samowystarczalnej, mobilnej aplikacji `scanner/quick_flip.html`.
 *
 * Wstrzykuje bezpośrednio moduły UMD (`platform_fees.js`, `import_cost_calc.js`,
 * `antifake_detector.js`, `brand_size_matrix.js`, `quick_flip_evaluator.js`,
 * `quick_flip_bookmarklet.js`, `hold_vs_flip_advisor.js`, `capital_allocator.js`,
 * `resell_tax_pl.js`, `store_smoke_matrix.js` oraz warunkowo `ui_pro_widgets.js`)
 * oraz bazę Top 150 `data/resell_benchmarks.json` — dzięki czemu strona działa 100% offline,
 * z gwarancją pełnej zgodności 1:1 z testami Node.js i ścisłą polityką CSP.
 */
'use strict';

const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');

function safeInlineScript(code) {
  return String(code).replace(/<\/script/gi, '<\\/script');
}

function safeInlineJson(obj) {
  return JSON.stringify(obj)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029');
}

function readScript(relPath) {
  const full = path.join(ROOT, relPath);
  return fs.readFileSync(full, 'utf8').replace(/^#!.*\r?\n/, '');
}

function readOptionalScript(relPath) {
  const full = path.join(ROOT, relPath);
  if (!fs.existsSync(full)) return '';
  return fs.readFileSync(full, 'utf8').replace(/^#!.*\r?\n/, '');
}

function buildQuickFlipHtml() {
  const benchmarks = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/resell_benchmarks.json'), 'utf8'));
  const bundleParts = [
    readScript('scripts/platform_fees.js'),
    readScript('scripts/import_cost_calc.js'),
    readScript('scripts/antifake_detector.js'),
    readScript('scripts/brand_size_matrix.js'),
    readScript('scripts/quick_flip_evaluator.js'),
    readScript('scripts/quick_flip_bookmarklet.js'),
    readScript('scripts/hold_vs_flip_advisor.js'),
    readScript('scripts/capital_allocator.js'),
    readScript('scripts/resell_tax_pl.js'),
    readScript('scripts/store_smoke_matrix.js'),
  ];
  const uiProWidgets = readOptionalScript('scripts/ui_pro_widgets.js');
  if (uiProWidgets.trim()) {
    bundleParts.push(uiProWidgets);
  }
  const bundleJs = bundleParts.join('\n;\n');
  const modelCount = Array.isArray(benchmarks.models) ? benchmarks.models.length : 150;

  const html = `<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src https: data:; base-uri 'none'; form-action 'none'">
<title>⚡ Perełki Quick-Flip Sniper • Top ${modelCount} SKU Watchlist &amp; Hold-vs-Flip</title>
<style>
  :root {
    --bg: #0b0e14;
    --surface: #131823;
    --surface-2: #1b2232;
    --surface-3: #222c40;
    --border: #263044;
    --border-strong: #334155;
    --text: #edf2f7;
    --muted: #94a3b8;
    --green: #10b981;
    --green-soft: rgba(16, 185, 129, 0.16);
    --green-border: rgba(16, 185, 129, 0.45);
    --yellow: #f59e0b;
    --yellow-soft: rgba(245, 158, 11, 0.16);
    --yellow-border: rgba(245, 158, 11, 0.48);
    --red: #ef4444;
    --red-soft: rgba(239, 68, 68, 0.16);
    --red-border: rgba(239, 68, 68, 0.48);
    --blue: #38bdf8;
    --blue-soft: rgba(56, 189, 248, 0.15);
    --blue-border: rgba(56, 189, 248, 0.45);
    --radius: 14px;
    --font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  *, *::before, *::after { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; max-width: 100%;
    background: var(--bg); color: var(--text);
    font-family: var(--font); -webkit-font-smoothing: antialiased;
  }
  a { color: inherit; text-decoration: none; }
  button, input, select, textarea { font-family: inherit; }
  .num, .kpi-val, .hero-val, .decision-score, .size-val, .hvf-roi, td {
    font-variant-numeric: tabular-nums;
  }
  .wrap { max-width: 1180px; width: 100%; margin: 0 auto; padding: 12px 14px 68px; }

  /* Header */
  .topbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    padding: 12px 15px; margin-bottom: 10px;
    background: linear-gradient(135deg, #131a29, #101622);
    border: 1px solid var(--border); border-radius: var(--radius);
  }
  .brand { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
  .brand-title {
    margin: 0; font-size: 18px; font-weight: 800; letter-spacing: -0.02em;
    line-height: 1.2; color: var(--text);
  }
  .pill-badge {
    font-size: 10px; font-weight: 800; padding: 3px 9px; border-radius: 999px;
    background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border);
    letter-spacing: .03em; max-width: 100%;
  }
  .topbar-actions { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }

  /* Navigation Tabs */
  .nav-tabs {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;
    margin-bottom: 12px;
  }
  .nav-tab {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    padding: 11px 12px; border-radius: 12px; border: 1px solid var(--border);
    background: var(--surface); color: var(--muted); font-size: 13px; font-weight: 700;
    cursor: pointer; transition: border-color .15s, background .15s, color .15s;
    min-height: 44px; min-width: 0; text-align: center;
  }
  .nav-tab:hover { border-color: var(--blue-border); color: var(--text); }
  .nav-tab.active {
    background: linear-gradient(135deg, rgba(16, 185, 129, 0.18), rgba(56, 189, 248, 0.11));
    color: var(--text); border-color: var(--green-border);
    box-shadow: 0 2px 12px rgba(16, 185, 129, 0.12);
  }
  .tab-count {
    font-size: 11px; font-weight: 800; padding: 1px 7px; border-radius: 999px;
    background: var(--surface-2); color: var(--blue); border: 1px solid var(--blue-border);
    font-variant-numeric: tabular-nums;
  }
  .tab-panel[hidden] { display: none !important; }

  /* Panels & Controls */
  .panel {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: var(--radius); padding: 14px; margin-bottom: 12px;
    min-width: 0; max-width: 100%;
  }
  .panel h2 {
    margin: 0 0 10px; font-size: 14px; font-weight: 800;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
  }
  .form-grid {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px;
  }
  .form-grid-wide {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 8px;
  }
  .form-grid label, .form-grid-wide label {
    display: flex; flex-direction: column; gap: 4px;
    font-size: 11px; font-weight: 600; color: var(--muted); min-width: 0;
  }
  .input, .select, .textarea {
    background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
    border-radius: 10px; padding: 8px 10px; font-size: 13px;
    min-height: 39px; width: 100%; min-width: 0; max-width: 100%;
  }
  .input:focus, .select:focus, .textarea:focus {
    outline: none; border-color: var(--blue); box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.16);
  }
  .textarea { min-height: 50px; resize: vertical; font-size: 12px; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    padding: 8px 12px; border-radius: 10px; font-size: 12px; font-weight: 700;
    border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
    cursor: pointer; min-height: 36px; white-space: nowrap; transition: border-color .15s, background .15s;
  }
  .btn:hover { border-color: var(--blue); }
  .btn-primary { background: var(--green); color: #042219; border-color: var(--green); }
  .btn-eval {
    background: var(--green-soft); color: #6ee7b7; border-color: var(--green-border);
    padding: 6px 11px; min-height: 32px; font-size: 12px; font-weight: 800;
  }
  .btn-eval:hover { background: var(--green); color: #042219; border-color: var(--green); }
  .btn-bm {
    background: linear-gradient(135deg, #10b981, #38bdf8); color: #041b16; border: none;
    font-weight: 900; padding: 11px 18px; border-radius: 999px; cursor: grab;
    box-shadow: 0 4px 16px rgba(16, 185, 129, 0.32); display: inline-flex; align-items: center; gap: 6px;
  }
  .btn-bm:active { cursor: grabbing; }

  /* Sniper Deal Card */
  .decision-banner {
    border-radius: var(--radius); padding: 16px; margin-bottom: 12px;
    border: 2px solid var(--border); display: grid; gap: 12px; min-width: 0;
  }
  .decision-banner.green {
    background: linear-gradient(145deg, rgba(16, 185, 129, 0.18), rgba(19, 24, 35, 0.96) 62%);
    border-color: var(--green);
  }
  .decision-banner.yellow {
    background: linear-gradient(145deg, rgba(245, 158, 11, 0.18), rgba(19, 24, 35, 0.96) 62%);
    border-color: var(--yellow);
  }
  .decision-banner.red {
    background: linear-gradient(145deg, rgba(239, 68, 68, 0.18), rgba(19, 24, 35, 0.96) 62%);
    border-color: var(--red);
  }
  .decision-head {
    display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 10px;
  }
  .decision-left { display: grid; gap: 4px; min-width: 0; }
  .decision-word {
    font-size: 28px; font-weight: 900; letter-spacing: .01em; line-height: 1.1;
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  }
  .decision-model {
    font-size: 13px; color: var(--muted); font-weight: 600;
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
  }
  .sku-pill {
    font-family: var(--mono); font-size: 11px; font-weight: 700;
    padding: 2px 7px; border-radius: 6px; background: rgba(15, 23, 42, 0.7);
    border: 1px solid var(--border-strong); color: var(--text);
  }
  .decision-badges {
    display: flex; flex-wrap: wrap; gap: 6px; align-items: center; justify-content: flex-end;
  }
  .decision-score {
    font-size: 13px; font-weight: 800; padding: 5px 11px; border-radius: 999px;
    background: rgba(11, 14, 20, 0.72); border: 1px solid var(--border-strong); color: var(--text);
  }
  .badge-customs {
    font-size: 11px; font-weight: 800; padding: 5px 10px; border-radius: 999px;
    display: inline-flex; align-items: center; gap: 5px;
  }
  .badge-eu { background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border); }
  .badge-ddp { background: var(--blue-soft); color: #7dd3fc; border: 1px solid var(--blue-border); }
  .badge-uk-ddu { background: var(--red-soft); color: #fca5a5; border: 1px solid var(--red-border); }

  /* Hero metrics inside Sniper Deal Card */
  .sniper-hero-grid {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px;
  }
  .hero-cell {
    background: rgba(11, 14, 20, 0.62); border: 1px solid var(--border);
    border-radius: 11px; padding: 10px 12px; min-width: 0;
  }
  .hero-label {
    font-size: 10px; text-transform: uppercase; letter-spacing: .05em;
    color: var(--muted); font-weight: 700;
  }
  .hero-val { font-size: 20px; font-weight: 900; margin-top: 3px; line-height: 1.15; }
  .hero-sub { font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.35; }

  /* Hold-vs-Flip Advisory Strip */
  .hvf-strip {
    background: rgba(11, 14, 20, 0.68); border: 1px solid var(--border-strong);
    border-radius: 12px; padding: 11px 13px; display: grid; gap: 7px; min-width: 0;
  }
  .hvf-top {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
  }
  .hvf-left { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .hvf-pill {
    font-size: 12px; font-weight: 900; padding: 5px 11px; border-radius: 999px;
    display: inline-flex; align-items: center; gap: 5px; letter-spacing: .02em;
  }
  .hvf-pill-quick { background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border); }
  .hvf-pill-short { background: var(--yellow-soft); color: #fcd34d; border: 1px solid var(--yellow-border); }
  .hvf-pill-long { background: var(--blue-soft); color: #7dd3fc; border: 1px solid var(--blue-border); }
  .hvf-pill-blocked { background: var(--red-soft); color: #fca5a5; border: 1px solid var(--red-border); }
  .hvf-roi {
    font-size: 13px; font-weight: 800; color: var(--text);
  }
  .hvf-meta {
    display: flex; flex-wrap: wrap; gap: 6px; font-size: 11px; color: var(--muted);
  }
  .hvf-chip {
    background: var(--surface-2); border: 1px solid var(--border);
    padding: 2px 8px; border-radius: 999px; font-weight: 700; font-variant-numeric: tabular-nums;
  }
  .hvf-reason { font-size: 12px; color: var(--text); line-height: 1.45; }
  .hvf-risk { font-size: 11px; color: #fcd34d; line-height: 1.4; }

  /* Full Size Matrix Bar (EU / US / UK / CM) */
  .size-matrix-bar {
    background: rgba(11, 14, 20, 0.62); border: 1px solid var(--border);
    border-radius: 12px; padding: 10px 12px; display: grid; gap: 8px; min-width: 0;
  }
  .size-bar-head {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 11px; color: var(--muted); font-weight: 700;
  }
  .size-bar-grid {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px;
  }
  .size-cell {
    background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 9px; padding: 7px 9px; min-width: 0;
  }
  .size-cell-k {
    font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--muted);
  }
  .size-val {
    font-size: 14px; font-weight: 800; color: var(--text); margin-top: 2px;
    overflow-wrap: anywhere;
  }
  .size-warn {
    font-size: 11px; color: #fcd34d; background: var(--yellow-soft);
    border: 1px solid var(--yellow-border); border-radius: 8px; padding: 6px 9px; line-height: 1.4;
  }

  .offer-chip {
    display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px;
    padding: 8px 12px; border-radius: 10px;
    background: rgba(245, 158, 11, 0.2); border: 1px solid var(--yellow-border);
    color: #fde68a; font-size: 13px; font-weight: 800;
  }

  /* KPI Grid */
  .kpi-grid {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px;
  }
  .kpi-card {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 11px 12px; min-width: 0;
  }
  .kpi-label {
    font-size: 10px; text-transform: uppercase; letter-spacing: .05em;
    color: var(--muted); font-weight: 700;
  }
  .kpi-val { font-size: 18px; font-weight: 800; margin-top: 4px; }
  .kpi-sub { font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.4; }
  .profit { color: var(--green); }
  .loss { color: var(--red); }
  .warn-txt { color: var(--yellow); }
  .info-txt { color: var(--blue); }

  /* Tags */
  .tag {
    font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 6px;
    display: inline-flex; align-items: center; gap: 4px; line-height: 1.3;
  }
  .tag-HOT { background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border); }
  .tag-MID { background: var(--yellow-soft); color: #fcd34d; border: 1px solid var(--yellow-border); }
  .tag-BRICK, .tag-YOUTH_GS { background: var(--red-soft); color: #fca5a5; border: 1px solid var(--red-border); }
  .tag-SAFE { background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border); }
  .tag-CAUTION { background: var(--yellow-soft); color: #fcd34d; border: 1px solid var(--yellow-border); }
  .tag-HIGH_RISK, .tag-LIKELY_FAKE { background: var(--red-soft); color: #fca5a5; border: 1px solid var(--red-border); }
  .tag-tier-S { background: var(--green-soft); color: #6ee7b7; border: 1px solid var(--green-border); }
  .tag-tier-A { background: var(--blue-soft); color: #7dd3fc; border: 1px solid var(--blue-border); }
  .tag-tier-B { background: var(--surface-2); color: var(--muted); border: 1px solid var(--border); }
  .tag-risk-extreme { background: var(--red-soft); color: #fca5a5; }
  .tag-risk-high { background: var(--yellow-soft); color: #fcd34d; }
  .tag-risk-medium { background: var(--blue-soft); color: #7dd3fc; }

  /* Tables */
  .table-wrap { overflow-x: auto; max-width: 100%; -webkit-overflow-scrolling: touch; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 8px 9px; border-bottom: 1px solid var(--border); white-space: nowrap; }
  th { color: var(--muted); font-size: 10px; text-transform: uppercase; letter-spacing: .05em; font-weight: 700; }
  tbody tr:hover { background: rgba(56, 189, 248, 0.05); }
  tr.best-row { background: rgba(16, 185, 129, 0.1); }
  .td-model { white-space: normal; min-width: 185px; max-width: 280px; }
  .model-name { font-weight: 700; color: var(--text); display: block; line-height: 1.3; }
  .model-sub { font-size: 11px; color: var(--muted); display: block; margin-top: 2px; }

  .reasons-list { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.5; }
  .links-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
  .bm-box { display: grid; gap: 10px; }
  .bm-steps { margin: 0; padding-left: 18px; font-size: 12px; color: var(--muted); line-height: 1.55; }
  .presets-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .preset-btn {
    font-size: 11px; padding: 6px 11px; min-height: 32px; border-radius: 999px;
    background: var(--surface-2); border: 1px solid var(--border);
    color: var(--muted); cursor: pointer; font-weight: 700;
    display: inline-flex; align-items: center;
    transition: border-color .15s, color .15s;
  }
  .preset-btn:hover { color: var(--text); border-color: var(--blue); }

  /* Watchlist Top 150 Controls */
  .wl-controls { display: grid; gap: 10px; margin-bottom: 12px; }
  .wl-filter-row {
    display: grid; grid-template-columns: minmax(0, 2fr) repeat(3, minmax(0, 1fr)) auto; gap: 8px; align-items: center;
  }
  .brand-pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .brand-pill {
    padding: 6px 11px; border-radius: 999px; font-size: 12px; font-weight: 700;
    border: 1px solid var(--border); background: var(--surface-2); color: var(--muted);
    cursor: pointer; transition: all .15s; min-height: 32px;
  }
  .brand-pill:hover { color: var(--text); border-color: var(--blue-border); }
  .brand-pill.active {
    background: var(--blue-soft); color: #7dd3fc; border-color: var(--blue-border);
  }
  .wl-stats {
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between;
    font-size: 12px; color: var(--muted); padding: 8px 11px;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
  }
  .wl-empty {
    text-align: center; padding: 28px 16px; color: var(--muted); font-size: 13px;
    display: grid; gap: 10px; justify-items: center;
  }

  /* Pro Widgets Mounts (Tab 3) */
  .pro-widgets-stack { display: grid; gap: 12px; }
  .pro-widget-mount { min-width: 0; max-width: 100%; }
  .fallback-grid {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 8px;
  }
  .fallback-card {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;
  }
  .fallback-note {
    font-size: 11px; color: var(--muted); margin-top: 8px; line-height: 1.45;
  }

  /* Toast */
  .toast {
    position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%) translateY(20px);
    background: var(--green); color: #042219; font-weight: 800; font-size: 13px;
    padding: 9px 16px; border-radius: 999px; opacity: 0; pointer-events: none;
    transition: all .2s; z-index: 90; max-width: calc(100vw - 24px); text-align: center;
  }
  .toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }

  /* Responsive Breakpoints (1440px Desktop -> Tablet -> 390px Mobile) */
  @media (max-width: 960px) {
    .form-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .sniper-hero-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .wl-filter-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 680px) {
    .nav-tabs { grid-template-columns: 1fr; }
    .form-grid-wide { grid-template-columns: 1fr; }
    .size-bar-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .fallback-grid { grid-template-columns: 1fr; }
    .decision-badges { justify-content: flex-start; }
  }
  @media (max-width: 520px) {
    .wrap { padding: 10px 10px 64px; }
    .topbar { padding: 11px 12px; }
    .brand-title { font-size: 16px; }
    .form-grid { grid-template-columns: 1fr; }
    .sniper-hero-grid { grid-template-columns: 1fr; }
    .kpi-grid { grid-template-columns: 1fr; }
    .wl-filter-row { grid-template-columns: 1fr; }
    .decision-word { font-size: 23px; }
    .hero-val { font-size: 18px; }
  }
  /* Shared Pro Widgets (Capital Allocator 0-1, NDG 2026 Bar, 43-Store Matrix) */
  .panel-box { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px; margin-bottom: 12px; max-width: 100%; }
  .panel-box h3 { margin: 0 0 10px; font-size: 14px; font-weight: 800; line-height: 1.35; }
  .pro-head-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
  .pro-alloc-controls, .pro-filter-stack { display: flex; flex-direction: column; gap: 8px; margin-bottom: 12px; }
  .pro-field-inline { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; font-weight: 700; color: var(--muted); }
  .pills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .pill { background: var(--surface-2); color: var(--muted); border: 1px solid var(--border); border-radius: 999px; padding: 6px 11px; font-size: 12px; font-weight: 700; cursor: pointer; min-height: 32px; transition: all .15s; }
  .pill:hover { color: var(--text); border-color: var(--blue); }
  .pill.active { background: var(--blue-soft); color: var(--blue); border-color: rgba(56,189,248,.5); }
  .pill.hot.active { background: var(--green-soft); color: var(--green); border-color: rgba(16,185,129,.5); }
  .pill.shield.active { background: var(--yellow-soft); color: #fcd34d; border-color: rgba(245,158,11,.5); }
  .pf-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 8px; margin: 10px 0 12px; }
  .pf-kpi-card { background: var(--surface-2); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; min-width: 0; }
  .metric-label { font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 700; }
  .pf-kpi-val { font-size: 19px; font-weight: 800; margin-top: 3px; font-variant-numeric: tabular-nums; }
  .metric-sub, .pro-sub { font-size: 11px; color: var(--muted); margin-top: 3px; line-height: 1.35; }
  .pro-mono { font-family: var(--mono); font-size: 12px; }
  .pro-btn-sm { padding: 5px 9px; font-size: 11px; min-height: 30px; }
  .btn-buy { background: var(--green); color: #042219; border-color: var(--green); }
  .pro-brand-wrap { display: flex; flex-wrap: wrap; gap: 4px; max-width: 240px; white-space: normal; }
  .pro-mini-brand { font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 5px; background: var(--surface-2); border: 1px solid var(--border); color: var(--text); }
  .pro-traps-box { margin-top: 10px; padding: 10px 12px; border-radius: 10px; background: rgba(239,68,68,.09); border: 1px solid rgba(239,68,68,.35); }
  .pro-traps-title { font-size: 12px; font-weight: 800; color: #fca5a5; margin-bottom: 6px; }
  .pro-traps-list { display: flex; flex-wrap: wrap; gap: 6px; }
  .pro-trap-item { font-size: 11px; color: #fecaca; background: rgba(0,0,0,.22); padding: 4px 8px; border-radius: 6px; }
  .pro-ndg-summary { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
  .pro-ndg-track-wrap { position: relative; margin: 8px 0 4px; }
  .ndg-bar-track, .pro-ndg-track { position: relative; height: 14px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); overflow: hidden; }
  .ndg-bar-fill { height: 100%; border-radius: 999px; transition: width .25s ease; background: var(--green); }
  .ndg-bar-fill.warn { background: var(--yellow); }
  .ndg-bar-fill.danger { background: #f97316; }
  .ndg-bar-fill.crit { background: var(--red); }
  .pro-ndg-tick { position: absolute; top: 0; bottom: 0; width: 2px; background: rgba(237,242,247,.38); pointer-events: none; }
  .pro-ndg-ticks-labels { display: flex; justify-content: space-between; font-size: 10px; color: var(--muted); margin-top: 4px; font-variant-numeric: tabular-nums; }
  .pro-ndg-sim-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 10px; font-size: 12px; color: var(--muted); }
  .pro-range { flex: 1 1 160px; accent-color: var(--blue); min-height: 28px; }
  .fin-banner { padding: 10px 12px; border-radius: 10px; font-size: 12px; font-weight: 700; margin-top: 8px; border: 1px solid var(--border); line-height: 1.4; }
  .fin-banner.ok { background: var(--green-soft); color: #6ee7b7; border-color: rgba(16,185,129,.4); }
  .fin-banner.warning { background: var(--yellow-soft); color: #fcd34d; border-color: rgba(245,158,11,.45); }
  .fin-banner.high, .fin-banner.danger, .fin-banner.critical { background: var(--red-soft); color: #fca5a5; border-color: rgba(239,68,68,.5); }
  .tag-af-SAFE, .tag-grade-S, .tag-customs-eu { background: var(--green-soft); color: #6ee7b7; border: 1px solid rgba(16,185,129,.35); }
  .tag-af-CAUTION, .tag-grade-B, .tag-bench, .tag-customs-ddp { background: var(--yellow-soft); color: #fcd34d; border: 1px solid rgba(245,158,11,.4); }
  .tag-af-HIGH_RISK, .tag-af-LIKELY_FAKE, .tag-customs-ddu { background: var(--red-soft); color: #fca5a5; border: 1px solid rgba(239,68,68,.5); }
  .tag-best-plat, .tag-grade-A, .tag-score { background: var(--blue-soft); color: #7dd3fc; border: 1px solid rgba(56,189,248,.4); }
  .filter-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .empty { text-align: center; padding: 24px 12px; color: var(--muted); background: var(--surface-2); border: 1px dashed var(--border); border-radius: 12px; font-size: 13px; }
  @media (max-width: 560px) {
    .pf-kpis { grid-template-columns: 1fr 1fr; }
    .pro-brand-wrap { max-width: 170px; }
  }
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <h1 class="brand-title">⚡ Quick-Flip Live Evaluator</h1>
      <span class="pill-badge">TOP ${modelCount} SKU • 6 PLATFORM • CŁO UK/EU • MATRYCA 6 MAREK • ANTI-FAKE • HOLD VS FLIP</span>
    </div>
    <div class="topbar-actions">
      <a class="btn" href="index.html">← Dashboard</a>
      <button type="button" class="btn" id="btnReset">Wyczyść</button>
    </div>
  </header>

  <nav class="nav-tabs" role="tablist" aria-label="Główne widoki Quick-Flip">
    <button type="button" class="nav-tab active" id="tabBtnEvaluator" role="tab" aria-selected="true" aria-controls="evaluatorPanel" data-tab="evaluator">
      <span>⚡ Sniper Evaluator &amp; Karta Decyzji</span>
    </button>
    <button type="button" class="nav-tab" id="tabBtnWatchlist" role="tab" aria-selected="false" aria-controls="watchlist150Panel" data-tab="watchlist">
      <span>📋 Watchlista Top ${modelCount} SKU</span>
      <span class="tab-count" id="watchlistTabCount">${modelCount}</span>
    </button>
    <button type="button" class="nav-tab" id="tabBtnProWidgets" role="tab" aria-selected="false" aria-controls="proWidgetsPanel" data-tab="prowidgets">
      <span>💼 Alokator Kapitału, NDG 2026 &amp; 43 Sklepy</span>
    </button>
  </nav>

  <!-- ZAKŁADKA 1: SNIPER EVALUATOR & KARTA DECYZJI -->
  <div id="evaluatorPanel" class="tab-panel" role="tabpanel" aria-labelledby="tabBtnEvaluator">
    <section class="panel" aria-label="Dane oferty">
      <h2>
        <span>🔎 Wpisz ofertę lub wyślij 1 klikiem z Bookmarkletu</span>
        <span id="benchMatchTag" style="font-size:11px;color:var(--muted);"></span>
      </h2>
      <div class="presets-row" aria-label="Przykładowe oferty testowe">
        <button type="button" class="preset-btn" data-preset="vinted_ok">⚡ Vinted Dunk Panda 275 zł</button>
        <button type="button" class="preset-btn" data-preset="bstn_eu">🇪🇺 BSTN NB 9060 105 €</button>
        <button type="button" class="preset-btn" data-preset="aj4_hold">💎 AJ4 Military Black (Hold vs Flip)</button>
        <button type="button" class="preset-btn" data-preset="uk_trap">🇬🇧 Footpatrol UK AJ4 £145 (cło!)</button>
        <button type="button" class="preset-btn" data-preset="fake_trap">🛡️ OLX Fejk 1:1 320 zł</button>
      </div>
      <div class="form-grid">
        <label>Cena zakupu
          <input type="number" step="0.01" min="0" id="qPrice" class="input" placeholder="np. 275" value="275">
        </label>
        <label>Waluta
          <select id="qCurrency" class="select">
            <option value="PLN" selected>PLN (zł)</option>
            <option value="EUR">EUR (€)</option>
            <option value="GBP">GBP (£)</option>
            <option value="USD">USD ($)</option>
          </select>
        </label>
        <label>SKU / Style Code (Top ${modelCount})
          <input type="text" id="qSku" class="input" list="top150Skus" placeholder="np. DD1391-100" value="DD1391-100" style="font-family:var(--mono);">
          <datalist id="top150Skus"></datalist>
        </label>
        <label>Rozmiar (EU / US / UK / CM / GS)
          <input type="text" id="qSize" class="input" placeholder="np. 43, US 10.5, UK 9, 44 2/3, 6.5Y, L" value="43">
        </label>
        <label>Sklep / Źródło
          <select id="qSource" class="select">
            <option value="vinted" selected>Vinted PL (P2P)</option>
            <option value="olx">OLX.pl (P2P)</option>
            <option value="allegro_lokalnie">Allegro Lokalnie (P2P)</option>
            <option value="pl_domestic">Sklep PL (eobuwie / Sizeer / Zalando)</option>
            <option value="bstn_eu">BSTN DE (EUR — 0% cła)</option>
            <option value="end_clothing_eu">END. Clothing EU (EUR — DDP)</option>
            <option value="end_clothing_uk">END. Clothing UK (GBP — DDU cło/VAT)</option>
            <option value="footpatrol_uk">Footpatrol UK (GBP — DDU cło/VAT)</option>
            <option value="size_uk">size? UK (GBP — DDU cło/VAT)</option>
            <option value="sns_eu">SNS EU (EUR — 0% cła)</option>
            <option value="svd_eu">SVD ES (EUR — 0% cła)</option>
            <option value="asphaltgold_eu">Asphaltgold DE (EUR — 0% cła)</option>
            <option value="afew_eu">AFEW Store DE (EUR — 0% cła)</option>
            <option value="einhalb43_eu">43einhalb DE (EUR — 0% cła)</option>
            <option value="overkill_eu">Overkill DE (EUR — 0% cła)</option>
            <option value="naked_cph_eu">Naked CPH (EUR — 0% cła)</option>
            <option value="kith_eu">Kith EU (EUR — 0% cła)</option>
            <option value="footshop_eu">Footshop CZ/EU (EUR — 0% cła)</option>
            <option value="queens_eu">Queens CZ/EU (EUR — 0% cła)</option>
            <option value="sneakerbaas_eu">Sneakerbaas NL (EUR — 0% cła)</option>
            <option value="shinzo_eu">Shinzo Paris FR (EUR — 0% cła)</option>
            <option value="slamjam_eu">Slam Jam IT (EUR — 0% cła)</option>
            <option value="solebox_eu">Solebox DE (EUR — 0% cła)</option>
            <option value="footlocker_eu">Foot Locker EU (EUR — 0% cła)</option>
            <option value="asos_eu">ASOS EU (EUR — DDP w cenie)</option>
            <option value="courir_eu">Courir FR (EUR — 0% cła)</option>
          </select>
        </label>
        <label>Stan towaru
          <select id="qCondition" class="select">
            <option value="DS" selected>DS (Nowe z pudełkiem i metką)</option>
            <option value="NEW_NO_TAG">Nowe bez metki</option>
            <option value="NO_BOX">Nowe bez pudełka (NO BOX)</option>
            <option value="B_GRADE">B-Grade / drobna wada</option>
            <option value="USED">Używane (USED)</option>
          </select>
        </label>
        <label>Tryb podatkowy PL
          <select id="qTaxMode" class="select">
            <option value="ryczalt_3" selected>JDG Ryczałt 3%</option>
            <option value="none">Bez podatku / Brutto</option>
            <option value="private_6m">Prywatnie &gt;6 mies. (0%)</option>
            <option value="ndg_pit12">NDG (PIT 12% od dochodu)</option>
            <option value="jdg_skala">JDG Skala (21%)</option>
            <option value="jdg_liniowy">JDG Liniowy (23,9%)</option>
          </select>
        </label>
        <label>Własna cena sprzedaży (PLN, opcjonalnie)
          <input type="number" step="1" min="0" id="qResale" class="input" placeholder="Auto z Top ${modelCount}">
        </label>
      </div>
      <div class="form-grid-wide">
        <label>Tytuł ogłoszenia / modelu
          <input type="text" id="qTitle" class="input" placeholder="np. Nike Dunk Low Retro Panda DD1391-100" value="Nike Dunk Low Retro Panda DD1391-100">
        </label>
        <label>Opis ogłoszenia (opcjonalnie — analizowany przez Anti-Fake)
          <textarea id="qDesc" class="textarea" placeholder="Wklej opis z Vinted/OLX (wykrywa 1:1, LJR, bez pudełka i paragonu, BLIK poza Vinted)..."></textarea>
        </label>
      </div>
      <input type="hidden" id="qUrl" value="">
    </section>

    <!-- SNIPER DEAL CARD & KPI STRIP -->
    <section id="decisionCard" aria-label="Sniper Deal Card — wynik oceny"></section>
    <section class="kpi-grid" id="kpiCards" aria-label="Kluczowe wskaźniki finansowe i ryzyka"></section>

    <section class="panel" aria-label="Porównanie 6 platform sprzedaży">
      <h2>📊 Porównanie realnego Net Profit &amp; ROI na 6 platformach PL / EU</h2>
      <div class="table-wrap" id="platformsTable"></div>
    </section>

    <section class="panel" id="antiFakePanel" aria-label="Tarcza Anti-Fake i Legit Check">
      <h2>🛡️ Tarcza Anti-Fake &amp; Checklista Legit Check</h2>
      <div id="antiFakeBox"></div>
    </section>

    <!-- ONE-CLICK BROWSER BOOKMARKLET -->
    <section class="panel" id="bookmarkletPanel" aria-label="One-Click Browser Bookmarklet">
      <h2>🔖 One-Click Browser Bookmarklet (Vinted, OLX, eobuwie, BSTN, END, Footpatrol)</h2>
      <div class="bm-box">
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;">
          <a id="bookmarkletLink" class="btn-bm" href="#" draggable="true" title="Przeciągnij na pasek zakładek!">⚡ Quick-Flip Sniper</a>
          <button type="button" class="btn" id="btnCopyBm">📋 Kopiuj kod bookmarkletu (na telefon / Safari)</button>
        </div>
        <label style="display:flex;flex-direction:column;gap:4px;font-size:11px;color:var(--muted);font-weight:600;">
          Docelowy URL tej strony Quick-Flip (domyślnie bieżący adres):
          <input type="url" id="bmTargetUrl" class="input" style="font-size:12px;font-family:var(--mono);">
        </label>
        <ol class="bm-steps">
          <li><b>Komputer (Chrome / Edge / Firefox / Safari):</b> przeciągnij przycisk <b>⚡ Quick-Flip Sniper</b> na pasek zakładek.</li>
          <li><b>Telefon (iOS / Android):</b> kliknij <b>Kopiuj kod</b>, dodaj dowolną zakładkę i wklej kod w pole URL.</li>
          <li>Otwórz dowolną ofertę na <b>Vinted, OLX, eobuwie, BSTN, END, Footpatrol, size?</b> i kliknij zakładkę — skrypt <b>read-only</b> (zero dostępu do ciasteczek/sesji!) odczyta cenę, walutę, SKU i rozmiar, otwierając gotową decyzję <b>KUP / NEGOCJUJ / OMIŃ</b>.</li>
        </ol>
      </div>
    </section>
  </div>

  <!-- ZAKŁADKA 2: INTERAKTYWNA WATCHLISTA TOP 150 SKU -->
  <section id="watchlist150Panel" class="tab-panel" role="tabpanel" aria-labelledby="tabBtnWatchlist" hidden>
    <div class="panel">
      <h2>
        <span>📋 Watchlista Top ${modelCount} SKU — Progi Break-Even &amp; Target Buy</span>
        <span id="wlResultBadge" class="pill-badge">${modelCount} / ${modelCount} SKU</span>
      </h2>
      <div class="wl-controls">
        <div class="wl-filter-row">
          <input type="search" id="wlSearch" class="input" placeholder="Szukaj po SKU (np. DD1391-100, U9060MAC), modelu lub kolorystyce..." aria-label="Szukaj w Watchliście Top ${modelCount} SKU">
          <select id="wlTierFilter" class="select" aria-label="Filtr Demand Tier">
            <option value="ALL">Tier: Wszystkie (S / A / B)</option>
            <option value="S">Tier S (Top Hype)</option>
            <option value="A">Tier A (Wysoki popyt)</option>
            <option value="B">Tier B (Stabilny)</option>
          </select>
          <select id="wlRiskFilter" class="select" aria-label="Filtr ryzyka podróbki">
            <option value="ALL">Fake Risk: Wszystkie</option>
            <option value="extreme">Fake: Extreme</option>
            <option value="high">Fake: High</option>
            <option value="medium">Fake: Medium</option>
          </select>
          <select id="wlSort" class="select" aria-label="Sortowanie listy modeli">
            <option value="target_asc">Sortuj: Target Buy ↑</option>
            <option value="resale_desc">Sortuj: Resell HOT ↓</option>
            <option value="days_asc">Sortuj: Rotacja ↑</option>
            <option value="retail_desc">Sortuj: Retail ↓</option>
          </select>
          <button type="button" class="btn" id="wlResetFilters">Resetuj</button>
        </div>
        <div class="brand-pills" id="wlBrandPills" role="group" aria-label="Filtr marek"></div>
        <div class="wl-stats" id="wlStatsBar"></div>
      </div>
      <div class="table-wrap" id="watchlistTableWrap"></div>
    </div>
  </section>

  <!-- ZAKŁADKA 3: ALOKATOR KAPITAŁU, NDG 2026 & 43 SKLEPY -->
  <section id="proWidgetsPanel" class="tab-panel" role="tabpanel" aria-labelledby="tabBtnProWidgets" hidden>
    <div class="pro-widgets-stack">
      <div id="qfCapitalAllocatorMount" class="pro-widget-mount" aria-label="Alokator Kapitału"></div>
      <div id="qfNdgBarMount" class="pro-widget-mount" aria-label="Monitor limitu NDG 2026 i DAC7"></div>
      <div id="qfStoreMatrixMount" class="pro-widget-mount" aria-label="Macierz 43 sklepów Tier 1–3"></div>
    </div>
  </section>
</div>
<div class="toast" id="toast" role="status" aria-live="polite"></div>

<script>
var EMBEDDED_BENCHMARKS = globalThis.EMBEDDED_BENCHMARKS = /*BENCHMARKS_DATA*/${safeInlineJson(benchmarks)};
${safeInlineScript(bundleJs)}
;(function() {
  const QF = globalThis.PerelkiQuickFlip;
  const BM = globalThis.PerelkiBookmarklet;
  const HVF = globalThis.PerelkiHoldVsFlip;
  const BSM = globalThis.PerelkiBrandSizeMatrix;

  const esc = s => String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
  const fmtPln = n => Number.isFinite(Number(n)) ? \`\${Number(n).toFixed(2).replace(/\\.00$/, '')} zł\` : '—';
  const fmtPct = n => Number.isFinite(Number(n)) ? \`\${Number(n).toFixed(1).replace(/\\.0$/, '')}%\` : '—';

  const MODELS = (EMBEDDED_BENCHMARKS && Array.isArray(EMBEDDED_BENCHMARKS.models)) ? EMBEDDED_BENCHMARKS.models : [];
  const MODEL_BY_SKU = new Map();
  MODELS.forEach(m => {
    if (m && m.sku) MODEL_BY_SKU.set(String(m.sku).toUpperCase(), m);
  });

  function showToast(msg) {
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(t._tm);
    t._tm = setTimeout(() => t.classList.remove('show'), 2400);
  }

  // Wypełnij podpowiedzi Top 150 SKU
  const dl = document.getElementById('top150Skus');
  if (dl && MODELS.length) {
    dl.innerHTML = MODELS.map(m =>
      \`<option value="\${esc(m.sku)}">\${esc(m.brand)} \${esc(m.model)} (\${esc(m.colorway)}) — HOT target \${m.sizes && m.sizes.HOT ? m.sizes.HOT.target_buy_pln : '?'} zł</option>\`
    ).join('');
  }

  // ========================================================================
  // PRZEŁĄCZNIK ZAKŁADEK (Evaluator / Watchlista Top 150 / Pro Widgets)
  // ========================================================================
  const TAB_PANELS = {
    evaluator: document.getElementById('evaluatorPanel'),
    watchlist: document.getElementById('watchlist150Panel'),
    prowidgets: document.getElementById('proWidgetsPanel'),
  };
  const TAB_BUTTONS = Array.from(document.querySelectorAll('[data-tab]'));

  function switchTab(tabId) {
    if (!TAB_PANELS[tabId]) return;
    TAB_BUTTONS.forEach(btn => {
      const isActive = btn.getAttribute('data-tab') === tabId;
      btn.classList.toggle('active', isActive);
      btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    });
    Object.keys(TAB_PANELS).forEach(key => {
      TAB_PANELS[key].hidden = key !== tabId;
    });
    if (tabId === 'prowidgets') {
      mountProWidgets();
    }
  }

  TAB_BUTTONS.forEach(btn => {
    btn.addEventListener('click', () => switchTab(btn.getAttribute('data-tab')));
  });

  // ========================================================================
  // ZAKŁADKA 1: SNIPER EVALUATOR + DEAL CARD + HOLD-VS-FLIP + SIZE MATRIX
  // ========================================================================
  const PRESETS = {
    vinted_ok: { price: 275, currency: 'PLN', sku: 'DD1391-100', size: '43', source: 'vinted', condition: 'DS', title: 'Nike Dunk Low Retro Panda DD1391-100', desc: 'Oryginał z fakturą Nike SNKRS, pudełko i paragon w komplecie.', resale: '' },
    bstn_eu: { price: 105, currency: 'EUR', sku: 'U9060MAC', size: '43', source: 'bstn_eu', condition: 'DS', title: 'New Balance 9060 Sea Salt U9060MAC', desc: '', resale: '' },
    aj4_hold: { price: 1090, currency: 'PLN', sku: 'DH6927-111', size: '43', source: 'pl_domestic', condition: 'DS', title: 'Air Jordan 4 Retro Military Black DH6927-111', desc: 'Deadstock OG All z oficjalnej dystrybucji.', resale: '' },
    uk_trap: { price: 145, currency: 'GBP', sku: 'DH6927-111', size: '43', source: 'footpatrol_uk', condition: 'DS', title: 'Air Jordan 4 Retro Military Black DH6927-111', desc: '', resale: '1050' },
    fake_trap: { price: 320, currency: 'PLN', sku: 'DH6927-111', size: '43', source: 'olx', condition: 'DS', title: 'Air Jordan 4 Military Black 1:1 EU 43', desc: 'Prezent bez dowodu zakupu, bez pudełka i paragonu, LJR batch.', resale: '' },
  };

  function applyInputValues(v) {
    if (v.price !== undefined) document.getElementById('qPrice').value = v.price === '' ? '' : v.price;
    if (v.currency) document.getElementById('qCurrency').value = v.currency;
    if (v.sku !== undefined) document.getElementById('qSku').value = v.sku || '';
    if (v.size !== undefined) document.getElementById('qSize').value = v.size || '';
    if (v.source) {
      const sel = document.getElementById('qSource');
      if ([...sel.options].some(o => o.value === v.source)) sel.value = v.source;
    }
    if (v.condition) document.getElementById('qCondition').value = v.condition;
    if (v.title !== undefined) document.getElementById('qTitle').value = v.title || '';
    if (v.desc !== undefined || v.description !== undefined) document.getElementById('qDesc').value = v.desc ?? v.description ?? '';
    if (v.resale !== undefined) document.getElementById('qResale').value = v.resale || '';
    if (v.url !== undefined) document.getElementById('qUrl').value = v.url || '';
  }

  function renderCustomsBadge(ic) {
    if (!ic) return '';
    if (ic.isNonEuDdu) {
      return \`<span class="badge-customs badge-uk-ddu">🇬🇧 UK DDU +VAT/cło (+\${fmtPln(ic.totalImportExtrasPln)})</span>\`;
    }
    if (ic.zone === 'UK_DDP') {
      return '<span class="badge-customs badge-ddp">🇬🇧 UK DDP • 0 zł dopłat</span>';
    }
    if (ic.zone === 'EU') {
      return '<span class="badge-customs badge-eu">🇪🇺 0% cła UE</span>';
    }
    return '<span class="badge-customs badge-eu">🇵🇱 PL • 0% cła</span>';
  }

  function renderSizeMatrixBar(res, rawSize) {
    const sl = res.sizeLiquidity || {};
    let conv = sl.conversion;
    if ((!conv || !conv.valid) && BSM && rawSize) {
      conv = BSM.convertSize(rawSize, {
        brand: res.input.brand || (res.benchmark ? res.benchmark.brand : ''),
        sku: res.input.sku || '',
        title: res.input.title || '',
        gender: sl.gender || 'u',
      });
    }
    const liqCode = sl.liquidityCode || sl.tier || 'MID';
    const brandLbl = (conv && conv.brandLabel) || sl.brandLabel || (res.input.brand || 'Uniwersalna');
    const daysTxt = Number.isFinite(Number(sl.estSellDays)) ? \`~\${sl.estSellDays} dni\` : '—';

    if (conv && conv.valid && conv.isApparel) {
      return \`
        <div class="size-matrix-bar" aria-label="Mapa rozmiarów odzieży">
          <div class="size-bar-head">
            <span>📏 Rozmiarówka odzieży • \${esc(brandLbl)}</span>
            <span><span class="tag tag-\${esc(liqCode)}">\${esc(liqCode)}</span> <b class="num">\${esc(daysTxt)}</b></span>
          </div>
          <div class="size-bar-grid">
            <div class="size-cell"><div class="size-cell-k">Rozmiar</div><div class="size-val">\${esc(conv.eu || sl.sizeNormalized || '—')}</div></div>
            <div class="size-cell"><div class="size-cell-k">Kategoria</div><div class="size-val">Apparel</div></div>
            <div class="size-cell"><div class="size-cell-k">Płynność</div><div class="size-val">\${esc(liqCode)}</div></div>
            <div class="size-cell"><div class="size-cell-k">Szac. obrót</div><div class="size-val">\${esc(daysTxt)}</div></div>
          </div>
        </div>\`;
    }

    let euText = '—';
    let usMwText = '—';
    let ukText = '—';
    let cmJpText = '—';

    if (conv && conv.valid) {
      euText = conv.eu ? \`EU \${conv.eu}\` : (sl.sizeNormalized || '—');
      if (conv.us != null) {
        if (conv.isYouthGS) {
          usMwText = \`\${conv.usLabel || (conv.us + 'Y')} (GS)\`;
        } else {
          const mat = BSM && typeof BSM.getBrandMatrix === 'function' ? BSM.getBrandMatrix(conv.brand) : null;
          const offset = mat && Number.isFinite(mat.womenUsOffset) ? mat.womenUsOffset : 1.5;
          if (conv.gender === 'women') {
            const mEq = Number((conv.us - offset).toFixed(1));
            usMwText = mEq >= 3.5 ? \`W \${conv.us} / M \${mEq}\` : \`US W \${conv.us}\`;
          } else {
            const wEq = Number((conv.us + offset).toFixed(1));
            usMwText = wEq <= 15.5 ? \`M \${conv.us} / W \${wEq}\` : \`US M \${conv.us}\`;
          }
        }
      }
      ukText = conv.uk != null ? \`UK \${conv.uk}\` : '—';
      if (conv.cm != null && conv.jp != null) cmJpText = \`\${conv.cm} cm / JP \${conv.jp}\`;
      else if (conv.cm != null) cmJpText = \`\${conv.cm} cm\`;
      else if (conv.jp != null) cmJpText = \`JP \${conv.jp}\`;
    } else if (sl.sizeNormalized) {
      euText = sl.sizeNormalized;
    }

    const warns = [];
    if (conv && conv.mensShiftWarningPl) warns.push(conv.mensShiftWarningPl);
    if (Array.isArray(sl.warningsPl)) {
      sl.warningsPl.forEach(w => { if (w && !warns.includes(w)) warns.push(w); });
    }
    const warnHtml = warns.length
      ? \`<div class="size-warn">⚠️ \${warns.map(esc).join(' • ')}</div>\`
      : '';

    return \`
      <div class="size-matrix-bar" aria-label="Pełna mapa rozmiarów EU US UK CM">
        <div class="size-bar-head">
          <span>📏 Matryca rozmiarów • <b>\${esc(brandLbl)}</b>\${conv && conv.gender ? \` (\${esc(conv.gender.toUpperCase())})\` : ''}</span>
          <span><span class="tag tag-\${esc(liqCode)}">\${esc(liqCode)}</span> <b class="num" style="color:var(--text);">\${esc(daysTxt)}</b></span>
        </div>
        <div class="size-bar-grid">
          <div class="size-cell"><div class="size-cell-k">EU</div><div class="size-val">\${esc(euText)}</div></div>
          <div class="size-cell"><div class="size-cell-k">US M / W</div><div class="size-val">\${esc(usMwText)}</div></div>
          <div class="size-cell"><div class="size-cell-k">UK</div><div class="size-val">\${esc(ukText)}</div></div>
          <div class="size-cell"><div class="size-cell-k">CM / JP</div><div class="size-val">\${esc(cmJpText)}</div></div>
        </div>
        \${warnHtml}
      </div>\`;
  }

  function computeHoldVsFlip(res, input) {
    if (!HVF || typeof HVF.adviseHoldVsFlip !== 'function') return null;
    if (res.antiFake && res.antiFake.isBlocked) {
      return { blocked: true, reasonPl: 'Blokada Anti-Fake — nie kupuj ani nie trzymaj pary z ryzykiem podróbki.' };
    }
    if (!res.thresholds || res.thresholds.marketResalePln <= 0 || !res.bestPlatform) {
      return { missingPrice: true };
    }
    try {
      return HVF.adviseHoldVsFlip({
        sku: res.input.sku || input.sku,
        brand: res.input.brand || (res.benchmark ? res.benchmark.brand : ''),
        title: res.input.title || input.title,
        size: input.size || (res.sizeLiquidity ? res.sizeLiquidity.sizeNormalized : '43'),
        buyCostPln: res.importCost.effectiveLandedCostPln,
        marketResalePln: res.thresholds.marketResalePln,
        currentNetProfitPln: res.bestPlatform.netProfitPln,
        condition: input.condition,
        taxMode: input.taxMode,
        platform: res.bestPlatform.platform,
        estSellDays: res.sizeLiquidity ? res.sizeLiquidity.estSellDays : undefined,
      }, { benchmarks: EMBEDDED_BENCHMARKS });
    } catch {
      return null;
    }
  }

  function renderHoldVsFlipStrip(hvf) {
    if (!hvf) return '';
    if (hvf.blocked) {
      return \`
        <div class="hvf-strip" aria-label="Rekomendacja Hold vs Flip">
          <div class="hvf-top">
            <div class="hvf-left">
              <span class="hvf-pill hvf-pill-blocked">⛔ HOLD-VS-FLIP ZABLOKOWANY</span>
            </div>
          </div>
          <div class="hvf-reason">\${esc(hvf.reasonPl)}</div>
        </div>\`;
    }
    if (hvf.missingPrice) {
      return \`
        <div class="hvf-strip" aria-label="Rekomendacja Hold vs Flip">
          <div class="hvf-top">
            <div class="hvf-left">
              <span class="hvf-pill hvf-pill-short">⏳ HOLD-VS-FLIP</span>
              <span class="hvf-roi" style="color:var(--muted);">Brak ceny rynkowej</span>
            </div>
          </div>
          <div class="hvf-reason" style="color:var(--muted);">Wybierz model z Top \${MODELS.length} SKU lub wpisz własną cenę sprzedaży, aby policzyć rekomendację Hold-vs-Flip oraz Annualized ROI %.</div>
        </div>\`;
    }

    const recMap = {
      QUICK_FLIP: { cls: 'hvf-pill-quick', label: '⚡ QUICK FLIP TERAZ' },
      SHORT_HOLD: { cls: 'hvf-pill-short', label: '⏳ SHORT HOLD (1–3m)' },
      LONG_HOLD: { cls: 'hvf-pill-long', label: '💎 LONG HOLD (6m+)' },
    };
    const meta = recMap[hvf.recommendation] || recMap.QUICK_FLIP;
    const activeSc = hvf.scenarios && hvf.scenarios[hvf.recommendation] ? hvf.scenarios[hvf.recommendation] : null;
    const annRoi = activeSc ? activeSc.annualizedRoiPct : 0;
    const cmp = hvf.annualizedRoiComparison || {};
    const reasonText = (hvf.reasonsPl && hvf.reasonsPl[0]) || hvf.summaryPl || '';
    const riskText = (hvf.risksPl && hvf.risksPl[0]) || '';

    return \`
      <div class="hvf-strip" aria-label="Rekomendacja Hold vs Flip">
        <div class="hvf-top">
          <div class="hvf-left">
            <span class="hvf-pill \${meta.cls}">\${meta.label}</span>
            <span class="hvf-roi">Annualized ROI: <span class="\${annRoi >= 0 ? 'profit' : 'loss'}">\${fmtPct(annRoi)}/rok</span></span>
          </div>
          <div class="hvf-meta">
            <span class="hvf-chip">Quick: \${fmtPct(cmp.QUICK_FLIP)}</span>
            <span class="hvf-chip">Short: \${fmtPct(cmp.SHORT_HOLD)}</span>
            <span class="hvf-chip">Long: \${fmtPct(cmp.LONG_HOLD)}</span>
            <span class="hvf-chip">\${esc(hvf.input ? hvf.input.quarter : '')} • Pewność \${esc(hvf.confidence)}%</span>
          </div>
        </div>
        <div class="hvf-reason">\${esc(reasonText)}</div>
        \${riskText ? \`<div class="hvf-risk">⚠️ \${esc(riskText)}</div>\` : ''}
      </div>\`;
  }

  function evaluateAndRender() {
    const input = {
      price: Number(document.getElementById('qPrice').value || 0),
      currency: document.getElementById('qCurrency').value,
      sku: document.getElementById('qSku').value.trim(),
      size: document.getElementById('qSize').value.trim(),
      source: document.getElementById('qSource').value,
      condition: document.getElementById('qCondition').value,
      taxMode: document.getElementById('qTaxMode').value,
      resalePricePln: Number(document.getElementById('qResale').value || 0) || undefined,
      title: document.getElementById('qTitle').value.trim(),
      description: document.getElementById('qDesc').value.trim(),
      url: document.getElementById('qUrl').value.trim(),
    };

    const res = QF.evaluateQuickFlip(input, { benchmarks: EMBEDDED_BENCHMARKS });
    const hvf = computeHoldVsFlip(res, input);
    const bp = res.bestPlatform;
    const ic = res.importCost;
    const af = res.antiFake;
    const icon = res.decision === 'KUP' ? '🟢' : (res.decision === 'NEGOCJUJ' ? '🟡' : '🔴');

    const benchTag = document.getElementById('benchMatchTag');
    benchTag.textContent = res.benchmark
      ? \`Top \${MODELS.length} Match: \${res.benchmark.brand} \${res.benchmark.model} (\${res.benchmark.sku}) • Tier \${res.benchmark.demandTier}\`
      : \`Poza bazą Top \${MODELS.length} — wpisz szac. cenę sprzedaży\`;

    const offerChip = res.suggestedOfferPln
      ? \`<div class="offer-chip">💬 Sugerowana kontroferta: <b>\${res.suggestedOfferPln} zł</b> (próg Target Buy: \${res.thresholds.targetBuyPln} zł)</div>\`
      : '';

    const origLink = input.url && /^https?:\\/\\//i.test(input.url)
      ? \`<a class="btn" href="\${esc(input.url)}" target="_blank" rel="noopener noreferrer">Otwórz źródło ↗</a>\`
      : '';

    const afIcon = af.verdict === 'SAFE' ? '🛡️' : (af.verdict === 'CAUTION' ? '⚠️' : '🚨');
    const netClass = bp ? (bp.netProfitPln >= 0 ? 'profit' : 'loss') : '';
    const roiClass = bp ? (bp.roiPct >= 25 ? 'profit' : (bp.roiPct > 0 ? 'warn-txt' : 'loss')) : '';

    document.getElementById('decisionCard').innerHTML = \`
      <div class="decision-banner \${esc(res.color)}">
        <div class="decision-head">
          <div class="decision-left">
            <div class="decision-word">
              <span>\${icon} \${esc(res.decision)}</span>
              \${res.cautionRequired && res.decision === 'KUP' ? '<span class="tag tag-CAUTION">ZROBIĆ LC!</span>' : ''}
            </div>
            <div class="decision-model">
              <span>\${esc(res.input.title)}</span>
              \${res.input.sku ? \`<span class="sku-pill">\${esc(res.input.sku)}</span>\` : ''}
              \${res.benchmark && res.benchmark.demandTier ? \`<span class="tag tag-tier-\${esc(res.benchmark.demandTier)}">Tier \${esc(res.benchmark.demandTier)}</span>\` : ''}
            </div>
          </div>
          <div class="decision-badges">
            <span class="decision-score">Quick-Flip Score: <b>\${res.quickScore}/100</b></span>
            \${renderCustomsBadge(ic)}
            <span class="tag tag-\${esc(af.verdict)}" style="padding:5px 10px;border-radius:999px;">\${afIcon} \${esc(af.verdict)} • \${af.riskScore}/100</span>
          </div>
        </div>

        <div class="sniper-hero-grid">
          <div class="hero-cell">
            <div class="hero-label">Zysk netto (po 6 platformach + cło)</div>
            <div class="hero-val \${netClass}">\${bp ? \`\${bp.netProfitPln >= 0 ? '+' : ''}\${fmtPln(bp.netProfitPln)}\` : '—'}</div>
            <div class="hero-sub">\${bp ? \`Najlepsza: \${esc(bp.platformLabel)}\` : 'Brak wyceny rynkowej'}</div>
          </div>
          <div class="hero-cell">
            <div class="hero-label">Realny ROI %</div>
            <div class="hero-val \${roiClass}">\${bp ? fmtPct(bp.roiPct) : '—'}</div>
            <div class="hero-sub">Rynek: <b>\${res.thresholds.marketResalePln ? fmtPln(res.thresholds.marketResalePln) : '—'}</b></div>
          </div>
          <div class="hero-cell">
            <div class="hero-label">Pełny Koszt Lądowania</div>
            <div class="hero-val">\${fmtPln(ic.effectiveLandedCostPln)}</div>
            <div class="hero-sub">\${ic.totalImportExtrasPln > 0 ? \`<span class="loss">Cło/VAT/odpr.: +\${fmtPln(ic.totalImportExtrasPln)}</span>\` : \`Towar \${fmtPln(ic.goodsPln)} + wys. \${fmtPln(ic.shippingPln)}\`}</div>
          </div>
          <div class="hero-cell">
            <div class="hero-label">Tarcza Anti-Fake</div>
            <div class="hero-val"><span class="tag tag-\${esc(af.verdict)}" style="font-size:13px;">\${esc(af.verdict)}</span> <span style="font-size:15px;">\${af.riskScore}/100</span></div>
            <div class="hero-sub">\${af.flags.length ? \`\${af.flags.length} flag(i) ryzyka\` : 'Brak wykrytych flag podróbki'}</div>
          </div>
        </div>

        \${renderHoldVsFlipStrip(hvf)}
        \${renderSizeMatrixBar(res, input.size)}
        \${offerChip}

        <ul class="reasons-list">\${res.reasonsPl.map(r => \`<li>\${esc(r)}</li>\`).join('')}</ul>
        <div class="links-row">
          \${origLink}
          <a class="btn" href="\${esc(res.lookupLinks.stockx)}" target="_blank" rel="noopener noreferrer">StockX ↗</a>
          <a class="btn" href="\${esc(res.lookupLinks.vinted)}" target="_blank" rel="noopener noreferrer">Vinted PL ↗</a>
          <a class="btn" href="\${esc(res.lookupLinks.goat)}" target="_blank" rel="noopener noreferrer">GOAT ↗</a>
          <a class="btn" href="\${esc(res.lookupLinks.klekt)}" target="_blank" rel="noopener noreferrer">Klekt ↗</a>
        </div>
      </div>\`;

    const hvfActive = hvf && hvf.scenarios && hvf.recommendation ? hvf.scenarios[hvf.recommendation] : null;
    document.getElementById('kpiCards').innerHTML = \`
      <div class="kpi-card">
        <div class="kpi-label">Koszt Lądowania &amp; Strefa Celna</div>
        <div class="kpi-val">\${fmtPln(ic.effectiveLandedCostPln)}</div>
        <div class="kpi-sub">Towar \${fmtPln(ic.goodsPln)} + wys. \${fmtPln(ic.shippingPln)}\${ic.totalImportExtrasPln > 0 ? \` + <b class="loss">cło/VAT +\${fmtPln(ic.totalImportExtrasPln)}</b>\` : ' • 0 zł cła'}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Najlepsza Platforma (\${esc(bp ? bp.platformLabel : '—')})</div>
        <div class="kpi-val \${netClass}">\${bp ? \`\${bp.netProfitPln >= 0 ? '+' : ''}\${fmtPln(bp.netProfitPln)}\` : '—'}</div>
        <div class="kpi-sub">\${bp ? \`ROI \${fmtPct(bp.roiPct)} • opłaty -\${fmtPln(bp.totalSellingCostsPln)} • podatek -\${fmtPln(bp.taxPln)}\` : 'Podaj cenę odsprzedaży'}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Progi Zakupu &amp; Płynność</div>
        <div class="kpi-val"><span class="tag tag-\${esc(res.sizeLiquidity.liquidityCode || res.sizeLiquidity.tier)}">\${esc(res.sizeLiquidity.liquidityCode || res.sizeLiquidity.tier)}</span> <span style="font-size:14px;">~\${res.sizeLiquidity.estSellDays} dni</span></div>
        <div class="kpi-sub">Target Buy: <b>\${res.thresholds.targetBuyPln ? fmtPln(res.thresholds.targetBuyPln) : '—'}</b> • Break-Even: <b>\${res.thresholds.breakEvenBuyPln ? fmtPln(res.thresholds.breakEvenBuyPln) : '—'}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Hold-vs-Flip (Zysk Ekon.)</div>
        <div class="kpi-val \${hvfActive && hvfActive.economicNetProfitPln >= 0 ? 'info-txt' : 'loss'}">\${hvfActive ? \`\${hvfActive.economicNetProfitPln >= 0 ? '+' : ''}\${fmtPln(hvfActive.economicNetProfitPln)}\` : '—'}</div>
        <div class="kpi-sub">\${hvfActive ? \`\${esc(hvf.recommendationLabelPl)} • Ann. ROI \${fmtPct(hvfActive.annualizedRoiPct)}/rok\` : (hvf && hvf.blocked ? 'Blokada Anti-Fake' : 'Brak wyceny rynkowej')}</div>
      </div>\`;

    const pRows = res.allPlatforms.map((p, i) => \`
      <tr class="\${i === 0 ? 'best-row' : ''}">
        <td><b>\${i === 0 ? '🏆 ' : ''}\${esc(p.platform_label)}</b>\${p.level_note ? \` <span style="color:var(--muted);font-size:10px;">(\${esc(p.level_note)})</span>\` : ''}</td>
        <td>\${fmtPln(p.effective_sale_pln)}</td>
        <td>-\${fmtPln(p.total_selling_costs_pln)}</td>
        <td>-\${fmtPln(p.tax_pln)}</td>
        <td class="\${p.net_profit_pln >= 0 ? 'profit' : 'loss'}" style="font-weight:800;">\${p.net_profit_pln >= 0 ? '+' : ''}\${fmtPln(p.net_profit_pln)}</td>
        <td style="font-weight:700;">\${fmtPct(p.roi_pct)}</td>
      </tr>\`).join('');
    const ineligRows = res.ineligiblePlatforms.map(p => \`
      <tr style="opacity:.55;">
        <td>\${esc(p.platform_label)}</td><td colspan="5">\${esc(p.ineligible_reason || 'Niedostępna')}</td>
      </tr>\`).join('');
    document.getElementById('platformsTable').innerHTML = (pRows || ineligRows)
      ? \`<table><thead><tr><th>Platforma</th><th>Sprzedaż</th><th>Opłaty + wys. + FX</th><th>Podatek</th><th>Zysk netto</th><th>ROI %</th></tr></thead><tbody>\${pRows}\${ineligRows}</tbody></table>\`
      : '<div style="font-size:12px;color:var(--muted);">Brak ceny rynkowej — wpisz szacowaną cenę sprzedaży powyżej.</div>';

    const impWarn = ic.warningPl ? \`<div style="font-size:12px;margin-bottom:8px;color:var(--muted);">\${esc(ic.warningPl)}</div>\` : '';
    const flagsHtml = af.flags.length
      ? \`<ul class="reasons-list" style="margin-bottom:8px;">\${af.flags.map(f => \`<li><b>[\${esc(f.severity.toUpperCase())} +\${f.points}]</b> \${esc(f.reason)}</li>\`).join('')}</ul>\`
      : '<div style="font-size:12px;color:var(--green);margin-bottom:6px;">✅ Brak wykrytych flag podróbki lub scamu.</div>';
    const checksHtml = af.recommendedChecks.length
      ? \`<div style="font-size:12px;font-weight:700;margin-bottom:4px;">Checklista Legit Check przed zakupem:</div><ul class="reasons-list">\${af.recommendedChecks.map(c => \`<li>\${esc(c)}</li>\`).join('')}</ul>\`
      : '';
    document.getElementById('antiFakeBox').innerHTML = impWarn + flagsHtml + checksHtml;
  }

  // ========================================================================
  // ZAKŁADKA 2: INTERAKTYWNA WATCHLISTA TOP 150 SKU
  // ========================================================================
  const BRAND_ORDER = ['ALL', 'Nike', 'Jordan', 'adidas', 'New Balance', 'Asics', 'Salomon'];
  const PLATFORM_LABELS = {
    vinted: 'Vinted PL',
    olx: 'OLX.pl',
    allegro_lokalnie: 'Allegro Lok.',
    stockx: 'StockX',
    goat: 'GOAT',
    klekt_restocks: 'Klekt',
  };
  const wlState = {
    search: '',
    brand: 'ALL',
    tier: 'ALL',
    risk: 'ALL',
    sort: 'target_asc',
  };

  function defaultHotSizeForModel(m) {
    if (!m) return '43';
    if (m.category === 'apparel') return 'L';
    const b = String(m.brand || '').toLowerCase();
    const g = String(m.gender || 'u').toLowerCase();
    if (g === 'w') {
      if (b === 'adidas' || b === 'salomon') return '38 2/3';
      return '38.5';
    }
    if (b === 'adidas' || b === 'salomon') return '43 1/3';
    if (b === 'asics') return '43.5';
    return '43';
  }

  function renderBrandPills() {
    const counts = { ALL: MODELS.length };
    MODELS.forEach(m => { counts[m.brand] = (counts[m.brand] || 0) + 1; });
    const wrap = document.getElementById('wlBrandPills');
    wrap.innerHTML = BRAND_ORDER.map(b => {
      const lbl = b === 'ALL' ? 'Wszystkie' : b;
      const cnt = counts[b] || 0;
      const active = wlState.brand === b ? ' active' : '';
      return \`<button type="button" class="brand-pill\${active}" data-brand="\${esc(b)}" aria-pressed="\${wlState.brand === b ? 'true' : 'false'}">\${esc(lbl)} <span class="num">(\${cnt})</span></button>\`;
    }).join('');
  }

  function renderWatchlist() {
    const q = wlState.search.trim().toLowerCase();
    const filtered = MODELS.filter(m => {
      if (wlState.brand !== 'ALL' && m.brand !== wlState.brand) return false;
      if (wlState.tier !== 'ALL' && m.demand_tier !== wlState.tier) return false;
      if (wlState.risk !== 'ALL' && String(m.fake_risk_level || '').toLowerCase() !== wlState.risk) return false;
      if (q) {
        const hay = [
          m.sku,
          ...(Array.isArray(m.alt_skus) ? m.alt_skus : []),
          m.brand,
          m.model,
          m.colorway,
          m.id,
        ].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      const ah = (a.sizes && a.sizes.HOT) || {};
      const bh = (b.sizes && b.sizes.HOT) || {};
      if (wlState.sort === 'resale_desc') return (bh.market_resale_pln || 0) - (ah.market_resale_pln || 0);
      if (wlState.sort === 'days_asc') return (ah.est_sell_days || 999) - (bh.est_sell_days || 999) || (ah.target_buy_pln || 0) - (bh.target_buy_pln || 0);
      if (wlState.sort === 'retail_desc') return (b.retail_pln || 0) - (a.retail_pln || 0);
      return (ah.target_buy_pln || 0) - (bh.target_buy_pln || 0);
    });

    const badge = document.getElementById('wlResultBadge');
    if (badge) badge.textContent = \`\${filtered.length} / \${MODELS.length} SKU\`;

    const avgTarget = filtered.length
      ? Math.round(filtered.reduce((s, m) => s + ((m.sizes && m.sizes.HOT && m.sizes.HOT.target_buy_pln) || 0), 0) / filtered.length)
      : 0;
    const avgDays = filtered.length
      ? (filtered.reduce((s, m) => s + ((m.sizes && m.sizes.HOT && m.sizes.HOT.est_sell_days) || 0), 0) / filtered.length).toFixed(1)
      : '—';
    const tierSCount = filtered.filter(m => m.demand_tier === 'S').length;

    document.getElementById('wlStatsBar').innerHTML = \`
      <span>Wyświetlono <b class="num" style="color:var(--text);">\${filtered.length}</b> z <b class="num">\${MODELS.length}</b> modeli (Tier S: <b class="num profit">\${tierSCount}</b>)</span>
      <span>Śr. Target Buy HOT: <b class="num profit">\${avgTarget ? fmtPln(avgTarget) : '—'}</b> • Śr. rotacja HOT: <b class="num info-txt">\${avgDays} dni</b></span>\`;

    const wrap = document.getElementById('watchlistTableWrap');
    if (!filtered.length) {
      wrap.innerHTML = \`
        <div class="wl-empty">
          <div>Brak modeli spełniających wybrane filtry.</div>
          <button type="button" class="btn btn-eval" data-wl-clear="1">Wyczyść filtry Watchlisty</button>
        </div>\`;
      return;
    }

    const rowsHtml = filtered.map(m => {
      const h = (m.sizes && m.sizes.HOT) || {};
      const mid = (m.sizes && m.sizes.MID) || {};
      const br = (m.sizes && m.sizes.BRICK) || {};
      const risk = String(m.fake_risk_level || 'medium').toLowerCase();
      const plat = PLATFORM_LABELS[m.best_platform_hint] || m.best_platform_hint || 'Vinted PL';
      return \`
        <tr>
          <td>
            <div style="display:flex;flex-direction:column;gap:3px;">
              <span style="font-family:var(--mono);font-weight:700;color:var(--text);">\${esc(m.sku)}</span>
              <span style="display:flex;gap:4px;align-items:center;">
                <span class="tag tag-tier-\${esc(m.demand_tier)}" style="font-size:10px;padding:1px 6px;">\${esc(m.demand_tier)}</span>
                <span class="tag tag-risk-\${esc(risk)}" style="font-size:10px;padding:1px 6px;">\${esc(risk.toUpperCase())}</span>
              </span>
            </div>
          </td>
          <td class="td-model">
            <span class="model-name">\${esc(m.brand)} \${esc(m.model)}</span>
            <span class="model-sub">\${esc(m.colorway)} • Retail \${m.retail_pln ? fmtPln(m.retail_pln) : '—'}</span>
          </td>
          <td>
            <b class="profit">\${h.market_resale_pln ?? '—'}</b>
            <span style="color:var(--muted);"> / \${mid.market_resale_pln ?? '—'} / \${br.market_resale_pln ?? '—'} zł</span>
          </td>
          <td>\${h.break_even_buy_pln ? fmtPln(h.break_even_buy_pln) : '—'}</td>
          <td class="profit" style="font-weight:800;">\${h.target_buy_pln ? fmtPln(h.target_buy_pln) : '—'}</td>
          <td>~\${h.est_sell_days ?? '—'} dni</td>
          <td>\${esc(plat)}</td>
          <td>
            <button type="button" class="btn btn-eval" data-eval-sku="\${esc(m.sku)}" aria-label="Oceń \${esc(m.brand)} \${esc(m.model)} \${esc(m.sku)}">⚡ Oceń</button>
          </td>
        </tr>\`;
    }).join('');

    wrap.innerHTML = \`
      <table>
        <thead>
          <tr>
            <th>SKU</th>
            <th>Model</th>
            <th>Resell HOT / MID / BRICK</th>
            <th>Break-Even HOT</th>
            <th>Target Buy HOT</th>
            <th>Rotacja</th>
            <th>Platforma</th>
            <th>Akcja</th>
          </tr>
        </thead>
        <tbody>\${rowsHtml}</tbody>
      </table>\`;
  }

  function loadWatchlistModelToEvaluator(sku) {
    const m = MODEL_BY_SKU.get(String(sku || '').toUpperCase());
    if (!m) return;
    const hotTarget = m.sizes && m.sizes.HOT ? m.sizes.HOT.target_buy_pln : 300;
    applyInputValues({
      price: hotTarget,
      currency: 'PLN',
      sku: m.sku,
      size: defaultHotSizeForModel(m),
      source: 'pl_domestic',
      condition: 'DS',
      title: \`\${m.brand} \${m.model} \${m.colorway} \${m.sku}\`,
      desc: '',
      resale: '',
      url: '',
    });
    evaluateAndRender();
    switchTab('evaluator');
    if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
    showToast(\`Załadowano \${m.brand} \${m.model} (\${m.sku}) do Sniper Evaluatora!\`);
  }

  document.getElementById('wlSearch').addEventListener('input', e => {
    wlState.search = e.target.value;
    renderWatchlist();
  });
  document.getElementById('wlTierFilter').addEventListener('change', e => {
    wlState.tier = e.target.value;
    renderWatchlist();
  });
  document.getElementById('wlRiskFilter').addEventListener('change', e => {
    wlState.risk = e.target.value;
    renderWatchlist();
  });
  document.getElementById('wlSort').addEventListener('change', e => {
    wlState.sort = e.target.value;
    renderWatchlist();
  });
  document.getElementById('wlBrandPills').addEventListener('click', e => {
    const btn = e.target.closest('[data-brand]');
    if (!btn) return;
    wlState.brand = btn.getAttribute('data-brand');
    renderBrandPills();
    renderWatchlist();
  });

  function resetWatchlistFilters() {
    wlState.search = '';
    wlState.brand = 'ALL';
    wlState.tier = 'ALL';
    wlState.risk = 'ALL';
    wlState.sort = 'target_asc';
    document.getElementById('wlSearch').value = '';
    document.getElementById('wlTierFilter').value = 'ALL';
    document.getElementById('wlRiskFilter').value = 'ALL';
    document.getElementById('wlSort').value = 'target_asc';
    renderBrandPills();
    renderWatchlist();
  }
  document.getElementById('wlResetFilters').addEventListener('click', resetWatchlistFilters);
  document.getElementById('watchlistTableWrap').addEventListener('click', e => {
    const evalBtn = e.target.closest('[data-eval-sku]');
    if (evalBtn) {
      loadWatchlistModelToEvaluator(evalBtn.getAttribute('data-eval-sku'));
      return;
    }
    const clearBtn = e.target.closest('[data-wl-clear]');
    if (clearBtn) resetWatchlistFilters();
  });

  // ========================================================================
  // ZAKŁADKA 3: PRO WIDGETS (Alokator Kapitału, NDG 2026 & 43 Sklepy)
  // ========================================================================
  function renderProWidgetsFallbacks(capEl, ndgEl, storeEl) {
    const CA = globalThis.PerelkiCapitalAllocator;
    const TX = globalThis.PerelkiTaxPL;
    const SM = globalThis.PerelkiStoreSmokeMatrix;

    if (capEl && (!capEl.innerHTML.trim() || capEl.dataset.fallback === '1')) {
      capEl.dataset.fallback = '1';
      const tiers = CA && Array.isArray(CA.DEFAULT_BUDGET_TIERS) ? CA.DEFAULT_BUDGET_TIERS : [2000, 5000, 10000];
      const profiles = CA && CA.STRATEGY_PROFILES ? Object.keys(CA.STRATEGY_PROFILES).length : 3;
      capEl.innerHTML = \`
        <section class="panel">
          <h2><span>💼 Alokator Kapitału (Knapsack 0-1 Optimizer)</span><span class="pill-badge">SILNIK GOTOWY</span></h2>
          <div class="fallback-grid">
            <div class="fallback-card"><div class="kpi-label">Progi budżetu</div><div class="kpi-val num">\${tiers.map(t => t + ' zł').join(' / ')}</div></div>
            <div class="fallback-card"><div class="kpi-label">Profile strategii</div><div class="kpi-val num">\${profiles} profile</div></div>
            <div class="fallback-card"><div class="kpi-label">Ochrona ryzyka</div><div class="kpi-val profit">Anti-Fake &amp; GS Lock</div></div>
          </div>
          <div class="fallback-note">Silnik <code>PerelkiCapitalAllocator</code> jest osadzony offline. Pełny interaktywny widget montuje się automatycznie po dołączeniu <code>scripts/ui_pro_widgets.js</code>.</div>
        </section>\`;
    }

    if (ndgEl && (!ndgEl.innerHTML.trim() || ndgEl.dataset.fallback === '1')) {
      ndgEl.dataset.fallback = '1';
      const cfg2026 = TX && TX.YEAR_PRESETS && TX.YEAR_PRESETS[2026] ? TX.YEAR_PRESETS[2026] : { minWagePln: 4806, quarterlyMultiplier: 2.25, vatExemptionPln: 240000 };
      const qLimit = (cfg2026.minWagePln * cfg2026.quarterlyMultiplier).toFixed(2);
      const dac7 = TX && TX.DAC7_LIMITS ? TX.DAC7_LIMITS : { maxTransactionsPerYear: 30, maxRevenueEurPerYear: 2000 };
      ndgEl.innerHTML = \`
        <section class="panel">
          <h2><span>🧾 Monitor NDG 2026 &amp; Próg DAC7 (PL)</span><span class="pill-badge">USTAWA 2026</span></h2>
          <div class="fallback-grid">
            <div class="fallback-card"><div class="kpi-label">Limit NDG 2026 (225% min.)</div><div class="kpi-val num profit">\${qLimit} zł / kw.</div></div>
            <div class="fallback-card"><div class="kpi-label">Próg raportowania DAC7</div><div class="kpi-val num warn-txt">\${dac7.maxTransactionsPerYear} trans. lub \${dac7.maxRevenueEurPerYear} €</div></div>
            <div class="fallback-card"><div class="kpi-label">Zwolnienie VAT 2026</div><div class="kpi-val num info-txt">\${cfg2026.vatExemptionPln} zł / rok</div></div>
          </div>
          <div class="fallback-note">Silnik <code>PerelkiTaxPL</code> jest osadzony offline. Interaktywny pasek limitu NDG 2026 i eksport CSV PIT-36 montuje się automatycznie przez <code>PerelkiUiProWidgets</code>.</div>
        </section>\`;
    }

    if (storeEl && (!storeEl.innerHTML.trim() || storeEl.dataset.fallback === '1')) {
      storeEl.dataset.fallback = '1';
      const catalog = SM && Array.isArray(SM.MASTER_43_STORE_CATALOG) ? SM.MASTER_43_STORE_CATALOG : [];
      const t1 = catalog.filter(s => s.tier === 1).length;
      const t2 = catalog.filter(s => s.tier === 2).length;
      const t3 = catalog.filter(s => s.tier === 3).length;
      storeEl.innerHTML = \`
        <section class="panel">
          <h2><span>🏪 Macierz Rolloutu 43 Sklepów (Tier 1 / 2 / 3)</span><span class="pill-badge">\${catalog.length || 43} SKLEPÓW</span></h2>
          <div class="fallback-grid">
            <div class="fallback-card"><div class="kpi-label">Tier 1 (Direct HTTP / Day-1)</div><div class="kpi-val num profit">\${t1 || 20} sklepów</div></div>
            <div class="fallback-card"><div class="kpi-label">Tier 2 (Header / Cookie)</div><div class="kpi-val num warn-txt">\${t2 || 13} sklepów</div></div>
            <div class="fallback-card"><div class="kpi-label">Tier 3 (Playwright / WAF)</div><div class="kpi-val num loss">\${t3 || 10} sklepów</div></div>
          </div>
          <div class="fallback-note">Silnik <code>PerelkiStoreSmokeMatrix</code> jest osadzony offline. Interaktywna tabela filtrów Tier 1–3 i generator komend CLI montują się automatycznie przez <code>PerelkiUiProWidgets</code>.</div>
        </section>\`;
    }
  }

  function mountProWidgets() {
    const capEl = document.getElementById('qfCapitalAllocatorMount');
    const ndgEl = document.getElementById('qfNdgBarMount');
    const storeEl = document.getElementById('qfStoreMatrixMount');
    const W = globalThis.PerelkiUiProWidgets;

    if (W && typeof W === 'object') {
      let storedPf = [];
      try {
        const rawPf = localStorage.getItem('perelki_flip_portfolio_v1');
        if (rawPf) {
          const parsedPf = JSON.parse(rawPf);
          storedPf = Array.isArray(parsedPf) ? parsedPf : (Array.isArray(parsedPf.items) ? parsedPf.items : []);
        }
      } catch { storedPf = []; }
      const ctx = {
        benchmarks: EMBEDDED_BENCHMARKS,
        portfolioItems: storedPf,
        storeCatalog: globalThis.PerelkiStoreSmokeMatrix ? globalThis.PerelkiStoreSmokeMatrix.MASTER_43_STORE_CATALOG : [],
        allocator: globalThis.PerelkiCapitalAllocator,
        taxPl: globalThis.PerelkiTaxPL,
        storeMatrix: globalThis.PerelkiStoreSmokeMatrix,
        holdVsFlip: HVF,
        onCopyCommand: (cmd) => {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(cmd).then(() => showToast('Skopiowano komendę Tier 1!')).catch(() => showToast('Skopiuj komendę ręcznie'));
          } else {
            showToast('Komenda Tier 1 gotowa do skopiowania');
          }
        },
      };
      const tryMount = (el, fns) => {
        if (!el || el.dataset.proWidgetMounted === '1') return false;
        for (const fnName of fns) {
          if (typeof W[fnName] === 'function') {
            try {
              el.dataset.fallback = '0';
              W[fnName](el, ctx);
              el.dataset.proWidgetMounted = '1';
              return true;
            } catch (err) {
              console.warn('Pro widget mount error:', fnName, err);
            }
          }
        }
        return false;
      };

      const m1 = tryMount(capEl, ['mountCapitalAllocator', 'renderCapitalAllocator']);
      const m2 = tryMount(ndgEl, ['mountNdg2026Bar', 'mountNdgBar', 'mountNdgMonitor', 'mountTaxNdgBar', 'renderNdgBar']);
      const m3 = tryMount(storeEl, ['mountStoreCoverageMatrix', 'mountStoreMatrix', 'mountStoreSmokeMatrix', 'mountStoreRolloutMatrix', 'renderStoreMatrix']);

      if (!m1 && !m2 && !m3) {
        const allFn = W.mountQuickFlipWidgets || W.mountAll || W.init;
        if (typeof allFn === 'function') {
          try {
            allFn({
              capitalAllocatorEl: capEl,
              ndgBarEl: ndgEl,
              storeMatrixEl: storeEl,
              ...ctx,
            });
            [capEl, ndgEl, storeEl].forEach(el => {
              if (el && el.innerHTML.trim()) {
                el.dataset.fallback = '0';
                el.dataset.proWidgetMounted = '1';
              }
            });
          } catch (err) {
            console.warn('Pro widgets mountAll error:', err);
          }
        }
      }
    }

    renderProWidgetsFallbacks(capEl, ndgEl, storeEl);
  }

  // ========================================================================
  // BOOKMARKLET & FORMULARZ — ZDARZENIA I INICJALIZACJA
  // ========================================================================
  function updateBookmarklet() {
    const urlInput = document.getElementById('bmTargetUrl');
    const target = urlInput.value.trim() || BM.DEFAULT_EVALUATOR_URL;
    try {
      const uri = BM.buildBookmarkletUri(target);
      const a = document.getElementById('bookmarkletLink');
      a.setAttribute('href', uri);
      a.dataset.uri = uri;
    } catch {
      showToast('URL musi zaczynać się od https://, http:// lub file://');
    }
  }

  ['qPrice', 'qCurrency', 'qSku', 'qSize', 'qSource', 'qCondition', 'qTaxMode', 'qResale', 'qTitle', 'qDesc'].forEach(id => {
    document.getElementById(id).addEventListener('input', evaluateAndRender);
    document.getElementById(id).addEventListener('change', evaluateAndRender);
  });
  document.getElementById('qSource').addEventListener('change', e => {
    const s = e.target.value;
    if (s.endsWith('_uk')) document.getElementById('qCurrency').value = 'GBP';
    else if (s.endsWith('_eu')) document.getElementById('qCurrency').value = 'EUR';
    else document.getElementById('qCurrency').value = 'PLN';
    evaluateAndRender();
  });
  document.querySelectorAll('[data-preset]').forEach(btn => {
    btn.addEventListener('click', () => {
      const p = PRESETS[btn.getAttribute('data-preset')];
      if (p) { applyInputValues(p); evaluateAndRender(); }
    });
  });
  document.getElementById('btnReset').addEventListener('click', () => {
    applyInputValues({ price: '', currency: 'PLN', sku: '', size: '', source: 'vinted', condition: 'DS', title: '', desc: '', resale: '', url: '' });
    evaluateAndRender();
  });

  const currentCleanUrl = /^https?:\\/\\//i.test(location.href) ? location.href.split('?')[0] : BM.DEFAULT_EVALUATOR_URL;
  document.getElementById('bmTargetUrl').value = currentCleanUrl;
  document.getElementById('bmTargetUrl').addEventListener('input', updateBookmarklet);
  updateBookmarklet();

  document.getElementById('btnCopyBm').addEventListener('click', () => {
    const uri = document.getElementById('bookmarkletLink').dataset.uri || '';
    if (!uri) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(uri).then(() => showToast('Skopiowano kod Bookmarkletu!')).catch(() => showToast('Skopiuj ręcznie z linku'));
    } else {
      showToast('Przeciągnij przycisk na pasek zakładek');
    }
  });

  if (location.search && location.search.length > 1) {
    const parsed = BM.parseQueryParams(location.search);
    if (parsed.price || parsed.sku || parsed.title) {
      applyInputValues(parsed);
    }
  }

  evaluateAndRender();
  renderBrandPills();
  renderWatchlist();
  mountProWidgets();
})();
</script>
</body>
</html>
`;

  const outPath = path.join(ROOT, 'scanner', 'quick_flip.html');
  fs.writeFileSync(outPath, html, 'utf8');
  return { outPath, bytes: Buffer.byteLength(html, 'utf8') };
}

if (require.main === module) {
  const res = buildQuickFlipHtml();
  console.log(`Built ${res.outPath} (${res.bytes} bytes)`);
}

module.exports = { buildQuickFlipHtml };

#!/usr/bin/env node
/**
 * Generator samowystarczalnej, mobilnej aplikacji `scanner/quick_flip.html`.
 *
 * Wstrzykuje bezpośrednio moduły UMD (`platform_fees.js`, `import_cost_calc.js`,
 * `antifake_detector.js`, `quick_flip_evaluator.js`, `quick_flip_bookmarklet.js`)
 * oraz bazę Top 50 `data/resell_benchmarks.json` — dzięki czemu strona działa 100% offline,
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

function buildQuickFlipHtml() {
  const benchmarks = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/resell_benchmarks.json'), 'utf8'));
  const bundleJs = [
    readScript('scripts/platform_fees.js'),
    readScript('scripts/import_cost_calc.js'),
    readScript('scripts/antifake_detector.js'),
    readScript('scripts/brand_size_matrix.js'),
    readScript('scripts/quick_flip_evaluator.js'),
    readScript('scripts/quick_flip_bookmarklet.js'),
  ].join('\n;\n');

  const html = `<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src https: data:; base-uri 'none'; form-action 'none'">
<title>⚡ Perełki Quick-Flip Live Evaluator &amp; Bookmarklet</title>
<style>
  :root {
    --bg: #0b0e14; --surface: #131823; --surface-2: #1b2232; --border: #263044;
    --text: #edf2f7; --muted: #94a3b8;
    --green: #10b981; --green-soft: rgba(16,185,129,.16);
    --yellow: #f59e0b; --yellow-soft: rgba(245,158,11,.16);
    --red: #ef4444; --red-soft: rgba(239,68,68,.16);
    --blue: #38bdf8; --blue-soft: rgba(56,189,248,.15);
    --radius: 14px;
    --font: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: var(--font); -webkit-font-smoothing: antialiased; }
  a { color: inherit; text-decoration: none; }
  .wrap { max-width: 960px; margin: 0 auto; padding: 12px 12px 64px; }
  .topbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    padding: 12px 14px; margin-bottom: 12px;
    background: linear-gradient(135deg, #131a29, #101622);
    border: 1px solid var(--border); border-radius: var(--radius);
  }
  .brand { font-size: 17px; font-weight: 800; display: flex; align-items: center; gap: 8px; }
  .pill-badge { font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 999px; background: var(--green-soft); color: var(--green); border: 1px solid rgba(16,185,129,.35); }
  .panel { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px; margin-bottom: 12px; }
  .panel h2 { margin: 0 0 10px; font-size: 14px; font-weight: 800; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }
  .form-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 11px; font-weight: 600; color: var(--muted); }
  .input, .select, .textarea {
    background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
    border-radius: 10px; padding: 9px 10px; font-size: 14px; font-family: inherit; min-height: 40px; width: 100%;
  }
  .textarea { min-height: 54px; resize: vertical; font-size: 12px; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    padding: 9px 13px; border-radius: 10px; font-size: 13px; font-weight: 700;
    border: 1px solid var(--border); background: var(--surface-2); color: var(--text); cursor: pointer; min-height: 38px;
  }
  .btn:hover { border-color: var(--blue); }
  .btn-primary { background: var(--green); color: #042219; border-color: var(--green); }
  .btn-bm {
    background: linear-gradient(135deg, #10b981, #38bdf8); color: #041b16; border: none;
    font-weight: 900; padding: 11px 18px; border-radius: 999px; cursor: grab; box-shadow: 0 4px 16px rgba(16,185,129,.35);
  }
  .btn-bm:active { cursor: grabbing; }

  /* Decision Card */
  .decision-banner {
    border-radius: var(--radius); padding: 16px; margin-bottom: 12px;
    border: 2px solid var(--border); display: grid; gap: 10px;
  }
  .decision-banner.green { background: linear-gradient(135deg, rgba(16,185,129,.22), rgba(16,185,129,.06)); border-color: var(--green); }
  .decision-banner.yellow { background: linear-gradient(135deg, rgba(245,158,11,.22), rgba(245,158,11,.06)); border-color: var(--yellow); }
  .decision-banner.red { background: linear-gradient(135deg, rgba(239,68,68,.22), rgba(239,68,68,.06)); border-color: var(--red); }
  .decision-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; }
  .decision-word { font-size: 28px; font-weight: 900; letter-spacing: .02em; display: flex; align-items: center; gap: 10px; }
  .decision-score { font-size: 14px; font-weight: 800; padding: 5px 11px; border-radius: 999px; background: rgba(0,0,0,.3); border: 1px solid rgba(255,255,255,.15); }
  .offer-chip {
    display: inline-flex; align-items: center; gap: 6px; padding: 8px 12px; border-radius: 10px;
    background: rgba(245,158,11,.22); border: 1px solid rgba(245,158,11,.55); color: #fde68a; font-size: 13px; font-weight: 800;
  }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 8px; margin-bottom: 12px; }
  .kpi-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; }
  .kpi-label { font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-weight: 700; }
  .kpi-val { font-size: 19px; font-weight: 800; margin-top: 3px; }
  .kpi-sub { font-size: 11px; color: var(--muted); margin-top: 3px; }
  .profit { color: var(--green); }
  .loss { color: var(--red); }
  .warn-txt { color: var(--yellow); }

  .tag { font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 6px; display: inline-block; }
  .tag-HOT { background: var(--green-soft); color: #6ee7b7; }
  .tag-MID { background: var(--yellow-soft); color: #fcd34d; }
  .tag-BRICK, .tag-YOUTH_GS { background: var(--red-soft); color: #fca5a5; }
  .tag-SAFE { background: var(--green-soft); color: #6ee7b7; }
  .tag-CAUTION { background: var(--yellow-soft); color: #fcd34d; }
  .tag-HIGH_RISK, .tag-LIKELY_FAKE { background: var(--red-soft); color: #fca5a5; }

  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 8px 9px; border-bottom: 1px solid var(--border); white-space: nowrap; }
  th { color: var(--muted); font-size: 10px; text-transform: uppercase; letter-spacing: .05em; }
  tr.best-row { background: rgba(16,185,129,.1); }
  .reasons-list { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.45; }
  .links-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .bm-box { display: grid; gap: 10px; }
  .bm-steps { margin: 0; padding-left: 18px; font-size: 12px; color: var(--muted); line-height: 1.55; }
  .presets-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .preset-btn { font-size: 11px; padding: 5px 9px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); color: var(--muted); cursor: pointer; font-weight: 600; }
  .preset-btn:hover { color: var(--text); border-color: var(--blue); }
  .toast {
    position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%) translateY(20px);
    background: var(--green); color: #042219; font-weight: 800; font-size: 13px;
    padding: 9px 16px; border-radius: 999px; opacity: 0; pointer-events: none; transition: all .2s; z-index: 90;
  }
  .toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <span>⚡ Quick-Flip Live Evaluator</span>
      <span class="pill-badge">6 PLATFORM • CŁO UK/EU • MATRYCA 6 MAREK • ANTI-FAKE</span>
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      <a class="btn" href="index.html" style="font-size:12px;padding:6px 10px;min-height:32px;">← Dashboard</a>
      <button type="button" class="btn" id="btnReset" style="font-size:12px;padding:6px 10px;min-height:32px;">Wyczyść</button>
    </div>
  </header>

  <section class="panel" aria-label="Dane oferty">
    <h2><span>🔎 Wpisz ofertę lub wyślij 1 klikiem z Bookmarkletu</span><span id="benchMatchTag" style="font-size:11px;color:var(--muted);"></span></h2>
    <div class="presets-row">
      <button type="button" class="preset-btn" data-preset="vinted_ok">⚡ Przykład: Vinted Dunk Panda 275 zł</button>
      <button type="button" class="preset-btn" data-preset="bstn_eu">🇪🇺 Przykład: BSTN NB 9060 105 €</button>
      <button type="button" class="preset-btn" data-preset="uk_trap">🇬🇧 Przykład: Footpatrol UK AJ4 £145 (pułapka cła!)</button>
      <button type="button" class="preset-btn" data-preset="fake_trap">🛡️ Przykład: OLX Fejk 1:1 320 zł</button>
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
      <label>SKU / Style Code
        <input type="text" id="qSku" class="input" list="top50Skus" placeholder="np. DD1391-100" value="DD1391-100" style="font-family:var(--mono);">
        <datalist id="top50Skus"></datalist>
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
          <option value="courir_eu">Courir FR (EUR — 0% cła)</option>
          <option value="solebox_eu">Solebox DE (EUR — 0% cła)</option>
          <option value="footlocker_eu">Foot Locker EU (EUR — 0% cła)</option>
          <option value="asos_eu">ASOS EU (EUR — DDP w cenie)</option>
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
        <input type="number" step="1" min="0" id="qResale" class="input" placeholder="Auto z Top 50">
      </label>
    </div>
    <div class="form-grid" style="margin-top:8px;">
      <label style="grid-column: span 2;">Tytuł ogłoszenia / modelu
        <input type="text" id="qTitle" class="input" placeholder="np. Nike Dunk Low Retro Panda DD1391-100" value="Nike Dunk Low Retro Panda DD1391-100">
      </label>
      <label style="grid-column: span 2;">Opis ogłoszenia (opcjonalnie — analizowany przez Anti-Fake)
        <textarea id="qDesc" class="textarea" placeholder="Wklej opis z Vinted/OLX (wykrywa 1:1, LJR, bez pudełka i paragonu, BLIK poza Vinted)..."></textarea>
      </label>
    </div>
    <input type="hidden" id="qUrl" value="">
  </section>

  <!-- LIVE DECISION CARD -->
  <section id="decisionCard"></section>
  <section class="kpi-grid" id="kpiCards"></section>

  <section class="panel">
    <h2>📊 Porównanie realnego Net Profit &amp; ROI na 6 platformach PL / EU</h2>
    <div class="table-wrap" id="platformsTable"></div>
  </section>

  <section class="panel" id="antiFakePanel">
    <h2>🛡️ Tarcza Anti-Fake &amp; Checklista Legit Check</h2>
    <div id="antiFakeBox"></div>
  </section>

  <!-- ONE-CLICK BROWSER BOOKMARKLET -->
  <section class="panel" id="bookmarkletPanel">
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
<div class="toast" id="toast" role="status" aria-live="polite"></div>

<script>
var EMBEDDED_BENCHMARKS = globalThis.EMBEDDED_BENCHMARKS = /*BENCHMARKS_DATA*/${safeInlineJson(benchmarks)};
${safeInlineScript(bundleJs)}
;(function() {
  const QF = globalThis.PerelkiQuickFlip;
  const BM = globalThis.PerelkiBookmarklet;
  const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const fmtPln = n => Number.isFinite(Number(n)) ? \`\${Number(n).toFixed(2).replace(/\\.00$/, '')} zł\` : '—';

  function showToast(msg) {
    const t = document.getElementById('toast');
    t.textContent = msg; t.classList.add('show');
    clearTimeout(t._tm); t._tm = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // Wypełnij podpowiedzi Top 50 SKU
  const dl = document.getElementById('top50Skus');
  if (EMBEDDED_BENCHMARKS && Array.isArray(EMBEDDED_BENCHMARKS.models)) {
    dl.innerHTML = EMBEDDED_BENCHMARKS.models.map(m =>
      \`<option value="\${esc(m.sku)}">\${esc(m.brand)} \${esc(m.model)} (\${esc(m.colorway)}) — HOT target \${m.sizes.HOT.target_buy_pln} zł</option>\`
    ).join('');
  }

  const PRESETS = {
    vinted_ok: { price: 275, currency: 'PLN', sku: 'DD1391-100', size: '43', source: 'vinted', condition: 'DS', title: 'Nike Dunk Low Retro Panda DD1391-100', desc: 'Oryginał z fakturą Nike SNKRS, pudełko i paragon w komplecie.', resale: '' },
    bstn_eu: { price: 105, currency: 'EUR', sku: 'U9060MAC', size: '43', source: 'bstn_eu', condition: 'DS', title: 'New Balance 9060 Sea Salt U9060MAC', desc: '', resale: '' },
    uk_trap: { price: 145, currency: 'GBP', sku: 'DH6927-111', size: '43', source: 'footpatrol_uk', condition: 'DS', title: 'Air Jordan 4 Retro Military Black DH6927-111', desc: '', resale: '1050' },
    fake_trap: { price: 320, currency: 'PLN', sku: 'DH6927-111', size: '43', source: 'olx', condition: 'DS', title: 'Air Jordan 4 Military Black 1:1 EU 43', desc: 'Prezent bez dowodu zakupu, bez pudełka i paragonu, LJR batch.', resale: '' },
  };

  function applyInputValues(v) {
    if (v.price !== undefined) document.getElementById('qPrice').value = v.price || '';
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
    const icon = res.decision === 'KUP' ? '🟢' : (res.decision === 'NEGOCJUJ' ? '🟡' : '🔴');
    const benchTag = document.getElementById('benchMatchTag');
    benchTag.textContent = res.benchmark
      ? \`Top 50 Match: \${res.benchmark.brand} \${res.benchmark.model} (\${res.benchmark.sku})\`
      : 'Poza bazą Top 50 — wpisz szac. cenę sprzedaży';

    const offerChip = res.suggestedOfferPln
      ? \`<div class="offer-chip">💬 Sugerowana kontroferta: <b>\${res.suggestedOfferPln} zł</b> (próg Target Buy: \${res.thresholds.targetBuyPln} zł)</div>\`
      : '';

    const origLink = input.url && /^https?:\\/\\//i.test(input.url)
      ? \`<a class="btn" href="\${esc(input.url)}" target="_blank" rel="noopener noreferrer">Otwórz źródło ↗</a>\`
      : '';

    document.getElementById('decisionCard').innerHTML = \`
      <div class="decision-banner \${esc(res.color)}">
        <div class="decision-head">
          <div class="decision-word">\${icon} \${esc(res.decision)}\${res.cautionRequired && res.decision === 'KUP' ? ' <span style="font-size:14px;color:var(--yellow);">(ZROBIĆ LC!)</span>' : ''}</div>
          <div class="decision-score">Quick-Flip Score: \${res.quickScore}/100</div>
        </div>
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

    const bp = res.bestPlatform;
    const ic = res.importCost;
    document.getElementById('kpiCards').innerHTML = \`
      <div class="kpi-card">
        <div class="kpi-label">Pełny Koszt Lądowania</div>
        <div class="kpi-val">\${fmtPln(ic.effectiveLandedCostPln)}</div>
        <div class="kpi-sub">Towar \${fmtPln(ic.goodsPln)} + wys. \${fmtPln(ic.shippingPln)}\${ic.totalImportExtrasPln > 0 ? \` + <b class="loss">cło/VAT +\${fmtPln(ic.totalImportExtrasPln)}</b>\` : ' (0 zł cła)'}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Najlepsza Platforma (\${esc(bp ? bp.platformLabel : '—')})</div>
        <div class="kpi-val \${bp && bp.netProfitPln >= 0 ? 'profit' : 'loss'}">\${bp ? \`\${bp.netProfitPln >= 0 ? '+' : ''}\${fmtPln(bp.netProfitPln)}\` : '—'}</div>
        <div class="kpi-sub">\${bp ? \`ROI \${bp.roiPct}% • rynek \${fmtPln(res.thresholds.marketResalePln)}\` : 'Podaj cenę odsprzedaży'}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Płynność &amp; Matryca Rozmiaru</div>
        <div class="kpi-val"><span class="tag tag-\${esc(res.sizeLiquidity.liquidityCode || res.sizeLiquidity.tier)}">\${esc(res.sizeLiquidity.liquidityCode || res.sizeLiquidity.tier)}</span> <span style="font-size:14px;">~\${res.sizeLiquidity.estSellDays} dni</span></div>
        <div class="kpi-sub">\${res.sizeLiquidity.conversion && res.sizeLiquidity.conversion.valid && !res.sizeLiquidity.conversion.isApparel && res.sizeLiquidity.conversion.eu ? \`EU \${esc(res.sizeLiquidity.conversion.eu)}\${res.sizeLiquidity.conversion.usLabel ? \` • \${esc(res.sizeLiquidity.conversion.usLabel)}\` : ''}\${res.sizeLiquidity.conversion.uk != null ? \` • UK \${res.sizeLiquidity.conversion.uk}\` : ''} (\${esc(res.sizeLiquidity.brandLabel || '')})<br>\` : ''}Target Buy: <b>\${res.thresholds.targetBuyPln ? fmtPln(res.thresholds.targetBuyPln) : '—'}</b> • Break-Even: <b>\${res.thresholds.breakEvenBuyPln ? fmtPln(res.thresholds.breakEvenBuyPln) : '—'}</b></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Anti-Fake Risk Score</div>
        <div class="kpi-val"><span class="tag tag-\${esc(res.antiFake.verdict)}">\${esc(res.antiFake.verdict)}</span> <span style="font-size:15px;">\${res.antiFake.riskScore}/100</span></div>
        <div class="kpi-sub">\${res.antiFake.flags.length ? \`\${res.antiFake.flags.length} flag(i) ryzyka\` : 'Brak flag podróbki'}</div>
      </div>\`;

    const pRows = res.allPlatforms.map((p, i) => \`
      <tr class="\${i === 0 ? 'best-row' : ''}">
        <td><b>\${i === 0 ? '🏆 ' : ''}\${esc(p.platform_label)}</b>\${p.level_note ? \` <span style="color:var(--muted);font-size:10px;">(\${esc(p.level_note)})</span>\` : ''}</td>
        <td>\${fmtPln(p.effective_sale_pln)}</td>
        <td>-\${fmtPln(p.total_selling_costs_pln)}</td>
        <td>-\${fmtPln(p.tax_pln)}</td>
        <td class="\${p.net_profit_pln >= 0 ? 'profit' : 'loss'}" style="font-weight:800;">\${p.net_profit_pln >= 0 ? '+' : ''}\${fmtPln(p.net_profit_pln)}</td>
        <td style="font-weight:700;">\${p.roi_pct}%</td>
      </tr>\`).join('');
    const ineligRows = res.ineligiblePlatforms.map(p => \`
      <tr style="opacity:.55;">
        <td>\${esc(p.platform_label)}</td><td colspan="5">\${esc(p.ineligible_reason || 'Niedostępna')}</td>
      </tr>\`).join('');
    document.getElementById('platformsTable').innerHTML = (pRows || ineligRows)
      ? \`<table><thead><tr><th>Platforma</th><th>Sprzedaż</th><th>Opłaty + wys. + FX</th><th>Podatek</th><th>Zysk netto</th><th>ROI %</th></tr></thead><tbody>\${pRows}\${ineligRows}</tbody></table>\`
      : '<div style="font-size:12px;color:var(--muted);">Brak ceny rynkowej — wpisz szacowaną cenę sprzedaży powyżej.</div>';

    const af = res.antiFake;
    const impWarn = ic.warningPl ? \`<div style="font-size:12px;margin-bottom:8px;color:var(--muted);">\${esc(ic.warningPl)}</div>\` : '';
    const flagsHtml = af.flags.length
      ? \`<ul class="reasons-list" style="margin-bottom:8px;">\${af.flags.map(f => \`<li><b>[\${esc(f.severity.toUpperCase())} +\${f.points}]</b> \${esc(f.reason)}</li>\`).join('')}</ul>\`
      : '<div style="font-size:12px;color:var(--green);margin-bottom:6px;">✅ Brak wykrytych flag podróbki lub scamu.</div>';
    const checksHtml = af.recommendedChecks.length
      ? \`<div style="font-size:12px;font-weight:700;margin-bottom:4px;">Checklista Legit Check przed zakupem:</div><ul class="reasons-list">\${af.recommendedChecks.map(c => \`<li>\${esc(c)}</li>\`).join('')}</ul>\`
      : '';
    document.getElementById('antiFakeBox').innerHTML = impWarn + flagsHtml + checksHtml;
  }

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

  // Zdarzenia formularza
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

  // Inicjalizacja URL bookmarkletu i auto-odczyt parametrów z URL (?price=...&sku=...)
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

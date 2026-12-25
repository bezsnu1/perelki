#!/usr/bin/env node
'use strict';

/**
 * Perelki Multi-Store Resell v2 — Precision 6-Brand SKU / Style Code Extractor.
 *
 * Supports:
 *   - Nike / Jordan : XX1234-123, 123456-123 (normalizes spaces/omitted dash -> hyphenated)
 *   - adidas        : GZ1234, ID1234, HQ1234, IG1234, JI1234, B75806, etc.
 *   - New Balance   : M2002RDA, U9060ECA, M1906RA, BB550WT1, U990GL6, MR530SG, etc.
 *   - Asics         : 1201A019-001, 1203A383-100, 1201A789, 1011B123-001, etc.
 *   - Salomon       : L41086600, L47445300, LC123456, etc.
 *
 * Works in Node.js (require/CLI) and browser (window.PerelkiSkuExtractor).
 * Strong false-positive guards reject season codes (SS2025/FW2026), country/size
 * tokens (EU2025/PL1234/XL2025), 13-digit EANs, tracking query params, and Polish words.
 */

const DEFAULT_ENABLED_BRANDS = [
  'Nike',
  'Jordan',
  'adidas',
  'New Balance',
  'Asics',
  'Salomon',
];

// Explicit ASCII + Polish + German boundary checks (JS \b breaks on ą ć ę ł ń ó ś ź ż).
const BOUNDARY_BEFORE = '(?<![A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])';
const BOUNDARY_AFTER = '(?![A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])';

// Codes/prefixes that frequently collide with 2-letter + 4-digit patterns (adidas / Nike).
const FALSE_PREFIXES_2L4D = new Set([
  'SS', 'FW', 'AW', 'SP', 'FA', 'HO', 'SU', 'WI', // season codes (SS2025, FW2026)
  'EU', 'PL', 'UK', 'US', 'DE', 'FR', 'ES', 'IT', 'NL', 'CZ', 'SK', 'GB', 'CH', 'AT', 'BE', 'SE', 'DK', // countries/regions
  'XL', 'XS', 'XX', 'NO', 'NR', 'PO', 'DO', 'NA', 'OD', 'ZA', 'ZE', 'WE', 'KU', // sizes / PL prepositions / numbers
  'GT', 'RS', 'UV', 'HD', 'TV', 'PC', 'IP', 'OS', 'OK', 'VS', 'AM', 'PM', // non-SKU tokens (e.g. GT2160 is Asics model, not adidas SKU!)
]);

const FALSE_YEAR_STOPWORDS_2L = new Set([
  'BY', 'CO', 'IN', 'IS', 'OF', 'ON', 'OR', 'TO', 'AS', 'AN', 'AT', 'UP', 'SO', 'GO', 'ME', 'MY', 'WE', 'HE',
]);

// Known high-confidence adidas 2-letter SKU series prefixes (including 2020-2026 drops).
const ADIDAS_KNOWN_PREFIXES = new Set([
  'GZ', 'GW', 'GX', 'GY', 'HQ', 'HP', 'HR', 'HS', 'HT', 'HU', 'HV', 'HW', 'HX', 'HY', 'HZ',
  'ID', 'IE', 'IF', 'IG', 'IH', 'II', 'IJ', 'IK', 'IL', 'IM', 'IN', 'IO', 'IP', 'IQ', 'IR', 'IS', 'IT', 'IU', 'IV', 'IW', 'IX', 'IY', 'IZ',
  'JH', 'JI', 'JJ', 'JK', 'JL', 'JM', 'JN', 'JO', 'JP', 'JQ', 'JR', 'JS', 'JT', 'JU', 'JV', 'JW', 'JX', 'JY', 'JZ',
  'FX', 'FY', 'FZ', 'FV', 'FW', 'EF', 'EG', 'EH', 'EE', 'DB', 'DC', 'DD', 'DA', 'CQ', 'CP', 'CM', 'CG', 'BB', 'BA', 'BD', 'BY', 'BZ',
  'H0', 'Q4', 'S2', 'S7', 'S8', 'B7', 'B4', 'B3', 'B2', 'M2', 'F3', 'G2', 'G5', 'G6', 'KI', 'KJ', 'KK', 'KL',
]);

// Nike/Jordan 2-letter prefixes that are NEVER real Nike style codes.
const NIKE_FALSE_PREFIXES = new Set([
  'SS', 'FW', 'AW', 'SP', 'EU', 'PL', 'UK', 'US', 'DE', 'XL', 'XS', 'XX', 'NO', 'NR', 'GT',
]);

// New Balance valid prefix + model series anchors (prevents matching plain text or random words).
const NB_PREFIXES = '(?:M|W|U|MR|ML|WL|MS|WS|CM|GM|GC|GR|MT|NM|BB|WR|UX|MX|WX)';
const NB_SERIES = '(?:2002|9060|1906|1000|1500|1600|2000|990|991|992|993|996|997|998|860|740|610|580|574|550|530|480|327)';

const BRAND_PATTERNS = {
  Nike: [
    // Modern Nike/Jordan style code: XX1234-123 or XX1234 123 or XX1234123
    new RegExp(`${BOUNDARY_BEFORE}([A-Z]{2}\\d{4})[-\\s_]?(\\d{3})${BOUNDARY_AFTER}`, 'gi'),
    // Legacy numeric Nike/Jordan style code: 554724-074 / 315122-111 (requires separator to avoid 9-digit store IDs)
    new RegExp(`${BOUNDARY_BEFORE}(\\d{6})[-\\s_](\\d{3})${BOUNDARY_AFTER}`, 'gi'),
  ],
  Jordan: [
    new RegExp(`${BOUNDARY_BEFORE}([A-Z]{2}\\d{4})[-\\s_]?(\\d{3})${BOUNDARY_AFTER}`, 'gi'),
    new RegExp(`${BOUNDARY_BEFORE}(\\d{6})[-\\s_](\\d{3})${BOUNDARY_AFTER}`, 'gi'),
  ],
  adidas: [
    // Primary adidas style code: GZ1234, ID1234, HQ1234, IG1234, JI1234, etc.
    new RegExp(`${BOUNDARY_BEFORE}([A-Z]{2}\\d{4})${BOUNDARY_AFTER}`, 'gi'),
    // Classic 1-letter + 5-digit adidas style code: B75806, M20324, S79168, F34070, H01234, Q47101
    new RegExp(`${BOUNDARY_BEFORE}([BFGHMQS]\\d{5})${BOUNDARY_AFTER}`, 'gi'),
  ],
  'New Balance': [
    // Model-anchored New Balance SKU: M2002RDA, U9060ECA, M1906RA, BB550WT1, U990GL6, MR530SG
    new RegExp(`${BOUNDARY_BEFORE}(${NB_PREFIXES}${NB_SERIES}[A-Z][A-Z0-9]{1,4})${BOUNDARY_AFTER}`, 'gi'),
    // Short 2-char suffix variant like M1906RA / M990GL6 / U9060V1 (1+ letters + 0-3 alnum)
    new RegExp(`${BOUNDARY_BEFORE}(${NB_PREFIXES}${NB_SERIES}(?:R[A-Z0-9]{1,3}|[A-Z]{2}\\d?|[A-Z]\\d[A-Z0-9]?))${BOUNDARY_AFTER}`, 'gi'),
  ],
  Asics: [
    // Standard Asics SportStyle & Running SKU: 1201A019-001, 1203A383-100, 1201A789, 1011B547-002
    new RegExp(`${BOUNDARY_BEFORE}(1[02]0[1-4][A-Z]\\d{3})(?:[-\\s_]?(\\d{3}))?${BOUNDARY_AFTER}`, 'gi'),
    new RegExp(`${BOUNDARY_BEFORE}(101[12][A-Z]\\d{3})(?:[-\\s_]?(\\d{3}))?${BOUNDARY_AFTER}`, 'gi'),
  ],
  Salomon: [
    // Standard 9-char Salomon SKU (L41086600, L47445300) and 8-char apparel/gear (LC123456)
    new RegExp(`${BOUNDARY_BEFORE}(L[4C]\\d{6,7})${BOUNDARY_AFTER}`, 'gi'),
  ],
};

// Brand detection rules (order matters: Jordan before Nike when explicit).
const BRAND_DETECT_RULES = [
  { brand: 'Jordan', rx: new RegExp(`${BOUNDARY_BEFORE}(?:air\\s+jordan|jordan\\s+brand|jordan\\s+(?:1|3|4|5|6|11|12|13|retro|spizike|stadium|flight|jumpman|brooklyn|essentials)|jumpman|aj[13456]|aj11)${BOUNDARY_AFTER}`, 'i') },
  { brand: 'Nike', rx: new RegExp(`${BOUNDARY_BEFORE}(?:nike|air\\s+force\\s*1|air\\s+max\\s*(?:1|90|95|97|98|plus|tn|dn)|dunk\\s+(?:low|high|sb)|p[-\\s]?6000|zoom\\s+vomero|vomero\\s*5|shox\\s+tl|cortez|tech\\s+fleece)${BOUNDARY_AFTER}`, 'i') },
  { brand: 'adidas', rx: new RegExp(`${BOUNDARY_BEFORE}(?:adidas|yeezy|samba\\s+og|handball\\s+spezial|campus\\s*00s|gazelle\\s+(?:indoor|bold)|sl\\s*72|terrex)${BOUNDARY_AFTER}`, 'i') },
  { brand: 'New Balance', rx: new RegExp(`${BOUNDARY_BEFORE}(?:new\\s+balance|nb\\s*(?:2002r|9060|1906r|550|530|990v?6|991|992|993)|2002r|9060|1906r|990v6)${BOUNDARY_AFTER}`, 'i') },
  { brand: 'Asics', rx: new RegExp(`${BOUNDARY_BEFORE}(?:asics|gel[-\\s]?kayano\\s*14|gel[-\\s]?nyc|gt[-\\s]?2160|gel[-\\s]?1130|gel[-\\s]?quantum|gel[-\\s]?venture)${BOUNDARY_AFTER}`, 'i') },
  { brand: 'Salomon', rx: new RegExp(`${BOUNDARY_BEFORE}(?:salomon|xt[-\\s]?6|xt[-\\s]?4|acs\\s+pro|speedcross|xa\\s+pro\\s*3d)${BOUNDARY_AFTER}`, 'i') },
];

// 6-Brand Resell Model Catalog (2025/2026 hype silhouettes).
const MODEL_RULES = {
  Nike: [
    { model: 'Dunk Low', rx: /\bdunk\s+low\b/i },
    { model: 'Dunk High', rx: /\bdunk\s+high\b/i },
    { model: 'Air Force 1', rx: /\b(?:air\s*force\s*(?:1|one)|af[- ]?1)\b/i },
    { model: 'Air Max 95', rx: /\bair\s*max\s*95\b/i },
    { model: 'Air Max 90', rx: /\bair\s*max\s*90\b/i },
    { model: 'Air Max 1', rx: /\bair\s*max\s*1\b/i },
    { model: 'Air Max Plus (TN)', rx: /\bair\s*max\s*(?:plus|tn)\b/i },
    { model: 'P-6000', rx: /\bp[-\s]?6000\b/i },
    { model: 'Zoom Vomero 5', rx: /\bvomero\s*5\b/i },
    { model: 'Shox TL', rx: /\bshox\s*tl\b/i },
    { model: 'Tech Fleece', rx: /\btech\s*fleece\b/i },
    { model: 'ACG', rx: /\b(?:nike\s+)?acg\b/i },
  ],
  Jordan: [
    { model: 'Air Jordan 1', rx: /\b(?:air\s*jordan\s*1|jordan\s*1|aj\s*1)\b/i },
    { model: 'Air Jordan 3', rx: /\b(?:air\s*jordan\s*3|jordan\s*3|aj\s*3)\b/i },
    { model: 'Air Jordan 4', rx: /\b(?:air\s*jordan\s*4|jordan\s*4|aj\s*4)\b/i },
    { model: 'Air Jordan 5', rx: /\b(?:air\s*jordan\s*5|jordan\s*5|aj\s*5)\b/i },
    { model: 'Air Jordan 11', rx: /\b(?:air\s*jordan\s*11|jordan\s*11|aj\s*11)\b/i },
    { model: 'Jordan Spizike', rx: /\bspizike\b/i },
  ],
  adidas: [
    { model: 'Samba OG', rx: /\bsamba(?:\s+(?:og|adv|lt|xl|decon))?\b/i },
    { model: 'Handball Spezial', rx: /\b(?:handball\s+)?spezial\b/i },
    { model: 'Campus 00s', rx: /\bcampus\s*(?:00s|80s)?\b/i },
    { model: 'Gazelle', rx: /\bgazelle(?:\s+(?:indoor|bold|85))?\b/i },
    { model: 'SL 72', rx: /\bsl\s*72(?:\s*(?:rs|og))?\b/i },
    { model: 'Superstar', rx: /\bsuperstar\b/i },
    { model: 'Terrex', rx: /\bterrex\b/i },
    { model: 'Firebird', rx: /\bfirebird\b/i },
    { model: 'Z.N.E.', rx: new RegExp(`${BOUNDARY_BEFORE}(?:z\\.n\\.e\\.?|z\\s+n\\s+e|zne)${BOUNDARY_AFTER}`, 'i') },
  ],
  'New Balance': [
    { model: '2002R', rx: /\b(?:m|u|w)?2002\s*r(?:[a-z0-9]{0,3})?\b/i },
    { model: '9060', rx: /\b(?:u|m|w)?9060(?:[a-z0-9]{0,4})?\b/i },
    { model: '1906R', rx: /\b(?:m|u|w)?1906\s*[ruad](?:[a-z0-9]{0,3})?\b/i },
    { model: '550', rx: /\b(?:bb)?550(?:[a-z0-9]{2,4})?\b/i },
    { model: '990v6', rx: /\b(?:990\s*v6|(?:m|u|w)990[a-z]{2}6)\b/i },
    { model: '990', rx: /\b(?:m|u|w)?990(?:v[1-6])?\b/i },
    { model: '530', rx: /\b(?:mr)?530(?:[a-z]{2})?\b/i },
    { model: '574', rx: /\b(?:ml|u|wl)?574\b/i },
    { model: '1000', rx: /\b(?:m|u)1000[a-z0-9]{1,3}\b/i },
  ],
  Asics: [
    { model: 'Gel-Kayano 14', rx: /\b(?:gel[-\s]?)?kayano\s*14\b/i },
    { model: 'Gel-NYC', rx: /\bgel[-\s]?nyc(?:\s*2055)?\b/i },
    { model: 'GT-2160', rx: /\bgt[-\s]?2160\b/i },
    { model: 'Gel-1130', rx: /\bgel[-\s]?1130\b/i },
    { model: 'Gel-Quantum', rx: /\bgel[-\s]?quantum(?:\s*360|\s*kinetic)?\b/i },
  ],
  Salomon: [
    { model: 'XT-6', rx: /\bxt[-\s]?6(?:\s*(?:gtx|gore[-\s]?tex|expanse))?\b/i },
    { model: 'ACS Pro', rx: /\bacs\s*pro(?:\s*gtx)?\b/i },
    { model: 'XT-4', rx: /\bxt[-\s]?4(?:\s*og)?\b/i },
    { model: 'Speedcross', rx: /\bspeedcross(?:\s*[3-6])?\b/i },
    { model: 'XA Pro 3D', rx: /\bxa\s*pro\s*3d\b/i },
  ],
};

function sanitizeInput(raw) {
  if (!raw) return '';
  let s = String(raw);
  // Strip query parameters like srsltid=, utm_*, fbclid=, gclid= which contain random alnum tokens.
  s = s.replace(/([?&])(srsltid|utm_[^=]+|gclid|fbclid|gad_[^=]+|clickid|ref|tracking)=[^&\s]+/gi, ' ');
  // Strip UUIDs (8-4-4-4-12) so hex chunks don't mimic adidas SKUs.
  s = s.replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, ' ');
  // Strip 12-14 digit EAN / GTIN barcodes.
  s = s.replace(/(?<!\d)\d{12,14}(?!\d)/g, ' ');
  // Decode percent-encoded URLs safely.
  try {
    s = decodeURIComponent(s);
  } catch {
    // ignore malformed URI sequences
  }
  return s;
}

function canonicalBrand(brandHint) {
  if (!brandHint) return '';
  const b = String(brandHint).trim().toLowerCase();
  if (!b) return '';
  if (b.includes('jordan')) return 'Jordan';
  if (b.includes('nike')) return 'Nike';
  if (b.includes('adidas')) return 'adidas';
  if (b.includes('new balance') || b === 'nb') return 'New Balance';
  if (b.includes('asics')) return 'Asics';
  if (b.includes('salomon')) return 'Salomon';
  return '';
}

function detectBrand(text, brandHint = '') {
  const hinted = canonicalBrand(brandHint);
  if (hinted) return hinted;
  const clean = sanitizeInput(text);
  for (const rule of BRAND_DETECT_RULES) {
    if (rule.rx.test(clean)) return rule.brand;
  }
  return '';
}

function detectModel(brand, text) {
  const b = canonicalBrand(brand) || detectBrand(text);
  if (!b || !MODEL_RULES[b]) return '';
  const clean = sanitizeInput(text);
  for (const rule of MODEL_RULES[b]) {
    if (rule.rx.test(clean)) return rule.model;
  }
  return '';
}

function normalizeSku(rawSku, brand) {
  if (!rawSku) return '';
  const compact = String(rawSku).toUpperCase().replace(/[^A-Z0-9]/g, '');
  const b = canonicalBrand(brand);
  if ((b === 'Nike' || b === 'Jordan') && /^(?:[A-Z]{2}\d{7}|\d{9})$/.test(compact)) {
    return `${compact.slice(0, 6)}-${compact.slice(6)}`;
  }
  if (b === 'Asics' && /^1[02]0[1-4][A-Z]\d{6}$/.test(compact)) {
    return `${compact.slice(0, 8)}-${compact.slice(8)}`;
  }
  if (b === 'Asics' && /^101[12][A-Z]\d{6}$/.test(compact)) {
    return `${compact.slice(0, 8)}-${compact.slice(8)}`;
  }
  return compact;
}

function isFalsePositiveSku(candidate, brand, context = '') {
  if (!candidate) return true;
  const compact = String(candidate).toUpperCase().replace(/[^A-Z0-9]/g, '');
  const b = canonicalBrand(brand);

  // Universal guards
  if (compact.length < 6 || compact.length > 14) return true;
  if (/^0+$/.test(compact) || /^(\d)\1{5,}$/.test(compact)) return true;

  if (b === 'Nike' || b === 'Jordan') {
    if (/^[A-Z]{2}\d{7}$/.test(compact)) {
      const prefix = compact.slice(0, 2);
      if (NIKE_FALSE_PREFIXES.has(prefix)) return true;
      if (compact.slice(2, 6) === '0000') return true;
      return false;
    }
    if (/^\d{9}$/.test(compact)) {
      // Reject obvious dates / zeros / zip-like strings
      if (compact.startsWith('000') || compact.startsWith('202') || compact.startsWith('201')) return true;
      return false;
    }
    return true;
  }

  if (b === 'adidas') {
    if (/^[A-Z]{2}\d{4}$/.test(compact)) {
      const prefix = compact.slice(0, 2);
      const num = parseInt(compact.slice(2), 10);
      if (FALSE_PREFIXES_2L4D.has(prefix)) return true;
      if (num === 0) return true;
      // Reject English/Polish stopword + plausible calendar year (e.g., IN2025, ON2026)
      if (num >= 2015 && num <= 2035 && FALSE_YEAR_STOPWORDS_2L.has(prefix)) return true;
      // Reject if literally "PL1234" or phone/postal patterns or context says "kod pocztowy"
      if (context && /kod\s+poczt|telefon|nip\b|ean\b/i.test(context)) return true;
      // Reject generic hex chunks if brand wasn't explicitly adidas and prefix isn't in known series
      if (!ADIDAS_KNOWN_PREFIXES.has(prefix) && /^[A-F]{2}\d{4}$/.test(compact) && context && !/adidas|samba|gazelle|spezial|campus|terrex/i.test(context)) {
        return true;
      }
      return false;
    }
    if (/^[BFGHMQS]\d{5}$/.test(compact)) {
      const num = parseInt(compact.slice(1), 10);
      if (num === 0 || /^(\d)\1{4}$/.test(compact.slice(1))) return true;
      return false;
    }
    return true;
  }

  if (b === 'New Balance') {
    // Reject bare model numbers without prefix or without colorway suffix (e.g. "2002R" or "9060")
    if (/^(?:2002R|1906R|9060|550|530|574|990V6)$/.test(compact)) return true;
    // Must start with letter prefix, have model digits, and end with colorway letters/digits
    if (!new RegExp(`^${NB_PREFIXES}${NB_SERIES}[A-Z][A-Z0-9]{1,4}$`).test(compact)) return true;
    // Reject "M2002R" (only single 'R' with no colorway code)
    if (new RegExp(`^${NB_PREFIXES}(?:2002|1906)R$`).test(compact)) return true;
    return false;
  }

  if (b === 'Asics') {
    if (/^(?:1[02]0[1-4]|101[12])[A-Z]\d{3}(?:\d{3})?$/.test(compact)) {
      return false;
    }
    return true;
  }

  if (b === 'Salomon') {
    if (/^L[4C]\d{6,7}$/.test(compact)) {
      if (/^L[4C]0+$/.test(compact)) return true;
      return false;
    }
    return true;
  }

  return true;
}

/**
 * Extracts all valid SKUs from text (title + sku field + url).
 * @param {string} text
 * @param {{ brand?: string, enabledBrands?: string[] }} [options]
 * @returns {Array<{ sku: string, brand: string, raw: string, confidence: number }>}
 */
function extractAllSkus(text, options = {}) {
  const clean = sanitizeInput(text);
  if (!clean) return [];

  const enabledList = Array.isArray(options.enabledBrands) && options.enabledBrands.length
    ? options.enabledBrands.map(canonicalBrand).filter(Boolean)
    : DEFAULT_ENABLED_BRANDS;
  const enabledSet = new Set(enabledList);

  const explicitBrand = canonicalBrand(options.brand);
  const detectedBrand = explicitBrand || detectBrand(clean);

  // Order brands to test: detected brand first, then other enabled brands
  // (excluding adidas 2L4D blind scanning when another brand is explicitly known!).
  const brandsToTry = [];
  if (detectedBrand && enabledSet.has(detectedBrand)) {
    brandsToTry.push(detectedBrand);
    // Nike and Jordan share identical SKU format.
    if (detectedBrand === 'Nike' && enabledSet.has('Jordan')) brandsToTry.push('Jordan');
    if (detectedBrand === 'Jordan' && enabledSet.has('Nike')) brandsToTry.push('Nike');
  } else if (!detectedBrand) {
    // Unknown brand: scan high-specificity patterns first (Asics, Salomon, New Balance, Nike, adidas last)
    for (const b of ['Asics', 'Salomon', 'New Balance', 'Nike', 'Jordan', 'adidas']) {
      if (enabledSet.has(b)) brandsToTry.push(b);
    }
  }

  const seen = new Set();
  const results = [];

  for (const brand of brandsToTry) {
    const patterns = BRAND_PATTERNS[brand] || [];
    for (const rx of patterns) {
      rx.lastIndex = 0;
      let m;
      while ((m = rx.exec(clean)) !== null) {
        const raw = m[0];
        const joined = m[2] ? `${m[1]}-${m[2]}` : m[1];
        const norm = normalizeSku(joined, brand);
        if (!norm || seen.has(`${brand}:${norm}`)) continue;

        // Grab local window around match for contextual FP checks
        const start = Math.max(0, m.index - 24);
        const end = Math.min(clean.length, m.index + raw.length + 24);
        const ctx = clean.slice(start, end);

        // Skip adidas 6-char match if it's actually the prefix of a Nike XX1234-123 code
        if (brand === 'adidas' && /^[A-Z]{2}\d{4}[-_\s]?\d{3}(?![A-Za-z0-9])/i.test(clean.slice(m.index, m.index + 12))) {
          continue;
        }
        if (isFalsePositiveSku(norm, brand, ctx)) continue;

        // Avoid returning both Nike and Jordan duplicates for the exact same code
        const dedupKey = (brand === 'Nike' || brand === 'Jordan') ? `NJ:${norm}` : `${brand}:${norm}`;
        if (seen.has(dedupKey)) continue;
        seen.add(dedupKey);
        seen.add(`${brand}:${norm}`);

        let confidence = detectedBrand === brand ? 0.98 : 0.85;
        if (brand === 'Asics' && norm.includes('-')) confidence = 0.99;
        if (brand === 'adidas' && !detectedBrand && !ADIDAS_KNOWN_PREFIXES.has(norm.slice(0, 2))) {
          confidence = 0.65;
        }

        results.push({
          sku: norm,
          brand: detectedBrand && (detectedBrand === 'Jordan' || detectedBrand === 'Nike') && (brand === 'Nike' || brand === 'Jordan')
            ? detectedBrand
            : brand,
          raw: raw.trim(),
          confidence,
        });
      }
    }
  }

  // Prefer higher confidence, then longer/more specific codes (e.g. Asics 1201A019-001 over 1201A019)
  results.sort((a, b) => (b.confidence - a.confidence) || (b.sku.length - a.sku.length));
  return results;
}

/**
 * Extracts the single best SKU / Style Code from offer fields or raw text.
 * @param {string|{title?:string, sku?:string, styleCode?:string, url?:string, brand?:string, description?:string}} input
 * @param {{ brand?: string, enabledBrands?: string[] }} [options]
 * @returns {{ sku: string, styleCode: string, brand: string, model: string, confidence: number, candidates: Array }}
 */
function extractSku(input, options = {}) {
  let brandHint = options.brand || '';
  let combined = '';
  let skuField = '';
  let title = '';

  if (input && typeof input === 'object') {
    brandHint = brandHint || input.brand || '';
    skuField = String(input.sku || input.styleCode || '');
    title = String(input.title || '');
    const urlPart = String(input.url || '').split('?')[0];
    combined = [skuField, title, urlPart, input.description || ''].filter(Boolean).join(' ');
  } else {
    combined = String(input || '');
    title = combined;
  }

  const brand = detectBrand(combined, brandHint);
  const opts = { ...options, brand: brand || brandHint };

  // Priority 1: explicit sku/styleCode field if valid
  let candidates = [];
  if (skuField) {
    candidates = extractAllSkus(skuField, opts);
  }
  if (!candidates.length) {
    candidates = extractAllSkus(combined, opts);
  }

  const best = candidates[0] || null;
  const resolvedBrand = (best && best.brand) || brand || '';
  const model = detectModel(resolvedBrand, title || combined);

  return {
    sku: best ? best.sku : '',
    styleCode: best ? best.sku : '',
    brand: resolvedBrand,
    model,
    confidence: best ? best.confidence : 0,
    candidates,
  };
}

const api = {
  DEFAULT_ENABLED_BRANDS,
  BRAND_PATTERNS,
  MODEL_RULES,
  canonicalBrand,
  detectBrand,
  detectModel,
  normalizeSku,
  isFalsePositiveSku,
  extractAllSkus,
  extractSku,
};

if (typeof module !== 'undefined' && module.exports) {
  module.exports = api;
}
if (typeof window !== 'undefined') {
  window.PerelkiSkuExtractor = api;
}

// CLI entrypoint: node scripts/sku_extractor.js --brand Nike --text "Nike Dunk Low DD1391-100"
if (typeof require !== 'undefined' && require.main === module) {
  const args = process.argv.slice(2);
  let brand = '';
  let text = '';
  let enabledBrands = null;
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if ((a === '--brand' || a === '-b') && args[i + 1]) {
      brand = args[++i];
    } else if ((a === '--text' || a === '-t') && args[i + 1]) {
      text = args[++i];
    } else if (a === '--brands' && args[i + 1]) {
      enabledBrands = args[++i].split(',').map(s => s.trim()).filter(Boolean);
    } else if (!a.startsWith('-')) {
      text = text ? `${text} ${a}` : a;
    }
  }
  if (!text) {
    console.error('Usage: node scripts/sku_extractor.js [--brand <Brand>] [--brands Nike,adidas,...] --text "<product title or url>"');
    process.exit(2);
  }
  const res = extractSku(text, { brand, enabledBrands });
  process.stdout.write(`${JSON.stringify(res, null, 2)}\n`);
}

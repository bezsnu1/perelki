// Pure Google Lens & Google Shopping (SKU-first) market price + confidence extractor for Perelki v15
// Blocks fast-fashion/lookalikes, enforces garment match, trims price outliers, separates trusted PL/EU retail stores,
// and computes explicit confidence ('high' | 'medium' | 'low') so only reliable store prices drive profit/trap math.
function extractPerelkiMarket(brandWord, srcDom, isShop, garment) {
  const txt = document.body ? document.body.innerText : '';
  if (/nie jestem robotem|unusual traffic|captcha/i.test(txt)) return { captcha: true };
  const idx = isShop ? 0 : txt.indexOf('Dopasowania wizualne');
  const sec = idx >= 0 ? txt.slice(idx, idx + 12000) : txt.slice(0, 12000);
  const lines = sec.split(/\n+/).map(s => s.trim()).filter(Boolean);

  const trustedRx = /zalando|modivo|answear|boozt|about you|decathlon|allegro|amazon|adidas|nike|jordan|r-gol|supersklep|50\s*style|sizeer|martes|intersport|sportano|butyjana|11teamsports|top4running|basketzone|eastend|distance|snipes|foot\s*locker|sportisimo|8a|skalnik|eobuwie|jd\s*sports|footshop|prm|limango|otrium|dickies|champion|levi|carhartt/i;
  const noiseRx = /dzieci|junior|kids|chłopięc|dziewczęc|młodzież|niemowl|122|128|137|140|147|152|158|164|170|używan|pre-owned|second\s*hand|vintage|pepper|rabatex|vinted|olx|allegro\s*lokalnie|temu|aliexpress|shein|sinsay|zara|h&m|reserved|cropp|house|bershka|pull&bear|stradivarius|primark|pepco|kiabi|mango|c&a|lidl|biedronka|4f\b|outhorn|karrimor|domyos|kipsta|kalenji|quechua|fruit of the loom|stedman|jhk/i;

  const g = (garment || '').toLowerCase();
  const garmentRejectMap = {
    hoodie: /\b(skarpet\w*|socks?|czapk\w*|beanie|torb\w*|plecak\w*|koszulk\w*|t-?shirt|tee|spodenk\w*|shorts?|szort\w*|klapk\w*|slides?|spodni\w*|pants?|jogger\w*|leggin\w*|buty|sneakers\w*|shoes?|spódnic\w*|skirt)\b/i,
    jacket: /\b(skarpet\w*|socks?|czapk\w*|beanie|torb\w*|plecak\w*|koszulk\w*|t-?shirt|tee|spodenk\w*|shorts?|szort\w*|klapk\w*|slides?|spodni\w*|pants?|jogger\w*|buty|sneakers\w*|shoes?|spódnic\w*|skirt)\b/i,
    pants: /\b(bluz[ayę]|hoodie|sweatshirt|kurtk\w*|jacket|koszulk\w*|t-?shirt|tee|spodenk\w*|shorts?|szort\w*|spódnic\w*|skirt|buty|sneakers\w*|shoes?|czapk\w*|skarpet\w*)\b/i,
    shorts: /\b(kurtk\w*|jacket|bluz[ayę]|hoodie|spodni\w*|pants?|jogger\w*|buty|sneakers\w*|shoes?|skarpet\w*|czapk\w*)\b/i,
    tee: /\b(kurtk\w*|jacket|bluz[ayę]|hoodie|spodni\w*|pants?|jogger\w*|buty|sneakers\w*|shoes?|skarpet\w*|czapk\w*)\b/i,
    shoe: /\b(bluz[ayę]|hoodie|kurtk\w*|jacket|spodni\w*|pants?|koszulk\w*|t-?shirt|spodenk\w*|shorts?|szort\w*|skarpet\w*)\b/i,
  };
  const garmentRejectRx = garmentRejectMap[g] || null;

  const bw = (brandWord || '').toLowerCase().trim();
  const brandAliasMap = {
    nike: /nike|swoosh|dri-?fit|tech\s*fleece|air\s*max|air\s*force|nsw\b/i,
    jordan: /jordan|jumpman|nike/i,
    adidas: /adidas|originals|adicolor|trefoil|terrex|tiro\b|firebird|beckenbauer|z\.?n\.?e/i,
  };
  const brandRx = brandAliasMap[bw] || (bw ? new RegExp(bw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i') : null);

  const brandHits = [], allHits = [];
  const seen = new Set();
  const srcClean = (srcDom || '').toLowerCase().replace(/\s+/g, '');

  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(/^(\d[\d\s\u00a0]*(?:[,.]\d{2})?)\s*zł\*?$/i) || lines[i].match(/^PLN\s*(\d[\d\s\u00a0]*(?:[,.]\d{2})?)$/i);
    if (!m) continue;
    const p = Math.round(parseFloat(m[1].replace(/[\s\u00a0]+/g, '').replace(',', '.')));
    if (p < 35 || p > 2200) continue;
    const ctx = [lines[i - 2] || '', lines[i - 1] || '', lines[i + 1] || '', lines[i + 2] || ''].join(' ');
    if (noiseRx.test(ctx)) continue;
    if (garmentRejectRx && garmentRejectRx.test(ctx)) continue;
    const metaLineRx = /^(?:\(?\d[\d\s\u00a0,.]*(?:zł|pln|eur|€|usd|\$|gbp|£)\)?|zwykle\s+\d|dostawa|bezpłatna|darmowa|obniżka|promocja|w magazynie|nowość|\d+[.,]\d+\s*\()/i;
    let storeCand = 'Sklep';
    for (const off of (isShop ? [1, 2, 3, -1] : [1, 2, -1])) {
      const cand = (lines[i + off] || '').trim();
      if (cand && cand.length >= 2 && !metaLineRx.test(cand)) { storeCand = cand; break; }
    }
    const store = storeCand.replace(/\s*·.*$/, '').replace(/\s*Dostawa.*$/i, '').slice(0, 32).trim() || 'Sklep';
    if (noiseRx.test(store)) continue;
    if (srcClean && store.toLowerCase().replace(/\s+/g, '').includes(srcClean)) continue;
    const key = store.toLowerCase() + '|' + p;
    if (seen.has(key)) continue;
    seen.add(key);
    const entry = { store, price: p, trusted: trustedRx.test(store) };
    allHits.push(entry);
    if (!brandRx || brandRx.test(ctx) || brandRx.test(store)) brandHits.push(entry);
  }

  // Brand-strict selection: on visual Lens NEVER fall back to unbranded fast-fashion lookalikes when brandWord is known
  const pool = isShop ? (brandHits.length >= 2 ? brandHits : allHits) : (brandHits.length >= 2 ? brandHits : []);
  if (!pool.length) {
    let sku0 = '';
    const sm0 = txt.match(/\b(?:DK0A[A-Z0-9]{4,8}|[A-Z]{2}\d{4}[- ]?\d{3}|[A-Z]{2}\d{4}|(?:11|21|22)\d{4}(?:[- ]?[A-Z]{2}\d{3})?|A\d{4}[- ]?\d{4})\b/g) || [];
    for (const s of sm0) { if (!/^(PL|EU|UK|US|XL|XS|XX|NO|IN|DE)\d/i.test(s)) { sku0 = s.replace(/\s+/g, ''); break; } }
    return { count: 0, low: 0, p25: 0, median: 0, trusted_count: 0, trusted_p25: 0, trusted_med: 0, spread: 0, confidence: 'low', sku: sku0, source: isShop ? 'shopping_sku' : 'lens', stores: [] };
  }

  const stat = arr => {
    const ps = arr.map(x => x.price).sort((a, b) => a - b);
    const n = ps.length;
    if (!n) return { n: 0, low: 0, p25: 0, med: 0 };
    const med = n % 2 ? ps[(n - 1) / 2] : Math.round((ps[n / 2 - 1] + ps[n / 2]) / 2);
    const p25 = ps[Math.floor(n * 0.25)];
    return { n, low: ps[0], p25, med };
  };

  // Trim extreme price outliers when >= 4 hits exist
  const rawStat = stat(pool);
  const trimmed = pool.length >= 4
    ? pool.filter(x => x.price >= rawStat.med * 0.48 && x.price <= rawStat.med * 2.15)
    : pool;
  const clean = trimmed.length >= 2 ? trimmed : pool;
  const st = stat(clean);
  const trusted = clean.filter(x => x.trusted);
  const tst = stat(trusted);

  clean.sort((a, b) => (b.trusted - a.trusted) || (a.price - b.price));
  const anchorP25 = tst.n >= 2 ? tst.p25 : st.p25;
  const anchorMed = tst.n >= 2 ? tst.med : st.med;
  const spread = anchorP25 > 0 ? Math.round((anchorMed / anchorP25) * 100) / 100 : 9.9;

  let confidence = 'low';
  if ((isShop && st.n >= 3 && spread <= 1.85) || (brandHits.length >= 4 && tst.n >= 2 && spread <= 1.75)) {
    confidence = 'high';
  } else if (st.n >= 3 && (tst.n >= 1 || isShop) && spread <= 2.25) {
    confidence = 'medium';
  }

  let sku = '';
  const skuMatches = txt.match(/\b(?:DK0A[A-Z0-9]{4,8}|[A-Z]{2}\d{4}[- ]?\d{3}|[A-Z]{2}\d{4}|(?:11|21|22)\d{4}(?:[- ]?[A-Z]{2}\d{3})?|A\d{4}[- ]?\d{4})\b/g) || [];
  for (const s of skuMatches) {
    if (!/^(PL|EU|UK|US|XL|XS|XX|NO|IN|DE)\d/i.test(s)) { sku = s.replace(/\s+/g, ''); break; }
  }

  return {
    count: st.n,
    low: st.low,
    p25: st.p25,
    median: st.med,
    trusted_count: tst.n,
    trusted_p25: tst.p25,
    trusted_med: tst.med,
    spread,
    confidence,
    sku,
    source: isShop ? 'shopping_sku' : 'lens',
    stores: clean.slice(0, 4).map(({ store, price, trusted: tr }) => ({ store, price, trusted: tr })),
  };
}

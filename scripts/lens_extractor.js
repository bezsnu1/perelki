// Pure Google Lens & Google Shopping v17 extractor:
// 1. Extracts clean brand/garment-matched retail prices, trims outliers, computes trusted PL/EU stats + confidence.
// 2. Extracts direct external product page URLs (<a href>) from Google Lens visual matches (or Google Web results)
//    so lens_store_checker.py can visit the actual store pages and verify the real live cheapest in-stock price!
// 3. Optional 5th argument: the offer's own producer code. Links that show this code go first (only they can prove a price).
// Offers with a producer code are checked first with code_extractor.js, which is shorter and more certain.
function extractPerelkiMarket(brandWord, srcDom, isShop, garment, ownSku) {
  const txt = document.body ? document.body.innerText : '';
  if (/nie jestem robotem|unusual traffic|captcha/i.test(txt)) return { captcha: true };
  const idx = isShop ? 0 : txt.indexOf('Dopasowania wizualne');
  const sec = idx >= 0 ? txt.slice(idx, idx + 12000) : txt.slice(0, 12000);
  const lines = sec.split(/\n+/).map(s => s.trim()).filter(Boolean);

  const trustedRx = /zalando|modivo|answear|boozt|about you|decathlon|allegro|amazon|adidas|nike|jordan|r-gol|supersklep|50\s*style|sizeer|martes|intersport|sportano|butyjana|11teamsports|top4running|basketzone|eastend|distance|snipes|foot\s*locker|sportisimo|8a|skalnik|eobuwie|jd\s*sports|footshop|prm|limango|otrium|ceneo|sportroom|unisport|asos|dickies|champion|levi|carhartt/i;
  const noiseRx = /dzieci|junior|kids|chłopięc|dziewczęc|młodzież|niemowl|\b(?:9[28]|1[0-7]\d)\s*(?:cm\b|[-–\/]\s*(?:9[28]|1[0-7]\d)\b)|używan|pre-owned|second\s*hand|vintage|pepper|rabatex|vinted|olx|allegro\s*lokalnie|allegrolokalnie|temu|aliexpress|shein|sinsay|\bzara\b|h&m|reserved|cropp|\bhouse\b|bershka|pull&bear|stradivarius|primark|pepco|kiabi|\bmango\b|c&a|\blidl\b|biedronka|\b4f\b|outhorn|karrimor|domyos|kipsta|kalenji|quechua|fruit of the loom|stedman|jhk|pinterest|instagram|facebook|tiktok|reddit|youtube|ebay|depop|grailed|poshmark|vestiaire|stockx/i;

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
    adidas: /adidas|originals|adicolor|trefoil|terrex|tiro\b|firebird|beckenbauer|\bz\.?\s?n\.?\s?e\b/i,
  };
  const brandRx = brandAliasMap[bw] || (bw ? new RegExp(bw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i') : null);
  const ownCode = (ownSku || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const hasOwnCode = s => ownCode.length >= 5 && (s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').includes(ownCode);
  const srcClean = (srcDom || '').toLowerCase().replace(/^www\./, '').replace(/\s+/g, '');

  // --- Part A: Extract direct external product URLs from <a> elements ---
  const matchedUrls = [];
  const seenUrl = new Set();
  const badHostRx = /(?:^|\.)(?:google\.|gstatic\.|googleusercontent\.|youtube\.|youtu\.be|facebook\.|instagram\.|pinterest\.|tiktok\.|reddit\.|twitter\.|x\.com|vinted\.|olx\.|allegrolokalnie\.|pepper\.|mydealz\.|dealabs\.|ebay\.|depop\.|grailed\.|poshmark\.|vestiairecollective\.|retromarche\.|wallapop\.|sprzedajemy\.|gumtree\.|kleinanzeigen\.|footy\.com|secondhand|vintage|temu\.|aliexpress\.|shein\.|sinsay\.|zara\.|hm\.com|reserved\.|cropp\.|housebrand\.|bershka\.|pullandbear\.|stradivarius\.|lidl\.|wikipedia\.)/i;
  for (const a of document.querySelectorAll('a[href]')) {
    let href = a.href || '';
    if (!href.startsWith('https://')) continue;
    let host = '';
    let path = '';
    try {
      const u = new URL(href);
      host = u.hostname.toLowerCase().replace(/^www\./, '');
      path = u.pathname || '/';
    } catch { continue; }
    if (!host || badHostRx.test(host)) continue;
    if (srcClean && (host.includes(srcClean) || srcClean.includes(host.split('.')[0]))) continue;
    if (path === '/' || path.length < 4) continue;
    const cardText = (a.innerText || a.getAttribute('aria-label') || a.closest('div')?.innerText || '').replace(/\s+/g, ' ').trim();
    if (!cardText || cardText.length < 5) continue;
    if (noiseRx.test(cardText) || noiseRx.test(href)) continue;
    if (garmentRejectRx && garmentRejectRx.test(cardText)) continue;
    const brandOk = !brandRx || brandRx.test(cardText) || brandRx.test(href);
    if (!brandOk) continue;
    const normU = href.split('#')[0].split('?')[0].replace(/\/+$/, '');
    if (seenUrl.has(normU)) continue;
    seenUrl.add(normU);
    let lensPrice = 0;
    const pm = cardText.match(/(\d[\d\s\u00a0]*(?:[,.]\d{2})?)\s*zł/i) || cardText.match(/PLN\s*(\d[\d\s\u00a0]*(?:[,.]\d{2})?)/i);
    if (pm) {
      const pv = Math.round(parseFloat(pm[1].replace(/[\s\u00a0]+/g, '').replace(',', '.')));
      if (pv >= 35 && pv <= 2200) lensPrice = pv;
    }
    const isPlOrEu = /\.(?:pl|de|eu|com|nl|cz|sk|fr|at)$/i.test(host);
    if (!isPlOrEu) continue;
    matchedUrls.push({
      url: href.split('#')[0],
      store: host,
      lens_price: lensPrice,
      trusted: trustedRx.test(host),
      code_hit: hasOwnCode(href) || hasOwnCode(cardText),
      is_pl: host.endsWith('.pl') || /\/pl(?:\/|$|-)/i.test(href),
    });
  }
  matchedUrls.sort((a, b) => (b.code_hit - a.code_hit) || (b.is_pl - a.is_pl) || (b.trusted - a.trusted) || ((a.lens_price || 9999) - (b.lens_price || 9999)));
  const topUrls = matchedUrls.slice(0, 5).map(({ url, store, lens_price, trusted, code_hit }) => ({ url, store, lens_price, trusted, code_hit }));

  // --- Part B: Extract price stats from Lens/Shopping text ---
  const brandHits = [], allHits = [];
  const seen = new Set();
  const metaLineRx = /^(?:\(?\d[\d\s\u00a0,.]*(?:zł|pln|eur|€|usd|\$|gbp|£)\)?|zwykle\s+\d|najtaniej|najniższa|cena|dostawa|bezpłatna|darmowa|obniżka|promocja|w magazynie|nowość|\d+[.,]\d+\s*\()/i;

  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(/^(\d[\d\s\u00a0]*(?:[,.]\d{2})?)\s*zł\*?$/i) || lines[i].match(/^PLN\s*(\d[\d\s\u00a0]*(?:[,.]\d{2})?)$/i);
    if (!m) continue;
    const p = Math.round(parseFloat(m[1].replace(/[\s\u00a0]+/g, '').replace(',', '.')));
    if (p < 35 || p > 2200) continue;
    const ctx = [lines[i - 2] || '', lines[i - 1] || '', lines[i + 1] || '', lines[i + 2] || ''].join(' ');
    if (noiseRx.test(ctx)) continue;
    if (garmentRejectRx && garmentRejectRx.test(ctx)) continue;
    let storeCand = 'Sklep';
    for (const off of (isShop ? [1, 2, 3, -1] : [1, 2, -1])) {
      const cand = (lines[i + off] || '').trim();
      if (cand && cand.length >= 2 && !metaLineRx.test(cand)) { storeCand = cand; break; }
    }
    const store = storeCand.replace(/\s*·.*$/, '').replace(/\s*Dostawa.*$/i, '').slice(0, 32).trim() || 'Sklep';
    if (noiseRx.test(store)) continue;
    if (srcClean && store.toLowerCase().replace(/\s+/g, '').includes(srcClean.split('.')[0])) continue;
    const key = store.toLowerCase() + '|' + p;
    if (seen.has(key)) continue;
    seen.add(key);
    const entry = { store, price: p, trusted: trustedRx.test(store) };
    allHits.push(entry);
    if (!brandRx || brandRx.test(ctx) || brandRx.test(store)) brandHits.push(entry);
  }

  // Code seen most often on the page. A single hit is usually a neighbouring product, so the caller gets the vote count.
  const votes = {};
  const skuMatches = txt.match(/\b(?:DK0A[A-Z0-9]{4,8}|[A-Z]{2}\d{4}[- ]?\d{3}|[A-Z]{2}\d{4}|(?:11|21|22)\d{4}(?:[- ]?[A-Z]{2}\d{3})?|A\d{4}[- ]?\d{4})\b/g) || [];
  for (const s of skuMatches) {
    if (/^(PL|EU|UK|US|XL|XS|XX|NO|IN|DE)\d/i.test(s)) continue;
    const c = s.replace(/[\s-]+/g, '');
    votes[c] = (votes[c] || 0) + 1;
  }
  const [sku, sku_votes] = Object.entries(votes).sort((a, b) => b[1] - a[1])[0] || ['', 0];

  const pool = isShop ? (brandHits.length >= 2 ? brandHits : allHits) : (brandHits.length >= 2 ? brandHits : []);
  if (!pool.length) {
    return {
      count: 0, low: 0, p25: 0, median: 0,
      trusted_count: 0, trusted_p25: 0, trusted_med: 0,
      spread: 0, confidence: 'low', sku, sku_votes,
      source: isShop ? 'shopping_sku' : 'lens',
      stores: [],
      matched_urls: topUrls,
    };
  }

  const stat = arr => {
    const ps = arr.map(x => x.price).sort((a, b) => a - b);
    const n = ps.length;
    if (!n) return { n: 0, low: 0, p25: 0, med: 0 };
    const med = n % 2 ? ps[(n - 1) / 2] : Math.round((ps[n / 2 - 1] + ps[n / 2]) / 2);
    const p25 = ps[Math.floor(n * 0.25)];
    return { n, low: ps[0], p25, med };
  };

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
    sku_votes,
    source: isShop ? 'shopping_sku' : 'lens',
    stores: clean.slice(0, 4).map(({ store, price, trusted: tr }) => ({ store, price, trusted: tr })),
    matched_urls: topUrls,
  };
}

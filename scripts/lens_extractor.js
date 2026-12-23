// Reusable Google Lens & Google Shopping (SKU fallback) price + SKU extractor for Perelki v13
// Filters out source outlet store, kids/used/lookalike noise, prioritizes exact brand & trusted PL/EU stores.
function extractPerelkiMarket(brandWord, srcDom, isShop) {
  const txt = document.body ? document.body.innerText : '';
  if (/nie jestem robotem|unusual traffic|captcha/i.test(txt)) return { captcha: true };
  const idx = isShop ? 0 : txt.indexOf('Dopasowania wizualne');
  const sec = idx >= 0 ? txt.slice(idx, idx + 11000) : txt.slice(0, 11000);
  const lines = sec.split(/\n+/).map(s => s.trim()).filter(Boolean);
  const trustedRx = /zalando|modivo|answear|boozt|about you|decathlon|allegro|amazon|adidas|nike|r-gol|supersklep|50\s*style|sizeer|martes|intersport|sportano|butyjana|11teamsports|basketzone|eastend|8a|eobuwie|jd\s*sports|footshop|dickies|champion|levi|carhartt/i;
  const noiseRx = /dzieci|junior|kids|chłopięc|dziewczęc|128|140|152|164|używan|pre-owned|second\s*hand|pepper|rabatex|vinted|olx|allegro\s*lokalnie|temu|aliexpress|fruit of the loom|stedman|jhk|sinsay|shein/i;
  const brandHits = [], allHits = [];
  const seen = new Set();
  for (let i = 0; i < lines.length; i++) {
    const m = lines[i].match(/^(\d[\d\s\u00a0]*(?:[,.]\d{2})?)\s*zł\*?$/i) || lines[i].match(/^PLN\s*(\d[\d\s\u00a0]*(?:[,.]\d{2})?)$/i);
    if (!m) continue;
    const p = Math.round(parseFloat(m[1].replace(/[\s\u00a0]+/g, '').replace(',', '.')));
    if (p < 35 || p > 2200) continue;
    const ctx = [lines[i-2]||'', lines[i-1]||'', lines[i+1]||'', lines[i+2]||''].join(' ');
    if (noiseRx.test(ctx)) continue;
    const storeCand = isShop ? (lines[i+1] || lines[i-1] || 'Sklep') : (lines[i+1] || 'Sklep');
    const store = storeCand.replace(/\s*·.*$/, '').slice(0, 30);
    if (srcDom && store.toLowerCase().replace(/\s+/g, '').includes(srcDom.replace(/\s+/g, ''))) continue;
    const key = store.toLowerCase() + '|' + p;
    if (seen.has(key)) continue;
    seen.add(key);
    const entry = { store, price: p, trusted: trustedRx.test(store) };
    allHits.push(entry);
    if (!brandWord || ctx.toLowerCase().includes(brandWord)) brandHits.push(entry);
  }
  const chosen = brandHits.length >= 3 ? brandHits : allHits;
  const prices = chosen.map(x => x.price).sort((a,b) => a - b);
  chosen.sort((a,b) => (b.trusted - a.trusted) || (a.price - b.price));
  let sku = '';
  const skuMatches = txt.match(/\b(?:DK0A[A-Z0-9]{4,8}|[A-Z]{2}\d{4}[- ]?\d{3}|[A-Z]{2}\d{4}|(?:11|21|22)\d{4}(?:[- ]?[A-Z]{2}\d{3})?|A\d{4}[- ]?\d{4})\b/g) || [];
  for (const s of skuMatches) {
    if (!/^(PL|EU|UK|US|XL|XS|XX|NO|IN|DE)\d/i.test(s)) { sku = s.replace(/\s+/g, ''); break; }
  }
  const n = prices.length;
  if (!n) return { count: 0, low: 0, p25: 0, median: 0, sku, source: isShop ? 'shopping_sku' : 'lens', stores: [] };
  const med = n % 2 ? prices[(n-1)/2] : Math.round((prices[n/2 - 1] + prices[n/2]) / 2);
  const p25 = prices[Math.floor(n * 0.25)];
  return { count: n, low: prices[0], p25, median: med, sku, source: isShop ? 'shopping_sku' : 'lens', stores: chosen.slice(0, 4).map(({store, price}) => ({store, price})) };
}

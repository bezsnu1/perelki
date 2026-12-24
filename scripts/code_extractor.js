// Reads the Google results page for "<brand> <producer code> cena" and returns ONLY shops that show this very code,
// one entry per shop with the price Google prints next to it. This is the strongest proof of a price. source: 'code'.
function perelkiByCode(code) {
  if (/nie jestem robotem|unusual traffic|nietypowy ruch|captcha/i.test(document.body?.innerText || '')) return { captcha: true };
  const own = (code || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const hasOwnCode = s => own.length >= 5 && (s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').includes(own);
  const badHost = /(?:^|\.)(?:google\.|gstatic\.|googleusercontent\.|youtube\.|facebook\.|instagram\.|pinterest\.|tiktok\.|reddit\.|vinted\.|olx\.|allegrolokalnie\.|pepper\.|mydealz\.|dealabs\.|ebay\.|depop\.|grailed\.|poshmark\.|vestiairecollective\.|wallapop\.|sprzedajemy\.|gumtree\.|kleinanzeigen\.|footy\.com|stockx\.|temu\.|aliexpress\.|shein\.|wikipedia\.)|^about\.google$/i;
  const used = /używan|pre-owned|second\s*hand|vintage/i;
  const gone = /brak w magazynie|wyprzedan|niedostępn|chwilowo brak|powiadom o dostępności|sold out|out of stock|ausverkauft|no disponible/i;
  const listing = /\/(?:listing|kategoria|kategorie|brands?|marka|search|szukaj|catalogsearch|collections)(?:\/?$|\/(?!.*\d{3}))|[?&](?:string|q|query|szukaj)=/i;
  const oldPrice = /regularn|katalogow|oryginaln|sugerowan|przed\s+obni|30\s+dni|najniższ|dostaw|wysyłk|rabat|oszcz|kupon|powyżej|taniej\s+o|\brat[aąy]?\b/i;
  const hostOf = a => { try { return new URL(a.href).hostname.toLowerCase().replace(/^www\./, ''); } catch { return ''; } };
  const links = [...document.querySelectorAll('a[href^="https://"]')].filter(a => { const h = hostOf(a); return h && !badHost.test(h); });
  const priceIn = t => {
    let best = 0;
    for (const m of t.matchAll(/(\d{1,3}(?:[\s\u00a0]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)\s*zł/gi)) {
      if (oldPrice.test(t.slice(Math.max(0, m.index - 26), m.index).split(/zł/i).pop())) continue;
      const p = Math.round(parseFloat(m[1].replace(/[\s\u00a0]+/g, '').replace(',', '.')));
      if (p >= 25 && p <= 2500 && (!best || p < best)) best = p;
    }
    return best;
  };
  const shops = new Map();
  for (const a of links) {
    // The result card = the largest box around the link that still belongs to one shop only.
    let box = a;
    for (let i = 0; i < 14 && box.parentElement; i++) {
      const up = box.parentElement;
      if ((up.innerText || '').length > 1500 || [...up.querySelectorAll('a[href^="https://"]')].some(x => { const h = hostOf(x); return h && !badHost.test(h) && h !== hostOf(a); })) break;
      box = up;
    }
    const text = (box.innerText || '').replace(/[\s\u00a0]+/g, ' ');
    if (!(hasOwnCode(a.href) || hasOwnCode(text)) || used.test(text)) continue;
    const u = new URL(a.href);
    for (const k of [...u.searchParams.keys()]) if (/^(?:srsltid|gclid|gad_|utm_)/i.test(k)) u.searchParams.delete(k);
    u.hash = '';
    if (u.pathname.length < 4 || listing.test(u.pathname + u.search)) continue;
    // Allegro mixes prices of other offers into its description, so only the link is kept.
    const host = hostOf(a), price = /^allegro\./.test(host) ? 0 : priceIn(text), had = shops.get(host);
    if (!had) shops.set(host, { url: u.href, store: host, lens_price: price, trusted: true, code_hit: true, gone: gone.test(text), is_pl: host.endsWith('.pl') || /\/pl(?:[-_\/]|$)/i.test(u.pathname) || /^(?:answear|r-gol|boozt|booztlet)\.com$/.test(host) });
    else {
      if (price && (!had.lens_price || price < had.lens_price)) had.lens_price = price;
      if (gone.test(text)) had.gone = true;
    }
  }
  const all = [...shops.values()].sort((a, b) => (b.is_pl - a.is_pl) || ((a.lens_price || 9999) - (b.lens_price || 9999)));
  const open = all.filter(x => !x.gone), polish = open.filter(x => x.is_pl);
  // Foreign shops only help when Poland shows almost nothing.
  const found = polish.concat(polish.length < 2 ? open.filter(x => !x.is_pl).slice(0, 3) : []).slice(0, 8);
  const ps = found.filter(x => x.is_pl && x.lens_price).map(x => x.lens_price).sort((a, b) => a - b);
  return {
    source: 'code', count: ps.length, low: ps[0] || 0, p25: ps[Math.floor(ps.length * 0.25)] || 0,
    median: ps[Math.floor((ps.length - 1) / 2)] || 0, confidence: ps.length >= 2 ? 'high' : (ps.length ? 'medium' : 'low'),
    code_hits: found.length,
    sold_out: all.filter(x => x.gone && x.is_pl).slice(0, 3).map(x => ({ store: x.store, price: x.lens_price, url: x.url })),
    matched_urls: found.map(({ is_pl, gone: g, ...x }) => x),
  };
}

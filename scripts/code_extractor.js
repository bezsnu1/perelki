// Reads the Google results page for "<brand> <producer code> cena" and returns ONLY shops that show this very code,
// one entry per shop with the price Google prints next to it. This is the strongest proof of a price. source: 'code'.
function perelkiByCode(code) {
  if (/nie jestem robotem|unusual traffic|nietypowy ruch|captcha/i.test(document.body?.innerText || '')) return { captcha: true };
  const own = (code || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const buildCodeRx = c => {
    if (!c || c.length < 5 || !/\d{3}/.test(c)) return null;
    const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const parts = [esc(c)];
    if (c.length === 9 && /^(?:[A-Z]{2}\d{7}|\d{9})$/.test(c)) {
      parts.push(esc(c.slice(0, 6)) + '[-_ /.]{0,2}' + esc(c.slice(6)));
    } else if (c.length === 10 && /^\d{10}$/.test(c)) {
      parts.push(esc(c.slice(0, 7)) + '[-_ /.]{0,2}' + esc(c.slice(7)));
    } else if (c.length === 8 && /^\d{8}$/.test(c)) {
      parts.push(esc(c.slice(0, 6)) + '[-_ /.]{0,2}' + esc(c.slice(6)));
    } else if (c.length === 9 && /^A\d{8}$/.test(c)) {
      parts.push(esc(c.slice(0, 5)) + '[-_ /.]{0,2}' + esc(c.slice(5)));
    } else if (c.length === 11 && /^(?:11|20|21|22)\d{4}[A-Z]{2}\d{3}$/.test(c)) {
      parts.push(esc(c.slice(0, 6)) + '[-_ /.]{0,2}' + esc(c.slice(6)));
    }
    return new RegExp(`(?<![A-Z0-9])(?:${parts.join('|')})(?:(?![A-Z0-9])|(?=(?:2XS|XXS|XS|S|M|L|XL|XXL|2XL|3XL)(?![A-Z0-9])))`, 'i');
  };
  const ownRx = buildCodeRx(own);
  const hasOwnCode = s => Boolean(ownRx && s && ownRx.test(s));
  const badHost = /(?:^|\.)(?:google\.|gstatic\.|googleusercontent\.|youtube\.|youtu\.be|facebook\.|instagram\.|pinterest\.|tiktok\.|reddit\.|twitter\.|x\.com|vinted\.|olx\.|allegrolokalnie\.|pepper\.|mydealz\.|dealabs\.|ebay\.|depop\.|grailed\.|poshmark\.|vestiairecollective\.|retromarche\.|wallapop\.|sprzedajemy\.|gumtree\.|kleinanzeigen\.|marktplaats\.|leboncoin\.|subito\.|willhaben\.|footy\.com|stockx\.|temu\.|aliexpress\.|shein\.|wikipedia\.|merkandi\.|zentrada\.|stocklots|skapiec\.|allani\.|domodi\.|glami\.|modago\.|shopsy\.)|^about\.google$/i;
  const used = /u[zż]ywan|pre-?owned|second\s*hand|vintage/i;
  const kids = /(?:^|[^a-z0-9ąćęłńóśźż])(?:dzieci[a-z0-9ąćęłńóśźż]*|dzieck[a-z0-9ąćęłńóśźż]*|junior[a-z0-9ąćęłńóśźż]*|kids?|kinder[a-z0-9äöüß]*|jugend[a-z0-9äöüß]*|youth|boys?|girls?|ch[lł]opi[eę]c[a-z0-9ąćęłńóśźż]*|dziewcz[eę]c[a-z0-9ąćęłńóśźż]*|jr|gs|ps|td)(?=$|[^a-z0-9ąćęłńóśźż])|\b(?:122|128|137|140|147|152|158|164|170)\s*cm\b/i;
  const gone = /brak w magazynie|wyprzedan|niedostępn|chwilowo brak|powiadom o dostępności|oferta\s+zako[nń]czona|zako[nń]czon[ae]|archiwum|sold out|out of stock|ausverkauft|no disponible/i;
  const otherUrlCode = path => {
    if (!own || hasOwnCode(path)) return false;
    const m = path.toUpperCase().match(/(?<![A-Z0-9])(?:[A-Z]{2}\d{4}(?:[-_ ]?\d{3})?|DK0A[A-Z0-9]{4,8}|I0\d{5}[-_ ]?[A-Z0-9]{4})(?![A-Z0-9])/g) || [];
    return m.some(tok => {
      const norm = tok.replace(/[^A-Z0-9]/g, '');
      return norm.length >= 6 && norm !== own && !/^(?:SS|FW|AW|SP|FA|HO|SU|EU|PL|UK|US|DE|XL|XS|XX)20\d{2}$/.test(norm);
    });
  };
  const listing = /\/(?:listing|kategoria|kategorie|brands?|mark[ai]|search|szukaj|catalogsearch|collections)(?:\/?$|\/(?!.*\d{3}))|[?&](?:string|q|query|szukaj)=/i;
  const oldPrice = /regularn|katalogow|oryginaln|sugerowan|detaliczn|przed\s+obni|30\s+dni|najniższ|zwykle|było|poprzedni|dostaw|wysyłk|przesyłk|kurier|paczkomat|zamówieni|rabat|oszcz|kupon|powyżej|taniej\s+o|\brat[aąy]?\b|ratach|miesięcz/i;
  const modelNumBefore = /(?:air[\s-]*force|jordan|air[\s-]*max|vomero|pegasus|dunk|tiro|entrada|condivo|squadra|campus|sl|xt|gel)\s*$/i;
  const hostOf = a => { try { return new URL(a.href).hostname.toLowerCase().replace(/^www\./, ''); } catch { return ''; } };
  const links = [...document.querySelectorAll('a[href^="https://"]')].filter(a => { const h = hostOf(a); return h && !badHost.test(h); });
  const priceIn = raw => {
    const t = (raw || '').replace(/[^\S\u00a0\u202f]+/g, ' ')
      // Don't read the colour suffix in "FZ3615-570 120 zł" as a thousands group.
      .replace(/\b(?:[a-z]{2}\d{4}|\d{6})[- ]\d{3}(?=\s+\d)/gi, ' ');
    let best = 0;
    const rxs = [
      /(?<![\d.,])(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)\s*(?:zł(?![a-z0-9ąćęłńóśźż])|PLN\b)/gi,
      /\bPLN[\s\u00a0\u202f]*(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)(?![\d.,])/gi,
    ];
    for (const rx of rxs) {
      for (const m of t.matchAll(rx)) {
        const before = t.slice(Math.max(0, m.index - 48), m.index).split(/zł|PLN/i).pop() || '';
        if (oldPrice.test(before)) continue;
        let numStr = m[1];
        if (/^\d{1,2} \d{3}(?:[,.]\d{2})?$/.test(numStr) && modelNumBefore.test(before)) {
          numStr = numStr.split(' ').pop();
        }
        const p = parseFloat(numStr.replace(/[\s\u00a0\u202f]+/g, '').replace(',', '.'));
        if (p >= 25 && p <= 2500 && (!best || p < best)) best = p;
      }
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
    const rawText = box.innerText || '';
    const text = rawText.replace(/[\s\u00a0\u202f]+/g, ' ');
    const u = new URL(a.href);
    for (const k of [...u.searchParams.keys()]) if (/^(?:srsltid|gclid|gad_|utm_|fbclid)/i.test(k)) u.searchParams.delete(k);
    u.hash = '';
    let urlPath = u.pathname;
    let urlSubject = u.pathname + ' ' + u.search;
    try { urlPath = decodeURIComponent(u.pathname); urlSubject = urlPath + ' ' + u.search; } catch {}
    const urlCode = hasOwnCode(urlPath);
    if (!(urlCode || hasOwnCode(urlSubject) || hasOwnCode(text)) || used.test(text) || kids.test(urlPath) || kids.test(text)) continue;
    if (otherUrlCode(urlPath)) continue;
    if (u.pathname.length < 4 || listing.test(u.pathname + u.search)) continue;
    // Allegro mixes prices of other offers into its description, so only the link is kept.
    const host = hostOf(a), price = /^allegro\./.test(host) ? 0 : priceIn(rawText), had = shops.get(host);
    if (!had) shops.set(host, { url: u.href, store: host, lens_price: price, trusted: true, code_hit: true, url_code: urlCode, gone: gone.test(text), is_pl: host.endsWith('.pl') || /\/pl(?:[-_\/]|$)/i.test(u.pathname) || /^(?:answear|r-gol|boozt|booztlet|(?:sklep\.)?sizeer|futbolemotion)\.com$/.test(host) });
    else {
      if (urlCode && !had.url_code) { had.url = u.href; had.url_code = true; }
      if (price && (!had.lens_price || price < had.lens_price)) had.lens_price = price;
      if (gone.test(text)) had.gone = true;
    }
  }
  const all = [...shops.values()].sort((a, b) => (b.url_code - a.url_code) || (b.is_pl - a.is_pl) || ((a.lens_price || 9999) - (b.lens_price || 9999)));
  const open = all.filter(x => !x.gone), polish = open.filter(x => x.is_pl);
  // Foreign shops only help when Poland shows almost nothing.
  const found = polish.concat(polish.length < 2 ? open.filter(x => !x.is_pl).slice(0, 3) : []).slice(0, 8);
  const ps = found.filter(x => x.is_pl && x.lens_price).map(x => x.lens_price).sort((a, b) => a - b);
  return {
    source: 'code', count: ps.length, low: ps[0] || 0, p25: ps[Math.floor(ps.length * 0.25)] || 0,
    median: ps[Math.floor((ps.length - 1) / 2)] || 0, confidence: ps.length >= 2 ? 'high' : (ps.length ? 'medium' : 'low'),
    code_hits: found.length,
    sold_out: all.filter(x => x.gone && x.is_pl).slice(0, 3).map(x => ({ store: x.store, price: x.lens_price, url: x.url })),
    matched_urls: found.map(({ is_pl, gone: g, url_code, ...x }) => x),
  };
}

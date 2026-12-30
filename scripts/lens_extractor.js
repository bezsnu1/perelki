// Pure Google Lens & Google Shopping v17 extractor:
// 1. Extracts clean brand/garment-matched retail prices, trims outliers, computes trusted PL/EU stats + confidence.
// 2. Extracts direct external product page URLs (<a href>) from Google Lens visual matches (or Google Web results)
//    so lens_store_checker.py can visit the actual store pages and verify the real live cheapest in-stock price!
// 3. Optional 5th argument: the offer's own producer code. Links that show this code go first (only they can prove a price).
// Offers with a producer code are checked first with code_extractor.js, which is shorter and more certain.
// Optional 6th argument: the offer's own title. A visual match that repeats its distinctive words is marked `same`,
// so a shop with the very same product counts more than a lookalike.
function extractPerelkiMarket(brandWord, srcDom, isShop, garment, ownSku, ownTitle) {
  const txt = document.body ? document.body.innerText : '';
  if (/nie jestem robotem|unusual traffic|nietypowy ruch|captcha/i.test(txt)) return { captcha: true };
  let idx = 0;
  if (!isShop) {
    idx = -1;
    for (const marker of ['Dopasowania wizualne', 'Dopasowania ścisłe', 'Dokładne dopasowania', 'Visual matches', 'Exact matches']) {
      const pos = txt.indexOf(marker);
      if (pos >= 0 && (idx < 0 || pos < idx)) idx = pos;
    }
  }
  const sec = idx >= 0 ? txt.slice(idx, idx + 12000) : txt.slice(0, 12000);
  const lines = sec.split(/\n+/).map(s => s.trim()).filter(Boolean);

  const W = 'a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ';
  const wb = body => new RegExp(`(?<![${W}])(?:${body})(?![${W}])`, 'i');

  const trustedRx = wb(
    'zalando|modivo|answear|boozt(?:let)?|about\\s*you|decathlon|allegro|amazon|adidas|nike|jordan|r-?gol|supersklep|50\\s*style|sizeer|martes|intersport|sportano|butyjana|11\\s*teamsports|top4running|basketzone|eastend|distance|snipes|foot\\s*locker|sportisimo|8a|skalnik|eobuwie|jd\\s*sports|footshop|prm|limango|otrium|ceneo|sportroom|unisport|asos|dickies|champion|levi\'?s|carhartt'
  );
  // Noise matched in titles/cards/URL paths (avoid generic Polish words like "dni temu" or colorways "Bright Mango" / "Red Pepper").
  const noiseRx = new RegExp(
    `(?<![${W}])(?:dzieci[${W}]*|dzieck[${W}]*|junior[${W}]*|kids?|ch[lł]opi[eę]c[${W}]*|dziewcz[eę]c[${W}]*|m[lł]odzie[zż][${W}]*|niemowl[${W}]*|infant[${W}]*|toddler[${W}]*|youth|boys?|girls?|kinder[${W}]*|jugend[${W}]*|u[zż]ywan[${W}]*|pre-?owned|second\\s*hand|vintage|rabatex|vinted|olx|allegro\\s*lokalnie|allegrolokalnie|temu\\.com|aliexpress|shein|sinsay|zara|h&m|cropp|bershka|pull\\s*&\\s*bear|stradivarius|primark|pepco|kiabi|c&a|lidl|biedronka|4f|outhorn|karrimor|domyos|kipsta|kalenji|quechua|fruit\\s+of\\s+the\\s+loom|stedman|jhk|pinterest|instagram|facebook|tiktok|reddit|youtube|ebay|depop|grailed|poshmark|vestiaire|stockx|pepper\\.(?:pl|com)|mango\\.com|reserved\\.com|housebrand\\.com)(?![${W}])`
    + `|\\b(?:8[06]|9[28]|1[0-5]\\d|16[0-4])\\s*cm\\b`
    + `|\\b(?:9[28]|1[0-6]\\d)\\s*[-–\\/]\\s*(?:9[28]|1[0-6]\\d|170)\\b`,
    'i'
  );
  // Store-name-only rejections (brands/platforms whose names also appear as ordinary words or colorways in product titles).
  const storeNoiseRx = wb('temu|pepper|house|mango|reserved');

  const g = (garment || '').toLowerCase();
  const garmentRejectMap = {
    hoodie: wb(`skarpet[${W}]*|socks?|socken|czapk[${W}]*|beanie|m[uü]tz[${W}]*|torb[${W}]*|plecak[${W}]*|koszulk[${W}]*|t-?shirt|tee|spodenk[${W}]*|shorts?|szort[${W}]*|klap(?:k[${W}]*|ek)|slides?|spodni[${W}]*|pants?|jogger[${W}]*|leggin[${W}]*|hose[${W}]*|buty|sneakers[${W}]*|shoes?|schuh[${W}]*|sp[oó]dnic[${W}]*|skirt`),
    jacket: wb(`skarpet[${W}]*|socks?|socken|czapk[${W}]*|beanie|m[uü]tz[${W}]*|torb[${W}]*|plecak[${W}]*|koszulk[${W}]*|t-?shirt|tee|spodenk[${W}]*|shorts?|szort[${W}]*|klap(?:k[${W}]*|ek)|slides?|spodni[${W}]*|pants?|jogger[${W}]*|leggin[${W}]*|hose[${W}]*|buty|sneakers[${W}]*|shoes?|schuh[${W}]*|sp[oó]dnic[${W}]*|skirt`),
    pants: wb(`bluz(?:a|y|e|ę|ą|ie|o)?|hoodie|sweatshirt|kurtk[${W}]*|jacket|jacke[${W}]*|koszulk[${W}]*|t-?shirt|tee|spodenk[${W}]*|shorts?|szort[${W}]*|sp[oó]dnic[${W}]*|skirt|buty|sneakers[${W}]*|shoes?|schuh[${W}]*|czapk[${W}]*|skarpet[${W}]*|socks?|socken`),
    shorts: wb(`kurtk[${W}]*|jacket|jacke[${W}]*|bluz(?:a|y|e|ę|ą|ie|o)?|hoodie|sweatshirt|koszulk[${W}]*|t-?shirt|tee|spodni[${W}]*|pants?|jogger[${W}]*|leggin[${W}]*|hose[${W}]*|buty|sneakers[${W}]*|shoes?|schuh[${W}]*|skarpet[${W}]*|socks?|socken|czapk[${W}]*`),
    tee: wb(`kurtk[${W}]*|jacket|jacke[${W}]*|bluz(?:a|y|e|ę|ą|ie|o)?|hoodie|sweatshirt|spodni[${W}]*|pants?|jogger[${W}]*|leggin[${W}]*|hose[${W}]*|spodenk[${W}]*|shorts?|szort[${W}]*|buty|sneakers[${W}]*|shoes?|schuh[${W}]*|skarpet[${W}]*|socks?|socken|czapk[${W}]*`),
    shoe: wb(`bluz(?:a|y|e|ę|ą|ie|o)?|hoodie|sweatshirt|kurtk[${W}]*|jacket|jacke[${W}]*|spodni[${W}]*|pants?|hose[${W}]*|koszulk[${W}]*|t-?shirt|tee|spodenk[${W}]*|shorts?|szort[${W}]*|skarpet[${W}]*|socks?|socken`),
  };
  const garmentRejectRx = garmentRejectMap[g] || null;

  const bw = (brandWord || '').toLowerCase().trim();
  const brandAliasMap = {
    nike: /(?<![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])(?:nike(?:lab|sb|court)?|swoosh|dri[\s_-]?fit|tech[\s-]*fleece|air[\s-]*max|air[\s-]*force|nsw)(?![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])/i,
    jordan: /(?<![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])(?:(?:air[\s-]?)?jordan|jumpman|nike[\s-]+(?:air[\s-]+)?(?:m|w)[\s-]+j|aj[\s-]?[1-9]\d?)(?![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])/i,
    adidas: /(?<![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])(?:adidas(?:originals)?|adicolor|trefoil|terrex|tiro|firebird|beckenbauer|zne|z\.n\.e\.?|z[\s-]n[\s-]e)(?![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])/i,
    "levi's": wb("levi['\\s-]?s|levis"),
    'the north face': wb('the[\\s-]+north[\\s-]+face|north[\\s-]+face|tnf'),
    'carhartt wip': wb('carhartt(?:[\\s-]+wip)?'),
    'new balance': wb('new[\\s-]*balance'),
    'under armour': wb('under[\\s-]+armo(?:u)?r'),
    'ralph lauren': wb('(?:polo[\\s-]+)?ralph[\\s-]+lauren'),
    'tommy hilfiger': wb('tommy[\\s-]+(?:hilfiger|jeans)'),
    'calvin klein': wb('calvin[\\s-]+klein'),
    "arc'teryx": wb("arc['\\s-]?teryx|arcteryx"),
    'stüssy': wb('st[uü]ssy'),
    'lyle & scott': wb('lyle[\\s-]+(?:&|and)[\\s-]+scott|lyle[\\s-]+scott'),
    'hugo boss': wb('hugo[\\s-]+boss|boss|hugo'),
  };
  const brandRx = brandAliasMap[bw] || (bw
    ? wb(bw.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '[\\s-]+'))
    : null);

  const ownCode = (ownSku || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  const buildCodeRx = (brandKey, code) => {
    if (!code || code.length < 5 || !/\d{3}/.test(code)) return null;
    let style = code, colour = '';
    if ((brandKey === 'nike' || brandKey === 'jordan') && code.length === 9) {
      style = code.slice(0, 6); colour = code.slice(6);
    } else if (brandKey === 'under armour' && code.length === 10) {
      style = code.slice(0, 7); colour = code.slice(7);
    } else if (brandKey === 'puma' && code.length === 8 && /^\d+$/.test(code)) {
      style = code.slice(0, 6); colour = code.slice(6);
    } else if (brandKey === 'champion' && code.length === 11) {
      style = code.slice(0, 6); colour = code.slice(6);
    } else if (brandKey === "levi's" && code.length === 9) {
      style = code.slice(0, 5); colour = code.slice(5);
    }
    const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const body = esc(style) + (colour ? '[-_ /.]{0,2}' + esc(colour) : '');
    return new RegExp(`(?<![A-Z0-9])${body}(?:(?![A-Z0-9])|(?=(?:2XS|XXS|XS|S|M|L|XL|XXL|2XL|3XL)(?![A-Z0-9])))`, 'i');
  };
  const ownCodeRx = buildCodeRx(bw, ownCode);
  const hasOwnCode = s => Boolean(ownCodeRx && s && ownCodeRx.test(s));

  const sameSellerMap = {
    'skstore.eu': 'warsawsneakerstore.com',
    'queens.pl': 'footshop.pl',
    'sportrabat.pl': 'sportspar.de',
    'booztlet.com': 'boozt.com',
    '50style.pl': 'sizeer.com',
    'sklep.sizeer.com': 'sizeer.com',
    'otrium.com': 'otrium.pl',
    'otrium.de': 'otrium.pl',
    'mandmdirect.com': 'mandm.com',
    'sportano.de': 'sportano.pl',
    'modivo.de': 'modivo.pl',
    'zalando.de': 'zalando.pl',
  };
  const cleanHost = h => (h || '').toLowerCase().replace(/^(?:www|en|eu|shop|sklep|m)\./, '').replace(/\s+/g, '');
  const sellerOf = h => {
    const c = cleanHost(h);
    return sameSellerMap[c] || c;
  };
  const stemOf = h => (sellerOf(h).split('.')[0] || '').replace(/[^a-z0-9]/g, '');
  const srcClean = cleanHost(srcDom);
  const srcSeller = sellerOf(srcDom);
  const srcLabel = srcSeller.split('.')[0] || '';
  const srcStem = stemOf(srcDom);
  const isSameStoreHost = host => Boolean(srcSeller && (sellerOf(host) === srcSeller || (srcStem.length >= 4 && stemOf(host) === srcStem)));
  const isSameStoreName = store => {
    if (!srcLabel || srcLabel.length < 3) return false;
    const normStore = (store || '').toLowerCase().replace(/[^a-z0-9]+/g, '');
    const normSrc = srcLabel.replace(/[^a-z0-9]+/g, '');
    if (normSrc.length < 3) return false;
    if (normStore === normSrc || normStore.startsWith(normSrc) || (normStore.length >= 4 && normSrc.includes(normStore))) return true;
    if (srcSeller === 'sizeer.com' && (normStore.includes('sizeer') || normStore.includes('50style'))) return true;
    if (srcSeller === 'sportspar.de' && (normStore.includes('sportspar') || normStore.includes('sportrabat'))) return true;
    if (srcSeller === 'warsawsneakerstore.com' && /skstore|warsawsneakerstore/.test(normStore)) return true;
    if (srcSeller === 'footshop.pl' && /queens|footshop/.test(normStore)) return true;
    if (srcSeller === 'boozt.com' && normStore.includes('boozt')) return true;
    return false;
  };

  const oldPriceRx = /regularn|katalogow|oryginaln|sugerowan|detaliczn|przed\s+obni|30\s+dni|najniższ|zwykle|było|poprzedni|dostaw|wysyłk|przesyłk|kurier|paczkomat|zamówieni|rabat|oszcz|kupon|powyżej|taniej\s+o|\brat[aąy]?\b|ratach|miesięcz/i;
  const modelNumBeforeRx = /(?:air[\s-]*force|jordan|air[\s-]*max|vomero|pegasus|dunk|tiro|entrada|condivo|squadra|campus|sl|xt|gel)\s*$/i;
  const parsePrices = (raw, minP, maxP) => {
    const found = [];
    const text = (raw || '').replace(/[^\S\u00a0\u202f]+/g, ' ')
      // Don't read the colour suffix in "FZ3615-570 120 zł" as a thousands group.
      .replace(/\b(?:[a-z]{2}\d{4}|\d{6})[- ]\d{3}(?=\s+\d)/gi, ' ');
    const rxs = [
      /(?<![\d.,])(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)\s*(?:zł\*?(?![a-z0-9ąćęłńóśźż])|PLN\b)/gi,
      /\bPLN[\s\u00a0\u202f]*(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)(?![\d.,])/gi,
    ];
    for (const rx of rxs) {
      for (const m of text.matchAll(rx)) {
        const before = text.slice(Math.max(0, m.index - 48), m.index).split(/zł|PLN/i).pop() || '';
        if (oldPriceRx.test(before)) continue;
        let numStr = m[1];
        // Prevent fusing model number + price separated by plain space (e.g. "Jordan 1 399,00 zł" -> "399,00", not 1399).
        if (/^\d{1,2} \d{3}(?:[,.]\d{2})?$/.test(numStr) && modelNumBeforeRx.test(before)) {
          numStr = numStr.split(' ').pop();
        }
        const pv = parseFloat(numStr.replace(/[\s\u00a0\u202f]+/g, '').replace(',', '.'));
        if (pv >= minP && pv <= maxP) found.push(pv);
      }
    }
    return found;
  };

  // Distinctive words of the offer: without the brand, garment type, gender, colours and filler.
  const plain = t => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l');
  const genericRx = /^(?:adidas|nike|jordan|air|puma|originals?|sportswear|performance|men|mens|man|women|womens|damsk\w*|mesk\w*|mezczyzn\w*|kobiet\w*|unisex|dla|niego|niej|the|and|with|und|mit|herren|damen|kolor\w*|colou?r|size|rozmiar\w*|now\w*|new|sport\w*|treningow\w*|training|bluz\w*|kurtk\w*|koszulk\w*|spodni\w*|spodenk\w*|szort\w*|dres\w*|kaptur\w*|zamek|zamkiem|rozpinan\w*|hood\w*|sweatshirt|jacket|jacke|hose|shorts?|pants?|joggers?|jogger\w*|shirt|tee|tshirt|top|track|full|zip|regular|slim|loose|fit|cotton|bawelnian\w*|logo|buty|shoes?|sneakers?|black|white|blue|navy|red|green|grey|gray|beige|brown|pink|yellow|orange|purple|czarn\w*|bial\w*|niebiesk\w*|granatow\w*|czerwon\w*|zielon\w*|szar\w*|bezow\w*|brazow\w*|rozow\w*|zolt\w*|pomaranczow\w*|fioletow\w*|kup|sklep|cena|pack|zimow\w*|letni\w*|wiosenn\w*|jesienn\w*|przejsciow\w*|pikowan\w*|puchow\w*|puffer|winter|jeans\w*|dzins\w*|denim|prost\w*|straight|szerok\w*|wide|oversize\w*|over|polar\w*|softshell|wiatrowk\w*|parka|kamizelk\w*|vest|long|sleeve|rekaw\w*|krotki\w*|dlugi\w*|print\w*|nadruk\w*|okragl\w*|dekolt\w*|kieszen\w*|material\w*|wygodn\w*|modn\w*|casual\w*|sportow\w*|miejsk\w*|codzienn\w*|crew|crewneck|neck|small|big|large|medium|duz\w*|mal\w*|xxs|xxl|2xl|3xl|cm|nsw|semi|dark|light|jasn\w*|ciemn\w*|cream|krem\w*|olive|khaki|ogrodnicz\w*|cargo|bojow\w*|carpenter)$/;
  const brandWords = plain(brandWord).split(/[^a-z0-9]+/).filter(Boolean);
  const wordsOf = t => [...new Set(plain(t).split(/[^a-z0-9]+/).filter(w => (/^\d{2,3}$/.test(w) || w.length >= 3) && !genericRx.test(w) && !brandWords.includes(w)))];
  const ownWords = wordsOf(ownTitle), ownNums = ownWords.filter(w => /^\d{2,3}$/.test(w));
  const isSameTitle = text => {
    if (hasOwnCode(text)) return true;
    if (!ownWords.length) return false;
    const other = new Set(wordsOf(text)), nums = [...other].filter(w => /^\d{2,3}$/.test(w));
    if (ownNums.length && nums.length && !ownNums.some(n => other.has(n))) return false;
    const hits = ownWords.filter(w => other.has(w)).length;
    // A single word is enough only when it is the model name itself, e.g. "Pierce Pant".
    if (ownWords.length === 1) return hits === 1 && /^[a-z]{5,}$/.test(ownWords[0]);
    return hits >= 3 || (hits >= 2 && hits / ownWords.length >= 0.5);
  };
  const minPrice = g === 'tee' || g === 'shorts' ? 20 : 35;
  const cards = [];
  const goneRx = /out of stock|sold out|ausverkauft|wyprzedan|brak w magazynie|niedostępn|chwilowo brak|zako[nń]czon|archiwum/i;

  // --- Part A: Extract direct external product URLs from <a> elements ---
  const matchedUrls = [];
  const seenUrl = new Set();
  const badHostRx = /(?:^|\.)(?:google\.|gstatic\.|googleusercontent\.|youtube\.|youtu\.be|facebook\.|instagram\.|pinterest\.|tiktok\.|reddit\.|twitter\.|x\.com|vinted\.|olx\.|allegrolokalnie\.|pepper\.|mydealz\.|dealabs\.|ebay\.|depop\.|grailed\.|poshmark\.|vestiairecollective\.|retromarche\.|wallapop\.|sprzedajemy\.|gumtree\.|kleinanzeigen\.|marktplaats\.|leboncoin\.|subito\.|willhaben\.|footy\.com|stockx\.|secondhand|vintage|temu\.|aliexpress\.|shein\.|sinsay\.|zara\.|hm\.com|reserved\.|cropp\.|housebrand\.|bershka\.|pullandbear\.|stradivarius\.|mango\.|lidl\.|wikipedia\.|merkandi\.|zentrada\.|stocklots|skapiec\.|allani\.|domodi\.|glami\.|modago\.|shopsy\.)/i;
  const listingRx = /\/(?:listing|kategoria|kategorie|brands?|mark[ai]|search|szukaj|catalogsearch|collections)(?:\/?$|\/(?!.*\d{3}))|[?&](?:string|q|query|szukaj)=/i;
  const hostOfLink = el => { try { return new URL(el.href).hostname.toLowerCase().replace(/^www\./, ''); } catch { return ''; } };
  for (const a of document.querySelectorAll('a[href]')) {
    let href = a.href || '';
    if (!href.startsWith('https://')) continue;
    let host = '';
    let path = '';
    let cleanUrl = '';
    try {
      const u = new URL(href);
      if (u.username || u.password || u.port) continue;
      host = u.hostname.toLowerCase().replace(/^www\./, '');
      path = u.pathname || '/';
      for (const k of [...u.searchParams.keys()]) {
        if (/^(?:srsltid|gclid|gad_|utm_|fbclid)/i.test(k)) u.searchParams.delete(k);
      }
      u.hash = '';
      cleanUrl = u.href;
    } catch { continue; }
    if (!host || badHostRx.test(host)) continue;
    if (isSameStoreHost(host)) continue;
    if (path === '/' || path.length < 4 || listingRx.test(path)) continue;
    if (/^\/[a-z]{2,9}\/?$/i.test(path)) continue;
    let box = a;
    for (let upStep = 0; upStep < 6 && box.parentElement; upStep++) {
      const up = box.parentElement;
      if ((up.innerText || '').length > 700) break;
      const otherHost = [...up.querySelectorAll('a[href^="https://"]')].some(x => {
        const h = hostOfLink(x);
        // Another product of the same shop is another card too: its price and name must not mix with this one.
        return h && !badHostRx.test(h) && (h !== host || x.href.split(/[?#]/)[0] !== href.split(/[?#]/)[0]);
      });
      if (otherHost) break;
      box = up;
    }
    const rawCardText = (box.innerText || a.innerText || a.getAttribute('aria-label') || '').trim();
    const cardText = rawCardText.replace(/\s+/g, ' ').trim();
    if (!cardText || cardText.length < 5) continue;
    let urlSubject = host + path;
    try { urlSubject = host + decodeURIComponent(path); } catch {}
    if (noiseRx.test(cardText) || noiseRx.test(urlSubject)) continue;
    if (garmentRejectRx && garmentRejectRx.test(cardText)) continue;
    const brandOk = !brandRx || brandRx.test(cardText) || brandRx.test(urlSubject);
    if (!brandOk) continue;
    const normU = cleanUrl.split('?')[0].replace(/\/+$/, '');
    if (seenUrl.has(normU)) continue;
    seenUrl.add(normU);
    const prices = parsePrices(rawCardText, minPrice, 2200);
    const lensPrice = prices.length ? Math.min(...prices) : 0;
    const gone = goneRx.test(cardText), same = isSameTitle(cardText + ' ' + urlSubject);
    if (prices.length) cards.push({ url: cleanUrl, host, prices, same, gone, text: cardText.toLowerCase() });
    if (gone) continue;
    const isPlOrEu = /\.(?:pl|de|eu|com|nl|cz|sk|fr|at)$/i.test(host);
    if (!isPlOrEu) continue;
    matchedUrls.push({
      url: cleanUrl,
      store: host,
      lens_price: lensPrice,
      trusted: trustedRx.test(host),
      code_hit: hasOwnCode(urlSubject) || hasOwnCode(cardText),
      same,
      is_pl: host.endsWith('.pl') || /\/pl(?:[-_\/]|$)/i.test(path) || /^(?:answear|r-gol|boozt|booztlet|(?:sklep\.)?sizeer|futbolemotion)\.com$/.test(host),
    });
  }
  matchedUrls.sort((a, b) => (b.code_hit - a.code_hit) || (b.same - a.same) || (b.is_pl - a.is_pl) || (b.trusted - a.trusted) || ((a.lens_price || 9999) - (b.lens_price || 9999)));
  const topUrls = matchedUrls.slice(0, 5).map(({ url, store, lens_price, trusted, code_hit }) => ({ url, store, lens_price, trusted, code_hit }));

  // --- Part B: Extract price stats from Lens/Shopping text ---
  const brandHits = [], allHits = [];
  const seen = new Set();
  const metaLineRx = /^(?:\(?\d[\d\s\u00a0\u202f,.]*(?:zł|pln|eur|€|usd|\$|gbp|£)\)?|zwykle\s+\d|najtaniej|najniższa|cena|dostawa|bezpłatna|darmowa|obniżka|promocja|stara cena|w magazynie|nowość|\d+[.,]\d+\s*\()/i;

  // Below the pictures Google lists ordinary web results: there the line next to a price is a description, not a shop.
  const webAt = lines.findIndex(l => /^(?:Wyniki wyszukiwania w sieci|Web results)$/i.test(l));
  for (let i = 0; i < lines.length; i++) {
    if (oldPriceRx.test(lines[i])) continue;
    const m = lines[i].match(/^(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)\s*(?:zł\*?|PLN)(?:\s*[·•|].*)?$/i)
      || lines[i].match(/^PLN[\s\u00a0\u202f]*(\d{1,3}(?:[\s\u00a0\u202f]\d{3})+(?:[,.]\d{2})?|\d+(?:[,.]\d{2})?)(?:\s*[·•|].*)?$/i);
    if (!m) continue;
    const p = parseFloat(m[1].replace(/[\s\u00a0\u202f]+/g, '').replace(',', '.'));
    if (p < minPrice || p > 2200) continue;
    const ctx = [lines[i - 2] || '', lines[i - 1] || '', lines[i + 1] || '', lines[i + 2] || ''].join(' ');
    if (noiseRx.test(ctx)) continue;
    if (garmentRejectRx && garmentRejectRx.test(ctx)) continue;
    let storeCand = 'Sklep';
    for (const off of (isShop ? [1, 2, 3, -1] : [1, 2, -1])) {
      const cand = (lines[i + off] || '').trim();
      if (cand && cand.length >= 2 && !metaLineRx.test(cand)) { storeCand = cand; break; }
    }
    const webCard = webAt >= 0 && i > webAt
      ? cards.find(c => c.prices.includes(p) && [1, 2, 3].some(n => (lines[i - n] || '').length >= 8 && c.text.includes(lines[i - n].toLowerCase().replace(/\s+/g, ' ')))) : null;
    if (webAt >= 0 && i > webAt && !webCard) continue;
    if (webCard) storeCand = webCard.host;
    const store = storeCand.replace(/\s*·.*$/, '').replace(/\s*Dostawa.*$/i, '').slice(0, 32).trim() || 'Sklep';
    if (noiseRx.test(store) || storeNoiseRx.test(store)) continue;
    if (isSameStoreName(store)) continue;
    // The card gives the link, the full title and the stock note that a single line of text does not show.
    const card = webCard || cards.find(c => c.prices.includes(p) && c.text.includes(store.toLowerCase()));
    if (card && card.gone) continue;
    const key = store.toLowerCase() + '|' + p;
    if (seen.has(key)) continue;
    seen.add(key);
    const entry = { store, price: p, trusted: trustedRx.test(store), url: card ? card.url : '', same: card ? card.same : isSameTitle(ctx) };
    allHits.push(entry);
    if (!brandRx || brandRx.test(ctx) || brandRx.test(store)) brandHits.push(entry);
  }

  // Code seen most often in the visual matches section. Brand-specific pattern prevents cross-brand noise (e.g. postal/season codes).
  const votes = {};
  const skuRxByBrand = {
    nike: /(?<![A-Z0-9])(?:[A-Z]{2}\d{4}[- ]?\d{3}|\d{6}[- ]\d{3})(?![A-Z0-9])/g,
    jordan: /(?<![A-Z0-9])(?:[A-Z]{2}\d{4}[- ]?\d{3}|\d{6}[- ]\d{3})(?![A-Z0-9])/g,
    adidas: /(?<![A-Z0-9])(?:[A-Z]{2}\d{4}|[A-Z]\d{5})(?![A-Z0-9])/g,
    dickies: /(?<![A-Z0-9])DK0A[A-Z0-9]{4,8}(?![A-Z0-9])/g,
    champion: /(?<![A-Z0-9])(?:11|20|21|22)\d{4}(?:[- ]?[A-Z]{2}\d{3})?(?![A-Z0-9])/g,
    "levi's": /(?<![A-Z0-9])(?:A\d{4}[- ]?\d{4}|\d{5}[- ]\d{4})(?![A-Z0-9])/g,
  };
  const skuRx = skuRxByBrand[bw] || /(?<![A-Z0-9])(?:DK0A[A-Z0-9]{4,8}|[A-Z]{2}\d{4}[- ]?\d{3}|[A-Z]{2}\d{4}|A\d{4}[- ]?\d{4})(?![A-Z0-9])/g;
  const badSkuRx = /^(?:(?:SS|FW|AW|SP|FA|HO|SU|EU|PL|UK|US|DE|XL|XS|XX)20[123]\d|(?:PL|EU|UK|US|XL|XS|XX|NO)\d{4})$/i;
  const skuSource = sec || txt;
  const skuMatches = skuSource.toUpperCase().match(skuRx) || [];
  for (const s of skuMatches) {
    const c = s.replace(/[\s-]+/g, '');
    if (badSkuRx.test(c)) continue;
    votes[c] = (votes[c] || 0) + 1;
  }
  const orderedVotes = Object.entries(votes).sort((a,b)=>b[1]-a[1]);
  const [sku, sku_votes] = orderedVotes.length && orderedVotes[0][1] > (orderedVotes[1]?.[1] || 0) ? orderedVotes[0] : ['',0];

  const candidates = isShop ? (brandHits.length >= 2 ? brandHits : allHits) : brandHits;
  // The same merchant may have several sponsored results. One vote per seller.
  const merchants = new Map();
  for (const x of candidates) {
    const key = sellerOf(x.store.toLowerCase().replace(/\s+/g,'')).replace(/\.(?:pl|com|de|eu)$/,'').replace(/[^a-z0-9]/g,'');
    if (!key || key === 'sklep') continue;
    const old = merchants.get(key);
    if (!old || (x.same && !old.same) || (x.same === old.same && old.price > x.price)) merchants.set(key, x);
  }
  // Two shops with the very same product say more than ten lookalikes.
  const everyone = [...merchants.values()], twins = everyone.filter(x => x.same);
  const pool = twins.length >= 2 ? twins : everyone;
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

  const shown = [...clean, ...everyone.filter(x => !clean.includes(x))];
  shown.sort((a, b) => (b.same - a.same) || (b.trusted - a.trusted) || (a.price - b.price));
  const anchorP25 = tst.n >= 2 ? tst.p25 : st.p25;
  const anchorMed = tst.n >= 2 ? tst.med : st.med;
  const spread = anchorP25 > 0 ? Math.round((anchorMed / anchorP25) * 100) / 100 : 9.9;

  let confidence = 'low';
  if ((isShop && st.n >= 3 && spread <= 1.85) || (st.n >= 4 && tst.n >= 2 && spread <= 1.75)) {
    confidence = 'high';
  } else if (st.n >= 3 && (tst.n >= 1 || isShop) && spread <= 2.25) {
    confidence = 'medium';
  } else if (twins.length >= 2 && spread <= 1.6) {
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
    same_count: twins.length,
    stores: shown.slice(0, 12).map(({ store, price, trusted: tr, url, same }) => ({ store, price, trusted: tr, ...(url ? { url } : {}), ...(same ? { same } : {}) })),
    matched_urls: topUrls,
  };
}

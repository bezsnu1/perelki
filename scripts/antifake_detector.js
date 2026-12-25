/**
 * Zaawansowany wieloczynnikowy silnik wykrywania fake'ów, replik i oszustw
 * dla ogłoszeń na Vinted PL, OLX Polska oraz Allegro Lokalnie.
 *
 * Ocenia oferty w skali ryzyka 0–100 na podstawie 5 filarów:
 *   1. Słowa kluczowe replik / batchy / wymówek (1:1, UA, PK batch, LJR, GX, replika,
 *      zamiennik, bez pudełka i paragonu, prezent bez dowodu zakupu, PandaBuy, DHGate).
 *   2. Anomalie cenowe poniżej progu wiarygodności rynkowej (np. <35% mediany dla modeli hyped),
 *      z automatycznym lookupem cen w bazie Top 50 (`data/resell_benchmarks.json`) oraz
 *      wykluczeniem fałszywych alarmów dla autoryzowanych sklepów/outletów.
 *   3. Spójność kodu SKU z marką, modelem, kolorystyką i rozmiarówką (wykrywanie błędnego formatu SKU,
 *      SKU z innego modelu/kolorystyki oraz rozmiarówki młodzieżowej GS na dorosłym rozmiarze EU ≥41).
 *   4. Podejrzane opisy i sygnały sprzedawcy (płatność BLIK/przelew poza platformą, WhatsApp/Telegram,
 *      dropshipping 14–21 dni z Chin, "wszystkie rozmiary 36–46" na prywatnym koncie, konto 0 opinii).
 *   5. Braki kluczowych zdjęć weryfikacyjnych (wewnętrzna metka z SKU, naklejka na pudełku,
 *      szwy pod wkładką, dowód zakupu, wyłącznie zdjęcia katalogowe / stock photos).
 *
 * Działa w Node.js (CommonJS + tryb CLI) oraz w przeglądarce (`globalThis.PerelkiAntiFake`).
 */
'use strict';

(function (root, factory) {
  let platformFees = null;
  if (typeof require === 'function') {
    try {
      platformFees = require('./platform_fees.js');
    } catch {
      platformFees = null;
    }
  } else if (root && root.PerelkiPlatformFees) {
    platformFees = root.PerelkiPlatformFees;
  }
  const api = factory(platformFees);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiAntiFake = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (platformFees) {
  const P2P_PLATFORMS = new Set(['vinted', 'olx', 'allegro_lokalnie', 'p2p', 'facebook_marketplace', 'grailed', 'depop']);

  const AUTHORIZED_RETAIL_DOMAINS = [
    'nike.com',
    'adidas.pl',
    'adidas.com',
    'adidas.de',
    'newbalance.pl',
    'newbalance.eu',
    'asics.com',
    'salomon.com',
    'zalando.pl',
    'zalando-lounge.pl',
    'sizeer.com',
    'sklep.sizeer.com',
    'eobuwie.com.pl',
    'eobuwie.pl',
    'modivo.pl',
    'answear.com',
    'snipes.pl',
    'snipes.com',
    'footlocker.pl',
    'footlocker.eu',
    'footlocker.de',
    'jdsports.pl',
    'jdsports.co.uk',
    'sportspar.de',
    'sportspar.pl',
    'sportano.pl',
    'prm.com',
    'worldbox.pl',
    'warsawsneakerstore.com',
    'ws2.pl',
    'distance.pl',
    'skstore.eu',
    'ataf.pl',
    'streetstyle24.pl',
    'runcolors.pl',
    'clout.pl',
    'footshop.pl',
    'footshop.eu',
    'bstn.com',
    'endclothing.com',
    'sneakersnstuff.com',
    'asphaltgold.com',
    'sivasdescalzo.com',
    'solebox.com',
    'asos.com',
    'courir.com',
    'intersport.pl',
    'halfprice.eu',
    'footpatrol.com',
    'size.co.uk',
    'afew-store.com',
    '43einhalb.com',
    'overkillshop.com',
    'nakedcph.com',
    'kith.com',
    'skstore.eu',
    'ataf.pl',
    'chmielna20.pl',
    'runcolors.pl',
    'basketzone.pl',
    'footshop.eu',
    'footshop.pl',
    'queens.global',
    'sneakerbaas.com',
    'shinzo.paris',
    'slamjam.com',
    'decathlon.pl',
    'martessport.com.pl',
    '50style.pl',
  ];

  // Znane prefiksy młodzieżowe/dziecięce (GS/Youth) Nike/Jordan kończące się maksymalnie na EU 40 (US 7Y).
  const KNOWN_GS_SKU_PREFIXES = new Set([
    'CW1590', // Dunk Low GS
    'FB9109', // Dunk Low GS
    'DQ8423', // AJ1 Mid GS
    '554725', // AJ1 Mid GS
    '553560', // AJ1 Low GS
    '575441', // AJ1 High GS
    'FD1437', // AJ1 High GS
    '408452', // AJ4 GS
    'BQ6931', // AJ4 GS
    'FQ8213', // AJ4 GS
    'DH2920', // AF1 GS
    'FV5951', // AF1 GS
    '314192', // AF1 GS
    'DM0967', // AJ3 GS
    '398614', // AJ3 GS
    'DV1308', // AJ1 Low GS
  ]);

  // Słownik rodzin kolorystycznych (PL + EN) do wykrywania sprzeczności SKU vs kolor w opisie.
  const COLOR_GROUPS = {
    black: ['black', 'czarny', 'czarne', 'czarna', 'czarnym', 'onyx', 'phantom', 'triple black', 'core black', 'anthracite'],
    white: ['white', 'bialy', 'biale', 'biala', 'bialym', 'triple white', 'cloud white', 'sail', 'chalk', 'ivory'],
    red: ['red', 'czerwony', 'czerwone', 'czerwona', 'chicago', 'bred', 'crimson', 'varsity red', 'gym red', 'burgundy', 'bordowy', 'bordowe'],
    blue: ['blue', 'niebieski', 'niebieskie', 'niebieska', 'unc', 'university blue', 'navy', 'granatowy', 'granatowe', 'royal', 'cobalt', 'blekitny', 'blekitne', 'light blue'],
    green: ['green', 'zielony', 'zielone', 'zielona', 'olive', 'oliwkowy', 'pine', 'emerald', 'mint', 'mietowy', 'khaki', 'sage', 'collegiate green'],
    pink: ['pink', 'rozowy', 'rozowe', 'rozowa', 'rose', 'blush', 'bliss pink', 'magenta', 'fuksja'],
    grey: ['grey', 'gray', 'szary', 'szare', 'szara', 'silver', 'srebrny', 'srebrne', 'pewter', 'castlerock', 'fog', 'smoke', 'slate', 'graphite', 'metal', 'oyster'],
    brown: ['brown', 'brazowy', 'brazowe', 'brazowa', 'mocha', 'earth', 'strata', 'chocolate', 'czekoladowy', 'tan', 'camel', 'taupe'],
    wheat: ['wheat', 'flax', 'miodowy', 'miodowe', 'musztardowy', 'yellow', 'zolty', 'zolte', 'gold', 'zloty', 'zlote'],
    purple: ['purple', 'fioletowy', 'fioletowe', 'plum', 'violet', 'lilac', 'lawendowy'],
    orange: ['orange', 'pomaranczowy', 'pomaranczowe', 'coral', 'koralowy'],
    cream: ['cream', 'kremowy', 'kremowe', 'beige', 'bezowy', 'bezowe', 'ecru', 'vanilla', 'almond', 'sea salt', 'sand', 'piaskowy', 'photon dust'],
  };

  // Najczęściej podrabiane modele / frazy (fallback gdy modelu nie ma w Top 50).
  const HYPED_MODEL_RE = /\b(jordan\s*[134511]|aj\s*[134]|dunk\s*low|sb\s*dunk|air\s*force\s*1|af\s*1|air\s*max\s*(?:95|97|plus|\btn\b)|tech\s*fleece|samba\s*og|campus\s*00s?|gazelle\s*indoor|handball\s*spezial|yeezy|9060|2002r|1906r|nb\s*530|kayano\s*14|gel\s*nyc|xt-?6|acs\s*pro|travis\s*scott|off-?white|bape|stussy|supreme|corteiz|essentials|stone\s*island|ralph\s*lauren|moncler|arcteryx|arc'teryx)\b/i;

  // Reguły słów kluczowych replik, batchy i typowych wymówek.
  const KEYWORD_RULES = [
    // Krytyczne: jawne repliki / batche / agenci z Chin
    {
      code: 'REPLICA_EXPLICIT_TERM',
      severity: 'critical',
      points: 60,
      re: /\b(replika|repliki|replica|podrobk[ai]|podroba|fejk|fejki|fake|zamiennik|zamienniki|nieoryginaln[aey]|nie\s+oryginaln[aey]|nie\s+sa\s+oryginalne|oryginal\s+inaczej|mirror\s+quality|super\s+clone|aaa\+|top\s+tier\s+rep)\b/i,
      reason: 'Jawne określenie repliki / zamiennika / podróbki w tytule lub opisie',
    },
    {
      code: 'REPLICA_1_TO_1',
      severity: 'critical',
      points: 58,
      re: /(?:^|[\s(,;:/\-])(?:1\s*[:/]\s*1|jako[sś][cć]\s*1\s*[:/]\s*1|wersja\s*1\s*[:/]\s*1)(?:$|[\s),;:.!\-])/i,
      reason: 'Oznaczenie "1:1" — klasyczny slang dla replik',
    },
    {
      code: 'REPLICA_FACTORY_BATCH',
      severity: 'critical',
      points: 58,
      re: /\b(pk\s*batch|pk\s*4\.?0|ljr(?:\s*batch)?|gx\s*batch|og\s*batch|y3\s*batch|vt\s*batch|m\s*batch|fk\s*batch|lw\s*batch|kz\s*batch|dt\s*batch|kx\s*batch|h12\s*batch|godkiller|kickwho|g\s*batch|top\s*batch|s2\s*batch)\b/i,
      reason: 'Nazwa fabrycznego batcha replik (PK / LJR / GX / VT / M / FK / H12)',
    },
    {
      code: 'REPLICA_UA_TAG',
      severity: 'critical',
      points: 55,
      re: /\b(unauthorized\s+authentic|ua\s+batch|ua\s+quality|wersja\s+ua|jakosc\s+ua)\b|(?:^|[\s(,;/\-])ua(?:$|[\s),;:.!\-])/i,
      guard: (normText) => {
        // Unikaj fałszywego trafienia gdy "UA" oznacza wyraźnie kraj/język/markę Under Armour.
        if (/\bunder\s+armour\b/i.test(normText)) return false;
        if (/\b(ukraina|ukrainy|ukrainie|jezyk\s+ua|flaga\s+ua|z\s+ua\b|do\s+ua\b|pomoc\s+ua)\b/i.test(normText)) return false;
        return true;
      },
      reason: 'Oznaczenie "UA" (Unauthorized Authentic) — marketingowa nazwa podróbek',
    },
    {
      code: 'REPLICA_AGENT_MARKETPLACE',
      severity: 'critical',
      points: 58,
      re: /\b(pandabuy|hagobuy|cnfans|sugargoo|wegobuy|cssbuy|superbuy|allchinabuy|hoobuy|kakobuy|acbuy|joyabuy|dhgate|yupoo|weidian|taobao|1688\.com)\b/i,
      reason: 'Wzmianka o chińskim agencie / platformie replik (PandaBuy / DHGate / Yupoo / CNFans)',
    },
    // Wysokie ryzyko: klasyczne wymówki sprzedawców fejków
    {
      code: 'NO_BOX_AND_NO_RECEIPT',
      severity: 'high',
      points: 30,
      re: /\b(bez|brak)\s+(pudelka|boxa|kartonu)\s+(i|oraz)\s+(paragonu|faktury|dowodu\s+zakupu|rachunku)\b|\b(bez|brak)\s+(paragonu|faktury|dowodu\s+zakupu)\s+(i|oraz)\s+(pudelka|boxa|kartonu)\b/i,
      reason: 'Jednoczesny brak pudełka i paragonu — bardzo częsty wzorzec ukrywania replik',
    },
    {
      code: 'GIFT_NO_PROOF',
      severity: 'high',
      points: 28,
      re: /\b(prezent|dostal[ea]m\s+w\s+prezencie|nietrafiony\s+prezent)\b.{0,45}\b(bez\s+dowodu\s+zakupu|brak\s+dowodu|bez\s+paragonu|brak\s+paragonu|bez\s+faktury|nie\s+wiem\s+czy\s+oryginal|nie\s+znam\s+pochodzenia|bez\s+pudelka)\b|\b(bez\s+dowodu\s+zakupu|bez\s+paragonu)\b.{0,35}\b(prezent|dostal[ea]m)\b/i,
      reason: 'Wymówka "prezent bez dowodu zakupu / paragonu" — najczęstsza przykrywka fejków na Vinted/OLX',
    },
    {
      code: 'ORIGINALITY_DISCLAIMER',
      severity: 'high',
      points: 32,
      re: /\b(nie\s+gwarantuj[eę]\s+oryginalnosci|nie\s+wiem\s+czy\s+(sa\s+)?oryginalne|nie\s+recz[eę]\s+za\s+oryginalnosc|bez\s+gwarancji\s+oryginalnosci|nie\s+potwierdzam\s+oryginalnosci|nie\s+znam\s+oryginalnosci)\b/i,
      reason: 'Sprzedawca uchyla się od potwierdzenia oryginalności produktu',
    },
    {
      code: 'BAZAAR_OR_TOURIST_ORIGIN',
      severity: 'high',
      points: 34,
      re: /\b(kupion[ae]\s+w\s+turcji|z\s+turcji|kupion[ae]\s+w\s+egipcie|z\s+bazaru|z\s+gieldy|z\s+rynku\s+w\s+turcji|z\s+wakacji\s+w\s+turcji)\b/i,
      reason: 'Pochodzenie z bazaru / Turcji / Egiptu — ekstremalnie wysokie ryzyko podróbki',
    },
    // Średnie ryzyko: pojedyncze sygnały ostrzegawcze
    {
      code: 'UNVERIFIED_GIFT_EXCUSE',
      severity: 'medium',
      points: 12,
      re: /\b(nietrafiony\s+prezent|dostal[ea]m\s+w\s+prezencie|dostany\s+w\s+prezencie)\b/i,
      skipIfFlags: ['GIFT_NO_PROOF'],
      reason: 'Deklaracja "nietrafiony prezent" — wymaga weryfikacji metek i dowodu pochodzenia',
    },
    {
      code: 'NO_RECEIPT_MENTIONED',
      severity: 'medium',
      points: 10,
      re: /\b(bez\s+(?:paragonu|faktury|rachunku|dowodu\s+zakupu)|brak\s+(?:paragonu|faktury|rachunku|dowodu\s+zakupu)|nie\s+(?:mam|posiadam)\s+(?:paragonu|faktury|rachunku|dowodu\s+zakupu)|zgubil[ea]m\s+(?:paragon|fakture))\b/i,
      skipIfFlags: ['NO_BOX_AND_NO_RECEIPT', 'GIFT_NO_PROOF'],
      reason: 'Brak paragonu / faktury / dowodu zakupu w opisie ogłoszenia',
    },
    {
      code: 'NO_BOX_MENTIONED',
      severity: 'medium',
      points: 9,
      re: /\b(bez\s+pudelka|brak\s+pudelka|bez\s+boxa|no\s+box|pudelko\s+zastepcze|karton\s+zastepczy)\b/i,
      skipIfFlags: ['NO_BOX_AND_NO_RECEIPT'],
      reason: 'Brak oryginalnego pudełka (utrudnia weryfikację naklejki i obniża wartość resellu)',
    },
  ];

  // Reguły opisu / sygnałów oszustwa / dropshippingu.
  const SELLER_DESC_RULES = [
    {
      code: 'OFF_PLATFORM_PAYMENT',
      severity: 'critical',
      points: 30,
      re: /\b(blik\s+poza\s+(vinted|olx|allegro)|platnosc\s+poza\s+(vinted|olx|allegro)|poza\s+vinted|poza\s+olx|bez\s+ochrony\s+kupujacych|bez\s+przesylki\s+olx|tylko\s+przelew\s+na\s+konto|przedplata\s+blikiem|platnosc\s+blikiem\s+na\s+telefon|kontakt\s+(?:na\s+)?(?:whatsapp|whats\s*app|telegram)|pisz\s+na\s+(?:whatsapp|telegram|insta|ig))\b/i,
      reason: 'Próba wyprowadzenia płatności/kontaktu poza platformę (BLIK/przelew/WhatsApp/Telegram) — wysokie ryzyko scamu',
    },
    {
      code: 'DROPSHIP_OR_BULK_FAKE_FARM',
      severity: 'high',
      points: 26,
      re: /\b(wszystkie\s+rozmiary(?:\s+dostepne)?|dostepne\s+rozmiary\s+3[56]\s*[-–]\s*4[567]|rozmiary\s+od\s+3[56]\s+do\s+4[567]|kazdy\s+rozmiar\s+na\s+zamowienie|czas\s+(?:realizacji|dostawy|oczekiwania)\s+(?:1[0-9]|2[0-9])\s*[-–]?\s*(?:2[0-9]|30)?\s*dni|wysylka\s+(?:1[0-9]|2[0-9])\s*[-–]\s*(?:2[0-9]|30)\s*dni|wysylka\s+(?:bezposrednio\s+)?(?:z\s+zagranicy|z\s+chin|od\s+producenta|z\s+magazynu\s+zagranicznego))\b/i,
      reason: 'Sygnał dropshippingu fejków z Chin lub "wszystkie rozmiary 36–46" na koncie ogłoszeniowym',
    },
    {
      code: 'NO_RETURNS_DISCLAIMER',
      severity: 'low',
      points: 7,
      re: /\b(brak\s+zwrotow|nie\s+przyjmuje\s+zwrotow|bez\s+zwrotu\s+i\s+reklamacji|nie\s+przyjmuje\s+reklamacji|zwrotow\s+nie\s+przyjmuje)\b/i,
      reason: 'Kategoryczne zastrzeżenie "brak zwrotów i reklamacji"',
    },
    {
      code: 'STOCK_PHOTO_TEXT_CLUE',
      severity: 'high',
      points: 18,
      re: /\b(zdjecia?\s+pogladowe|zdjecie\s+z\s+internetu|real\s+foto\s+(?:na\s+)?priv|zdjecia\s+wysle\s+na\s+priv)\b/i,
      reason: 'Zdjęcia poglądowe / brak realnych zdjęć w ogłoszeniu ("real foto na priv")',
    },
  ];

  // Reguły pozytywnego pochodzenia (tylko gdy brak flag krytycznych).
  const POSITIVE_PROVENANCE_RE = /\b(paragon|faktura|dowod\s+zakupu|potwierdzenie\s+(?:z\s+)?(?:snkrs|nike|adidas|confirmed|sizeer|zalando|eobuwie|stockx|klekt|goat)|z\s+paragonem|mam\s+fakture|oryginalny\s+paragon|kupione\s+na\s+(?:nike|snkrs|zalando|sizeer|eobuwie|footlocker|adidas))\b/i;

  function norm(text) {
    return String(text || '')
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/ł/g, 'l')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function normSku(sku) {
    return String(sku || '').toUpperCase().replace(/[^A-Z0-9-]/g, '').trim();
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function num(v, fallback = null) {
    if (v == null || v === '') return fallback;
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  }

  function extractDomain(urlOrDomain) {
    const raw = String(urlOrDomain || '').trim().toLowerCase();
    if (!raw) return '';
    try {
      const u = raw.includes('://') ? new URL(raw) : new URL(`https://${raw}`);
      return u.hostname.replace(/^www\./, '');
    } catch {
      return raw.replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0];
    }
  }

  function detectPlatform(listing) {
    const explicit = norm(listing.platform || '').replace(/[\s-]+/g, '_');
    const domain = extractDomain(listing.url || listing.domain || '');
    if (domain) {
      if (domain.includes('vinted.')) return { platform: 'vinted', isP2P: true, isAuthorizedRetail: false, domain };
      if (domain.includes('olx.')) return { platform: 'olx', isP2P: true, isAuthorizedRetail: false, domain };
      if (domain.includes('allegrolokalnie.')) return { platform: 'allegro_lokalnie', isP2P: true, isAuthorizedRetail: false, domain };
      if (AUTHORIZED_RETAIL_DOMAINS.some((d) => domain === d || domain.endsWith(`.${d}`))) {
        return { platform: 'authorized_retail', isP2P: false, isAuthorizedRetail: true, domain };
      }
    }
    if (['authorized_retail', 'retail', 'outlet', 'official_store'].includes(explicit)) {
      return { platform: explicit, isP2P: false, isAuthorizedRetail: true, domain };
    }
    if (explicit === 'allegro_lokalnie' || explicit === 'allegrolokalnie') {
      return { platform: 'allegro_lokalnie', isP2P: true, isAuthorizedRetail: false, domain };
    }
    if (P2P_PLATFORMS.has(explicit)) {
      return { platform: explicit, isP2P: true, isAuthorizedRetail: false, domain };
    }
    // Domyślnie dla detektora ogłoszeń traktujemy nieznane źródło jako P2P.
    return { platform: explicit || 'p2p', isP2P: true, isAuthorizedRetail: false, domain };
  }

  function inferBrand(textNorm, explicitBrand) {
    const b = norm(explicitBrand || '');
    if (b) {
      if (b.includes('jordan')) return 'jordan';
      if (b.includes('nike')) return 'nike';
      if (b.includes('adidas')) return 'adidas';
      if (b.includes('new balance') || b === 'nb') return 'new balance';
      if (b.includes('asics')) return 'asics';
      if (b.includes('salomon')) return 'salomon';
      return b;
    }
    if (/\b(jordan|aj\s*[134])\b/i.test(textNorm)) return 'jordan';
    if (/\b(nike|dunk|air\s*force|af\s*1|air\s*max|vomero|p-?6000|tech\s*fleece)\b/i.test(textNorm)) return 'nike';
    if (/\b(adidas|samba|gazelle|spezial|campus|yeezy|sl\s*72)\b/i.test(textNorm)) return 'adidas';
    if (/\b(new\s*balance|nb\s*(?:9060|2002|1906|530|550|990)|m2002r|u9060)\b/i.test(textNorm)) return 'new balance';
    if (/\b(asics|kayano|gel-?nyc|gel-?1130|gt-?2160)\b/i.test(textNorm)) return 'asics';
    if (/\b(salomon|xt-?[46]|acs\s*pro)\b/i.test(textNorm)) return 'salomon';
    return '';
  }

  function extractSkuFromText(rawText) {
    const txt = String(rawText || '').toUpperCase();
    // 1. Asics: 1201A019-108
    let m = txt.match(/\b(\d{4}[A-Z]\d{3}-\d{3})\b/);
    if (m) return m[1];
    // 2. Nike / Jordan: DD1391-100, CW2288-111, 604133-050, DZ5485-612
    m = txt.match(/\b([A-Z]{2}\d{4}-\d{3}|\d{6}-\d{3})\b/);
    if (m) return m[1];
    // 3. Salomon: L41086600
    m = txt.match(/\b(L\d{8})\b/);
    if (m) return m[1];
    // 4. New Balance: U9060MAC, M2002RDA, ML2002RC, M1906RA, MR530SG, BB550WT1
    m = txt.match(/\b((?:U|M|ML|MR|BB|W|CM|GC)\d{3,4}[A-Z]{1,3}\d?)\b/);
    if (m) return m[1];
    // 5. adidas: HQ8708, B75806, IF6490, BD7632 (unikamy zwykłych słów)
    m = txt.match(/\b([A-Z]{2}\d{4}|[A-Z]\d{5})\b/);
    if (m) return m[1];
    return '';
  }

  function validateBrandSkuFormat(brandNorm, sku) {
    const s = normSku(sku);
    if (!s || !brandNorm) return { valid: true, expected: '' };
    const patterns = {
      nike: /^(?:[A-Z]{2}\d{4}|\d{6})-?\d{3}$/,
      jordan: /^(?:[A-Z]{2}\d{4}|\d{6})-?\d{3}$/,
      adidas: /^(?:[A-Z]{2}\d{4}|[A-Z]\d{5})$/,
      'new balance': /^(?:U|M|ML|MR|BB|W|CM|GC|MS|MT|WL|WS|WR|NM)\d{3,4}[A-Z0-9]{1,4}$/,
      asics: /^\d{4}[A-Z]\d{3}-?\d{3}$/,
      salomon: /^L\d{8}$/,
    };
    const rx = patterns[brandNorm];
    if (!rx) return { valid: true, expected: '' };
    return {
      valid: rx.test(s),
      expected: brandNorm,
    };
  }

  function parseNumericEuSize(sizeVal) {
    if (sizeVal == null || sizeVal === '') return null;
    const str = String(sizeVal).replace(',', '.');
    const m = str.match(/\b(3[4-9](?:\.5)?|4[0-9](?:\.5)?|5[0-2](?:\.5)?)\b/);
    return m ? Number(m[1]) : null;
  }

  function inferSizeTier(sizeEu, gender = 'u', explicitTier = '') {
    const t = String(explicitTier || '').toUpperCase();
    if (['HOT', 'MID', 'BRICK'].includes(t)) return t;
    if (sizeEu == null) return 'HOT';
    const g = String(gender || 'u').toLowerCase();
    if (g === 'w') {
      if (sizeEu >= 37.5 && sizeEu <= 40.5) return 'HOT';
      if (sizeEu >= 36.5 && sizeEu <= 42) return 'MID';
      return 'BRICK';
    }
    if (g === 'm') {
      if (sizeEu >= 42 && sizeEu <= 45) return 'HOT';
      if ((sizeEu >= 40 && sizeEu < 42) || (sizeEu > 45 && sizeEu <= 46)) return 'MID';
      return 'BRICK';
    }
    // Unisex
    if ((sizeEu >= 37.5 && sizeEu <= 40) || (sizeEu >= 42 && sizeEu <= 45)) return 'HOT';
    if ((sizeEu >= 36.5 && sizeEu < 37.5) || (sizeEu > 40 && sizeEu < 42) || (sizeEu > 45 && sizeEu <= 46)) return 'MID';
    return 'BRICK';
  }

  function extractColorGroups(textNorm) {
    const found = new Set();
    const padded = ` ${textNorm} `;
    for (const [group, words] of Object.entries(COLOR_GROUPS)) {
      for (const w of words) {
        if (padded.includes(` ${w} `)) {
          found.add(group);
          break;
        }
      }
    }
    return found;
  }

  function isDifferentModelFromBenchmark(titleNorm, brandNorm, benchEntry) {
    if (!titleNorm || !benchEntry) return { mismatch: false, reason: '' };
    const bBrand = norm(benchEntry.brand);
    // 1. Jawnie sprzeczna marka w tytule (poza Nike <-> Jordan, które często występują razem).
    const knownBrands = ['nike', 'jordan', 'adidas', 'new balance', 'asics', 'salomon'];
    const titleBrandHits = knownBrands.filter((kb) => {
      if (kb === 'new balance') return /\b(new\s*balance|nb\s*\d{3,4})\b/.test(titleNorm);
      return new RegExp(`\\b${kb}\\b`).test(titleNorm);
    });
    for (const tb of titleBrandHits) {
      const nikeJordanPair = (tb === 'nike' && bBrand === 'jordan') || (tb === 'jordan' && bBrand === 'nike');
      if (tb !== bBrand && !nikeJordanPair) {
        return {
          mismatch: true,
          reason: `Kod SKU ${benchEntry.sku} należy do ${benchEntry.brand} ${benchEntry.model}, a tytuł wskazuje markę "${tb}"`,
        };
      }
    }

    // 2. Sprawdź charakterystyczne rodziny modeli (jeśli tytuł wyraźnie nazywa INNY model niż SKU).
    const FAMILY_SIGNATURES = [
      { id: 'dunk_low', re: /\bdunk\s*low\b/ },
      { id: 'sb_dunk', re: /\bsb\s*dunk\b/ },
      { id: 'air_force_1', re: /\b(air\s*force\s*1|af\s*1)\b/ },
      { id: 'air_max_90', re: /\b(air\s*max\s*90|am\s*90)\b/ },
      { id: 'air_max_95', re: /\b(air\s*max\s*95|am\s*95)\b/ },
      { id: 'air_max_plus', re: /\b(air\s*max\s*plus|nike\s*tn)\b/ },
      { id: 'p6000', re: /\bp-?\s*6000\b/ },
      { id: 'vomero_5', re: /\bvomero\s*5\b/ },
      { id: 'tech_fleece', re: /\btech\s*fleece\b/ },
      { id: 'aj1_high', re: /\b(jordan\s*1|aj\s*1)\b.*\bhigh\b|\bhigh\b.*\b(jordan\s*1|aj\s*1)\b/ },
      { id: 'aj1_mid', re: /\b(jordan\s*1|aj\s*1)\b.*\bmid\b|\bmid\b.*\b(jordan\s*1|aj\s*1)\b/ },
      { id: 'aj1_low', re: /\b(jordan\s*1|aj\s*1)\b.*\blow\b|\blow\b.*\b(jordan\s*1|aj\s*1)\b/ },
      { id: 'aj3', re: /\b(jordan\s*3|aj\s*3)\b/ },
      { id: 'aj4', re: /\b(jordan\s*4|aj\s*4)\b/ },
      { id: 'samba', re: /\bsamba\b/ },
      { id: 'gazelle', re: /\bgazelle\b/ },
      { id: 'spezial', re: /\bspezial\b/ },
      { id: 'campus', re: /\bcampus\b/ },
      { id: 'sl72', re: /\bsl\s*72\b/ },
      { id: 'yeezy_slide', re: /\byeezy\s*slide\b/ },
      { id: 'nb_9060', re: /\b9060\b/ },
      { id: 'nb_2002r', re: /\b2002r?\b/ },
      { id: 'nb_1906r', re: /\b1906r?\b/ },
      { id: 'nb_530', re: /\b530\b/ },
      { id: 'nb_550', re: /\b550\b/ },
      { id: 'kayano_14', re: /\bkayano\s*14\b/ },
      { id: 'gel_nyc', re: /\bgel-?\s*nyc\b/ },
      { id: 'gel_1130', re: /\b1130\b/ },
      { id: 'gt_2160', re: /\b2160\b/ },
      { id: 'xt6', re: /\bxt-?\s*6\b/ },
      { id: 'xt4', re: /\bxt-?\s*4\b/ },
      { id: 'acs_pro', re: /\bacs\s*pro\b/ },
    ];

    const benchModelNorm = norm(`${benchEntry.brand} ${benchEntry.model}`);
    const benchFams = new Set(FAMILY_SIGNATURES.filter((f) => f.re.test(benchModelNorm)).map((f) => f.id));
    const titleFams = new Set(FAMILY_SIGNATURES.filter((f) => f.re.test(titleNorm)).map((f) => f.id));

    if (benchFams.size > 0 && titleFams.size > 0) {
      // Uwaga: `sb_dunk` zawiera też `dunk_low`, więc sprawdzamy wzajemne wykluczanie precyzyjnie.
      const sbBench = benchFams.has('sb_dunk');
      const sbTitle = titleFams.has('sb_dunk');
      const overlap = [...titleFams].some((f) => benchFams.has(f));
      if (!overlap || (sbBench !== sbTitle && (titleFams.has('dunk_low') || sbTitle) && (benchFams.has('dunk_low') || sbBench))) {
        return {
          mismatch: true,
          reason: `Kod SKU ${benchEntry.sku} odpowiada modelowi ${benchEntry.brand} ${benchEntry.model}, który nie zgadza się z tytułem ogłoszenia`,
        };
      }
    }
    return { mismatch: false, reason: '' };
  }

  function hasColorwayContradiction(titleNorm, benchEntry) {
    if (!titleNorm || !benchEntry || !benchEntry.colorway) return { mismatch: false, reason: '' };
    const cwNorm = norm(benchEntry.colorway);

    // Przypadek 0: Konflikt ikonicznych nazw kolorystyk (np. Black Cat vs Military Black, Panda vs Grey Fog).
    const ICONIC_COLORWAYS = [
      'panda',
      'grey fog',
      'rose whisper',
      'military black',
      'black cat',
      'bred',
      'white thunder',
      'yellow thunder',
      'chicago',
      'lost found',
      'unc',
      'university blue',
      'black toe',
      'mocha',
      'white cement',
      'onyx',
      'sea salt',
      'rain cloud',
      'triple white',
      'triple black',
      'wheat',
      'flax',
    ];
    const titleNicknames = ICONIC_COLORWAYS.filter((n) => new RegExp(`\\b${n.replace(/\s+/g, '\\s+')}\\b`).test(titleNorm));
    const benchNicknames = ICONIC_COLORWAYS.filter((n) => new RegExp(`\\b${n.replace(/\s+/g, '\\s+')}\\b`).test(cwNorm));
    if (titleNicknames.length > 0 && benchNicknames.length > 0) {
      const hasSharedNickname = titleNicknames.some((n) => benchNicknames.includes(n));
      if (!hasSharedNickname) {
        return {
          mismatch: true,
          reason: `Nazwa kolorystyki w tytule ("${titleNicknames[0]}") jest sprzeczna ze wzorcową kolorystyką SKU ${benchEntry.sku} ("${benchEntry.colorway}")`,
        };
      }
    }

    const benchColors = extractColorGroups(cwNorm);
    const titleColors = extractColorGroups(titleNorm);
    if (!benchColors.size || !titleColors.size) return { mismatch: false, reason: '' };

    // Przypadek 1: Triple White vs Triple Black (i odwrotnie).
    if (cwNorm.includes('triple white') && (titleNorm.includes('triple black') || (titleColors.has('black') && !titleColors.has('white')))) {
      return {
        mismatch: true,
        reason: `SKU ${benchEntry.sku} to kolorystyka "${benchEntry.colorway}", natomiast ogłoszenie opisuje kolor czarny`,
      };
    }
    if (cwNorm.includes('triple black') && (titleNorm.includes('triple white') || (titleColors.has('white') && !titleColors.has('black')))) {
      return {
        mismatch: true,
        reason: `SKU ${benchEntry.sku} to kolorystyka "${benchEntry.colorway}", natomiast ogłoszenie opisuje kolor biały`,
      };
    }

    // Przypadek 2: Całkowity brak pokrycia rodzin kolorystycznych (np. Grey Fog vs White/Black Panda).
    const anyColorOverlap = [...titleColors].some((c) => benchColors.has(c));
    if (!anyColorOverlap) {
      return {
        mismatch: true,
        reason: `Kolor w tytule (${[...titleColors].join('/')}) nie pasuje do kolorystyki SKU ${benchEntry.sku} (${benchEntry.colorway})`,
      };
    }

    // Przypadek 3: Wyraźne kolory chromatyczne w tytule sprzeczne z kolorystyką SKU.
    const CHROMATIC = new Set(['red', 'blue', 'green', 'pink', 'purple', 'orange', 'wheat', 'brown']);
    const titleChromatic = [...titleColors].filter((c) => CHROMATIC.has(c));
    const benchChromatic = [...benchColors].filter((c) => CHROMATIC.has(c));
    const unexpectedChromatic = titleChromatic.filter((c) => !benchColors.has(c));

    if (unexpectedChromatic.length > 0 && (benchChromatic.length === 0 || !titleChromatic.some((c) => benchColors.has(c)))) {
      return {
        mismatch: true,
        reason: `Kolor w tytule (${unexpectedChromatic.join('/')}) jest sprzeczny z kolorystyką SKU ${benchEntry.sku} (${benchEntry.colorway})`,
      };
    }
    return { mismatch: false, reason: '' };
  }

  let _cachedBenchmarks = null;
  function getBenchmarks(opts) {
    if (opts && opts.benchmarks) return opts.benchmarks;
    if (_cachedBenchmarks) return _cachedBenchmarks;
    if (platformFees && typeof platformFees.loadBenchmarks === 'function') {
      _cachedBenchmarks = platformFees.loadBenchmarks();
    }
    return _cachedBenchmarks;
  }

  /**
   * Główna funkcja analizująca pojedynczą ofertę pod kątem ryzyka podróbki / repliki / oszustwa.
   *
   * @param {object} listing - Dane ogłoszenia (title, description, price_pln, sku, size, platform, seller, photos, ...)
   * @param {object} [opts]  - Opcjonalne ustawienia (benchmarks, blockThreshold)
   * @returns {object} Szczegółowy raport ryzyka 0–100 wraz z werdyktem, flagami i checklistą weryfikacyjną.
   */
  function analyzeListing(listing = {}, opts = {}) {
    const title = String(listing.title || '').trim();
    const description = String(listing.description || '').trim();
    const combinedRaw = `${title} ${description}`.trim();
    const titleNorm = norm(title);
    const descNorm = norm(description);
    const combinedNorm = norm(combinedRaw);

    const plat = detectPlatform(listing);
    const pricePln = num(listing.price_pln ?? listing.price ?? listing.buy_price_pln, 0);
    const explicitSku = normSku(listing.sku || listing.style_code || '');
    const extractedSku = explicitSku || extractSkuFromText(combinedRaw);
    const brandNorm = inferBrand(combinedNorm, listing.brand || '');
    const condition = String(listing.condition || 'DS').toUpperCase();
    const sizeEu = parseNumericEuSize(listing.size_eu ?? listing.size);

    const benchmarks = getBenchmarks(opts);
    let skuBench = null;
    let titleBench = null;
    if (benchmarks && platformFees && typeof platformFees.findBenchmark === 'function') {
      if (extractedSku) {
        skuBench = platformFees.findBenchmark(benchmarks, { sku: extractedSku });
      }
      if (title) {
        titleBench = platformFees.findBenchmark(benchmarks, { title, brand: brandNorm });
      }
    }
    const primaryBench = skuBench || titleBench || null;
    const benchEntry = primaryBench ? primaryBench.entry : null;
    const effectiveBrand = brandNorm || (benchEntry ? norm(benchEntry.brand) : '');
    const sizeTier = inferSizeTier(sizeEu, benchEntry ? benchEntry.gender : 'u', listing.size_tier);

    const isHyped = Boolean(
      (benchEntry && (benchEntry.fake_risk_level === 'extreme' || benchEntry.fake_risk_level === 'high')) ||
      HYPED_MODEL_RE.test(combinedNorm)
    );
    const isExtremeFakeRisk = Boolean(benchEntry && benchEntry.fake_risk_level === 'extreme');

    const flags = [];
    const recommendedChecks = new Set();
    const addFlag = (factor, code, severity, points, reason) => {
      flags.push({ factor, code, severity, points, reason });
    };

    // ------------------------------------------------------------------
    // FILAR 1: Słowa kluczowe replik, batchy i typowych wymówek
    // ------------------------------------------------------------------
    let keywordPoints = 0;
    let hasCriticalReplicaKeyword = false;
    const firedCodes = new Set();

    for (const rule of KEYWORD_RULES) {
      if (rule.skipIfFlags && rule.skipIfFlags.some((c) => firedCodes.has(c))) continue;
      if (rule.re.test(combinedNorm)) {
        if (typeof rule.guard === 'function' && !rule.guard(combinedNorm)) continue;
        // W autoryzowanych sklepach pomijamy łagodne wzmianki o braku pudełka (np. outlet bez wieczka).
        if (plat.isAuthorizedRetail && rule.severity === 'medium') continue;
        keywordPoints += rule.points;
        firedCodes.add(rule.code);
        addFlag('keywords', rule.code, rule.severity, rule.points, rule.reason);
        if (rule.severity === 'critical') hasCriticalReplicaKeyword = true;
      }
    }
    keywordPoints = Math.min(75, keywordPoints);

    // ------------------------------------------------------------------
    // FILAR 2: Anomalie cenowe poniżej progu wiarygodności rynkowej
    // ------------------------------------------------------------------
    let pricePoints = 0;
    let refMarketPln = num(listing.market_median_pln ?? listing.market_price_pln, null);
    let marketSource = refMarketPln != null && refMarketPln > 0 ? 'explicit' : 'none';
    if ((refMarketPln == null || refMarketPln <= 0) && benchEntry && benchEntry.sizes && benchEntry.sizes[sizeTier]) {
      refMarketPln = benchEntry.sizes[sizeTier].market_resale_pln;
      marketSource = `benchmark:${benchEntry.id}:${sizeTier}`;
    }

    // Uwzględnij stan (np. USED / NO_BOX), żeby uczciwa używana para nie udawała anomalii cenowej DS.
    let condAdjustedMarketPln = refMarketPln;
    if (condAdjustedMarketPln && condAdjustedMarketPln > 0) {
      const mult = platformFees ? platformFees.conditionMultiplier(condition, benchEntry ? benchEntry.category : 'footwear') : 1.0;
      condAdjustedMarketPln = Math.round(condAdjustedMarketPln * mult * 100) / 100;
    }

    const priceRatio = condAdjustedMarketPln && condAdjustedMarketPln > 0 && pricePln > 0
      ? Math.round((pricePln / condAdjustedMarketPln) * 1000) / 1000
      : null;

    if (priceRatio != null && plat.isP2P) {
      const pct = Math.round(priceRatio * 100);
      if (isHyped) {
        if (priceRatio < 0.25) {
          pricePoints = 42;
          addFlag('price_anomaly', 'PRICE_EXTREME_ANOMALY', 'critical', 42, `Cena ${pricePln} zł to zaledwie ${pct}% mediany rynkowej (${condAdjustedMarketPln} zł) dla silnie podrabianego modelu`);
        } else if (priceRatio < 0.35) {
          pricePoints = isExtremeFakeRisk ? 36 : 32;
          addFlag('price_anomaly', 'PRICE_BELOW_35PCT_HYPED', 'high', pricePoints, `Cena ${pricePln} zł to tylko ${pct}% mediany rynkowej (${condAdjustedMarketPln} zł) — poniżej bezpiecznego progu 35%`);
        } else if (priceRatio < 0.48) {
          pricePoints = 18;
          addFlag('price_anomaly', 'PRICE_SUSPICIOUSLY_LOW', 'medium', 18, `Podejrzanie niska cena (${pct}% mediany ${condAdjustedMarketPln} zł) na ogłoszeniu prywatnym — wymaga ścisłego LC`);
        }
      } else {
        if (priceRatio < 0.22) {
          pricePoints = 30;
          addFlag('price_anomaly', 'PRICE_EXTREME_ANOMALY', 'high', 30, `Cena ${pricePln} zł stanowi tylko ${pct}% wartości rynkowej (${condAdjustedMarketPln} zł)`);
        } else if (priceRatio < 0.32) {
          pricePoints = 16;
          addFlag('price_anomaly', 'PRICE_SUSPICIOUSLY_LOW', 'medium', 16, `Cena znacząco poniżej rynku (${pct}% mediany ${condAdjustedMarketPln} zł)`);
        }
      }
      if (pricePoints >= 16) {
        recommendedChecks.add('Zweryfikuj przyczynę rażąco niskiej ceny oraz poproś o karteczkę z nickiem i dzisiejszą datą obok butów');
      }
    }

    // ------------------------------------------------------------------
    // FILAR 3: Spójność kodu SKU z marką, modelem, kolorystyką i rozmiarem
    // ------------------------------------------------------------------
    let skuPoints = 0;
    let skuConsistent = false;
    let hasCriticalSkuError = false;

    if (extractedSku) {
      // 3a. Poprawność formatu SKU względem marki
      const fmtCheck = validateBrandSkuFormat(effectiveBrand, extractedSku);
      if (!fmtCheck.valid) {
        skuPoints += 22;
        addFlag('sku_consistency', 'SKU_FORMAT_INVALID', 'high', 22, `Kod SKU "${extractedSku}" nie pasuje do formatu marki ${effectiveBrand.toUpperCase()}`);
        recommendedChecks.add('Poproś o wyraźne zdjęcie metki wewnętrznej i zweryfikuj kod SKU w Google/StockX');
      }

      // 3b. Wykrywanie młodzieżowego SKU (GS) na dorosłym rozmiarze EU ≥ 41
      const skuPrefix = extractedSku.split('-')[0].replace(/[^A-Z0-9]/g, '');
      if (KNOWN_GS_SKU_PREFIXES.has(skuPrefix) && sizeEu != null && sizeEu >= 41) {
        skuPoints += 34;
        hasCriticalSkuError = true;
        addFlag('sku_consistency', 'GS_SKU_ADULT_SIZE_MISMATCH', 'critical', 34, `Kod SKU "${extractedSku}" to rozmiarówka młodzieżowa GS (max EU 40), a ogłoszenie deklaruje rozmiar EU ${sizeEu}`);
        recommendedChecks.add('Odrzuć lub sprawdź metkę — oryginalne wydania GS nie występują w rozmiarach EU ≥ 41 (klasyczny błąd fabryk replik)');
      }

      // 3c. Krzyżowa weryfikacja SKU vs tytuł modelu i kolorystyka w bazie Top 50
      if (skuBench && skuBench.entry) {
        const modelCheck = isDifferentModelFromBenchmark(titleNorm, effectiveBrand, skuBench.entry);
        if (modelCheck.mismatch) {
          skuPoints += 36;
          hasCriticalSkuError = true;
          addFlag('sku_consistency', 'SKU_MODEL_MISMATCH', 'critical', 36, modelCheck.reason);
          recommendedChecks.add(`Kod SKU ${extractedSku} wskazuje inny model (${skuBench.entry.brand} ${skuBench.entry.model}) — zażądaj zdjęcia metki obu butów i pudełka`);
        } else {
          const cwCheck = hasColorwayContradiction(titleNorm, skuBench.entry);
          if (cwCheck.mismatch) {
            skuPoints += 24;
            addFlag('sku_consistency', 'SKU_COLORWAY_MISMATCH', 'high', 24, cwCheck.reason);
            recommendedChecks.add(`Zweryfikuj kolorystykę: SKU ${extractedSku} oznacza "${skuBench.entry.colorway}"`);
          } else if (fmtCheck.valid && !hasCriticalSkuError) {
            skuConsistent = true;
          }
        }
      } else if (titleBench && titleBench.entry && titleBench.colorway_hits >= 1 && fmtCheck.valid) {
        // Tytuł pasuje do konkretnego modelu+kolorystyki z bazy Top 50, ale podany SKU jest INNY niż SKU i alt_skus z bazy
        // (dla marek o jednoznacznych SKU per kolorystyka — np. Nike Dunk Panda zawsze DD1391-100 / DD1503-101 / CW1590-100).
        const knownSkus = [titleBench.entry.sku, ...(titleBench.entry.alt_skus || [])].map((s) => normSku(s).replace(/-/g, ''));
        const givenNorm = extractedSku.replace(/-/g, '');
        if (!knownSkus.includes(givenNorm) && !KNOWN_GS_SKU_PREFIXES.has(skuPrefix)) {
          skuPoints += 16;
          addFlag(
            'sku_consistency',
            'SKU_UNEXPECTED_FOR_COLORWAY',
            'medium',
            16,
            `Kod SKU "${extractedSku}" różni się od wzorcowego kodu ${titleBench.entry.sku} dla ${titleBench.entry.brand} ${titleBench.entry.model} (${titleBench.entry.colorway})`
          );
          recommendedChecks.add(`Sprawdź w Google kod "${extractedSku}" — wzorcowy SKU dla tej kolorystyki to ${titleBench.entry.sku}`);
        }
      }
    } else if (plat.isP2P && isHyped && (pricePln >= 250 || (refMarketPln || 0) >= 400)) {
      skuPoints += 10;
      addFlag('sku_consistency', 'SKU_MISSING_HYPED', 'medium', 10, 'Brak kodu SKU w ogłoszeniu dla silnie podrabianego modelu');
      recommendedChecks.add('Poproś sprzedawcę o podanie kodu SKU z metki wewnętrznej i naklejki pudełka');
    }
    skuPoints = Math.min(45, skuPoints);

    // ------------------------------------------------------------------
    // FILAR 4: Podejrzane opisy i sygnały sprzedawcy
    // ------------------------------------------------------------------
    let sellerDescPoints = 0;
    let hasCriticalScamSignal = false;
    const seller = listing.seller && typeof listing.seller === 'object' ? listing.seller : {};
    const sellerReviews = num(seller.reviews_count ?? seller.reviews ?? listing.seller_reviews, null);
    const sellerRating = num(seller.rating ?? listing.seller_rating, null);
    const sellerAgeDays = num(seller.account_age_days ?? listing.seller_account_age_days, null);
    const sellerIsPro = Boolean(seller.is_pro || seller.is_company || listing.seller_is_pro);
    const sellerMultiSize = Boolean(seller.multi_size_stock || listing.multi_size_stock);

    if (plat.isP2P) {
      for (const rule of SELLER_DESC_RULES) {
        if (rule.re.test(combinedNorm)) {
          // Zastrzeżenie "brak zwrotów" samo w sobie ma sens u osób prywatnych, ale jako lekki sygnał zostaje.
          sellerDescPoints += rule.points;
          addFlag('description_seller', rule.code, rule.severity, rule.points, rule.reason);
          if (rule.severity === 'critical') hasCriticalScamSignal = true;
        }
      }

      if (sellerMultiSize && !sellerIsPro) {
        sellerDescPoints += 22;
        addFlag('description_seller', 'PRIVATE_ACCOUNT_MULTI_SIZE_STOCK', 'high', 22, 'Konto prywatne oferuje pełną rozmiarówkę hyped modelu — typowy wzorzec hurtowego sprzedawcy replik');
      }

      if (sellerReviews === 0 && (isHyped || pricePln >= 250)) {
        sellerDescPoints += 12;
        addFlag('description_seller', 'ZERO_REVIEW_SELLER', 'medium', 12, 'Nowe konto sprzedawcy (0 opinii) wystawiające popularny / drogi model');
        recommendedChecks.add('Kupuj wyłącznie przez bezpieczną płatność z ochroną kupujących (Vinted / Przesyłka OLX / Allegro Protect)');
      }

      if (sellerAgeDays != null && sellerAgeDays < 14 && (isHyped || pricePln >= 200)) {
        sellerDescPoints += 8;
        addFlag('description_seller', 'FRESH_SELLER_ACCOUNT', 'medium', 8, `Bardzo świeże konto sprzedawcy (${sellerAgeDays} dni)`);
      }

      if (sellerRating != null && sellerRating > 0 && sellerRating < 4.0 && (sellerReviews == null || sellerReviews >= 3)) {
        sellerDescPoints += 12;
        addFlag('description_seller', 'LOW_SELLER_RATING', 'medium', 12, `Niska średnia ocen sprzedawcy (${sellerRating}/5)`);
      }

      if (description.length < 15 && !extractedSku && (isHyped || pricePln >= 300)) {
        sellerDescPoints += 6;
        addFlag('description_seller', 'MINIMAL_DESCRIPTION', 'low', 6, 'Bardzo ubogi opis ogłoszenia bez kodu SKU i informacji o pochodzeniu');
      }
    }
    sellerDescPoints = Math.min(35, sellerDescPoints);

    // ------------------------------------------------------------------
    // FILAR 5: Braki kluczowych zdjęć weryfikacyjnych
    // ------------------------------------------------------------------
    let photoPoints = 0;
    const photos = listing.photos && typeof listing.photos === 'object' ? listing.photos : {};
    const photoCount = num(photos.count ?? listing.photo_count, null);
    const hasSizeTag = photos.has_size_tag ?? listing.has_size_tag ?? null;
    const hasBoxLabel = photos.has_box_label ?? listing.has_box_label ?? null;
    const hasInsoleStitching = photos.has_insole_stitching ?? listing.has_insole_stitching ?? null;
    const hasReceipt = photos.has_receipt ?? listing.has_receipt ?? null;
    const stockPhotosOnly = Boolean(photos.stock_photos_only ?? listing.stock_photos_only);

    if (plat.isP2P) {
      if (stockPhotosOnly) {
        photoPoints += 22;
        addFlag('photo_verification', 'STOCK_PHOTOS_ONLY', 'high', 22, 'Ogłoszenie zawiera wyłącznie zdjęcia katalogowe (brak realnych zdjęć produktu)');
        recommendedChecks.add('Zażądaj realnych zdjęć pary w naturalnym świetle (nigdy nie kupuj na podstawie stockowych zdjęć)');
      }

      if (photoCount != null && photoCount <= 2) {
        photoPoints += 12;
        addFlag('photo_verification', 'TOO_FEW_PHOTOS', 'medium', 12, `Zbyt mało zdjęć w ogłoszeniu (${photoCount}) — uniemożliwia podstawowy Legit Check`);
        recommendedChecks.add('Poproś o minimum 6–8 zdjęć detali (boki, pięta, toebox, język, metka, wkładka, pudełko)');
      }

      if (hasSizeTag === false) {
        const pts = isHyped ? 14 : 8;
        photoPoints += pts;
        addFlag('photo_verification', 'MISSING_SIZE_TAG_PHOTO', isHyped ? 'high' : 'medium', pts, 'Brak zdjęcia wewnętrznej metki rozmiarowej (SKU, font, kod kreskowy, daty produkcji)');
        recommendedChecks.add('Poproś o wyraźne makro zdjęcie wewnętrznej metki rozmiarowej (size tag)');
      }

      if (hasBoxLabel === false && (condition === 'DS' || condition === 'NEW_NO_TAG')) {
        const pts = isHyped ? 10 : 6;
        photoPoints += pts;
        addFlag('photo_verification', 'MISSING_BOX_LABEL_PHOTO', 'medium', pts, 'Brak zdjęcia naklejki z boku pudełka (box label)');
        recommendedChecks.add('Poproś o zdjęcie naklejki na pudełku i porównaj kod SKU oraz czcionkę z metką w bucie');
      }

      if (hasInsoleStitching === false && isExtremeFakeRisk) {
        photoPoints += 6;
        addFlag('photo_verification', 'MISSING_INSOLE_STITCHING_PHOTO', 'low', 6, 'Brak zdjęcia przeszyć pod wkładką (kluczowe dla modeli o ekstremalnym ryzyku replik)');
        recommendedChecks.add('Dla modeli klasy Jordan 4 / Dunk / Yeezy / XT-6 poproś o zdjęcie szwów pod wkładką (insole stitching)');
      }

      if (hasReceipt === false && isHyped && condition === 'DS' && (pricePln >= 320 || (refMarketPln || 0) >= 500)) {
        photoPoints += 6;
        addFlag('photo_verification', 'NO_RECEIPT_PROOF', 'low', 6, 'Brak zdjęcia paragonu / faktury / potwierdzenia zakupu w aplikacji');
        recommendedChecks.add('Poproś o dowód zakupu (paragon, faktura PDF lub screen zamówienia z e-maila/aplikacji sklepu)');
      }
    }
    photoPoints = Math.min(30, photoPoints);

    // ------------------------------------------------------------------
    // KOREKTA ZAUFANIA (tylko gdy brak flag krytycznych!)
    // ------------------------------------------------------------------
    const hasCriticalFlag = hasCriticalReplicaKeyword || hasCriticalSkuError || hasCriticalScamSignal || flags.some((f) => f.severity === 'critical');
    let trustCredit = 0;
    const positiveSignals = [];

    if (!hasCriticalFlag) {
      if (plat.isAuthorizedRetail) {
        trustCredit += 25;
        positiveSignals.push(`Autoryzowany sklep / outlet (${plat.domain || plat.platform})`);
      } else {
        if (skuConsistent) {
          trustCredit += 6;
          positiveSignals.push(`Kod SKU ${extractedSku} zgodny z modelem i kolorystyką w bazie Top 50`);
        }
        if (hasSizeTag === true && hasBoxLabel === true) {
          trustCredit += 6;
          positiveSignals.push('Załączone zdjęcia metki wewnętrznej i naklejki pudełka');
        }
        if (hasReceipt === true || (POSITIVE_PROVENANCE_RE.test(combinedNorm) && !firedCodes.has('NO_RECEIPT_MENTIONED') && !firedCodes.has('NO_BOX_AND_NO_RECEIPT') && !firedCodes.has('GIFT_NO_PROOF'))) {
          trustCredit += 6;
          positiveSignals.push('Potwierdzony dowód zakupu / paragon / faktura');
        }
        if (sellerReviews != null && sellerReviews >= 20 && (sellerRating == null || sellerRating >= 4.7)) {
          trustCredit += 5;
          positiveSignals.push(`Sprawdzony sprzedawca (${sellerReviews} opinii${sellerRating != null ? `, ${sellerRating}/5` : ''})`);
        }
      }
    }
    trustCredit = Math.min(25, trustCredit);

    // ------------------------------------------------------------------
    // ŁĄCZNY SCORE 0–100 I WERDYKT
    // ------------------------------------------------------------------
    let rawScore = keywordPoints + pricePoints + skuPoints + sellerDescPoints + photoPoints - trustCredit;
    if (hasCriticalReplicaKeyword) {
      rawScore = Math.max(rawScore, 78);
    }
    if (hasCriticalSkuError && plat.isP2P) {
      rawScore = Math.max(rawScore, 55);
    }
    if (hasCriticalScamSignal) {
      rawScore = Math.max(rawScore, 60);
    }

    const riskScore = Math.round(clamp(rawScore, 0, 100));
    const blockThreshold = num(opts.blockThreshold, 50);

    let verdict = 'SAFE';
    let verdictLabelPl = 'NISKIE RYZYKO (BEZPIECZNA)';
    if (riskScore >= 75) {
      verdict = 'LIKELY_FAKE';
      verdictLabelPl = 'PRAWDOPODOBNA PODRÓBKA / SCAM — ODRZUĆ';
    } else if (riskScore >= 50) {
      verdict = 'HIGH_RISK';
      verdictLabelPl = 'WYSOKIE RYZYKO REPLIKI — BLOKUJ / TWARDY LC';
    } else if (riskScore >= 25) {
      verdict = 'CAUTION';
      verdictLabelPl = 'OSTROŻNOŚĆ — WYMAGA DODATKOWEGO LC';
    }

    const isBlocked = riskScore >= blockThreshold;

    const topReasons = flags
      .slice()
      .sort((a, b) => b.points - a.points)
      .slice(0, 3)
      .map((f) => f.reason);

    const summaryPl = topReasons.length
      ? `Anti-Fake ${riskScore}/100 [${verdict}]: ${topReasons.join('; ')}.`
      : `Anti-Fake ${riskScore}/100 [${verdict}]: brak istotnych sygnałów podróbki${positiveSignals.length ? ` (${positiveSignals[0]})` : ''}.`;

    return {
      risk_score: riskScore,
      verdict,
      verdict_label_pl: verdictLabelPl,
      is_blocked: isBlocked,
      platform: plat.platform,
      is_p2p: plat.isP2P,
      is_authorized_retail: plat.isAuthorizedRetail,
      extracted_sku: extractedSku || null,
      size_eu: sizeEu,
      size_tier: sizeTier,
      is_hyped_model: isHyped,
      benchmark_match: benchEntry ? {
        id: benchEntry.id,
        brand: benchEntry.brand,
        model: benchEntry.model,
        colorway: benchEntry.colorway,
        sku: benchEntry.sku,
        fake_risk_level: benchEntry.fake_risk_level,
        match_type: primaryBench.match_type,
      } : null,
      price_analysis: {
        price_pln: pricePln,
        market_median_pln: condAdjustedMarketPln,
        raw_market_median_pln: refMarketPln,
        market_source: marketSource,
        price_to_market_ratio: priceRatio,
      },
      factors: {
        keywords: keywordPoints,
        price_anomaly: pricePoints,
        sku_consistency: skuPoints,
        description_seller: sellerDescPoints,
        photo_verification: photoPoints,
        trust_credit: trustCredit > 0 ? -trustCredit : 0,
      },
      flags,
      positive_signals: positiveSignals,
      recommended_checks: [...recommendedChecks],
      summary_pl: summaryPl,
    };
  }

  /**
   * Analizuje wsadowo tablicę ogłoszeń i rozdziela na bezpieczne / do weryfikacji / zablokowane.
   */
  function batchAnalyze(listings = [], opts = {}) {
    const results = listings.map((item) => ({
      listing: item,
      analysis: analyzeListing(item, opts),
    }));
    const safe = results.filter((r) => r.analysis.verdict === 'SAFE');
    const caution = results.filter((r) => r.analysis.verdict === 'CAUTION');
    const blocked = results.filter((r) => r.analysis.is_blocked);
    return {
      total: results.length,
      safe_count: safe.length,
      caution_count: caution.length,
      blocked_count: blocked.length,
      results,
    };
  }

  return {
    P2P_PLATFORMS,
    AUTHORIZED_RETAIL_DOMAINS,
    KNOWN_GS_SKU_PREFIXES,
    analyzeListing,
    batchAnalyze,
    extractSkuFromText,
    validateBrandSkuFormat,
    detectPlatform,
  };
});

// Tryb CLI (Node.js):
// node scripts/antifake_detector.js --title "Jordan 4 Military Black 1:1 bez pudełka i paragonu" --price 280 --platform vinted
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const get = (flag, def = '') => {
    const idx = args.indexOf(flag);
    return idx >= 0 && args[idx + 1] != null ? args[idx + 1] : def;
  };
  const title = get('--title');
  if (!title) {
    console.log('Użycie: node scripts/antifake_detector.js --title "<tytuł>" [--desc "<opis>"] --price <PLN> [--sku <SKU>] [--size <EU>] [--platform vinted|olx|allegro_lokalnie]');
    process.exit(0);
  }
  const result = api.analyzeListing({
    title,
    description: get('--desc', ''),
    price_pln: Number(get('--price', 0)),
    sku: get('--sku', ''),
    size: get('--size', ''),
    platform: get('--platform', 'vinted'),
    condition: get('--condition', 'DS'),
  });
  console.log(JSON.stringify(result, null, 2));
}

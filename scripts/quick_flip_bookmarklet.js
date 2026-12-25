#!/usr/bin/env node
/**
 * Perelki Wave 5 — Safe One-Click Browser Bookmarklet Generator & Page Extractor
 * (`scripts/quick_flip_bookmarklet.js`).
 *
 * Bezpieczeństwo:
 *   - 100% read-only na aktywnej karcie sklepu/ogłoszenia (zero mutacji DOM, zero dostępu do
 *     document.cookie / localStorage / sessionStorage, zero eval(), zero żądań sieciowych).
 *   - Wyciąga wyłącznie publiczne dane produktu: tytuł, cenę + walutę (PLN/EUR/GBP), SKU (6 marek),
 *     rozmiar EU, host sklepu, URL i krótki fragment opisu (dla P2P Anti-Fake),
 *     a następnie otwiera Quick-Flip Evaluator w nowej karcie (`noopener`).
 *
 * Zero zewnętrznych zależności npm (Node.js CommonJS + UMD `globalThis.PerelkiBookmarklet` + CLI).
 */
'use strict';

(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiBookmarklet = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const DEFAULT_EVALUATOR_URL = 'https://bezsnu1.github.io/perelki/quick_flip.html';

  const HOST_MAP = [
    ['vinted.', 'vinted', 'PLN'],
    ['olx.', 'olx', 'PLN'],
    ['allegrolokalnie.', 'allegro_lokalnie', 'PLN'],
    ['eobuwie.', 'pl_domestic', 'PLN'],
    ['modivo.', 'pl_domestic', 'PLN'],
    ['sizeer.', 'pl_domestic', 'PLN'],
    ['jdsports.pl', 'pl_domestic', 'PLN'],
    ['zalando-lounge.pl', 'pl_domestic', 'PLN'],
    ['zalando.', 'pl_domestic', 'PLN'],
    ['prm.com', 'pl_domestic', 'PLN'],
    ['ws2.pl', 'pl_domestic', 'PLN'],
    ['worldbox.pl', 'pl_domestic', 'PLN'],
    ['distance.pl', 'pl_domestic', 'PLN'],
    ['sportano.pl', 'pl_domestic', 'PLN'],
    ['intersport.pl', 'pl_domestic', 'PLN'],
    ['halfprice.eu', 'pl_domestic', 'PLN'],
    ['skstore.eu', 'pl_domestic', 'PLN'],
    ['ataf.pl', 'pl_domestic', 'PLN'],
    ['chmielna20.pl', 'pl_domestic', 'PLN'],
    ['runcolors.pl', 'pl_domestic', 'PLN'],
    ['basketzone.pl', 'pl_domestic', 'PLN'],
    ['nike.com', 'pl_domestic', 'PLN'],
    ['adidas.pl', 'pl_domestic', 'PLN'],
    ['bstn.com', 'bstn_eu', 'EUR'],
    ['endclothing.com', 'end_clothing_eu', 'EUR'],
    ['footpatrol.', 'footpatrol_uk', 'GBP'],
    ['size.co.uk', 'size_uk', 'GBP'],
    ['offspring.co.uk', 'offspring_uk', 'GBP'],
    ['sneakersnstuff.com', 'sns_eu', 'EUR'],
    ['sivasdescalzo.com', 'svd_eu', 'EUR'],
    ['asphaltgold.com', 'asphaltgold_eu', 'EUR'],
    ['solebox.com', 'solebox_eu', 'EUR'],
    ['afew-store.com', 'afew_eu', 'EUR'],
    ['43einhalb.com', 'einhalb43_eu', 'EUR'],
    ['overkillshop.com', 'overkill_eu', 'EUR'],
    ['nakedcph.com', 'naked_cph_eu', 'EUR'],
    ['eu.kith.com', 'kith_eu', 'EUR'],
    ['footshop.eu', 'footshop_eu', 'EUR'],
    ['footshop.pl', 'pl_domestic', 'PLN'],
    ['queens.global', 'queens_eu', 'EUR'],
    ['sneakerbaas.com', 'sneakerbaas_eu', 'EUR'],
    ['shinzo.paris', 'shinzo_eu', 'EUR'],
    ['slamjam.com', 'slamjam_eu', 'EUR'],
    ['courir.com', 'courir_eu', 'EUR'],
    ['footlocker.', 'footlocker_eu', 'EUR'],
    ['asos.com', 'asos_eu', 'EUR'],
  ];

  function parseNumericPrice(raw) {
    if (typeof raw === 'number') {
      return Number.isFinite(raw) && raw > 0 ? Math.round(raw * 100) / 100 : 0;
    }
    if (raw === null || raw === undefined || typeof raw === 'boolean' || typeof raw === 'object') return 0;
    const txt = String(raw).replace(/\0/g, '').replace(/^\ufeff/, '').trim();
    const m = txt.match(/(^[-−]\s*|[-−](?=[€£$\d]))?(?:[€£$]\s*)?(\d[\d\s\u00a0\u202f.,']*)/);
    if (!m || m[1]) return 0;
    let s = m[2].replace(/[\s\u00a0\u202f']/g, '').replace(/[.,]+$/, '');
    if (s.includes(',') && s.includes('.')) {
      s = s.lastIndexOf(',') > s.lastIndexOf('.') ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
    } else if (s.includes(',')) {
      const idx = s.lastIndexOf(',');
      const tail = s.slice(idx + 1);
      s = tail.length === 3 ? s.replace(/,/g, '') : `${s.slice(0, idx).replace(/,/g, '')}.${tail}`;
    } else if ((s.match(/\./g) || []).length > 1 || (s.includes('.') && s.split('.').pop().length === 3)) {
      s = s.replace(/\./g, '');
    }
    const v = Number(s);
    return Number.isFinite(v) && v > 0 ? Math.round(v * 100) / 100 : 0;
  }

  function extractSku(text) {
    const up = String(text || '').toUpperCase();
    const patterns = [
      /\b(\d{4}[A-Z]\d{3}-\d{3})\b/,               // Asics
      /\b([A-Z]{2}\d{4}-\d{3}|\d{6}-\d{3})\b/,     // Nike / Jordan
      /\b(L\d{8})\b/,                               // Salomon
      /\b((?:U|M|ML|MR|BB|W|CM|GC)\d{3,4}[A-Z]{1,3}\d?)\b/, // New Balance
      /\b([A-Z]{2}\d{4}|[A-Z]\d{5})\b/,             // adidas
    ];
    for (const rx of patterns) {
      const m = up.match(rx);
      if (m) return m[1];
    }
    return '';
  }

  function extractSizeEu(text) {
    const raw = String(text || '').replace(/⅓/g, ' 1/3').replace(/⅔/g, ' 2/3').replace(/½/g, '.5');
    const patterns = [
      /(?:rozmiar|size|eu|eur)\s*[:#-]?\s*(?:eu\s*)?(3[5-9](?:[.,]5|\s+[12]\/3)?|4[0-9](?:[.,]5|\s+[12]\/3)?|5[0-2](?:[.,]5)?)\b/i,
      /\b(3[5-9](?:[.,]5|\s+[12]\/3)|4[0-9](?:[.,]5|\s+[12]\/3))\b/,
    ];
    for (const rx of patterns) {
      const m = raw.match(rx);
      if (m) return m[1].replace(',', '.').replace(/\s+/g, ' ').trim();
    }
    return '';
  }

  function hostMatchesPattern(host, pattern) {
    if (!host || !pattern) return false;
    if (pattern.endsWith('.')) {
      return host.startsWith(pattern) || host.includes(`.${pattern}`);
    }
    return host === pattern || host.endsWith(`.${pattern}`);
  }

  function detectHostMeta(urlStr, currencyHint = '') {
    let host = '';
    try {
      host = new URL(urlStr).hostname.replace(/^www\./, '').toLowerCase();
    } catch {
      host = String(urlStr || '').toLowerCase();
    }
    let source = 'pl_domestic';
    let defaultCurrency = 'PLN';
    for (const [needle, srcId, cur] of HOST_MAP) {
      if (hostMatchesPattern(host, needle)) {
        source = srcId;
        defaultCurrency = cur;
        break;
      }
    }
    if (source === 'end_clothing_eu' && (String(currencyHint).toUpperCase() === 'GBP' || /\/(?:gb|uk)\//i.test(urlStr))) {
      source = 'end_clothing_uk';
      defaultCurrency = 'GBP';
    }
    return { host, source, defaultCurrency };
  }

  /**
   * Ekstrakcja metadanych oferty ze zrzutu strony (testowalna w Node.js bez DOM przeglądarki).
   *
   * @param {object} snap - `{ url, title, jsonLdBlocks, meta, bodyText }`
   */
  function extractFromPageSnapshot(rawSnap = {}) {
    const snap = rawSnap && typeof rawSnap === 'object' ? rawSnap : {};
    const url = String(snap.url || '').trim();
    const meta = snap.meta && typeof snap.meta === 'object' ? snap.meta : {};
    const blocks = Array.isArray(snap.jsonLdBlocks) ? snap.jsonLdBlocks : [];
    const bodyText = String(snap.bodyText || '');

    let title = String(meta['og:title'] || snap.title || '').trim();
    let price = parseNumericPrice(meta['product:price:amount'] || meta['og:price:amount'] || 0);
    let currency = String(meta['product:price:currency'] || meta['og:price:currency'] || '').toUpperCase();
    let sku = '';
    let size = '';
    let desc = String(meta.description || meta['og:description'] || '').trim();

    // 1. JSON-LD Product (najwyższa wiarygodność na eobuwie, BSTN, END, Footpatrol, size?, OLX)
    const walk = (node) => {
      if (!node || typeof node !== 'object') return;
      if (Array.isArray(node)) { node.forEach(walk); return; }
      const t = String(node['@type'] || '').toLowerCase();
      if (t === 'product') {
        if (node.name && (!title || String(node.name).length > 5)) title = String(node.name).trim();
        if (!sku) sku = extractSku(`${node.sku || ''} ${node.mpn || ''} ${node.productID || ''}`);
        if (!desc && node.description) desc = String(node.description).trim();
        if (!size && node.size) size = extractSizeEu(Array.isArray(node.size) ? node.size.join(' ') : String(node.size));
        const offers = Array.isArray(node.offers) ? node.offers : (node.offers ? [node.offers] : []);
        for (const of of offers) {
          if (!of || typeof of !== 'object') continue;
          const p = parseNumericPrice(of.price ?? of.lowPrice);
          if (p > 0 && (price === 0 || p < price)) {
            price = p;
            if (of.priceCurrency) currency = String(of.priceCurrency).toUpperCase();
          }
          if (!size && of.size) size = extractSizeEu(String(of.size));
        }
      }
      if (node['@graph']) walk(node['@graph']);
    };
    blocks.forEach(walk);

    // 2. Fallback z widocznego tekstu strony (Vinted, OLX, sklepy bez JSON-LD)
    // Zawsze sprawdzaj prefiks waluty (€149.95, £119.00) PRZED sufiksem (149,95 €),
    // aby SKU zakończone "-100 €149.95" nigdy nie złapało "100 €"!
    if (price <= 0) {
      const mPln = bodyText.match(/(?:^|[\s:(])(\d[\d\s\u00a0\u202f]{0,6}(?:[.,]\d{2})?)\s*(?:zł|zl|PLN)(?![a-zA-Ząćęłńóśźż])/i);
      const mGbpPre = bodyText.match(/£\s*(\d[\d\s\u00a0\u202f.,']{0,9})/);
      const mGbpSuf = bodyText.match(/(?:^|[\s:(])(\d[\d\s\u00a0\u202f.,']{0,9})\s*GBP\b/i);
      const mEurPre = bodyText.match(/€\s*(\d[\d\s\u00a0\u202f.,']{0,9})/);
      const mEurSuf = bodyText.match(/(?:^|[\s:(])(\d[\d\s\u00a0\u202f.,']{0,9})\s*(?:€|EUR\b)/i);
      if (mPln) { price = parseNumericPrice(mPln[1]); currency = currency || 'PLN'; }
      else if (mGbpPre || mGbpSuf) { price = parseNumericPrice((mGbpPre && mGbpPre[1]) || (mGbpSuf && mGbpSuf[1])); currency = currency || 'GBP'; }
      else if (mEurPre || mEurSuf) { price = parseNumericPrice((mEurPre && mEurPre[1]) || (mEurSuf && mEurSuf[1])); currency = currency || 'EUR'; }
    }

    const hostMeta = detectHostMeta(url, currency);
    if (!currency) currency = hostMeta.defaultCurrency;
    if (!sku) sku = extractSku(`${title} ${url} ${desc} ${bodyText.slice(0, 2500)}`);
    if (!size) size = extractSizeEu(`${title} ${bodyText.slice(0, 1800)}`);

    const isP2P = ['vinted', 'olx', 'allegro_lokalnie'].includes(hostMeta.source);
    const descOut = isP2P ? (desc || bodyText).replace(/\s+/g, ' ').trim().slice(0, 280) : desc.replace(/\s+/g, ' ').trim().slice(0, 140);

    return {
      price,
      currency,
      sku,
      size,
      title: title.replace(/\s+/g, ' ').trim().slice(0, 140),
      desc: descOut,
      source: hostMeta.source,
      url,
    };
  }

  function validateEvaluatorBaseUrl(baseUrl) {
    const raw = String(baseUrl || DEFAULT_EVALUATOR_URL).trim();
    if (!/^(?:https?:\/\/|file:\/\/)/i.test(raw)) {
      throw new Error('Evaluator URL must start with https://, http://, or file://');
    }
    return raw.split('?')[0].split('#')[0];
  }

  function buildEvaluatorUrl(baseUrl, data = {}) {
    const cleanBase = validateEvaluatorBaseUrl(baseUrl);
    const params = new URLSearchParams();
    if (data.price) params.set('price', String(data.price));
    if (data.currency) params.set('currency', String(data.currency).toUpperCase());
    if (data.sku) params.set('sku', String(data.sku).toUpperCase());
    if (data.size) params.set('size', String(data.size));
    if (data.title) params.set('title', String(data.title).slice(0, 140));
    if (data.desc) params.set('desc', String(data.desc).slice(0, 280));
    if (data.source) params.set('source', String(data.source));
    if (data.url && /^https?:\/\//i.test(String(data.url))) params.set('url', String(data.url).slice(0, 500));
    const qs = params.toString();
    return qs ? `${cleanBase}?${qs}` : cleanBase;
  }

  function parseQueryParams(searchStr) {
    const raw = String(searchStr || '').replace(/^\?/, '');
    const sp = new URLSearchParams(raw);
    return {
      price: sp.get('price') ? Number(sp.get('price')) : 0,
      currency: (sp.get('currency') || '').toUpperCase(),
      sku: (sp.get('sku') || '').toUpperCase(),
      size: sp.get('size') || '',
      title: sp.get('title') || '',
      description: sp.get('desc') || '',
      source: sp.get('source') || '',
      url: sp.get('url') || '',
    };
  }

  /**
   * Generuje gotowy, bezpieczny, samowystarczalny URI `javascript:(function(){...})()`
   * do przeciągnięcia na pasek zakładek przeglądarki.
   * ZERO eval, ZERO document.cookie, ZERO localStorage, ZERO modyfikacji strony.
   */
  function buildBookmarkletUri(evaluatorUrl = DEFAULT_EVALUATOR_URL) {
    const cleanBase = validateEvaluatorBaseUrl(evaluatorUrl);
    const code = `(function(){try{var d=document,l=location,u=l.href;if(!/^https?:/i.test(u)){alert('Otwórz stronę produktu (Vinted/OLX/eobuwie/BSTN/END).');return;}var t=(d.querySelector('meta[property="og:title"]')||{}).content||d.title||'';var p=0,c='',k='',z='',ds=(d.querySelector('meta[name="description"]')||{}).content||'';var pm=d.querySelector('meta[property="product:price:amount"],meta[property="og:price:amount"]');var cm=d.querySelector('meta[property="product:price:currency"],meta[property="og:price:currency"]');var pn=function(x){var m=String(x||'').match(/\\d[\\d\\s\\u00a0.,']*/);if(!m)return 0;var s=m[0].replace(/[\\s\\u00a0']/g,'').replace(/[.,]+$/,'');if(s.indexOf(',')>-1&&s.indexOf('.')>-1)s=s.lastIndexOf(',')>s.lastIndexOf('.')?s.replace(/\\./g,'').replace(',','.'):s.replace(/,/g,'');else if(s.indexOf(',')>-1)s=s.replace(',','.');var v=Number(s);return v>0?Math.round(v*100)/100:0;};if(pm)p=pn(pm.content);if(cm)c=String(cm.content||'').toUpperCase();var es=function(x){var up=String(x||'').toUpperCase(),ps=[/\\b(\\d{4}[A-Z]\\d{3}-\\d{3})\\b/,/\\b([A-Z]{2}\\d{4}-\\d{3}|\\d{6}-\\d{3})\\b/,/\\b(L\\d{8})\\b/,/\\b((?:U|M|ML|MR|BB|W|CM|GC)\\d{3,4}[A-Z]{1,3}\\d?)\\b/,/\\b([A-Z]{2}\\d{4}|[A-Z]\\d{5})\\b/];for(var i=0;i<ps.length;i++){var m=up.match(ps[i]);if(m)return m[1];}return '';};var ld=d.querySelectorAll('script[type="application/ld+json"]');for(var i=0;i<ld.length;i++){try{var j=JSON.parse(ld[i].textContent||'{}'),arr=Array.isArray(j)?j:(j['@graph']||[j]);for(var n=0;n<arr.length;n++){var o=arr[n];if(o&&String(o['@type']||'').toLowerCase()==='product'){if(o.name)t=String(o.name);if(!k)k=es((o.sku||'')+' '+(o.mpn||''));if(!ds&&o.description)ds=String(o.description);var of=Array.isArray(o.offers)?o.offers[0]:o.offers;if(of){var pv=pn(of.price||of.lowPrice);if(pv>0){p=pv;if(of.priceCurrency)c=String(of.priceCurrency).toUpperCase();}}}}}catch(e){}}var bt=(d.body&&d.body.innerText||'').slice(0,3000);if(!p){var m1=bt.match(/(\\d[\\d\\s\\u00a0]{0,5}(?:[.,]\\d{2})?)\\s*(?:z\\u0142|zl|PLN)(?![a-zA-Z])/i),m2=bt.match(/£\\s*(\\d[\\d.,]{1,7})/),m3=bt.match(/€\\s*(\\d[\\d.,]{1,7})|(\\d[\\d.,]{1,7})\\s*(?:€|EUR\\b)/i);if(m1){p=pn(m1[1]);c=c||'PLN';}else if(m2){p=pn(m2[1]);c=c||'GBP';}else if(m3){p=pn(m3[1]||m3[2]);c=c||'EUR';}}if(!k)k=es(t+' '+u+' '+bt);var mz=(t+' '+bt).match(/(?:rozmiar|size|eu|eur)\\s*[:#-]?\\s*(?:eu\\s*)?(3[5-9](?:[.,]5|\\s+[12]\\/3)?|4[0-9](?:[.,]5|\\s+[12]\\/3)?|5[0-2](?:[.,]5)?)\\b/i);if(mz)z=mz[1].replace(',','.');var h=l.hostname.replace(/^www\\./,'').toLowerCase(),sr='pl_domestic';var hm=[['vinted.','vinted','PLN'],['olx.','olx','PLN'],['allegrolokalnie.','allegro_lokalnie','PLN'],['footpatrol.','footpatrol_uk','GBP'],['size.co.uk','size_uk','GBP'],['endclothing.com','end_clothing_eu','EUR'],['bstn.com','bstn_eu','EUR'],['sneakersnstuff.com','sns_eu','EUR'],['sivasdescalzo.com','svd_eu','EUR'],['asphaltgold.com','asphaltgold_eu','EUR'],['afew-store.com','afew_eu','EUR'],['43einhalb.com','einhalb43_eu','EUR'],['overkillshop.com','overkill_eu','EUR'],['nakedcph.com','naked_cph_eu','EUR'],['eu.kith.com','kith_eu','EUR'],['footshop.eu','footshop_eu','EUR'],['queens.global','queens_eu','EUR'],['sneakerbaas.com','sneakerbaas_eu','EUR'],['shinzo.paris','shinzo_eu','EUR'],['slamjam.com','slamjam_eu','EUR'],['courir.com','courir_eu','EUR'],['solebox.com','solebox_eu','EUR'],['footlocker.','footlocker_eu','EUR'],['asos.com','asos_eu','EUR']];var mh=function(ho,pat){return pat.slice(-1)==='.'?(ho.indexOf(pat)===0||ho.indexOf('.'+pat)>-1):(ho===pat||ho.slice(-pat.length-1)==='.'+pat);};for(var j=0;j<hm.length;j++){if(mh(h,hm[j][0])){sr=hm[j][1];if(!c)c=hm[j][2];break;}}if(sr==='end_clothing_eu'&&(c==='GBP'||/\\/(?:gb|uk)\\//i.test(u))){sr='end_clothing_uk';c='GBP';}if(!c)c='PLN';var q=new URLSearchParams();if(p)q.set('price',String(p));q.set('currency',c);if(k)q.set('sku',k);if(z)q.set('size',z);if(t)q.set('title',t.replace(/\\s+/g,' ').trim().slice(0,140));if(sr==='vinted'||sr==='olx'||sr==='allegro_lokalnie')q.set('desc',(ds||bt).replace(/\\s+/g,' ').trim().slice(0,260));q.set('source',sr);q.set('url',u.slice(0,500));window.open(${JSON.stringify(cleanBase)}+'?'+q.toString(),'_blank','noopener,noreferrer');}catch(err){alert('Quick-Flip error: '+(err&&err.message||err));}})();`;
    return `javascript:${encodeURIComponent(code)}`;
  }

  return {
    DEFAULT_EVALUATOR_URL,
    HOST_MAP,
    parseNumericPrice,
    extractSku,
    extractSizeEu,
    detectHostMeta,
    extractFromPageSnapshot,
    validateEvaluatorBaseUrl,
    buildEvaluatorUrl,
    parseQueryParams,
    buildBookmarkletUri,
  };
});

// Tryb CLI (Node.js):
// node scripts/quick_flip_bookmarklet.js --url https://bezsnu1.github.io/perelki/quick_flip.html
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const api = module.exports;
  const args = process.argv.slice(2);
  const idx = args.indexOf('--url');
  const baseUrl = idx >= 0 && args[idx + 1] ? args[idx + 1] : api.DEFAULT_EVALUATOR_URL;
  console.log(api.buildBookmarkletUri(baseUrl));
}

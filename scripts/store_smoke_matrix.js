#!/usr/bin/env node
/**
 * Perelki Wave 9 — Anti-Bot Rollout Matrix & Store Smoke Diagnostics (`scripts/store_smoke_matrix.js`).
 *
 * Klasyfikuje wszystkie 43 sklepy systemu Perełki (PL Retail, EU Retail, PL Resale) na 3 tiery wdrożeniowe:
 *   - **Tier 1 (Direct HTTP / JSON-LD / Public Catalog)** — gotowe od dnia 1 bez przeglądarki i proxy (20 sklepów).
 *   - **Tier 2 (Header / Cookie / Locale & Pacing Tuning)** — czyste HTTP po dostrojeniu nagłówków, ciasteczek regionu i limitów (13 sklepów).
 *   - **Tier 3 (Playwright / Residential Egress / Manual Feed)** — ciężki JS SPA lub restrykcyjny WAF (Akamai/DataDome/Cloudflare/auth) (10 sklepów).
 *
 * Możliwości CLI i API:
 *   - `--dry-run` (domyślny, 0 zapytań sieciowych) — waliduje konfigurację, URL-e, limity tempa, gotowość środowiskową
 *     i generuje gotową jednowierszową komendę uruchomienia Tier 1 (`python3 -m scrapers.runner --stores ...`).
 *   - `--tier=1` (lub `1,2`, `all`) — filtruje raport, testy smoke i komendę uruchomieniową do wybranego tiera.
 *   - `--live` — wykonuje wyłącznie 1 grzeczne zapytanie smoke `GET` per sklep (z zachowaniem rate-limit i limitu współbieżności);
 *     przy wykryciu `403`, `429` lub bramki WAF/CAPTCHA natychmiast zatrzymuje próbę (ZERO obchodzenia zabezpieczeń!)
 *     i rekomenduje bezpieczny backoff lub przeniesienie do wyższego tiera.
 *   - `--print-cmd` / `--print-ids` — drukuje gotową komendę lub listę ID sklepów do bezpośredniego wpięcia w `scrapers.runner`.
 *
 * Bezpieczeństwo:
 *   - Publiczne repozytorium — ZERO zahardkodowanych kluczy, haseł ani adresów proxy.
 *   - Automatyczne maskowanie danych uwierzytelniających (`redactProxyUrl`) przy ewentualnym wykryciu `PROXY_URL` w ENV.
 *   - Zero zewnętrznych zależności npm (czysty Node.js 22 CommonJS + UMD `globalThis.PerelkiStoreSmokeMatrix` + CLI).
 */
'use strict';

(function (root, factory) {
  let fs = null;
  let path = null;
  if (typeof require === 'function') {
    try { fs = require('node:fs'); } catch { fs = null; }
    try { path = require('node:path'); } catch { path = null; }
  }
  const api = factory(fs, path);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.PerelkiStoreSmokeMatrix = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (fs, path) {
  const TIER_DEFINITIONS = {
    1: {
      tier: 1,
      code: 'TIER_1_DIRECT_HTTP',
      labelPl: 'Tier 1 — Direct HTTP / JSON-LD (Day-1 Ready)',
      shortLabel: 'Tier 1 (Direct HTTP)',
      recommendedTransport: 'urllib / RateLimitedHttpClient (bez proxy i bez przeglądarki)',
      minRateLimitMs: 900,
      recommendedConcurrency: 4,
      requiresPlaywright: false,
      requiresProxy: false,
      monthlyInfraCostPln: '0 zł',
      rolloutPhase: 'Faza 1 — natychmiastowy start po mergu (1 polecenie)',
    },
    2: {
      tier: 2,
      code: 'TIER_2_HEADER_COOKIE',
      labelPl: 'Tier 2 — Header / Cookie / Locale Tuning',
      shortLabel: 'Tier 2 (Header/Cookie)',
      recommendedTransport: 'RateLimitedHttpClient + spójne Accept-Language, ciasteczka regionu/waluty, ETag i jitter',
      minRateLimitMs: 1200,
      recommendedConcurrency: 2,
      requiresPlaywright: false,
      requiresProxy: false,
      monthlyInfraCostPln: '0 zł',
      rolloutPhase: 'Faza 2 — stopniowe włączanie po 2–3 sklepy z monitoringiem HealthMonitor',
    },
    3: {
      tier: 3,
      code: 'TIER_3_PLAYWRIGHT_OR_PROXY',
      labelPl: 'Tier 3 — Playwright / Residential Egress / Manual Feed',
      shortLabel: 'Tier 3 (Playwright/Proxy)',
      recommendedTransport: 'Oficjalny feed / lokalny skan domowy (run_local.py / Bookmarklet) lub Playwright z poszanowaniem ToS i backoffem na 403/CAPTCHA',
      minRateLimitMs: 1800,
      recommendedConcurrency: 1,
      requiresPlaywright: true,
      requiresProxy: true,
      monthlyInfraCostPln: '0 zł (lokalny PC/Bookmarklet) lub budżet egress wg wolumenu',
      rolloutPhase: 'Faza 3 — opcjonalne włączanie per sklep tylko gdy ROI uzasadnia koszt i ryzyko 403',
    },
  };

  /**
   * Pełna, zweryfikowana baza 43 sklepów z `ag-resell-master` (19 PL Retail + 21 EU Retail + 3 PL Resale).
   */
  const MASTER_43_STORE_CATALOG = [
    // ==================== TIER 1: DIRECT HTTP / JSON-LD / SHOPIFY JSON (20 sklepów) ====================
    // --- EU Shopify JSON (8) ---
    {
      id: 'sns_eu',
      name: 'SNS Sneakersnstuff (EU -> PL)',
      layer: 'eu_retail',
      country: 'SE',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://www.sneakersnstuff.com/collections/sale/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify CDN (public products.json)',
      requiredTuning: ['Standardowy User-Agent + Accept: application/json', 'Limit ≥1200 ms (ochrona przed Shopify 429)'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (SE) — 0% cła',
    },
    {
      id: 'asphaltgold_eu',
      name: 'Asphaltgold (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.asphaltgold.com/collections/sale/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify CDN (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Limit ≥1100 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'afew_eu',
      name: 'AFEW Store (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://en.afew-store.com/collections/mens-sale/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify CDN (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Limit ≥1100 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'overkill_eu',
      name: 'Overkill Shop (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.overkillshop.com/collections/sale/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify CDN (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Limit ≥1100 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'naked_cph_eu',
      name: 'Naked Copenhagen (DK/EU -> PL)',
      layer: 'eu_retail',
      country: 'DK',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://www.nakedcph.com/collections/sale-apparel/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify CDN (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Limit ≥1200 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (DK) — 0% cła',
    },
    {
      id: 'kith_eu',
      name: 'Kith Europe (EU -> PL)',
      layer: 'eu_retail',
      country: 'NL',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1300,
      sampleUrl: 'https://eu.kith.com/collections/footwear-sale/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify Plus EU (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Spokojne tempo ≥1300 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (NL) — 0% cła',
    },
    {
      id: 'sneakerbaas_eu',
      name: 'Sneakerbaas (NL/EU -> PL)',
      layer: 'eu_retail',
      country: 'NL',
      currency: 'EUR',
      extraction: 'html+json_ld',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.sneakerbaas.com/collections/sale',
      tier: 1,
      protectionProfile: 'Katalog HTML',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + cena promocyjna',
      customsNote: 'UE (NL) — 0% cła',
    },
    {
      id: 'slamjam_eu',
      name: 'Slam Jam (IT/EU -> PL)',
      layer: 'eu_retail',
      country: 'IT',
      currency: 'EUR',
      extraction: 'shopify_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://slamjam.com/collections/for-promos-only-sale-items-with-drop-exclusions/products.json?limit=100',
      tier: 1,
      protectionProfile: 'Shopify Plus IT (public products.json)',
      requiredTuning: ['Standardowy GET JSON', 'Limit ≥1200 ms'],
      smokeExpectation: 'JSON z tablicą products[]',
      customsNote: 'UE (IT) — 0% cła',
    },

    // --- EU Direct SSR / JSON-LD Catalogs (4) ---
    {
      id: 'einhalb43_eu',
      name: '43einhalb (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://www.43einhalb.com/sale-sneaker',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Accept-Language: en-GB,en;q=0.9', 'Limit ≥1200 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / karty produktów',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'footshop_eu',
      name: 'Footshop (CZ/EU -> PL)',
      layer: 'eu_retail',
      country: 'CZ',
      currency: 'EUR',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.footshop.eu/en/10-sale/sneakers',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'UE (CZ) — 0% cła',
    },
    {
      id: 'queens_eu',
      name: 'Queens (CZ/EU -> PL)',
      layer: 'eu_retail',
      country: 'CZ',
      currency: 'EUR',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.queens.global/en/4-shoes/sale-all_sales',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'UE (CZ) — 0% cła',
    },
    {
      id: 'shinzo_eu',
      name: 'Shinzo Paris (FR/EU -> PL)',
      layer: 'eu_retail',
      country: 'FR',
      currency: 'EUR',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://www.shinzo.paris/en/68-sportswear-sales',
      tier: 1,
      protectionProfile: 'PrestaShop SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1200 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / PrestaShop',
      customsNote: 'UE (FR) — 0% cła',
    },

    // --- PL Direct Retail SSR / JSON-LD (8) ---
    {
      id: 'distance_pl',
      name: 'Distance.pl',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'json_ld+magento_html',
      defaultRateLimitMs: 1000,
      sampleUrl: 'https://distance.pl/wyprzedaz',
      tier: 1,
      protectionProfile: 'Magento SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1000 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / Magento',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'sportano_pl',
      name: 'Sportano.pl',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'data_product_json+json_ld+html',
      defaultRateLimitMs: 1000,
      sampleUrl: 'https://sportano.pl/mezczyzna/obuwie-meskie?wyprzedaze=1',
      tier: 1,
      protectionProfile: 'Standard SSR + data-product JSON',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1000 ms'],
      smokeExpectation: 'HTML 200 + data-product / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'intersport_pl',
      name: 'Intersport PL',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'catalog_json+json_ld+gtm_html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.intersport.pl/obuwie/_nike/wyprzedaz/',
      tier: 1,
      protectionProfile: 'Standard SSR + GTM / JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / GTM payload',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'skstore_pl',
      name: 'Sklep Koszykarza (skstore.eu)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://skstore.eu/menu/meskie/sale/obuwie',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'ataf_pl',
      name: 'ATAF (ataf.pl)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://www.ataf.pl/pl/c/Obuwie/81',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'chmielna20_pl',
      name: 'Chmielna20 / Warsaw Sneaker Store',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'next_data+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://warsawsneakerstore.com/menu/obuwie/meskie/wyprzedaz',
      tier: 1,
      protectionProfile: 'Next.js SSR (__NEXT_DATA__) + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + __NEXT_DATA__ / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'runcolors_pl',
      name: 'RunColors (runcolors.pl)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1100,
      sampleUrl: 'https://runcolors.pl/wyprzedaz/buty',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1100 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'basketzone_pl',
      name: 'BasketZone (basketzone.pl)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://basketzone.pl/wyprzedaz/obuwie',
      tier: 1,
      protectionProfile: 'Standard SSR + JSON-LD',
      requiredTuning: ['Standardowy GET HTML', 'Limit ≥1200 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },

    // ==================== TIER 2: HEADER / COOKIE / LOCALE TUNING (13 sklepów) ====================
    // --- PL Retail (8) ---
    {
      id: 'eobuwie_pl',
      name: 'eobuwie.pl',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'nuxt_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://eobuwie.com.pl/c/wyprzedaz/sneakersy',
      tier: 2,
      protectionProfile: 'Nuxt SSR + CDN rate-limiting',
      requiredTuning: ['Spójny Accept-Language: pl-PL,pl;q=0.9', 'Referer strony głównej + tempo ≥1500 ms + ETag'],
      smokeExpectation: 'HTML 200 + __NUXT__ / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'modivo_pl',
      name: 'MODIVO',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'nuxt_card+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://modivo.pl/c/mezczyzni/wyprzedaz/marka:nike,jordan,adidas,new_balance,asics,salomon',
      tier: 2,
      protectionProfile: 'Nuxt SSR (grupa eobuwie/MODIVO)',
      requiredTuning: ['Accept-Language: pl-PL', 'Spokojne tempo ≥1500 ms + circuit breaker na 429'],
      smokeExpectation: 'HTML 200 + Nuxt cards / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'sizeer_pl',
      name: 'Sizeer',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'mig_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://sklep.sizeer.com/wyprzedaz/obuwie/marka-nike,jordan,adidas,new-balance,asics,salomon',
      tier: 2,
      protectionProfile: 'MIG platform + cookie sesji regionu PL',
      requiredTuning: ['Warm-up cookie na stronie kategorii', 'Accept-Language: pl-PL + tempo ≥1300 ms'],
      smokeExpectation: 'HTML 200 + MIG JSON / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'jdsports_pl',
      name: 'JD Sports PL',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'mig_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://jdsports.pl/wyprzedaz/obuwie',
      tier: 2,
      protectionProfile: 'MIG/JD PL storefront + nagłówki lokalizacji',
      requiredTuning: ['Accept-Language: pl-PL + Referer https://jdsports.pl/', 'Tempo ≥1400 ms'],
      smokeExpectation: 'HTML 200 + MIG JSON / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'prm_com',
      name: 'PRM.com',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'answear_json+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://prm.com/pl/k/on/wyprzedaz/obuwie',
      tier: 2,
      protectionProfile: 'Answear/PRM storefront + locale cookie PL',
      requiredTuning: ['Accept-Language: pl-PL + ciasteczko języka PL', 'Tempo ≥1300 ms'],
      smokeExpectation: 'HTML 200 + Answear JSON / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'ws2_pl',
      name: 'Warsaw Sneaker Store (ws2.pl)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'next_data+json_ld+html',
      defaultRateLimitMs: 1400,
      sampleUrl: 'https://ws2.pl/pl/wyprzedaz',
      tier: 2,
      protectionProfile: 'Next.js SSR + edge rate-limiting na bursty',
      requiredTuning: ['Ogranicz współbieżność do 1–2', 'Tempo ≥1500 ms + Accept-Language: pl-PL'],
      smokeExpectation: 'HTML 200 + __NEXT_DATA__ / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'worldbox_pl',
      name: 'Worldbox',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'angular_ssr+json_ld+html',
      defaultRateLimitMs: 1200,
      sampleUrl: 'https://worldbox.pl/wyprzedaz/buty',
      tier: 2,
      protectionProfile: 'Grupa CCC Angular SSR + cookie regionu',
      requiredTuning: ['Accept-Language: pl-PL + cookie lokalizacji', 'Tempo ≥1300 ms'],
      smokeExpectation: 'HTML 200 + Angular SSR / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'halfprice_pl',
      name: 'HalfPrice.eu (PL Off-Price)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'next_data+catalog_json+json_ld+html',
      defaultRateLimitMs: 1300,
      sampleUrl: 'https://www.halfprice.eu/pl/wyprzedaz/obuwie',
      tier: 2,
      protectionProfile: 'Grupa CCC Next.js + cookie kraju PL',
      requiredTuning: ['Wymuś ścieżkę /pl/ + Accept-Language: pl-PL', 'Tempo ≥1400 ms'],
      smokeExpectation: 'HTML 200 + __NEXT_DATA__ / JSON-LD',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },

    // --- EU Retail (5) ---
    {
      id: 'bstn_eu',
      name: 'BSTN (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'algolia_json+json_ld+html',
      defaultRateLimitMs: 1300,
      sampleUrl: 'https://www.bstn.com/eu_en/sale/footwear.html',
      tier: 2,
      protectionProfile: 'Magento/Algolia + cookie regionu eu_en (EUR)',
      requiredTuning: ['Cookie sklepu eu_en (zapobiega przekierowaniu waluty)', 'Tempo ≥1400 ms'],
      smokeExpectation: 'HTML 200 + Algolia state / JSON-LD',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'svd_eu',
      name: 'SVD Sivasdescalzo (ES -> PL)',
      layer: 'eu_retail',
      country: 'ES',
      currency: 'EUR',
      extraction: 'catalog_json+json_ld+html',
      defaultRateLimitMs: 1300,
      sampleUrl: 'https://www.sivasdescalzo.com/en/sale/footwear',
      tier: 2,
      protectionProfile: 'Magento/Custom CDN + cookie EUR',
      requiredTuning: ['Accept-Language: en-GB + cookie kraju PL/EU', 'Tempo ≥1400 ms'],
      smokeExpectation: 'HTML 200 + JSON-LD / katalog',
      customsNote: 'UE (ES) — 0% cła',
    },
    {
      id: 'solebox_eu',
      name: 'Solebox (DE -> PL)',
      layer: 'eu_retail',
      country: 'DE',
      currency: 'EUR',
      extraction: 'sfcc_html+json_ld',
      defaultRateLimitMs: 1400,
      sampleUrl: 'https://www.solebox.com/en_EU/c/sale/footwear',
      tier: 2,
      protectionProfile: 'Salesforce Commerce Cloud (SFCC) + cookie en_EU',
      requiredTuning: ['Spójna sesja cookie SFCC + Referer', 'Tempo ≥1500 ms (ochrona przed SFCC 429)'],
      smokeExpectation: 'HTML 200 + SFCC product tiles / JSON-LD',
      customsNote: 'UE (DE) — 0% cła',
    },
    {
      id: 'courir_eu',
      name: 'Courir (FR/EU -> PL)',
      layer: 'eu_retail',
      country: 'FR',
      currency: 'EUR',
      extraction: 'sfcc_json+data_tc_html+json_ld',
      defaultRateLimitMs: 1400,
      sampleUrl: 'https://www.courir.com/en/c/sale/shoes/',
      tier: 2,
      protectionProfile: 'SFCC Demandware + data-tc_vars / locale cookie',
      requiredTuning: ['Accept-Language: en-GB,fr;q=0.8 + cookie sesji SFCC', 'Tempo ≥1500 ms'],
      smokeExpectation: 'HTML 200 + data-tc / JSON-LD',
      customsNote: 'UE (FR) — 0% cła',
    },
    {
      id: 'asos_eu',
      name: 'ASOS (EU -> PL)',
      layer: 'eu_retail',
      country: 'GB',
      currency: 'EUR',
      extraction: 'asos_api_json+json_ld+html',
      defaultRateLimitMs: 1300,
      sampleUrl: 'https://www.asos.com/pl/mezczyzni/wyprzedaz/buty-trampki-i-sneakersy/cat/?cid=1935',
      tier: 2,
      protectionProfile: 'ASOS Catalog API + wymagane parametry kraju/waluty',
      requiredTuning: ['Parametry/nagłówki store=PL, currency=EUR, country=PL', 'Tempo ≥1400 ms'],
      smokeExpectation: 'JSON/HTML 200 z cenami EUR/PLN',
      customsNote: 'UK DDP / magazyn UE — 0 zł dopłat u kuriera',
    },

    // ==================== TIER 3: PLAYWRIGHT / RESIDENTIAL EGRESS / MANUAL FEED (10 sklepów) ====================
    // --- PL Retail Enterprise WAF (3) ---
    {
      id: 'zalando_pl',
      name: 'Zalando PL / Lounge',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'apollo_json+json_ld+html',
      defaultRateLimitMs: 2000,
      sampleUrl: 'https://www.zalando.pl/obuwie-meskie-promocja/nike.jordan.adidas-originals.new-balance.asics.salomon/',
      tier: 3,
      protectionProfile: 'Akamai / ścisły WAF + ściana logowania Zalando Lounge',
      requiredTuning: ['Preferuj oficjalny feed partnerski lub Quick-Flip Bookmarklet', 'Nie automatyzuj logowania ani omijania WAF; przy 403 otwórz circuit breaker'],
      smokeExpectation: 'Częsty 403 z IP datacenter; działa z lokalnej przeglądarki użytkownika',
      customsNote: 'PL krajowy — 0% cła, 0% FX',
    },
    {
      id: 'nike_pl',
      name: 'Nike.com PL (Sale)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'nike_api+next_data+json_ld',
      defaultRateLimitMs: 2000,
      sampleUrl: 'https://www.nike.com/pl/w/wyprzedaz-mezczyzni-buty-3yaepznik1zy7ok',
      tier: 3,
      protectionProfile: 'Akamai Bot Manager + dynamiczny render SPA',
      requiredTuning: ['Playwright dla publicznej strony Sale lub ręczny przegląd z Bookmarkletem', 'Tempo ≥2000 ms, natychmiastowy backoff na 403/429'],
      smokeExpectation: 'Może zwracać 403 z IP chmurowych (datacenter)',
      customsNote: 'PL / UE magazyn Nike — 0% cła',
    },
    {
      id: 'adidas_pl',
      name: 'adidas.pl (Outlet)',
      layer: 'pl_retail',
      country: 'PL',
      currency: 'PLN',
      extraction: 'adidas_plp_json+json_ld+html',
      defaultRateLimitMs: 2000,
      sampleUrl: 'https://www.adidas.pl/mezczyzni-obuwie-outlet',
      tier: 3,
      protectionProfile: 'Akamai Bot Manager na /api/plp i outlet',
      requiredTuning: ['Lokalny skan domowy / Playwright na publicznym outlecie lub Quick-Flip Bookmarklet', 'Brak prób obchodzenia challenge'],
      smokeExpectation: 'Częsty 403 z IP chmurowych (Akamai)',
      customsNote: 'PL / UE magazyn adidas — 0% cła',
    },

    // --- EU/UK Retail Enterprise WAF (4) ---
    {
      id: 'end_clothing_eu',
      name: 'END. Clothing (Sale -> PL)',
      layer: 'eu_retail',
      country: 'GB',
      currency: 'EUR',
      extraction: 'next_data_algolia+json_ld+html',
      defaultRateLimitMs: 1800,
      sampleUrl: 'https://www.endclothing.com/eu/sale/footwear',
      tier: 3,
      protectionProfile: 'Cloudflare WAF + Next.js/Algolia (wrażliwy na IP datacenter)',
      requiredTuning: ['Używaj checkoutu /eu (DDP EUR) oraz lokalnego PC / Playwright', 'Natychmiastowy stop przy Cloudflare challenge'],
      smokeExpectation: 'Z IP datacenter możliwy Cloudflare 403',
      customsNote: 'UK DDP (/eu EUR) — VAT i cło wliczone',
    },
    {
      id: 'footlocker_eu',
      name: 'Foot Locker EU',
      layer: 'eu_retail',
      country: 'EU',
      currency: 'EUR',
      extraction: 'fl_api_json+ssr_html+json_ld',
      defaultRateLimitMs: 2000,
      sampleUrl: 'https://www.footlocker.eu/en/category/sale/shoes.html',
      tier: 3,
      protectionProfile: 'DataDome / Cloudflare ścisły WAF',
      requiredTuning: ['Tylko lokalny przegląd / Bookmarklet lub zgodny z ToS render przeglądarkowy', 'Nigdy nie ponawiaj po blokadzie DataDome'],
      smokeExpectation: 'Blokada DataDome z IP serwerowych',
      customsNote: 'UE — 0% cła',
    },
    {
      id: 'footpatrol_uk',
      name: 'Footpatrol (UK -> PL)',
      layer: 'eu_retail',
      country: 'GB',
      currency: 'GBP',
      extraction: 'jd_mesh_json+json_ld+html',
      defaultRateLimitMs: 1800,
      sampleUrl: 'https://www.footpatrol.com/sale/footwear/',
      tier: 3,
      protectionProfile: 'JD Mesh WAF (Akamai/Cloudflare) + import UK DDU',
      requiredTuning: ['Weryfikuj Landed Cost UK DDU (+23% VAT + cło >150 EUR + DHL)', 'Skanuj wyłącznie przy wysokim spreadzie (≥300 zł)'],
      smokeExpectation: 'Wrażliwy na IP datacenter (403/WAF)',
      customsNote: 'UK DDU (GBP) — dolicz VAT 23%, cło >150 EUR i agencję DHL!',
    },
    {
      id: 'size_uk',
      name: 'size? (UK -> PL)',
      layer: 'eu_retail',
      country: 'GB',
      currency: 'GBP',
      extraction: 'jd_mesh_json+json_ld+html',
      defaultRateLimitMs: 1800,
      sampleUrl: 'https://www.size.co.uk/sale/footwear/',
      tier: 3,
      protectionProfile: 'JD Mesh WAF (Akamai/Cloudflare) + import UK DDU',
      requiredTuning: ['Weryfikuj Landed Cost UK DDU przed zakupem', 'Używaj lokalnego egressu lub Quick-Flip Bookmarkletu'],
      smokeExpectation: 'Wrażliwy na IP datacenter (403/WAF)',
      customsNote: 'UK DDU (GBP) — dolicz VAT 23%, cło >150 EUR i agencję DHL!',
    },

    // --- PL Secondary Marketplaces (3) ---
    {
      id: 'vinted_pl',
      name: 'Vinted.pl (Resale)',
      layer: 'pl_resale',
      country: 'PL',
      currency: 'PLN',
      extraction: 'vinted_api_json+html',
      defaultRateLimitMs: 2200,
      sampleUrl: 'https://www.vinted.pl/api/v2/catalog/items?search_text=nike+dunk&status_ids[]=6&status_ids[]=1&order=newest_first&per_page=40',
      tier: 3,
      protectionProfile: 'Cloudflare + wymóg świeżego session cookie + ścisły limit zapytań/IP',
      requiredTuning: ['Preferuj lokalny tryb (`vinted_live_helper.py` / Quick-Flip Bookmarklet)', 'Obowiązkowy filtr Anti-Fake + tempo ≥2200 ms'],
      smokeExpectation: 'HTTP 401/403 bez ważnej sesji przeglądarkowej',
      customsNote: 'Rynek wtórny PL — uwaga na Anti-Fake i prowizję kupującego',
    },
    {
      id: 'olx_pl',
      name: 'OLX.pl (Ogłoszenia)',
      layer: 'pl_resale',
      country: 'PL',
      currency: 'PLN',
      extraction: 'olx_api+prerendered_json+json_ld+html',
      defaultRateLimitMs: 1800,
      sampleUrl: 'https://www.olx.pl/moda/buty/q-sneakersy/?search%5Border%5D=created_at:desc&search%5Bfilter_enum_state%5D%5B0%5D=new',
      tier: 3,
      protectionProfile: 'Cloudflare / WAF wrażliwy na IP chmurowe',
      requiredTuning: ['Lokalny skan (`run_local.py`) lub Quick-Flip Bookmarklet', 'Obowiązkowy filtr Anti-Fake i weryfikacja zdjęć metki'],
      smokeExpectation: 'Częsty 403 z IP GitHub Actions / datacenter',
      customsNote: 'Rynek wtórny PL — 0% cła, uwaga na Anti-Fake',
    },
    {
      id: 'allegro_lokalnie_pl',
      name: 'Allegro Lokalnie',
      layer: 'pl_resale',
      country: 'PL',
      currency: 'PLN',
      extraction: 'json_ld+next_json+html',
      defaultRateLimitMs: 2000,
      sampleUrl: 'https://allegrolokalnie.pl/oferty/obuwie?stan=nowe&sort=startingTime-desc',
      tier: 3,
      protectionProfile: 'DataDome WAF (ścisła ochrona zapytań automatycznych)',
      requiredTuning: ['Używaj oficjalnego Allegro REST API (tam gdzie dostępne) lub ręcznego Bookmarkletu', 'Nigdy nie omijaj DataDome CAPTCHA'],
      smokeExpectation: 'Blokada DataDome na datacenter HTTP',
      customsNote: 'Rynek wtórny PL — 0% cła, prowizja 7,9% przy odsprzedaży',
    },
  ];

  const MASTER_BY_ID = new Map(MASTER_43_STORE_CATALOG.map((s) => [s.id, s]));

  const WAF_CHALLENGE_MARKERS = [
    { name: 'Cloudflare Challenge', pattern: /cf-challenge|just a moment\.\.\.|attention required!\s*\|\s*cloudflare|challenges\.cloudflare\.com/i },
    { name: 'DataDome', pattern: /datadome|geo\.captcha-delivery\.com/i },
    { name: 'PerimeterX / HUMAN', pattern: /px-captcha|perimeterx|_pxhd/i },
    { name: 'Akamai Bot Manager', pattern: /akam\/|access denied.*reference\s*#|edgesuite.*access denied/i },
    { name: 'CAPTCHA Gate', pattern: /g-recaptcha|h-captcha|turnstile|verify you are human/i },
  ];

  /**
   * Maskuje login/hasło w ewentualnym adresie proxy (nigdy nie drukujemy sekretów w logach).
   */
  function redactProxyUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return '';
    const trimmed = rawUrl.trim();
    if (!trimmed) return '';
    const schemeMatch = trimmed.match(/^(https?|socks[45]h?):\/\//i);
    if (!schemeMatch) return '<redacted-proxy-url>';
    try {
      const u = new URL(trimmed);
      const safeHost = /^[a-z0-9.-]+$|^\[[0-9a-f:]+\]$/i.test(u.hostname);
      const leakedAtElsewhere = (u.hash || '').includes('@') || (u.search || '').includes('@') || (u.pathname || '').includes('@');
      if (safeHost && !leakedAtElsewhere) {
        const auth = u.username || u.password ? '***:***@' : '';
        const port = u.port ? `:${u.port}` : '';
        return `${u.protocol}//${auth}${u.hostname}${port}`;
      }
    } catch {
      // Fall through to fail-closed manual authority extraction below
    }
    const afterScheme = trimmed.slice(schemeMatch[0].length);
    const atIdx = afterScheme.lastIndexOf('@');
    if (atIdx >= 0) {
      const hostRaw = afterScheme.slice(atIdx + 1).split(/[/?#]/)[0].trim();
      const hostMatch = hostRaw.match(/^([a-z0-9.-]+|\[[0-9a-f:]+\])(?::(\d{1,5}))?$/i);
      if (hostMatch) {
        const port = hostMatch[2] ? `:${hostMatch[2]}` : '';
        return `${schemeMatch[1].toLowerCase()}://***:***@${hostMatch[1]}${port}`;
      }
    }
    return '<redacted-proxy-url>';
  }

  /**
   * Sprawdza, czy URL nadaje się do bezpiecznego live smoke probe (wymusza HTTPS i blokuje
   * adresy loopback / prywatne RFC1918 / link-local / metadata 169.254.169.254 — ochrona anty-SSRF).
   */
  function isSafePublicProbeUrl(urlStr) {
    try {
      const u = new URL(String(urlStr || '').trim());
      if (u.protocol !== 'https:') return { ok: false, reason: 'Live probe requires HTTPS URL' };
      const host = u.hostname.toLowerCase().replace(/^\[|\]$/g, '');
      if (!host) return { ok: false, reason: 'Empty hostname' };
      if (
        host === 'localhost' ||
        host.endsWith('.localhost') ||
        host.endsWith('.local') ||
        host.endsWith('.internal') ||
        host === '0.0.0.0' ||
        host === '::' ||
        host === '::1' ||
        /^::ffff:(127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|0\.)/i.test(host) ||
        /^fe[89ab][0-9a-f]:/i.test(host) ||
        /^f[cd][0-9a-f]{2}:/i.test(host)
      ) {
        return { ok: false, reason: `Private/loopback host blocked: ${host}` };
      }
      const ipv4 = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
      if (ipv4) {
        const [a, b] = [Number(ipv4[1]), Number(ipv4[2])];
        if (
          a === 0 ||
          a === 10 ||
          a === 127 ||
          (a === 169 && b === 254) ||
          (a === 172 && b >= 16 && b <= 31) ||
          (a === 192 && b === 168) ||
          (a === 100 && b >= 64 && b <= 127)
        ) {
          return { ok: false, reason: `Private IPv4 host blocked: ${host}` };
        }
      }
      return { ok: true, url: u.href };
    } catch {
      return { ok: false, reason: 'Invalid URL' };
    }
  }

  /**
   * Heurystyczny klasyfikator dla nowych sklepów spoza bazy 43 (np. przyszła Fala 10+).
   */
  function inferTierForUnknownStore(store) {
    const ext = String(store && store.extraction || '').toLowerCase();
    const layer = String(store && store.layer || '').toLowerCase();
    if (layer === 'pl_resale' || /vinted_api|nike_api|adidas_plp|jd_mesh|apollo_json|fl_api/.test(ext)) {
      return {
        tier: 3,
        protectionProfile: 'Heurystyka: rynek wtórny lub ciężki WAF/API',
        requiredTuning: ['Wymaga testu smoke i ewentualnego trybu lokalnego/Playwright'],
      };
    }
    if (/shopify_json/.test(ext) || (/json_ld/.test(ext) && !/sfcc|nuxt|mig_json|answear|algolia|angular/.test(ext))) {
      return {
        tier: 1,
        protectionProfile: 'Heurystyka: Shopify JSON lub czysty SSR + JSON-LD',
        requiredTuning: ['Standardowy GET + limit ≥1100 ms'],
      };
    }
    return {
      tier: 2,
      protectionProfile: 'Heurystyka: SSR z wymaganym strojeniem nagłówków/ciasteczek',
      requiredTuning: ['Spójny Accept-Language + cookie regionu + limit ≥1300 ms'],
    };
  }

  /**
   * Klasyfikuje pojedynczy sklep do Tier 1 / Tier 2 / Tier 3 z pełnymi metadanymi rollout.
   */
  function classifyStore(storeInput) {
    const raw = storeInput && typeof storeInput === 'object' ? storeInput : {};
    const id = String(raw.id || '').trim();
    const known = MASTER_BY_ID.get(id);

    if (known) {
      const urls = Array.isArray(raw.urls) && raw.urls.length ? raw.urls : [known.sampleUrl];
      const rateLimitMs = Number.isFinite(Number(raw.rateLimitMs)) && Number(raw.rateLimitMs) > 0
        ? Number(raw.rateLimitMs)
        : known.defaultRateLimitMs;
      const tierDef = TIER_DEFINITIONS[known.tier];
      return {
        id: known.id,
        name: raw.name || known.name,
        layer: raw.layer || known.layer,
        country: raw.country || known.country,
        currency: raw.currency || known.currency,
        extraction: raw.extraction || known.extraction,
        enabled: raw.enabled !== undefined ? Boolean(raw.enabled) : true,
        rateLimitMs,
        urls,
        tier: known.tier,
        tierCode: tierDef.code,
        tierLabel: tierDef.shortLabel,
        protectionProfile: known.protectionProfile,
        recommendedTransport: tierDef.recommendedTransport,
        requiredTuning: [...known.requiredTuning],
        smokeExpectation: known.smokeExpectation,
        customsNote: known.customsNote,
        minRecommendedRateLimitMs: tierDef.minRateLimitMs,
        requiresPlaywright: tierDef.requiresPlaywright,
        requiresProxy: tierDef.requiresProxy,
        configuredInLocalJson: Boolean(raw._configuredInLocalJson),
        catalogMatched: true,
      };
    }

    const inferred = inferTierForUnknownStore(raw);
    const tierDef = TIER_DEFINITIONS[inferred.tier];
    return {
      id: id || 'unknown_store',
      name: raw.name || id || 'Unknown Store',
      layer: raw.layer || 'eu_retail',
      country: raw.country || 'EU',
      currency: raw.currency || 'EUR',
      extraction: raw.extraction || 'html',
      enabled: raw.enabled !== undefined ? Boolean(raw.enabled) : true,
      rateLimitMs: Number(raw.rateLimitMs) || tierDef.minRateLimitMs,
      urls: Array.isArray(raw.urls) ? raw.urls : [],
      tier: inferred.tier,
      tierCode: tierDef.code,
      tierLabel: tierDef.shortLabel,
      protectionProfile: inferred.protectionProfile,
      recommendedTransport: tierDef.recommendedTransport,
      requiredTuning: inferred.requiredTuning,
      smokeExpectation: 'HTML/JSON 200',
      customsNote: raw.country === 'GB' ? 'Sprawdź UK DDU vs DDP' : 'UE/PL',
      minRecommendedRateLimitMs: tierDef.minRateLimitMs,
      requiresPlaywright: tierDef.requiresPlaywright,
      requiresProxy: tierDef.requiresProxy,
      configuredInLocalJson: Boolean(raw._configuredInLocalJson),
      catalogMatched: false,
    };
  }

  /**
   * Parsuje filtr tierów (np. "1", "1,2", [1], "all").
   */
  function parseTierFilter(raw) {
    if (raw === null || raw === undefined || raw === '' || String(raw).toLowerCase() === 'all') {
      return new Set([1, 2, 3]);
    }
    const list = Array.isArray(raw) ? raw : String(raw).split(',');
    const out = new Set();
    for (const item of list) {
      const n = Number(String(item).trim().replace(/^tier[_-]?/i, ''));
      if (n === 1 || n === 2 || n === 3) out.add(n);
    }
    return out.size ? out : new Set([1, 2, 3]);
  }

  /**
   * Ładuje macierz sklepów z `config/stores.json` i/lub pełnego katalogu 43 sklepów.
   *
   * Tryby `source`:
   *   - `'merged'` (domyślny): łączy lokalny `config/stores.json` z pełnym katalogiem 43 sklepów,
   *     oznaczając `configuredInLocalJson: true/false` (na `ag-resell-master` wszystkie 43 mają `true`).
   *   - `'config'`: wyłącznie sklepy z podanego pliku `config/stores.json`.
   *   - `'catalog'`: wyłącznie wbudowany katalog 43 sklepów.
   */
  function loadRolloutMatrix({
    configPath = null,
    configObj = null,
    source = 'merged',
    tiers = 'all',
    layers = null,
    countries = null,
    onlyEnabled = false,
  } = {}) {
    let localStores = [];
    if (configObj && Array.isArray(configObj.stores)) {
      localStores = configObj.stores;
    } else if (source !== 'catalog' && fs && configPath && fs.existsSync(configPath)) {
      const parsed = JSON.parse(fs.readFileSync(configPath, 'utf8'));
      if (parsed && Array.isArray(parsed.stores)) localStores = parsed.stores;
    }

    const localById = new Map();
    for (const s of localStores) {
      if (s && s.id) localById.set(s.id, { ...s, _configuredInLocalJson: true });
    }

    const combined = [];
    if (source === 'config') {
      for (const s of localStores) combined.push(classifyStore({ ...s, _configuredInLocalJson: true }));
    } else if (source === 'catalog') {
      for (const s of MASTER_43_STORE_CATALOG) {
        const local = localById.get(s.id);
        combined.push(classifyStore(local ? local : { ...s, _configuredInLocalJson: false }));
      }
    } else {
      // merged: najpierw wszystkie 43 z katalogu (z nadpisaniem lokalnymi parametrami), potem ewentualne nowe ID z config
      const seen = new Set();
      for (const s of MASTER_43_STORE_CATALOG) {
        const local = localById.get(s.id);
        combined.push(classifyStore(local ? local : { ...s, _configuredInLocalJson: false }));
        seen.add(s.id);
      }
      for (const s of localStores) {
        if (s && s.id && !seen.has(s.id)) {
          combined.push(classifyStore({ ...s, _configuredInLocalJson: true }));
          seen.add(s.id);
        }
      }
    }

    const tierSet = parseTierFilter(tiers);
    const layerSet = layers
      ? new Set((Array.isArray(layers) ? layers : String(layers).split(',')).map((x) => x.trim()).filter(Boolean))
      : null;
    const countrySet = countries
      ? new Set((Array.isArray(countries) ? countries : String(countries).split(',')).map((x) => x.trim().toUpperCase()).filter(Boolean))
      : null;

    const filtered = combined.filter((s) => {
      if (!tierSet.has(s.tier)) return false;
      if (onlyEnabled && !s.enabled) return false;
      if (layerSet && !layerSet.has(s.layer)) return false;
      if (countrySet && !countrySet.has(String(s.country || '').toUpperCase())) return false;
      return true;
    });

    const summary = {
      totalCatalogStores: MASTER_43_STORE_CATALOG.length,
      totalInMatrix: combined.length,
      localConfigStoresCount: localStores.length,
      selectedCount: filtered.length,
      byTier: {
        1: combined.filter((s) => s.tier === 1).length,
        2: combined.filter((s) => s.tier === 2).length,
        3: combined.filter((s) => s.tier === 3).length,
      },
      selectedByTier: {
        1: filtered.filter((s) => s.tier === 1).length,
        2: filtered.filter((s) => s.tier === 2).length,
        3: filtered.filter((s) => s.tier === 3).length,
      },
      byLayer: {
        pl_retail: combined.filter((s) => s.layer === 'pl_retail').length,
        eu_retail: combined.filter((s) => s.layer === 'eu_retail').length,
        pl_resale: combined.filter((s) => s.layer === 'pl_resale').length,
      },
    };

    return {
      source,
      tiersFilter: [...tierSet].sort(),
      summary,
      stores: filtered,
      allStores: combined,
    };
  }

  /**
   * Buduje gotową jednowierszową komendę uruchomienia skanera dla wybranej listy sklepów.
   */
  function buildRunnerCommand(stores, {
    outputPath = 'data/multistore_deals.json',
    healthPath = 'data/store_health.json',
    excludeRisky = false,
  } = {}) {
    const ids = (stores || [])
      .map((s) => String(typeof s === 'string' ? s : (s && s.id) || '').trim())
      .filter((id) => /^[a-z0-9_]+$/i.test(id));
    if (!ids.length) return '';
    const safeOut = String(outputPath || 'data/multistore_deals.json').replace(/[^a-zA-Z0-9._/\-]/g, '');
    const safeHealth = String(healthPath || 'data/store_health.json').replace(/[^a-zA-Z0-9._/\-]/g, '');
    const extra = excludeRisky ? ' --exclude-risky' : '';
    return `python3 -m scrapers.runner --stores ${ids.join(',')} --output ${safeOut} --health ${safeHealth}${extra}`;
  }

  /**
   * Klasyfikuje odpowiedź HTTP pojedynczego zapytania smoke (wykrywa JSON, JSON-LD, 429, 403/WAF/CAPTCHA).
   * Nigdy nie podejmuje prób obchodzenia CAPTCHA ani blokad — natychmiast raportuje i zaleca bezpieczny backoff.
   */
  function classifyProbeResponse({ status = 0, headers = {}, body = '', latencyMs = 0, error = null, currentTier = 1 } = {}) {
    const text = String(body || '');
    const lowHeaders = {};
    for (const [k, v] of Object.entries(headers || {})) {
      lowHeaders[String(k).toLowerCase()] = String(v);
    }

    if (error) {
      const msg = String(error.message || error);
      const isTimeout = /timeout|abort|etimedout/i.test(msg);
      return {
        ok: false,
        verdict: isTimeout ? 'FAIL_TIMEOUT' : 'FAIL_NETWORK',
        httpStatus: 0,
        latencyMs: Math.round(latencyMs),
        wafDetected: null,
        suggestedTier: currentTier,
        recommendationPl: isTimeout
          ? 'Przekroczono timeout — sprawdź łączność lub zwiększ SCRAPER_TIMEOUT_SEC.'
          : `Błąd sieciowy (${msg.slice(0, 80)}) — sprawdź DNS/połączenie.`,
      };
    }

    // Sprawdź znane sygnatury WAF / CAPTCHA (w pierwszych 64 KiB)
    let wafDetected = null;
    if (lowHeaders['x-datadome'] || /datadome/i.test(lowHeaders['set-cookie'] || '')) {
      wafDetected = 'DataDome';
    } else if (lowHeaders['cf-mitigated']) {
      wafDetected = 'Cloudflare Challenge';
    }
    if (!wafDetected && text.length <= 65536) {
      for (const m of WAF_CHALLENGE_MARKERS) {
        if (m.pattern.test(text) && !/application\/ld\+json/i.test(text)) {
          wafDetected = m.name;
          break;
        }
      }
    }

    if (status === 429) {
      return {
        ok: false,
        verdict: 'WARN_RATE_LIMITED',
        retryAfter: String(lowHeaders['retry-after'] || '').slice(0, 40),
        httpStatus: 429,
        latencyMs: Math.round(latencyMs),
        wafDetected: wafDetected || 'Rate Limit (429)',
        suggestedTier: Math.max(currentTier, 2),
        recommendationPl: 'HTTP 429 Too Many Requests — zwiększ rateLimitMs (min. 2x) i respektuj Retry-After.',
      };
    }

    if (status === 401 || status === 403 || wafDetected) {
      return {
        ok: false,
        verdict: 'BLOCKED_WAF_CHALLENGE',
        httpStatus: status,
        latencyMs: Math.round(latencyMs),
        wafDetected: wafDetected || `HTTP ${status} Access Denied`,
        suggestedTier: 3,
        recommendationPl: `Wykryto barierę (${wafDetected || `HTTP ${status}`}) — ZATRZYMANO bez ponowień (ZERO obchodzenia WAF/CAPTCHA). Przenieś do Tier 3 / oficjalnego feedu / Bookmarkletu.`,
      };
    }

    if (status >= 500) {
      return {
        ok: false,
        verdict: 'FAIL_HTTP_5XX',
        httpStatus: status,
        latencyMs: Math.round(latencyMs),
        wafDetected: null,
        suggestedTier: currentTier,
        recommendationPl: `Błąd serwera sklepu (HTTP ${status}) — tymczasowa awaria, ponów w kolejnym oknie.`,
      };
    }

    if (status >= 200 && status < 300) {
      const ct = lowHeaders['content-type'] || '';
      const trimmed = text.trim();
      if (/application\/json/i.test(ct) || trimmed.startsWith('{') || trimmed.startsWith('[')) {
        try {
          const parsed = JSON.parse(trimmed);
          const itemCount = Array.isArray(parsed)
            ? parsed.length
            : (Array.isArray(parsed.products) ? parsed.products.length : (Array.isArray(parsed.items) ? parsed.items.length : Object.keys(parsed).length));
          return {
            ok: true,
            verdict: 'PASS_DIRECT_JSON',
            httpStatus: status,
            latencyMs: Math.round(latencyMs),
            wafDetected: null,
            structuredItemsHint: itemCount,
            suggestedTier: 1,
            recommendationPl: `Bezpośredni JSON 200 OK (~${itemCount} pozycji) — idealny kandydat Tier 1.`,
          };
        } catch {
          // Niepoprawny JSON, spadnij do sprawdzenia HTML
        }
      }

      const hasJsonLd = /<script[^>]+application\/ld\+json/i.test(text);
      const hasSsrData = /__NEXT_DATA__|__NUXT__|data-product|data-tc_vars|algolia/i.test(text);
      if (hasJsonLd || hasSsrData) {
        return {
          ok: true,
          verdict: 'PASS_DIRECT_HTML_JSONLD',
          httpStatus: status,
          latencyMs: Math.round(latencyMs),
          wafDetected: null,
          structuredItemsHint: hasJsonLd ? 1 : 0,
          suggestedTier: currentTier === 3 ? 2 : currentTier,
          recommendationPl: `HTML 200 OK ze strukturalnymi danymi (${hasJsonLd ? 'JSON-LD' : 'SSR JSON'}) — gotowy do stabilnego skanowania.`,
        };
      }

      return {
        ok: true,
        verdict: 'PASS_HTML_ONLY',
        httpStatus: status,
        latencyMs: Math.round(latencyMs),
        wafDetected: null,
        suggestedTier: Math.max(currentTier, 2),
        recommendationPl: 'HTML 200 OK bez JSON-LD/SSR payloadu — zweryfikuj selektory lub czy strona wymaga JS.',
      };
    }

    return {
      ok: false,
      verdict: `FAIL_HTTP_${status}`,
      httpStatus: status,
      latencyMs: Math.round(latencyMs),
      wafDetected: null,
      suggestedTier: currentTier,
      recommendationPl: `Nieoczekiwany status HTTP ${status} — zweryfikuj URL wyprzedaży.`,
    };
  }

  /**
   * Waliduje pojedynczy sklep w bezpiecznym trybie `--dry-run` (ZERO ruchu sieciowego).
   */
  function evaluateStoreDryRun(store, env = {}) {
    const warnings = [];
    const primaryUrl = store.urls && store.urls[0] ? store.urls[0] : '';
    let urlValid = false;
    try {
      const parsed = new URL(primaryUrl);
      urlValid = parsed.protocol === 'https:' || parsed.protocol === 'http:';
      if (parsed.protocol !== 'https:') warnings.push('URL nie używa HTTPS');
    } catch {
      warnings.push('Brak poprawnego adresu URL');
    }

    if (store.rateLimitMs < store.minRecommendedRateLimitMs) {
      warnings.push(`rateLimitMs (${store.rateLimitMs} ms) poniżej zalecanego minimum dla Tier ${store.tier} (${store.minRecommendedRateLimitMs} ms)`);
    }

    const rawProxyEnv = env && (
      env.PROXY_URL || env.RESIDENTIAL_PROXY_URL || env.HTTPS_PROXY ||
      env.HTTP_PROXY || env.ALL_PROXY || env.https_proxy || env.http_proxy || ''
    );
    const hasProxyEnv = Boolean(rawProxyEnv);
    const hasPlaywrightEnv = Boolean(env && String(env.PLAYWRIGHT_ENABLED || '').toLowerCase() === 'true');

    let readiness = 'READY_DAY_1';
    if (!urlValid) {
      readiness = 'CONFIG_ERROR';
    } else if (store.tier === 1) {
      readiness = warnings.length ? 'READY_WITH_WARNINGS' : 'READY_DAY_1';
    } else if (store.tier === 2) {
      readiness = 'NEEDS_HEADER_TUNING';
    } else {
      readiness = (hasProxyEnv || hasPlaywrightEnv) ? 'TIER3_CONFIGURED' : 'NEEDS_TIER3_OR_MANUAL';
    }

    return {
      id: store.id,
      name: store.name,
      layer: store.layer,
      country: store.country,
      currency: store.currency,
      tier: store.tier,
      tierLabel: store.tierLabel,
      extraction: store.extraction,
      primaryUrl,
      rateLimitMs: store.rateLimitMs,
      configuredInLocalJson: store.configuredInLocalJson,
      urlValid,
      readiness,
      warnings,
      protectionProfile: store.protectionProfile,
      requiredTuning: store.requiredTuning,
      customsNote: store.customsNote,
      probe: null,
    };
  }

  async function readResponseBodyCapped(resp, maxBytes = 65536) {
    if (!resp) return '';
    if (resp.body && typeof resp.body.getReader === 'function') {
      const reader = resp.body.getReader();
      const decoder = typeof TextDecoder !== 'undefined' ? new TextDecoder('utf-8', { fatal: false }) : null;
      const chunks = [];
      let received = 0;
      try {
        while (received < maxBytes) {
          const { done, value } = await reader.read();
          if (done) break;
          if (value && value.byteLength) {
            const remaining = maxBytes - received;
            const slice = value.byteLength > remaining ? value.subarray(0, remaining) : value;
            chunks.push(decoder ? decoder.decode(slice, { stream: true }) : Buffer.from(slice).toString('utf8'));
            received += slice.byteLength;
            if (received >= maxBytes) {
              try { await reader.cancel(); } catch { /* ignore */ }
              break;
            }
          }
        }
        if (decoder) chunks.push(decoder.decode());
        return chunks.join('').slice(0, maxBytes);
      } catch {
        try { await reader.cancel(); } catch { /* ignore */ }
        return chunks.join('').slice(0, maxBytes);
      }
    }
    if (typeof resp.text === 'function') {
      const txt = await resp.text();
      return String(txt || '').slice(0, maxBytes);
    }
    return '';
  }

  /**
   * Uruchamia diagnostykę smoke dla wybranej macierzy sklepów:
   *   - `dryRun: true` (DOMYŚLNIE): 0 zapytań sieciowych, walidacja konfiguracji + plan rollout + komenda Tier 1.
   *   - `dryRun: false` (`--live`): 1 grzeczne zapytanie `GET` na sklep (z obsługą `fetchFn` do testów jednostkowych).
   */
  async function runSmokeDiagnostics({
    configPath = null,
    configObj = null,
    source = 'merged',
    tiers = 'all',
    layers = null,
    countries = null,
    onlyEnabled = false,
    dryRun = true,
    timeoutMs = 12000,
    concurrency = 3,
    env = {},
    fetchFn = typeof fetch === 'function' ? fetch : null,
  } = {}) {
    const matrix = loadRolloutMatrix({ configPath, configObj, source, tiers, layers, countries, onlyEnabled });
    const safeEnv = env && typeof env === 'object' ? env : {};
    const safeConc = Math.max(1, Math.min(5, Math.floor(Number(concurrency) || 3)));
    const results = [];

    if (dryRun) {
      for (const store of matrix.stores) {
        results.push(evaluateStoreDryRun(store, safeEnv));
      }
    } else {
      if (typeof fetchFn !== 'function') {
        throw new Error('Brak funkcji fetch do wykonania live smoke probe (użyj --dry-run lub Node.js 18+).');
      }
      // Wykonuj w małych paczkach `safeConc`, po 1 grzecznym zapytaniu na sklep (z ochroną anty-SSRF i limitem 64 KiB)
      // Never send Shopify catalog probes concurrently. Stop this group on a rate limit.
      let shopifyLimited = false, previousCatalog = 0;
      const catalog = s => /\/products\.json(?:\?|$)/i.test(s.urls?.[0] || '');
      for (let i = 0; i < matrix.stores.length;) {
        const batch = [matrix.stores[i++]];
        if (catalog(batch[0])) {
          if (shopifyLimited) {
            results.push({...evaluateStoreDryRun(batch[0], safeEnv), readiness:'SKIPPED_SHOPIFY_429'});
            continue;
          }
          if (previousCatalog) {
            const gap = Math.max(3000, batch[0].rateLimitMs || 0) - (Date.now() - previousCatalog);
            if (gap > 0) await new Promise(resolve => setTimeout(resolve, gap));
          }
          previousCatalog = Date.now();
        } else {
          while (i < matrix.stores.length && batch.length < safeConc && !catalog(matrix.stores[i])) batch.push(matrix.stores[i++]);
        }
        const batchRes = await Promise.all(batch.map(async (store) => {
          const base = evaluateStoreDryRun(store, safeEnv);
          const safety = isSafePublicProbeUrl(base.primaryUrl);
          if (!base.urlValid || !safety.ok) {
            base.probe = classifyProbeResponse({
              error: new Error(safety.reason || 'Invalid URL'),
              currentTier: store.tier,
            });
            base.readiness = base.probe.verdict;
            return base;
          }
          const isJsonTarget = /products\.json|\/api\//i.test(base.primaryUrl);
          const headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36',
            Accept: isJsonTarget ? 'application/json, text/plain, */*' : 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': store.country === 'PL' ? 'pl-PL,pl;q=0.9,en-US;q=0.8' : 'en-GB,en;q=0.9,pl-PL;q=0.7',
          };
          const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
          const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
          const t0 = Date.now();
          try {
            let currentUrl = safety.url;
            let resp = null;
            let hdrObj = {};
            const MAX_REDIRECTS = 3;
            for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
              resp = await fetchFn(currentUrl, {
                method: 'GET',
                headers,
                redirect: 'manual',
                signal: controller ? controller.signal : undefined,
              });
              hdrObj = {};
              if (resp && resp.headers && typeof resp.headers.forEach === 'function') {
                resp.headers.forEach((v, k) => { hdrObj[String(k).toLowerCase()] = v; });
              } else if (resp && resp.headers && typeof resp.headers === 'object') {
                for (const [k, v] of Object.entries(resp.headers)) {
                  hdrObj[String(k).toLowerCase()] = v;
                }
              }
              const statusCode = Number(resp && resp.status ? resp.status : 0);
              if ([301, 302, 303, 307, 308].includes(statusCode) && hdrObj.location && hop < MAX_REDIRECTS) {
                const nextUrl = new URL(String(hdrObj.location), currentUrl).href;
                const hopSafety = isSafePublicProbeUrl(nextUrl);
                if (!hopSafety.ok) {
                  throw new Error(`Redirect target blocked: ${hopSafety.reason}`);
                }
                currentUrl = hopSafety.url;
                continue;
              }
              break;
            }
            const latencyMs = Date.now() - t0;
            const body = await readResponseBodyCapped(resp, 65536);
            base.probe = classifyProbeResponse({
              status: Number(resp && resp.status ? resp.status : 0),
              headers: hdrObj,
              body,
              latencyMs,
              currentTier: store.tier,
            });
            base.readiness = base.probe.ok ? 'LIVE_SMOKE_PASS' : base.probe.verdict;
          } catch (err) {
            base.probe = classifyProbeResponse({
              error: err,
              latencyMs: Date.now() - t0,
              currentTier: store.tier,
            });
            base.readiness = base.probe.verdict;
          } finally {
            if (timer) clearTimeout(timer);
          }
          return base;
        }));
        if (catalog(batch[0]) && batchRes[0].probe?.httpStatus === 429) shopifyLimited = true;
        results.push(...batchRes);
      }
    }

    const tier1All = matrix.allStores.filter((s) => s.tier === 1);
    const tier1Local = tier1All.filter((s) => s.configuredInLocalJson && s.enabled);
    const selectedLocal = matrix.stores.filter((s) => s.configuredInLocalJson && s.enabled);

    const estimatedSequentialSec = Math.round(
      matrix.stores.reduce((sum, s) => sum + ((s.rateLimitMs || 1200) * 2.2) / 1000, 0)
    );

    const probeStats = dryRun
      ? null
      : {
          skipped: results.filter(r => r.readiness === 'SKIPPED_SHOPIFY_429').length,
          passed: results.filter((r) => r.probe && r.probe.ok).length,
          blockedWaf: results.filter((r) => r.probe && r.probe.verdict === 'BLOCKED_WAF_CHALLENGE').length,
          rateLimited: results.filter((r) => r.probe && r.probe.verdict === 'WARN_RATE_LIMITED').length,
          failed: results.filter((r) => r.probe && !r.probe.ok && r.probe.verdict !== 'BLOCKED_WAF_CHALLENGE' && r.probe.verdict !== 'WARN_RATE_LIMITED').length,
          reclassificationHints: results
            .filter((r) => r.probe && r.probe.suggestedTier !== r.tier)
            .map((r) => ({ id: r.id, fromTier: r.tier, suggestedTier: r.probe.suggestedTier, verdict: r.probe.verdict })),
        };

    const proxyEnvVal =
      safeEnv.PROXY_URL ||
      safeEnv.RESIDENTIAL_PROXY_URL ||
      safeEnv.HTTPS_PROXY ||
      safeEnv.HTTP_PROXY ||
      safeEnv.ALL_PROXY ||
      safeEnv.https_proxy ||
      safeEnv.http_proxy ||
      '';
    const proxyConfigured = Boolean(proxyEnvVal);
    const proxyPreview = proxyConfigured ? redactProxyUrl(proxyEnvVal) : null;

    return {
      generatedAt: new Date().toISOString(),
      mode: dryRun ? 'dry-run' : 'live-smoke',
      source: matrix.source,
      tiersFilter: matrix.tiersFilter,
      summary: {
        ...matrix.summary,
        warningsCount: results.reduce((s, r) => s + r.warnings.length, 0),
        estimatedSequentialScanSec: estimatedSequentialSec,
        proxyConfigured,
        proxyRedacted: proxyPreview,
        playwrightEnabled: String(safeEnv.PLAYWRIGHT_ENABLED || '').toLowerCase() === 'true',
      },
      probeStats,
      commands: {
        selectedAllStoresCsv: matrix.stores.map((s) => s.id).join(','),
        selectedAllCommand: buildRunnerCommand(matrix.stores),
        selectedLocalCommand: buildRunnerCommand(selectedLocal),
        tier1MasterCsv: tier1All.map((s) => s.id).join(','),
        tier1MasterCommand: buildRunnerCommand(tier1All),
        tier1LocalCommand: buildRunnerCommand(tier1Local),
      },
      tierDefinitions: TIER_DEFINITIONS,
      results,
    };
  }

  /**
   * Renderuje czytelny raport Markdown (GFM) z macierzą wszystkich sklepów i komendą 1-click Tier 1.
   */
  function formatMatrixMarkdown(report) {
    const s = report.summary;
    const lines = [
      `# 🛡️ Perełki Anti-Bot Rollout Matrix & Store Smoke Diagnostics (${report.mode})`,
      '',
      `> Katalog master: **${s.totalCatalogStores} sklepów** (Tier 1: **${s.byTier[1]}** | Tier 2: **${s.byTier[2]}** | Tier 3: **${s.byTier[3]}**) • Wybrane: **${s.selectedCount}** • Lokalny \`stores.json\`: **${s.localConfigStoresCount}** • Szac. czas skanu: **~${s.estimatedSequentialScanSec} s**`,
      '',
      '## 🚀 Jedno polecenie na natychmiastowy start (Tier 1 — Direct HTTP/JSON-LD)',
      '',
      '```bash',
      report.commands.tier1MasterCommand || '# Brak sklepów Tier 1 w filtrze',
      '```',
      '',
    ];

    if (report.probeStats) {
      const p = report.probeStats;
      lines.push(
        `> **Wynik Live Smoke:** ✅ PASS: **${p.passed}** | 🛡️ WAF/403 (stop bez obchodzenia): **${p.blockedWaf}** | ⏱️ 429: **${p.rateLimited}** | ❌ Błędy sieci/5xx: **${p.failed}**`,
        ''
      );
    }

    for (const tierNum of [1, 2, 3]) {
      const group = report.results.filter((r) => r.tier === tierNum);
      if (!group.length) continue;
      const def = TIER_DEFINITIONS[tierNum];
      lines.push(`## ${def.labelPl} (${group.length})`, '');
      lines.push('| # | Store ID | Nazwa | Warstwa | Kraj/Waluta | Ekstrakcja | Rate Limit | Status | Uwagi / Profil |');
      lines.push('|---:|---|---|---|---|---|---:|---|---|');
      group.forEach((r, idx) => {
        const statusCell = r.probe ? `${r.probe.verdict} (${r.probe.httpStatus})` : r.readiness;
        lines.push(
          `| ${idx + 1} | \`${r.id}\` | ${r.name.replace(/\|/g, '/')} | ${r.layer} | ${r.country}/${r.currency} | \`${r.extraction}\` | ${r.rateLimitMs} ms | ${statusCell} | ${r.protectionProfile.replace(/\|/g, '/')} |`
        );
      });
      lines.push('');
    }

    return `${lines.join('\n')}\n`;
  }

  return {
    TIER_DEFINITIONS,
    MASTER_43_STORE_CATALOG,
    WAF_CHALLENGE_MARKERS,
    redactProxyUrl,
    isSafePublicProbeUrl,
    parseTierFilter,
    classifyStore,
    loadRolloutMatrix,
    buildRunnerCommand,
    classifyProbeResponse,
    evaluateStoreDryRun,
    runSmokeDiagnostics,
    formatMatrixMarkdown,
  };
});

// Tryb CLI:
// node scripts/store_smoke_matrix.js --dry-run --tier=1
// node scripts/store_smoke_matrix.js --tier=1 --print-cmd
// node scripts/store_smoke_matrix.js --tier=1 --print-ids
// node scripts/store_smoke_matrix.js --live --tier=1 --format=markdown
if (typeof require !== 'undefined' && typeof module !== 'undefined' && require.main === module) {
  const path = require('node:path');
  const fs = require('node:fs');
  const api = module.exports;

  (async () => {
    const args = process.argv.slice(2);
    if (args.includes('--help') || args.includes('-h')) {
      console.log(
        'Perelki Anti-Bot Rollout Matrix & Store Smoke Diagnostics (43 sklepy)\n'
        + 'Użycie:\n'
        + '  node scripts/store_smoke_matrix.js [--dry-run | --live] [--tier=1|2|3|1,2|all]\n'
        + '    [--config config/stores.json] [--source=merged|config|catalog]\n'
        + '    [--layers=pl_retail,eu_retail] [--format=markdown|json|cmd|ids]\n'
        + '    [--print-cmd] [--print-ids] [--local-only] [--out <path>]'
      );
      return;
    }

    const getArg = (flag, fallback = '') => {
      const eqPrefix = `${flag}=`;
      const eqMatch = args.find((a) => a.startsWith(eqPrefix));
      if (eqMatch) return eqMatch.slice(eqPrefix.length);
      const i = args.indexOf(flag);
      return i >= 0 && args[i + 1] && !args[i + 1].startsWith('--') ? args[i + 1] : fallback;
    };

    const isLive = args.includes('--live') && !args.includes('--dry-run');
    const tiers = getArg('--tier', 'all');
    const source = getArg('--source', args.includes('--local-only') ? 'config' : 'merged');
    const layers = getArg('--layers', '') || null;
    const countries = getArg('--countries', '') || null;
    const configPath = getArg('--config', path.resolve(__dirname, '..', 'config', 'stores.json'));
    const outFile = getArg('--out', '');
    let format = getArg('--format', 'markdown').toLowerCase();
    if (args.includes('--print-cmd')) format = 'cmd';
    if (args.includes('--print-ids')) format = 'ids';

    const report = await api.runSmokeDiagnostics({
      configPath,
      source,
      tiers,
      layers,
      countries,
      dryRun: !isLive,
      env: process.env,
    });

    let output = '';
    if (format === 'json') {
      output = JSON.stringify(report, null, 2);
    } else if (format === 'cmd') {
      output = args.includes('--local-only')
        ? (report.commands.selectedLocalCommand || report.commands.selectedAllCommand)
        : report.commands.selectedAllCommand;
    } else if (format === 'ids') {
      output = report.commands.selectedAllStoresCsv;
    } else {
      output = api.formatMatrixMarkdown(report);
    }

    if (outFile) {
      fs.mkdirSync(path.dirname(path.resolve(outFile)), { recursive: true });
      fs.writeFileSync(outFile, `${output}\n`, 'utf8');
    } else {
      process.stdout.write(`${output}\n`);
    }
  })().catch((err) => {
    console.error(`store_smoke_matrix error: ${err.message || err}`);
    process.exit(1);
  });
}

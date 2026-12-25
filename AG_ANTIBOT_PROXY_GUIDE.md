# 🛡️ Perełki — Anti-Bot Rollout Matrix, Store Smoke Diagnostics & Safe Egress Guide

**Branch:** `ag-resell-master` (scalone Wave 9 z `ag-resell-finance-polish` — 43 sklepy + pełny Command Center + Release Gate)
**Narzędzie CLI:** `scripts/store_smoke_matrix.js`
**Polityka bezpieczeństwa:** Publiczne repozytorium — **ZERO kluczy, haseł, tokenów ani danych proxy w kodzie**. System **nigdy nie obchodzi CAPTCHA, bramek anty-botowych ani ścian logowania** — przy `403`/`429`/challenge natychmiast przerywa próbę i przekazuje sklep do bezpiecznego backoffu (`circuit_breaker.js`) lub trybu ręcznego (`Quick-Flip Bookmarklet` / oficjalny feed).

---

## 1. Szybki start po mergu — 1 polecenie na wszystkie 20 sklepów Tier 1

Po scaleniu gałęzi do `ag-resell-master` (43 sklepy w `config/stores.json`) uruchom najpierw bezinwazyjną diagnostykę `--dry-run` (0 zapytań sieciowych), a następnie odpal wszystkie bezproblemowe sklepy **Tier 1** jednym poleceniem:

```bash
# 1. Podgląd macierzy Tier 1 w bezpiecznym trybie --dry-run (0 zapytań HTTP)
node scripts/store_smoke_matrix.js --dry-run --tier=1

# 2. Natychmiastowy skan wszystkich 20 sklepów Tier 1 jednym poleceniem (0 zł kosztów infra!)
python3 -m scrapers.runner \
  --stores "$(node scripts/store_smoke_matrix.js --tier=1 --print-ids)" \
  --output data/multistore_deals.json \
  --health data/store_health.json

# 3. Alternatywnie: wydrukuj gotową pełną komendę do skopiowania / crona
node scripts/store_smoke_matrix.js --tier=1 --print-cmd

# 4. Opcjonalny szybki test żywy (1 grzeczne GET na sklep, max 3 równolegle, stop przy 403/429)
node scripts/store_smoke_matrix.js --live --tier=1 --format=markdown
```

> **Wskazówka (przed mergem na branchu z 23 sklepami):** dodaj flagę `--local-only`, aby wygenerować komendę wyłącznie dla sklepów obecnych w bieżącym `config/stores.json`:
> ```bash
> node scripts/store_smoke_matrix.js --tier=1 --local-only --print-cmd
> ```

---

## 2. Podział wszystkich 43 sklepów na 3 Tiery Wdrożeniowe

| Tier | Liczba sklepów | Transport i wymagania | Szac. koszt infra | Kiedy włączać |
|---|---:|---|---|---|
| **Tier 1 — Direct HTTP / JSON-LD** | **20** | Czysty `RateLimitedHttpClient` (`GET`, Shopify `products.json` lub SSR JSON-LD), limit `1000–1300 ms`, współbieżność `≤ 4` | **0 zł / mies.** | **Dzień 1** — natychmiast po mergu (1 polecenie) |
| **Tier 2 — Header / Cookie Tuning** | **13** | Czyste HTTP po ustawieniu `Accept-Language`, `Referer`, ciasteczek regionu/waluty (`pl-PL` / `en_EU`), `ETag`, limit `1200–1600 ms`, współbieżność `≤ 2` | **0 zł / mies.** | **Tydzień 1** — dokładaj partiami po 2–3 sklepy i obserwuj `data/store_health.json` |
| **Tier 3 — Playwright / Egress / Manual Feed** | **10** | Ciężkie SPA lub restrykcyjny WAF (Akamai / DataDome / Cloudflare / auth). Preferowany oficjalny feed, lokalny PC (`run_local.py`) lub `Quick-Flip Bookmarklet` | **0 zł** (PC/Bookmarklet) lub budżet egress wg ROI | **Opcjonalnie** — tylko tam, gdzie realny zysk z okazji pokrywa koszt i obsługę |
| **RAZEM** | **43** | **19 `pl_retail` + 21 `eu_retail` + 3 `pl_resale`** | — | **100% pokrycia katalogu `ag-resell-master`** |

---

## 3. Pełna macierz wszystkich 43 sklepów

### 🟢 Tier 1 — Direct HTTP / JSON-LD / Shopify JSON (20 sklepów — Day-1 Ready)

| # | Store ID | Nazwa | Warstwa | Kraj / Waluta | Ekstrakcja | Rate Limit | Cło / Import PL |
|---:|---|---|---|---|---|---:|---|
| 1 | `sns_eu` | SNS Sneakersnstuff | `eu_retail` | SE / EUR | `shopify_json+json_ld+html` | 1200 ms | UE — 0% cła |
| 2 | `asphaltgold_eu` | Asphaltgold | `eu_retail` | DE / EUR | `shopify_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 3 | `afew_eu` | AFEW Store | `eu_retail` | DE / EUR | `shopify_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 4 | `overkill_eu` | Overkill Shop | `eu_retail` | DE / EUR | `shopify_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 5 | `naked_cph_eu` | Naked Copenhagen | `eu_retail` | DK / EUR | `shopify_json+json_ld+html` | 1200 ms | UE — 0% cła |
| 6 | `kith_eu` | Kith Europe | `eu_retail` | NL / EUR | `shopify_json+json_ld+html` | 1300 ms | UE — 0% cła |
| 7 | `sneakerbaas_eu` | Sneakerbaas | `eu_retail` | NL / EUR | `shopify_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 8 | `slamjam_eu` | Slam Jam | `eu_retail` | IT / EUR | `shopify_json+json_ld+html` | 1200 ms | UE — 0% cła |
| 9 | `einhalb43_eu` | 43einhalb | `eu_retail` | DE / EUR | `catalog_json+json_ld+html` | 1200 ms | UE — 0% cła |
| 10 | `footshop_eu` | Footshop | `eu_retail` | CZ / EUR | `catalog_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 11 | `queens_eu` | Queens | `eu_retail` | CZ / EUR | `catalog_json+json_ld+html` | 1100 ms | UE — 0% cła |
| 12 | `shinzo_eu` | Shinzo Paris | `eu_retail` | FR / EUR | `catalog_json+json_ld+html` | 1200 ms | UE — 0% cła |
| 13 | `distance_pl` | Distance.pl | `pl_retail` | PL / PLN | `json_ld+magento_html` | 1000 ms | PL — 0% cła, 0% FX |
| 14 | `sportano_pl` | Sportano.pl | `pl_retail` | PL / PLN | `data_product_json+json_ld+html` | 1000 ms | PL — 0% cła, 0% FX |
| 15 | `intersport_pl` | Intersport PL | `pl_retail` | PL / PLN | `catalog_json+json_ld+gtm_html` | 1100 ms | PL — 0% cła, 0% FX |
| 16 | `skstore_pl` | Sklep Koszykarza (`skstore.eu`) | `pl_retail` | PL / PLN | `catalog_json+json_ld+html` | 1100 ms | PL — 0% cła, 0% FX |
| 17 | `ataf_pl` | ATAF (`ataf.pl`) | `pl_retail` | PL / PLN | `catalog_json+json_ld+html` | 1100 ms | PL — 0% cła, 0% FX |
| 18 | `chmielna20_pl` | Chmielna20 Lab | `pl_retail` | PL / PLN | `next_data+json_ld+html` | 1100 ms | PL — 0% cła, 0% FX |
| 19 | `runcolors_pl` | RunColors | `pl_retail` | PL / PLN | `catalog_json+json_ld+html` | 1100 ms | PL — 0% cła, 0% FX |
| 20 | `basketzone_pl` | BasketZone | `pl_retail` | PL / PLN | `catalog_json+json_ld+html` | 1200 ms | PL — 0% cła, 0% FX |

### 🟡 Tier 2 — Header / Cookie / Locale & Pacing Tuning (13 sklepów)

| # | Store ID | Nazwa | Warstwa | Kraj / Waluta | Ekstrakcja | Zalecany tuning |
|---:|---|---|---|---|---|---|
| 21 | `eobuwie_pl` | eobuwie.pl | `pl_retail` | PL / PLN | `nuxt_json+json_ld+html` | `Accept-Language: pl-PL`, Referer strony głównej, `≥1500 ms`, `ETag` |
| 22 | `modivo_pl` | MODIVO | `pl_retail` | PL / PLN | `nuxt_card+json_ld+html` | `Accept-Language: pl-PL`, `≥1500 ms`, circuit breaker na `429` |
| 23 | `sizeer_pl` | Sizeer | `pl_retail` | PL / PLN | `mig_json+json_ld+html` | Warm-up cookie kategorii PL, `≥1300 ms` (zwiększ z 1000 ms) |
| 24 | `jdsports_pl` | JD Sports PL | `pl_retail` | PL / PLN | `mig_json+json_ld+html` | `Accept-Language: pl-PL`, Referer `https://jdsports.pl/`, `≥1400 ms` |
| 25 | `prm_com` | PRM.com | `pl_retail` | PL / PLN | `answear_json+json_ld+html` | Nagłówek języka `pl-PL` + cookie regionu PL, `≥1300 ms` |
| 26 | `ws2_pl` | Warsaw Sneaker Store (`ws2.pl`) | `pl_retail` | PL / PLN | `next_data+json_ld+html` | Współbieżność `1–2`, `≥1500 ms` (brak burstów na edge) |
| 27 | `worldbox_pl` | Worldbox | `pl_retail` | PL / PLN | `angular_ssr+json_ld+html` | Cookie lokalizacji PL + `Accept-Language: pl-PL`, `≥1300 ms` |
| 28 | `halfprice_pl` | HalfPrice.eu | `pl_retail` | PL / PLN | `next_data+catalog_json+json_ld+html` | Ścieżka `/pl/` + cookie PL, `≥1400 ms` |
| 29 | `bstn_eu` | BSTN | `eu_retail` | DE / EUR | `algolia_json+json_ld+html` | Cookie sklepu `eu_en` (utrzymanie waluty EUR), `≥1400 ms` |
| 30 | `svd_eu` | SVD Sivasdescalzo | `eu_retail` | ES / EUR | `catalog_json+json_ld+html` | `Accept-Language: en-GB` + cookie EUR/PL, `≥1400 ms` |
| 31 | `solebox_eu` | Solebox | `eu_retail` | DE / EUR | `sfcc_html+json_ld` | Spójna sesja cookie SFCC (`en_EU`), `≥1500 ms` |
| 32 | `courir_eu` | Courir | `eu_retail` | FR / EUR | `sfcc_json+data_tc_html+json_ld` | Sesja cookie SFCC + `Accept-Language: en-GB,fr;q=0.8`, `≥1500 ms` |
| 33 | `asos_eu` | ASOS EU | `eu_retail` | GB / EUR (DDP) | `asos_api_json+json_ld+html` | Jawne parametry `store=PL`, `currency=EUR`, `country=PL`, `≥1400 ms` |

### 🔴 Tier 3 — Playwright / Residential Egress / Official Feed / Manual Bookmarklet (10 sklepów)

| # | Store ID | Nazwa | Warstwa | Kraj / Waluta | Bariera techniczna | Rekomendowana, bezpieczna strategia |
|---:|---|---|---|---|---|---|
| 34 | `zalando_pl` | Zalando PL / Lounge | `pl_retail` | PL / PLN | Akamai WAF + ściana logowania Lounge | Oficjalny feed afiliacyjny lub `Quick-Flip Bookmarklet` w przeglądarce |
| 35 | `nike_pl` | Nike.com PL (Sale) | `pl_retail` | PL / PLN | Akamai Bot Manager + SPA | Publiczny przegląd lokalny (`run_local.py`) / Playwright z poszanowaniem ToS / Bookmarklet |
| 36 | `adidas_pl` | adidas.pl (Outlet) | `pl_retail` | PL / PLN | Akamai na `/api/plp` | Przegląd lokalny / Bookmarklet; natychmiastowy backoff na `403` |
| 37 | `end_clothing_eu` | END. Clothing EU | `eu_retail` | GB / EUR (DDP) | Cloudflare wrażliwy na IP chmurowe | Zawsze checkout `/eu` (DDP EUR); lokalny PC lub dedykowany egress |
| 38 | `footlocker_eu` | Foot Locker EU | `eu_retail` | EU / EUR | DataDome / Cloudflare WAF | Zero ponowień po blokadzie; ręczny przegląd + Bookmarklet |
| 39 | `footpatrol_uk` | Footpatrol UK | `eu_retail` | GB / GBP (**DDU!**) | JD Mesh WAF + cło/VAT UK | Przed zakupem obowiązkowy `import_cost_calc.js` (VAT 23% + cło >150 EUR + DHL) |
| 40 | `size_uk` | size? UK | `eu_retail` | GB / GBP (**DDU!**) | JD Mesh WAF + cło/VAT UK | Jw. — tylko przy wysokim spreadzie (≥300 zł) po wliczeniu Landed Cost |
| 41 | `vinted_pl` | Vinted.pl | `pl_resale` | PL / PLN | Cloudflare + session cookie + limity IP | Lokalny `vinted_live_helper.py` / Bookmarklet + obowiązkowy `antifake_detector.js` |
| 42 | `olx_pl` | OLX.pl | `pl_resale` | PL / PLN | WAF wrażliwy na IP datacenter | Lokalny `run_local.py` / Bookmarklet + filtr `antifake_detector.js` |
| 43 | `allegro_lokalnie_pl` | Allegro Lokalnie | `pl_resale` | PL / PLN | DataDome WAF | Oficjalne Allegro REST API (dla ofert komercyjnych) lub ręczny Bookmarklet |

---

## 4. Praktyczny poradnik strojenia Tier 2 (bez przeglądarki i bez proxy)

Zanim kiedykolwiek rozważysz infrastrukturę Tier 3, sklepy z **Tier 2** można ustabilizować w 100% darmowo, stosując dobre praktyki protokołu HTTP:

1. **Spójność nagłówków sesji:** dla sklepów PL (`eobuwie_pl`, `modivo_pl`, `sizeer_pl`, `jdsports_pl`, `prm_com`, `worldbox_pl`, `halfprice_pl`) trzymaj stały `Accept-Language: pl-PL,pl;q=0.9,en-US;q=0.8` i `Referer` tej samej domeny zamiast losowo zmieniać język na `en-GB` między kolejnymi podstronami.
2. **Jedna sesja cookie per cykl skanu:** sklepy SFCC (`solebox_eu`, `courir_eu`) oraz MIG (`sizeer_pl`) ustawiają lekkie ciasteczko regionu/waluty przy pierwszym żądaniu — utrzymanie `CookieJar` w obrębie jednego przebiegu zapobiega wielokrotnym przekierowaniom 302 i podwójnym zapytaniom.
3. **Warunkowe żądania HTTP (`If-None-Match` / `If-Modified-Since`):** pozwalają ograniczyć transfer i liczbę pełnych pobrań, gdy wyprzedaż się nie zmieniła (`304 Not Modified`).
4. **Łagodne tempo + losowy jitter + respektowanie `Retry-After`:**
   - Ustaw `SCRAPER_DEFAULT_RATE_LIMIT_MS=1300` (lub wyżej per sklep).
   - Jeśli serwer zwróci `429 Too Many Requests`, respektuj nagłówek `Retry-After` i nie wysyłaj równoległych żądań do tej samej domeny.
5. **Automatyczny bezpiecznik (`circuit_breaker.js` / `HealthMonitor`):** po 3 kolejnych błędach `403`/`429` otwieraj circuit breaker na 30–60 minut, aby nie generować zbędnego ruchu i chronić reputację swojego IP.

---

## 5. Architektura Tier 3 — kolejnosc priorytetów, etyka i bezpieczeństwo sekretów

Dla 10 sklepów z **Tier 3** (silny WAF lub SPA) zalecana jest hierarchia rozwiązań **od najbezpieczniejszego i najtańszego**:

1. **Poziom A — Oficjalne API / Feedy produktowe / Affiliate (najwyższa stabilność, 0 ryzyka blokady):**
   - Jeśli sklep udostępnia oficjalny feed produktowy (np. w sieciach Awin / TradeDoubler / Allegro REST API), podłącz go zamiast parsowania HTML.
2. **Poziom B — Lokalny komputer + `Quick-Flip Bookmarklet` (0 zł / mies.):**
   - Sklepy takie jak `zalando_pl`, `vinted_pl`, `olx_pl`, `allegro_lokalnie_pl`, `nike_pl` i `adidas_pl` podczas ręcznego przeglądania w zwykłej przeglądarce błyskawicznie ocenisz jednym kliknięciem przez nasz **Quick-Flip Live Evaluator & Bookmarklet** (`scripts/quick_flip_bookmarklet.js`) — od razu z kalkulacją 6 platform, cła UK/UE i tarczy Anti-Fake!
3. **Poziom C — Kontrolowany Playwright / opcjonalny egress przez `.env` (tylko dla publicznych stron zgodnych z ToS):**
   - Uruchamiaj wyłącznie dla publicznych stron wyprzedaży (nigdy za ścianą logowania), z limitem `concurrency=1` i `rateLimitMs ≥ 2000 ms`.
   - **Twardy zakaz obchodzenia zabezpieczeń:** jeśli jakikolwiek endpoint zwróci bramkę CAPTCHA (Turnstile, reCAPTCHA, hCaptcha, DataDome, PerimeterX) lub `HTTP 403`, skrypt **natychmiast przerywa próbę** (`BLOCKED_WAF_CHALLENGE`) — nigdy nie wolno dodawać solverów CAPTCHA ani omijać kontroli dostępu.

### Higiena zmiennych środowiskowych (PUBLICZNE REPO!)

Jeśli lokalnie (poza GitHubem) konfigurujesz własny egress proxy lub Playwright, trzymaj je **wyłącznie w niecommitowanym pliku `.env`** (objętym `.gitignore`):

```bash
# Przykład wyłącznie do lokalnego pliku .env (NIGDY nie commituj prawdziwych danych!)
PLAYWRIGHT_ENABLED=false
SCRAPER_DEFAULT_RATE_LIMIT_MS=1200
SCRAPER_TIMEOUT_SEC=18
# Opcjonalny własny punkt wyjściowy (wyłącznie przez ENV; CLI automatycznie maskuje user:pass)
# PROXY_URL=http://USERNAME:PASSWORD@proxy-host.example:PORT
```

> `scripts/store_smoke_matrix.js` posiada wbudowaną funkcję `redactProxyUrl()`, która maskuje ewentualne poświadczenia w URL (`http://***:***@host:port`), dzięki czemu raporty diagnostyczne i logi CI nigdy nie wyciekną danych uwierzytelniających.

---

## 6. Ściągawka komend CLI (`scripts/store_smoke_matrix.js`)

```bash
# Pełny raport Markdown dla wszystkich 43 sklepów (dry-run, 0 zapytań sieciowych)
node scripts/store_smoke_matrix.js --dry-run --format=markdown

# Tylko Tier 1 (20 sklepów gotowych od ręki) + komenda uruchomieniowa
node scripts/store_smoke_matrix.js --dry-run --tier=1

# Tylko lista ID sklepów Tier 1 (np. do przekazania w --stores)
node scripts/store_smoke_matrix.js --tier=1 --print-ids

# Tylko Tier 1 + Tier 2 w warstwie eu_retail (0% cła w strefie EUR)
node scripts/store_smoke_matrix.js --dry-run --tier=1,2 --layers=eu_retail

# Eksport raportu diagnostycznego do JSON (pod Command Center / CI)
node scripts/store_smoke_matrix.js --dry-run --format=json --out data/store_rollout_matrix.json

# Bezpieczny live smoke check wyłącznie dla Tier 1 (1 grzeczny GET na sklep)
node scripts/store_smoke_matrix.js --live --tier=1 --format=markdown
```

---

## 7. Weryfikacja i wyniki testów (Fala 9)

- `scripts/store_smoke_matrix.js` — klasyfikator 43 sklepów (`Tier 1: 20 / Tier 2: 13 / Tier 3: 10`), `--dry-run`, `--tier=1`, `--print-cmd`, `--print-ids`, `--live`, maskowanie `redactProxyUrl`.
- `tests/test_store_smoke_matrix.test.js` — 6 testów jednostkowych JS (43/43 katalog, heurystyka Fali 10+, zero-network `--dry-run`, mock `--live` z WAF/429/JSON/JSON-LD, redakcja proxy, zgodność przewodnika).
- `tests/test_wave9_smoke_matrix_bridge.py` — 4 testy mostkowe i E2E w Pythonie (`node --check`, bateria JS, CLI `--dry-run`/`--tier=1`/`--print-cmd`/`--print-ids`, spójność 43 ID w `AG_ANTIBOT_PROXY_GUIDE.md`).

```bash
node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js \
  tests/test_resell_finance_polish.test.js tests/test_quick_flip_evaluator.test.js \
  tests/test_brand_size_matrix_and_chaos.test.js tests/test_hold_and_capital_allocator.test.js \
  tests/test_market_movers_and_vault.test.js tests/test_store_smoke_matrix.test.js
# -> 64 / 64 PASS (0 fail)

python3 -B -m unittest discover -s tests
# -> Ran 461 tests ... OK (0 fail, 0 errors)
```


# Perełki Multi-Store Resell v2 — Raport Rozbudowy i Przewodnik Uruchomienia

> **Branch roboczy:** `ag-multistore-resell-v2` (utworzony z `ag-merge-and-hardening`)  
> **Bezpieczeństwo publicznego repozytorium:** ZERO kluczy API, tokenów Telegrama ani URL-i webhooków Discorda w kodzie i historii git. Cała konfiguracja sekretów działa wyłącznie przez lokalny, ignorowany w git plik `.env` na bazie szablonu `.env.example`.

---

## 1. Podsumowanie wprowadzonej architektury (Fala 2)

### Co zostało zbudowane
1. **Modularna architektura pluginów sklepów (`scrapers/` + `scrapers/adapters/`):**
   - Ustandaryzowany format oferty [`NormalizedOffer`](scrapers/base.py) zawierający wszystkie wymagane pola:
     `sku`, `styleCode`, `brand`, `model`, `colorway`, `pricePLN`, `originalPricePLN`, `discountPct`, `sizesEU`, `condition`, `source`, `url`, `imageUrl`, `fetchedAt` (plus `shippingPLN`, `totalCostPLN`, `hotSizes`, `layer`, `currency`, `rawPrice`).
   - Wspólna klasa bazowa [`StoreAdapter`](scrapers/base.py) z wbudowaną kaskadą ekstrakcji: **API JSON / `__NEXT_DATA__` / osadzony JSON → `JSON-LD` → fallback HTML**.
   - Klient HTTP [`RateLimitedHttpClient`](scrapers/http_client.py): per-domain rate limiter (`rateLimitMs`), rotacja `User-Agent` i `Accept-Language`, exponential backoff + obsługa `Retry-After` dla `429` / `5xx` / timeoutów, wykrywanie blokad Cloudflare/anti-bot (`403` bez zbędnego mielenia retry) oraz wstrzykiwalny `transport` pod deterministyczne testy.
   - Konwerter rozmiarów [`scrapers/sizes.py`](scrapers/sizes.py): mapowanie **US / UK / CM / JP → EU** (z obsługą skali ułamkowej adidas `1/3` i `2/3` oraz rozmiarówki damskiej), oznaczanie rozmiarów **HOT** (`41–45` EU / `M, L, XL`), filtracja rozmiarówki dziecięcej **GS / TD / PS / Youth / Junior** oraz detekcja podróbek/replik i ofert używanych.
   - Konwerter walut [`scrapers/currency.py`](scrapers/currency.py): konfigurowalne kursy `EUR` / `GBP` / `USD` / `CZK` / `SEK` / `DKK` → `PLN` (z nadpisywaniem przez zmienne `FX_*_PLN` w `.env`) + kalkulacja szacowanego kosztu wysyłki do PL i progu darmowej dostawy.
   - Automatyczny **Health Monitor** [`scrapers/health.py`](scrapers/health.py): raportuje per sklep status **zielony / żółty / czerwony**, kod HTTP, liczbę ofert, latencję (ms), błędy `403` / `429` / `timeout` / `zero_offers` / `parse_error`, liczbę kolejnych awarii (eskalacja po 3 pustych przebiegach) i zapisuje stan atomowo w `data/store_health.json`.

2. **Masowa rozbudowa sklepów — 23 źródła w 3 warstwach zarządzane z jednego pliku `config/stores.json`:**
   - Każde źródło można włączyć/wyłączyć jednym polem `"enabled": true/false` w [`config/stores.json`](config/stores.json).
   - Poprawiono też kluczowe słabe punkty poprzedniego skanera (m.in. `END. Clothing` przepisany z błędnego Shopify na Algolia/`__NEXT_DATA__`, nowa domena `ws2.pl` zamiast zablokowanej `warsawsneakerstore.com`, polskie `distance.pl` zamiast francuskiego `distance-store.com`, pełne pokrycie `eobuwie.pl`, `MODIVO`, `PRM.com`, `Zalando PL / Lounge`, `adidas.pl Outlet`, `BSTN`, `SVD`, `Solebox`, `Foot Locker EU`, `ASOS` oraz `Vinted.pl` jako źródło ofert).

3. **Rozszerzenie do 6 najmocniejszych marek resellu 2025/2026 i ekstraktor SKU (`scripts/sku_extractor.js` + `scrapers/sku.py`):**
   - Marki konfigurowalne w `config/stores.json` i `.env` (`ENABLED_BRANDS`): **Nike**, **Jordan**, **adidas**, **New Balance** (`2002R`, `9060`, `1906R`, `550`, `990v6`), **Asics** (`Gel-Kayano 14`, `Gel-NYC`, `GT-2160`), **Salomon** (`XT-6`, `ACS Pro`).
   - Pełna zgodność 1:1 między [`scripts/sku_extractor.js`](scripts/sku_extractor.js) (Node.js / CLI / przeglądarka) a [`scrapers/sku.py`](scrapers/sku.py) (Python), dodatkowo rozszerzono [`scanner/value7.py`](scanner/value7.py) i [`config/models.yaml`](config/models.yaml).
   - Ochrona przed false-positives: odrzucanie kodów sezonów (`SS2025`, `FW2026`), prefiksów krajów/rozmiarów (`EU2025`, `PL1234`, `XL2025`), numerów modeli bez kodu kolorystyki (`2002R`, `9060`, `GT2160`), 13-cyfrowych EAN-ów, UUID-ów, parametrów `?srsltid=` oraz pułapek słownych (np. `antyelektrostatyczne`).

4. **Cross-Store SKU Arbitrage (`scrapers/arbitrage.py`) + Real-Time Sniper Alerts (`scripts/sniper_alerts.js`):**
   - **Arbitraż cross-store** grupuje oferty po kanonicznym kodzie SKU między wszystkimi 23 źródłami — wykrywa okazje typu `320 zł` na BSTN/eobuwie vs `650–700 zł` w pozostałych sklepach i na rynku wtórnym **bez konieczności polegania na Google Lens**.
   - **Sniper Alerts** ([`scripts/sniper_alerts.js`](scripts/sniper_alerts.js)): zero zewnętrznych zależności npm (czysty Node.js 22), obsługa **Telegram Bot API** oraz **Discord Webhook**, bramki na minimalny zysk netto PLN / ROI % / rozmiary HOT, atomowa deduplikacja i cooldown w `data/alert_history.json` (z natychmiastowym re-alertem przy dodatkowym spadku ceny ≥ 10%) oraz **1-klikowe linki SKU** do **StockX, Vinted PL, GOAT i Klekt**.

5. **Health Dashboard + Mobile-First Fast Flip Feed UI (`scanner/flip_dashboard.html` + `scrapers/dashboard.py`):**
   - Widok zdrowia wszystkich sklepów w podziale na 3 warstwy (zielony / żółty / czerwony, liczba ofert, latencja, tag błędu `403`/`TIMEOUT`/`0 ofert`), kliknięcie kafelka filtruje feed do wybranego sklepu.
   - Mobilny feed okazji z filtrami: szukaj SKU/model, sklep, marka (6 marek), warstwa, tylko rozmiary HOT, tylko Arbitraż SKU, minimalny zysk netto PLN, sortowanie oraz **przycisk 1-klikowego kopiowania SKU** z powiadomieniem toast i przyciskami `StockX / Vinted / GOAT / Klekt`.

---

## 2. Pełna lista 23 obsługiwanych sklepów i źródeł

### Warstwa 1 — PL sklepy i outlety (12 sklepów)

| # | ID w `stores.json` | Sklep | Adapter | Strategia ekstrakcji | Waluta | Wysyłka / darmowa od |
|---:|---|---|---|---|---|---|
| 1 | `eobuwie_pl` | eobuwie.pl | `EobuwieAdapter` | Nuxt JSON → JSON-LD → HTML | PLN | 0 zł / 0 zł |
| 2 | `modivo_pl` | MODIVO | `ModivoAdapter` | Nuxt JSON → `<li data-product-card>` → JSON-LD | PLN | 0 zł / 199 zł |
| 3 | `sizeer_pl` | Sizeer (`sklep.sizeer.com`) | `SizeerAdapter` | JSON → `data-ga-offer` / HTML → JSON-LD | PLN | 0 zł / 150 zł |
| 4 | `jdsports_pl` | JD Sports PL | `JdSportsPlAdapter` | JSON → `data-offer-id`/`data-mpn` → JSON-LD | PLN | 15 zł / 250 zł |
| 5 | `distance_pl` | Distance.pl | `DistancePlAdapter` | JSON-LD → Magento HTML (`data-product-sku`) | PLN | 14.99 zł / 300 zł |
| 6 | `prm_com` | PRM.com | `PrmAdapter` | Answear/PRM JSON → JSON-LD → HTML | PLN | 0 zł / 250 zł |
| 7 | `ws2_pl` | Warsaw Sneaker Store (`ws2.pl`) | `Ws2Adapter` | `__NEXT_DATA__` / JSON → JSON-LD → HTML | PLN | 15 zł / 350 zł |
| 8 | `worldbox_pl` | Worldbox | `WorldboxAdapter` | Angular SSR `<o-product-box>` → JSON-LD | PLN | 0 zł / 199 zł |
| 9 | `zalando_pl` | Zalando PL / Zalando Lounge | `ZalandoPlAdapter` | Apollo/Hydration JSON → JSON-LD → HTML | PLN | 0 zł / 99 zł |
| 10 | `nike_pl` | Nike.com PL (Sale) | `NikePlAdapter` | Nike Feed API / `__NEXT_DATA__` → JSON-LD | PLN | 0 zł / 0 zł |
| 11 | `adidas_pl` | adidas.pl (Outlet) | `AdidasPlAdapter` | adidas PLP JSON → JSON-LD → HTML | PLN | 0 zł / 0 zł |
| 12 | `sportano_pl` | Sportano.pl | `SportanoPlAdapter` | `data-product` JSON + HTML → JSON-LD | PLN | 0 zł / 150 zł |

### Warstwa 2 — EU sklepy z wysyłką do PL (8 sklepów, automatyczne EUR→PLN + koszt wysyłki)

| # | ID w `stores.json` | Sklep | Adapter | Strategia ekstrakcji | Waluta | Wysyłka / darmowa od |
|---:|---|---|---|---|---|---|
| 13 | `bstn_eu` | BSTN (DE → PL) | `BstnAdapter` | Algolia/Magento JSON → JSON-LD → HTML | EUR | 9.99 € / 150 € |
| 14 | `end_clothing_eu` | END. Clothing Sale (UK/EU → PL) | `EndClothingAdapter` | Algolia / `__NEXT_DATA__` → JSON-LD | EUR | 14.00 € / 250 € |
| 15 | `sns_eu` | SNS Sneakersnstuff (SE/EU → PL) | `SnsAdapter` | Shopify `/products.json` → JSON-LD | EUR | 12.00 € / 200 € |
| 16 | `asphaltgold_eu` | Asphaltgold (DE → PL) | `AsphaltgoldAdapter` | Shopify `/products.json` → JSON-LD | EUR | 9.90 € / 150 € |
| 17 | `svd_eu` | SVD Sivasdescalzo (ES → PL) | `SvdAdapter` | Catalog JSON / `__NEXT_DATA__` → JSON-LD → HTML | EUR | 15.00 € / 250 € |
| 18 | `solebox_eu` | Solebox (DE → PL) | `SoleboxAdapter` | SFCC `data-gtm`/`data-pid` HTML → JSON-LD | EUR | 12.00 € / 200 € |
| 19 | `footlocker_eu` | Foot Locker EU / DE | `FootLockerEuAdapter` | FL API JSON → SSR `ProductPrice` → JSON-LD | EUR | 9.99 € / 120 € |
| 20 | `asos_eu` | ASOS (EU → PL) | `AsosAdapter` | ASOS Search API JSON → JSON-LD → HTML | EUR | 8.00 € / 60 € |

### Warstwa 3 — Rynek wtórny / ogłoszenia PL (3 źródła, anty-fake / anty-used / anty-GS/TD/PS + deduplikacja)

| # | ID w `stores.json` | Źródło | Adapter | Strategia ekstrakcji & zabezpieczenia | Waluta | Szac. dostawa |
|---:|---|---|---|---|---|---|
| 21 | `vinted_pl` | Vinted.pl | `VintedPlAdapter` | Catalog API JSON → JSON-LD; blokada używanych, fejków, GS/TD/PS i duplikatów | PLN | 12.00 zł |
| 22 | `olx_pl` | OLX.pl | `OlxPlAdapter` | OLX API / `__PRERENDERED_STATE__` → JSON-LD → HTML; deduplikacja promowanych | PLN | 14.00 zł |
| 23 | `allegro_lokalnie_pl` | Allegro Lokalnie | `AllegroLokalnieAdapter` | JSON / `__NEXT_DATA__` → JSON-LD → HTML; blokada `box only`, używanych, GS/TD/PS | PLN | 11.99 zł |

---

## 3. Obsługiwane formaty kodów SKU (6 marek)

| Marka | Przykłady wspieranych SKU | Kluczowe modele w configu |
|---|---|---|
| **Nike** | `DD1391-100`, `CW2288-111`, `DM0032-004`, `315122-111` | Dunk Low/High, Air Force 1, Air Max 1/90/95/TN, P-6000, Zoom Vomero 5, Shox TL, Tech Fleece, ACG |
| **Jordan** | `DZ5485-612`, `FQ8138-002`, `554724-074` | Air Jordan 1, 3, 4, 5, 11, Jordan Spizike |
| **adidas** | `GZ1234`, `ID1234`, `HQ8708`, `IG6194`, `JI1234`, `B75806` | Samba OG, Handball Spezial, Campus 00s, Gazelle, SL 72, Superstar, Terrex, Firebird, Z.N.E. |
| **New Balance** | `M2002RDA`, `U9060ECA`, `M1906RA`, `BB550WT1`, `U990GL6`, `MR530SG` | 2002R, 9060, 1906R, 550, 990v6, 530, 574, 1000 |
| **Asics** | `1201A019-001`, `1203A383-100`, `1203A275-100`, `1201A789` | Gel-Kayano 14, Gel-NYC, GT-2160, Gel-1130, Gel-Quantum |
| **Salomon** | `L41086600`, `L47445300`, `LC123456` | XT-6, ACS Pro, XT-4, Speedcross, XA Pro 3D |

---

## 4. Przewodnik uruchomienia (krok po kroku)

### Krok 1 — Konfiguracja `.env` (lokalnie, poza git)
```bash
cp .env.example .env
# Uzupełnij w .env (opcjonalnie):
# TELEGRAM_BOT_TOKEN=...
# TELEGRAM_CHAT_ID=...
# DISCORD_WEBHOOK_URL=...
# SNIPER_MIN_PROFIT_PLN=100
# SNIPER_MIN_ROI_PCT=25
# FX_EUR_PLN=4.30
```

### Krok 2 — Uruchomienie skanera Multi-Store v2 + generowanie dashboardu
```bash
# Pełny skan wszystkich aktywnych sklepów z config/stores.json + dashboard HTML:
python3 -m scrapers.runner \
  --config config/stores.json \
  --output data/multistore_deals.json \
  --health data/store_health.json \
  --html build_v2

# Szybki skan wybranej warstwy lub konkretnych sklepów:
python3 -m scrapers.runner --layers pl_retail,eu_retail --html build_v2
python3 -m scrapers.runner --stores bstn_eu,eobuwie_pl,sizeer_pl --brands "Nike,New Balance,Asics" --html build_v2
```

### Krok 3 — Test i wysyłka Real-Time Sniper Alerts (Telegram + Discord)
```bash
# Podgląd bez wysyłki (dry-run):
node scripts/sniper_alerts.js --input data/multistore_deals.json --dry-run

# Realna wysyłka przez Telegram Bot + Discord Webhook (z deduplikacją w data/alert_history.json):
node scripts/sniper_alerts.js --input data/multistore_deals.json --send
```

### Krok 4 — Szybkie testowanie ekstraktora SKU z CLI
```bash
node scripts/sku_extractor.js --text "New Balance 2002R Protection Pack Rain Cloud M2002RDA"
node scripts/sku_extractor.js --brand Asics --text "Asics Gel-Kayano 14 Cream Metallic 1201A019-001"
```

---

## 5. Wyniki weryfikacji w chmurowym sandboxie

Wszystkie testy przeszły na zielono (zero regresji w dotychczasowym kodzie `scanner/`):
- `python3 -m unittest discover -s tests` → **345 testów OK** (309 istniejących + 36 nowych testów v2 obejmujących fixture'y dla każdego z 23 adapterów, parytet SKU Python/JS dla 6 marek, mapowanie rozmiarów US/UK/CM→EU, przelicznik EUR/GBP→PLN + wysyłka, retry/backoff/403, Health Monitor, Cross-Store Arbitrage, Sniper Alerts i XSS-safe Dashboard).
- `python3 -m pytest -q` → **345 passed, 104 subtests passed**.
- `node --test tests/test_js_tools.test.js` → **3/3 passed**.
- `node --check` na `scripts/sku_extractor.js`, `scripts/sniper_alerts.js` oraz skrypcie inline w `scanner/flip_dashboard.html` → **OK**.
- `python3 scripts/merge_data_json.py --verify` → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- Audyt sekretów (`rg` pod tokeny Telegrama / Discorda / klucze API) → **0 wycieków**.

---

## 6. Instrukcja bezpiecznego merge'a do `main`

Branch `ag-multistore-resell-v2` zawiera wszystkie poprawki z Fali 1 (`ag-merge-and-hardening`) oraz pełną rozbudowę z Fali 2. Przed wgraniem na `main`:

```bash
# 1. Pobierz najnowszy stan repozytorium (na wypadek nowych automatycznych commitów danych na main)
git fetch origin

# 2. Przełącz się na main i zrób bezpieczny merge bez nadpisywania nowszych plików danych
git checkout main
git pull --ff-only origin main
git merge --no-ff origin/ag-multistore-resell-v2

# 3. Jeśli wystąpi konflikt wyłącznie w data/lens_live.json lub data/store_prices.json,
#    użyj deterministycznego skryptu merge'ującego z Fali 1:
#    python3 scripts/merge_data_json.py --verify

# 4. Zweryfikuj wszystkie testy przed pushem na main
python3 -m unittest discover -s tests
node --test tests/test_js_tools.test.js

# 5. Wypchnij zweryfikowany main
git push origin main
```

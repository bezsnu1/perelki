# FALA 3 — Kolejne 10 Sklepów EU/PL + Price-Drop & Restock Diff Engine (`ag-extra-stores-and-restock`)

> **Gałąź:** `ag-extra-stores-and-restock` (utworzona z `origin/ag-resell-master` / `a06a150`)  
> **Status testów:** ✅ **414/414** testów Python (`unittest`, w tym 13 nowych testów Fali 3 i mostek JS) + **13/13** testów Node.js (`node --test`) — **100% na zielono**  
> **Bezpieczeństwo:** Zero kluczy API, tokenów ani sekretów; zero zewnętrznych zależności npm/pip; `config/rules.yaml` oraz `.github/workflows/` pozostały nietknięte.

---

## 1. Rozbudowa z 23 do 33 sklepów (+10 nowych źródeł PL/EU)

Po weryfikacji dotychczasowych 23 sklepów w `config/stores.json` dodano **10 unikalnych, wysokomarżowych sklepów PL i EU** (zero duplikatów) — łącznie skaner obsługuje teraz **33 sklepy** (**14 `pl_retail`**, **16 `eu_retail`**, **3 `pl_resale`**).

Wszystkie 10 nowych adapterów zaimplementowano w `scrapers/adapters/extra_stores.py` w jednolitym standardzie `StoreAdapter` z kaskadą ekstrakcji **API / osadzony JSON → JSON-LD → HTML fallback**, pełną konwersją **EUR / GBP → PLN**, kalkulacją wysyłki i progu darmowej dostawy, normalizacją rozmiarów **UK / US / EU (w tym ułamków adidas `1/3` i `2/3`)** oraz ochroną przed GS/TD/PS.

### Tabela 10 nowych sklepów (`scrapers/adapters/extra_stores.py` + `config/stores.json`)

| # | ID w `stores.json` | Sklep | Adapter | Warstwa | Waluta | Wysyłka / darmowa od | Strategia ekstrakcji |
|---:|---|---|---|---|---|---|---|
| 24 | `footpatrol_uk` | **Footpatrol (UK → PL)** | `FootpatrolAdapter` | `eu_retail` | **GBP** (`5.05`) | £11.99 / £150 | JD Mesh JSON → JSON-LD → HTML + konwersja UK→EU |
| 25 | `size_uk` | **size? (UK → PL)** | `SizeUkAdapter` | `eu_retail` | **GBP** (`5.05`) | £9.99 / £150 | JD Mesh JSON → JSON-LD → HTML + ułamki adidas UK→EU |
| 26 | `courir_eu` | **Courir (FR/EU → PL)** | `CourirAdapter` | `eu_retail` | **EUR** (`4.30`) | €12.00 / €150 | SFCC JSON / `data-tc-product` HTML → JSON-LD |
| 27 | `afew_eu` | **AFEW Store (DE → PL)** | `AfewStoreAdapter` | `eu_retail` | **EUR** (`4.30`) | €9.95 / €150 | Shopify `/products.json` → JSON-LD → HTML |
| 28 | `einhalb43_eu` | **43einhalb (DE → PL)** | `FourtyThreeEinhalbAdapter` | `eu_retail` | **EUR** (`4.30`) | €9.95 / €150 | Catalog JSON → JSON-LD → HTML `product-box` |
| 29 | `overkill_eu` | **Overkill Shop (DE → PL)** | `OverkillAdapter` | `eu_retail` | **EUR** (`4.30`) | €9.90 / €150 | Shopify `/products.json` → JSON-LD → HTML |
| 30 | `naked_cph_eu` | **Naked Copenhagen (DK/EU → PL)** | `NakedCphAdapter` | `eu_retail` | **EUR** (`4.30`) | €12.00 / €200 | Shopify `/products.json` → JSON-LD → HTML (damskie HOT 37.5–40!) |
| 31 | `kith_eu` | **Kith Europe (EU → PL)** | `KithEuAdapter` | `eu_retail` | **EUR** (`4.30`) | €10.00 / €250 | Shopify `/products.json` → JSON-LD → HTML |
| 32 | `intersport_pl` | **Intersport PL** | `IntersportPlAdapter` | `pl_retail` | **PLN** | 14.99 zł / 199.99 zł | Catalog JSON → JSON-LD → `data-gtm-product` HTML |
| 33 | `halfprice_pl` | **HalfPrice.eu (PL Off-Price)** | `HalfPricePlAdapter` | `pl_retail` | **PLN** | 12.99 zł / 149.99 zł | `__NEXT_DATA__` / JSON → JSON-LD → HTML `product-tile` |

**Dodatkowa poprawka jakościowa wykryta w testach:**
- W `scrapers/sizes.py` naprawiono obsługę prefiksów `EU` / `EUR` / `FR` przy rozmiarach ułamkowych adidas (np. `"EU 38 2/3"`, `"EU 42 2/3"`, `"EU 43 1/3"`), które wcześniej dzielono po znaku `/` — poprawka działa globalnie dla wszystkich 33 adapterów.

---

## 2. Price-Drop & Restock Diff Engine (`scripts/price_diff_tracker.js`)

Bezstanowy silnik różnicowy (`diffSnapshots`) + trwały, atomowy magazyn snapshotów (`PriceSnapshotStore` → `data/price_snapshots.json`) w czystym Node.js (UMD + CLI, zero zależności npm), zintegrowany z bazą Top 50 **`data/resell_benchmarks.json`** oraz modułem alertów **`scripts/sniper_alerts.js`**.

### Wykrywane zdarzenia i priorytety Sniper

| Typ zdarzenia (`eventType`) | Warunek detekcji | Priorytet & tag Sniper |
|---|---|---|
| **`PRICE_ERROR`** | Gwałtowny spadek ceny w oknie 24h **≥ 45%** (min. 50 zł), LUB spadek **≥ 25%** w 24h spychający koszt całkowity poniżej `0,65 × target_buy_pln` (lub ≥70% od RRP). | **`P0_CRITICAL`** — `🚨 PRICE_ERROR` |
| **`SHARP_DROP_24H`** | Spadek ceny **≥ 25%** (min. 20 zł) względem najwyższej ceny odnotowanej dla danego `source\|SKU` w ciągu ostatnich **24 godzin** (łapie także spadki wieloetapowe w oknie 24h; ignoruje stare ceny sprzed >24h). | **`P1_HIGH`** — `⚡ SHARP_DROP_24H` |
| **`HOT_SIZE_RESTOCK`** | Pojawienie się wcześniej wyprzedanych rozmiarów **HOT** (**męskie EU 42–45**, **damskie EU 37.5–40**, unisex obie pule, odzież `M/L/XL`, z obsługą ułamków adidas `38 2/3`, `42 2/3`, `43 1/3`) dla modeli z `data/resell_benchmarks.json` (zarówno pełny powrót z `[]`, jak i częściowy restock z samych rozmiarów BRICK oraz cykl 3-skanowy z `--mark-missing-oos`). | **`P0_CRITICAL`** (`🔥 HOT_RESTOCK_BELOW_TARGET` jeśli koszt ≤ `target_buy_pln`), **`P1_HIGH`** (`🔥 HOT_SIZE_RESTOCK` jeśli ≤ `break_even_buy_pln` lub tier S), **`P2_MEDIUM`** (`♻️ HOT_SIZE_RESTOCK`) |
| **`NEW_DROP_DEAL`** | Pierwsze pojawienie się nowej przeceny (`≥20%` lub poniżej `target_buy_pln`) albo pierwsze przejście wcześniej śledzonego produktu z pełnej ceny na wyprzedaż — **bez dublowania** w kolejnych skanach. | **`P0_CRITICAL`** (`🎯 SNIPER_NEW_DROP_S` dla Top 50 + HOT + poniżej targetu), **`P1_HIGH`** (`🎯 NEW_DROP_DEAL`), **`P2_MEDIUM`** (`🆕 NEW_DROP_DEAL`) |

### Integracja ze Sniper Alerts (`scripts/sniper_alerts.js`)
- `diffSnapshots(...)` buduje zdeduplikowaną, posortowaną priorytetem kolejkę `sniperQueue` z polami `sniperPriority`, `sniperTag`, `diffEventType`, `diffEventTypes`, `restockedHotSizes`, `priceDrop24hPct`, `netProfitPLN`, `roiPct`, `hotSizes`, `grade` i linkami 1-klikowymi (`StockX`, `Vinted`, `GOAT`, `Klekt`).
- `scripts/sniper_alerts.js` zachowuje 100% kompatybilności wstecznej i wyświetla `deal.sniperTag` w nagłówkach powiadomień Telegram/Discord, gdy oferta pochodzi z silnika diff.

---

## 3. Szybkie użycie (CLI)

```bash
# Skan wybranych nowych sklepów Fali 3 (np. Footpatrol, size?, AFEW, 43einhalb, HalfPrice):
python3 -m scrapers.runner \
  --stores footpatrol_uk,size_uk,courir_eu,afew_eu,einhalb43_eu,overkill_eu,naked_cph_eu,kith_eu,intersport_pl,halfprice_pl \
  --output data/multistore_deals.json \
  --health data/store_health.json

# Analiza diffów cenowych, błędów cenowych ≥25%/24h, restocków HOT i NEW_DROP_DEAL:
node scripts/price_diff_tracker.js \
  --input data/multistore_deals.json \
  --snapshots data/price_snapshots.json \
  --benchmarks data/resell_benchmarks.json \
  --mark-missing-oos \
  --save
```

---

## 4. Wyniki weryfikacji i testów w sandboxie

- **`node --test tests/test_js_tools.test.js tests/test_price_diff_tracker.test.js`** → **13/13 PASS** (w tym 7 rozbudowanych testów silnika `price_diff_tracker.js` + integracja ze `sniper_alerts.js`).
- **`python3 -B -m unittest discover -s tests`** → **414/414 OK** (wszystkie dotychczasowe testy v2/v3/Resell Engine + 13 nowych testów Fali 3 w `tests/test_extra_stores_wave3.py` z fixture'ami JSON/JSON-LD/HTML dla każdego z 10 nowych adapterów, testem arbitrażu cross-store + HealthMonitor i mostkiem Node).
- **`node --check`** na `scripts/price_diff_tracker.js` i `scripts/sniper_alerts.js` → **OK**.
- **Audyt sekretów i plików chronionych:** 0 wycieków sekretów; `config/rules.yaml` i `.github/workflows/` bez zmian.

---

## 5. Pliki dodane i zaktualizowane w Fali 3

- `scrapers/adapters/extra_stores.py` — 10 nowych adapterów `StoreAdapter` (8 EU + 2 PL)
- `scrapers/adapters/__init__.py` — rejestracja nowych adapterów (`ADAPTER_REGISTRY`: 33 sklepy)
- `scrapers/sizes.py` — poprawka parsowania prefiksu `EU`/`EUR`/`FR` przy ułamkach adidas (`EU 38 2/3`, `EU 42 2/3`)
- `config/stores.json` — konfiguracja wszystkich 10 nowych sklepów z walutami EUR/GBP/PLN i progami wysyłki
- `data/resell_benchmarks.json` — baza Top 50 modeli resellu używana przez detektor restocków HOT i wycenę progów Target/Break-Even
- `scripts/price_diff_tracker.js` — silnik Price-Drop & Restock Diff Engine + `PriceSnapshotStore` + CLI
- `scripts/sniper_alerts.js` — wstecznie kompatybilna obsługa `deal.sniperTag` w nagłówkach Telegram/Discord
- `tests/test_extra_stores_wave3.py` — testy wszystkich 10 nowych adapterów, arbitrażu i mostka JS
- `tests/test_price_diff_tracker.test.js` — testy błędów cenowych, spadków ≥25%/24h, restocków HOT (męskich i damskich), `NEW_DROP_DEAL` oraz integracji ze Sniperem
- `tests/test_multistore_v2.py` — aktualizacja asercji liczebności rejestru (23 → 33 sklepy)
- `AG_EXTRA_STORES_SUMMARY.md` — niniejszy raport

---

## 6. Instrukcja bezpiecznego merge'a

Gałąź `ag-extra-stores-and-restock` została wypchnięta niezależnie (bez zmian na `main` ani `wip-sync`):

```bash
git fetch origin
git checkout ag-resell-master
git merge --no-ff origin/ag-extra-stores-and-restock
python3 -B -m unittest discover -s tests
node --test tests/test_js_tools.test.js tests/test_price_diff_tracker.test.js
```

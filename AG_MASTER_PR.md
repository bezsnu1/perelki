# Pull Request: Unified Resell Master (`ag-resell-master`) — 23 Sklepy + Resell Engine + Flip Portfolio Tracker + Hardened CI/CD

> **Release Branch:** `ag-resell-master` → docelowo `main`  
> **Połączone gałęzie:** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`) + Fala 3 Unification & Flip Portfolio Tracker  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz zero zewnętrznych paczek npm (czysty Node.js 22).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zmienia ten PR?
Ten PR scala w jedną spójną, przetestowaną i produkcyjnie utwardzoną platformę cały stos narzędzi resellera Perełki:

1. **Modularna architektura 23 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **Warstwa 1 — PL sklepy i outlety (12):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`.
   - **Warstwa 2 — EU z wysyłką do PL (8):** `BSTN`, `END. Clothing (Sale — przepisany na Algolia/__NEXT_DATA__)`, `SNS`, `Asphaltgold`, `SVD (Sivasdescalzo)`, `Solebox`, `Foot Locker EU`, `ASOS` — z automatycznym przelicznikiem `EUR/GBP/USD → PLN` oraz kalkulacją wysyłki i progu darmowej dostawy.
   - **Warstwa 3 — Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie` — z deduplikacją ofert promowanych i blokadą podróbek, rzeczy używanych oraz rozmiarówki dziecięcej `GS/TD/PS`.
   - Wspólny interfejs `StoreAdapter`, `NormalizedOffer`, `RateLimitedHttpClient` (rate-limiter per domena, rotacja nagłówków, retry/backoff `429`/`5xx`/timeout, szybki stop na `403`), mapowanie rozmiarów `US/UK/CM/JP → EU` oraz automatyczny **Health Monitor** (`green`/`yellow`/`red`).

2. **6-markowy ekstraktor kodów SKU (`scripts/sku_extractor.js` + `scrapers/sku.py`):**
   - Konfigurowalne wsparcie dla **Nike**, **Jordan**, **adidas**, **New Balance** (`2002R`, `9060`, `1906R`, `550`, `990v6`), **Asics** (`Gel-Kayano 14`, `Gel-NYC`, `GT-2160`) i **Salomon** (`XT-6`, `ACS Pro`).
   - 100% parytet między Node.js a Pythonem + twarda ochrona przed false-positives (`SS2025`, `FW2026`, `EU2025`, `PL1234`, `GT2160`, EAN-y, UUID-y, `?srsltid=`, `antyelektrostatyczne`).

3. **Zunifikowany silnik Cross-Store Arbitrage + Resell Profit & Liquidity Engine (`scrapers/arbitrage.py` + `scanner/resell_engine.py` + `scanner/sku_cache.py`):**
   - Grupuje tę samą parę po kanonicznym SKU między wszystkimi 23 sklepami **niezależnie od Google Lens**, a oferty z 1 sklepu potrafi dodatkowo wycenić przez historyczną bazę `SkuPriceCache` (`data/sku_price_cache.json`).
   - Każda okazja arbitrażowa przechodzi przez pełny silnik resell:
     - **Size Curve Scoring (`HOT` / `MID` / `BRICK`)** z twardym bezpiecznikiem na rozmiary `BRICK` (`resellScore <= 42`, `grade = C`),
     - **Anti-Trap Filter** (wykrywanie ukrytych prefiksów SKU `GS/PS/TD` np. `CW1590`, `FB9109`, `554725`, `408452`; detekcja fake'ów, `NO_BOX`, `B_GRADE`, `USED` oraz błędnych dopasowań Google Lens),
     - **Porównanie realnego Zysku Netto i ROI % na wszystkich 7 platformach:** `Vinted PL`, `OLX`, `Allegro Lokalnie`, `Allegro`, `StockX`, `GOAT`, `Klekt`,
     - **Composite Resell Score (0–100)** + czytelna belka decyzyjna.

4. **Real-Time Sniper Alerts (`scripts/sniper_alerts.js` + `scanner/resell_alerts.py`):**
   - Telegram Bot API + Discord Webhook wyłącznie przez `.env`.
   - Bramki na `SNIPER_MIN_PROFIT_PLN`, `SNIPER_MIN_ROI_PCT`, `SNIPER_MIN_RESELL_SCORE`, rozmiary `HOT`, automatyczna blokada ofert ryzykownych (`isRisky`) i `BRICK`, atomowy cooldown w `data/alert_history.json` (z re-alertem przy dodatkowym spadku ceny ≥ 10%) oraz 1-klikowe linki SKU do **StockX, Vinted PL, GOAT i Klekt**.

5. **NOWOŚĆ — Resell Flip Portfolio & Profit Tracker (`scripts/flip_tracker.js` + widok w `scanner/flip_dashboard.html`):**
   - Pełne śledzenie zakupionych par i zrealizowanych flipów (CLI + API Node.js + zakładka **`💼 Flip Portfolio & Zyski`** w dashboardzie):
     - Data zakupu, SKU (auto-normalizowane), marka, model, rozmiar EU, sklep zakupu, cena zakupu + wysyłka zakupu, status (`in_stock` / `listed` / `sold` / `returned`).
     - Automatyczne profile prowizji i kosztów dla 7 platform (`Vinted`, `OLX`, `Allegro Lokalnie`, `Allegro`, `StockX`, `GOAT`, `Klekt`) z możliwością ręcznego nadpisania prowizji (w tym `0 zł` na promocjach).
     - Wyliczanie realnego zysku netto PLN, ROI %, czasu obrotu w dniach (`holdDays`), Win Rate %, zamrożonego kapitału, **podsumowania miesięcznego (`YYYY-MM`)** oraz **rankingu najbardziej dochodowych modeli i sklepów zakupu**.
     - Eksport/import JSON (100% zgodny między UI `localStorage` a CLI `data/flip_portfolio.json`), eksport CSV (RFC-4180) oraz zamknięta pętla uczenia rynku: `SkuPriceCache.ingest_flip_portfolio()` zasila bazę SKU realnymi sprzedażami z najwyższą wagą `1.50` (`sold_real`).
     - Przycisk **`+ Portfolio`** bezpośrednio na każdej karcie okazji w Fast Flip Feed!

6. **Utwardzenie GitHub Actions CI/CD (`.github/workflows/`):**
   - Nowy workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml): uruchamia pełną baterię testów Python (`unittest`) + Node.js (`node --test`), `node --check` na wszystkich skryptach JS oraz inline `<script>` w obu dashboardach HTML, weryfikację spójności JSON (`merge_data_json.py --verify`) i **automatyczny skaner wycieku sekretów** przy każdym pushu i PR.
   - Utwardzone [`scan.yml`](.github/workflows/scan.yml) i [`deploy-site.yml`](.github/workflows/deploy-site.yml): przypięty Python 3.12 + Node.js 22, grupy `concurrency` (`cancel-in-progress: false`), weryfikacja JSON przed publikacją, bezkonfliktowy plumbing push z retry w `scripts/push_prices.py`, oraz rozszerzone ścieżki triggerów w `deploy-site.yml` (`data/sku_price_cache.json`, `scrapers/**`, `config/stores.json`).

---

## 2. Wyniki surowego Staff Engineer Code Review (znalezione i naprawione problemy)

Podczas pełnego przeglądu scalonego kodu zidentyfikowałem i naprawiłem **6 realnych usterek produkcyjnych**:

| # | Lokalizacja | Problem wykryty w Code Review | Wdrożona poprawka |
|---|---|---|---|
| 1 | `scanner/resell_engine.py` (`check_lens_mismatch`) | Funkcja sprawdzała tylko `live_stores` i `stores`, pomijając klucz `matched_urls` — a dokładnie pod `matched_urls` skrypty `lens_extractor.js` i `code_extractor.js` zapisują dopasowania Google Lens! | Dodano odczyt `rec.get("matched_urls")` (tytuły, nazwy i URL-e) w `check_lens_mismatch()` i pokryto testami `test_25` (Court Vision vs AF1) oraz `test_26` (Jordan 1 Mid vs High OG). |
| 2 | `scanner/resell_engine.py` (`TRUSTED_RETAIL_DOMAINS`) | Nowe autoryzowane sklepy z Fali 2 (`bstn.com`, `endclothing.com`, `sivasdescalzo.com`, `solebox.com`, `ws2.pl`, `worldbox.pl`, `footlocker.eu`, `footlocker.de`, `asos.com`, `eobuwie.pl`) nie figurowały na białej liście, co przy głębokich przecenach -65% groziło fałszywą flagą `SUSPICIOUS_LOW_PRICE`. | Dodano wszystkie 10 domen do `TRUSTED_RETAIL_DOMAINS` i zweryfikowano w `test_04`. |
| 3 | `scanner/resell_engine.py` (`PLATFORMS`, `compare_platforms`) | Brakowało profili kosztowych `goat` i `klekt`, a `compare_platforms()` pomijało również `olx`, przez co selektor platform w UI nie miał pełnych danych. | Dodano `goat` i `klekt` (z wymogiem `requires_ds_box=True`) oraz rozszerzono `compare_platforms()` do wszystkich 7 platform (`vinted`, `allegro_lokalnie`, `allegro`, `olx`, `stockx`, `goat`, `klekt`). |
| 4 | `scanner/resell_engine.py` (`is_limited_hype`) | Bezpiecznik RRP (cap 0.90 × cena katalogowa) ucinał realne ceny resellu dla topowych wydań 2025/2026 (`Protection Pack`, `Gel-Kayano 14`, `XT-6`, `990v6`, `9060`, `Gel-NYC`). | Rozszerzono wyjątek `is_limited_hype` i dodano test regresyjny `test_36`. |
| 5 | `scrapers/arbitrage.py` (`find_cross_store_arbitrage`) | Brak deterministycznego parametru `now` powodował zależność testów TTL `SkuPriceCache` od zegara systemowego, a arbitraż nie wykorzystywał pełnego silnika `resell_engine`. | Zintegrowano `resell_engine.evaluate_offer()` + `SkuPriceCache` + deterministyczny parametr `now` w całym łańcuchu oceny. |
| 6 | `.github/workflows/scan.yml` & `deploy-site.yml` | Brak przypiętego `actions/setup-node@v4` (Node 22), brak workflow CI na PR, brak sprawdzania `merge_data_json.py --verify` przed publikacją oraz brak `data/sku_price_cache.json` w ścieżkach `deploy-site.yml`. | Dodano `ci.yml` (testy Python+Node, `node --check`, audyt sekretów) i utwardzono oba istniejące workflowy. |

---

## 3. Wyniki testów w chmurowym sandboxie (407 testów — 100% ZIELONE)

- **`python3 -m unittest discover -s tests`** → **401 testów OK** (309 bazowych/Fala 1 + 36 Fala 2 + 20 Resell Engine + 36 Fala 3 Unified Master, Flip Portfolio & CI/CD).
- **`python3 -m pytest -q`** → **401 passed, 111 subtests passed**.
- **`node --test tests/test_js_tools.test.js`** → **6/6 passed** (`sku_extractor.js`, `sniper_alerts.js`, `flip_tracker.js`).
- **`node --check`** na wszystkich 5 skryptach JS + inline `<script>` w `scanner/board7.html` i `scanner/flip_dashboard.html` → **OK**.
- **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -B scripts/build_site.py <tmp>`** i **`python3 -B scripts/resell_ops.py --alerts --dry-run`** → **OK**.
- **Public-repo secret leak audit** → **0 wycieków** we wszystkich śledzonych plikach.

---

## 4. Instrukcja wdrożenia krok po kroku

### Krok 1 — Utworzenie i scalenie Pull Requesta do `main`
1. Na GitHubie otwórz Pull Request z brancha **`ag-resell-master`** do **`main`** (możesz wkleić sekcje 1–3 z tego pliku jako opis PR).
2. Poczekaj na zielony status nowego workflow **`Perełki · CI Tests & Security Audit`** (`.github/workflows/ci.yml`).
3. Jeśli na `main` w międzyczasie pojawiły się nowsze automatyczne commity danych w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`:
   ```bash
   git fetch origin
   git checkout main
   git pull --ff-only origin main
   git merge --no-ff origin/ag-resell-master
   # W razie konfliktu wyłącznie w plikach JSON z danymi skanów:
   # python3 scripts/merge_data_json.py --verify
   python3 -m unittest discover -s tests
   node --test tests/test_js_tools.test.js
   git push origin main
   ```

### Krok 2 — Konfiguracja zmiennych środowiskowych (lokalnie / serwer / GitHub Secrets)
```bash
cp .env.example .env
# Uzupełnij w lokalnym .env (NIGDY nie commituj .env!):
# TELEGRAM_BOT_TOKEN=...
# TELEGRAM_CHAT_ID=...
# DISCORD_WEBHOOK_URL=...
# SNIPER_MIN_PROFIT_PLN=100
# SNIPER_MIN_ROI_PCT=25
# SNIPER_MIN_RESELL_SCORE=65
# FLIP_PORTFOLIO_FILE=data/flip_portfolio.json
```
W GitHub → **Settings → Secrets and variables → Actions** dodaj (opcjonalnie dla alertów z chmury): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`.

### Krok 3 — Uruchomienie zunifikowanego skanera, alertów i Flip Portfolio Trackera
```bash
# 1. Skan Multi-Store v3 (23 sklepy + Resell Engine + Arbitraż + Dashboard + Portfolio):
python3 -m scrapers.runner \
  --config config/stores.json \
  --output data/multistore_deals.json \
  --health data/store_health.json \
  --portfolio data/flip_portfolio.json \
  --html build_master

# 2. Alerty Sniper (najpierw dry-run, potem --send):
node scripts/sniper_alerts.js --input data/multistore_deals.json --dry-run
node scripts/sniper_alerts.js --input data/multistore_deals.json --send

# 3. Flip Portfolio & Profit Tracker (CLI — pełna synchronizacja z widokiem UI):
node scripts/flip_tracker.js add --date 2026-12-25 --sku M2002RDA --brand "New Balance" --model 2002R --size 43 --store BSTN --buy 280 --buy-shipping 40
node scripts/flip_tracker.js sell --id <ID_Z_POPRZEDNIEGO_KROKU> --platform Vinted --sell 620 --shipping 8 --date 2026-12-30
node scripts/flip_tracker.js stats
node scripts/flip_tracker.js export-csv --out flips_2026.csv
```

### Krok 4 — Aktualizacja serwera Linux po merge'u do `main`
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main"
```

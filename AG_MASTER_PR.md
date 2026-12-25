# Pull Request: Unified Resell Master v5 (`ag-resell-master`) — 33 Sklepy + Price-Drop/Restock + Anti-Fake + 6 Platform + Daily Digest + 1-Command CLI

> **Release Branch:** `ag-resell-master` → docelowo `main`  
> **Połączone gałęzie (Fale 1–5):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + Pełna Unifikacja & 1-Command CLI  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` z pustym `dependencies` / `devDependencies`, czysty Node.js 22).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zmienia ten PR?
Ten PR scala wszystkie gałęzie rozwojowe w **jedną spójną, w pełni zintegrowaną i produkcyjnie przetestowaną platformę resellera Perełki v5 (512 testów PASS)**:

1. **Modularna architektura 33 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **Warstwa 1 — PL sklepy i outlety (14):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, **`Intersport PL`**, **`HalfPrice.eu (PL Off-Price)`**.
   - **Warstwa 2 — EU / UK z wysyłką do PL (16):** `BSTN`, `END. Clothing (Sale — Algolia/__NEXT_DATA__)`, `SNS (Sneakersnstuff)`, `Asphaltgold`, `SVD (Sivasdescalzo)`, `Solebox`, `Foot Locker EU`, `ASOS`, **`Footpatrol (UK→PL, GBP)`**, **`size? (UK→PL, GBP)`**, **`Courir (FR/EU)`**, **`AFEW Store (DE)`**, **`43einhalb (DE)`**, **`Overkill Shop (DE)`**, **`Naked Copenhagen (DK/EU — damskie HOT 37.5–40)`**, **`Kith Europe (EU)`** — z automatycznym przelicznikiem `EUR/GBP/USD → PLN`, kalkulacją wysyłki i progu darmowej dostawy.
   - **Warstwa 3 — Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie` — z deduplikacją ofert promowanych oraz dwuwarstwową ochroną przed podróbkami, rzeczami używanymi i rozmiarówką dziecięcą `GS/TD/PS`.
   - Wspólny interfejs `StoreAdapter`, `NormalizedOffer`, `RateLimitedHttpClient`, globalna normalizacja rozmiarów `US/UK/CM/JP → EU` (w tym ułamków adidas `EU 38 2/3`, `EUR 42 2/3`, `FR 43 1/3`) oraz **Health Monitor** (`green` / `yellow` / `red`).

2. **6-markowy ekstraktor kodów SKU (`scripts/sku_extractor.js` + `scrapers/sku.py`):**
   - Konfigurowalne wsparcie dla **Nike**, **Jordan**, **adidas**, **New Balance** (`2002R`, `9060`, `1906R`, `550`, `990v6`), **Asics** (`Gel-Kayano 14`, `Gel-NYC`, `GT-2160`) i **Salomon** (`XT-6`, `ACS Pro`).
   - 100% parytet między Node.js a Pythonem + twarda ochrona przed false-positives (`SS2025`, `FW2026`, `EU2025`, `PL1234`, `GT2160`, EAN-y, UUID-y, `?srsltid=`, `antyelektrostatyczne`).

3. **5-filarowy Silnik Wykrywania Fake'ów i Replik (`scripts/antifake_detector.js`) + Mostek Python (`scrapers/pricing_bridge.py`):**
   - Ocenia każde ogłoszenie w skali ryzyka `0–100` (`Safety Score = 100 - risk`) z werdyktami **`SAFE` (`0–24`)**, **`CAUTION` (`25–49`)**, **`HIGH_RISK` (`50–74`)**, **`LIKELY_FAKE` (`75–100`)**.
   - Wszystkie **30 autoryzowanych domen retail PL/EU/UK** zsynchronizowane na białych listach zarówno w `scripts/antifake_detector.js` (`AUTHORIZED_RETAIL_DOMAINS`), jak i w `scanner/resell_engine.py` (`_is_trusted_retail_domain`, z obsługą subdomen `en.afew-store.com`, `eu.kith.com`).
   - Oferty `HIGH_RISK` / `LIKELY_FAKE` otrzymują automatycznie `isRisky = true`, `resellScore <= 20`, `grade = "C"` i **nigdy** nie przechodzą do Sniper Alerts, Daily Digest ani nie są w stanie przykryć (zablokować) legalnej okazji z innego sklepu dla tego samego SKU.

4. **Kalkulator Prowizji 6 Platform PL/EU + 6 Trybów Podatkowych (`scripts/platform_fees.js`) + Top 50 Resell Benchmarks (`data/resell_benchmarks.json`):**
   - Realny zysk netto PLN i ROI % na **6 platformach**: `Vinted PL`, `OLX PL`, `Allegro Lokalnie` (cap 50 zł), `StockX` (poziomy 1–5 + min. 22 zł), `GOAT` (wg seller rating), `Klekt / Restocks` + **6 trybów podatkowych PL** (`none`, `private_6m`, `ryczalt_3`, `ndg_pit12`, `jdg_skala`, `jdg_liniowy`) oraz solver `solveBuyThresholds()`.
   - Baza **Top 50 modeli resellu** (6 marek, rozmiary `HOT / MID / BRICK`, `market_resale_pln`, `break_even_buy_pln`, `target_buy_pln`, `est_sell_days`) + automatyczny **Optimal Platform Ranker** i wycena `proof="benchmark"` dla ofert z pojedynczego sklepu.

5. **NOWOŚĆ FALI 5 — Silnik Price-Drop (≥25% / Błędy Cenowe) & Restock Rozmiarów HOT (`scripts/price_diff_tracker.js` wpięty end-to-end):**
   - Bezpośrednio podpięty pod `scrapers/runner.py` (`--snapshots data/price_snapshots.json --save-snapshots --mark-missing-oos`), `scripts/sniper_alerts.js`, `scripts/daily_digest.js` oraz `scanner/flip_dashboard.html`.
   - Automatycznie wykrywa:
     - **`🚨 PRICE_ERROR` (`P0_CRITICAL`)**: nagły spadek ceny ≥ 45% w 24h (min. 50 zł) lub ≥ 25% poniżej `0,65 × target_buy_pln`,
     - **`⚡ SHARP_DROP_24H` (`P1_HIGH`)**: gwałtowny spadek ≥ 25% w oknie 24h (min. 20 zł),
     - **`🔥 HOT_SIZE_RESTOCK` (`P0/P1/P2`)**: pojawienie się wyprzedanych rozmiarów HOT (męskie EU `42–45`, damskie EU `37.5–40` z ułamkami adidas `38 2/3`, `39 1/3`, `42 2/3`, odzież `M/L/XL`) dla modeli z `resell_benchmarks.json`,
     - **`🆕 NEW_DROP_DEAL`**: pierwsze wejście produktu na wyprzedaż bez dublowania.
   - Propagacja blokad Anti-Fake do `priceDiff.sniperQueue` gwarantuje, że nawet 50% spadek ceny podróbki na Vinted pozostaje zablokowany!

6. **Real-Time Sniper Alerts (`scripts/sniper_alerts.js`) + Daily Resell Market Digest (`scripts/daily_digest.js`):**
   - **Sniper Alerts:** automatyczne łączenie okazji arbitrażowych z kolejką `priceDiff.sniperQueue` (`mergeDealsWithPriceDiff` + flaga `--diff`), natychmiastowy re-alert na nowy **`HOT_SIZE_RESTOCK`** i **`PRICE_ERROR`** (omijający cooldown), odznaki `⚡ Spadek 24h`, `🔥 Restock HOT`, `🛡️ Anti-Fake`, `🎯 Optymalna platforma` + 1-klikowe linki SKU (StockX, Vinted, GOAT, Klekt).
   - **Daily Digest:** raport Markdown / Telegram HTML (≤ 4096 zn.) / Discord Embed (5 pól ≤ 1024 zn.) / JSON: Top 10 perełek 24h (bez fake'ów i BRICK-ów), **Błędy Cenowe & Restocki Rozmiarów HOT**, Największe Spadki Cen SKU, Raport Zdrowia wszystkich **33 sklepów** oraz statystyki **Flip Portfolio Trackera**.

7. **Unified v5 Fast Flip Feed, Health & Flip Portfolio Dashboard (`scanner/flip_dashboard.html` + `scripts/flip_tracker.js`):**
   - Nagłówek **`UNIFIED v5 · 33 SKLEPY`**, kafel KPI **`🚨 Drop/Restock`**, filtr **`🚨 Tylko Price-Drop / Restock`**, sortowanie **`Sort: Price-Drop / Restock ↓`**, odznaki **`🚨 PRICE ERROR`**, **`⚡ DROP 24h`**, **`🔥 RESTOCK`** z podświetleniem zrestockowanych rozmiarów, pełny tryb **`Wycena: Optymalna (Auto)`**, filtr **`✅ Tylko Anti-Fake SAFE`** oraz zintegrowany **Flip Portfolio & Profit Tracker** (`localStorage` ↔ CLI JSON/CSV ↔ `SkuPriceCache`).

8. **NOWOŚĆ FALI 5 — 1-komendowe skrypty CLI / npm (`package.json` + `scripts/perelki_cli.js`) & Utwardzone CI/CD:**
   - `npm run scan:all` — pełny skan 33 sklepów + kopia poprzedniego snapshotu + Price-Drop/Restock diff + budowa dashboardu `build_master/`,
   - `npm run scan:health` — czytelny raport zdrowia wszystkich 33 sklepów (obsługuje `-- --json`),
   - `npm run digest:daily` — generowanie dziennego raportu rynku (`-- --format telegram|discord|json`, `-- --send`),
   - `npm run alerts:dry-run` — bezpieczny podgląd alertów Sniper bez wysyłki,
   - `npm run test:all` — pełny lint JS/HTML + 33 sklepy + 50 benchmarków + wszystkie 36 testów Node.js + wszystkie 476 testów Python + weryfikacja JSON!
   - Wszystkie 3 workflowy GitHub Actions ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) uruchamiają pełny pakiet Python + wszystkie 3 pliki testów Node.js, sprawdzają składnię 10 skryptów JS + inline HTML, weryfikują integralność 33 sklepów / 50 benchmarków i pilnują braku wycieku sekretów.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3–5 — 16 naprawionych usterek)

Podczas kompleksowego przeglądu scalonego kodu wykryto i naprawiono **16 realnych błędów produkcyjnych**:

| # | Fala | Lokalizacja | Problem wykryty w Code Review | Wdrożona poprawka |
|---|---|---|---|---|
| 1 | Fala 3 | `scanner/resell_engine.py` (`check_lens_mismatch`) | Pomijała klucz `matched_urls` emitowany przez `lens_extractor.js` i `code_extractor.js`. | Dodano pełny odczyt `rec.get("matched_urls")` (tytuły, nazwy i URL-e). |
| 2 | Fala 3 | `scanner/resell_engine.py` (`TRUSTED_RETAIL_DOMAINS`) | Brakowało 10 domen autoryzowanych sklepów z Fali 2. | Dodano wszystkie 10 domen na białą listę. |
| 3 | Fala 3 | `scanner/resell_engine.py` (`PLATFORMS`, `compare_platforms`) | Brakowało profili `goat` i `klekt`, a `compare_platforms()` pomijało `olx`. | Rozszerzono porównanie do wszystkich 7 platform. |
| 4 | Fala 3 | `scanner/resell_engine.py` (`is_limited_hype`) | Bezpiecznik RRP ucinał wyceny topowych wydań 2025/2026 (`Protection Pack`, `Gel-Kayano 14`, `XT-6`, `990v6`, `9060`, `Gel-NYC`). | Rozszerzono wyjątek `is_limited_hype`. |
| 5 | Fala 3 | `scrapers/arbitrage.py` | Brak deterministycznego `now` i brak spięcia arbitrażu z pełnym `resell_engine`. | Zintegrowano `resell_engine.evaluate_offer()` + `SkuPriceCache` + `now`. |
| 6 | Fala 3 | `.github/workflows/{ci,scan,deploy-site}.yml` | Brak workflow CI na PR, brak Node 22, brak `--verify` przed publikacją. | Dodano `ci.yml` z audytem sekretów i utwardzono `scan.yml` + `deploy-site.yml`. |
| 7 | Fala 4 | `scripts/antifake_detector.js` (`AUTHORIZED_RETAIL_DOMAINS`) | Brakowało 7 domen z Fali 2 (ryzyko fałszywego alarmu cenowego na wyprzedażach). | Dodano brakujące domeny retail. |
| 8 | Fala 4 | `scrapers/pricing_bridge.py` (`_BATCH_JS`) | Odczytywał `cmp.ranking` zamiast kanonicznego `cmp.ranked` z `platform_fees.js`. | Naprawiono odczyt na `cmp.ranked`. |
| 9 | Fala 4 | `scanner/resell_engine.py` + `scrapers/arbitrage.py` | Pojedyncze oferty z Top 50 Benchmarks trafiały jako `proof="sku_cache"` z zaniżonym confidence `18/100`. | Przekazano `proof="benchmark"` (`score = 76` z SKU). |
| 10 | Fala 4 | `scripts/daily_digest.js` (`formatDigestMarkdown`, `formatDigestDiscord`) | Brak escapowania `|` w tabelach Markdown i brak limitu 1020 znaków na polu Portfolio w Discord Embed. | Dodano helper `mdCell()` oraz `.slice(0, 1020)` na wszystkich polach Embed. |
| 11 | Fala 4 | `scripts/daily_digest.js` (CLI) | `loadEnvFile()` wywoływało się po odczycie `process.env.FLIP_PORTFOLIO_FILE`; brak `--help`. | Przeniesiono `loadEnvFile()` na początek i dodano `--help`. |
| 12 | Fala 5 | `scripts/antifake_detector.js` + `scanner/resell_engine.py` | Brakowało 8 nowych domen retail Fali 5 (`footpatrol.com`, `size.co.uk`, `afew-store.com`, `43einhalb.com`, `overkillshop.com`, `nakedcph.com`, `kith.com`, `halfprice.eu`), a `resell_engine.py` nie rozpoznawał subdomen (`en.afew-store.com`, `eu.kith.com`). | Zsynchronizowano **30/30** autoryzowanych domen retail w obu silnikach i dodano helper `_is_trusted_retail_domain()` obsługujący subdomeny. |
| 13 | Fala 5 | `scrapers/arbitrage.py` (P2P fake / BRICK eclipse bug!) | **Krytyczny bug wykryty przez test E2E 33 sklepów:** gdy oszust wrzucał fejka na Vinted za 207 zł (albo ktoś wrzucał BRICK EU 48.5 za 302 zł), arbitraż wybierał wyłącznie `ranked[0]` dla danego SKU, całkowicie ukrywając legalną okazję retail (`AFEW` / `Footpatrol`) dla tego samego SKU i zaniżając medianę peerów! | Wprowadzono ocenę alternatywnego najlepszego sklepu retail/HOT gdy `ranked[0]` pochodzi z `pl_resale` lub nie ma rozmiarów HOT, oraz wykluczono tańsze P2P outliery z mediany retail (zachowując wyższe kompy P2P w `peerStoresCount`). |
| 14 | Fala 5 | `scripts/daily_digest.js` (`previousPricePLN` + filtr `BRICK`) | Odczytywał `e.previousPeak24hPLN` zamiast `e.previousPricePLN` emitowanego przez `price_diff_tracker.js` (dając `0 zł` ceny ref.), a do sekcji Top 10 wpadały pary `BRICK`-only (np. EU 48.5). | Naprawiono odczyt na `e.previousPricePLN ?? e.previousPeak24hPLN` oraz odfiltrowano `sizeTier === 'BRICK'` z Top 10 perełek. |
| 15 | Fala 5 | `scrapers/runner.py` + `scripts/sniper_alerts.js` | Kolejka `priceDiff.sniperQueue` po spadku ceny fejka o 50% mogła nie posiadać flagi `antiFakeBlocked`. | Dodano propagację `antiFakeBlocked` / `antiFakeRiskScore` / `isRisky` w `runner.py` oraz twardą ochronę w `mergeDealsWithPriceDiff()` (diff nigdy nie zdejmuje blokady Anti-Fake). |
| 16 | Fala 5 | `.github/workflows/{ci,scan,deploy-site}.yml` | Workflowy nie uruchamiały jeszcze `test_price_diff_tracker.test.js`, `node --check` dla `price_diff_tracker.js` / `perelki_cli.js` ani walidacji 33 sklepów i `package.json`. | Zaktualizowano wszystkie 3 workflowy CI/CD. |

---

## 3. Wyniki testów w chmurowym sandboxie (512 testów — 100% ZIELONE)

- **`npm run test:all`** → **PASS (exit code 0)**:
  - **`npm run lint:js`** → `node --check` na wszystkich **10 skryptach JS** + inline `<script>` w `scanner/board7.html` i `scanner/flip_dashboard.html` + walidacja **33 sklepów** (`config/stores.json`) i **50 modeli** (`data/resell_benchmarks.json`) → **OK**.
  - **`node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js tests/test_price_diff_tracker.test.js`** → **36/36 PASS** (`sku_extractor.js`, `sniper_alerts.js`, `flip_tracker.js`, `daily_digest.js`, `antifake_detector.js`, `platform_fees.js`, `price_diff_tracker.js`, `perelki_cli.js`, Top 50 benchmarks).
  - **`python3 -m unittest discover -s tests`** → **476/476 OK** (w tym 13 testów Fali 5 extra-stores + 30 nowych testów E2E w `tests/test_wave5_e2e_master.py` testujących pełny 9-etapowy łańcuch 33 sklepów).
  - **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -m pytest -q`** → **476 passed, 111 subtests passed**.
- **Łącznie:** **512 testów (+ 111 subtestów) — 0 błędów, 0 pominiętych**.
- **`python3 -B scripts/build_site.py <tmp>`** → **OK**.
- **Public-repo secret leak audit** → **0 wycieków** we wszystkich 162 plikach repozytorium.

---

## 4. Przewodnik 1-klikowego wdrożenia krok po kroku

### Krok 1 — Scalenie Pull Requesta `ag-resell-master` → `main`
1. Na GitHubie otwórz Pull Request z brancha **`ag-resell-master`** do **`main`** (sekcje 1–3 z tego pliku wklej jako opis PR).
2. Poczekaj na zielony status workflow **`Perełki · CI Tests & Security Audit`** (`.github/workflows/ci.yml`).
3. Jeśli na `main` doszły nowsze automatyczne commity danych w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`, wykonaj bezpieczne scalenie lokalnie:
   ```bash
   git fetch origin
   git checkout main
   git pull --ff-only origin main
   git merge --no-ff origin/ag-resell-master
   # W razie konfliktu w plikach danych skanów użyj deterministycznego mergera:
   # python3 scripts/merge_data_json.py --verify
   npm run test:all
   git push origin main
   ```

### Krok 2 — Jednorazowa konfiguracja `.env` (lokalnie / serwer / GitHub Secrets)
```bash
cp .env.example .env
# Uzupełnij w lokalnym .env (NIGDY nie commituj .env!):
# TELEGRAM_BOT_TOKEN=...
# TELEGRAM_CHAT_ID=...
# DISCORD_WEBHOOK_URL=...
# SNIPER_MIN_PROFIT_PLN=100
# SNIPER_MIN_ROI_PCT=25
# SNIPER_MIN_RESELL_SCORE=65
# SNIPER_REQUIRE_HOT_SIZE=true
# SNIPER_ALLOW_RISKY=false
# FLIP_PORTFOLIO_FILE=data/flip_portfolio.json
```
W GitHub → **Settings → Secrets and variables → Actions** dodaj (opcjonalnie): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`.

### Krok 3 — 1-komendowa obsługa na co dzień (`npm run ...`)
```bash
# 1. Pełny skan wszystkich 33 sklepów + Anti-Fake + 6 Platform + Price-Drop/Restock + Dashboard HTML:
npm run scan:all

#    (Opcjonalnie: szybki skan tylko wybranych sklepów lub warstwy EU):
npm run scan:all -- --layers eu_retail
npm run scan:all -- --stores halfprice_pl,footpatrol_uk,afew_eu,naked_cph_eu

# 2. Podgląd zdrowia wszystkich 33 sklepów (zielony / żółty / czerwony):
npm run scan:health
npm run scan:health -- --json

# 3. Alerty Sniper (najpierw bezpieczny dry-run, potem realna wysyłka Telegram + Discord):
npm run alerts:dry-run
npm run alerts:send

# 4. Daily Resell Market Digest (Top 10 24h + Price-Errors + Restocki HOT + 33 sklepy + Portfolio):
npm run digest:daily
npm run digest:daily -- --format telegram
npm run digest:daily -- --format discord
npm run digest:daily -- --out data/daily_digest.md --send

# 5. Flip Portfolio & Profit Tracker (CLI — 100% zgodność z zakładką w UI):
node scripts/flip_tracker.js add --date 2026-12-25 --sku M2002RDA --brand "New Balance" --model 2002R --size 43 --store HalfPrice --buy 260
node scripts/flip_tracker.js sell --id <ID> --platform Vinted --sell 650 --shipping 8 --date 2026-12-29
npm run portfolio:stats

# 6. Pełna weryfikacja wszystkich 512 testów, składni JS/HTML i integralności danych:
npm run test:all
```

### Krok 4 — Aktualizacja serwera Linux i automatyzacja `cron`
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run test:all"
```
Przykładowy `crontab` (cykliczny skan 33 sklepów + alerty co godzinę oraz codzienny Daily Digest o 08:30):
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
```

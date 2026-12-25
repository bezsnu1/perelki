# Pull Request: Unified Resell Master v6 (`ag-resell-master`) — 33 Sklepy + Finanse PL & Cło UK/EU + Circuit Breaker + Price-Drop/Restock + Anti-Fake + Daily Digest

> **Release Branch:** `ag-resell-master` → docelowo `main`  
> **Połączone gałęzie (Fale 1–6):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b`, Fala 6) + Per-Store Circuit Breaker & Graceful Degradation  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` z pustym `dependencies` / `devDependencies`, czysty Node.js 22).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zmienia ten PR?
Ten PR scala wszystkie 6 fal rozwojowych w **jedną, kompletną i produkcyjnie przetestowaną platformę resellera Perełki v6 (558 testów + 111 subtestów PASS)**:

1. **Modularna architektura 33 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **Warstwa 1 — PL sklepy i outlety (14):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu (PL Off-Price)`.
   - **Warstwa 2 — EU / UK z wysyłką do PL (16):** `BSTN`, `END. Clothing (Sale)`, `SNS (Sneakersnstuff)`, `Asphaltgold`, `SVD (Sivasdescalzo)`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK→PL, GBP)`, `size? (UK→PL, GBP)`, `Courir (FR/EU)`, `AFEW Store (DE)`, `43einhalb (DE)`, `Overkill Shop (DE)`, `Naked Copenhagen (DK/EU — damskie HOT 37.5–40)`, `Kith Europe (EU)` — z przelicznikiem `EUR/GBP/USD → PLN`, kalkulacją wysyłki i progu darmowej dostawy.
   - **Warstwa 3 — Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie` — z deduplikacją ofert promowanych oraz dwuwarstwową ochroną przed podróbkami, rzeczami używanymi i rozmiarówką dziecięcą `GS/TD/PS`.
   - Wspólny interfejs `StoreAdapter`, `NormalizedOffer`, `RateLimitedHttpClient`, globalna normalizacja rozmiarów `US/UK/CM/JP → EU` (w tym ułamki adidas `EU 38 2/3`, `EUR 42 2/3`, `FR 43 1/3`) oraz **Health Monitor** (`green` / `yellow` / `red` / `cooldown`).

2. **NOWOŚĆ FALI 6 — Per-Store Circuit Breaker & Graceful Degradation (`scripts/circuit_breaker.js` + integracja end-to-end):**
   - **3-stanowa maszyna stanów per sklep (`CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED`):**
     - `http_403` / `blocked` (WAF/Cloudflare): **2** błędy → **60 min** cooldown,
     - `http_429` (rate limit): **2** błędy → **45 min** cooldown,
     - `timeout` / `network_error` / `http_5xx`: **3** błędy → **30 min** cooldown,
     - `zero_offers` / `parse_error`: **4** błędy → **90 min** cooldown,
     - **Exponential backoff (`×2`)** przy nieudanej sondzie `HALF_OPEN`, z limitem maks. **360 min (6h)**.
   - **Zero blokowania pozostałych 32 sklepów:** sklepy w stanie `OPEN` są pomijane w **0 ms i przy 0 żądaniach HTTP** (`skippedByCircuit: true`), sklepy `HALF_OPEN` wykonują lekką sondę **1 URL bez retry**, a nieprzewidziane wyjątki adaptera są izolowane w `try/except` per sklep w `scrapers/runner.py`.
   - **Mass Outage Guard:** jeśli ≥ 65% sklepów przechodzi w `OPEN` jednocześnie, oznacza awarię sieci/IP (`massOutageDetected: true`), ostrzegając operatora.
   - **Trwały stan w GitHub Actions (`data/circuit_breaker.json`, gitignored):** cachowany między cyklicznymi uruchomieniami w `.github/workflows/scan.yml` (`actions/cache`), widoczny w **Health Dashboardzie** (`⏸ X Cooldown`, chipy `⏸ COOLDOWN Xm`, `🔄 PROBE`), w **`Daily Digest`** oraz przez CLI (`npm run circuit:status`, `npm run circuit:reset`).

3. **NOWOŚĆ FALI 6 — Finanse Resellera PL, Cło/Import UK vs UE & Win-Rate Leaderboard (`origin/ag-resell-finance-polish`):**
   - **Ewidencja Resellera PL (`scripts/resell_tax_pl.js`):**
     - Śledzenie przychodu należnego względem ustawowego **limitu NDG** — domyślnie **kwartalny 2026+ (`225% × 4 806 zł = 10 813,50 zł / kwartał`)** oraz tryb historyczny **miesięczny 2025 (`75% × 4 666 zł = 3 499,50 zł / mies.`)**,
     - 5-progowy system alertów (`OK`, `WARNING_70`, `CRITICAL_85`, `DANGER_95`, `LIMIT_EXCEEDED` → `mustRegisterJdg: true` i automatyczne wykluczenie NDG z rekomendacji),
     - Monitoring dyrektywy **DAC7** (`≥ 30` transakcji lub `> 2 000 EUR` per platforma) oraz progu zwolnienia z **VAT** (`240 000 zł` w 2026 / `200 000 zł` w 2025),
     - Porównywarka 4 polskich form opodatkowania (`NDG PIT-36`, `JDG Ryczałt 3%`, `JDG Skala`, `JDG Liniowy`),
     - Eksport ewidencji do **Excel-ready CSV z UTF-8 BOM (`EF BB BF`)**, polskim separatorem `;`, wierszem `SUMA` i ochroną przed **CSV Formula Injection**.
   - **Kalkulator Importu i Cła UK vs UE (`scripts/import_cost_calc.js`):**
     - Precyzyjny **Landed Cost PLN** wpięty w `scripts/platform_fees.js`: strefa **EUR (Jednolity Rynek UE)** = `0%` cła, `0 zł` VAT importowego i agencji; **UK DDP** (`END. EU`, `ASOS EU`) = `0 zł` dopłat; **UK DDU** (`Footpatrol UK`, `size? UK`) = `0%` cła `≤ 150 EUR` vs `16,9%` (obuwie syntetyczne) / `8%` (skórzane) / `12%` (odzież) `> 150 EUR` + **23% VAT PL** (z opcją odliczenia dla czynnego podatnika VAT JDG) + opłata agencji kuriera (`DHL 75 zł` / `UPS & FedEx 65 zł` / `Poczta 18,50 zł`),
     - `compareImportOffers(...)` automatycznie porównuje oferty UK vs EU i wskazuje najwyższy realny zysk netto po cłach.
   - **Win-Rate Leaderboard Sklepów i Marek (`scripts/store_leaderboard.js`):**
     - Łączy historię skanów ze zrealizowanym Flip Portfolio i wylicza `Scan Win-Rate %`, `Trap Rate %` (kara za pułapki/fake'i), `Realized Win-Rate %`, średni czas obrotu (`avgHoldDays`), `efficiencyScore` (0–100, oceny `S/A/B/C`) oraz `bestCombos` (`Sklep × Marka`).

4. **6-markowy ekstraktor kodów SKU (`scripts/sku_extractor.js` + `scrapers/sku.py`):**
   - Pełny parytet JS ↔ Python dla **Nike**, **Jordan**, **adidas**, **New Balance** (`2002R`, `9060`, `1906R`, `550`, `990v6`), **Asics** (`Gel-Kayano 14`, `Gel-NYC`, `GT-2160`) i **Salomon** (`XT-6`, `ACS Pro`) + ochrona przed false-positives (`SS2025`, `FW2026`, `EU2025`, `PL1234`, `GT2160`, EAN-y, UUID-y, `?srsltid=`, `antyelektrostatyczne`).

5. **5-filarowy Anti-Fake (`scripts/antifake_detector.js`) + Kalkulator 6 Platform (`scripts/platform_fees.js`) + Top 50 Benchmarks (`data/resell_benchmarks.json`):**
   - `SAFE / CAUTION / HIGH_RISK / LIKELY_FAKE` z synchronizacją **30/30** autoryzowanych domen retail PL/EU/UK (z obsługą subdomen), blokadą fake'ów w Arbitrażu / Sniper Alerts / Price-Diff / Daily Digest oraz kalkulatorem realnego zysku netto dla `Vinted PL`, `OLX PL`, `Allegro Lokalnie`, `StockX`, `GOAT`, `Klekt`.

6. **Silnik Price-Drop (≥25% / Błędy Cenowe) & Restock Rozmiarów HOT (`scripts/price_diff_tracker.js`) + Sniper Alerts (`scripts/sniper_alerts.js`) + Daily Digest (`scripts/daily_digest.js`):**
   - Automatyczne wykrywanie `🚨 PRICE_ERROR`, `⚡ SHARP_DROP_24H`, `🔥 HOT_SIZE_RESTOCK` (męskie EU `42–45`, damskie EU `37.5–40` w tym ułamki adidas) i `🆕 NEW_DROP_DEAL` z natychmiastowym re-alertem Telegram/Discord oraz codziennym raportem rynku (Top 10 24h, Price-Errors, Restocki, zdrowie 33 sklepów z Circuit Breakerem i statystyki Flip Portfolio).

7. **Unified v6 Dashboard (`scanner/flip_dashboard.html`) — 3 pełne zakładki w jednym pliku:**
   - **Zakładka 1 — Fast Flip Feed & Health Dashboard:** nagłówek `UNIFIED v6 · 33 SKLEPY`, kafel KPI **`⏸ X Cooldown`**, kafel **`🚨 Drop/Restock`**, chipy **`⏸ COOLDOWN Xm`** / **`🔄 PROBE`**, filtry Price-Drop/Restock, Anti-Fake SAFE, rozmiarów HOT i tryb `Wycena: Optymalna (Auto)`.
   - **Zakładka 2 — Flip Portfolio & Profit Tracker:** śledzenie zakupów, sprzedaży, prowizji, realnego ROI % i czasu obrotu (`scripts/flip_tracker.js` ↔ `localStorage`).
   - **Zakładka 3 — `🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`:** pasek wykorzystania limitu NDG (2026 kwartalny / 2025 miesięczny), alerty 70/85/95/100%, DAC7, porównywarka podatków, 1-klikowy eksport **CSV UTF-8 BOM**, kalkulator cła UK/EU i live Leaderboard Sklepów & Marek.

8. **1-komendowe skrypty CLI / npm (`package.json` v6.0.0 + `scripts/perelki_cli.js`) & Utwardzone CI/CD:**
   - 1-komendowy zestaw: `scan:all` (z automatycznym Circuit Breakerem!), `scan:health`, `circuit:status`, `circuit:reset`, `digest:daily`, `alerts:dry-run`, `alerts:send`, `finance:tax`, `finance:import`, `finance:leaderboard`, `portfolio:stats`, `lint:js`, `test:all`.
   - Wszystkie 3 workflowy GitHub Actions ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) weryfikują wszystkie **14 skryptów JS**, wszystkie **5 pakietów testów Node.js**, cały pakiet **503 testów Python**, walidację 33 sklepów / 50 benchmarków, integralność `data/*.json`, brak wycieku sekretów oraz cache `data/circuit_breaker.json` w `scan.yml`.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3–6 — 18 naprawionych / utwardzonych obszarów)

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
| 12 | Fala 5 | `scripts/antifake_detector.js` + `scanner/resell_engine.py` | Brakowało 8 nowych domen retail Fali 5 i obsługi subdomen (`en.afew-store.com`, `eu.kith.com`). | Zsynchronizowano **30/30** autoryzowanych domen retail w obu silnikach i dodano `_is_trusted_retail_domain()`. |
| 13 | Fala 5 | `scrapers/arbitrage.py` (P2P fake / BRICK eclipse bug) | Tani fejk na Vinted lub BRICK EU 48.5 jako `ranked[0]` przykrywał legalną okazję retail dla tego samego SKU. | Dodano fallback do najlepszej oferty retail/HOT oraz wykluczenie zaniżonych P2P outlierów z mediany peerów. |
| 14 | Fala 5 | `scripts/daily_digest.js` (`previousPricePLN` + filtr `BRICK`) | Odczytywał `e.previousPeak24hPLN` zamiast `e.previousPricePLN`, a pary `BRICK`-only mogły trafić do Top 10. | Naprawiono odczyt na `e.previousPricePLN ?? e.previousPeak24hPLN` i odfiltrowano `sizeTier === 'BRICK'` z Top 10. |
| 15 | Fala 5 | `scrapers/runner.py` + `scripts/sniper_alerts.js` | Kolejka `priceDiff.sniperQueue` po spadku ceny fejka mogła nie nieść flagi `antiFakeBlocked`. | Dodano propagację `antiFakeBlocked` w `runner.py` i twardą ochronę w `mergeDealsWithPriceDiff()`. |
| 16 | Fala 5 | `.github/workflows/{ci,scan,deploy-site}.yml` | Workflowy wymagały pokrycia dla 33 sklepów i `price_diff_tracker.js`. | Zaktualizowano wszystkie 3 workflowy. |
| 17 | Fala 6 | `scrapers/runner.py` + `scrapers/health.py` + `scripts/circuit_breaker.js` | Powtarzające się błędy 403/429/timeout pojedynczego sklepu mogły marnować budżet czasowy cyklicznych skanów w GitHub Actions, a nieprzechwycony wyjątek adaptera mógł przerwać cały skan. | Dodano pełny Per-Store Circuit Breaker (`CLOSED`/`OPEN`/`HALF_OPEN`), 0 ms pomijanie `OPEN`, 1-URL 0-retry sondy `HALF_OPEN`, izolację wyjątków `try/except` per sklep oraz cache stanu w `scan.yml`. |
| 18 | Fala 6 | `scripts/perelki_cli.js` + `.github/workflows/{ci,scan,deploy-site}.yml` | Po scaleniu Fali 6 trzeba było objąć testami i lintem wszystkie 14 skryptów JS i wszystkie 5 plików `*.test.js` (w tym Finance PL + Circuit Breaker). | Rozszerzono `perelki_cli.js`, `package.json` i wszystkie 3 workflowy CI/CD do 100% pokrycia 14 skryptów i 558 testów. |

---

## 3. Wyniki testów w chmurowym sandboxie (558 testów — 100% ZIELONE)

- **`npm run test:all`** → **PASS (exit code 0)**:
  - **`npm run lint:js`** → `node --check` na wszystkich **14 skryptach JS** + inline `<script>` w `scanner/board7.html` i `scanner/flip_dashboard.html` + walidacja **33 sklepów** (`config/stores.json`) i **50 modeli** (`data/resell_benchmarks.json`) → **OK**.
  - **`node --test`** (wszystkie 5 plików: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`) → **55/55 PASS**.
  - **`python3 -m unittest discover -s tests`** → **503/503 OK** (w tym 25 nowych testów E2E Fali 6 w `tests/test_wave6_finance_and_circuit_breaker.py` weryfikujących 4-skanowy cykl 33 sklepów, pomijanie 0 HTTP / 0 ms, sondy `HALF_OPEN`, izolację crashy, NDG/JDG + CSV BOM, cło UK DDU vs UE, Leaderboard oraz CI/CD).
  - **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -m pytest -q`** → **503 passed, 111 subtests passed**.
- **Łącznie:** **558 testów (+ 111 subtestów) — 0 błędów, 0 pominiętych**.
- **`python3 -B scripts/build_site.py <tmp>`** → **OK**.
- **Public-repo secret leak audit** → **0 wycieków, 0 markerów konfliktu** na wszystkich 171 plikach repozytorium.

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
# 1. Pełny skan 33 sklepów z Circuit Breakerem + Anti-Fake + 6 Platform + Price-Drop/Restock + Dashboard HTML:
npm run scan:all

#    (Opcjonalnie: szybki skan tylko wybranych sklepów lub warstwy EU):
npm run scan:all -- --layers eu_retail
npm run scan:all -- --stores halfprice_pl,footpatrol_uk,afew_eu,naked_cph_eu

# 2. Podgląd zdrowia wszystkich 33 sklepów + statusu Circuit Breakera:
npm run scan:health
npm run circuit:status
npm run circuit:reset -- --store sportano_pl    # lub --all

# 3. Alerty Sniper (najpierw bezpieczny dry-run, potem realna wysyłka Telegram + Discord):
npm run alerts:dry-run
npm run alerts:send

# 4. Daily Resell Market Digest (Top 10 24h + Price-Errors + Restocki HOT + 33 sklepy + Circuit Breaker + Portfolio):
npm run digest:daily
npm run digest:daily -- --format telegram
npm run digest:daily -- --format discord
npm run digest:daily -- --out data/daily_digest.md --send

# 5. Finanse Resellera PL, Cło UK vs EU & Win-Rate Leaderboard:
npm run finance:tax -- --input data/flip_portfolio.json --year 2026 --export-csv ewidencja_2026.csv
npm run finance:import -- --store footpatrol_uk --price 135 --category footwear --sale 1050
npm run finance:import -- --store bstn_eu --price 155 --category footwear --sale 1050
npm run finance:leaderboard -- --deals data/multistore_deals.json --portfolio data/flip_portfolio.json

# 6. Flip Portfolio & Profit Tracker (CLI — 100% zgodność z zakładkami UI):
node scripts/flip_tracker.js add --date 2026-12-25 --sku M2002RDA --brand "New Balance" --model 2002R --size 43 --store HalfPrice --buy 260
node scripts/flip_tracker.js sell --id <ID> --platform Vinted --sell 650 --shipping 8 --date 2026-12-29
npm run portfolio:stats

# 7. Pełna weryfikacja wszystkich 558 testów, składni JS/HTML i integralności danych:
npm run test:all
```

### Krok 4 — Aktualizacja serwera Linux i automatyzacja `cron`
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run test:all"
```
Przykładowy `crontab` (cykliczny skan 33 sklepów z automatycznym Circuit Breakerem + alerty co godzinę oraz codzienny Daily Digest o 08:30):
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
```

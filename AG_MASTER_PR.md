# Pull Request: Unified Resell Master — Golden Release (`ag-resell-master`)

> **Release Branch:** `ag-resell-master` → docelowo `main` (**Golden Release v6.0.0**)  
> **Połączone gałęzie (kompletna unifikacja):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b` + `005ac3d`, Fala 6 & Golden Release: Finanse PL, Cło UK/EU, Leaderboard, **Quick-Flip Live Evaluator & Read-Only Bookmarklet**) + **Per-Store Circuit Breaker & Graceful Degradation**  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI oraz testami Golden Release.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` z pustym `dependencies` / `devDependencies`, czysty Node.js 22).

---

## ⚡ Co zrobić w pierwszych 5 minutach po mergu: `npm run scan:health`

Po zmergowaniu `ag-resell-master` do `main` wykonaj dokładnie te **5 kroków (ok. 5 minut)**:

```bash
# Minuta 1 — Pobierz Golden Release i zweryfikuj 33 skonfigurowane sklepy + Circuit Breaker:
git checkout main && git pull --ff-only origin main
npm run scan:health
npm run circuit:status

# Minuta 2 — Utwórz lokalny .env na bazie szablonu (NIE commituj .env!):
cp .env.example .env
# (opcjonalnie wpisz TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL)

# Minuta 3 — Odpal szybki testowy skan + podgląd alertów bez wysyłki:
npm run scan:all -- --stores halfprice_pl,bstn_eu,eobuwie_pl
npm run scan:health
npm run alerts:dry-run

# Minuta 4 — Przetestuj Quick-Flip 1-Click i przeciągnij Bookmarklet na pasek zakładek:
npm run quickflip:eval -- --price 275 --currency PLN --source vinted --sku DD1391-100 --size 43
# Następnie otwórz stronę główną (GitHub Pages lub build_master/index.html),
# kliknij „🎯 Quick-Flip & Bookmarklet ↗” (quick_flip.html) i przeciągnij przycisk Bookmarkletu na pasek zakładek!

# Minuta 5 — Potwierdź pełną zieloną baterię 588 testów + integralność JSON:
npm run test:all
```

> **Tip operacyjny:** Jeśli po pierwszym pełnym `npm run scan:all` którykolwiek z 33 sklepów zwróci powtarzające się `403 / 429 / timeout`, **Per-Store Circuit Breaker** automatycznie przełączy go w tymczasowy cooldown (widoczny w `npm run scan:health` oraz jako chip `⏸ COOLDOWN Xm` w Health Dashboardzie), dzięki czemu pozostałe 32 sklepy skanują się bez opóźnień. Gdy chcesz wymusić ponowną próbę ręcznie, uruchom `npm run circuit:reset -- --store <store_id>`.

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zawiera Golden Release (`ag-resell-master`)?
Jedna, spójna i produkcyjnie przetestowana platforma resellera **Perełki v6 Golden Release (588 testów + 111 subtestów PASS)**:

1. **Modularna architektura 33 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **Warstwa 1 — PL sklepy i outlety (14):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu (PL Off-Price)`.
   - **Warstwa 2 — EU / UK z wysyłką do PL (16):** `BSTN`, `END. Clothing (Sale)`, `SNS (Sneakersnstuff)`, `Asphaltgold`, `SVD (Sivasdescalzo)`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK→PL, GBP)`, `size? (UK→PL, GBP)`, `Courir (FR/EU)`, `AFEW Store (DE)`, `43einhalb (DE)`, `Overkill Shop (DE)`, `Naked Copenhagen (DK/EU — damskie HOT 37.5–40)`, `Kith Europe (EU)` — z przelicznikiem `EUR/GBP/USD → PLN`, kalkulacją wysyłki i progu darmowej dostawy.
   - **Warstwa 3 — Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie` — z deduplikacją ofert promowanych oraz ochroną przed podróbkami, rzeczami używanymi i rozmiarówką `GS/TD/PS`.

2. **Quick-Flip Live Evaluator + Bezpieczny Read-Only Browser Bookmarklet (`scanner/quick_flip.html` + `scripts/quick_flip_*.js`):**
   - **Natychmiastowy werdykt w 1 sekundę (`KUP` / `NEGOCJUJ` + konkretna kontroferta PLN / `OMIŃ`)** łączący w jednym miejscu: wycenę wszystkich **6 platform** (`platform_fees.js`), realny **Landed Cost & cło UK/EU** (`import_cost_calc.js`), 5-filarową **Tarczę Anti-Fake** ze wszystkimi **30 domenami retail** (`antifake_detector.js`), krzywą rozmiarów `HOT / MID / BRICK` oraz bazę **Top 50 Benchmarks** (`data/resell_benchmarks.json`).
   - **100% Read-Only Browser Bookmarklet (`scripts/quick_flip_bookmarklet.js`):** ZERO mutacji DOM, ZERO dostępu do `document.cookie` / `localStorage` / `sessionStorage`, ZERO `eval()` i ZERO zapytań sieciowych — wyciąga wyłącznie publiczne metadane produktu (cena, waluta, SKU 6 marek, rozmiar EU, tytuł, host) i otwiera `quick_flip.html` w nowej karcie (`noopener`).
   - **Podpięty w obu głównych interfejsach i automatycznie publikowany na GitHub Pages:** przycisk **`🎯 Quick-Flip & Bookmarklet ↗`** (`#linkQuickFlip`) w nagłówku głównej tablicy [`scanner/board7.html`](scanner/board7.html) ORAZ w nawigacji [`scanner/flip_dashboard.html`](scanner/flip_dashboard.html); plik `quick_flip.html` jest automatycznie kopiowany przez zarówno [`scanner/page7.py`](scanner/page7.py) (`scripts/build_site.py` → GitHub Pages), jak i [`scrapers/dashboard.py`](scrapers/dashboard.py).

3. **Per-Store Circuit Breaker & Graceful Degradation (`scripts/circuit_breaker.js`):**
   - 3-stanowa maszyna per sklep (`CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED`), progi per typ błędu (`403`: 2→60 min, `429`: 2→45 min, `timeout`/`5xx`: 3→30 min, `zero_offers`/`parse_error`: 4→90 min), backoff `×2` (maks. 360 min) i `massOutageDetected` (≥ 65%).
   - Pomijanie sklepów `OPEN` w **0 ms i 0 żądaniach HTTP** (`skippedByCircuit: true`), lekkie sondy `HALF_OPEN` (1 URL, 0 retry), izolacja wyjątków `try/except` per sklep w `scrapers/runner.py`, cache `data/circuit_breaker.json` w `.github/workflows/scan.yml`, kafel `⏸ X Cooldown` + chipy w Health Dashboardzie i sekcja w `Daily Digest`.

4. **Finanse Resellera PL, Cło/Import UK vs UE & Win-Rate Leaderboard (`scripts/resell_tax_pl.js`, `scripts/import_cost_calc.js`, `scripts/store_leaderboard.js`):**
   - **Ewidencja PL & Limit NDG:** kwartalny 2026+ (`10 813,50 zł`) i miesięczny 2025 (`3 499,50 zł`), alerty `70/85/95/100%`, monitoring **DAC7** i zwolnienia z **VAT** (`240 000 zł`), porównywarka 4 form opodatkowania (`NDG PIT-36`, `Ryczałt 3%`, `Skala`, `Liniowy`) i eksport **CSV UTF-8 BOM (`EF BB BF`)** z wierszem `SUMA` i neutralizacją CSV Formula Injection.
   - **Kalkulator Cła UK vs UE:** UK DDU (`0%` ≤150 € vs `16,9%/8%/12%` >150 € + `23%` VAT PL + agencja kuriera) vs UK DDP (`END. EU`, `ASOS EU`) vs Jednolity Rynek UE (`0%` cła / `0 zł` VAT).
   - **Win-Rate Leaderboard:** `Scan Win-Rate %`, `Trap Rate %`, `Realized Win-Rate %`, `avgHoldDays`, `efficiencyScore` (0–100, `S/A/B/C`) oraz `bestCombos` (`Sklep × Marka`) w zakładce 3 UI (`🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`).

5. **6-markowy ekstraktor SKU + 5-filarowy Anti-Fake (30 domen) + Kalkulator 6 Platform + Top 50 Benchmarks:**
   - **Nike**, **Jordan**, **adidas**, **New Balance**, **Asics**, **Salomon** (100% parytet JS ↔ Python) + blokada fake'ów w Arbitrażu, Price-Diff, Sniper Alerts, Quick-Flip i Daily Digest.

6. **Silnik Price-Drop (≥25% / Błędy Cenowe) & Restock Rozmiarów HOT (`scripts/price_diff_tracker.js`) + Sniper Alerts (`scripts/sniper_alerts.js`) + Daily Digest (`scripts/daily_digest.js`):**
   - Wykrywanie `🚨 PRICE_ERROR`, `⚡ SHARP_DROP_24H`, `🔥 HOT_SIZE_RESTOCK` (męskie EU `42–45`, damskie EU `37.5–40` z ułamkami adidas) i `🆕 NEW_DROP_DEAL` + natychmiastowe alerty Telegram/Discord oraz codzienny raport rynku.

7. **1-komendowe skrypty CLI / npm (`package.json` v6.0.0 + `scripts/perelki_cli.js`) & Utwardzone CI/CD:**
   - `scan:all`, `scan:health`, `circuit:status`, `circuit:reset`, `digest:daily`, `alerts:dry-run`, `alerts:send`, `finance:tax`, `finance:import`, `finance:leaderboard`, `quickflip:eval`, `quickflip:build`, `portfolio:stats`, `verify:data`, `lint:js`, `test:all`.
   - Wszystkie 3 workflowy ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) walidują **17 skryptów JS**, **3 aplikacje HTML** (`board7.html`, `flip_dashboard.html`, `quick_flip.html`), **6 pakietów testów Node.js**, cały pakiet **525 testów Python**, 33 sklepy, 50 benchmarków, 6 plików `data/*.json` i zero wycieków sekretów.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3–6 & Golden Release — 20 naprawionych / utwardzonych obszarów)

| # | Fala | Lokalizacja | Problem wykryty w Code Review | Wdrożona poprawka |
|---|---|---|---|---|
| 1 | Fala 3 | `scanner/resell_engine.py` (`check_lens_mismatch`) | Pomijała klucz `matched_urls` z `lens_extractor.js` i `code_extractor.js`. | Dodano pełny odczyt `rec.get("matched_urls")`. |
| 2 | Fala 3 | `scanner/resell_engine.py` (`TRUSTED_RETAIL_DOMAINS`) | Brakowało 10 domen autoryzowanych sklepów z Fali 2. | Dodano brakujące domeny na białą listę. |
| 3 | Fala 3 | `scanner/resell_engine.py` (`PLATFORMS`, `compare_platforms`) | Brakowało profili `goat` i `klekt` oraz pominięte `olx`. | Rozszerzono porównanie do wszystkich 7 platform. |
| 4 | Fala 3 | `scanner/resell_engine.py` (`is_limited_hype`) | Bezpiecznik RRP ucinał wyceny topowych wydań 2025/2026 (`Protection Pack`, `Gel-Kayano 14`, `XT-6`, `990v6`, `9060`, `Gel-NYC`). | Rozszerzono wyjątek `is_limited_hype`. |
| 5 | Fala 3 | `scrapers/arbitrage.py` | Brak deterministycznego `now` i brak spięcia arbitrażu z pełnym `resell_engine`. | Zintegrowano `resell_engine.evaluate_offer()` + `SkuPriceCache` + `now`. |
| 6 | Fala 3 | `.github/workflows/{ci,scan,deploy-site}.yml` | Brak workflow CI na PR, brak Node 22, brak `--verify` przed publikacją. | Dodano `ci.yml` z audytem sekretów i utwardzono `scan.yml` + `deploy-site.yml`. |
| 7 | Fala 4 | `scripts/antifake_detector.js` (`AUTHORIZED_RETAIL_DOMAINS`) | Brakowało 7 domen z Fali 2. | Dodano brakujące domeny retail. |
| 8 | Fala 4 | `scrapers/pricing_bridge.py` (`_BATCH_JS`) | Odczytywał `cmp.ranking` zamiast kanonicznego `cmp.ranked` z `platform_fees.js`. | Naprawiono odczyt na `cmp.ranked`. |
| 9 | Fala 4 | `scanner/resell_engine.py` + `scrapers/arbitrage.py` | Pojedyncze oferty z Top 50 Benchmarks trafiały jako `proof="sku_cache"` z zaniżonym confidence `18/100`. | Przekazano `proof="benchmark"` (`score = 76` z SKU). |
| 10 | Fala 4 | `scripts/daily_digest.js` (`formatDigestMarkdown`, `formatDigestDiscord`) | Brak escapowania `|` w tabelach Markdown i limitu 1020 zn. na polu Portfolio w Embed. | Dodano `mdCell()` oraz `.slice(0, 1020)`. |
| 11 | Fala 4 | `scripts/daily_digest.js` (CLI) | `loadEnvFile()` wywoływało się po odczycie `process.env.FLIP_PORTFOLIO_FILE`; brak `--help`. | Przeniesiono `loadEnvFile()` na początek i dodano `--help`. |
| 12 | Fala 5 | `scripts/antifake_detector.js` + `scanner/resell_engine.py` | Brakowało 8 domen Fali 5 i obsługi subdomen (`en.afew-store.com`, `eu.kith.com`). | Zsynchronizowano **30/30** domen retail i dodano `_is_trusted_retail_domain()`. |
| 13 | Fala 5 | `scrapers/arbitrage.py` (P2P fake / BRICK eclipse bug) | Tani fejk na Vinted lub BRICK EU 48.5 jako `ranked[0]` przykrywał legalną okazję retail dla tego samego SKU. | Dodano fallback do najlepszej oferty retail/HOT oraz wykluczenie zaniżonych P2P outlierów z mediany peerów. |
| 14 | Fala 5 | `scripts/daily_digest.js` (`previousPricePLN` + filtr `BRICK`) | Odczytywał `e.previousPeak24hPLN` zamiast `e.previousPricePLN`, a pary `BRICK`-only mogły trafić do Top 10. | Naprawiono odczyt i odfiltrowano `sizeTier === 'BRICK'` z Top 10. |
| 15 | Fala 5 | `scrapers/runner.py` + `scripts/sniper_alerts.js` | Kolejka `priceDiff.sniperQueue` po spadku ceny fejka mogła nie nieść flagi `antiFakeBlocked`. | Dodano propagację `antiFakeBlocked` w `runner.py` i twardą ochronę w `mergeDealsWithPriceDiff()`. |
| 16 | Fala 5 | `.github/workflows/{ci,scan,deploy-site}.yml` | Workflowy wymagały pokrycia dla 33 sklepów i `price_diff_tracker.js`. | Zaktualizowano wszystkie 3 workflowy. |
| 17 | Fala 6 | `scrapers/runner.py` + `scrapers/health.py` + `scripts/circuit_breaker.js` | Powtarzające się 403/429/timeout pojedynczego sklepu opóźniały skan, a nieprzechwycony wyjątek adaptera mógł przerwać run. | Wdrożono Per-Store Circuit Breaker (`CLOSED`/`OPEN`/`HALF_OPEN`), 0 ms pomijanie `OPEN`, 1-URL 0-retry sondy `HALF_OPEN`, izolację wyjątków `try/except` i cache w `scan.yml`. |
| 18 | Fala 6 | `scripts/perelki_cli.js` + `.github/workflows/{ci,scan,deploy-site}.yml` | Nowe skrypty i testy wymagały pełnego pokrycia w `lint:js` i CI/CD. | Rozszerzono CLI i wszystkie 3 workflowy CI/CD. |
| 19 | Golden | `scanner/quick_flip.html` (stale Anti-Fake bundle drift!) | Po scaleniu `005ac3d` z `ag-resell-finance-polish` zbudowany `scanner/quick_flip.html` zawierał starszą wersję `antifake_detector.js` bez 8 domen retail z Fali 5 (`halfprice.eu`, `footpatrol.com`, `size.co.uk`, `afew-store.com`, `43einhalb.com`, `overkillshop.com`, `nakedcph.com`, `kith.com`). | Przebudowano `scanner/quick_flip.html` przez `npm run quickflip:build` — teraz 100% 1:1 parytet wszystkich **30 domen retail** w przeglądarce i Node.js! |
| 20 | Golden | `scanner/page7.py` + `scanner/board7.html` (`build_site.py` / GitHub Pages) | `scripts/build_site.py` (`page7.py`) nie kopiował `quick_flip.html` do `build7/` (ryzyko 404 dla `https://bezsnu1.github.io/perelki/quick_flip.html`), a `board7.html` nie miał linku nawigacyjnego do Quick-Flipa. | Dodano automatyczny deploy `quick_flip.html` w `scanner/page7.py`, przycisk `#linkQuickFlip` (`🎯 Quick-Flip & Bookmarklet ↗`) w `scanner/board7.html` oraz pełne testy w `tests/test_golden_release.py`. |

---

## 3. Ostateczny Audyt Bezpieczeństwa i Jakości — Wyniki Testów (588 testów — 100% ZIELONE)

- **`npm run test:all`** → **PASS (exit code 0)**:
  - **`npm run lint:js`** → `node --check` na wszystkich **17 skryptach JS** + inline `<script>` we wszystkich **3 aplikacjach HTML** (`scanner/board7.html`, `scanner/flip_dashboard.html`, `scanner/quick_flip.html`) + walidacja **33 sklepów** (`config/stores.json`) i **50 modeli** (`data/resell_benchmarks.json`) → **OK**.
  - **`node --test`** (wszystkie **6 pakietów**: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`, `test_quick_flip_evaluator`) → **63/63 PASS**.
  - **`python3 -m unittest discover -s tests`** → **525/525 OK** (w tym 25 testów Fali 6 w `tests/test_wave6_finance_and_circuit_breaker.py` oraz 22 finalne testy audytowe w `tests/test_golden_release.py`).
  - **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -m pytest -q`** → **525 passed, 111 subtests passed**.
- **Łącznie:** **588 testów (+ 111 subtestów) — 0 błędów, 0 pominiętych**.
- **`python3 -B scripts/build_site.py <tmp>`** → buduje `index.html` (z `#linkQuickFlip`) + `quick_flip.html` + `data.json` + `deals.json` → **OK**.
- **Public-repo security audit:** **0** wycieków sekretów, **0** markerów konfliktu, **100%** read-only Bookmarklet (0 `cookie`/`localStorage`/`eval`/`fetch`), ścisłe nagłówki CSP w 3 aplikacjach HTML.

---

## 4. Instrukcja Scalenia PR i Codziennej Obsługi

### Krok 1 — Scalenie Pull Requesta `ag-resell-master` → `main`
1. Na GitHubie otwórz Pull Request z brancha **`ag-resell-master`** do **`main`** (sekcje powyżej wklej jako opis PR).
2. Poczekaj na zielony status workflow **`Perełki · CI Tests & Security Audit`** (`.github/workflows/ci.yml`).
3. Jeśli na `main` doszły w międzyczasie nowsze automatyczne commity danych w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`, wykonaj bezpieczne scalenie lokalnie:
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

### Krok 2 — Kompletna ściągawka komend (`npm run ...`)
```bash
# Zdrowie 33 sklepów i Circuit Breaker:
npm run scan:health
npm run circuit:status
npm run circuit:reset -- --store sportano_pl    # lub --all

# Pełny skan 33 sklepów + Circuit Breaker + Price-Drop/Restock + Dashboard (build_master/):
npm run scan:all
npm run scan:all -- --layers eu_retail
npm run scan:all -- --stores halfprice_pl,footpatrol_uk,afew_eu,naked_cph_eu

# Alerty Sniper (dry-run i realna wysyłka Telegram + Discord):
npm run alerts:dry-run
npm run alerts:send

# Daily Resell Market Digest (Markdown / Telegram / Discord / JSON):
npm run digest:daily
npm run digest:daily -- --format telegram
npm run digest:daily -- --out data/daily_digest.md --send

# Quick-Flip Live Evaluator (CLI + przebudowa scanner/quick_flip.html):
npm run quickflip:eval -- --price 275 --currency PLN --source vinted --sku DD1391-100 --size 43
npm run quickflip:eval -- --price 145 --currency GBP --source footpatrol_uk --sku DH6927-111 --size 43
npm run quickflip:build

# Finanse Resellera PL, Cło UK vs EU & Win-Rate Leaderboard:
npm run finance:tax -- --input data/flip_portfolio.json --year 2026 --export-csv ewidencja_2026.csv
npm run finance:import -- --store footpatrol_uk --price 135 --category footwear --sale 1050
npm run finance:import -- --store bstn_eu --price 155 --category footwear --sale 1050
npm run finance:leaderboard -- --deals data/multistore_deals.json --portfolio data/flip_portfolio.json

# Flip Portfolio & Profit Tracker (CLI — 100% zgodność z zakładką UI):
node scripts/flip_tracker.js add --date 2026-12-25 --sku M2002RDA --brand "New Balance" --model 2002R --size 43 --store HalfPrice --buy 260
node scripts/flip_tracker.js sell --id <ID> --platform Vinted --sell 650 --shipping 8 --date 2026-12-29
npm run portfolio:stats

# Pełny test Golden Release (588 testów + lint 17 skryptów JS & 3 HTML + weryfikacja danych):
npm run test:all
```

### Krok 3 — Aktualizacja serwera Linux i automatyzacja `cron`
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run scan:health && npm run test:all"
```
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
```

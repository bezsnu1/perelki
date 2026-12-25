# Pull Request: Unified Resell Master — Golden Release v8 (`ag-resell-master`)

> **Release Branch:** `ag-resell-master` → docelowo `main` (**Golden Release — Fale 1–8 · 43 Sklepy · Web Command Center**)  
> **Połączone gałęzie (kompletna unifikacja):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b` + `005ac3d` + `0330032`: Finanse PL, Cło UK/EU, Leaderboard, Quick-Flip & Bookmarklet, **Brand-Specific Sneaker Sizing Matrix 6 marek + Chaos/Fuzz Resilience**) + **Per-Store Circuit Breaker** + **Fala 7: Live Readiness Switchboard, Seasonal Hype Calendar & Reseller Playbook** + **Fala 8: +10 sklepów PL/EU (43 sklepy!), chaos-hardening wszystkich adapterów oraz 1-komendowy lokalny Web Resell Command Center (`npm start`)**  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI oraz testami Golden Release i Wave 8.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` `v8.0.0` z pustym `dependencies` / `devDependencies`, czysty Node.js 22).  
> **Podręcznik operatora:** zobacz [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md).

---

## ⚡ Co zrobić w pierwszych 5 minutach po mergu: `npm start`, `npm run check:live-ready` & `npm run scan:health`

Po zmergowaniu `ag-resell-master` do `main` wykonaj dokładnie te **5 kroków (ok. 5 minut)**:

```bash
# Minuta 1 — Pobierz Golden Release v8, skopiuj .env i odpal Live Readiness Switchboard (GO / NO-GO):
git checkout main && git pull --ff-only origin main
cp .env.example .env
# (opcjonalnie wpisz TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL)
npm run check:live-ready

# Minuta 2 — Zweryfikuj wszystkie 43 skonfigurowane sklepy + stan Circuit Breakera:
npm run scan:health
npm run circuit:status

# Minuta 3 — Odpal szybki testowy skan + podgląd alertów bez wysyłki:
npm run scan:all -- --stores skstore_pl,footshop_eu,slamjam_eu,halfprice_pl,bstn_eu
npm run scan:health
npm run alerts:dry-run

# Minuta 4 — Uruchom kompletny Web Resell Command Center 1 komendą (localhost:4343):
npm start
# Otwórz http://127.0.0.1:4343/ (Fast Flip Feed + Health 43 sklepów + Flip Portfolio + Finanse PL/Cło + Hype Calendar)
# oraz http://127.0.0.1:4343/quick_flip.html (Quick-Flip Live Evaluator + przeciągnij read-only Bookmarklet na pasek zakładek!)

# Minuta 5 — Potwierdź pełną zieloną baterię 709 testów (+ 803 subtestów) + integralność JSON:
npm run test:all
```

> **Tip operacyjny:** Pełny dzienny rytm operatora, tabele sezonowe Q1–Q4, pułapki rozmiarowe marek, cło UK DDU vs UE, limit NDG 2026 (`10 813,50 zł`) oraz runbook awaryjny Circuit Breakera znajdziesz w [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zawiera Golden Release v8 (`ag-resell-master`)?
Jedna, spójna i produkcyjnie przetestowana platforma resellera **Perełki Unified Resell Master v8 (43 sklepy · 709 testów + 803 subtestów PASS)**:

1. **NOWOŚĆ FALI 8 — +10 topowych sklepów PL/EU pod resell (`scrapers/adapters/wave8_stores.py`, łącznie 43 sklepy!):**
   - **5 nowych sklepów PL (`pl_retail` → łącznie 19 PL):**
     - `skstore_pl` — **Sklep Koszykarza** (`skstore.eu`, PLN, darmowa wysyłka ≥ 299 zł)
     - `ataf_pl` — **ATAF** (`ataf.pl`, PLN, darmowa wysyłka ≥ 350 zł)
     - `chmielna20_pl` — **Chmielna20 Lab** (`chmielna20.pl`, PLN, darmowa wysyłka ≥ 350 zł)
     - `runcolors_pl` — **RunColors** (`runcolors.pl`, PLN, darmowa wysyłka ≥ 300 zł)
     - `basketzone_pl` — **BasketZone** (`basketzone.pl`, PLN, darmowa wysyłka ≥ 400 zł)
   - **5 nowych butików EU → PL (`eu_retail` → łącznie 21 EU/UK, 0% cła UE):**
     - `footshop_eu` — **Footshop** (`footshop.eu`, CZ/EU, EUR, wysyłka 9 € / gratis ≥ 140 €)
     - `queens_eu` — **Queens** (`queens.global`, CZ/EU, EUR, wysyłka 9 € / gratis ≥ 140 €)
     - `sneakerbaas_eu` — **Sneakerbaas** (`sneakerbaas.com`, NL/EU, EUR Shopify JSON, wysyłka 12,95 € / gratis ≥ 150 €)
     - `shinzo_eu` — **Shinzo Paris** (`shinzo.paris`, FR/EU, EUR, wysyłka 15 € / gratis ≥ 200 €)
     - `slamjam_eu` — **Slam Jam** (`slamjam.com`, IT/EU, EUR Shopify/Catalog JSON, wysyłka 15 € / gratis ≥ 250 €)
   - Wszystkie 10 adapterów implementują pełną kaskadę ekstrakcji **Shopify/Catalog JSON / `__NEXT_DATA__` → `JSON-LD` → Embedded JSON → HTML fallback**, pełny chaos-hardening (`_as_dict`, `_as_list`, odporność na `\x00`/BOM/uszkodzony JSON), zsynchronizowaną białą listę **40/40 domen retail** w `scripts/antifake_detector.js`, `scanner/resell_engine.py`, `scripts/import_cost_calc.js`, `scripts/quick_flip_bookmarklet.js`, `scanner/quick_flip.html` oraz `scanner/flip_dashboard.html`.

2. **NOWOŚĆ FALI 8 — 1-komendowy Lokalny Web Resell Command Center (`npm start`, `scripts/command_center_server.js`):**
   - Pure Node.js 22 (`node:http`, zero zewnętrznych zależności, wyłącznie localhost `127.0.0.1:4343`, tylko odczyt `GET`/`HEAD`, ścisła blokada path traversal `403`, nagłówki `nosniff`/`SAMEORIGIN`/`no-referrer`).
   - Automatycznie buduje i serwuje w jednym spójnym UI (`/` + `/quick_flip.html` + `/data.json`): **Fast Flip Feed + Health Dashboard 43 sklepów + Flip Portfolio Tracker + Finanse PL NDG/JDG & Cło UK/EU + Hype Calendar Q1–Q4 + Quick-Flip Live Evaluator & Bookmarklet**.
   - Udostępnia lekkie endpointy JSON API pod lokalną automatyzację: `/api/status`, `/api/stores`, `/api/health`, `/api/readiness`, `/api/hype`, `/api/portfolio`, `/api/deals`, `/api/quickflip`.
   - Wspiera `--port <N>`, `--out <dir>`, `--rebuild`, `--build-only` (`npm run command-center:build`).

3. **NOWOŚĆ FALI 8 — Sync Wave 6 Sizing/Chaos + Utwardzenie wszystkich 20 adapterów Wave 5 & Wave 8 + Hype Benchmark Valuation Rescue:**
   - Potwierdzono i przetestowano pełne scalenie `0330032` (poprawka NB UK→EU sizing, utwardzony `parse_price`, 6-markowa macierz rozmiarów i pakiet chaosu) + rozszerzono ochronę chaos/fuzz (`_as_dict`, sanitacja `\x00`/BOM) na wszystkie 10 adapterów z Fali 5 (`scrapers/adapters/extra_stores.py`) oraz 10 adapterów z Fali 8 (`scrapers/adapters/wave8_stores.py`).
   - Naprawiono ślepą plamkę w `scrapers/arbitrage.py`: dla potwierdzonych hype'owych modeli powyżej retailu z `data/resell_benchmarks.json` (np. Air Jordan 4 Military Black `DH6927-111`), brak oferty P2P w bieżącym skanie nie zaniża już wyceny do `0.85 × retail`!

4. **Fala 7 — Live Readiness Switchboard (`scripts/live_readiness_check.js`, `npm run check:live-ready`):**
   - 5 automatycznych bramek Pre-Flight przed pierwszym żywym skanem (`.env` z maskowaniem sekretów, 43 sklepy, Circuit Breaker, Top 50 Benchmarks / `.gitignore`, Sniper `--dry-run`) z jednoznacznym werdyktem **`🟢 GO` / `🟡 GO (Z OSTRZEŻENIAMI)` / `🔴 NO-GO`**.

5. **Fala 7 — Seasonal Hype Calendar (Q1–Q4) & EU Size-Value Heatmap (`scripts/hype_calendar.js`, `npm run hype:calendar` + Zakładka 4 UI):**
   - Macierz popytu Q1–Q4 dla 10 sylwetek wszystkich 6 marek + wizualna mapa opłacalności rozmiarów EU (`35.5` → `48.5`) w zakładce **`📅 Hype Calendar & Mapa EU`** oraz praktyczny podręcznik operatora [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md).

6. **Modularna architektura 43 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **PL retail (19):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu`, `Sklep Koszykarza (skstore.eu)`, `ATAF`, `Chmielna20 Lab`, `RunColors`, `BasketZone`.
   - **EU / UK → PL (21):** `BSTN`, `END. Clothing`, `SNS`, `Asphaltgold`, `SVD`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK GBP)`, `size? (UK GBP)`, `Courir (FR)`, `AFEW (DE)`, `43einhalb (DE)`, `Overkill (DE)`, `Naked Copenhagen (DK)`, `Kith Europe`, `Footshop (CZ)`, `Queens (CZ)`, `Sneakerbaas (NL)`, `Shinzo Paris (FR)`, `Slam Jam (IT)`.
   - **Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie`.

7. **Quick-Flip Live Evaluator + Bezpieczny Read-Only Browser Bookmarklet (`scanner/quick_flip.html` + `scripts/quick_flip_*.js`):**
   - Werdykt w 1 s (`KUP` / `NEGOCJUJ` + kontroferta / `OMIŃ`), 100% read-only Bookmarklet (0 `cookie`/`localStorage`/`eval`/`fetch`), pełny parytet **40/40 domen retail** + 6-markowej macierzy rozmiarowej w przeglądarce i automatyczny deploy obok `index.html` przez [`scanner/page7.py`](scanner/page7.py), [`scrapers/dashboard.py`](scrapers/dashboard.py) i [`scripts/command_center_server.js`](scripts/command_center_server.js).

8. **Per-Store Circuit Breaker & Graceful Degradation (`scripts/circuit_breaker.js`):**
   - 3-stanowa maszyna per sklep (`CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED`), pomijanie `OPEN` w `0 ms` / `0` żądań HTTP, 1-URL 0-retry sonda `HALF_OPEN`, izolacja wyjątków `try/except`, `massOutageDetected` (≥ 65%), cache `data/circuit_breaker.json` w `.github/workflows/scan.yml`, chipy `⏸ COOLDOWN Xm` w Health Dashboardzie i sekcja w `Daily Digest`.

9. **Finanse Resellera PL, Cło UK vs UE & Win-Rate Leaderboard (`scripts/resell_tax_pl.js`, `scripts/import_cost_calc.js`, `scripts/store_leaderboard.js`):**
   - Limit NDG 2026 kwartalny (`10 813,50 zł`) & 2025 miesięczny (`3 499,50 zł`), alerty 70/85/95/100%, DAC7, VAT (`240 000 zł`), eksport **CSV UTF-8 BOM**, kalkulator cła UK DDU vs UE (ze wszystkimi nowymi butikami EU Fali 8!) i Win-Rate Leaderboard w zakładce 3 UI.

10. **1-komendowe CLI (`package.json` `v8.0.0` + `scripts/perelki_cli.js`) & Utwardzone CI/CD:**
    - Wszystkie 3 workflowy ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) walidują **21 skryptów JS**, **3 aplikacje HTML** (`board7.html`, `flip_dashboard.html`, `quick_flip.html`), **9 pakietów testów Node.js**, cały pakiet **590 testów Python**, **43 sklepy**, 50 benchmarków, 6 plików `data/*.json` i zero wycieków sekretów.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3–8 — 25 naprawionych / utwardzonych obszary)

| # | Fala | Lokalizacja | Problem wykryty w Code Review | Wdrożona poprawka |
|---|---|---|---|---|
| 1–16 | Fale 3–5 | `resell_engine.py`, `arbitrage.py`, `antifake_detector.js`, `pricing_bridge.py`, `daily_digest.js`, `sniper_alerts.js`, `runner.py`, CI | Pełna unifikacja silników: `matched_urls`, 7 platform, wyjątek `is_limited_hype`, `cmp.ranked`, `proof="benchmark"`, P2P fake/BRICK eclipse fix, propagacja `antiFakeBlocked` w `priceDiff.sniperQueue`. | Wszystko naprawione i zablokowane testami regresyjnymi. |
| 17–20 | Fala 6 & Golden | `circuit_breaker.js`, `runner.py`, `quick_flip.html`, `page7.py`, `board7.html` | Ochrona floty sklepów przed powtarzającymi się 403/429/timeoutami + eliminacja driftu Quick-Flip HTML + deploy obok `index.html`. | Wdrożono 3-stanowy Per-Store Circuit Breaker, przebudowano `quick_flip.html` i podpięto nawigację `#linkQuickFlip`. |
| 21–22 | Fala 7 | `live_readiness_check.js`, `hype_calendar.js`, `brand_size_matrix.js`, `scrapers/sizes.py` | Bramka Pre-Flight GO/NO-GO z maskowaniem sekretów, Hype Calendar Q1–Q4 + Mapa EU oraz scalenie macierzy rozmiarów 6 marek (`0330032`). | Czysto scalono (`f315e5a`), dodano Zakładkę 4 UI i `AG_RESELLER_PLAYBOOK.md`. |
| 23 | Fala 8 | `scrapers/adapters/extra_stores.py` + `scrapers/adapters/wave8_stores.py` | 10 adapterów z Fali 5 nie posiadało pełnych strażników `_as_dict` i sanitacji `\x00`/BOM obecnych po Fali 6. | Utwardzono wszystkie 10 adapterów Fali 5 oraz wszystkie 10 nowych adapterów Fali 8 (0 crashy w testach chaos/fuzz!). |
| 24 | Fala 8 | `scrapers/arbitrage.py` (hype benchmark valuation) | Przy braku komparacji P2P w danym skanie wycena hype'owych par z `resell_benchmarks.json` (np. AJ4 Military Black) spadała do `0.85 × retail`, ukrywając realne restocki retail. | Dodano rescue z `data/resell_benchmarks.json` dla potwierdzonych par `market_resale_pln > retail_pln`. |
| 25 | Fala 8 | `scripts/command_center_server.js` + `daily_digest.js` + `sniper_alerts.js` | Brak 1-komendowego lokalnego serwera Command Center oraz sztywne stopki `33 Sklepy` w embedach Discord. | Dodano bezpieczny localhost-only `npm start` (`127.0.0.1:4343`, 8 endpointów `/api/*`, `Content-Length` dla `HEAD`, blokada traversal `403`) i zaktualizowano stopki na dynamiczne `v8 • 43 Sklepy`. |

---

## 3. Ostateczny Audyt Bezpieczeństwa i Jakości — Wyniki Testów (709 testów — 100% ZIELONE)

- **`npm run test:all`** → **PASS (exit code 0)**:
  - **`npm run lint:js`** → `node --check` na wszystkich **21 skryptach JS** + inline `<script>` we wszystkich **3 aplikacjach HTML** (`scanner/board7.html`, `scanner/flip_dashboard.html`, `scanner/quick_flip.html`) + walidacja **43 sklepów** (`config/stores.json`) i **50 modeli** (`data/resell_benchmarks.json`) → **OK**.
  - **`node --test`** (wszystkie **9 pakietów**: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`, `test_quick_flip_evaluator`, `test_brand_size_matrix_and_chaos`, `test_wave7_readiness_and_hype`, `test_wave8_command_center_and_stores`) → **119/119 PASS**.
  - **`python3 -m unittest discover -s tests`** → **590/590 OK** (w tym 38 nowych testów Fali 8 pokrywających wszystkie 10 nowych adapterów, chaos/fuzz 20 adapterów, sizing, arbitraż, Circuit Breaker i build Command Center).
  - **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -m pytest -q`** → **590 passed, 803 subtests passed**.
- **Łącznie:** **709 testów (+ 803 subtestów) — 0 błędów, 0 pominiętych**.
- **`npm run check:live-ready`** → **4/5 PASS, 1/5 WARN (brak opcjonalnego `.env`), 0 FAIL → `GO_WITH_WARNINGS`** (43/43 sklepy aktywne, 43/43 CLOSED w Circuit Breakerze + podgląd Sniper `--dry-run`).
- **Public-repo security audit:** **0** wycieków sekretów, **0** markerów konfliktu, **100%** read-only Bookmarklet, ścisłe nagłówki CSP w 3 aplikacjach HTML, localhost-only read-only Command Center server (`405` na zapis, `403` na path traversal).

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
   npm run check:live-ready
   npm run test:all
   git push origin main
   ```

### Krok 2 — Lokalny Web Resell Command Center (`npm start`) i Automatyzacja `cron`
```bash
# Uruchom pełny panel Command Center lokalnie na http://127.0.0.1:4343/
npm start
```
```bash
# Aktualizacja na serwerze Linux:
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run check:live-ready && npm run scan:health && npm run test:all"
```
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
```

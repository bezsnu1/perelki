# Pull Request: Unified Resell Master — Golden Release v7 (`ag-resell-master`)

> **Release Branch:** `ag-resell-master` → docelowo `main` (**Golden Release — Fale 1–7**)  
> **Połączone gałęzie (kompletna unifikacja):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b` + `005ac3d` + `0330032`: Finanse PL, Cło UK/EU, Leaderboard, Quick-Flip & Bookmarklet, **Brand-Specific Sneaker Sizing Matrix 6 marek + Chaos/Fuzz Resilience**) + **Per-Store Circuit Breaker** + **Fala 7: Live Readiness Switchboard, Seasonal Hype Calendar & Reseller Playbook**  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI oraz testami Golden Release.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` z pustym `dependencies` / `devDependencies`, czysty Node.js 22).  
> **Podręcznik operatora:** zobacz [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md).

---

## ⚡ Co zrobić w pierwszych 5 minutach po mergu: `npm run check:live-ready` & `npm run scan:health`

Po zmergowaniu `ag-resell-master` do `main` wykonaj dokładnie te **5 kroków (ok. 5 minut)**:

```bash
# Minuta 1 — Pobierz Golden Release, skopiuj .env i odpal Live Readiness Switchboard (GO / NO-GO):
git checkout main && git pull --ff-only origin main
cp .env.example .env
# (opcjonalnie wpisz TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL)
npm run check:live-ready

# Minuta 2 — Zweryfikuj 33 skonfigurowane sklepy + stan Circuit Breakera:
npm run scan:health
npm run circuit:status

# Minuta 3 — Odpal szybki testowy skan + podgląd alertów bez wysyłki:
npm run scan:all -- --stores halfprice_pl,bstn_eu,eobuwie_pl
npm run scan:health
npm run alerts:dry-run

# Minuta 4 — Sprawdź Kalendarz Sezonowy Q1–Q4 i zainstaluj Bookmarklet Quick-Flip:
npm run hype:calendar
npm run quickflip:eval -- --price 275 --currency PLN --source vinted --sku DD1391-100 --size 43
# Otwórz stronę główną (GitHub Pages lub build_master/index.html),
# kliknij „🎯 Quick-Flip & Bookmarklet ↗” (quick_flip.html) i przeciągnij przycisk Bookmarkletu na pasek zakładek!

# Minuta 5 — Potwierdź pełną zieloną baterię 636 testów + integralność JSON:
npm run test:all
```

> **Tip operacyjny:** Pełny dzienny rytm operatora, tabele sezonowe Q1–Q4, pułapki rozmiarowe marek, cło UK DDU vs UE, limit NDG 2026 (`10 813,50 zł`) oraz runbook awaryjny Circuit Breakera znajdziesz w [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zawiera Golden Release v7 (`ag-resell-master`)?
Jedna, spójna i produkcyjnie przetestowana platforma resellera **Perełki Unified Resell Master v7 (636 testów + 643 subtestów PASS)**:

1. **NOWOŚĆ FALI 7 — Live Readiness Switchboard (`scripts/live_readiness_check.js`, `npm run check:live-ready`):**
   - 5 automatycznych bramek Pre-Flight przed pierwszym żywym skanem:
     1. Walidacja `.env` (Telegram token + chat ID, Discord webhook HTTPS, bezpieczne widełki kursów `FX_EUR_PLN`/`FX_GBP_PLN`/`FX_USD_PLN`, progi Sniper, `ENABLED_BRANDS`) — **zawsze maskuje sekrety (`SET (masked)`), nigdy nie wypisuje surowych tokenów!**
     2. Pełny audyt formatu wszystkich **33 sklepów** w `config/stores.json`.
     3. Walidacja progów i bieżącego stanu **Per-Store Circuit Breakera** (wykrywa uszkodzony JSON i `massOutageDetected`).
     4. Integralność **Top 50 Benchmarks**, SKU Cache oraz ochrony `.gitignore`.
     5. Bezpieczny podgląd wiadomości alertu **Sniper `--dry-run`** (Telegram HTML + Discord Embed, 0 zapytań sieciowych, brak mutacji `data/alert_history.json`).
   - Zwraca jednoznaczny werdykt **`🟢 GO`** / **`🟡 GO (Z OSTRZEŻENIAMI)`** / **`🔴 NO-GO`** (tryb `--strict` wymusza `NO-GO` przy ostrzeżeniach, tryb `--json` pod automatyzację).

2. **NOWOŚĆ FALI 7 — Seasonal Hype Calendar (Q1–Q4) & EU Size-Value Heatmap (`scripts/hype_calendar.js`, `npm run hype:calendar` + Zakładka 4 UI):**
   - **10 kluczowych sylwetek ze wszystkich 6 marek:** Nike Dunk Low, Air Jordan 1, Air Jordan 4, New Balance 2002R, New Balance 9060, New Balance 1906R/990v6, Asics Gel-Kayano 14/Gel-NYC/GT-2160, Salomon XT-6/GTX/ACS Pro, adidas Samba/Gazelle/Spezial, adidas Campus 00s.
   - Macierz popytu Q1–Q4 (`0–100`), mnożnik sezonowy ceny, automatyczne rekomendacje **`🔥 SZCZYT — SPRZEDAWAJ`** vs **`🛒 AKUMULUJ (DOŁEK)`**.
   - **Wizualna Mapa Opłacalności Rozmiarów EU (`35.5` → `48.5`)** w nowej zakładce **`📅 Hype Calendar & Mapa EU`** (`#tabBtnHype` / `#viewHype`) w [`scanner/flip_dashboard.html`](scanner/flip_dashboard.html).

3. **NOWOŚĆ FALI 7 — Scalenie Brand-Specific Sneaker Sizing Matrix (6 marek) + Chaos/Fuzz Resilience (`0330032`):**
   - Dedykowana macierz rozmiarowa JS (`scripts/brand_size_matrix.js`, `npm run sizing:matrix`) + parytet w Pythonie (`scrapers/sizes.py`) dla wszystkich **6 marek**: Nike/Jordan (`+1.5 US` WMNS), adidas & Salomon (`1/3` i `2/3`, `+1.0 US` WMNS), New Balance (`UK = US - 0.5`, bez EU 41/43.5/46), Asics (`UK = US - 1.0`, bez EU 41/43/45.5 — `US 9.5 = EU 43.5`), twarda detekcja pułapki `GS_YOUTH_TRAP` (`3.5Y–7Y`) oraz deterministyczny pakiet 120-iteracyjnego fuzzingu i testów chaosu (`tests/test_brand_size_matrix_and_chaos.test.js`, `tests/test_chaos_resilience.py`).
   - `scanner/quick_flip.html` przebudowany przez `npm run quickflip:build` — zawiera jednocześnie `brand_size_matrix.js` oraz wszystkie **30 domen retail**!

4. **NOWOŚĆ FALI 7 — Praktyczny Podręcznik Operatora (`AG_RESELLER_PLAYBOOK.md`):**
   - Kompletna instrukcja operacyjna: Pre-Flight 5 minut, dzienny rytm 15 min, tabela sezonowa Q1–Q4, pułapki rozmiarowe marek, cło UK DDU vs UE, Anti-Fake, NDG 2026 & DAC7, runbook Circuit Breakera i ściągawka komend CLI.

5. **Modularna architektura 33 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **PL retail (14):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu`.
   - **EU / UK → PL (16):** `BSTN`, `END. Clothing`, `SNS`, `Asphaltgold`, `SVD`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK GBP)`, `size? (UK GBP)`, `Courir (FR)`, `AFEW (DE)`, `43einhalb (DE)`, `Overkill (DE)`, `Naked Copenhagen (DK)`, `Kith Europe`.
   - **Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie`.

6. **Quick-Flip Live Evaluator + Bezpieczny Read-Only Browser Bookmarklet (`scanner/quick_flip.html` + `scripts/quick_flip_*.js`):**
   - Werdykt w 1 s (`KUP` / `NEGOCJUJ` + kontroferta / `OMIŃ`), 100% read-only Bookmarklet (0 `cookie`/`localStorage`/`eval`/`fetch`), pełny parytet 30 domen retail + 6-markowej macierzy rozmiarowej w przeglądarce i automatyczny deploy obok `index.html` przez [`scanner/page7.py`](scanner/page7.py) (`scripts/build_site.py` → GitHub Pages) i [`scrapers/dashboard.py`](scrapers/dashboard.py) z linkiem `#linkQuickFlip` w [`scanner/board7.html`](scanner/board7.html) i [`scanner/flip_dashboard.html`](scanner/flip_dashboard.html).

7. **Per-Store Circuit Breaker & Graceful Degradation (`scripts/circuit_breaker.js`):**
   - 3-stanowa maszyna per sklep (`CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED`), pomijanie `OPEN` w `0 ms` / `0` żądań HTTP, 1-URL 0-retry sonda `HALF_OPEN`, izolacja wyjątków `try/except`, `massOutageDetected` (≥ 65%), cache `data/circuit_breaker.json` w `.github/workflows/scan.yml`, chipy `⏸ COOLDOWN Xm` w Health Dashboardzie i sekcja w `Daily Digest`.

8. **Finanse Resellera PL, Cło UK vs UE & Win-Rate Leaderboard (`scripts/resell_tax_pl.js`, `scripts/import_cost_calc.js`, `scripts/store_leaderboard.js`):**
   - Limit NDG 2026 kwartalny (`10 813,50 zł`) & 2025 miesięczny (`3 499,50 zł`), alerty 70/85/95/100%, DAC7, VAT (`240 000 zł`), porównywarka 4 form opodatkowania, eksport **CSV UTF-8 BOM**, kalkulator cła UK DDU vs UE i Win-Rate Leaderboard w zakładce 3 UI.

9. **6-markowy ekstraktor SKU + 5-filarowy Anti-Fake (30 domen) + 6 Platform + Top 50 Benchmarks + Price-Drop/Restock (`price_diff_tracker.js`) + Sniper Alerts + Daily Digest:**
   - Pełny łańcuch od skanu 33 sklepów po natychmiastowe alerty Telegram/Discord i codzienny raport rynku.

10. **1-komendowe CLI (`package.json` + `scripts/perelki_cli.js`) & Utwardzone CI/CD:**
    - Wszystkie 3 workflowy ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) walidują **20 skryptów JS**, **3 aplikacje HTML** (`board7.html`, `flip_dashboard.html`, `quick_flip.html`), **8 pakietów testów Node.js**, cały pakiet **552 testów Python**, 33 sklepy, 50 benchmarków, 6 plików `data/*.json` i zero wycieków sekretów.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3–7 — 22 naprawione / utwardzone obszary)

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
| 19 | Golden | `scanner/quick_flip.html` (stale Anti-Fake bundle drift) | Po scaleniu `005ac3d` zbudowany `scanner/quick_flip.html` zawierał starszą wersję `antifake_detector.js` bez 8 domen z Fali 5. | Przebudowano `scanner/quick_flip.html` przez `npm run quickflip:build` — 100% parytet **30/30 domen retail**. |
| 20 | Golden | `scanner/page7.py` + `scanner/board7.html` | `scripts/build_site.py` (`page7.py`) nie kopiował `quick_flip.html` do `build7/`, a `board7.html` nie miał linku nawigacyjnego. | Dodano automatyczny deploy `quick_flip.html` w `page7.py` i link `#linkQuickFlip` w `board7.html`. |
| 21 | Fala 7 | `scripts/live_readiness_check.js` + `scripts/hype_calendar.js` + `scanner/flip_dashboard.html` | Brakowało pojedynczej bramki Pre-Flight GO/NO-GO z bezpiecznym maskowaniem sekretów oraz sezonowej mapy popytu Q1–Q4 i rozmiarów EU. | Dodano `live_readiness_check.js` (`npm run check:live-ready`), `hype_calendar.js` (`npm run hype:calendar`), zakładkę 4 UI i `AG_RESELLER_PLAYBOOK.md`. |
| 22 | Fala 7 | Merge `0330032` (`brand_size_matrix.js` + `scrapers/sizes.py` + `scanner/quick_flip.html`) | Scalenie macierzy rozmiarów 6 marek wymagało rozwiązania konfliktu w `scrapers/sizes.py`, przebudowy `quick_flip.html` (aby zachować zarówno 30 domen retail, jak i `brand_size_matrix.js`) oraz wpięcia do CI/CLI. | Czysto scalono (`f315e5a`), przebudowano `quick_flip.html` (`262 KB`) i wpięto wszystkie 20 skryptów JS + 8 pakietów testów Node.js do CLI i CI/CD. |

---

## 3. Ostateczny Audyt Bezpieczeństwa i Jakości — Wyniki Testów (636 testów — 100% ZIELONE)

- **`npm run test:all`** → **PASS (exit code 0)**:
  - **`npm run lint:js`** → `node --check` na wszystkich **20 skryptach JS** + inline `<script>` we wszystkich **3 aplikacjach HTML** (`scanner/board7.html`, `scanner/flip_dashboard.html`, `scanner/quick_flip.html`) + walidacja **33 sklepów** (`config/stores.json`) i **50 modeli** (`data/resell_benchmarks.json`) → **OK**.
  - **`node --test`** (wszystkie **8 pakietów**: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`, `test_quick_flip_evaluator`, `test_brand_size_matrix_and_chaos`, `test_wave7_readiness_and_hype`) → **84/84 PASS**.
  - **`python3 -m unittest discover -s tests`** → **552/552 OK** (w tym 25 testów Fali 6, 22 testy Golden Release, 15 testów chaosu/fuzzingu i 12 testów integracyjnych Fali 7).
  - **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -m pytest -q`** → **552 passed, 643 subtests passed**.
- **Łącznie:** **636 testów (+ 643 subtestów) — 0 błędów, 0 pominiętych**.
- **`npm run check:live-ready`** → **4/5 PASS, 1/5 WARN (brak opcjonalnego `.env`), 0 FAIL → `GO_WITH_WARNINGS`** + poprawny podgląd Sniper `--dry-run`.
- **Public-repo security audit:** **0** wycieków sekretów, **0** markerów konfliktu, **100%** read-only Bookmarklet, ścisłe nagłówki CSP w 3 aplikacjach HTML.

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

### Krok 2 — Aktualizacja serwera Linux i automatyzacja `cron`
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run check:live-ready && npm run scan:health && npm run test:all"
```
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
```

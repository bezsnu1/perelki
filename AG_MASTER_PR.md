# Pull Request: Unified Resell Master v4 (`ag-resell-master`) — Finalna Unifikacja Całego Skanera Perełki

> **Release Branch:** `ag-resell-master` → docelowo `main`  
> **Połączone gałęzie (Fale 1–4):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + Finalna Unifikacja & Daily Digest  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + szablon `.env.example`, chronione automatycznym skanerem sekretów w CI.  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz zero zewnętrznych paczek npm (czysty Node.js 22).

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zmienia ten PR?
Ten PR scala w **jedną kompletną, spójną i produkcyjnie przetestowaną platformę resellera Perełki** wszystkie dotychczasowe gałęzie rozwojowe:

1. **Modularna architektura 23 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **Warstwa 1 — PL sklepy i outlety (12):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`.
   - **Warstwa 2 — EU z wysyłką do PL (8):** `BSTN`, `END. Clothing (Sale — Algolia/__NEXT_DATA__)`, `SNS (Sneakersnstuff)`, `Asphaltgold`, `SVD (Sivasdescalzo)`, `Solebox`, `Foot Locker EU`, `ASOS` — z automatycznym przelicznikiem `EUR/GBP/USD → PLN` oraz kalkulacją wysyłki i progu darmowej dostawy.
   - **Warstwa 3 — Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie` — z deduplikacją ofert promowanych oraz ochroną przed podróbkami, rzeczami używanymi i rozmiarówką dziecięcą `GS/TD/PS`.
   - Wspólny interfejs `StoreAdapter`, `NormalizedOffer`, `RateLimitedHttpClient` (rate-limiter per domena, rotacja nagłówków, retry/backoff `429`/`5xx`/timeout, szybki stop na `403`), mapowanie rozmiarów `US/UK/CM/JP → EU` oraz automatyczny **Health Monitor** (`green` / `yellow` / `red`).

2. **6-markowy ekstraktor kodów SKU (`scripts/sku_extractor.js` + `scrapers/sku.py`):**
   - Konfigurowalne wsparcie dla **Nike**, **Jordan**, **adidas**, **New Balance** (`2002R`, `9060`, `1906R`, `550`, `990v6`), **Asics** (`Gel-Kayano 14`, `Gel-NYC`, `GT-2160`) i **Salomon** (`XT-6`, `ACS Pro`).
   - 100% parytet między Node.js a Pythonem + twarda ochrona przed false-positives (`SS2025`, `FW2026`, `EU2025`, `PL1234`, `GT2160`, EAN-y, UUID-y, `?srsltid=`, `antyelektrostatyczne`).

3. **5-filarowy Silnik Wykrywania Fake'ów i Replik (`scripts/antifake_detector.js`) + Mostek Python (`scrapers/pricing_bridge.py`):**
   - Ocenia każde ogłoszenie w skali ryzyka `0–100` (`Safety Score = 100 - risk`) i wydaje jednoznaczny werdykt: **`SAFE` (`0–24`)**, **`CAUTION` (`25–49`)**, **`HIGH_RISK` (`50–74`)**, **`LIKELY_FAKE` (`75–100`)**.
   - **5 filarów analizy:**
     1. Słowa kluczowe replik/batchy (`1:1`, `UA` z ochroną dla *Under Armour* i *Ukrainy*, `PK`, `LJR`, `GX`, `M batch`, `PandaBuy`, `HagoBuy`, `Yupoo`, `replika`, `zamiennik`) + klasyczne polskie wymówki (*„bez pudełka i paragonu”*, *„prezent bez dowodu zakupu”*),
     2. Anomalie cenowe na rynku wtórnym (`< 35%` mediany rynkowej dla modeli hyped) z pełną białą listą wszystkich 20 autoryzowanych sklepów retail PL/EU (`AUTHORIZED_RETAIL_DOMAINS`),
     3. Walidacja spójności SKU (format, niezgodność modelu/kolorystyki, prefiksy dziecięce `GS/PS/TD` sprzedawane jako dorosłe EU 41–46),
     4. Sygnały scamu poza platformą (`BLIK`, `WhatsApp`, `Telegram`, dropshipping `14–21 dni`, „wszystkie rozmiary”, brak zdjęć metki/pudełka/szwów),
     5. Krzyżowa weryfikacja z bazą Top 50 modeli (`fake_risk_level`).
   - Bezpośrednio sprzężony z głównym scoringiem okazji (`scrapers/arbitrage.py`): oferty `HIGH_RISK` / `LIKELY_FAKE` dostają automatycznie `isRisky = true`, `resellScore <= 20`, `grade = "C"`, trafiają na blokadę w Sniper Alerts i Daily Digest; `CAUTION` nakłada karę `-10 pkt` i generuje checklistę Legit Check (`antiFakeChecks`).

4. **Kalkulator Prowizji 6 Platform PL/EU + 6 Trybów Podatkowych (`scripts/platform_fees.js`) + Top 50 Resell Benchmarks (`data/resell_benchmarks.json`):**
   - Precyzyjne modelowanie realnego zysku netto PLN i ROI % na **6 platformach resellu**: `Vinted PL` (0% prowizji sprzedawcy), `OLX PL`, `Allegro Lokalnie` (z limitem opłaty 50 zł), `StockX` (poziomy 1–5 + min. 22 zł + opłata płatnicza + wysyłka), `GOAT` (zależne od seller rating + wysyłka), `Klekt / Restocks` (wraz z weryfikacją wymogu `DS + oryginalny box` i kosztów zwrotu PL/EU/UK).
   - Obsługa **6 polskich reżimów podatkowych** (`none`, `private_6m`, `ryczalt_3`, `ndg_pit12`, `jdg_skala`, `jdg_liniowy`) oraz matematyczny solver `solveBuyThresholds()` (wyznaczający dokładny **Break-Even Buy Price** i **Target Buy Price**).
   - Kuratorowana baza **Top 50 modeli resellu (`data/resell_benchmarks.json`)** obejmująca wszystkie 6 marek (`Nike: 14`, `Jordan: 10`, `adidas: 10`, `New Balance: 8`, `Asics: 4`, `Salomon: 4`) z rozbiciem na rozmiary `HOT / MID / BRICK`, `market_resale_pln`, `break_even_buy_pln`, `target_buy_pln` oraz `est_sell_days`.
   - Automatyczny **Optimal Platform Ranker**: dla każdej okazji wyznacza najbardziej dochodową platformę sprzedaży (`bestPlatform`, `bestNetProfitPLN`, `bestRoiPct`, pełny `platformRanking`) i pozwala wyceniać okazje z pojedynczego sklepu także przez `matchType = "benchmark"` (`proof = "benchmark"`).

5. **Zunifikowany Cross-Store Arbitrage + Resell Profit & Liquidity Engine (`scrapers/arbitrage.py` + `scanner/resell_engine.py` + `scanner/sku_cache.py`):**
   - Grupuje pary po SKU między wszystkimi 23 sklepami niezależnie od Google Lens, z fallbackiem na historyczny `SkuPriceCache` (`data/sku_price_cache.json`) oraz bazę Top 50 Benchmarks.
   - Pełny **Size Curve Scoring (`HOT` / `MID` / `BRICK`)** z bezpiecznikiem na rozmiary `BRICK` (`resellScore <= 42`, `grade = "C"`), **Anti-Trap Filter** (GS/PS/TD, `NO_BOX`, `B_GRADE`, `USED`, mismatch Google Lens) i **Composite Resell Score (0–100)**.

6. **Real-Time Sniper Alerts (`scripts/sniper_alerts.js` + `scanner/resell_alerts.py`):**
   - Telegram Bot API + Discord Webhook wyłącznie przez `.env`.
   - Bramki na `SNIPER_MIN_PROFIT_PLN`, `SNIPER_MIN_ROI_PCT`, `SNIPER_MIN_RESELL_SCORE`, rozmiary `HOT`, **twarda blokada ofert oznaczonych przez Anti-Fake (`antiFakeBlocked` / `antiFakeRiskScore >= 50`)**, `isRisky` i `BRICK`, atomowy cooldown w `data/alert_history.json` (z re-alertem przy spadku ceny ≥ 10%) oraz odznaki `🛡️ Anti-Fake` + `🎯 Optymalna platforma` + 1-klikowe linki SKU do **StockX, Vinted PL, GOAT i Klekt**.

7. **Resell Flip Portfolio & Profit Tracker (`scripts/flip_tracker.js` + zakładka `💼 Flip Portfolio & Zyski` w UI):**
   - Pełne śledzenie zakupów i sprzedaży (`in_stock` / `listed` / `sold` / `returned`), profile prowizji, wyliczanie zysku netto PLN, ROI %, czasu obrotu (`holdDays`), Win Rate %, zamrożonego kapitału, podsumowań miesięcznych (`YYYY-MM`) i rankingu modeli/sklepów.
   - 100% zgodność JSON między UI (`localStorage`) a CLI (`data/flip_portfolio.json`), eksport CSV (RFC-4180) oraz zamknięta pętla uczenia rynku (`SkuPriceCache.ingest_flip_portfolio()` z wagą `1.50` dla `sold_real`).

8. **NOWOŚĆ — Daily Resell Market Digest (`scripts/daily_digest.js`):**
   - Generuje codzienny, zwięzły raport rynku w 4 formatach (**Markdown**, **Telegram HTML** ≤ 4096 znaków, **Discord Embed** ≤ 1024 znaki/pole, **JSON**) z opcjonalną wysyłką `--send` przez `.env`:
     1. **Top 10 najbardziej zyskownych perełek z ostatnich 24h** (z wykluczeniem fake'ów i pułapek, wraz z zyskiem netto, ROI %, Anti-Fake Score, optymalną platformą sprzedaży i rozmiarami HOT),
     2. **Największe spadki cen per SKU** (porównanie 24h z poprzednim snapshotem `--prev` lub spadek względem mediany rynkowej / RRP),
     3. **Raport zdrowia wszystkich 23 sklepów** (ranking sklepów dających najwięcej perełek + lista sklepów `🟡`/`🔴` wymagających naprawy z polskimi wskazówkami diagnostycznymi dla `http_403`, `http_429`, `timeout`, `zero_offers`, `parse_error`),
     4. **Statystyki z Flip Portfolio Trackera** (realny zysk netto, ROI %, czas obrotu, zamrożony kapitał, top model, top sklep, bilans miesięczny).

9. **Unified v4 Fast Flip Feed, Health & Portfolio Dashboard (`scanner/flip_dashboard.html`):**
   - Domyślny tryb wyceny **`Wycena: Optymalna (Auto)`** (automatycznie wybiera najlepszą platformę dla każdej pary) + możliwość przełączenia na dowolną z 7 platform ręcznie.
   - Filtr **`✅ Tylko Anti-Fake SAFE`**, kolorowe odznaki **`🛡️ SAFE / CAUTION / HIGH_RISK / LIKELY_FAKE`**, odznaka **`🎯 Optymalna platforma`**, odznaka **`📊 Top 50 Target`** (gdy koszt ≤ `target_buy_pln`), pasek checklisty Legit Check (`.lc-bar`), kafel KPI **`🛡️ Fake zablok.`** oraz 1-klik **`+ Portfolio`** i kopiowanie SKU.

10. **Utwardzone GitHub Actions CI/CD (`.github/workflows/ci.yml`, `scan.yml`, `deploy-site.yml`):**
    - `ci.yml`: pełna bateria testów Python (`unittest`) + Node.js (`test_js_tools.test.js` + `test_antifake_and_pricing.test.js`), `node --check` na wszystkich **8 skryptach JS** i inline `<script>` w obu dashboardach HTML, walidacja integralności `data/resell_benchmarks.json` (50 modeli) i wszystkich plików JSON w `data/` (`merge_data_json.py --verify`) oraz automatyczny **skaner wycieku sekretów**.
    - `scan.yml` i `deploy-site.yml`: przypięty Python 3.12 + Node.js 22, grupy `concurrency` (`cancel-in-progress: false`), weryfikacja JSON przed publikacją i bezkonfliktowy plumbing push z retry.

---

## 2. Wyniki surowego Staff Engineer Code Review (Fale 3 + 4 — 11 naprawionych usterek)

Podczas audytu scalonego kodu wszystkich gałęzi zidentyfikowałem i naprawiłem **11 realnych błędów produkcyjnych**:

| # | Fala | Lokalizacja | Problem wykryty w Code Review | Wdrożona poprawka |
|---|---|---|---|---|
| 1 | Fala 3 | `scanner/resell_engine.py` (`check_lens_mismatch`) | Funkcja sprawdzała tylko `live_stores` i `stores`, pomijając klucz `matched_urls` emitowany przez `lens_extractor.js` i `code_extractor.js`. | Dodano pełny odczyt `rec.get("matched_urls")` (tytuły, nazwy i URL-e) i pokryto testami `test_25` oraz `test_26`. |
| 2 | Fala 3 | `scanner/resell_engine.py` (`TRUSTED_RETAIL_DOMAINS`) | Brakowało 10 autoryzowanych domen retail z Fali 2 (`bstn.com`, `endclothing.com`, `sivasdescalzo.com`, `solebox.com`, `ws2.pl`, `worldbox.pl`, `footlocker.eu`, `footlocker.de`, `asos.com`, `eobuwie.pl`). | Dodano wszystkie 10 domen do `TRUSTED_RETAIL_DOMAINS` (`test_04`). |
| 3 | Fala 3 | `scanner/resell_engine.py` (`PLATFORMS`, `compare_platforms`) | Brakowało profili `goat` i `klekt`, a `compare_platforms()` pomijało również `olx`. | Dodano `goat` i `klekt` (z wymogiem `requires_ds_box=True`) oraz pełne porównanie 7 platform. |
| 4 | Fala 3 | `scanner/resell_engine.py` (`is_limited_hype`) | Bezpiecznik RRP (`0.90 × RRP`) przycinał wyceny topowych modeli 2025/2026 (`Protection Pack`, `Gel-Kayano 14`, `XT-6`, `990v6`, `9060`, `Gel-NYC`). | Rozszerzono wyjątek `is_limited_hype` (`test_36`). |
| 5 | Fala 3 | `scrapers/arbitrage.py` | Brak deterministycznego parametru `now` uzależniał testy TTL `SkuPriceCache` od zegara systemowego, a arbitraż nie wykorzystywał pełnego silnika `resell_engine`. | Zintegrowano `resell_engine.evaluate_offer()` + `SkuPriceCache` + deterministyczny `now`. |
| 6 | Fala 3 | `.github/workflows/{ci,scan,deploy-site}.yml` | Brak workflow CI na PR, brak Node 22, brak `merge_data_json.py --verify` przed publikacją. | Dodano `ci.yml` (testy Python+Node, `node --check`, audyt sekretów) i utwardzono `scan.yml` + `deploy-site.yml`. |
| 7 | Fala 4 | `scripts/antifake_detector.js` (`AUTHORIZED_RETAIL_DOMAINS`) | Brakowało 7 domen naszych adapterów z Fali 2 (`eobuwie.pl`, `footlocker.de`, `sportano.pl`, `ws2.pl`, `sneakersnstuff.com`, `sivasdescalzo.com`, `asos.com`), co przy wyprzedażach -60% mogło wywoływać fałszywy alarm anomalii cenowej. | Dodano wszystkie 7 autoryzowanych domen retail (komplet 20/20 sklepów retail PL/EU na białej liście). |
| 8 | Fala 4 | `scrapers/pricing_bridge.py` (`_BATCH_JS`) | Mostek odczytywał `cmp.ranking`, podczas gdy `scripts/platform_fees.js` zwraca posortowaną listę platform pod kluczem **`cmp.ranked`**, przez co `platformRanking` było puste. | Naprawiono odczyt na `cmp.ranked` i zweryfikowano pełny ranking 6 platform w `tests/test_wave4_final_unification.py` (`test_01`). |
| 9 | Fala 4 | `scanner/resell_engine.py` + `scrapers/arbitrage.py` | Wykorzystanie Top 50 Benchmarks dla okazji z 1 sklepu przekazywało `proof="sku_cache"` przy `sku_cache=None`, co zaniżało pewność do `18/100` i obcinało `resellScore` do `≤ 58`. | Przekazano jawne `proof="benchmark"` i dodano obsługę `elif proof == "benchmark": score = 76 if has_sku else 58` w `compute_confidence()` (`test_03`). |
| 10 | Fala 4 | `scripts/daily_digest.js` (`formatDigestMarkdown`, `formatDigestDiscord`) | Znak `|` lub nowa linia w tytule produktu łamały tabele Markdown, a pole Portfolio w Discord Embed nie miało twardego limitu 1024 znaków. | Dodano helper `mdCell()` dla wszystkich komórek tabel Markdown oraz limit `.slice(0, 1020)` na wszystkich polach Discord Embed. |
| 11 | Fala 4 | `scripts/daily_digest.js` (CLI) | `sniper.loadEnvFile()` wywoływało się po odczycie `process.env.FLIP_PORTFOLIO_FILE`, a flaga `--help` nie drukowała instrukcji użycia. | Przeniesiono `loadEnvFile()` przed odczyt zmiennych środowiskowych oraz dodano obsługę `--help` / `-h`. |

---

## 3. Wyniki testów w chmurowym sandboxie (456 testów — 100% ZIELONE)

- **`python3 -m unittest discover -s tests`** → **433 testów OK** (309 bazowych/Fala 1 + 36 Fala 2 + 20 Resell Engine + 36 Fala 3 Unified Master/Flip/CI + 2 bridge Anti-Fake + 30 Fala 4 Final Unification & Daily Digest).
- **`python3 -m pytest -q`** → **433 passed, 111 subtests passed**.
- **`node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js`** → **23/23 passed** (`sku_extractor.js`, `sniper_alerts.js`, `flip_tracker.js`, `daily_digest.js`, `antifake_detector.js`, `platform_fees.js`, Top 50 `resell_benchmarks.json`).
- **Łącznie:** **456 testów + 111 subtestów — 0 błędów, 0 pominiętych**.
- **`node --check`** na wszystkich 8 skryptach JS (`lens_extractor.js`, `code_extractor.js`, `sku_extractor.js`, `sniper_alerts.js`, `flip_tracker.js`, `antifake_detector.js`, `platform_fees.js`, `daily_digest.js`) oraz inline `<script>` w `scanner/board7.html` i `scanner/flip_dashboard.html` → **OK**.
- **`data/resell_benchmarks.json`** → **50 modeli** (6 marek), poprawna walidacja struktury i arytmetyki.
- **`python3 scripts/merge_data_json.py --verify`** → **`"ok": true`** dla wszystkich 6 plików JSON w `data/`.
- **`python3 -B scripts/build_site.py <tmp>`** i **`python3 -B scripts/resell_ops.py --alerts --dry-run`** → **OK**.
- **Public-repo secret leak audit** → **0 wycieków** we wszystkich 154 plikach repozytorium.

---

## 4. Kompletna instrukcja wdrożenia krok po kroku

### Krok 1 — Utworzenie i bezpieczne scalenie Pull Requesta do `main`
1. Na GitHubie otwórz Pull Request z brancha **`ag-resell-master`** do **`main`** (sekcje 1–3 tego dokumentu możesz wkleić bezpośrednio jako opis PR).
2. Poczekaj na zielony status workflow **`Perełki · CI Tests & Security Audit`** (`.github/workflows/ci.yml`).
3. Jeśli na `main` w międzyczasie doszły nowsze automatyczne commity danych w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`, wykonaj bezpieczne scalenie lokalnie:
   ```bash
   git fetch origin
   git checkout main
   git pull --ff-only origin main
   git merge --no-ff origin/ag-resell-master
   # W razie konfliktu wyłącznie w plikach JSON z danymi skanów użyj deterministycznego mergera:
   # python3 scripts/merge_data_json.py --verify
   python3 -m unittest discover -s tests
   node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js
   git push origin main
   ```

### Krok 2 — Konfiguracja zmiennych środowiskowych (lokalnie / serwer / GitHub Secrets)
```bash
cp .env.example .env
# Uzupełnij w lokalnym .env (NIGDY nie commituj .env do gita!):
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
W GitHub → **Settings → Secrets and variables → Actions** dodaj (opcjonalnie do alertów i digestu z chmury): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`.

### Krok 3 — Uruchomienie zunifikowanego skanera v4, alertów, Portfolio i Daily Digestu
```bash
# 1. Skan Multi-Store v4 (23 sklepy + Anti-Fake + 6 Platform + Top 50 Benchmarks + Dashboard):
#    (Opcjonalnie zachowaj poprzedni snapshot, aby Daily Digest wyliczył 24h spadki cen SKU)
cp -f data/multistore_deals.json data/multistore_deals_prev.json 2>/dev/null || true

python3 -m scrapers.runner \
  --config config/stores.json \
  --output data/multistore_deals.json \
  --health data/store_health.json \
  --portfolio data/flip_portfolio.json \
  --html build_master

# 2. Alerty Sniper (najpierw dry-run, potem --send; automatycznie blokują fake'i i BRICK):
node scripts/sniper_alerts.js --input data/multistore_deals.json --dry-run
node scripts/sniper_alerts.js --input data/multistore_deals.json --send

# 3. Daily Resell Market Digest (Top 10 24h + Spadki SKU + Zdrowie 23 sklepów + Flip Portfolio):
#    a) Raport Markdown do pliku:
node scripts/daily_digest.js \
  --deals data/multistore_deals.json \
  --prev data/multistore_deals_prev.json \
  --health data/store_health.json \
  --portfolio data/flip_portfolio.json \
  --format markdown \
  --out data/daily_digest.md

#    b) Podgląd Telegram HTML lub Discord Embed:
node scripts/daily_digest.js --deals data/multistore_deals.json --format telegram
node scripts/daily_digest.js --deals data/multistore_deals.json --format discord

#    c) Automatyczna wysyłka na Telegram + Discord (klucze z .env):
node scripts/daily_digest.js \
  --deals data/multistore_deals.json \
  --prev data/multistore_deals_prev.json \
  --health data/store_health.json \
  --portfolio data/flip_portfolio.json \
  --send

# 4. Flip Portfolio & Profit Tracker (CLI — 100% zgodność z zakładką UI):
node scripts/flip_tracker.js add --date 2026-12-25 --sku M2002RDA --brand "New Balance" --model 2002R --size 43 --store BSTN --buy 280 --buy-shipping 40
node scripts/flip_tracker.js sell --id <ID_Z_POPRZEDNIEGO_KROKU> --platform Vinted --sell 620 --shipping 8 --date 2026-12-30
node scripts/flip_tracker.js stats
node scripts/flip_tracker.js export-csv --out flips_2026.csv
```

### Krok 4 — Aktualizacja serwera Linux i opcjonalny cron dla Daily Digestu
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main"
```
Przykładowy wpis `crontab` dla codziennego raportu o 08:30 (po porannym skanie):
```cron
30 8 * * * cd /home/perelki/perelki && node scripts/daily_digest.js --deals data/multistore_deals.json --prev data/multistore_deals_prev.json --health data/store_health.json --portfolio data/flip_portfolio.json --out data/daily_digest.md --send >> /home/perelki/perelki/logs/daily_digest.log 2>&1
```

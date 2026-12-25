# Pull Request: Unified Resell Master — Final Golden Release (`ag-resell-master`)

> **Release Branch:** `ag-resell-master` → docelowo `main` (**Golden Release — Ostateczna Synchronizacja · 43 Sklepy · 13 Modułów · Web Command Center**)  
> **Połączone gałęzie (100% kompletna unifikacja wszystkich fal):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b` + `005ac3d` + `0330032` + `ca8151e` + **`b7f33d6`**: Finanse PL NDG/JDG/DAC7, Cło UK/EU, Win-Rate Leaderboard, Quick-Flip & Read-Only Bookmarklet, 6-markowa Macierz Rozmiarów & Chaos/Fuzz Resilience, **Deadstock Hold-vs-Flip Forecaster `adviseHoldVsFlip` & 0-1 Branch-and-Bound `capital_allocator.js`**, **Time-Series Market Movers `scripts/market_movers.js` & SHA-256 Vault Backup/Verify/Restore `scripts/vault_backup.js`**) + **Per-Store Circuit Breaker** + **Fala 7: Live Readiness Switchboard, Seasonal Hype Calendar & Reseller Playbook** + **Fala 8 & Final Sync: 43 sklepy PL/EU/P2P, lokalny Web Resell Command Center (`npm start`), ścisły CORS/CSP oraz 1-komendowy Release Gate (`npm run test:release`)**  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + `.env.example`, a lokalne kopie SHA-256 w `backups/` są chronione przez `.gitignore`. Lokalny serwer `npm start` binduje się wyłącznie na `127.0.0.1`, jest read-only (`405`), wymusza rygorystyczny **CSP (`default-src 'none'`)**, `Cross-Origin-Resource-Policy: same-origin` oraz **localhost-only CORS** (blokada `403` obcych `Origin`, NIGDY `*`).  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` `v8.0.0`, czysty Node.js 22).  
> **Podręcznik operatora:** [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md) · **Hold & Capital:** [`AG_CAPITAL_HOLD_SUMMARY.md`](AG_CAPITAL_HOLD_SUMMARY.md) · **Market Movers & Vault:** [`AG_MARKET_MOVERS_SUMMARY.md`](AG_MARKET_MOVERS_SUMMARY.md).

---

## 🚀 Przewodnik 1-Klikowego Startu (Co zrobić w pierwszych 5 minutach po mergu)

Po zmergowaniu `ag-resell-master` do `main` uruchom cały system dokładnie w **3 krokach**:

```bash
# 1. Pobierz release, utwórz lokalny .env i odpal 1-komendową bramkę wydaniową (797 testów + 0 sekretów + 43 sklepy):
git checkout main && git pull --ff-only origin main
cp .env.example .env
# (opcjonalnie wpisz TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL)
npm run test:release

# 2. Utwórz pierwszą kryptograficzną kopię baz danych (SHA-256), sprawdź Pre-Flight GO/NO-GO i zdrowie 43 sklepów:
npm run vault:backup -- --label initial --keep 10
npm run check:live-ready
npm run scan:health
npm run market:movers -- --format markdown --limit 10

# 3. Uruchom kompletny Web Resell Command Center JEDNĄ KOMENDĄ (http://127.0.0.1:4343/):
npm start
```

Po uruchomieniu **`npm start`** w jednej karcie przeglądarki masz wszystkie **5 zakładek (13 modułów) + Quick-Flip**:
- **`⚡ Fast Flip Feed & Health`** — okazje z **43 sklepów PL/EU/P2P**, Price-Drop/Restock, Anti-Fake SAFE, statusy Circuit Breakera.
- **`💼 Flip Portfolio & Zyski`** — pełny tracker zakupów/sprzedaży, realny zysk netto, ROI %, czas obrotu, eksport/import JSON & CSV.
- **`🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`** — limit NDG 2026 (`10 813,50 zł`/kw.), DAC7, eksport CSV UTF-8 BOM dla księgowej, kalkulator cła UK DDU vs UE, Win-Rate Leaderboard.
- **`📅 Hype Calendar & Mapa EU`** — sezonowość popytu Q1–Q4 (10 sylwetek) + wizualna mapa rozmiarów EU (`35.5` → `48.5`).
- **`💎 Hold vs Flip & Alokator`** — live **Hold-vs-Flip Forecaster** (`adviseHoldVsFlip`, `/api/hold-advisor`), **0-1 Branch-and-Bound Capital Allocator** (`capital_allocator.js`, `/api/capital-allocator`, symulator 2 000 / 5 000 / 10 000 zł), **Weekly Market Movers 7d/30d/90d** (`scripts/market_movers.js`, `/api/market-movers`) oraz **SHA-256 Vault Integrity Status** (`scripts/vault_backup.js`, `/api/vault-status`).
- **`🎯 Quick-Flip & Bookmarklet ↗`** (`http://127.0.0.1:4343/quick_flip.html`) — werdykt `KUP` / `NEGOCJUJ` / `OMIŃ` w 1 sekundę + 100% read-only Browser Bookmarklet do przeciągnięcia na pasek zakładek.

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zawiera Final Golden Release (`ag-resell-master`)?
Jedna, spójna i produkcyjnie przetestowana platforma resellera **Perełki Unified Resell Master v8 (43 sklepy · 13 modułów · 797 testów + 803 subtestów PASS)**:

1. **NOWOŚĆ OSTATECZNEJ SYNCHRONIZACJI — Time-Series Market Movers (`scripts/market_movers.js`) + SHA-256 Vault Backup/Verify/Restore CLI (`scripts/vault_backup.js`):**
   - Czysto scalone z `origin/ag-resell-finance-polish` (`b7f33d6`) i podpięte do `package.json` oraz Web Resell Command Center (`npm start`):
     - **Time-Series Market Movers (`npm run market:movers` + live `/api/market-movers` + panel w Zakładce 5):** analiza okien **7d / 30d / 90d**, regresja OLS (`slopePctPerWeek`), **Volatility Score 0–100**, sygnały `MOMENTUM_BULL` / `DIP_BUY` / `RESTOCK_CRASH` oraz eksport w 4 formatach (`json`, `markdown`, `telegram` ≤ 4000 zn., `discord` ≤ 1024 zn./pole).
     - **SHA-256 Vault Backup / Verify / Restore (`npm run vault:backup`, `npm run vault:verify`, `npm run vault:restore`, `npm run vault:list` + read-only `/api/vault-status` + panel w Zakładce 5):** atomowe kopie zapasowe 5 krytycznych baz JSON (`sku_resell_cache`, `flip_portfolio`, `alert_history`, `store_prices`, `lens_live`), sumy SHA-256 + podpis manifestu `bundleSha256`, natychmiastowa detekcja 1-bajtowej manipulacji/osieroconych plików/path traversal, `--dry-run` oraz automatyczny `pre-restore` backup. Katalog `backups/` chroniony w `.gitignore`.

2. **Deadstock Hold-vs-Flip Forecaster (`scripts/hold_vs_flip_advisor.js`, `adviseHoldVsFlip`) + 0-1 Branch-and-Bound Capital Allocator (`scripts/capital_allocator.js`, `optimizeBasket` & `simulateBudgetTiers`):**
   - **Live API `/api/hold-advisor`** + `npm run hold:advise`: 18 profili sylwetek, płynność rynku `0–100`, 3 horyzonty (`QUICK FLIP TERAZ` / `SHORT HOLD 1–3 mies.` / `LONG HOLD 6+ mies.`) z kosztem kapitału, Annualized ROI % i twardymi bezpiecznikami.
   - **Live API `/api/capital-allocator`** + `npm run capital:allocate`: dokładny algorytm plecakowy **0-1 Branch-and-Bound** bijący naiwny Greedy, dywersyfikacja HHI, blokada fake/GS/BRICK oraz symulacja progów **2 000 / 5 000 / 10 000 zł**.

3. **1-Komendowy Release Gate (`scripts/release_gate.js`, `npm run test:release`) + Utwardzenie CORS/CSP:**
   - Jedna komenda `npm run test:release` weryfikuje wszystkie **8 bramek wydaniowych**: schema 43 sklepów (`19 PL / 21 EU / 3 P2P`), audyt 0 sekretów / 0 markerów konfliktu / ścisłe CSP w 3 aplikacjach HTML / ścisły localhost-only CORS/CSP w `command_center_server.js` / ochrona `backups/` i `.env` w `.gitignore`, `lint:js` (26 skryptów JS + 3 HTML + 50 benchmarków), Live Readiness Switchboard, integralność `data/*.json`, izolowane smoke-buildy `build_site.py` i `command_center_server.js --build-only`, oraz pełną baterię testów Node.js (13 pakietów) + Python.

4. **Modularna architektura 43 sklepów w 3 warstwach (`scrapers/` + `config/stores.json`):**
   - **PL retail (19):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu`, `Sklep Koszykarza (skstore.eu)`, `ATAF`, `Chmielna20 Lab`, `RunColors`, `BasketZone`.
   - **EU / UK → PL (21):** `BSTN`, `END. Clothing`, `SNS`, `Asphaltgold`, `SVD`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK GBP)`, `size? (UK GBP)`, `Courir (FR)`, `AFEW (DE)`, `43einhalb (DE)`, `Overkill (DE)`, `Naked Copenhagen (DK)`, `Kith Europe`, `Footshop (CZ)`, `Queens (CZ)`, `Sneakerbaas (NL)`, `Shinzo Paris (FR)`, `Slam Jam (IT)`.
   - **Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie`.
   - Pełny parytet **40/40 domen retail** w `scripts/antifake_detector.js`, `scanner/resell_engine.py`, `scripts/import_cost_calc.js`, `scripts/quick_flip_bookmarklet.js`, `scanner/quick_flip.html` oraz chaos/fuzz hardening wszystkich adapterów.

5. **Kompletny stos Resellera + Utwardzone CI/CD:**
   - **Live Readiness Switchboard** ([`scripts/live_readiness_check.js`](scripts/live_readiness_check.js), `npm run check:live-ready`), **Seasonal Hype Calendar Q1–Q4 & Mapa EU** ([`scripts/hype_calendar.js`](scripts/hype_calendar.js), `npm run hype:calendar`), **6-markowa Macierz Rozmiarów** (`npm run sizing:matrix`), **Per-Store Circuit Breaker** (`scripts/circuit_breaker.js`), **Price-Drop/Restock Tracker** (`scripts/price_diff_tracker.js`), **Sniper Alerts Telegram/Discord** (`scripts/sniper_alerts.js`), **Daily Resell Market Digest** (`scripts/daily_digest.js`), **Flip Portfolio & Finanse PL NDG 2026 / DAC7 / CSV UTF-8 BOM / Cło UK vs UE / Win-Rate Leaderboard**, oraz **Quick-Flip & Read-Only Bookmarklet** (`scanner/quick_flip.html`).
   - Wszystkie 3 workflowy CI/CD ([`ci.yml`](.github/workflows/ci.yml), [`scan.yml`](.github/workflows/scan.yml), [`deploy-site.yml`](.github/workflows/deploy-site.yml)) walidują **26 skryptów JS**, **3 aplikacje HTML**, **13 pakietów testów Node.js**, **627 testów Python**, **43 sklepy**, 50 benchmarków, 6 plików `data/*.json` i zero wycieków sekretów.

---

## 2. Ostateczny Audyt Bezpieczeństwa i Jakości — Wyniki Testów (797 testów — 100% ZIELONE)

- **`npm run test:release`** → **🟢 RELEASE GATE PASS (8/8 bramek, exit code 0)**:
  1. **43 Stores Config Schema** → `43/43` (`19 pl_retail / 21 eu_retail / 3 pl_resale`), `0` błędów.
  2. **Security Audit** → **`0` sekretów**, **`0` markerów konfliktu**, ścisłe CSP w 3 aplikacjach HTML, ścisły localhost-only CORS/CSP w Command Center, `backups/` i `.env` chronione w `.gitignore`, `0` zewnętrznych zależności npm.
  3. **`npm run lint:js`** → `node --check` na wszystkich **26 skryptach JS** + inline `<script>` w **3 aplikacjach HTML** (`board7.html`, `flip_dashboard.html`, `quick_flip.html`) + **43 sklepy** + **50 benchmarków** → **OK**.
  4. **Live Readiness Switchboard** → `GO_WITH_WARNINGS` (4/5 PASS, 1 opcjonalny WARN przy braku `.env`, 0 FAIL).
  5. **Data JSON Integrity** → `merge_data_json.py --verify` **`"ok": true`** (6/6 plików).
  6. **Isolated Build Smoke** → czysty smoke-build `build_site.py` oraz `command_center_server.js --build-only` w katalogu tymczasowym.
  7. **`node --test`** (wszystkie **13 pakietów**: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`, `test_quick_flip_evaluator`, `test_brand_size_matrix_and_chaos`, `test_wave7_readiness_and_hype`, `test_wave8_command_center_and_stores`, `test_hold_and_capital_allocator`, `test_ultimate_sync_release`, `test_market_movers_and_vault`, `test_final_sync_movers_vault`) → **170/170 PASS**.
  8. **`python3 -m unittest discover -s tests`** → **627/627 OK** (`python3 -m pytest -q` → **627 passed, 803 subtests passed**).
- **Łącznie:** **797 testów (+ 803 subtestów) — 0 błędów, 0 pominiętych**.

---

## 3. Instrukcja Scalenia PR i Codziennej Obsługi

### Krok 1 — Scalenie Pull Requesta `ag-resell-master` → `main`
1. Na GitHubie otwórz Pull Request z brancha **`ag-resell-master`** do **`main`** (powyższe sekcje wklej jako opis PR).
2. Poczekaj na zielony status workflow **`Perełki · CI Tests & Security Audit`** (`.github/workflows/ci.yml`).
3. Jeśli na `main` doszły w międzyczasie nowsze automatyczne commity danych w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`, scal lokalnie:
   ```bash
   git fetch origin
   git checkout main
   git pull --ff-only origin main
   git merge --no-ff origin/ag-resell-master
   # W razie konfliktu w plikach danych skanów użyj deterministycznego mergera:
   # python3 scripts/merge_data_json.py --verify
   npm run test:release
   git push origin main
   ```

### Krok 2 — Lokalny Command Center (`npm start`), Backup SHA-256 i Automatyzacja `cron`
```bash
# 1-klikowy start pełnego panelu lokalnie na http://127.0.0.1:4343/
npm start
```
```bash
# Aktualizacja na serwerze Linux + cotygodniowy raport Movers i backup SHA-256:
sudo su - perelki -c "cd ~/perelki && git pull --ff-only origin main && npm run test:release"
```
```cron
15 * * * * cd /home/perelki/perelki && npm run scan:all >> logs/scan_master.log 2>&1 && npm run alerts:send >> logs/sniper.log 2>&1
30 8 * * * cd /home/perelki/perelki && npm run digest:daily -- --out data/daily_digest.md --send >> logs/daily_digest.log 2>&1
0 9 * * 1 cd /home/perelki/perelki && npm run market:movers -- --format markdown --out data/weekly_movers.md --send >> logs/movers.log 2>&1
0 3 * * * cd /home/perelki/perelki && npm run vault:backup -- --label nightly --keep 14 >> logs/vault.log 2>&1
```

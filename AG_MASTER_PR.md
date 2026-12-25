# Pull Request: Unified Resell Master — Final Golden Release (`ag-resell-master`)

> **Release Branch:** `ag-resell-master` → docelowo `main` (**Golden Release — Final Blitz · 43 Sklepy · 14 Modułów · 15 Endpointów Web Command Center · 834 Testy PASS**)  
> **Połączone gałęzie (100% kompletna unifikacja wszystkich fal 1–9):** `ag-merge-and-hardening` (Fala 1) + `ag-multistore-resell-v2` (Fala 2) + `origin/ag-resell-engine` (`2ee6405`, Fala 3) + `origin/ag-antifake-and-pricing` (`8006e76`, Fala 4) + `origin/ag-extra-stores-and-restock` (`403ac68`, Fala 5) + `origin/ag-resell-finance-polish` (`7f2334b` + `005ac3d` + `0330032` + `ca8151e` + `b7f33d6` + **`89e719f` Wave 9**: Finanse PL NDG/JDG/DAC7, Cło UK/EU/US, Win-Rate Leaderboard, Quick-Flip & Read-Only Bookmarklet, 6-markowa Macierz Rozmiarów & Chaos/Fuzz Resilience, **Deadstock Hold-vs-Flip Forecaster `adviseHoldVsFlip` & 0-1 Branch-and-Bound `capital_allocator.js`**, **Time-Series Market Movers `scripts/market_movers.js` & SHA-256 Vault Backup/Verify/Restore `scripts/vault_backup.js`**, **Anti-Bot Rollout Matrix & Store Smoke Diagnostics `scripts/store_smoke_matrix.js` + `AG_ANTIBOT_PROXY_GUIDE.md`**) + **Per-Store Circuit Breaker** + **Fala 7: Live Readiness Switchboard, Seasonal Hype Calendar & Reseller Playbook** + **Fala 8 & Final Blitz Hardening: 43 sklepy PL/EU/P2P, lokalny Web Resell Command Center (`npm start`), 3-Audytorowy Hardening Bezpieczeństwa / Matematyki Finansowej / CI-CD & 1-komendowy Release Gate (`npm run test:release`)**  
> **Bezpieczeństwo publicznego repo:** **ZERO** sekretów, tokenów, kluczy API, haseł proxy ani webhooków w kodzie i historii git. Wszystkie poświadczenia działają wyłącznie przez lokalny `.env` (gitignored) + `.env.example`, a lokalne kopie SHA-256 w `backups/` są chronione przez `.gitignore`. Lokalny serwer `npm start` binduje się wyłącznie na `127.0.0.1`, jest read-only (`405`), wymusza rygorystyczny **CSP (`default-src 'none'`)**, `Cross-Origin-Resource-Policy: same-origin`, walidację **`Host` anty-DNS-rebinding**, blokadę **`Sec-Fetch-Site: cross-site`** oraz **localhost-only CORS** (blokada `403` obcych `Origin`, NIGDY `*`).  
> **Zależności:** Bez zmian w `requirements.txt` (czysty Python 3.12 stdlib + `PyYAML`) oraz **0 zewnętrznych paczek npm** (`package.json` `v8.0.0`, czysty Node.js 22).  
> **Przewodniki:** [`AG_RESELLER_PLAYBOOK.md`](AG_RESELLER_PLAYBOOK.md) · **Anti-Bot & Tier 1 Rollout:** [`AG_ANTIBOT_PROXY_GUIDE.md`](AG_ANTIBOT_PROXY_GUIDE.md) · **Hold & Capital:** [`AG_CAPITAL_HOLD_SUMMARY.md`](AG_CAPITAL_HOLD_SUMMARY.md) · **Market Movers & Vault:** [`AG_MARKET_MOVERS_SUMMARY.md`](AG_MARKET_MOVERS_SUMMARY.md).

---

## 🚀 Przewodnik 1-Klikowego Startu (Co zrobić w pierwszych 5 minutach po mergu)

Po zmergowaniu `ag-resell-master` do `main` uruchom cały system dokładnie w **3 krokach**:

```bash
# 1. Pobierz release, utwórz lokalny .env i odpal 1-komendową bramkę wydaniową (834 testów + 0 sekretów + 43 sklepy):
git checkout main && git pull --ff-only origin main
cp .env.example .env
# (opcjonalnie wpisz TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL)
npm run test:release

# 2. Utwórz pierwszą kryptograficzną kopię baz danych (SHA-256), sprawdź Pre-Flight GO/NO-GO, Tier 1 Rollout i zdrowie 43 sklepów:
npm run vault:backup -- --label initial --keep 10
npm run check:live-ready
npm run smoke:tier1
npm run scan:health
npm run market:movers -- --format markdown --limit 10

# 3. Uruchom kompletny Web Resell Command Center JEDNĄ KOMENDĄ (http://127.0.0.1:4343/):
npm start
```

Po uruchomieniu **`npm start`** w jednej karcie przeglądarki masz wszystkie **5 zakładek (14 modułów, 15 endpointów API) + Quick-Flip**:
- **`⚡ Fast Flip Feed & Health`** — okazje z **43 sklepów PL/EU/P2P**, Price-Drop/Restock, Anti-Fake SAFE, statusy Circuit Breakera oraz live read-only macierz Anti-Bot Rollout (`/api/smoke-matrix`).
- **`💼 Flip Portfolio & Zyski`** — pełny tracker zakupów/sprzedaży, realny zysk netto, ROI %, czas obrotu, eksport/import JSON & CSV (z pełną ochroną przed CSV Formula Injection).
- **`🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`** — limit NDG 2026 (`10 813,50 zł`/kw., ścisłe przekroczenie `>`), JDG Skala 120k / Liniowy / Ryczałt, DAC7, eksport CSV UTF-8 BOM dla księgowej, kalkulator cła UK/US/non-EU DDU vs UE, Win-Rate Leaderboard.
- **`📅 Hype Calendar & Mapa EU`** — sezonowość popytu Q1–Q4 (10 sylwetek) + wizualna mapa rozmiarów EU (`35.5` → `48.5`).
- **`💎 Hold vs Flip & Alokator`** — live **Hold-vs-Flip Forecaster** (`adviseHoldVsFlip`, `/api/hold-advisor`), **0-1 Branch-and-Bound Capital Allocator** (`capital_allocator.js`, `/api/capital-allocator`, symulator 2 000 / 5 000 / 10 000 zł), **Weekly Market Movers 7d/30d/90d** (`scripts/market_movers.js`, `/api/market-movers`) oraz **SHA-256 Vault Integrity Status** (`scripts/vault_backup.js`, `/api/vault-status`).
- **`🎯 Quick-Flip & Bookmarklet ↗`** (`http://127.0.0.1:4343/quick_flip.html`) — werdykt `KUP` / `NEGOCJUJ` / `OMIŃ` w 1 sekundę + 100% read-only Browser Bookmarklet (`noopener,noreferrer`) do przeciągnięcia na pasek zakładek.

---

## 1. Opis Pull Requesta (gotowy do wklejenia na GitHub)

### Co zawiera Final Golden Release (`ag-resell-master`)?
Jedna, spójna, po 3-audytorowym blitzu produkcyjna platforma resellera **Perełki Unified Resell Master (43 sklepy · 14 modułów · 834 testy + 803 subtestów PASS)**:

1. **Wave 9 — Anti-Bot Rollout Matrix & Store Smoke Diagnostics (`scripts/store_smoke_matrix.js` + `AG_ANTIBOT_PROXY_GUIDE.md`):**
   - Czysto scalone z `origin/ag-resell-finance-polish` (`89e719f`) i podpięte pod `package.json` (`npm run smoke:matrix`, `npm run smoke:tier1`, `npm run smoke:tier1:cmd`, `npm run smoke:live:tier1`), `perelki_cli.js`, `release_gate.js`, wszystkie 3 workflowy CI/CD oraz read-only endpoint **`/api/smoke-matrix`** w Command Center (`npm start`).
   - Klasyfikacja wszystkich **43 sklepów** na 3 warstwy ryzyka: **Tier 1 (20 sklepów — 1-komendowy start z 0 zł kosztów infra)**, **Tier 2 (13 sklepów)**, **Tier 3 (10 sklepów WAF/P2P — zero omijania CAPTCHA, bezpieczny Circuit Breaker / Bookmarklet)**.
   - Wbudowana ochrona anty-SSRF (`isSafePublicProbeUrl`: tylko HTTPS, blokada localhost/RFC1918/link-local/metadata/IPv6 + walidacja każdego redirectu do max 3 hopów), limit strumienia 64 KiB oraz fail-closed `redactProxyUrl()` (bez wycieku haseł nawet przy `#` lub wielu `@`).

2. **3-Audytorowy Final Blitz Hardening (Bezpieczeństwo · Matematyka Finansowa · CI/CD & Circuit Breaker):**
   - **Audytor #1 (Bezpieczeństwo i 43 sklepy):**
     - `scrapers/base.py` i `scanner/flip_dashboard.html` (`safeHref`/`safeImg`): blokada `javascript:` / `data:` URL XSS we wszystkich linkach i obrazkach ofert; pełna lista 43 sklepów w kalkulatorze cła w UI (`naked_cph_eu`, `solebox_eu`, `courir_eu`, `footlocker_eu`, `asos_eu`) i `quick_flip_evaluator.js` / `quick_flip_bookmarklet.js`.
     - `scripts/command_center_server.js`: naprawa breakoutu `String.prototype.replace` (`$'`, `$&`), blokada DNS rebinding (`Host`) i cross-site `Sec-Fetch-Site`, walidacja skończonych parametrów liczbowych (`400`), ochrona przed symlink escape przy serwowaniu statycznym.
     - `scripts/vault_backup.js`: odrzucanie symlinków w docelowych katalogach i w snapshotach (`verifyBackup`), podpis `bundleSha256` obejmujący `backupRelativePath` i `jsonValid`, `fsync` na zapisie atomowym.
     - `scripts/flip_tracker.js` & `scripts/resell_tax_pl.js`: wzmocniona ochrona przed CSV Formula Injection (`=`, `+`, `-`, `@` także po białych znakach/tabulatorach) przy zachowaniu ujemnych zysków liczbowych.
     - `scrapers/http_client.py`: thread-safe slot-reservation rate-limiter (`threading.Lock`), blokada schematów innych niż `http`/`https`, limit odpowiedzi 10 MiB + bezpieczna dekompresja `zlib`, parser `Retry-After` RFC 9110 (HTTP-date i delta-seconds).
   - **Audytor #2 (Matematyka Finansowa i Resell):**
     - `scripts/capital_allocator.js`: **udowodnialnie dopuszczalne górne ograniczenie (`upperBound`)** w 0-1 Branch-and-Bound (ułamkowy Dantzig + niezależny bound bonusów marek), stratyfikacja marek w puli 32 pozycji, brak fałszywego mapowania nieznanych marek (Puma/UGG/Vans) na Nike, obsługa pól uppercase `*PLN` z `multistore_deals.json`.
     - `scripts/resell_tax_pl.js`: ścisłe przekroczenie limitu NDG i VAT (`>` zamiast `>=`, 10 813,50 zł mieści się w limicie), poprawny drugi próg JDG Skala 120 000 zł (`120k * 12% + (dochód - 120k) * 32% - 3 600`), roczny limit odliczenia składki zdrowotnej na liniowym (`14 100 zł` w 2026), strefa kalendarzowa PL/Warszawa bez przesunięć UTC.
     - `scripts/import_cost_calc.js`: 27-państwowa lista `EU_COUNTRY_CODES` (US/JP/CH/NO trafiają do DDU zamiast bezcłowego UE), honorowanie jawnego `ddpIncluded: false` (`--ddu`) na profilach UK_DDP, honorowanie jawnego `shippingNative` (naprawa znikającego 12 zł kosztu wysyłki P2P na Vinted!), walidacja `eurRate > 0`.
     - `scripts/platform_fees.js`: dokładne całkowitoliczbowe wyszukiwanie binarne `solveBuyThresholds`, obsługa polskich przecinków i `null` (`goatSellerRating: null`), zerowanie kosztów wysyłki/pakowania przy `sale = 0`, próg Smart 45 zł na Allegro Lokalnie.
     - `scripts/hold_vs_flip_advisor.js`, `scripts/market_movers.js`, `scripts/brand_size_matrix.js`, `scripts/hype_calendar.js`: zakaz rekomendacji `SHORT_HOLD`/`LONG_HOLD` dla stratnych par, ochrona przed fałszywymi trendami z 60-sekundowego pojedynczego skanu (`>= 1h` dla zmian, `>= 6h` dla OLS), kanoniczne grupowanie SKU, filtrowanie punktów z przyszłości, poprawne parsowanie `GS 6.5` / `TD 10C` / `42 2/3 / Black` / `US 9.5 / UK 7 / EU 41` / odzieży dziecięcej `YOUTH_GS`.
   - **Audytor #3 (CI/CD, Data Pipeline & Circuit Breaker):**
     - `scripts/circuit_breaker.js` & `scrapers/runner.py`: **proaktywny mass-outage guard** (gdy >= 65% / min. 5 sklepów pada na błędach transportowych sieci bez HTTP, przerywa trippowanie i chroni 43 sklepy przed fałszywym cooldownem!), ochrona przed cofniętym zegarem NTP (`HALF_OPEN`), odporność na uszkodzone wpisy `null`, brak wielokrotnej eskalacji `OPEN`, kolizjoodporne atomowe zapisy z `fsync` i `0o644`.
     - `scripts/push_prices.py` & `scripts/merge_data_json.py`: ścisły odczyt zdalnych blobów (nigdy ciche nadpisanie pustym `{}` przy błędzie `git show`/uszkodzonym JSON!), bezpieczne parsowanie timestampów ISO-8601, fail-closed `--verify` dla brakujących plików, przemienny tie-break feedów, natychmiastowy abort na stałych błędach autoryzacji push.
     - `scripts/price_diff_tracker.js` & `scripts/sync_tandem.py`: naprawa `nowMs: null` (→ 1970), izolacja niemutowalnego baseline'u przeciw duplikatom w tym samym skanie, kwarantanna uszkodzonego pliku snapshotów, usunięcie odwróconego `git pull --rebase -X theirs` i dodanie `git rebase --abort`.
     - `.github/workflows/{ci,scan,deploy-site}.yml` & `scripts/release_gate.js`: bramka `if: github.ref == 'refs/heads/main'` w `scan.yml` (manualny `workflow_dispatch` z gałęzi roboczej nigdy nie wypchnie na produkcyjny `main`), `if: always()` na zapisie cache Circuit Breakera, `timeout-minutes: 10` na jobie `deploy`, poszerzony skaner sekretów (`sk_live_`, `github_pat_`, surowe tokeny Telegram, Slack, klucze AWS/prywatne, dane proxy, markery konfliktów także w `.md`).

3. **Pełny ekosystem 43 sklepów + Time-Series Market Movers + SHA-256 Vault + Hold-vs-Flip + 0-1 Capital Allocator:**
   - **PL retail (19):** `eobuwie.pl`, `MODIVO`, `Sizeer`, `JD Sports PL`, `Distance.pl`, `PRM.com`, `Warsaw Sneaker Store (ws2.pl)`, `Worldbox`, `Zalando PL / Zalando Lounge`, `Nike.com PL (Sale)`, `adidas.pl (Outlet)`, `Sportano.pl`, `Intersport PL`, `HalfPrice.eu`, `Sklep Koszykarza (skstore.eu)`, `ATAF`, `Chmielna20 Lab`, `RunColors`, `BasketZone`.
   - **EU / UK → PL (21):** `BSTN`, `END. Clothing`, `SNS`, `Asphaltgold`, `SVD`, `Solebox`, `Foot Locker EU`, `ASOS`, `Footpatrol (UK GBP)`, `size? (UK GBP)`, `Courir (FR)`, `AFEW (DE)`, `43einhalb (DE)`, `Overkill (DE)`, `Naked Copenhagen (DK)`, `Kith Europe`, `Footshop (CZ)`, `Queens (CZ)`, `Sneakerbaas (NL)`, `Shinzo Paris (FR)`, `Slam Jam (IT)`.
   - **Rynek wtórny PL (3):** `Vinted.pl`, `OLX.pl`, `Allegro Lokalnie`.
   - **Moduły:** `scripts/live_readiness_check.js`, `scripts/hype_calendar.js`, `scripts/brand_size_matrix.js`, `scripts/hold_vs_flip_advisor.js` (`adviseHoldVsFlip`), `scripts/capital_allocator.js`, `scripts/market_movers.js`, `scripts/vault_backup.js`, `scripts/store_smoke_matrix.js`, `scripts/circuit_breaker.js`, `scripts/price_diff_tracker.js`, `scripts/sniper_alerts.js`, `scripts/daily_digest.js`, `scripts/flip_tracker.js`, `scripts/resell_tax_pl.js`, `scripts/import_cost_calc.js`, `scripts/store_leaderboard.js`, `scripts/quick_flip_evaluator.js`, `scanner/quick_flip.html`.

---

## 2. Ostateczny Audyt Bezpieczeństwa i Jakości — Wyniki Testów (834 testów — 100% ZIELONE)

- **`npm run test:release`** → **🟢 RELEASE GATE PASS (8/8 bramek, exit code 0)**:
  1. **43 Stores Config Schema** → `43/43` (`19 pl_retail / 21 eu_retail / 3 pl_resale`), `0` błędów.
  2. **Security Audit** → **`0` sekretów**, **`0` markerów konfliktu**, ścisłe CSP w 3 aplikacjach HTML, ścisły localhost-only CORS/CSP/DNS-rebinding guard w Command Center, `backups/` i `.env` chronione w `.gitignore`, `0` zewnętrznych zależności npm.
  3. **`npm run lint:js`** → `node --check` na wszystkich **27 skryptach JS** + inline `<script>` w **3 aplikacjach HTML** (`board7.html`, `flip_dashboard.html`, `quick_flip.html`) + **43 sklepy** + **50 benchmarków** → **OK**.
  4. **Live Readiness Switchboard** → `GO_WITH_WARNINGS` (4/5 PASS, 1 opcjonalny WARN przy braku `.env`, 0 FAIL).
  5. **Data JSON Integrity** → `merge_data_json.py --verify` **`"ok": true`** (6/6 plików).
  6. **Isolated Build Smoke** → czysty smoke-build `build_site.py` oraz `command_center_server.js --build-only` w katalogu tymczasowym.
  7. **`node --test`** (wszystkie **15 pakietów**: `test_js_tools`, `test_antifake_and_pricing`, `test_price_diff_tracker`, `test_resell_finance_polish`, `test_circuit_breaker`, `test_quick_flip_evaluator`, `test_brand_size_matrix_and_chaos`, `test_wave7_readiness_and_hype`, `test_wave8_command_center_and_stores`, `test_hold_and_capital_allocator`, `test_ultimate_sync_release`, `test_market_movers_and_vault`, `test_final_sync_movers_vault`, `test_store_smoke_matrix`, `test_final_blitz_audit`) → **194/194 PASS**.
  8. **`python3 -m unittest discover -s tests`** → **640/640 OK** (`python3 -m pytest -q` → **640 passed, 803 subtests passed**).
- **Łącznie:** **834 testów (+ 803 subtestów) — 0 błędów, 0 pominiętych**.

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
   # python3 scripts/merge_data_json.py --git-resolve && python3 scripts/merge_data_json.py --verify
   npm run test:release
   git push origin main
   ```

### Krok 2 — Lokalny Command Center (`npm start`), Tier 1 Smoke, Backup SHA-256 i Automatyzacja `cron`
```bash
# 1-klikowy start pełnego panelu lokalnie na http://127.0.0.1:4343/
npm start

# Szybka diagnostyka 20 sklepów Tier 1 (0 zł infra) i gotowa komenda skanu:
npm run smoke:tier1
npm run smoke:tier1:cmd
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

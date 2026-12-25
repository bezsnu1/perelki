# FALA 8 — Time-Series Market Movers & SHA-256 Vault Backup/Restore CLI

**Branch:** `ag-resell-finance-polish`
**Status:** ✅ **515 / 515 testów PASS** (**58/58** Node.js + **457/457** Python `unittest`)
**Bezpieczeństwo:** Publiczne repozytorium — **0 kluczy, tokenów i sekretów**, zero zależności zewnętrznych (czysty Node.js 22 `node:fs` / `node:path` / `node:crypto` + Python 3.12 stdlib), nienaruszone `config/rules.yaml` i `.github/workflows/*.yml`.

---

## 1. Time-Series Market Movers & Volatility Analyzer (`scripts/market_movers.js`)

Moduł analizuje historyczne snapshoty cen per SKU w oknach **7d / 30d / 90d**, wylicza kierunek trendu i zmienność rynkową, a następnie generuje gotowy raport **„Weekly Market Movers”**.

### Kluczowe możliwości
1. **Uniwersalny normalizer szeregów czasowych (`normalizePriceSeries`):**
   - Czyta bezpośrednio `data/sku_price_cache.json` / `data/sku_resell_cache.json` (`skus[key].observations[]`), listy snapshotów (`{ snapshots: [{ timestamp, offers/deals/prices }] }`), mapy szeregów (`{ series: { SKU: [...] } }`) oraz płaskie tablice obserwacji.
   - Automatycznie uzupełnia markę i pełną nazwę modelu z bazy Top 50 (`data/resell_benchmarks.json`), sortuje chronologicznie i deduplikuje punkty.
2. **Analiza okien 7d / 30d / 90d (`computeWindowStats`) + regresja liniowa OLS (`computeWeeklySlopePct`):**
   - Dla każdego okna czasowego wylicza medianę początkową i końcową (z dynamicznym kubełkiem wygładzającym outliery i punktem bazowym przed startem okna), zmianę w PLN i %, min/max oraz medianę okresu.
   - Wyznacza tygodniowe nachylenie trendu OLS (`slopePctPerWeek`), klasyfikację trendu (`STRONG_UPTREND`, `UPTREND`, `SIDEWAYS`, `DOWNTREND`, `STRONG_DOWNTREND`) oraz sygnały taktyczne dla resellera (`MOMENTUM_BULL`, `DIP_BUY`, `RESTOCK_CRASH`, `DEEP_DISCOUNT`, `STEADY_GAIN`, `SOFTENING`, `STABLE_FLIP`, `CHOPPY_RANGE`).
3. **Wieloczynnikowy Volatility Score 0–100 (`computeVolatilityScore`):**
   - Łączy współczynnik zmienności (`cvPct`, maks. 42 pkt), rozpiętość High–Low względem mediany (`rangePct`, maks. 33 pkt) oraz średni skok krok-do-kroku (`avgStepPct`, maks. 25 pkt).
   - Przypisuje 4 poziomy ryzyka: `LOW` (<25), `MODERATE` (25–54), `HIGH` (55–79) i `EXTREME` (≥80 — typowe dla gwałtownych restocków / whipsaw).
4. **Raport „Weekly Market Movers” w 4 formatach + bezpieczna wysyłka:**
   - **Markdown (GFM)** (`formatMoversMarkdown`): sentyment rynku (`BULLISH` / `NEUTRAL` / `BEARISH`), tabele Top Wzrosty, Top Spadki, Najwyższa Zmienność oraz sekcja **Alerty Dip-Buy** (z escapowaniem znaków `|` w tabelach).
   - **Telegram HTML** (`formatMoversTelegram`): pełne escapowanie HTML (`<`, `>`, `&`, `"`) i twardy bezpiecznik limitu `≤ 4000` znaków.
   - **Discord Embeds** (`formatMoversDiscord`): kolor dynamiczny wg sentymentu rynku i pola limitowane do `≤ 1024` znaków.
   - **JSON** oraz opcjonalny `--send` (`sendMoversReport`), który pobiera tokeny wyłącznie ze zmiennych środowiskowych (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`) — zero sekretów w kodzie.

### Przykłady CLI
```bash
# Raport Markdown z bieżącego cache cen SKU
node scripts/market_movers.js --input data/sku_price_cache.json --format markdown --limit 10

# Raport pod Telegram HTML lub Discord Webhook Embeds (JSON)
node scripts/market_movers.js --input data/sku_price_cache.json --format telegram
node scripts/market_movers.js --input data/sku_price_cache.json --format discord

# Zapis do pliku i opcjonalna wysyłka z użyciem lokalnego .env (poza repo!)
node scripts/market_movers.js --input data/sku_price_cache.json --format markdown --out weekly_movers.md --send
```

---

## 2. SHA-256 Vault Backup, Verify & Safe Restore CLI (`scripts/vault_backup.js`)

Narzędzie chroniące krytyczne bazy danych JSON resellera przed uszkodzeniem, przypadkowym nadpisaniem lub utratą danych.

### Chronione bazy (`DEFAULT_VAULT_TARGETS`)
- **`sku_resell_cache`**: `data/sku_resell_cache.json` oraz `data/sku_price_cache.json`
- **`flip_portfolio`**: `data/flip_portfolio.json` (plus opcjonalna ścieżka z `$FLIP_PORTFOLIO_FILE`, jeśli leży wewnątrz `rootDir`)
- **`alert_history`**: `data/alert_history.json` oraz `data/sent_alerts.json`
- **`store_prices`**: `data/store_prices.json`
- **`lens_live`**: `data/lens_live.json`

### Gwarancje integralności i bezpieczeństwa
- **Spójność przed zapisem (`createBackup`):** przed utworzeniem snapshotu parsuje i waliduje JSON wszystkich źródeł (przerywa backup zamiast zapisywać zepsuty plik), liczy sumy **SHA-256** każdego pliku oraz deterministyczny podpis całego manifestu **`bundleSha256`**, zapisuje atomowo (`.vault-tmp-*` + `renameSync`) i wspiera rotację starych kopii (`--keep N`).
- **Twarda weryfikacja kryptograficzna (`verifyBackup`):** sprawdza podpis `bundleSha256` (wykrywa manipulację `manifest.json`), weryfikuje obecność, rozmiar, SHA-256 i poprawność JSON każdego pliku, wykrywa nieautoryzowane pliki osierocone (`orphanFiles`) oraz blokuje ataki **path traversal** (`..`, ścieżki absolutne poza `rootDir`/`snapshotDir`).
- **Bezpieczne odtwarzanie (`restoreBackup`):**
  - Przed jakimkolwiek odtworzeniem **wymusza `verifyBackup`** — uszkodzony lub zmanipulowany snapshot natychmiast przerywa operację (`VERIFICATION_FAILED`, exit code `1`).
  - Tryb **`--dry-run`** nie modyfikuje ani jednego bajtu na dysku, zwracając pełny plan zmian (`CREATE` / `OVERWRITE` / `UNCHANGED`).
  - Pełne lub selektywne (`--only`) odtwarzanie automatycznie wykonuje kopię bezpieczeństwa nadpisywanych plików (`pre-restore` backup), zapisuje atomowo i weryfikuje SHA-256 zapisanych plików po odtworzeniu.

### Przykłady CLI
```bash
# 1. Utwórz spójny backup z sumami SHA-256 i rotacją do 10 ostatnich kopii
node scripts/vault_backup.js backup --out-dir backups --label weekly --keep 10

# 2. Zweryfikuj integralność snapshotu (exit 0 = OK, exit 1 = błąd/manipulacja)
node scripts/vault_backup.js verify backups/vault-20261225-100000-weekly-a1b2c3d4

# 3. Podgląd odtworzenia bez dotykania dysku (--dry-run)
node scripts/vault_backup.js restore backups/vault-20261225-100000-weekly-a1b2c3d4 --dry-run

# 4. Selektywne lub pełne odtworzenie (z automatycznym pre-restore backupem)
node scripts/vault_backup.js restore backups/vault-20261225-100000-weekly-a1b2c3d4 --only flip_portfolio,sku_resell_cache

# 5. Lista wszystkich kopii zapasowych
node scripts/vault_backup.js list --out-dir backups
```

---

## 3. Nowe pliki i wyniki weryfikacji

- `scripts/market_movers.js` — Time-Series Market Movers & Volatility Analyzer (UMD `globalThis.PerelkiMarketMovers` + CLI)
- `scripts/vault_backup.js` — SHA-256 Vault Backup / Verify / Restore CLI (`backup`, `verify`, `restore --dry-run`, `list`)
- `tests/test_market_movers_and_vault.test.js` — 6 rozbudowanych testów jednostkowych JS (trendy 7d/30d/90d, OLS, DIP_BUY, Volatility Score, Markdown/Telegram/Discord + mock wysyłki + realny `data/sku_price_cache.json`, backup 5 baz + retencja + odmowa zepsutego JSON, detekcja 1-bajtowej podmiany / manipulacji manifestem / osieroconych plików / path traversal, `restore --dry-run` + selektywny/pełny restore z pre-restore backupem)
- `tests/test_wave8_movers_vault_bridge.py` — 4 testy mostkowe i E2E w Pythonie (`node --check`, uruchomienie testów JS, CLI `market_movers.js` dla wszystkich 4 formatów oraz pełny cykl CLI `vault_backup.js` włącznie z exit code `1` po manipulacji)
- `AG_MARKET_MOVERS_SUMMARY.md` — niniejszy raport

```bash
node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js \
  tests/test_resell_finance_polish.test.js tests/test_quick_flip_evaluator.test.js \
  tests/test_brand_size_matrix_and_chaos.test.js tests/test_hold_and_capital_allocator.test.js \
  tests/test_market_movers_and_vault.test.js
# -> 58 / 58 PASS (0 fail)

python3 -B -m unittest discover -s tests
# -> Ran 457 tests ... OK (0 fail, 0 errors)
```

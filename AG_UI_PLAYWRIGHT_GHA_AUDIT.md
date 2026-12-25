# Perełki Resell Master — Pro UI, Audyt Playwright (1440px & 390px) i Audyt GitHub Actions

**Gałąź:** `ag-resell-finance-polish` (repozytorium publiczne `bezsnu1/perelki` — **0 sekretów / 0 kluczy / 0 plików PNG w repo**)
**Data audytu:** 2026-12-25
**Status:** ✅ **100% PASS** — Playwright 1440×900 & 390×844 (**0 defektów**, **0 błędów konsoli/JS**, **0px overflow**, **WCAG AA kontrast PASS**) • pełna zgodność z GitHub Actions na `origin/main` (ochrona `data/*.json`).

---

## 1. Zakres wdrożenia Pro UI (4 strumienie)

| Moduł / Plik | Zakres zmian |
|---|---|
| `scripts/ui_pro_widgets.js` | Reużywalna biblioteka UMD (browser + Node.js) dostarczająca: `mountCapitalAllocator` (0-1 Knapsack „Mam budżet X zł → optymalny koszyk par” z trybami Szybki Cashflow / Zbalansowany / Wzrost & DS Hold), `mountNdg2026Bar` (pasek limitu NDG 2026 `10 813,50 zł / kw.` z progami 70%/85%/95%/100%, wskaźnikiem DAC7 i suwakiem symulacji `+X zł`), `mountStoreCoverageMatrix` (filtrowalna tabela **43 sklepów PL/EU** po 6 markach, Tier 1/2/3, warstwie oraz 1-klik kopia komendy Tier 1), `mountWatchlist150` (wyszukiwalna Watchlista Top 150 SKU), `computeSniperCardEnrichment` (Hold-vs-Flip + EU/US/UK/CM + cło UK/EU). |
| `scripts/build_quick_flip_html.js` → `scanner/quick_flip.html` | Samowystarczalna aplikacja offline (0 zewnętrznych CDN, strict CSP, ~621 KB) z 3 zakładkami: **⚡ Sniper Evaluator & Karta Decyzji** (ROI %, Zysk Netto po 6 platformach + cło UK/EU, tarcza Anti-Fake, pigułka **Hold-vs-Flip** z Annualized ROI %, **mapa rozmiarów EU/US/UK/CM** per marka, 1-klik Bookmarklet), **📋 Watchlista Top 150 SKU** (filtry 6 marek + Tier S+/S/A/B + 1-klik „Oceń”) oraz **💼 Alokator Kapitału, NDG 2026 & 43 Sklepy**. |
| `scanner/flip_dashboard.html` & `scrapers/dashboard.py` | Ulepszony dashboard Pro: palety emerald/sky/amber (zero fioletowych akcentów), **Sniper Deal Cards** z pigułką Hold-vs-Flip (`Annualized ROI %`), statusem cła UK/EU, paskiem konwersji rozmiarów **EU • US • UK • CM** i przyciskiem 1-klik `⚡ Quick-Flip`; nowe zakładki **📋 Top 150 SKU Watchlist** i **💰 Alokator 0-1, NDG & 43 Sklepy**; osadzanie `data/resell_benchmarks.json` oraz 8 silników UMD w `scrapers/dashboard.py` przy pełnej wstecznej zgodności (`index.html`, `data.json`, `quick_flip.html`). |
| `scripts/playwright_ui_audit.py` | Powtarzalny, deterministyczny skrypt audytu Playwright Chromium (Desktop `1440×900` + Mobile `390×844`): startuje lokalny serwer HTTP dla `quick_flip.html` i wyrenderowanego z realistycznego fixture'u `flip_dashboard.html`, mierzy overflow, kontrast WCAG, wysokość celów dotykowych, nakładanie nagłówków, błędy konsoli i testuje wszystkie kluczowe interakcje. |

---

## 2. Audyt wizualny i interaktywny Playwright (1440×900 & 390×844)

Audyt został uruchomiony w headless Chromium (`/opt/ms-playwright/chromium-1255/chrome-linux64/chrome`) na dwóch viewportach:
- **Desktop:** `1440 × 900`
- **Mobile:** `390 × 844` (iPhone 14/15 Pro width)

Wszystkie zrzuty ekranu wygenerowano wyłącznie w katalogu roboczym poza repozytorium Git (zero plików `.png` w repozytorium).

### 2.1 Defekty wykryte w Przebiegu 1 i zastosowane poprawki

| # | Aplikacja / Zakładka | Wykryty problem w Przebiegu 1 | Przyczyna i wdrożona poprawka | Status po poprawce |
|---|---|---|---|---|
| 1 | `quick_flip.html` (Desktop & Mobile) | Przyciski `.preset-btn` miały wysokość `25px` (< próg `28px` dla komfortu dotykowego). | Podniesiono `min-height: 32px` i padding w `scripts/build_quick_flip_html.js`, zregenerowano `scanner/quick_flip.html`. | ✅ `minButtonHeight: 32px` |
| 2 | `flip_dashboard.html` (Feed) | Przycisk `#healthToggleBtn` (`.toggle-btn`) miał wysokość `24px`. | Ustawiono `min-height: 30px; padding: 5px 12px` w `scanner/flip_dashboard.html`. | ✅ `minButtonHeight: 30px` |
| 3 | `flip_dashboard.html` (Mobile `390px`, Feed) | Po odznaczeniu filtra ukrywania ryzykownych ofert `innerText` nie wykrywał off-screen karty `LIKELY_FAKE`. | Usunięto `content-visibility: auto` z `.card`, który odkładał layout/renderowanie tekstu poza viewportem na telefonach. | ✅ `showsLikelyFake: true` |
| 4 | `flip_dashboard.html` (Mobile `390px`, Portfolio & Finance) | Poziomy overflow na `390px`: `scrollWidth = 517px` (Portfolio) oraz `594px` (Finance). | Dodano `min-width: 0; max-width: 100%` dla `.pf-grid-2 > *`, `.panel-box`, `.panel` oraz `.table-wrap { max-width: 100%; overflow-x: auto }`. | ✅ `0px overflow` (`390 === 390`) |
| 5 | `ui_pro_widgets.js` & `playwright_ui_audit.py` | Przyciski filtra Tier 1 w Matrycy 43 Sklepów miały prefiks emoji (`🟢 Tier 1`) bez ustandaryzowanego `data-tier="1"`, a na `quick_flip.html` licznik wierszy tabeli zliczał wiersze sąsiedniego Alokatora (`59 → 36`). | Dodano atrybuty `data-tier`, `data-brand`, `data-tier-row` w `scripts/ui_pro_widgets.js` oraz zawężono selektor wierszy w `_test_store_matrix_tier1` do `[data-tier-row]` odporny na re-render `innerHTML`. | ✅ `43 → 20` (`PASS` w obu aplikacjach) |

### 2.2 Wyniki końcowe (Przebieg końcowy — `overall_pass: true`, `defect_count: 0`)

| Aplikacja & Zakładka | Viewport | Overflow (`scrollWidth - vw`) | Kontrast WCAG (min.) | Przyciski (min. H) | Nagłówki | Błędy JS/Konsoli |
|---|---|---:|---:|---:|---|---:|
| `quick_flip.html` — Evaluator | `1440×900` | `0 px` ✅ | `4.72:1` (75 elem.) ✅ | `32 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `quick_flip.html` — Watchlist 150 | `1440×900` | `0 px` ✅ | `6.20:1` (1069 elem.) ✅ | `32 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `quick_flip.html` — Alokator / NDG / 43 Sklepy | `1440×900` | `0 px` ✅ | `5.43:1` (303 elem.) ✅ | `30 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `quick_flip.html` — wszystkie 3 zakładki | `390×844` | `0 px` ✅ | `4.72–6.20:1` ✅ | `30–32 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `flip_dashboard.html` — Feed | `1440×900` / `390×844` | `0 px` / `0 px` ✅ | `6.20:1` (168 elem.) ✅ | `30 / 32 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `flip_dashboard.html` — Watchlist 150 | `1440×900` / `390×844` | `0 px` / `0 px` ✅ | `6.20:1` (633 elem.) ✅ | `30 / 30 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `flip_dashboard.html` — Alokator / NDG / 43 | `1440×900` / `390×844` | `0 px` / `0 px` ✅ | `5.43:1` (277 elem.) ✅ | `30 / 30 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `flip_dashboard.html` — Portfolio | `1440×900` / `390×844` | `0 px` / `0 px` ✅ | `6.37:1` (130 elem.) ✅ | `28 / 28 px` ✅ | 0 kolizji ✅ | `0` ✅ |
| `flip_dashboard.html` — Finanse PL & Cło | `1440×900` / `390×844` | `0 px` / `0 px` ✅ | `6.20:1` (152 elem.) ✅ | `34 / 34 px` ✅ | 0 kolizji ✅ | `0` ✅ |

### 2.3 Macierz testów interaktywnych Playwright (Desktop `1440px` + Mobile `390px`)

| Test interaktywny | `quick_flip.html` | `flip_dashboard.html` | Wynik |
|---|---|---|---|
| Preset `OLX Fejk 1:1` (Anti-Fake + decyzja `OMIŃ`) | ✅ `showsFakeVerdict=true`, `showsSkipDecision=true` | — (filtr ryzykownych) | **PASS** |
| Preset `Footpatrol UK £145` (cło UK DDU + VAT) | ✅ `showsCustomsOrDdu=true`, `0px overflow` | — | **PASS** |
| Filtr marki `Nike` w feedzie kart | — | ✅ `6 → 1` karta (wyłącznie Nike) | **PASS** |
| Przełącznik „Ukryj ryzykowne / Fake” | — | ✅ `6 → 7` kart, pokazuje `LIKELY_FAKE` | **PASS** |
| Wyszukiwarka Watchlisty Top 150 (`"Kobe"`) | ✅ `150 → 4` SKU (`hasKobe=true`) | ✅ `150 → 4` SKU (`hasKobe=true`) | **PASS** |
| Alokator Kapitału 0-1 — klik `10 000 zł` | ✅ przelicza koszyk + ROI + zysk | ✅ przelicza koszyk + ROI + zysk | **PASS** |
| Pasek limitu NDG 2026 (`10 813,50 zł / kw.`) | ✅ widoczny z suwakiem symulacji | ✅ `46%` (4 970 zł z 4 sprzedaży) | **PASS** |
| Matryca 43 Sklepów — filtr `Tier 1` | ✅ `43 → 20` sklepów Direct HTTP | ✅ `43 → 20` sklepów Direct HTTP | **PASS** |

---

## 3. Audyt zgodności z GitHub Actions na `origin/main` (ochrona `data/*.json`)

Porównano `.github/workflows/*.yml`, `scripts/push_prices.py`, `scripts/merge_data_json.py`, `scripts/build_site.py` oraz listę plików `data/` między `origin/main` a `ag-resell-finance-polish` (bez edycji chronionych plików `.github/workflows/*.yml` ani `config/rules.yaml`).

### 3.1 Różnice workflowów między `origin/main` a `ag-resell-finance-polish`

1. **`.github/workflows/scan.yml` (cron co godzinę `"7 * * * *"`):**
   - Na `origin/main` skan używał starego `git add -- data/feeds7/cloud-full.json && git pull --rebase origin main && git push`, podatnego na konflikty rebase'owe podczas równoległych pushy.
   - Na `ag-resell-finance-polish` skan jest już ulepszony do **bezkonfliktowego git-plumbing push** (`python scripts/push_prices.py --feed data/feeds7/cloud-full.json`) oraz `git fetch -q origin main && git restore --source=FETCH_HEAD --worktree -- data/lens_live.json data/store_prices.json data/feeds7`, a następnie `python scripts/merge_data_json.py --verify` i `python scripts/push_prices.py --push`.
2. **`.github/workflows/deploy-site.yml` (publikacja GitHub Pages z `main`):**
   - Na `ag-resell-finance-polish` rozszerzono listę trigger `paths` o `scrapers/**`, `scripts/sku_extractor.js`, `config/stores.json`, `data/sku_price_cache.json`, `data/resell_benchmarks.json`, dodano Node.js 22 oraz weryfikację `merge_data_json.py --verify` przed `python scripts/build_site.py build7`.
3. **`.github/workflows/ci.yml` (nowy workflow CI na `ag-resell-finance-polish`):**
   - Uruchamia `unittest`, testy Node.js, `node --check` na skryptach oraz inline JS w `board7.html` i `flip_dashboard.html`, walidację JSON oraz skaner wycieku sekretów (`Public-repo secret leak guard`).

### 3.2 Macierz bezpieczeństwa plików `data/*.json` przy automatycznych skanach po mergu

`scripts/push_prices.py` (funkcje `_commit_and_push_blobs`, `push`, `push_feed`) buduje commit w **odizolowanym tymczasowym indeksie Gita** (`GIT_INDEX_FILE` + `git read-tree FETCH_HEAD` → `hash-object` → `update-index` → `write-tree` → `commit-tree`) i zapisuje na `origin/main` wyłącznie wskazane bloby — **nigdy nie rusza pozostałych plików `data/*.json`!**

| Plik w `data/` | Obecny na `origin/main`? | Modyfikowany przez `scan.yml`? | Ryzyko nadpisania przez cron po mergu | Mechanizm ochrony |
|---|---|---|---|---|
| `data/resell_benchmarks.json` (**150 SKU**) | ❌ nowy w gałęzi | ❌ **NIE** | **0% (BEZPIECZNY)** | Poza listą blobów `push_prices.py` (`LENS`, `SHOPS`, `feeds7/cloud-full.json`). |
| `data/sku_price_cache.json` | ❌ nowy w gałęzi | ❌ **NIE** | **0% (BEZPIECZNY)** | Nie jest ruszany przez `scan.yml` ani `push_prices.py`. |
| `data/feeds7/cloud-full.json` | ✅ tak | ✅ tak (`push_feed`) | **0% (chroniony stampem)** | `push_feed()` odrzuca starszy `stamp` (`remote_stamp >= local_stamp`), retry 6x na najnowszym `FETCH_HEAD`. |
| `data/lens_live.json` | ✅ tak | ✅ tak (`push`) | **0% (bezstratny merge)** | `merge()` zachowuje rekord z ceną nad pustym, `source='code'` nad `lens` oraz zachowuje `code_try`/`lens_try` z obu stron. |
| `data/store_prices.json` | ✅ tak | ✅ tak (`push`) | **0% (bezstratny merge)** | `_merge_shop_entry()` wybiera nowszy timestamp `at` i łączy mapę rozmiarów `m`. |
| `data/feeds7/{laptop,server}-*.json` | ✅ tak | ❌ NIE (tylko `restore` przed odczytem) | **0% (BEZPIECZNY)** | `scan.yml` publikuje tylko `cloud-full.json`. |
| `data/deals_cloud.json`, `data/demo_deals.json`, `data/local_picks.json`, `data/scanner_brain.json`, `data/sent_alerts.json`, `data/vinted_live.json`, `data/vinted_prices.json` | ✅ tak | ❌ NIE | **0% (BEZPIECZNY)** | Nie są commitowane przez `push_prices.py`. |

### 3.3 Lista kontrolna i rekomendacje przy scalaniu na `main`

Ponieważ `.github/workflows/*.yml` są celowo niezmodyfikowane w tym commicie, przy scalaniu `ag-resell-finance-polish` → `main` warto uwzględnić 3 drobne punkty:

1. **Rozwiązywanie ewentualnego konfliktu merge na `data/*.json` (przez godzinowy cron `scan.yml`):**
   Podczas `git merge --no-ff ag-resell-finance-polish` na `main`, jeśli od ostatniego syncu wpadły świeże ceny w `data/lens_live.json`, `data/store_prices.json` lub `data/feeds7/*.json`, użyj gotowego bezstratnego narzędzia z repozytorium:
   ```bash
   python3 scripts/merge_data_json.py --git-resolve
   python3 scripts/merge_data_json.py --verify
   ```
   Dzięki temu nie utracisz ani jednego wpisu cenowego ze świeżego skanu na `main` i zachowasz nowe `data/resell_benchmarks.json` (150 SKU) oraz `data/sku_price_cache.json`.
2. **Rozszerzenie kroku `node --test` i `node --check` w `.github/workflows/{ci,scan,deploy-site}.yml` (po mergu):**
   Obecnie workflowy uruchamiają `node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js`. Po scaleniu warto zmienić tę linię na glob obejmujący wszystkie 9 plików testów Node.js (Wave 1–9 + Pro UI):
   ```bash
   node --test tests/*.test.js
   ```
   Dodatkowo w `ci.yml` warto dopisać `node --check` dla `scripts/ui_pro_widgets.js`, `scripts/hold_vs_flip_advisor.js`, `scripts/capital_allocator.js`, `scripts/store_smoke_matrix.js`, `scripts/market_movers.js`, `scripts/vault_backup.js`, `scripts/brand_size_matrix.js`, `scripts/quick_flip_evaluator.js`, `scripts/resell_tax_pl.js`, `scripts/import_cost_calc.js`.
   *(Uwaga: `tests/test_ui_pro_bridge.py` i pozostałe bridge'y Pythona uruchamiane przez `python -m unittest discover -s tests` JUŻ automatycznie weryfikują kluczowe moduły JS w obecnym CI!)*
3. **Publikacja `quick_flip.html` obok `board7` w GitHub Pages (`scripts/build_site.py`):**
   `scripts/build_site.py` obecnie renderuje `scanner/board7.html` → `build7/index.html`, ale nie kopiuje jeszcze `scanner/quick_flip.html` do katalogu `build7/`. Dodanie 2 linii kopiujących `scanner/quick_flip.html` → `site_dir / "quick_flip.html"` w `scripts/build_site.py` po mergu sprawi, że na GitHub Pages będzie dostępny od razu mobilny `https://<user>.github.io/perelki/quick_flip.html` (gotowy jako cel dla Browser Bookmarkletu!).

---

## 4. Jak odtworzyć pełny audyt lokalnie

```bash
# 1. Regeneracja scanner/quick_flip.html (po zmianach w build_quick_flip_html.js / ui_pro_widgets.js / resell_benchmarks.json)
node scripts/build_quick_flip_html.js

# 2. Pełny audyt wizualny i interaktywny Playwright (1440x900 + 390x844)
python3 scripts/playwright_ui_audit.py --screenshots-dir /tmp/perelki_ui_shots --output-json /tmp/perelki_ui_audit.json

# 3. Wszystkie testy Node.js + Python (100% PASS)
node --test tests/*.test.js
python3 -B -m unittest discover -s tests
```

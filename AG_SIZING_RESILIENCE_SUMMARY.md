# FALA 6 — Brand-Specific Sneaker Sizing Matrix & Live Resilience Test Suite

**Branch:** `ag-resell-finance-polish`
**Status:** ✅ **495 / 495 testów PASS** (**45/45** Node.js + **450/450** Python `unittest`)
**Bezpieczeństwo:** Publiczne repozytorium — **0 kluczy, tokenów i sekretów**, zero zależności zewnętrznych (czysty Node.js 22 UMD + Python 3.12 stdlib), nienaruszone `config/rules.yaml` oraz `.github/workflows/*.yml`.

---

## 1. Precyzyjna Matryca Rozmiarówek per Marka (6 marek resellu)

W resellu najczęstsze i najdroższe pomyłki rozmiarowe wynikają z używania jednej „uniwersalnej” tabeli Nike dla wszystkich producentów oraz mylenia rozmiarów **WMNS / MENS / GS**. W Fali 6 zbudowano wspólny standard per marka w JS (`scripts/brand_size_matrix.js`) oraz zsynchronizowano go 1:1 w Pythonie (`scrapers/sizes.py`) i aplikacji mobilnej Quick-Flip (`scanner/quick_flip.html`).

### Kluczowe różnice zaimplementowane w matrycach

| Marka | Skala EU | Przesunięcie WMNS vs MENS | Relacja UK vs US (Men) | Przykłady krytycznych różnic |
| :--- | :--- | :--- | :--- | :--- |
| **Nike / Jordan** | Co `0.5` EU | **`+1.5 US`** (`UK = US W - 2.5`) | `UK = US M - 1.0` | `US 10.5 = UK 9.5 = EU 44.5 (28.5 cm)`; `US W 10 = EU 42` (**NIE EU 44!**); `GS` max `7Y / EU 40` |
| **adidas** | Francuska **`1/3` i `2/3`** | **`+1.0 US`** (`UK = US W - 1.5`) | `UK = US M - 0.5` | `US 10.5 = UK 10 = EU 44 2/3 (JP 285)`; `US W 8 = EU 40` (vs Nike `EU 39`!) |
| **New Balance** | Co `0.5` (**pomija EU 41, 43.5, 46**) | **`+1.5 US`** (`UK = US W - 2.0`) | `UK = US M - 0.5` | **`UK 9 = EU 43`** (vs Nike `UK 9 = EU 44`!); `US 8 = EU 41.5`; `US 12 = EU 46.5` |
| **Asics** | Co `0.5` (**pomija EU 41, 43, 45.5**) | **`+1.5 US`** (`UK = US W - 2.0`) | `UK = US M - 1.0` | **`US 9.5 = UK 8.5 = EU 43.5`** (Asics nie produkuje EU 43!); `US 11.5 = EU 46` |
| **Salomon** | Francuska **`1/3` i `2/3`** | **`+1.0 US`** (`UK = US W - 1.5`) | `UK = US M - 0.5` | `US 9.5 = UK 9 = EU 43 1/3`; `US 10.5 = UK 10 = EU 44 2/3`; `US W 8 = EU 40` |

### Ochrona przed pułapkami rozmiarowymi (Anti-Mixup)
- **Twarda detekcja GS / Youth (`YOUTH_GS`):** wyłapuje tokeny `3.5Y–7Y`, `12C`, `5K`, słowa kluczowe (`GS`, `Grade School`, `Youth`, `Młodzieżowe`, `Dziecięce`) oraz znane prefiksy SKU GS (`CW1590-`, `408452-`, `554725-`, `GC\d{3,4}` NB GS, `1204A` Asics GS).
- **Górny limit GS (`gsOutOfRange`):** rozmiar powyżej `7Y / EU 40` oznaczony jako GS od razu podnosi flagę ostrzegawczą (w oryginalnej rozmiarówce GS nie ma EU 42!).
- **Blokada `GS_YOUTH_TRAP` w `scripts/quick_flip_evaluator.js`:** para GS (np. `6.5Y / EU 39`) **nigdy** nie otrzyma fałszywego werdyktu `KUP` na bazie benchmarków dla dorosłych modeli i nigdy nie udaje rozmiaru `HOT`.
- **Ostrzeżenie przesunięcia WMNS/MENS (`mensShiftWarningPl`):** przy wejściu `US W 10` (Nike) lub `US W 8` (adidas) system jawnie wypisuje różnicę względem skali MENS (`Nike / Jordan WMNS US 10 = EU 42 (przesunięcie +1.5 US vs MENS, gdzie US 10 to EU 44)!`).
- **Auto-detekcja marki po SKU / tytule / ułamkach `1/3`, `2/3`** oraz funkcja `compareBrandEquivalent('UK 9')` porównująca ten sam rozmiar we wszystkich 5 tabelach.

### Przykłady użycia CLI
```bash
# Konwersja i płynność rozmiaru dla konkretnej marki
node scripts/brand_size_matrix.js --size "US 10.5" --brand adidas
node scripts/brand_size_matrix.js --size "UK 9" --brand "New Balance"
node scripts/brand_size_matrix.js --size "6.5Y" --sku CW1590-100

# Porównanie UK 9 między wszystkimi 5 matrycami marek
node scripts/brand_size_matrix.js --compare "UK 9" --gender men
```

### Integracja z Quick-Flip HTML (`scanner/quick_flip.html`)
- `scripts/brand_size_matrix.js` został wpięty w `scripts/quick_flip_evaluator.js` oraz w generator `scripts/build_quick_flip_html.js` (wstrzykiwany jako UMD `globalThis.PerelkiBrandSizeMatrix` przed `PerelkiQuickFlip`).
- Pole rozmiaru w `scanner/quick_flip.html` przyjmuje teraz bezpośrednio `EU`, `US`, `US W`, `UK`, `CM`, `JP`, ułamki `44 2/3` / `44⅔` i tokeny `6.5Y`, pokazując przeliczone odpowiedniki i etykietę `HOT / MID / BRICK / YOUTH_GS` w karcie KPI.

---

## 2. Stress-Test Odporności Parserów (Chaos / Fuzz & HTTP Resilience)

Zbudowano dwujęzyczną baterię stress-testów:
- **Node.js:** `tests/test_brand_size_matrix_and_chaos.test.js` (7 testów, w tym **120 deterministycznych iteracji fuzzingu** na wszystkich 8 silnikach JS).
- **Python:** `tests/test_chaos_resilience.py` (15 testów, w tym **16 wrogich payloadów × wszystkie 23 adaptery sklepów = 368 kombinacji chaosu**, **200 deterministycznych iteracji fuzzingu** oraz testy HTTP 429/403/anti-bot/HealthMonitor).

### Zakres testów chaosu
1. **Uszkodzony i ucięty HTML, puste/błędne JSON-LD, nie-słownikowe JSON-LD (`null`, `123`, `itemListElement: 42`), uszkodzone `__NEXT_DATA__`, zepsuty JSON Shopify/Algolia/Nike/Zalando/OLX, 200 KB śmieci (ochrona przed ReDoS).**
2. **Dziwne waluty i formaty cen:** `1 299,99 zł`, `1\u00a0299,99\u202fPLN` (wąska spacja nierozdzielająca), `€149.95`, `149,95 €`, `&#x20AC;149.95`, `£119.00`, `1.299,00 €`, `1.299 €`, ujemne ceny (`-50 zł`, `-€149.95`, `−199 PLN`), `Gratis`, `N/A`, `NaN`, `Infinity`, `bool`.
3. **Mieszane kodowania UTF-8:** UTF-8 BOM (`\ufeff`), bajty zerowe (`\x00`), polskie znaki (`żółć łoś`), emoji, encje HTML (`&amp;`, `&nbsp;`, `&#x20AC;`) oraz wektory XSS (`</script><img src=x onerror=alert(1)>`).
4. **Odporność sieciowa HTTP (`RateLimitedHttpClient` + `HealthMonitor`):**
   - `429 Too Many Requests` z nagłówkiem `Retry-After` i exponential backoff + odzyskanie na 3. próbie.
   - `403 Forbidden` oraz fałszywe `200 OK` z ekranami **Cloudflare (`Just a moment...`)**, **DataDome** i **PerimeterX (`px-captcha`)** — natychmiastowe fail-fast bez marnowania retry.
   - `5xx` i timeouty sieciowe + eskalacja `HealthMonitor` (`yellow` → `yellow` → `red` po 3 kolejnych błędach → powrót do `green` po udanym skanie).
   - Izolacja nieoczekiwanych wyjątków parsera w `StoreAdapter.fetch_offers` jako `parse_error`.

---

## 3. Realne błędy wykryte i naprawione dzięki Fali 6

Stress-testy i nowa matryca od razu wychwyciły i naprawiły **konkretne błędy produkcyjne**:

1. **Błędne mapowanie UK → EU dla New Balance w `scrapers/sizes.py`:** wcześniej wszystkie marki poza adidasem używały przesunięcia Nike (`UK = US - 1`), przez co np. `New Balance UK 9` ze sklepów UK (END. Clothing, ASOS) pokazywało się jako `EU 44` zamiast oficjalnego **`EU 43`** (błąd o 1 pełny rozmiar EU!). Zaktualizowano także 2 stare asercje New Balance w `tests/test_multistore_v2.py`.
2. **Kolizja SKU z ceną EUR w `scripts/quick_flip_bookmarklet.js`:** tekst `Nike Dunk Low DD1391-100 €149.95` wcześniej dopasowywał `100 €` (końcówkę SKU!) zamiast `€149.95`. Naprawiono priorytet prefiksów walut (`€149.95` / `£119.00`) przed sufiksami oraz dodano obsługę `\u202f` i ujemnych cen.
3. **Dryf typów JSON w 16 adapterach sklepów (`pl_stores.py`, `eu_stores.py`, `resale_pl.py`, `base.py`):** dodano defensywne helpery `_as_list()` / `_as_dict()` oraz zdejmowanie BOM/null-bajtów, eliminując `AttributeError` i `TypeError` przy polach typu `sizes: 123`, `params: 123`, `products: [null]` czy `objects: [null]` (m.in. Sizeer, JD Sports, eobuwie, MODIVO, PRM, WS2, Zalando, Nike, adidas, BSTN, END, SVD, Solebox, Foot Locker, ASOS, OLX).
4. **Ujemne ceny i `NaN`/`Infinity`/`bool` w `scrapers/base.py:parse_price`:** wcześniej `parse_price("-50 zł")` zwracało `+50.0`, `parse_price(True)` zwracało `1.0`, a `parse_price(float("inf"))` zwracało `inf`. Wszystkie zwracają teraz bezpiecznie `0.0`.
5. **Tolerancja brakujących rozmiarów Asics/NB oraz nieobsługiwane waluty (`JPY`) w `quick_flip_evaluator.js`:** rozszerzono tolerancję `findByEu` do `0.55` (jawne ostrzeżenie dla nieistniejącego `Asics EU 43 → EU 43.5`) oraz dodano łagodny fallback `UNSUPPORTED_CURRENCY` zamiast wyjątku.
6. **Prefiksowane ułamki EU (`EU 38 2/3`) w `scrapers/sizes.py`:** zabezpieczono rozbijanie po `/` przed przecinaniem `EU 38 2/3` / `FR 44 2/3`.

---

## 4. Zmienione i dodane pliki

- **Nowe:**
  - `scripts/brand_size_matrix.js` — pełna matryca rozmiarówek dla 6 marek (Men/Women/GS + CLI + UMD)
  - `tests/test_brand_size_matrix_and_chaos.test.js` — testy jednostkowe matrycy i 120-iteracyjny fuzzer JS
  - `tests/test_chaos_resilience.py` — 6-markowe testy Python + 368 kombinacji chaosu na adapterach + 200-iteracyjny fuzzer + testy HTTP 429/403/anti-bot/HealthMonitor
  - `AG_SIZING_RESILIENCE_SUMMARY.md` — niniejszy raport
- **Zaktualizowane / utwardzone:**
  - `scrapers/sizes.py` — pełna parytetowa matryca 6 marek (Nike/Jordan, adidas, NB, Asics, Salomon) + fix `EU 38 2/3`
  - `scrapers/base.py` — utwardzenie `parse_price`, `clean_text`, `extract_json_ld`, `parse_json_ld_offers`, `parse_shopify_json`
  - `scrapers/adapters/pl_stores.py`, `scrapers/adapters/eu_stores.py`, `scrapers/adapters/resale_pl.py` — utwardzenie 16 adapterów przeciwko dryfowi typów JSON i BOM/null
  - `scripts/quick_flip_evaluator.js` — podpięcie `brand_size_matrix.js`, blokada `GS_YOUTH_TRAP`, łagodna obsługa nieobsługiwanych walut
  - `scripts/quick_flip_bookmarklet.js` — poprawka kolizji SKU + `€`, utwardzenie `parseNumericPrice`
  - `scripts/build_quick_flip_html.js` & `scanner/quick_flip.html` — wbudowanie `brand_size_matrix.js`, wyświetlanie konwersji rozmiaru i odznaki `YOUTH_GS`
  - `tests/test_multistore_v2.py` — aktualizacja 2 asercji New Balance UK→EU na oficjalną tabelę NB

---

## 5. Wyniki weryfikacji

```bash
node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js \
  tests/test_resell_finance_polish.test.js tests/test_quick_flip_evaluator.test.js \
  tests/test_brand_size_matrix_and_chaos.test.js
# -> 45 / 45 PASS (0 fail)

python3 -B -m unittest discover -s tests
# -> Ran 450 tests ... OK (0 fail, 0 errors)
```

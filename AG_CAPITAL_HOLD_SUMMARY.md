# FALA 7 — Deadstock Hold-vs-Flip Forecaster & Market Liquidity Analyzer

**Branch:** `ag-resell-finance-polish`
**Status:** ✅ **505 / 505 testów PASS** (**52/52** Node.js + **453/453** Python `unittest`)
**Bezpieczeństwo:** Publiczne repozytorium — **0 kluczy, tokenów i sekretów**, zero zależności zewnętrznych (czysty Node.js 22 CommonJS/UMD + Python 3.12 stdlib), nienaruszone `config/rules.yaml` i `.github/workflows/*.yml`.

---

## 1. Deadstock Hold-vs-Flip Forecaster & Liquidity Analyzer (`scripts/hold_vs_flip_advisor.js`)

Moduł rozwiązuje kluczowy dylemat resellera: **czy spieniężyć parę od razu i szybko obrócić gotówką, czy przytrzymać Deadstock do szczytu sezonowego lub kolekcjonerskiego?**

### Co analizuje silnik (`adviseHoldVsFlip`)
1. **18 profili sylwetek resellu (`SILHOUETTE_PROFILES`)** automatycznie rozpoznawanych z SKU, tytułu i bazy Top 50 (`data/resell_benchmarks.json`):
   - **Jordan:** `aj4_retro`, `aj1_high_og`, `aj1_low_og`, `aj3_retro`, `aj1_mid`
   - **Nike:** `dunk_low_gr`, `sb_dunk`, `nike_classic_gr` (AF1, Air Max, Vomero 5, P-6000)
   - **New Balance:** `nb_2002r_pp` (Protection Pack), `nb_2002r_gr`, `nb_9060`, `nb_1906r` (1906R / 530 / 550)
   - **Asics:** `asics_kayano_14`, `asics_runner_gr` (Gel-NYC / Gel-1130 / GT-2160)
   - **Salomon:** `salomon_xt6` (XT-6 / XT-4 / ACS Pro)
   - **adidas:** `yeezy_slide` (zakończona produkcja), `adidas_terrace` (Samba / Gazelle / Spezial / Campus)
2. **Analizator płynności rynku (`analyzeMarketLiquidity`):**
   - Wylicza `liquidityScore` (0–100) z twardymi sufitami per kategoria rozmiaru (`HOT ≤ 100`, `MID ≤ 84`, `YOUTH_GS ≤ 52`, `BRICK ≤ 48`) i korektą stanu (`DS` vs `NO_BOX` vs `USED`), tak aby rozmiar `MID` nigdy nie udawał płynności `HOT` nawet w szczycie Q4.
   - Uwzględnia **sezonowość Q1–Q4** (np. `Salomon XT-6`: dołek Q2 `0.93` → szczyt Q3/Q4 `1.09 / 1.13`; `Asics Gel-Kayano 14` & `Yeezy Slide`: dołek Q1 → szczyt Q2/Q3; `AJ4 / AJ1 High OG`: szczyt Q4).
3. **3 porównywane horyzonty z kosztem zamrożenia kapitału i Annualized ROI %:**
   - **`QUICK FLIP TERAZ`** — realny cykl sprzedaży + koszt kapitału + roczna stopa rotacji (`Annualized ROI %`).
   - **`SHORT HOLD (1–3 mies.)`** — celuje w kolejny kwartał (`Q+1`), uwzględniając sezonowy skok popytu, ryzyko restocku (`RESTOCK_RISK_DRAG`), koszt kapitału (`capitalCostAnnualPct`, domyślnie 18%/rok) oraz magazynowanie.
   - **`LONG HOLD (6+ mies.)`** — celuje w szczytowy kwartał i aprecjację DS kolekcjonerską.
4. **Twarde bezpieczniki przed błędnym holdem:**
   - Zawsze wymusza **`QUICK FLIP TERAZ`** dla: par nie-DS (`USED`, `NO_BOX`, `B_GRADE`), rozmiarów `BRICK` i `YOUTH_GS`, sylwetek o wysokim/ekstremalnym ryzyku restocku (np. Nike Dunk Low Panda, adidas Samba OG, AJ1 Mid) oraz przy wysokim koszcie kapitału (`≥ 30%/rok` — mały budżet wymagający szybkiego obrotu).

### Przykładowe wyniki decyzji
| Model (SKU) | Rozmiar / Kwartał | Koszt kap. | Decyzja | Zysk ekon. QF → Rekom. | Annualized ROI (QF / SH / LH) |
| :--- | :--- | :---: | :--- | :---: | :---: |
| Nike Dunk Low Panda (`DD1391-100`) | EU 43 HOT / Q2 | 18% | **QUICK FLIP TERAZ** | `+94 zł` (LH `-53 zł`!) | `1835% / 59% / -26%` |
| Salomon XT-6 Phantom (`L41086600`) | EU 44 HOT / Q2 | 15% | **SHORT HOLD (1–3 mies.)** | `+128 zł → +210 zł` | `1209% / 196% / 51%` |
| Asics Gel-Kayano 14 (`1201A019-108`) | EU 43.5 HOT / Q1 | 16% | **SHORT HOLD (1–3 mies.)** | `+178 zł → +337 zł` | `1674% / 278% / 81%` |
| Air Jordan 4 Military Black (`DH6927-111`) | EU 43 HOT / Q1 | 12% | **LONG HOLD (6+ mies.)** | `+218 zł → +628 zł` | `1168% / 156% / 86%` |
| Air Jordan 4 Military Black (`DH6927-111`) | EU 43 HOT / Q3 | 14% | **SHORT HOLD (1–3 mies.)** | `+218 zł → +343 zł` | `1168% / 164% / 58%` |
| Air Jordan 4 Military Black (`DH6927-111`) | EU 48 BRICK / Q1 | 12% | **QUICK FLIP TERAZ** | blokada hold na BRICK | `106% / 67% / 35%` |

### CLI
```bash
node scripts/hold_vs_flip_advisor.js --sku DH6927-111 --size 43 --buy 980 --profit 220 --quarter Q1 --capcost 12
node scripts/hold_vs_flip_advisor.js --sku L41086600 --size 44 --buy 490 --profit 130 --quarter Q2
```

---

## 2. Reseller Capital Allocator & Knapsack Optimizer (`scripts/capital_allocator.js`)

Symulator i optymalizator portfela zakupowego dla budżetów **2 000 / 5 000 / 10 000 zł** (lub dowolnej kwoty PLN).

### Algorytm i ograniczenia ryzyka (`optimizeBasket` & `simulateBudgetTiers`)
- **Dokładny problem plecakowy 0-1 (Exact Branch-and-Bound)** z matematycznie dopuszczalnym górnym oszacowaniem ułamkowym (uwzględniającym premię dywersyfikacji marek) — gwarantuje wyższy lub równy wynik względem naiwnego sortowania po ROI (`greedyBaseline` + `extraProfitVsGreedyPln`).
  - Przykład klasycznej pułapki z testów (budżet 2 000 zł): naiwne Greedy po ROI bierze 1 parę za 1 100 zł (`+242 zł`, 900 zł leży bezczynnie), a nasz Knapsack wybiera 2 pary za 2 000 zł (**`+430 zł`**, czyli **`+188 zł` czystego zysku więcej**!).
- **Twarde filtry bezpieczeństwa przed optymalizacją (`prepareCandidateOffers`):**
  - Automatycznie odrzuca oferty zablokowane przez Anti-Fake (`antiFakeBlocked` / `riskScore ≥ 50`), pułapki `YOUTH_GS`, oferty używane (`USED`), rozmiary `BRICK` (w trybach `fast_cashflow` i `balanced`) oraz oferty ze stratą — każda odrzucona trafia do `rejected[]` z kodem przyczyny.
- **Wielowymiarowa dywersyfikacja i 3 profile strategii (`STRATEGY_PROFILES`):**
  - `fast_cashflow` (max 15% Long Hold, max 55% marka, nacisk na prędkość obrotu),
  - `balanced` (domyślny: max 50% marka, max 40% SKU, max 2 szt./SKU, max 35% Long Hold, 0% BRICK),
  - `growth_hold` (do 65% kapitału w kolekcjonerskich DS Holdach).
- **Pełna analityka koszyka:** wykorzystanie budżetu %, rezerwa gotówkowa (`reserveCashPct`), zysk netto PLN, ROI %, Annualized Portfolio ROI %, ważony czas sprzedaży (dni), udział rozmiarów HOT %, rozkład marek i indeks koncentracji **HHI (Herfindahl-Hirschman)** oraz rozkład strategii `QUICK_FLIP / SHORT_HOLD / LONG_HOLD`.
- **Skalowalność:** dla dużych pul (> 32 okazji) stosuje pre-filtrację Pareto, rozwiązując optymalizację dla 45 ofert w **~19–40 ms**.

### CLI
```bash
node scripts/capital_allocator.js --file deals.json --budget 5000 --strategy balanced
node scripts/capital_allocator.js --file deals.json --simulate 2000,5000,10000 --strategy fast_cashflow
```

---

## 3. Nowe pliki i wyniki weryfikacji

- `scripts/hold_vs_flip_advisor.js` — Forecaster Hold-vs-Flip (UMD `globalThis.PerelkiHoldVsFlip` + CLI)
- `scripts/capital_allocator.js` — Optymalizator budżetu Knapsack Branch-and-Bound (UMD `globalThis.PerelkiCapitalAllocator` + CLI)
- `tests/test_hold_and_capital_allocator.test.js` — 7 rozbudowanych testów jednostkowych JS (sylwetki, płynność, bezpieczniki Quick Flip, Short/Long Hold, przewaga Knapsack nad Greedy, symulator 2k/5k/10k zł, chaos & skalowalność 45 ofert)
- `tests/test_wave7_hold_capital_bridge.py` — 3 testy mostkowe Python (składnia `node --check`, uruchomienie baterii JS, testy E2E obu CLI)
- `AG_CAPITAL_HOLD_SUMMARY.md` — niniejszy raport

```bash
node --test tests/test_js_tools.test.js tests/test_antifake_and_pricing.test.js \
  tests/test_resell_finance_polish.test.js tests/test_quick_flip_evaluator.test.js \
  tests/test_brand_size_matrix_and_chaos.test.js tests/test_hold_and_capital_allocator.test.js
# -> 52 / 52 PASS (0 fail)

python3 -B -m unittest discover -s tests
# -> Ran 453 tests ... OK (0 fail, 0 errors)
```

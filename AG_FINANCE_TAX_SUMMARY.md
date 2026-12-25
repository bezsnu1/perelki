# FALA 4 — Polski Reseller Finance & Tax Helper + UK/EU Customs Calculator + Win-Rate Leaderboard (`ag-resell-finance-polish`)

> **Gałąź:** `ag-resell-finance-polish` (utworzona z `origin/ag-resell-master` / `b37b03e`)  
> **Status testów:** ✅ **30/30** testów Node.js (`node --test`) + **435/435** testów Python (`unittest`, w tym render dashboardu, `node --check` inline JS i mostek Fali 4) — **100% na zielono**  
> **Bezpieczeństwo:** Zero sekretów, kluczy API ani tokenów; zero zewnętrznych zależności npm/pip; `config/rules.yaml` i `.github/workflows/` nietknięte.

---

## 1. Co zostało zbudowane

### A. Ewidencja Resellera PL / Limit Działalności Nierejestrowanej (NDG) & JDG — `scripts/resell_tax_pl.js`

Moduł UMD (Node.js CommonJS + przeglądarka `globalThis.PerelkiTaxPL` + CLI), dokładnie odwzorowujący polskie przepisy dla resellera:

- **Śledzenie przychodu vs ustawowy limit NDG (miesięczny i kwartalny):**
  - **Rok 2026+ (domyślny, po nowelizacji Prawa Przedsiębiorców):** limit **kwartalny = 225% płacy minimalnej** (`4 806 zł × 225% = 10 813,50 zł / kwartał`, orientacyjnie `3 604,50 zł / mies.`).
  - **Rok 2025 (tryb historyczny):** limit **miesięczny = 75% płacy minimalnej** (`4 666 zł × 75% = 3 499,50 zł / mies.`).
  - **Zasada ustawowa:** limit NDG liczony jest wyłącznie od **przychodu należnego ze sprzedaży** (`sellPricePLN`, z wykluczeniem pozycji `in_stock`, `listed` i `returned`), **nie** od zysku netto.
- **Wielostopniowe progi ostrzeżeń:**
  - `< 70%` → **`OK`** (`✅ BEZPIECZNIE`)
  - `70% – <85%` → **`WARNING_70`** (`⚠️ OSTRZEŻENIE ≥70%`)
  - `85% – <95%` → **`CRITICAL_85`** (`🟠 UWAGA ≥85%`)
  - `95% – <100%` → **`DANGER_95`** (`🔴 ALARM ≥95%`)
  - `≥ 100%` → **`LIMIT_EXCEEDED`** (`🚨 PRZEKROCZONO 100%` → flaga `mustRegisterJdg: true`, 7 dni na rejestrację JDG w CEIDG + automatyczne wykluczenie NDG z rekomendacji podatkowej!).
- **Monitoring DAC7 i zwolnienia podmiotowego z VAT:**
  - Per platforma sprzedażowa sprawdza progi **dyrektywy DAC7** (`≥ 30` transakcji lub `> 2 000 EUR` rocznie → prawdopodobny raport do KAS).
  - Śledzi roczny przychód względem **limitu VAT** (`240 000 zł` w 2026 / `200 000 zł` w 2025).
- **Porównywarka 4 polskich form opodatkowania (`comparePolishTaxRegimes`):**
  - `NDG (PIT-36 12% od dochodu, 0 zł zdrowotnej)`, `JDG Ryczałt 3% (handel) + składka zdrowotna wg progu przychodu`, `JDG Skala (12%/32% + 9% zdrowotna)`, `JDG Liniowy (19% + 4,9% zdrowotna)`.
- **Eksport ewidencji sprzedaży do CSV / Excel-ready UTF-8 BOM (`exportSalesLedgerCsv`):**
  - Plik rozpoczyna się od **UTF-8 BOM (`\uFEFF` / `EF BB BF`)**, używa polskiego separatora **`;`** i przecinka dziesiętnego (polski Excel otwiera `ą, ć, ę, ł, ń, ó, ś, ź, ż` oraz liczby bez zniekształceń),
  - Kolumny dla księgowej / PIT-36: `Lp.`, `Data sprzedaży`, `SKU`, `Opis`, `Cena zakupu (PLN)`, `Platforma`, `Prowizja (PLN)`, `Wysyłka sprzedawcy (PLN)`, `Cena sprzedaży (PLN)`, `Zysk netto (PLN)`, `ROI (%)`, `Sklep zakupu` + wiersz **`SUMA`**,
  - Wbudowana ochrona przed **CSV Formula Injection** (neutralizuje niebezpieczne prefiksy `=`, `+`, `-`, `@` w polach tekstowych przy zachowaniu ujemnych kwot zysku/straty).

---

### B. Kalkulator importu i cła UK / EU + realny Net Profit & ROI — `scripts/import_cost_calc.js`

Moduł UMD (`module.exports` + `globalThis.PerelkiImportCalc` + CLI) wpinający realny **Landed Cost PLN** bezpośrednio w `scripts/platform_fees.js`:

| Strefa / Przykładowe sklepy | Waluta | Cło EU (>150 EUR) | Polski VAT 23% przy odbiorze | Agencja celna kuriera |
|---|---|---|---|---|
| **UK DDU / DAP** (`Footpatrol UK`, `size? UK`, `END. UK`, `Offspring UK`) | **GBP** (`5,05`) | **`0%` ≤150 €** / **`16,9%`** obuwie syntetyk-siatka / **`8,0%`** obuwie skórzane / **`12,0%`** odzież | **TAK — 23%** od `(towar + wysyłka + cło)` *(czynny VAT JDG może odliczyć)* | **DHL 75 zł** / **UPS & FedEx 65 zł** / **Poczta 18,50 zł** |
| **UK DDP** (`END. Clothing EU`, `ASOS EU`) | **EUR** (`4,30`) | `0 zł` (rozliczone w koszyku DDP) | `0 zł` (w cenie) | `0 zł` |
| **Strefa EUR (Jednolity Rynek UE)** (`BSTN`, `SNS`, `SVD`, `Asphaltgold`, `AFEW`, `43einhalb`, `Overkill`, `Naked CPH`, `Kith EU`, `Courir`, `Solebox`, `Foot Locker EU`) | **EUR** (`4,30`) | **`0%`** | **`0 zł`** (VAT w cenie) | **`0 zł`** |
| **Polska** | **PLN** | `0%` | `0 zł` | `0 zł` |

**Przykład z testów (ten sam model, sprzedaż Vinted `1 050 zł`, ryczałt 3%):**
- `Footpatrol UK £135 GBP (DDU)` — na metce ~682 zł, ale po wysyłce, **16,9% cła (>150 €)**, **23% VAT PL** i **75 zł DHL** koszt lądowania przebija `1 050 zł` → realny flip **na minusie**!
- `BSTN DE €155 EUR (UE)` — darmowa wysyłka ≥150 €, `0%` cła, `0 zł` dopłaty VAT → koszt ~`670 zł` → **ponad +250 zł czystego zysku netto**!
- Funkcja `compareImportOffers(...)` automatycznie szereguje źródła zakupu po najwyższym realnym zysku netto po cłach i VAT.

---

### C. Leaderboard Sklepów i Marek (Win-Rate Analytics) — `scripts/store_leaderboard.js`

Łączy historię skanów (`deals` / `arbitrage`) ze zrealizowanym portfolio (`flip_portfolio.json`):
- Mierzy per **Sklep**, per **Marka** oraz per **Sklep × Marka** (`bestCombos`):
  - **Scan Win-Rate %** (odsetek prawdziwych perełek z min. zyskiem ≥80 zł, ROI ≥25%, bez fejków/ryzyk/BRICK),
  - **Trap Rate %** (odsetek pułapek i zablokowanych fejków — kara w punktacji i badge `⚠️ DUŻO PUŁAPEK`),
  - **Realized Win-Rate %**, łączny zysk netto PLN, ważone ROI %, średni czas obrotu (`avgHoldDays`),
  - Złożony **`efficiencyScore` (0–100)** z wygładzaniem próby (`k = 2`) i oceną `S / A / B / C`.

---

### D. Widok w panelu webowym — `scanner/flip_dashboard.html`

Dodano trzecią, w pełni interaktywną zakładkę **`🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`** (`#tabBtnFinance` / `#viewFinance`, zachowując 100% kompatybilności z istniejącymi zakładkami Feed i Portfolio oraz CSP):
1. **Ewidencja PL & Limit NDG:** pasek wykorzystania limitu z kolorowymi banerami 70%/85%/95%/100%, przełącznik `2026 kwartalny / 2025 miesięczny`, tabela okresów, porównywarka podatków NDG vs JDG i przycisk **`⬇ Eksport Ewidencji CSV (Excel UTF-8 BOM)`**.
2. **Interaktywny Kalkulator Importu & Cła UK/EU:** wybór presetu sklepu, ceny w walucie, kategorii cła, ceny odsprzedaży, platformy i statusu czynnego VAT → natychmiastowe przeliczenie Landed Cost, Net Profit i ROI.
3. **Leaderboard Sklepów i Marek na żywo:** automatycznie zasilany z załadowanego feedu oraz lokalnego Flip Portfolio.

---

## 2. Szybkie użycie (CLI)

```bash
# 1. Raport NDG/JDG/DAC7 + eksport ewidencji Excel UTF-8 BOM dla księgowej:
node scripts/resell_tax_pl.js \
  --input data/flip_portfolio.json \
  --year 2026 \
  --export-csv ewidencja_sprzedazy_2026.csv

# 2. Kalkulator importu i cła UK (Footpatrol GBP DDU) vs EU (BSTN EUR) z realnym Net Profit & ROI:
node scripts/import_cost_calc.js --store footpatrol_uk --price 135 --category footwear --sale 1050
node scripts/import_cost_calc.js --store bstn_eu --price 155 --category footwear --sale 1050

# 3. Leaderboard Sklepów i Marek (Win-Rate & ROI):
node scripts/store_leaderboard.js --deals data/multistore_deals.json --portfolio data/flip_portfolio.json
```

---

## 3. Pliki dodane i zmodyfikowane w Fali 4

- `scripts/resell_tax_pl.js` — Ewidencja Resellera PL, limity NDG (2026 kwartalny / 2025 miesięczny), alerty 70/85/95/100%, DAC7, VAT, porównywarka JDG, eksport CSV UTF-8 BOM
- `scripts/import_cost_calc.js` — Kalkulator importu i cła UK/EU/PL z automatycznym wyliczaniem Net Profit & ROI
- `scripts/store_leaderboard.js` — Leaderboard Sklepów, Marek i połączeń Sklep × Marka (Win-Rate & ROI Analytics)
- `scanner/flip_dashboard.html` — nowa zakładka UI `🇵🇱 Finanse PL, Cło UK/EU & Leaderboard`
- `tests/test_resell_finance_polish.test.js` — 7 rozbudowanych testów jednostkowych Node.js (limity NDG, CSV BOM + formula injection, cło UK ≤/>150 € vs UE, porównanie ofert, leaderboard)
- `tests/test_wave4_finance_bridge.py` — test Python weryfikujący render nowej zakładki dashboardu, składnię JS (`node --check`) i uruchamiający testy JS Fali 4
- `AG_FINANCE_TAX_SUMMARY.md` — niniejszy raport

---

## 4. Instrukcja merge'a

Gałąź `ag-resell-finance-polish` jest wypchnięta niezależnie (bez zmian na `main` ani `wip-sync`):

```bash
git fetch origin
git checkout ag-resell-master
git merge --no-ff origin/ag-resell-finance-polish
python3 -B -m unittest discover -s tests
node --test tests/test_resell_finance_polish.test.js
```

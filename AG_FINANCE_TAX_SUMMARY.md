# FALA 4 + FALA 5 — Polski Reseller Finance & Tax Helper, UK/EU Customs, Win-Rate Leaderboard + Quick-Flip Live Evaluator & Bookmarklet (`ag-resell-finance-polish`)

> **Gałąź:** `ag-resell-finance-polish` (utworzona z `origin/ag-resell-master` / `b37b03e`)  
> **Status testów:** ✅ **38/38** testów Node.js (`node --test`) + **435/435** testów Python (`unittest`, w tym render dashboardu, deploy `quick_flip.html`, `node --check` inline JS i testy VM sandboxu przeglądarki) — **473 testy PASS (100% na zielono)**  
> **Bezpieczeństwo:** Zero sekretów, kluczy API ani tokenów; zero zewnętrznych zależności npm/pip; bookmarklet 100% read-only (zero `eval`, `document.cookie`, `localStorage`, `fetch`); `config/rules.yaml` i `.github/workflows/` nietknięte.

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

## 2. FALA 5 — One-Click Resell Quick-Flip Live Evaluator & Browser Bookmarklet

### A. Silnik karty decyzji KUP / NEGOCJUJ / OMIŃ — `scripts/quick_flip_evaluator.js`

Moduł UMD (`module.exports` + `globalThis.PerelkiQuickFlip` + CLI) łączący w jednym wywołaniu wszystkie silniki projektu:
- **Import & Cło UK/EU (`scripts/import_cost_calc.js`):** automatyczne rozpoznanie sklepu z URL/nazwy (`Vinted`, `OLX`, `eobuwie`, `BSTN`, `END EU` vs `END UK /gb/`, `Footpatrol UK`, `size? UK`, `SNS`, `SVD`, `Asphaltgold`, `AFEW`, `43einhalb`, `Overkill`, `Naked CPH`, `Kith EU`), przeliczenie `PLN/EUR/GBP/USD`, wysyłka oraz cło EU >150 € + 23% VAT PL + agencja celna kuriera dla UK DDU.
- **Płynność rozmiaru EU / odzieży:** klasyfikacja **HOT** (męskie `42–45`, damskie `37.5–40.5`, ułamki adidas `38 2/3` / `42 2/3` / `43 1/3`, odzież `M/L/XL`), **MID** oraz **BRICK** z szacowanym czasem obrotu.
- **Progi Break-Even & Target Buy Price:** automatyczny lookup po SKU/nazwie w `data/resell_benchmarks.json` (Top 50) lub dynamiczne wyliczenie przez `solveBuyThresholds` dla ręcznej ceny sprzedaży.
- **Pełne porównanie 6 platform (`scripts/platform_fees.js`):** Vinted PL, OLX Polska, Allegro Lokalnie, StockX EU, GOAT/Alias EU, Klekt/Restocks EU z uwzględnieniem stanu (`DS` / `NO_BOX` / `USED`) i wybranego trybu podatkowego PL.
- **Tarcza Anti-Fake (`scripts/antifake_detector.js`):** twarda blokada podróbek, replik (`1:1`, `LJR`, `PK batch`, `bez pudełka i paragonu`) i niezgodnych SKU — wymusza werdykt **`OMIŃ`** niezależnie od pozornego zysku.
- **Werdykty decyzyjne:**
  - 🟢 **`KUP`** (`BUY`): bezpieczny Anti-Fake + spełniony próg zysku i ROI dla klasy rozmiaru (HOT ≥70 zł & ≥25% ROI, MID ≥80 zł & ≥30%, BRICK ≥95 zł & ≥40%).
  - 🟡 **`NEGOCJUJ`** (`NEGOTIATE`): marża poniżej celu (lub rozmiar BRICK wymagający głębszego rabatu) — silnik automatycznie wylicza konkretną **sugerowaną kontrofertę (`suggestedOfferPln`)** wprowadzającą zakup w strefę `KUP`.
  - 🔴 **`OMIŃ`** (`SKIP`): blokada Anti-Fake, koszt powyżej Break-Even, albo cło i VAT z UK DDU zabijające marżę (`UK_CUSTOMS_KILLED_MARGIN`).

### B. Bezpieczny Browser Bookmarklet — `scripts/quick_flip_bookmarklet.js`

- **100% read-only na karcie produktu:** zero `eval()`, zero `document.cookie`, zero `localStorage`/`sessionStorage`, zero `fetch`/`XMLHttpRequest`, zero mutacji DOM; otwiera wynik w nowej karcie z `noopener`, odrzuca niebezpieczne schematy URL (`javascript:`, `data:`) i bezpiecznie koduje parametry (`encodeURIComponent`, bez surowego `#`).
- **Inteligentna ekstrakcja ze stron:** czyta `JSON-LD` (`Product`/`offers`), tagi OpenGraph (`product:price:amount`), widoczne ceny (`PLN`/`zł`/`EUR`/`€`/`GBP`/`£`), 6-markowe SKU, rozmiary EU oraz (na Vinted/OLX/Allegro Lokalnie) opis ogłoszenia pod analizę Anti-Fake.

### C. Samowystarczalna mobilna aplikacja HTML — `scanner/quick_flip.html` (+ generator `scripts/build_quick_flip_html.js`)

- Działa **100% offline** (z dysku `file://` albo z GitHub Pages `quick_flip.html`) z wbudowanymi silnikami UMD i bazą Top 50 (`EMBEDDED_BENCHMARKS`), ścisłą polityką CSP, podpowiedziami SKU Top 50, przyciskami szybkich przykładów oraz **przeciąganym przyciskiem `⚡ Quick-Flip Sniper`** (drag-and-drop na pasek zakładek + `📋 Kopiuj kod` na telefon!).
- Automatycznie kopiowana przez `scrapers/dashboard.py` obok `index.html` i podpięta 1 klikiem w pasku nawigacji `scanner/flip_dashboard.html` (`🎯 Quick-Flip & Bookmarklet ↗`).

---

## 3. Szybkie użycie (CLI)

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

# 4. Quick-Flip Live Evaluator z linii poleceń:
node scripts/quick_flip_evaluator.js --price 275 --currency PLN --source vinted --sku DD1391-100 --size 43
node scripts/quick_flip_evaluator.js --price 145 --currency GBP --source footpatrol_uk --sku DH6927-111 --size 43 --resale 1050

# 5. Wygenerowanie URI bookmarkletu dla własnego hosta i przebudowa scanner/quick_flip.html:
node scripts/quick_flip_bookmarklet.js --url https://bezsnu1.github.io/perelki/quick_flip.html
node scripts/build_quick_flip_html.js
```

---

## 4. Pliki dodane i zmodyfikowane (Fala 4 + Fala 5)

- `scripts/resell_tax_pl.js` — Ewidencja Resellera PL, limity NDG (2026 kwartalny / 2025 miesięczny), alerty 70/85/95/100%, DAC7, VAT, porównywarka JDG, eksport CSV UTF-8 BOM
- `scripts/import_cost_calc.js` — Kalkulator importu i cła UK/EU/PL z automatycznym wyliczaniem Net Profit & ROI
- `scripts/store_leaderboard.js` — Leaderboard Sklepów, Marek i połączeń Sklep × Marka (Win-Rate & ROI Analytics)
- `scripts/quick_flip_evaluator.js` — Quick-Flip Live Evaluator (karta decyzji KUP / NEGOCJUJ / OMIŃ, sugerowana kontroferta, 6 platform, cło UK/UE, Anti-Fake)
- `scripts/quick_flip_bookmarklet.js` — bezpieczny generator Browser Bookmarkletu (read-only) i ekstraktor stron produktowych
- `scripts/build_quick_flip_html.js` — generator samowystarczalnej aplikacji `scanner/quick_flip.html`
- `scanner/quick_flip.html` — mobilny Quick-Flip Live Evaluator + drag-and-drop Bookmarklet (100% offline, CSP)
- `scanner/flip_dashboard.html` — zakładka `🇵🇱 Finanse PL, Cło UK/EU & Leaderboard` + link `🎯 Quick-Flip & Bookmarklet ↗`
- `scrapers/dashboard.py` — automatyczne wdrażanie `quick_flip.html` obok `index.html`
- `tests/test_resell_finance_polish.test.js` — 7 testów jednostkowych Fali 4 (limity NDG, CSV BOM, cło UK vs UE, leaderboard)
- `tests/test_quick_flip_evaluator.test.js` — 8 testów Fali 5 (decyzje KUP/NEGOCJUJ/OMIŃ, kontroferty, UK DDU vs DDP, Anti-Fake, bookmarklet z 6 sklepów, audyt bezpieczeństwa, test VM sandboxu przeglądarki)
- `tests/test_wave4_finance_bridge.py` — testy Python dla dashboardu, wdrożenia `quick_flip.html`, składni JS i mostka testów Node Fali 4/5
- `AG_FINANCE_TAX_SUMMARY.md` — niniejszy raport

---

## 5. Instrukcja merge'a

Gałąź `ag-resell-finance-polish` jest wypchnięta niezależnie (bez zmian na `main` ani `wip-sync`):

```bash
git fetch origin
git checkout ag-resell-master
git merge --no-ff origin/ag-resell-finance-polish
python3 -B -m unittest discover -s tests
node --test tests/test_resell_finance_polish.test.js tests/test_quick_flip_evaluator.test.js
```

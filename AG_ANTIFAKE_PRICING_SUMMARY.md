# FALA 2 — Anti-Fake & Real Market Fees Engine (`ag-antifake-and-pricing`)

> **Gałąź:** `ag-antifake-and-pricing` (utworzona bezpośrednio na bazie `ag-resell-engine`)  
> **Status testów:** ✅ **15/15** testów Node.js (`node --test`) + **307/307** testów Python (`unittest`, w tym mostek Wave 2) — **100% na zielono**  
> **Bezpieczeństwo:** Zero kluczy API, tokenów i sekretów; zero zewnętrznych zależności npm/pip; `config/rules.yaml` i `.github/workflows/` pozostały nietknięte.

---

## 1. Co zostało zbudowane

### A. Wieloczynnikowy silnik wykrywania fake'ów / replik / oszustw — `scripts/antifake_detector.js`

Moduł UMD (działa w Node.js jako CommonJS, z linii poleceń CLI oraz w przeglądarce jako `globalThis.PerelkiAntiFake`), zaprojektowany specjalnie pod realia **Vinted PL, OLX Polska i Allegro Lokalnie**.

Każda oferta otrzymuje wynik ryzyka **`0–100`** (`risk_score`), werdykt (`SAFE` / `CAUTION` / `HIGH_RISK` / `LIKELY_FAKE`), flagę blokady (`is_blocked`), szczegółowy rozkład punktów po 5 filarach oraz polską checklistę weryfikacyjną (`recommended_checks`):

| Filar | Max pkt | Co dokładnie wykrywa |
|---|---:|---|
| **1. Słowa kluczowe replik i wymówek** (`keywords`) | 75 (+floor 78 przy flagach krytycznych) | Jawne określenia replik (`1:1`, `UA` / `Unauthorized Authentic` z filtrem anty-false-positive na `Under Armour` i Ukrainę, `PK batch`, `LJR`, `GX`, `VT`, `M batch`, `FK`, `LW`, `H12`, `replika`, `zamiennik`, `podróbka`, `PandaBuy`, `DHGate`, `CNFans`, `Yupoo`, `Weidian`), wymówki (`bez pudełka i paragonu`, `prezent bez dowodu zakupu`, `nie gwarantuję oryginalności`, `z Turcji / z bazaru`). |
| **2. Anomalie cenowe** (`price_anomaly`) | 42 | Porównuje cenę ogłoszenia z medianą rynkową (podaną jawnie lub pobraną automatycznie z `data/resell_benchmarks.json` z korektą pod rozmiar `HOT/MID/BRICK` i stan `DS/NO_BOX/USED`). Na P2P dla modeli hyped: `<25%` mediany = +42 pkt (`critical`), `<35%` = +32–36 pkt (`high`), `<48%` = +18 pkt (`medium`). **Autoryzowane sklepy i outlety** (Sizeer, Zalando, Nike, Sportspar, PRM itd.) nie dostają fałszywych kar za wyprzedaż. |
| **3. Spójność kodu SKU** (`sku_consistency`) | 45 (+floor 55 przy błędach krytycznych) | Automatyczna ekstrakcja SKU z tytułu/opisu dla 6 marek; walidacja formatu SKU per marka; wykrywanie **młodzieżowego SKU GS na dorosłym rozmiarze EU ≥ 41** (klasyczny błąd fabryk replik, np. `CW1590-100` w EU 43); krzyżowe sprawdzenie **SKU vs model** (np. `DD1391-100` w ogłoszeniu Jordan 4 lub SB Dunk) oraz **SKU vs kolorystyka** (np. `Triple Black` z SKU `Triple White`, `Black Cat` z SKU `Military Black`, `Grey Fog` z SKU `Panda`). |
| **4. Opis i sygnały sprzedawcy** (`description_seller`) | 35 (+floor 60 przy scamie) | Płatność / kontakt poza platformą (`BLIK poza Vinted`, `tylko przelew`, `bez przesyłki OLX`, `WhatsApp`, `Telegram`), dropshipping z Chin (`czas realizacji 14–21 dni`, `wysyłka z magazynu zagranicznego`, `wszystkie rozmiary 36–46` na prywatnym koncie), świeże konto (`0 opinii`, `<14 dni`), niska ocena (`<4.0/5`), ubogi opis bez SKU. |
| **5. Braki zdjęć detali** (`photo_verification`) | 30 | Wyłącznie zdjęcia katalogowe (`stock_photos_only` lub `"real foto na priv"`), ≤2 zdjęcia, brak zdjęcia wewnętrznej metki rozmiarowej (`has_size_tag: false`), brak zdjęcia naklejki pudełka (`has_box_label: false`), brak szwów pod wkładką dla modeli `extreme` (`has_insole_stitching: false`), brak dowodu zakupu (`has_receipt: false`). |
| **Korekta zaufania** (`trust_credit`) | do -25 | Stosowana **wyłącznie gdy brak flag krytycznych** — premiuje zgodny SKU z bazy Top 50, zdjęcia metki + naklejki pudełka, paragon/fakturę oraz sprawdzonego sprzedawcę (≥20 opinii, ≥4.7★), dzięki czemu prawdziwe perełki na Vinted/OLX utrzymują wynik `SAFE` (0–10 pkt). |

**Progi werdyktów:**
- `0–24` → **`SAFE`** (`is_blocked: false`)
- `25–49` → **`CAUTION`** (`is_blocked: false`) — wymaga poproszenia o wskazane w `recommended_checks` zdjęcia
- `50–74` → **`HIGH_RISK`** (`is_blocked: true`) — domyślnie blokowane / wymagany zewnętrzny LC
- `75–100` → **`LIKELY_FAKE`** (`is_blocked: true`) — natychmiastowe odrzucenie

---

### B. Kalkulator prowizji, opłat i podatków dla 6 platform PL/EU — `scripts/platform_fees.js`

Moduł UMD (`module.exports` + `globalThis.PerelkiPlatformFees` + tryb CLI), dokładnie modelujący realne koszty sprzedaży netto i automatycznie wskazujący platformę z **najwyższym realnym zyskiem netto** (`compareAllPlatforms`):

| Platforma | Prowizja | Opłaty dodatkowe & wysyłka sprzedającego | FX & bufor negocjacji | Akceptowane stany / kategorie |
|---|---|---|---|---|
| **Vinted PL** (`vinted`) | `0%` | `0 zł` (ochronę i wysyłkę płaci kupujący) | 0% FX, 6% negocjacje | DS, NO_BOX, USED, B-Grade; obuwie + odzież |
| **OLX Polska** (`olx`) | `0%` | opcjonalne wyróżnienie (`listingPromoPln`) | 0% FX, 8% negocjacje | DS, NO_BOX, USED, B-Grade; obuwie + odzież |
| **Allegro Lokalnie** (`allegro_lokalnie`) | `7,9%` (**limit max 50 zł**) | `3,99 zł` (uśredniona dopłata Smart) | 0% FX, 3% negocjacje | DS, NO_BOX, USED, B-Grade; obuwie + odzież |
| **StockX EU** (`stockx`) | **L1–L5: `9,0%` → `7,0%`** (min. `22 zł`) | `3,0%` processing + `35 zł` (L1–L3) / `22 zł` (L4–L5) UPS EU | 1,5% FX, 0% negocjacje | **Wyłącznie DS z boxem**; obuwie + odzież |
| **GOAT / Alias EU** (`goat`) | **`9,5%`–`25%`** wg ratingu sprzedawcy | `24 zł` opłata stała + `2,9%` cash-out + `35 zł` UPS EU | 1,5% FX, 0% negocjacje | DS, **NO_BOX, USED, B-Grade**; obuwie |
| **Klekt / Restocks EU** (`klekt_restocks`) | `10,0%` | `2,5%` opłata wypłaty + `42 zł` wysyłka EU | 1,5% FX, 0% negocjacje | **Wyłącznie DS z boxem**; obuwie |

**Dodatkowo wliczone w realny zysk netto:**
- **6 polskich trybów podatkowych (`taxMode`):** `none`, `private_6m` (0% PIT >6 mies.), `ryczalt_3` (3% od przychodu — domyślny dla benchmarków), `ndg_pit12` (12% PIT od dochodu), `jdg_skala` (21% od dochodu), `jdg_liniowy` (23,9% od dochodu).
- Koszt pakowania (`8 zł` obuwie PL / `5 zł` double-box EU / `4,50 zł` odzież), opcjonalny koszt wysyłki zakupu + spread FX zakupu w walucie obcej, oraz bufor ryzyka zwrotu per pochodzenie (`none`, `pl`, `de_cz`, `eu`, `local`).
- Obsługa **indywidualnych cen per platforma (`platformPrices`)** — np. gdy na Vinted PL Jordan 4 Military Black schodzi za 1120 zł, a na StockX EU za 1520 zł, kalkulator automatycznie wybiera **StockX EU** (zysk wyższy o ponad +150 zł netto mimo wyższych prowizji), a dla pary `NO_BOX` automatycznie wyklucza StockX/Klekt i sprawdza **GOAT / Alias EU**.
- Deterministyczny solver **`solveBuyThresholds`** (wyszukiwanie binarne na dokładnej funkcji opłat i podatków) wyznaczający **Break-Even Buy Price** (0 zł netto) oraz **Target Buy Price** (docelowy zysk PLN + min. ROI %).

---

### C. Baza referencyjna Top 50 Break-Even & Target Buy Price — `data/resell_benchmarks.json`

Wzorcowy zestaw **50 najgorętszych modeli resellu** podzielony na 6 marek:
- **Nike (14):** Dunk Low Panda (`DD1391-100`), Dunk Low Grey Fog, Dunk Low Rose Whisper (W), SB Dunk Low Black/White Gum, AF1 '07 Triple White / Triple Black / Flax Wheat, Air Max 90 Triple White, Air Max 95 Triple Black, Air Max Plus TN Triple Black, P-6000 Metallic Silver, Zoom Vomero 5 Photon Dust, Tech Fleece Hoodie Black.
- **Jordan (10):** AJ1 High OG Chicago Lost & Found / UNC Toe / Black Toe Reimagined, AJ1 Low OG Black Toe / Mocha, AJ1 Mid Panda (W), AJ3 White Cement Reimagined, AJ4 Military Black / Bred Reimagined / White Thunder.
- **adidas (10):** Samba OG Cloud White / Core Black, Gazelle Indoor Collegiate Green / Bliss Pink (W), Handball Spezial Earth Strata (W) / Light Blue, Campus 00s Core Black / Grey Three, SL 72 RS Blue, Yeezy Slide Onyx.
- **New Balance (8):** 9060 Sea Salt / Rain Cloud / Triple Black, 2002R Protection Pack Rain Cloud, 2002R Grey, 1906R Metallic Silver, 530 White Silver Navy, 550 White Green.
- **Asics (4):** Gel-Kayano 14 Cream/Black Plum, Gel-NYC Cream/Oyster Grey, Gel-1130 White/Cloud Grey, GT-2160 White/Pure Silver.
- **Salomon (4):** XT-6 Black/Phantom, XT-6 Vanilla Ice, ACS Pro Metal/Frost Gray, XT-4 OG White/Lunar Rock.

Każdy z 50 modeli ma wyliczone matematycznie (przez `platform_fees.solveBuyThresholds`, `ryczalt_3`, `DS`, zwrot `pl`) progi zakupu osobno dla rozmiarów **HOT**, **MID** i **BRICK**:
- **HOT** (szybka rotacja, cel: min. `+70 zł` netto i `≥25%` ROI)
- **MID** (umiarkowana rotacja, cel: min. `+80 zł` netto i `≥30%` ROI)
- **BRICK** (skrajne rozmiary, cel: min. `+95 zł` netto i `≥40%` ROI)

Przykładowe progi zakupu z bazy:

| Model (SKU) | Platforma bazowa | HOT: Resale / Break-Even / Target Buy | MID: Resale / Break-Even / Target Buy | BRICK: Resale / Break-Even / Target Buy |
|---|---|---:|---:|---:|
| Nike Dunk Low Panda (`DD1391-100`) | Vinted PL | 420 / **365** / **294 zł** | 385 / **334** / **256 zł** | 310 / **267** / **175 zł** |
| Jordan 4 Military Black (`DH6927-111`) | StockX EU | 1480 / **1183** / **947 zł** | 1360 / **1083** / **833 zł** | 1080 / **849** / **606 zł** |
| adidas Samba OG White (`B75806`) | Vinted PL | 420 / **365** / **294 zł** | 385 / **334** / **256 zł** | 310 / **267** / **175 zł** |
| New Balance 9060 Sea Salt (`U9060MAC`) | Vinted PL | 740 / **651** / **523 zł** | 680 / **597** / **462 zł** | 540 / **472** / **340 zł** |
| Asics Gel-Kayano 14 (`1201A019-108`) | StockX EU | 880 / **681** / **546 zł** | 810 / **623** / **481 zł** | 650 / **492** / **354 zł** |
| Salomon XT-6 Black (`L41086600`) | Vinted PL | 720 / **633** / **508 zł** | 660 / **579** / **448 zł** | 530 / **463** / **333 zł** |

---

## 2. Szybkie użycie (CLI i import w JS)

### CLI: analiza ogłoszenia pod kątem fake'ów
```bash
node scripts/antifake_detector.js \
  --title "Jordan 4 Military Black 1:1 bez pudełka i paragonu" \
  --desc "Prezent bez dowodu zakupu, LJR batch" \
  --price 320 --size 43 --platform vinted
```

### CLI: porównanie zysku netto na 6 platformach
```bash
node scripts/platform_fees.js \
  --buy 240 --sale 520 --category footwear --tax ryczalt_3 --stockx-level 1
```

### Użycie programistyczne (Node.js)
```js
const antifake = require('./scripts/antifake_detector.js');
const fees = require('./scripts/platform_fees.js');
const benchmarks = fees.loadBenchmarks();

const check = antifake.analyzeListing({
  title: 'Nike Dunk Low Retro Grey Fog DD1391-103 EU 43 nowe',
  description: 'Kupione na Nike.com, faktura i oryginalne pudełko.',
  price_pln: 290,
  size: '43',
  platform: 'vinted',
  photos: { count: 8, has_size_tag: true, has_box_label: true, has_receipt: true },
  seller: { reviews_count: 34, rating: 4.9 },
});

if (!check.is_blocked) {
  const match = fees.findBenchmark(benchmarks, { sku: check.extracted_sku, title: 'Nike Dunk Low Grey Fog' });
  const verdict = fees.evaluateAgainstBenchmark(match.entry, 290, check.size_tier);
  console.log(verdict.action, verdict.recommendation_pl);
}
```

---

## 3. Uruchomione testy i wyniki

```bash
# Testy modułów JS Fali 2 (Node.js built-in test runner, zero zależności npm):
node --test tests/test_antifake_and_pricing.test.js
# → 15/15 PASS (0 fail)

# Pełna bateria testów repozytorium (Fala 1 + mostek Fali 2):
python3 -B -m unittest discover -s tests
# → Ran 307 tests — OK
```

Pokrycie testowe w `tests/test_antifake_and_pricing.test.js` i `tests/test_wave2_js_bridge.py`:
- Repliki i slang (`1:1`, `UA`, `PK batch`, `LJR`, `replika`, `zamiennik`, `PandaBuy`), brak fałszywych alarmów dla `Under Armour`,
- Polskie wymówki (`bez pudełka i paragonu`, `prezent bez dowodu zakupu`, `nie gwarantuję oryginalności`),
- Anomalie cenowe `<35%` i `<25%` mediany vs legalna wyprzedaż w sklepie autoryzowanym vs uczciwe `USED`,
- Niespójności SKU: zły format, SKU innego modelu (`DD1391-100` w Jordan 4 / SB Dunk), SKU innej kolorystyki (`Grey Fog` / `Triple Black` / `Black Cat`), GS SKU (`CW1590-100`) na dorosłym EU 43 vs legalne EU 38.5,
- Scam poza platformą (`BLIK poza Vinted`, `WhatsApp`), dropshipping 14–21 dni + `"wszystkie rozmiary 36-46"`, braki zdjęć (`stock_photos_only`, brak metki, brak box label, brak szwów pod wkładką),
- Prawdziwe perełki na Vinted, OLX i Allegro Lokalnie (`SAFE`, zero fałszywych blokad) oraz strefa pośrednia `CAUTION`,
- Dokładna arytmetyka 6 platform (cap 50 zł Allegro, min 22 zł i poziomy L1–L5 StockX, progi ratingu GOAT, Klekt/Restocks), wszystkie 6 trybów podatkowych PL, wykluczenia `NO_BOX`/`USED`/odzieży, arbitraż EU vs PL,
- Pełna weryfikacja 50 modeli Top 50 (unikalność ID/SKU, poprawność formatu SKU, monotoniczność `HOT > MID > BRICK`, matematyczna odtwarzalność wszystkich 150 progów przez `solveBuyThresholds`),
- Test integracyjny E2E (blokada pozornej „super-okazji” fejka vs rekomendacja prawdziwej perełki z najlepszą platformą).

---

## 4. Pliki dodane w Fali 2

- `scripts/antifake_detector.js` — wieloczynnikowy detektor fake'ów / replik / scamów (0–100)
- `scripts/platform_fees.js` — kalkulator kosztów netto i podatków dla 6 platform resellu PL/EU + solver progów zakupu
- `data/resell_benchmarks.json` — baza wzorcowa Break-Even i Target Buy Price dla Top 50 modeli resellu (`HOT` / `MID` / `BRICK`)
- `tests/test_antifake_and_pricing.test.js` — rozbudowana bateria 15 testów jednostkowych i E2E (Node.js)
- `tests/test_wave2_js_bridge.py` — test Python `unittest` weryfikujący schemat Top 50 oraz uruchamiający testy JS
- `AG_ANTIFAKE_PRICING_SUMMARY.md` — niniejszy raport wdrożeniowy

---

## 5. Instrukcja merge'a (kiedy właściciel będzie gotowy)

Gałąź `ag-antifake-and-pricing` jest wypchnięta niezależnie (bez zmian na `main` i `wip-sync`):

```bash
git fetch origin
git checkout ag-resell-engine
git merge --no-ff origin/ag-antifake-and-pricing
# lub bezpośrednio po zmergowaniu Fali 1:
git checkout wip-sync
git merge --no-ff origin/ag-antifake-and-pricing
```

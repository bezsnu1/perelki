# Audyt systemu Perełki — analiza pod profesjonalny RESELL

**Data audytu:** 2026-12-25  
**Gałąź bazowa:** `origin/wip-sync` (`ff98d36`) → gałąź robocza `ag-resell-engine`  
**Cel biznesowy:** Przekształcenie skanera outletów i ogłoszeń z „wyszukiwarki przecen” w **silnik selekcji najbardziej zyskownych, bezpiecznych i najszybciej rotujących okazji resell (Nike, Jordan, adidas)** — z realnym zyskiem netto po pełnych kosztach, krzywą płynności rozmiarów, ochroną przed pułapkami oraz pamięcią historycznych cen SKU.

---

## 1. Stan obecny — mapa architektury i dane z produkcji

Repozytorium ma **dwie współistniejące generacje architektury**:
1. **Starszy pipeline v3–v6** (`scanner/pipeline.py`, `scanner/core/{filters,valuation,learning,vinted,discovery}.py`, `scanner/sitegen.py`, `scanner/notifiers/telegram.py`) — używany już tylko przy `--batches > 1` lub `--offline` oraz utrzymywany ze względu na testy i wspólne utilsy (`matching.py`, `fetch_rates`, konektory).
2. **Produkcyjny silnik v7–v18** (`scanner/engine7.py`, `radar7.py`, `value7.py`, `valuation7.py`, `match7.py`, `history7.py`, `sources7.py`, `page7.py`, `board7.html` + skrypty `scripts/{run_v7,build_site,lens_live_helper,lens_store_checker,price_bridge,price_recheck,push_prices,pc_scan}.py`) — to ten stack napędza GitHub Actions (`scan.yml`, `deploy-site.yml`) oraz stronę GitHub Pages.

### Migawka realnego ruchu na danych z repozytorium (`data/feeds7/*.json` + `data/lens_live.json`)
Po złożeniu aktualnych 4 feedów (`cloud-full`, `laptop-full`, `server-fast`, `server-full`):
- **1 070** aktywnych ofert po deduplikacji i filtracji.
- **Rozkład weryfikacji (`tier`):**
  - `guess`: **776** (72,5% — brak sprawdzonej ceny rynkowej!),
  - `trap`: **193** (18,0% — złapane jako nieopłacalne),
  - `thin`: **86** (8,0% — niepewne),
  - `verified`: **15** (1,4% — jedyne „pewniaki”).
- **Rozkład dowodu (`proof`):** `code` = 91 ofert (8,5%), `lens` = 203 oferty (19,0%), brak = 776 (72,5%).
- **Brak SKU:** **642 z 1 070 ofert (60,0%)** nie ma rozpoznanego kodu producenta.
- **Kategorie:** 1 017 ubrań, 53 pary butów (5,0%); źródła: 996 sklepy, 46 ogłoszenia lokalne (OLX/Allegro Lokalnie), 28 fora RSS (Pepper/MyDealz/Dealabs).
- **Skrajne rozmiary (BRICK):** aż **159 ofert (14,9%)** ma wyłącznie skrajne rozmiary (`XXS`, `XS`, `XXL`, `3XL`, `36`, `48`, `49` itp.), w tym część ofert oznaczonych jako `tier = verified`!

---

## 2. ZALETY obecnego systemu (co działa bardzo dobrze i należy zachować)

1. **Minimalistyczny, niezawodny stack (`stdlib` + `PyYAML`)** — brak ciężkich zależności, błyskawiczny start w GitHub Actions i na serwerze, 285 szybkich testów jednostkowych.
2. **Rygorystyczna zasada „dowód z kodu producenta > Google Lens > przypuszczenie” (`valuation7.py`, `match7.py`)** — system świadomie nie myli rabatu katalogowego (często zawyżonego „statt/UVP”) z realnym zyskiem i odróżnia ten sam kod (`exact`) od podobnego modelu (`similar`).
3. **Weryfikacja realnych stanów rozmiarów na podstronach (`html.page_stock`, `outlets.verify`, `engine7.fair_sizes`)** — eliminuje widmowe rozmiary wyprzedane w Sizeer, 50style, JD Sports, Eastend, R-GOL, Outlet46 i PickSport.
4. **Dobre fundamenty czyszczenia danych** — detekcja kompletów vs pojedynczych sztuk (`match7.is_set`, `dearer_set`), blokada promocji warunkowych na forach (`Corporate Benefits`, `student`, `gift card`), rozróżnienie polskich sklepów od zagranicznych (`sells_in_poland`, `SAME_SELLER`), ochrona przed 429 (`http.py`, `Pacer`, rotacja Shopify).
5. **Bezpieczne publikowanie z wielu maszyn (`push_prices.py`, `feeds7/*.json`)** — osobne migawki węzłów i bezkonfliktowe scalanie cen bez dotykania roboczych plików.
6. **Przejrzysty, lekki front-end bez frameworków (`board7.html`)** — CSP, brak XSS (`esc()`, `safe()`), kalkulator paczki 4 szt., lokalny dziennik „Kupione i sprzedane”, szybkie linki do Vinted / Lens / Allegro / Ceneo.

---

## 3. WADY, błędy w ocenie okazji i pułapki resellu (z dowodami z kodu i danych)

### 3.1. Zbyt uproszczona kalkulacja zysku i brak pełnych kosztów platform resell
- **Gdzie:** `scanner/valuation7.py` (linie 213–215), `scanner/value7.py` (linie 458–467), `scanner/board7.html` (linie 180–192).
- **Problem:** System liczy zysk wzorem `resale * (1 - 0.10) - basket_cost`, wrzucając wszystkie koszty do jednego, płaskiego bufora 10%:
  - Nie uwzględnia różnic prowizji między platformami sprzedaży (**Vinted PL** 0% prowizji sprzedającego, ale realny rabat negocjacyjny ~6–8% + pakowanie; **Allegro Lokalnie** ~7,9% do 50 zł; **Allegro** ~10–11% + dopłata Smart; **StockX** ~9,5% + 3% processing + ~35 zł wysyłka/wypłata dla limitowanych sneakersów).
  - Nie odejmuje kosztu **pakowania i nadania** (karton/foliopak, taśma, etykieta — realnie 4–6 zł przy odzieży, 7–10 zł przy butach w podwójnym kartonie).
  - Nie uwzględnia **bufora ryzyka zwrotu** zależnego od pochodzenia sklepu (PL ~2%, DE/CZ ~5%, daleka UE ~8%, ogłoszenia prywatne OLX bez prawa zwrotu ~10%).
  - Nie uwzględnia **kosztu przewalutowania (~1,5%)** przy zakupach w EUR/GBP/USD z zagranicznych outletów.
  - **ROI %** w `value7.liquidity_profile()` liczone jest od zgadywanego `est_mid`, a nie od realnego zysku netto po weryfikacji (`lens_profit`), oraz w ogóle nie trafia do `deals.json` / `valuation7.py`!

### 3.2. Brak prawdziwej krzywej płynności rozmiarów (HOT / MID / BRICK) — „martwe rozmiary” udają perełki
- **Gdzie:** `scanner/value7.py` (linie 270–284, 310–386), `scanner/valuation7.py` (linia 249), `scanner/board7.html` (linia 164–176).
- **Dowody z aktualnego feedu `verified`:**
  - `adidas Mężczyźni koszulka treningowa FAF Algeria Tiro 2 | sizes=['XS'] | prof=+103.1 zł` — **tylko rozmiar XS** (klasyczny BRICK w męskiej odzieży!), a wisi jako `verified` na samej górze!
  - `adidas Damskie koszulka do biegania adi365 | sizes=['XS'] | prof=+39.4 zł` — wyłącznie `XS`.
  - `adidas Mężczyźni ocieplana kamizelka rugby FFR Francja | sizes=['3XL','S','XS','XXL','XXLT','XXS']` — niemal same rozmiary BRICK + niszowy rugby kit.
  - `Nike Air Max 90 Sneaker Gr.37,5-40 + 48-49 | sizes=['48','49']` — ekstremalne rozmiary `48, 49` (wiszą miesiącami).
- **Błędy techniczne w ocenie rozmiarów:**
  - `CORE_LIQUID_SHOES = {'40'..'45'}` ignoruje płeć! Dla **damskich butów** najgorętsze, najszybciej rotujące rozmiary w Polsce to **EU 37.5–40** (`37.5, 38, 38.5, 39, 39.5, 40`), które obecnie są zdegradowane do `SMALL_BORDER_SHOES` albo wręcz skrajnych! Z kolei dla **męskich butów** HOT to **EU 42–45**, podczas gdy `40` to już rozmiar graniczny/MID.
  - Rozmiary **UK/US** z zagranicznych sklepów (np. MandM podaje `sizes=['10.5']` dla butów adidas Predator Sala!) nie są konwertowane na EU w `value7.py`, więc `sz & CORE_LIQUID_SHOES` daje 0 trafień i błędnie ocenia płynność!
  - Ułamkowe rozmiary adidas (`42 2/3`, `43 1/3`, `38 2/3`) nie trafiają w zbiór `{'42', '42.5', '43'}`!

### 3.3. Luki w Anti-Trap Filter (pułapki GS, fake, stan/defekty, złe dopasowania Google Lens)
1. **Rozmiarówki młodzieżowe / dziecięce (`GS`, `TD`, `PS`, `Youth`, `Jr`)**:
   - Choć `rules.yaml` filtruje część słów w `eligible()`, to:
     * Sklepy potrafią podać dorosły tytuł (np. `Nike Dunk Low Retro`), a rozmiarówkę młodzieżową `35.5, 36, 36.5, 37.5` albo w formacie `3.5Y–6.5Y` lub w kodzie SKU/nazwie wariantu (`(GS)`, `[GS]`, `CW1590-100` — znane prefiksy GS/BG/PS/TD, lub `Little Kids`, `Big Kids`, `Grade School` w URL/opisie).
     * W `engine7.revalue()` (przeliczanie ofert ze starszych feedów) wywoływane jest tylko `radar7.unwanted(label)` — **NIE ma tam w ogóle sprawdzania `GS`, `PS`, `TD`, `BG`, `BP`, `BT` ani rozmiarów `Y/C`!** (Te słowa są w `rules.yaml`, a nie w `radar7.BAD`!).
     * W `match7.KIDS_RE` również brakuje `gs`, `ps`, `td`, `bg`, `bp`, `bt`, `grade school`, `preschool`, `big kids`, `little kids` — więc porównywany sklep z Google Lens w rozmiarze GS może zaniżyć/zafałszować cenę dorosłego buta!
2. **Ryzyko fake'ów / podejrzanie niskie ceny poniżej progu wiarygodności**:
   - W realnych danych OLX (`source_type='local'`) przeszły oferty: `Bluza Nike nowa XL` za **25 zł**, `Bluza Adidas,Nowa!` za **25 zł**, `Nowe spodnie Nike` za **25 zł** — bez SKU, od prywatnego sprzedawcy, z ceną stanowiącą 10–15% wartości rynkowej!
   - Brakuje formalnego detektora **fake / credibility risk**:
     * ogłoszenia prywatne (OLX / Allegro Lokalnie / Vinted) z ceną < 25–30% wartości rynkowej dla hyped modeli (Jordan 1/4, Dunk, Tech Fleece, Yeezy, Samba) bez SKU i dowodu zakupu,
     * podejrzane frazy w tytule/opisie (`1:1`, `ua`, `batch`, `ljr`, `pk`, `g5`, `replika`, `podróbka`, `bez paragonu`, `prezent nietrafiony`, `outlet bez metek`, `brak kodu`, `custom`),
     * nieznane/niezweryfikowane domeny ze zbyt niską ceną (< 22% realnej ceny rynkowej bez historii ceny w sklepie).
3. **Używane / defekty / brak pudełka / B-grade vs DS (nowe z metką)**:
   - `radar7.BAD` łapie tylko `b ware`, a `match7.USED_RE` tylko `uzywan|pre owned|second hand|vintage|refurbished`.
   - Całkowicie brakuje wykrywania i punktacji stanu produktu (**DS / NWT vs brak metki vs brak pudełka / replacement box / bez wieczka vs B-grade / II gatunek / defekt / zwrot / powystawowe / używane**):
     * w outletach i na OLX pełno jest: `no box`, `bez pudełka`, `without box`, `replacement box`, `no lid`, `bez wieczka`, `b-grade`, `b grade`, `ii gatunek`, `2. gatunek`, `defekt`, `wada`, `skaza`, `powystawowe`, `zwrot`, `z wadą`, `bez metki`, `nowe bez metki`, `raz założone`, `jak nowe`, `przymierzane`.
     * Brak pudełka przy sneakersach obniża cenę resell o 10–20% i wyklucza sprzedaż na StockX/Klekt; B-grade / defekt drastycznie obniża płynność i zwiększa ryzyko sporu na Vinted.
4. **Błędne dopasowania Google Lens (Cross-Model / Cross-Silhouette / Colorway Trap)**:
   - Obecnie `valuation7.other_code()` działa **wyłącznie gdy oferta ma SKU i Lens zwrócił inny SKU z >= 2 głosami**. Dla **60% ofert bez SKU** ta ochrona jest martwa!
   - Co więcej, brakuje **semantycznego wykrywania mylonych sylwetek (Lookalike / Silhouette Confusions)** — klasycznych pułapek Google Lens w resellu:
     * **Nike Court Vision / Ebernon / Court Borough / Full Force** mylone z **Air Force 1 '07** (różnica ceny 180 zł vs 450 zł!),
     * **Air Jordan 1 Mid** mylony z **Air Jordan 1 Retro High OG** (Midy często wiszą poniżej retailu, High OG mają zupełnie inną półkę cenową!),
     * **Air Jordan 1 Low (standard/SE)** mylony z **Air Jordan 1 Low OG / Travis Scott**,
     * **Nike Dunk Low** (GR / Next Nature) mylony z **Nike SB Dunk Low** lub limitowaną kolaboracją,
     * **Nike Revolution / Downshifter / Quest / Run Defy** mylone z **Nike Pegasus / Vomero / Vaporfly**,
     * **adidas Grand Court / VL Court / Hoops / Advantage / Breaknet** mylone z **adidas Samba / Gazelle / Handball Spezial / Campus 00s / Stan Smith**,
     * **Nike Club Fleece / Park / Academy** mylone z **Nike Tech Fleece / Solo Swoosh / ACG**,
     * **inna kolorystyka tego samego modelu** (np. Nike `DD1391-100` Panda vs `DD1391-600`, lub oferta „neon/żółty/różowy”, a Lens wycenia „black/czarny/panda” — różne kolorystyki potrafią różnić się o 150–300 zł w resellu!).
5. **Błędy klasyfikacji kategorii i produktów niszowych z live danych**:
   - `Sac à dos Nike Heritage Air Max - 25 L` (francuski plecak!) został zaklasyfikowany jako **buty (`shoe=True`)**, bo `sac a dos` brakowało na czarnej liście, a `air max` wpadło w `_FOOTWEAR_MODEL_RE`.
   - `ADIDAS KOSZULKA SĘDZIOWSKA 24` przeszła jako `verified`, bo `rules.yaml` miał `sedzia`, ale nie `sedziowsk`!
   - `kamizelka rugby FFR Francja` oraz `koszulka treningowa FAF Algeria` przeszły jako `verified` (brak blokady / ostrzeżenia o niskiej płynności niszowych drużyn i sportów).

### 3.4. Wąskie gardła w danych, cache cenowym i alertach
1. **Brak trwałej bazy wiedzy / cache historycznych cen per SKU**:
   - `data/lens_live.json` indeksowany jest po `item_id` (hash URL konkretnego sklepu!) i kasuje dane po **3 dniach** (`MAX_AGE = 259200`).
   - Gdy produkt z kodem np. `DD1391-100` lub `KD7707` zniknie z jednego sklepu albo miną 3 dni, **cała zdobyta wiedza o realnej cenie rynkowej tego SKU przepada**. Skaner nie buduje pamięci rynku, nie zna historycznego zakresu min/mediana/max per SKU, nie widzi trendu ceny i marnuje budżet zapytań Google/Lens na powtórne sprawdzanie tych samych modeli.
   - `engine7.share_by_code` udostępnia rekordy wyłącznie w bieżącym 6-godzinnym oknie i tylko dla `source == 'code'`.
2. **Brak podłączonego, czystego systemu szybkich alertów w v7–v18**:
   - Produkcyjny `engine7.run()` w `scanner/__main__.py` (linie 41–46) **w ogóle nie wysyła alertów** (stary `telegram.py` jest martwy dla v7!).
   - Jedyny namiastkowy alert w `scripts/pc_scan.py` (`worth_telling()`) sprawdza wyłącznie `lens_profit >= 35/50` dla ubrań, całkowicie ignorując ROI %, płynność rozmiaru (może wysłać alert na samo `XS`!), ryzyko pułapek, buty oraz deduplikację po SKU/cenie.
3. **Zbyt sztywna polityka dla sneakersów (butów) w `radar7.py` i `board7.html`**:
   - Sklepy wymagają absurdalnie wysokiego rabatu katalogowego `shoe_min_discount: 75%` w `config/v7.json`, przez co dobre okazje sneakersowe (-50% / -60% na Jordan/Dunk/AF1/Samba z realnym zyskiem +120 zł) są odrzucane zanim trafią do weryfikacji, a w ogłoszeniach lokalnych buty są całkowicie wycięte (`elif is_local: return None`).
4. **Brak jednego, spójnego rankingu Composite Resell Score (0–100) i etykiety decyzyjnej**:
   - Obecnie ranking w `board7.html` i `radar7.py` jest rozbity między `tier`, `buy_grade`, `score` (nieznormalizowana suma punktów), `liquidity` i `lens_profit`.
   - Brakuje jednej czytelnej liczby **Resell Score 0–100** oraz natychmiastowej etykiety decyzyjnej na karcie oferty:
     `Kup za X → Szac. resell Y → Zysk netto +Z zł | Rozmiar HOT/MID/BRICK | Pewność`.
5. **Luki w UI (`board7.html`) i eksportach (`deals.json`, `data.json`)**:
   - Brak szybkich filtrów kluczowych dla resellera: **„Tylko HOT rozmiary”**, **„Ukryj ryzykowne / GS / używane”**, wybór docelowej platformy sprzedaży (**Vinted / Allegro / StockX**) z przeliczeniem realnego zysku netto i ROI %, czytelne badge'e pułapek i `size_tier` (`HOT` / `MID` / `BRICK`), oraz sortowanie po **Composite Resell Score**.

---

## 4. Plan na poziom mistrzowski (Resell Engine Architecture)

### Faza 1 — Wdrażana teraz na branchu `ag-resell-engine`

| Moduł | Odpowiedzialność |
|---|---|
| `scanner/resell_engine.py` | **Resell Profit & Liquidity Engine**: (1) Kalkulator realnego zysku netto (PLN), ROI % i marży z rozbiciem kosztów per platforma (`vinted`, `allegro_lokalnie`, `allegro`, `stockx`), dostawą, pakowaniem, FX i buforem ryzyka zwrotu zależnym od kraju/źródła; (2) **Size Curve Scoring** (`HOT` / `MID` / `BRICK` + score 0–100) z normalizacją EU/UK/US/adidas-fractions oraz rozróżnieniem męskie EU 42–45 vs damskie EU 37.5–40 i odzieży M–XL / S–L; (3) **Anti-Trap Filter** (GS/TD/PS/Youth/Jr, fake/price-credibility, stan DS vs no-box/B-grade/defekt/used, błędne dopasowania Lens: lookalike silhouette + colorway mismatch + cross-model code clash); (4) **Composite Resell Score (0–100)** + czytelna etykieta `Kup za X → Szac. resell Y → Zysk netto +Z zł \| Rozmiar HOT/MID/BRICK \| Pewność`. |
| `scanner/sku_cache.py` | **Baza wiedzy / Historyczny Cache Cen SKU** (`data/sku_price_cache.json`): lekki, deterministyczny, atomowo zapisywany cache indeksowany po `(brand, style_code)` z obsługą pełnego SKU (styl+kolor) i fallbacku na rdzeń stylu. Pamięta obserwacje ze sprawdzonych sklepów (`exact`), Lens, peerów i Vinted; liczy ważoną cenę rynkową (p25, mediana, min, max), liczbę obserwacji, świeżość i pewność, z automatycznym przycinaniem przestarzałych próbek (TTL 45 dni). |
| `scanner/resell_alerts.py` | **Moduł szybkich alertów dla topowych perełek**: czysta selekcja top ofert po progach `min_net_profit`, `min_roi_pct`, `min_confidence`, `min_resell_score`, wymogu braku pułapek krytycznych i opcjonalnie wyłącznie `HOT`/`MID` rozmiarów; deduplikacja czasowa i po spadku ceny; gotowy format tekstowy (Telegram/Discord/CLI) z pełnym podsumowaniem ekonomicznym i linkami. |
| Integracja w `scanner/engine7.py`, `valuation7.py`, `match7.py`, `page7.py` | Wzbogacenie każdej oferty z `engine7.combine()` o pełny blok pól resell (`resell_score`, `net_profit_pln`, `roi_pct`, `resell_platform`, `size_tier`, `size_score`, `condition_grade`, `traps`, `risk_level`, `confidence_score`, `confidence_label`, `resell_label`, `sku_cache_ref`), zasilanie/odczyt `SkuPriceCache` przy wycenie bez łamania wstecznej zgodności z istniejącymi testami. |
| Aktualizacja UI (`scanner/board7.html`) | Sortowanie domyślne po **Composite Resell Score** (najlepsze perełki pod resell na górze), wyświetlenie etykiety decyzyjnej i breakdownu kosztów/ROI, badge'e rozmiaru (`🔥 HOT`, `MID`, `🧱 BRICK`), flagi pułapek/stanu, oraz filtry: **min. zysk netto**, **tylko HOT rozmiary**, **ukryj ryzykowne/GS/używane**, **platforma sprzedaży (Vinted/Allegro/StockX)**. |
| Rozbudowane testy (`tests/test_resell_engine.py`) | Realistyczne scenariusze ofert: prawdziwe perełki (Nike Dunk Low / AJ1 High OG / Tech Fleece / adidas Samba w rozmiarach HOT z kodem) vs pułapki (GS/TD/PS, fake OLX za ułamek ceny, B-grade/brak pudełka/używane, zły match Google Lens: Court Vision vs AF1, Jordan 1 Mid vs High OG, inna kolorystyka, rozmiar BRICK 48/XS), testy SKU cache, alertów i UI. |

### Faza 2 i 3 — Rekomendacje dalszego rozwoju (po wdrożeniu Fazy 1)
1. **Dynamiczna kalibracja prowizji i popytu z własnego dziennika sprzedaży** — eksport z zakładki „Kupione i sprzedane” zasilający współczynnik `sell_through_days` i korektę cen per model w `SkuPriceCache`.
2. **Automatyczne dosilanie `data/sku_price_cache.json` w `push_prices.py` i GitHub Actions (`scan.yml`)** — tak jak dziś synchronizowane są `lens_live.json` i `store_prices.json`, dzięki czemu wszystkie 3 węzły (laptop, serwer, chmura) wspólnie budują jedną pamięć rynku.
3. **Podpięcie `resell_alerts.py` bezpośrednio pod webhook Telegram / Discord w `scan.yml` oraz `pc_scan.py`** — natychmiastowy ping w <60 s od wykrycia perełki o `resell_score >= 78`, `net_profit >= 80 zł`, `HOT` rozmiarach i zerowym ryzyku pułapki.
4. **Dedykowany konektor monitorujący drop/restock Nike SNKRS / Nike App / adidas Confirmed / StockX Ask-Bid spread** — szczególnie dla sneakersów o wysokiej wartości jednostkowej (>400 zł), gdzie arbitraż między polskimi/EU outletami a StockX/Vinted daje największy zwrot z kapitału.

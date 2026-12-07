# Perełki – skaner okazji pod resell na Vinted

Działa w całości za darmo w GitHub Actions. Jedno uruchomienie trwa ~5,5 h i skanuje co 5 min (lekki skan gorących sklepów) i co 15 min (pełny), na końcu samo startuje następne (zapas: harmonogram co 2 h). Alerty trafiają na Telegram.

## Jednorazowa konfiguracja (ok. 5 min)
1. **Bot Telegram:** w Telegramie napisz do `@BotFather` → `/newbot` → skopiuj token.
2. Napisz cokolwiek do swojego nowego bota (np. „hej"), żeby mógł do Ciebie pisać.
3. **Chat ID:** uruchom workflow lokalnie `TELEGRAM_BOT_TOKEN=... python scanner.py --get-chat-id`
   albo otwórz w przeglądarce `https://api.telegram.org/bot<TOKEN>/getUpdates` i znajdź `"chat":{"id":123456789`.
4. W repo: **Settings → Secrets and variables → Actions → New repository secret**:
   `TELEGRAM_BOT_TOKEN` i `TELEGRAM_CHAT_ID`.
5. **Actions → Skan okazji → Run workflow**, zaznacz „test_telegram" – powinna przyjść wiadomość testowa.
6. Gotowe. Od teraz skan działa sam.

## Jak to działa
- `shops.json` + automatycznie odkrywane sklepy z `candidates.txt` (dopisz domeny w dowolnym momencie).
- Marki z `config.json` → filtr rabatu ≥60%, albo nagły spadek ceny ≥50% względem poprzedniego skanu (błąd cenowy).
- Wycena na Vinted (ceny podobnych ofert × 0,9), zysk po wysyłce, próg `min_profit_pln` i `min_roi`.
- RSS portali z okazjami (błędy cenowe) – `feeds` w `config.json`.
- Raz dziennie raport: ile sklepów działa, czy Vinted nas nie blokuje.

## Dostrajanie (`config.json`)
`min_discount`, `min_profit_pln`, `min_roi`, lista `brands`, `exclude_keywords`, `feeds`.

## Testy
`python -I -m unittest discover -s tests`

## Rozmiary i poziomy alertów
- `config.json → sizes`: `letters` (rozmiary literowe), `ranges` (numery: spodnie/buty EU 28–46, buty US 7–13), `enabled`.
  Cena i rozmiary w alercie dotyczą tylko rozmiarów, które przechodzą filtr.
- 🔴 **Głośny alert** (z dźwiękiem): możliwy błąd cenowy albo zysk ≥ `loud_profit_pln` (domyślnie 100 zł) potwierdzony dokładnymi danymi z Vinted.
- 🔕 **Cichy alert** (bez dźwięku): pozostałe okazje oraz raport dzienny.

## Koszty dostawy do Polski
Skaner szacuje koszt „landed" wg waluty sklepu (to tylko szacunek, ostateczny koszt widać w koszyku):
- **PLN** – sklep polski: ~15 zł (paczkomat/kurier). `pl_ship_pln`
- **EUR/DKK/SEK/CZK** – UE: ~45 zł kurier/punkt odbioru. `default_ship_pln`
- **GBP/USD/CHF/NOK…** – spoza UE: cena ×1,23 (VAT importowy) + ~70 zł wysyłki, możliwe cło. `non_eu_*`
Dla konkretnego sklepu można podać własną wysyłkę w `shops.json`: `{"domain": "...", "currency": "EUR", "ship_pln": 0}`.
Skaner sprawdza heurystycznie, czy sklep wysyła do Polski (pomija m.in. sklepy tylko na USA i waluty USD/CAD/AUD), ale ostateczne potwierdzenie to koszyk.

## Weryfikacja ceny katalogowej
Skaner szuka tego samego modelu w innych sklepach (po kodzie producenta ze SKU/tytułu, np. `1326799-390`, `DD1391-100`, `IG1234`):
- ✅ **potwierdzona** – inne sklepy mają podobną cenę regularną → rabat jest prawdziwy; wystarczy rabat ≥50% (`min_discount`),
- ❌ **zawyżona** – „było" jest >1,4× wyższe niż cena regularna gdzie indziej → oferta odrzucona,
- ℹ️ **niepotwierdzona** – modelu nie ma w innych sklepach → cena „było" ze sklepu NIE jest brana na wiarę: potrzebny rabat ≥70% (`unverified_min_discount`), albo realny spadek ceny widziany przez skaner (≥50% względem najwyższej ceny z ostatnich 45 dni), albo wycena z Vinted potwierdzająca zysk.
Sklepy spoza UE nie są brane jako punkt odniesienia.

## Ubrania dziecięce
Produkty dziecięce są rozpoznawane po tytule/typie/tagach (kids, junior, boys, girls, dziecięce, GS/PS/TD…) i dla nich
filtr rozmiarów jest wyłączony (92, 128, „6-7 lat", 30 EU…). Alert ma ikonę 👶. Wyłączenie: `config.json → kids.enabled=false`.
Marki: wszystkie z listy `brands` (m.in. Nike, Adidas, Puma, Reima).

## Buty i ubrania
- **Buty** (wykrywane po tytule/typie/tagach): wyższy próg rabatu `shoes.min_discount` (60%, ubrania `min_discount` 50%) i tylko popularne modele z `config.json → shoes.popular_models` (`shoes.only_popular` = true).
  Po ustawieniu `only_popular` na false inne modele przechodzą przy ogromnej zniżce (`shoes.other_min_discount`, 85%) lub błędzie cenowym.
- **Ubrania**: tylko do `clothes_max_price_pln` (domyślnie 200 zł; buty `shoes_max_price_pln` 200 zł) po obniżce – tanie oryginalne ciuchy schodzą lepiej na Vinted.

## Dostawa do Polski – wykluczenia
- Sklepy w walutach z `excluded_currencies` (domyślnie USD, CAD, AUD – sklepy z USA/Kanady/Australii) nie są skanowane.
- Dla pozostałych skaner sprawdza stronę główną: jeśli sklep ma selektor krajów bez Polski albo napis „ship to the USA only", jest pomijany (`state → ship_pl`).
- Gdy nie da się ustalić (brak selektora) – sklep jest skanowany, a alert prosi o sprawdzenie dostawy w koszyku.

## v2 – co nowego
- **Skan lekki co 5 min + pełny co 15 min** (`--interval 5 --full-every 3`): lekki sprawdza tylko małe/„gorące" sklepy (szybkie łapanie błędów cenowych).
- **Wycena używanych**: Vinted API → Vinted HTML → OLX (pierwsze działające źródło; status w raporcie dziennym).
- **WooCommerce** (Store API) obok Shopify – więcej polskich sklepów.
- **Automatyczna korekta waluty sklepu** na podstawie cen tych samych modeli w innych sklepach (powiadomienie na Telegramie).

## v3 – błędy cenowe, wynik okazji, pomiar trafności

### Jak czytać alert
```
🚨 MOŻLIWY BŁĄD CENOWY · Nike              ← albo 🔥 Mocna perełka / 💎 Perełka
Nike Dunk Low Retro
🏪 sklep.pl · 💡 82/100, pewność wysoka     ← wynik okazji i pewność
💰 160 zł · było 499 zł (−68%)              ← „NIEPOTWIERDZONE”, gdy cenę „było” podaje tylko ten sklep
🏷 Cena rynkowa: średnio 520 zł w 4 sklepach → realnie −69%
❗ 3,1× taniej niż mediana z 4 sklepów      ← powód (tylko przy sygnale błędu cenowego)
📈 Vinted ~260 zł (szacunek) · zysk 85 zł (ROI 48%)
📏 M, L · 🚚 ~15 zł
🔁 Też w: inny-sklep.pl (~190 zł)
[🛒 Kup] [🔎 Vinted] [👍 trafione/kupiłem] [👎 śmieć]
```
Cena rynkowa to średnia cen regularnych tego samego modelu (ten sam kod producenta) we wszystkich skanowanych sklepach;
sklepy z cenami „z innej planety” (np. źle rozpoznana waluta) są pomijane (`errors.outlier_ratio`).
**Klikaj 👍/👎** – oceny trafiają do stanu (`alog`), a raport dzienny pokazuje trafność i najlepsze sklepy.

### Sygnały błędu cenowego (`config.json → errors`)
| Sygnał | Kiedy | Próg |
|---|---|---|
| porównanie między sklepami | ten sam kod producenta jest gdzie indziej (UE/PL) dużo droższy | cena < `cross_ratio` (0,35) × mediana; mocny przy ≥ `cross_min_shops` (2) sklepach |
| tańszy wariant | jeden rozmiar/kolor dużo tańszy od pozostałych | ≤ `variant_ratio` (0,5) × mediana, ≥ `variant_min_others` (2) innych wariantów |
| przecinek | cena ~10× poniżej rynku | stosunek 8–12,5× |
| zła waluta | stosunek do rynku ≈ kurs innej waluty (np. kwota EUR wpisana w sklepie PLN) | tolerancja `currency_tolerance` (12%) |
| nagły spadek | spadek ≥ `price_drop_alert` (50%) od poprzedniego skanu | mocny, gdy w ciągu `fast_drop_hours` (6 h) |
| wolny spadek / ogromny rabat | 50% poniżej maksimum z 45 dni; rabat ≥ `error_discount` wg sklepu | słaby sygnał (bez potwierdzenia) |

Mocny sygnał omija progi rabatu i „niszowych” butów; limit ceny dla błędów to `errors.max_price_pln` (200 zł).

### Zaufanie do sklepu (`config.json → trust`)
- **wysokie** – sklep z `trust.trusted_shops`, `trust.official_brand_domains` albo z `shops.json`,
- **niskie** – podejrzana końcówka domeny (`suspicious_tlds`), domena podszywająca się pod markę (np. `nike-outlet-sale.com`), ciąg cyfr w nazwie → oferta odrzucona,
- **średnie** – pozostałe. Drogie marki z `trust.premium.brands` poniżej `trust.premium.min_pln` (150 zł) w sklepie spoza „wysokich” są odrzucane jako prawdopodobne podróbki.
Słowa-klucze podróbek (`exclude_keywords`) obejmują m.in. „AAA”, „UA quality”, „mirror grade”, „1:1”, „reps”.

### Progi zysku i znane sklepy
- Minimalny szacowany zysk: ubrania `min_profit_pln` (50 zł), buty `shoes.min_profit_pln` (150 zł); do tego ROI ≥ `min_roi` (50%).
- W sklepach z wysokim zaufaniem (`trust.trusted_shops`, `trust.official_brand_domains`, `shops.json`) cena „było” jest traktowana jak potwierdzona
  (`trust.trust_shop_compare` = true): wystarcza rabat `min_discount` (50%), a w alercie widać „wg znanego sklepu”. W pozostałych sklepach bez
  potwierdzenia w innych sklepach dalej potrzeba `unverified_min_discount` (70%).

### Wynik okazji 0–100 (`config.json → score`, `costs`)
Zysk (30 pkt, pełne przy `profit_full_pln` = 200 zł), ROI (15, pełne przy `roi_full` = 1,5), pewność ceny (20: Vinted / porównanie z ≥2 sklepami / potwierdzona cena katalogowa), zaufanie do sklepu (15), płynność (10: popularny model lub wysoki współczynnik `resale`), pilność (10: mocny sygnał błędu). Alerty są sortowane po wyniku; poniżej `score.min` (40) odpadają (poza błędami cenowymi).
Zysk liczony jest od sprzedaży netto: minus `costs.return_risk_pct` (5% – zwroty/reklamacje), `costs.vinted_seller_fee_pct` (0% – w PL płaci kupujący), `costs.packaging_pln` (3 zł).

### Szybkość i harmonogram
- Lekki skan (co 5 min) w sklepach z wykrytym działem wyprzedaży pobiera tylko ten dział (`/collections/sale/products.json` itp.).
- Pełny skan pomija „zimne” sklepy – bez żadnej okazji od `cold_days` (14) dni – i sprawdza je co `cold_every`-ty (4.) pełny skan.
- Raport dzienny podaje medianę opóźnienia „zmiana produktu w sklepie (`updated_at`) → alert”.

### RSS
Tylko wpisy o ubraniach (słowa z `rss_filter.apparel`) i butach z listy popularnych modeli; wpisy ze słowami z `rss_filter.exclude` (gry, elektronika, perfumy…) są pomijane.
Z wpisu wyciągane są cena, temperatura (°) i kod rabatowy. Gorący wpis (≥ `rss_hot_temp` = 300°) z marką z listy i rabatem ≥ `rss_hot_min_percent` (60%) to alert. Dodatkowe serwisy sieci Pepper: Dealabs (FR), Chollometro (ES), Preisjäger (AT), Pepper IT – adresy niesprawdzone; niedziałające widać w raporcie dziennym.

## v4 – więcej trafnych alertów przy Twoich progach

- **Kilka sztuk w paczce** (`config.json → multi`). Gdy rabat ≥70% albo to błąd cenowy, zysk liczony jest przy 3 sztukach w jednej paczce. Wysyłka dzieli się wtedy na sztuki, a alert pokazuje „📦 Przy 3 szt.: wysyłka ~X zł/szt., zysk razem ~Y zł”. `multi.enabled=false` wyłącza tę opcję.
- **Prawie okazje.** Dzienny raport pokazuje 5 ofert, którym zabrakło trochę do progu zysku, z linkami. Możesz je sprawdzić ręcznie.
- **Polskie sklepy najpierw.** Odkrywanie sklepów sprawdza domeny `.pl` (wysyłka ~15 zł) przed zagranicznymi. W `candidates.txt` doszły kolejne polskie sklepy.
- **Sklepy na innych platformach** (`shops.json` → `"type": "html"`, `config.json → html`). Działa to dla sklepów, które nie są na Shopify ani WooCommerce (np. picksport.de). Skaner czyta mapę strony i bierze tylko adresy z marką z listy. Opcjonalnie zawęża je filtrem `url_filter` (np. `/pl/`). Co skan pobiera kolejną porcję stron produktów (`pages_per_run`, domyślnie 150) i odczytuje z nich cenę (dane schema.org). Cenę „było” bierze z przekreślenia albo z napisu „zamiast/statt/UVP”. Po kilku skanach przechodzi przez cały sklep.
- Wyższa wycena Vinted dla bluz reprezentacji i „track topów” Adidas Originals (FIGC/Italia, Firebird, Beckenbauer, SST).

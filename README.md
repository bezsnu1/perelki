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
- ✅ **potwierdzona** – inne sklepy mają podobną cenę regularną → rabat jest prawdziwy; wystarczy rabat ≥60%,
- ❌ **zawyżona** – „było" jest >1,4× wyższe niż cena regularna gdzie indziej → oferta odrzucona,
- ℹ️ **niepotwierdzona** – modelu nie ma w innych sklepach → cena „było" ze sklepu NIE jest brana na wiarę: potrzebny rabat ≥85% (`unverified_min_discount`), albo realny spadek ceny widziany przez skaner (≥50% względem najwyższej ceny z ostatnich 45 dni), albo wycena z Vinted potwierdzająca zysk.
Sklepy spoza UE nie są brane jako punkt odniesienia.

## Ubrania dziecięce
Produkty dziecięce są rozpoznawane po tytule/typie/tagach (kids, junior, boys, girls, dziecięce, GS/PS/TD…) i dla nich
filtr rozmiarów jest wyłączony (92, 128, „6-7 lat", 30 EU…). Alert ma ikonę 👶. Wyłączenie: `config.json → kids.enabled=false`.
Marki: wszystkie z listy `brands` (m.in. Nike, Adidas, Puma, Reima).

## Buty i ubrania
- **Buty** (wykrywane po tytule/typie/tagach): popularne modele z `config.json → shoes.popular_models` przechodzą normalne progi;
  pozostałe modele tylko przy ogromnej zniżce (`shoes.other_min_discount`, domyślnie 85%) lub nagłym spadku ceny (błąd cenowy).
- **Ubrania**: tylko do `clothes_max_price_pln` (domyślnie 100 zł) po obniżce – tanie oryginalne ciuchy schodzą lepiej na Vinted.

## Dostawa do Polski – wykluczenia
- Sklepy w walutach z `excluded_currencies` (domyślnie USD, CAD, AUD – sklepy z USA/Kanady/Australii) nie są skanowane.
- Dla pozostałych skaner sprawdza stronę główną: jeśli sklep ma selektor krajów bez Polski albo napis „ship to the USA only", jest pomijany (`state → ship_pl`).
- Gdy nie da się ustalić (brak selektora) – sklep jest skanowany, a alert prosi o sprawdzenie dostawy w koszyku.

## v2 – co nowego
- **Skan lekki co 5 min + pełny co 15 min** (`--interval 5 --full-every 3`): lekki sprawdza tylko małe/„gorące" sklepy (szybkie łapanie błędów cenowych).
- **Wycena używanych**: Vinted API → Vinted HTML → OLX (pierwsze działające źródło; status w raporcie dziennym).
- **WooCommerce** (Store API) obok Shopify – więcej polskich sklepów.
- **Automatyczna korekta waluty sklepu** na podstawie cen tych samych modeli w innych sklepach (powiadomienie na Telegramie).

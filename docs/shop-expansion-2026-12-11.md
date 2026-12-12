# Rozbudowa do skali 200+ źródeł i Samouczący się Mózg Skanera (v5 — 2026-12-11)

## Podsumowanie

- **Skala źródeł:** **204 aktywne, zweryfikowane działy wyprzedażowe** (`196` w chmurze + `8` lokalnych) w **107 unikalnych sklepach z Polski i Unii Europejskiej** (wyłącznie obszar Unii Celnej UE + Polska — zero sklepów z UK, USA, Norwegii i Szwajcarii).
- **Szybkość i równoległość:** `24` równoległe wątki z kolejkowaniem **Longest-Job-First** per domena (wielodziałowe sklepy jak *Sizeer, 50style, SportSpar, Asphaltgold, Sportano* startują w pierwszej sekundzie), sesje HTTP **Keep-Alive / TLS reuse** (`scanner/http.py`) oraz natychmiastowe odcinanie trwałych błędów DNS/SSL.
- **Samouczący się Mózg Skanera (`scanner/core/learning.py` + `data/scanner_brain.json`):**
  1. **Ocena skuteczności źródeł (`yield_score` 0–100 i rangi `gold` / `active` / `cold` / `flaky`):** Złote źródła automatycznie dostają głębsze stronicowanie (`+1` strona), a trwale puste/awaryjne działy w chmurze przechodzą w tryb oszczędny (sprawdzane co 6 h zamiast co 1 h).
  2. **Auto-naprawa zmienionych adresów wyprzedaży:** Gdy sklep zwraca `0` ofert lub `404`, skaner sam przeszukuje `/collections.json` (Shopify) albo linki wyprzedażowe na stronie głównej (HTML) i zapisuje działający adres `healed_url`.
  3. **Pamięć zapytań Vinted i odkrywanie nowych hitów (`rising_models`):** Skaner zapamiętuje martwe zapytania (`dead_queries`), uczy się skrótów do trafnych fraz (`query_aliases`) oraz automatycznie promuje modele spoza ręcznej Watchlisty, które mają na polskim Vinted wysoki popyt (`>=12` nowych ofert i `P25 >= 180 zł`).
- **Autonomiczny odkrywca nowych domen (`scanner/core/discovery.py`):** Wbudowane polecenie `python -m scanner --discover domena1.pl domena2.de [--save-discovered]` samo rozpoznaje platformę, walutę `/cart.js` i najlepszą podstronę wyprzedaży.
- **Naprawione błędy w silniku i na stronie (`sitegen.py`):**
  - Wyszukiwanie Vinted po prawdziwym kodzie SKU producenta (`style_code` w `enrich()` + `title_hint` w `match_score()` dla ogłoszeń indeksowanych przez Vinted po opisie).
  - Ochrona przed rozjazdem walut Shopify Markets (`/cart.js` live currency guard w `shopify.py`).
  - Deduplikacja ofert oraz łączenie koszyków *Paczki UE 2 szt.* na poziomie **domeny sklepu** (a nie pojedynczego `store_id`).
  - Na stronie Kokpitu: podpięcie kart *Top 3 Wyróżnione oferty* pod Kalkulator koszyka na żywo i odznaki SKU, filtr *tylko FRESH DROP*, przycisk *Importuj (JSON)* w *Pamięci Twoich Flipów*, pasek *Mózg skanera (uczenie 24/7)* oraz filtr *★ Top źródła* w katalogu sklepów.
- **Testy automatyczne:** `136/136 OK`.

## Rozbudowa odzieżowa PL i automatyczny moduł „Strzał z kodem” (v6 — 2026-12-12)

- **Nowe polskie źródła odzieżowe (279 aktywnych działów w 116 sklepach PL+UE):** Dodano `29` zweryfikowanych działów odzieżowych z Polski: oficjalny outlet **Nike PL** (`8` działów Next.js SSR z dokładnymi kodami SKU i darmową dostawą), **JD Sports PL** (`6` działów z kodami `data-mpn` i wykrywaniem kodów koszykowych), **ButySportowe.pl** (`6` działów odzieży z rabatem koszykowym), **Sportano** (`adidas`, `Lacoste`, `Vans`, `Converse` + odczyt cen z aktywnym kodem) oraz posortowane wyprzedaże ubrań **Sizeer**, **50style** i **Adrenaline**.
- **Automatyczny „Strzał z kodem” (`CODE_DEAL` + zakładka w Kokpicie):** Skaner co godzinę sam wykrywa na kartach sklepów aktywne kody rabatowe i rabaty koszykowe (np. `XMAS26`, `GIFT15`, `KOSZYK -10%`), liczy czysty zysk względem Vinted Nowe P25 bez mieszania kuponów z główną zakładką *Okazje 1 szt.* i udostępnia kopiowanie kodu jednym kliknięciem.
- **Most lokalnych okazji PL -> Chmura (`data/local_picks.json`) + tryb co godzinę:** Lokalna rutyna OpenBot działa teraz **co godzinę** (razem z godzinnym skanem GitHub Actions) i przekazuje świeże polskie okazje ze sklepów blokujących IP serwerowni wprost na publiczny Kokpit.
- **Poprawki silnika:** Kontynuacja dopasowań z pamięci `cache` / `vinted_prices.json` po limicie zapytań Vinted, poprawka klasyfikacji *Converse x Golf Wang Chuck 70*, filtr odzieży młodzieżowej oraz odchudzanie katalogowych nazw ubrań w zapytaniach Vinted (`144/144` testów OK).

- **Druga fala sklepów odzieżowych (12.12.2026):** Odblokowano nowoczesne szablony PrestaShop BEM oraz Shopware 6 i dodano `46` kolejnych działów z oryginalną odzieżą markową: polskie sklepy **Eastend.pl** (`Carhartt WIP`, `adidas`, `Nike`, `Dickies`, `Vans`, `Converse`), **StrefaTenisa.com.pl** (`Lacoste`, `Nike`, `adidas`, `New Balance`), **Royal-Shop.pl** (`Polo Ralph Lauren`, `Lacoste`), **X-Wear Factory**, **Matshop.pl**, **Sportpoint.pl**, działy odzieży **Pepegi Outlet**, **StreetStyle24** i **Bludshop**, a z Europy dedykowane działy ubrań *Overkill*, *Black Box*, *Urban Jungle*, *One Block Down*, *Sneakersnstuff*, *Maha*, *Freshcotton*, *Baskets*, *Très Bien*, *Popname* i *Gate194* (`145/145` testów OK).

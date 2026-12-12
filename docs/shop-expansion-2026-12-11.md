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

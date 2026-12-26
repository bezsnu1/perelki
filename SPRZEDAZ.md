# Sprzedane w Perełkach

[Panel na tym komputerze](http://127.0.0.1:4343/board.html#sales) wyświetla dopasowane sprzedaże oraz stan źródeł. [Publiczna strona](https://bezsnu1.github.io/perelki/#sales) ma tylko lokalny dziennik tej przeglądarki. Dane z kont sprzedawcy są widoczne wyłącznie w panelu lokalnym.

## Odczyt

Pełny skan na laptopie uruchamia moduł po zbudowaniu strony. Szybkie skany i GitHub Actions nie pobierają historii zamówień. Aby odświeżyć tylko sprzedaże, w katalogu projektu uruchom `npm run prices:sold`. Skrypt korzysta z ostatniej lokalnej listy produktów z `build7/data.json`. Panel odczyta nowy raport po przeładowaniu lub w ciągu kilku minut. Skrypt nie uruchamia harmonogramów.

- W Polsce dane pochodzą z własnych zamówień i pliku CSV. [Vinted Pro](https://pro-docs.svc.vinted.com/) udostępnia API wybranym firmom. Zmienna `VINTED_PRO_TOKEN` zawiera parę kluczy w formacie dostawcy. Moduł przegląda do trzech stron zamówień i szczegóły maksymalnie 12 zakończonych transakcji z tej próby. Wymaga jednej rzeczy, PLN i zgodności kwoty zamówienia z ceną rzeczy.
- [Allegro REST API](https://developer.allegro.pl/tutorials/jak-obslugiwac-zamowienia-GRaj0qyvwtR) wymaga własnego aktualnego tokenu użytkownika `ALLEGRO_ACCESS_TOKEN` z dostępem do odczytu zamówień. Skaner sprawdza do 200 opłaconych zamówień oznaczonych jako odebrane, po jednej sztuce, bez nierozliczonych różnic kwoty i niejasnych zniżek. Wykorzystuje cenę pozycji po zakupie, bez dostawy. Samo nadanie paczki nie wystarcza. API sprzedawcy nie pokazuje zamówień konkurencji. Możliwe są późniejsze zwroty, także częściowe, niewidoczne w statusie zamówienia.
- Wszystkie klucze przechowuj tylko w lokalnym pliku `.env` w katalogu projektu, po jednej parze nazwa=wartość w wierszu. Nie umieszczaj tam loginu ani hasła do serwisu. Po wygaśnięciu tokenu potrzebny jest aktualny token. Moduł nie zakłada kont ani nie kupuje dostępu.

## Zwykłe konto i CSV

Możesz użyć własnych potwierdzeń sprzedaży, również ze zwykłego Vinted. Zapisz zestawienie jako `data/runtime7/sold.csv` w UTF-8 z separatorem średnikowym. W pierwszym wierszu wpisz nagłówek

```csv
source;transaction_id;brand;sku;size;condition;quantity;sold_at;sold_pln;status
```

- `source` przyjmuje `vinted`, `allegro` lub `ebay`. Podaj stały identyfikator transakcji, markę, pełny kod producenta i rozmiar zgodny z kartą skanera. Przy imporcie tych samych sprzedaży co w API użyj identyfikatora zamówienia Vinted albo identyfikatora pozycji Allegro.
- Dla nowej rzeczy wpisz `DS` lub `NWT`, liczbę sztuk `1`, datę w formacie RRRR-MM-DD, kwotę faktycznie wynegocjowaną w złotych za sam produkt i status `COMPLETED`. Dla zwrotu zmień status na `RETURNED`. Nie dodawaj danych kupującego.
- Przy sprzedaży przez API pomoże sygnatura sprzedawcy w formacie `A12563C|EU 37|DS`. Gdy jej nie ma, moduł szuka w tytule marki, kodu, jawnego rozmiaru oraz oznaczenia stanu. Niejednoznaczne dopasowania odpadają.
- `npm run prices:sold -- --offline` przelicza historię z CSV bez sieci. Ten tryb zastępuje raport prywatny wynikiem z pliku. Zwykłe odświeżenie ponownie włącza skonfigurowane konta.

## Interpretacja

- Do lokalnej wyceny potrzeba trzech różnych transakcji tego samego wariantu w ciągu 90 dni, w tym przynajmniej jednej z ostatnich 30 dni. Moduł odrzuca zbyt duży rozrzut. Dolny kwartyl cen obniża o 15% i odejmuje koszty, bez ponownego odliczania negocjacji. Uwzględnia też tańsze oferty sklepów. Próg wynosi 50 zł zysku i 30% ROI na sztuce przed podatkiem.
- Ręczny dziennik i pobrane zamówienia pozostają oddzielne. Gdy oba dają wycenę, panel wybiera niższą. Raport lokalny wymaga odświeżenia co 24 godziny. Brak danych nie jest ceną zerową.
- Surowe dane kont, plik CSV i stan zapytań pozostają poza repozytorium i katalogiem publikacji.

## Radar zysku i nietypowe ceny

Radar najpierw pokazuje warianty, które przechodzą próg na podstawie porównywalnych transakcji. Gdy historia wskazuje zbyt niską cenę, sama estymacja sklepowa nie przywraca takiego wariantu. Wybierz rozmiar w filtrze, żeby sprawdzić konkretny wariant. Wszystkie symulacje Radaru dotyczą jednej sztuki na Vinted bez dodatkowego kodu.

W zakładce **Nietypowe ceny** trafiają do sprawdzenia oferty z potwierdzoną dostępnością i znaną dostawą. Koszt jednej sztuki musi być co najmniej 45% niższy od minimum dla rozmiaru z historii lub obu cen u niezależnych konkurentów z tym samym kodem. Dla samej deklaracji minimum sklepu wymagamy 65%. Są to progi selekcji, nie dowód błędu sklepu. Wskazana cena wystawienia to kwota potrzebna do osiągnięcia celu po buforze, negocjacjach i kosztach. Przed zakupem sprawdź wariant, dostępność, cenę w koszyku i popyt.

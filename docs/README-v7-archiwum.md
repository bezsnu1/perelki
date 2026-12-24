> Archiwum. Opis starej wersji, trzymany dla historii. Aktualny opis: `README.md` w katalogu głównym.

# Perełki v7

Jeden skaner na dwóch urządzeniach. Komputer i serwer zapisują oddzielne wyniki. GitHub Actions może dodatkowo wykonać skan przy budowaniu strony. Przy braku dostępu do Vinted radar nadal działa.

## Skan lokalny

Rozpakuj do osobnego katalogu. Zainstaluj Python 3.12 i zależności. Uruchom w katalogu z plikiem requirements.txt.

```powershell
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests -q
python -B scripts/run_v7.py --node laptop --once
```

Otwórz `data/runtime7/site-laptop-full/index.html`. Szybki skan wybiera część działów i pierwszą stronę wyników. Osobny wynik zapisuje do `data/runtime7/site-laptop-fast/index.html`.

```powershell
python -B scripts/run_v7.py --node laptop --once --fast
```

W Linuksie wybierz `--node server`. Zwykłe uruchomienie skryptu run_v7.py nie publikuje danych. Nie uruchamiaj starszego instalatora systemowego na współdzielonym serwerze. Skrypt nie potrzebuje uprawnień administratora. Trzymaj pliki w prywatnym katalogu. Nie kopiuj danych dostępowych do repozytorium.

## Wyniki i obliczenia

- Konfiguracja w `config/v7.json` ustala marki priorytetowe, próg odzieży 100 zł, cel 50 zł, rezerwę 10%, minimalną przecenę obuwia 75% i cel dla butów 80 zł. Wyjątkowe ubrania do 150 zł i buty do 250 zł przechodzą oddzielne kryteria. Progi dotyczą ceny produktu przed dostawą.
- Pola „Wystaw za” dotyczą wymaganej ceny ogłoszenia. Skrypt dodaje cel do kosztu z wysyłką, dzieli sumę przez 0,90 i zaokrągla w górę. Przy nieznanej dostawie widzisz jedynie dolną granicę. Koszyki szacują koszt jednej paczki bez kodów promocyjnych.
- Szacowany wynik to 90% ostrożnej ceny porównawczej minus zakup i wysyłka. To szacunek przed opakowaniem, podatkami, zwrotami i innymi wydatkami. Ogłoszenia nie potwierdzają ceny transakcji.
- Porównanie wymaga rozpoznanego kodu wariantu, marki i rozmiaru. Rozpoznane sprzeczne kolory lub rodzaje odrzucamy. Każda kombinacja stanu i rozmiaru wymaga co najmniej trzech różnych ogłoszeń. Dolny kwartyl oznacza cenę z dolnej części zestawienia. Z grup nowych wybieramy ostrożniejszą wartość. Używane w bardzo dobrym stanie służą wyłącznie do porównania. Dane starsze niż 48 godzin wygasają. Tylko pełny skan komputera odpytuje Vinted.
- Nie wszyscy sprzedawcy podają właściwy kod i kolor. Sprawdzaj zdjęcia, metkę, numer, stan, dostępność rozmiaru i koszt w koszyku. Automatyczny odczyt danych sklepu nie potwierdza autentyczności każdej sztuki.
- Radar wskazuje m.in. skok ceny w dół, różnicę między rozmiarami i innymi sklepami oraz głęboką przecenę katalogową. Porównanie sklepów wymaga tego samego kodu i co najmniej dwóch innych domen. Ceny z listy mogą dotyczyć pojedynczego rozmiaru. Tylko wybrane karty MandM i SportSpar są ponownie sprawdzane pod kątem ceny oraz dostępności. Inne oferty zweryfikuj ręcznie.
- Na stronie można wybrać markę, rozmiar, cenę, sortowanie lub wyszukać sklep i kod. Kliknięcie zdjęcia otwiera sklep. Przycisk Vinted prowadzi do wyszukiwania. W szczegółach jest drugie wyszukiwanie po nazwie. Serwis nie prowadzi ewidencji zakupów i sprzedaży.

## Dane i publikacja

W `data/runtime7` znajdują się lokalna baza SQLite `history7.db`, bufor HTTP, raporty i pliki wynikowe w `feeds7`. Baza zapamiętuje cenę w walucie źródłowej według adresu i rozmiaru. Zapisuje kolejne zmiany, nie każdą godzinę. Minimum z historii dotyczy maksymalnie ostatnich 30 dni obserwacji. Starsze dane wygasają. Po długiej przerwie historia zaczyna się ponownie. Każde urządzenie prowadzi własną bazę. Raz na dobę pełny skan komputera może dopisać nazwy z katalogu Domodi do `outlets-review.json`. To kandydaci do weryfikacji pochodzenia produktów i dostawy do Polski. Nie są uruchamiani automatycznie.

Publikacja na publicznym repozytorium wymaga oddzielnej zgody i praw zapisu. Opcja `--sync` i wejście `scripts/sync_tandem.py` wysyłają do `bezsnu1/perelki` wyłącznie plik wyników danego urządzenia i trybu. Publiczny plik zawiera oferty, progi, szacunki i liczniki. Nie zawiera bazy historii, surowych ogłoszeń Vinted ani sekretów. Starsze wejście `scripts/run_local.py --once --fast` publikuje wyłącznie po ustawieniu `PERELKI_SYNC_FAST=1`. Zwykły tryb v7 nie wysyła Telegrama.

Po wdrożeniu workflow GitHub Pages buduje stronę z katalogu `build7`. Gdy publiczna strona jest widoczna, sprawdza aktualizacje co 90 sekund. Opóźnienie może być dłuższe przez pamięć podręczną GitHuba. Wyniki starsze niż 6 godzin wygasają. Osobny plik HTML na dysku jest podglądem z chwili wygenerowania. Zdjęcia oraz odnośniki wymagają internetu.

Starsze moduły i testy są dołączone dla zgodności. Tryb demonstracyjny `python -m scanner --offline`, tryb dzielony na partie i instalator systemowy należą do poprzedniego rozwiązania. Do uruchamiania v7 używaj komend powyżej.

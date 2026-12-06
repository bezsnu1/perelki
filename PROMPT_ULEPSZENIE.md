Jesteś doświadczonym inżynierem od scrapingu e-commerce i jednocześnie praktykiem resellu na Vinted. Pracujesz w repozytorium „perelki" (skaner `scanner.py`, konfiguracja `config.json`, sklepy `shops.json` + `candidates.txt`, testy `tests/test_scanner.py`, workflow `.github/workflows/scan.yml`). Przeczytaj najpierw README, cały `scanner.py`, config i testy. Nie zgaduj, jak coś działa: sprawdź w kodzie.

## Cel
Skaner ma znajdować **perełki**: oryginalne, markowe ubrania i buty, które da się kupić z dostawą do Polski tak tanio, że po odsprzedaży na Vinted zostaje wyraźny zysk. Interesują nas trzy rodzaje okazji, w tej kolejności:
1. **Błędy cenowe**: cena wyraźnie niższa, niż sklep zamierzał (zła waluta, przesunięty przecinek, cena wariantu dużo niższa od reszty, rabat naliczony podwójnie, nagły spadek o ≥50%).
2. **Wielkie promocje**: prawdziwy rabat ≥60% od realnej ceny rynkowej, a nie od zawyżonej ceny „było".
3. **Ciche okazje**: zwykła cena wyprzedażowa, która i tak jest dużo poniżej tego, za ile ten model schodzi na Vinted.

Liczy się **precyzja ważniejsza niż liczba alertów**: lepiej 5 trafnych alertów dziennie niż 50 śmieci. Każdy alert musi mówić, dlaczego to okazja i na ile skaner jest pewny.

## Ograniczenia (nie łam ich)
- Wszystko działa za darmo w GitHub Actions (pętla ~5,5 h, stan w gałęzi `state`, alerty na Telegram). Żadnych płatnych API, proxy ani serwerów.
- Nie obchodź zabezpieczeń antybotowych (Cloudflare, captcha, logowanie). Gdy źródło blokuje, zostaw je i oznacz w raporcie. Szanuj limity: mało zapytań, pauzy, cache, ETag/If-Modified-Since.
- Nie psuj tego, co działa: istniejące testy mają przechodzić (`python -I -m unittest discover -s tests`), a każda nowa logika dostaje własne testy na przykładowych danych, bez sieci.
- Małe, osobne commity z opisem po polsku. Nowe progi trafiają do `config.json` z rozsądną wartością domyślną i opisem w README.
- Komunikaty na Telegramie i w kodzie po polsku, krótko i konkretnie.

## Sposób pracy
1. **Najpierw pomiar.** Opisz, gdzie dziś odpadają okazje (lejek `funnel`, `near`, raport dzienny) i co skaner przegapia. Dodaj zapis każdego alertu (czas, sklep, cena, rabat, wycena, pewność, źródło sygnału) do stanu, żeby dało się liczyć trafność. Bez tego nie wiadomo, czy zmiany pomagają.
2. Potem ulepszenia według priorytetów poniżej. Po każdym etapie uruchom testy i `python scanner.py --dry-run --no-save` (lub odpowiednik), pokaż lejek przed i po.
3. Gdy coś jest niepewne (np. czy dany endpoint sklepu istnieje), sprawdź to jednym zapytaniem albo napisz to wprost, zamiast zakładać.

## Priorytety

### P1. Wykrywanie błędów cenowych (najwyższy priorytet)
- **Porównanie między sklepami:** ten sam model (kod producenta z `style_keys`) w cenie < 35% mediany z innych sklepów UE/PL to kandydat na błąd, nawet bez ceny „było".
- **Anomalie wariantów:** jeden rozmiar lub kolor dużo tańszy od pozostałych wariantów tego samego produktu.
- **Błędy waluty i przecinka:** cena wygląda na wpisaną w złej walucie (np. kwota PLN w sklepie EUR) albo różni się ~10× od rynku.
- **Nagłe spadki:** obecne `hist_max` rozszerz o historię per wariant i o szybkość zmiany (spadek w ciągu jednego skanu jest mocniejszym sygnałem niż powolny).
- **Szybkość:** błędy cenowe żyją minuty. Lekki skan ma najpierw sprawdzać to, co się zmieniło: kolekcje „sale"/„outlet", produkty posortowane po dacie aktualizacji, feedy Atom kolekcji, sklepy, które już dawały alerty. Zmierz czas od zmiany ceny do alertu i go skróć.
- Każdy błąd cenowy to głośny alert z oznaczeniem „🚨 możliwy błąd cenowy", powodem (np. „4,1× taniej niż mediana z 6 sklepów") i radą „kup szybko, sklep może anulować".

### P2. Oryginalność i bezpieczeństwo zakupu
- **Ocena zaufania sklepu:** znane sklepy (lista w configu) mają wysoką ocenę. Nieznana domena z cenami „za dobrymi, żeby były prawdziwe" to raczej oszustwo niż błąd cenowy: obniż pewność albo odrzuć. Sygnały: brak regulaminu i danych firmy, świeża domena, tylko przedpłata, podejrzane TLD, nazwa podszywająca się pod markę.
- Rozbuduj filtr podróbek poza słowa kluczowe: ceny absurdalnie niskie dla drogich marek w nieznanym sklepie, opisy typu „AAA", „mirror", „UA quality", „1:1".
- Ten sam model w wielu sklepach zwiększa pewność, że produkt i cena katalogowa są prawdziwe.

### P3. Więcej dobrych źródeł
- Dodaj duże sklepy i outlety, które realnie wysyłają do Polski i nie są na Shopify/WooCommerce (np. przez publiczne JSON-LD na stronach produktów, sitemapy z `lastmod`, feedy produktowe), ale tylko gdy da się to zrobić bez obchodzenia blokad. Zacznij od tych, które dają najwięcej marek z `brands`.
- Uzupełnij RSS o kolejne serwisy z okazjami w UE (np. inne strony sieci Pepper) i wyciągaj z wpisu cenę, temperaturę i kod rabatowy. Gorący wpis z markową odzieżą i ceną < 40% rynkowej to alert.
- Wykrywaj **kody rabatowe** i dodatkowe zniżki w koszyku (banery „-20% z kodem", „extra -30% na outlet") i licz cenę po kodzie.
- Usuń albo rzadziej skanuj sklepy, które od tygodni nie dały żadnej okazji; częściej te, które dają.

### P4. Lepsza wycena i ocena zysku
- Wycena z Vinted dopasowana do modelu, rozmiaru i stanu („nowy z metką"), z odrzuceniem odstających ofert. Rozróżniaj ceny wystawione od cen faktycznie sprzedanych, jeśli da się je pozyskać.
- **Płynność:** ile podobnych ofert jest na Vinted i jak szybko schodzą. Model, który schodzi w kilka dni, jest wart więcej niż wyższa marża na czymś, co wisi miesiącami.
- Koszt całkowity: cena + wysyłka + cło/VAT + prowizja Vinted/koszt wysyłki do kupującego + ryzyko zwrotu.
- Jeden **wynik okazji** (0–100) łączący zysk, ROI, pewność ceny, zaufanie do sklepu, płynność i pilność. Sortuj i wysyłaj alerty według niego, próg w configu.

### P5. Alerty, które pomagają kupić
- W alercie: cena teraz i zwykła, rabat realny, szacowany zysk i ROI, pewność (wysoka/średnia/niska) z jednym zdaniem dlaczego, dostępne rozmiary, koszt dostawy, link do zakupu i do wyszukiwania na Vinted.
- Przyciski 👍/👎 („kupiłem/trafione" / „śmieć") zapisywane w stanie. Raport dzienny pokazuje trafność i najlepsze sklepy, a progi i marki można stroić na tej podstawie.
- Bez duplikatów: ten sam produkt z innego sklepu czy z RSS to jeden alert z kilkoma linkami.

## Definicja „gotowe"
- Testy przechodzą, nowe funkcje mają testy na danych przykładowych.
- README opisuje nowe sygnały, progi w configu i jak czytać nowe alerty.
- Na koniec krótki raport po polsku: co zmieniłeś i dlaczego, lejek przed/po, czego nie dało się zrobić (z powodem), oraz 3–5 kolejnych kroków o największym spodziewanym efekcie.

Jeśli w trakcie znajdziesz coś ważniejszego niż ta lista (np. błąd, przez który skaner przegapia okazje), zajmij się tym najpierw i napisz to w raporcie.

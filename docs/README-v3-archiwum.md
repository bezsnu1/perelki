> Archiwum. Opis starej wersji, trzymany dla historii. Aktualny opis: `README.md` w katalogu głównym.

# Perełki v3 — skaner perełek cenowych do resellu na Vinted

Darmowy, w pełni automatyczny skaner. Żadnych płatnych API. Priorytet: **tylko
realny zarobek** — zysk min. 50 zł po kosztach, z filtrem popytu.

## Co tu jest (a czego nie ma)

Skaner szuka przecenionych oryginalnych ubrań i butów (Nike, adidas, Jordan,
New Balance, The North Face, Carhartt, Asics, Salomon, Puma, Ralph Lauren,
Stüssy, Patagonia) i wysyła tylko oferty, które mają sens do odsprzedaży.

Nie ma tu magii: jeśli strona blokuje IP serwerowni, skaner tego nie ominie
kodem. Dlatego są dwa tryby, które się uzupełniają.

## Architektura: chmura + lokalnie

| Tryb | Gdzie | Co skanuje | Vinted |
|---|---|---|---|
| **cloud** (GitHub Actions) | chmura, co godzinę, wszystkie sklepy w jednym przebiegu (ok. 1 min) | 80 sklepów PL + Europa (włączone) z 149 w configu | **NIE** — w chmurze Vinted nie działa pewnie (403/429). Chmura wysyła tylko możliwe błędy cenowe (zniżka ≥80% + sygnał popytu) i mega okazje (≥60% + popularny model albo mediana rynkowa). |
| **local** (Twój komputer, kilkanaście minut dziennie) | polskie IP | **te same 80 sklepów co chmura** + sklepy tylko z polskiego IP z `stores_local.yaml` | **TAK** — lokalnie Vinted działa. Tylko lokalny przebieg daje zweryfikowane alerty z realną medianą Vinted. |

**Zmiana po wdrożeniu (9.12.2026):** wcześniej tryb local skanował tylko
6 sklepów z `stores_local.yaml` (19 ofert, 0 kandydatów), więc Vinted nie
miał czego sprawdzać, a chmura miała 100+ kandydatów bez Vinted. Teraz
local skanuje wszystko, co chmura, i weryfikuje kandydatów na Vinted.
Zapytanie do Vinted to krótkie „marka + model” (`build_query`), bez koloru,
kodu produktu i słów typu „męskie”. Gdy pełne zapytanie nic nie znajdzie,
skaner próbuje krótszego (marka + 4, potem marka + 3 słowa modelu), ale
nigdy krótszego niż 3 słowa modelu, bo „Nike Air Max” to cała rodzina
butów i mediana byłaby przypadkowa. Dla modelu z watchlisty ostatnią próbą
jest sama nazwa modelu (np. „adidas Superstar”), bo niemieckie opisy z
Outlet46 („… mit ikonischem Shell Toe Design …”) dawały 0 ofert. Wynik
„0 ofert” też trafia do cache (24 h), więc kolejny przebieg nie pyta drugi raz.

**Mediana tylko z tego samego rodzaju rzeczy.** Do mediany liczą się
ogłoszenia tej samej marki, z numerem modelu, bez dziecięcych, kompletów i
podróbek, i tego samego rodzaju co oferta ze sklepu (buty, koszulka, bluza,
kurtka, spodnie, szorty, czapka, torba). Koszulka nie bierze ceny z koszulek
meczowych (jersey). Test 9.12.2026: T-shirt Nike NFL Ravens za 84 zł dostał
medianę 180 zł z mieszanki koszulek meczowych, bluz i czapek, a zwykłe
koszulki NFL idą na Vinted po ok. 55 zł. To byłby fałszywy alert.

**Vinted ma ostatnie słowo (lokalnie):** jeśli dla oferty jest mediana z
Vinted, to ona decyduje, także przy zniżce 60–80%+. Test 9.12.2026: „mega
deale” Sambae (koszt 151 zł, mediana 163 zł) i Air Force 1 LV8 (koszt
156 zł, mediana 190 zł) wychodziły jako alert, choć zysk po Vinted był
ujemny. Teraz bez zysku min. 50 zł i mnożnika 1,5 nie ma alertu. Reguły
„błąd cenowy” i „mega okazja” działają tylko tam, gdzie nie ma danych z
Vinted (czyli w chmurze).

**Uczciwy licznik sklepów** (w `data/deals_*.json`, pole `summary` i lista
`stores` z powodem dla każdego sklepu):
`stores_ok` (min. 1 oferta), `stores_empty` (odpowiedział, ale nic nie
odczytano: zmiana strony albo brak marek z listy), `stores_error` (HTTP
≠ 200 albo błąd w kodzie), `stores_blocked` (401/403/429 → cooldown 12 h),
`stores_cooldown` (pominięty, bo jeszcze trwa cooldown).

Supersklep i Warsaw Sneaker Store dają 403 **nawet z polskiego IP** — są
wyłączone w `config/stores_local.yaml` (można włączyć, jak zaczną działać).
Tak samo 8a bluzy (same marki outdoorowe spoza listy), Spectrum Store
(farby w sprayu) i SK Store (najtańsze buty 369,99 zł przy limicie 200 zł).

## Dlaczego stare oferty były słabe (i jak v3 to naprawia)

1. **Obscure buty Nike w świetnej cenie, których nie ma na Vinted.** V2 liczył
   zysk od szacunku z tabelki. V3 ma **filtr popytu**: alert resale tylko przy
   min. 3 ofertach na Vinted dla tego modelu. 0–2 oferty = brak popytu = brak
   alertu, bez względu na cenę.
2. **Słabe oferty.** Zysk liczony jako `(mediana Vinted × 0,90) − (cena +
   wysyłka)`, min. 50 zł, mnożnik min. 1,5. Max cena 150 zł ciuchy / 200 zł
   buty, max koszt całkowity 250 zł. Bez Vinted alert wychodzi tylko jako
   błąd cenowy / mega deal i jest oznaczony „sprawdź przed kupnem”.
   **Błąd cenowy też wymaga popytu** (watchlista, mediana rynkowa z ≥2
   sklepów albo ≥3 oferty na Vinted) — inaczej -80% na koszulce
   bramkarskiej czy trykocie zapaśniczym to nie okazja, tylko wyprzedaż
   martwego towaru. To poprawiono po teście na żywo 9.12.2026 (patrz niżej).
3. **Za mało stron.** V3 używa uniwersalnego connectora Shopify
   (`/products.json` — ten sam format w setkach sklepów) zamiast ręcznych
   scraperów HTML do każdego sklepu. 25 sklepów Shopify czyta od razu
   kolekcję wyprzedażową (`/collections/<sale>/products.json`), a nie cały
   katalog. Sklepy HTML: JSON-LD, Shopware, Magento 2 i parsery kart
   produktów dla platform IdoSell, Shoper i PrestaShop oraz własnych
   szablonów Sportano, R-GOL, Selectshop, Basketzone i Outlet46
   (`scanner/connectors/cards.py`, testy na wycinkach prawdziwych stron
   w `tests/fixtures/`).
4. **Dzieci, akcesoria, stroje drużynowe.** Blacklista tytułów w
   `config/rules.yaml`, porównywana bez ogonków i wielkości liter:
   podciągi (`blacklist_substrings`, np. „dziec”), całe słowa
   (`blacklist_words`, np. „cap” nie łapie „capri”) i wyjątki
   (`blacklist_exceptions`, np. „Baby Milo” to postać BAPE, nie rozmiar
   dziecięcy). Oferta z samymi rozmiarami dziecięcymi też odpada.
5. **Watchlista popularnych modeli** (`config/models.yaml`, 41 modeli:
   26 butów i 15 ubrań): Air Force 1, Dunk Low, Jordan 1, Samba, Campus,
   Gazelle, New Balance 550/530/2002R/9060, Air Max 90, Superstar, Suede,
   Gel-1130, XT-6, bluzy Nike Club, Essentials, kurtka TNF Nuptse,
   Carhartt Detroit i inne. Słowo kluczowe `a+b` = tytuł musi mieć oba
   słowa, `re:` = wyrażenie regularne. But z watchlisty zawsze liczy się
   jako buty (limit 200 zł), nawet gdy sklep wpisał inną kategorię.

## Skanowanie setek stron

Co godzinę wszystkie 80 sklepów w jednym przebiegu: 8 sklepów naraz
(`fetch_workers`), ale sklepy z tej samej domeny zawsze po kolei,
z odstępem `min_interval_seconds`. Po 401/403/429 sklep ma cooldown 12 h.
Test 9.12.2026: 80 sklepów w 33 s (73 z ofertami, 7 pustych, 0 błędów,
0 blokad). Wcześniej skan szedł partiami (`--batch 0/1 --batches 2`)
i jeden sklep był sprawdzany co 2 godziny; opcja `--batches` nadal działa.

Lista sklepów rosła w dwóch krokach 9.12.2026: baza v2 to 83 sklepy,
rozbudowa o zweryfikowane na żywo sklepy Shopify (520 przetestowanych
domen, pełny raport: `docs/shop-expansion-2026-12-09.md`) dała 137,
a rozszerzenie FX o CAD/AUD/HKD/MYR/PHP/SGD (+TWD tylko fallback,
NBP go nie publikuje) i dodatkowe weryfikacje dały **149 sklepów
(111 Shopify + 38 HTML)**. Pula realnych, działających z IP serwerowni
sklepów jest wyczerpana — największe butiki UE (Footshop, BSTN, Solebox,
43einhalb, Titolo, Hanon, SVD itd.) blokują IP serwerowni. To kandydaci
do przebiegu lokalnego z polskiego IP, nie do chmury.

## Testy na żywo (uczciwie, z liczbami)

**Test 1 — 12 sklepów (szkielet v3):** 201 ofert → 11 deali.

**Test 2 — 50 sklepów, chmura, dry-run, 9.12.2026, 14:36 UTC:**
48 sklepów OK, 2 zablokowane (R-GOL buty, Skalnik — cooldown 12 h),
761 ofert → 128 kandydatów → **9 deali**, 117 odrzuconych jako
niezweryfikowane. Vinted w chmurze wzbogacił tylko 3 kandydatów
(Samba 205,38 zł / 96 ofert, Predator Sala 137 zł / 96, Nike Vapor
49 zł / 1 oferta). Wniosek: **8 z 9 deali to były fałszywe „błędy
cenowe” -80-88%** na koszulkach bramkarskich, trykotach zapaśniczych
i spodenkach drużynowych z PickSport/SportSpar — towar bez popytu.
Jedyne sensowne: adidas Sambae W na Asphaltgold (-70,6%, watchlista,
mediana Vinted 205,38 zł, koszt 147,39 zł — zysk 37,50 zł, poniżej
progu 50 zł, więc jako MEGA_DEAL do sprawdzenia, nie VERIFIED).
Dlatego błąd cenowy od tego dnia wymaga też sygnału popytu
(watchlista, rynek ≥2 sklepów albo Vinted ≥3 oferty) — patrz punkt 2
wyżej. **Powtórka tego samego przebiegu po poprawce (14:43 UTC):
47 sklepów OK, 3 zablokowane (R-GOL odzież i buty, Skalnik), 761 ofert
→ 128 kandydatów → 1 deal** (ta sama Sambae, mediana Vinted 210,45 zł
— zysk 42 zł, poniżej progu, więc MEGA_DEAL, nie VERIFIED) i 126
odrzuconych. Czyli filtr działa tak jak miał: zero śmieci, 1 sensowna
oferta na 50 sklepów przy zimnym starcie.

**Uwaga o tempie:** 9 deali z 50 sklepów to efekt „zimnego startu”
(cały zaległy asortyment naraz). W trybie ciągłym, z dedupem 7 dni,
nowych deali będzie mniej — realną miarą jest tydzień ciągłych
przebiegów, nie jeden test. Tego nie da się przyspieszyć w 5 minut.

**Vinted z chmury (ten sam dzień, test bezpośredni):** Air Force 1
mediana 168,75 zł, Samba 150 zł — katalog HTML odpowiada z tego IP,
ale po naprawie zapytań (wcześniej skaner pytał po wewnętrznym SKU
sklepu, który na Vinted nie istnieje — to był główny powód, dla
którego „Vinted w chmurze nie działał”). IP GitHub Actions może
nadal blokować — tego nie da się zweryfikować stąd, tylko żywym
przebiegiem w Actions.

**Aktualizacja 9.12.2026 wieczorem:** zgodnie z zasadą „Vinted TYLKO
lokalnie” chmura w ogóle nie pyta już Vinted (wcześniej robiła do 20
zapytań i raz wysłała alert „zweryfikowany” z chmury). Chmura wysyła
tylko błędy cenowe ≥80% i mega okazje ≥60% — reguła „mediana z ≥3
sklepów” (MARKET) działa już tylko lokalnie, gdy Vinted nie odpowie.

**Testy jednostkowe:** 92/92 przechodzi (`python -m unittest discover
-s tests`, stan 9.12.2026). Sprawdzają m.in.: filtr popytu dla błędu
cenowego, kursy walut, blacklistę i watchlistę na prawdziwym configu,
parsery kart produktów na wycinkach 10 prawdziwych stron sklepów
(`tests/fixtures/`), zapytania i medianę Vinted (rodzaj rzeczy, ceny
z twardą spacją jak „1 234,00 zł”), limit butów 30% i limit na sklep, dedup 7 dni,
listę aktywnych ofert na stronie, czas polski (także bez bazy stref
czasowych na Windows) i to, że strona nie wpuści HTML-a z tytułu oferty.

## Jak odpalić

```bash
pip install -r requirements.txt   # tylko PyYAML
python -m scanner --mode cloud --dry-run --max-stores 5   # test chmurowy
python -m scanner --offline --site site                    # demo strony bez sieci
python -m unittest discover -s tests
```

Lokalnie (Windows, po włączeniu komputera na kilka minut):

```
scripts\run_local.bat
```

albo: `python scripts/run_local.py --once`. Ten sam kod, sklepy z
`stores.yaml` + `stores_local.yaml`, Vinted włączony. Potem komputer można wyłączyć.

## Strona

`site/index.html` + `site/style.css` generują się z wyników skanu
(`scanner/sitegen.py`). Prywatna, statyczna, bez serwera — gotowa na
GitHub Pages. Wygląd: jak prawdziwy serwis resale — biała strona,
systemowa czcionka, gęsta lista ofert jak na Vinted, jeden akcent
(ciemna zieleń na zysk), bez gradientów, bez hero, bez ozdobników.

Marka publiczna: **Perełki — Radar Okazji** (bez wersji). „v3” nie
występuje nigdzie na publicznym froncie — ani w tytule, nagłówku,
stopce, ani w meta. W kodzie i repo nazwa v3 może zostać.

Co jest na stronie (od 9.12.2026, wersja wizytówka dla firm):
- Nagłówek z nawigacją: Oferty, Sklepy, Jak to działa, O nas,
  Dla sklepów, Kontakt. Pod nim tylko krótki opis, co to jest — bez sloganu:
  skaner przecen do odsprzedaży na Vinted, co godzinę N sklepów z Polski
  i Europy (liczba z configu), błędy cenowe od 80% i mega okazje od 60%
  do sprawdzenia na Vinted, a oferty zweryfikowane na Vinted z zyskiem
  min. 50 zł po wysyłce i opłatach.
- Statystyki liczone z danych, nie wymyślone: liczba aktywnych sklepów
  na liście, liczba ofert, średnia zniżka, najlepszy zysk.
- Wyróżnione oferty: top 3 wg zysku po kosztach, większe karty ze
  zdjęciem, zyskiem i medianą Vinted.
- Wszystkie oferty z filtrami: szukaj po nazwie/modelu, marka,
  kategoria, min. zysk, tylko zweryfikowane Vinted, sortowanie
  (zysk / zniżka / cena / najnowsze). Licznik „Pokazano X z Y ofert”.
  To lista **aktywnych** ofert, a nie tylko nowych alertów z ostatniej
  godziny: oferta zostaje, dopóki sklep ją pokazuje w tej cenie (z datą
  „od kiedy”), znika od razu, gdy sklep sprawdzony w przebiegu już jej nie
  ma, a gdy sklep chwilowo nie odpowiada — najpóźniej po 48 h
  (`active_max_age_hours`). Czas na stronie jest polski.
- Jak weryfikujemy oferty: 3 kroki prostymi słowami (cena w sklepie,
  porównanie z innymi sklepami, mediana Vinted lokalnie + filtr
  popytu min. 3 oferty). Plus uczciwa notka, że Vinted w chmurze
  nie działa pewnie, więc alerty chmurowe to tylko błędy cenowe /
  mega okazje oznaczone „sprawdź przed kupnem”. Bez marketingowego bełkotu.
- Sklepy, które skanujemy: siatka z prawdziwymi nazwami z
  `config/stores.yaml` i `config/stores_local.yaml`. Z wyszukiwarką sklepów.
  Lista jest generowana z configu, nie dopisywana ręcznie. Sklepy
  chwilowo niedostępne (Supersklep i Warsaw Sneaker Store, 403 nawet
  z polskiego IP) są wypisane z nazwy z wyjaśnieniem, a sklepy
  „tylko lokalnie” działają tylko z polskiego IP.
- O nas: kim jesteśmy (niezależny projekt jednej osoby, automatyczny
  skaner), dla kogo (resellerzy na Vinted), bez wymyślonej historii
  firmy, dat założenia ani zespołu.
- Dla sklepów / współpraca: co zyskuje sklep, którego wyprzedaże
  trafiają na listę (ruch od osób kupujących do resellu, nie
  przypadkowe kliknięcia), informacja o linkach afiliacyjnych,
  możliwość zgłoszenia sklepu do listy (bezpłatnie) i kontakt
  z zmiennej `PERELKI_CONTACT_EMAIL` (bez niej: „adres kontaktowy wkrótce”).
- Kontakt: ten sam adres mailowy + informacja, że alerty idą do grupy na
  Telegramie (z linkiem, gdy jest ustawiona zmienna `PERELKI_TELEGRAM_URL`).
- Prywatność i afiliacja: krótkie, uczciwe sekcje po polsku —
  strona statyczna, praktycznie żadnych danych nie zbieramy
  (bez kont, formularzy, ciasteczek i analityki), linki afiliacyjne
  oznaczane, ceny mogą się zmienić, znaki towarowe należą do
  właścicieli. Stopka zawiera też ujawnienie afiliacyjne, datę
  ostatniej aktualizacji i nawigację do wszystkich sekcji.

Afiliacja: link „Kup w sklepie” idzie tylko przez `affiliate_url()`
w `sitegen.py`, flaga `AFFILIATE_ENABLED = False`. Na razie linki są
zwykłe, bez `rel="sponsored"`. Po podpisaniu umów wystarczy ustawić
`True` i dopisać podmianę w jednym miejscu — wtedy linki dostaną
`rel="sponsored nofollow"`, a stopka już zawiera ujawnienie.
Demo (`data/demo_deals.json`, 2 oferty) jest wyraźnie oznaczone
jako demo („DEMO — dane demonstracyjne”); nie wymyślamy fałszywych
ofert jako prawdziwych.

### Do podmiany przed publikacją

- **Mail kontaktowy** — ustaw zmienną `PERELKI_CONTACT_EMAIL`
  (w repo: Settings → Secrets and variables → Actions → Variables).
  Bez niej strona pisze „adres kontaktowy wkrótce” zamiast zmyślonego adresu.
- **Domena** — strona nie zakłada żadnej domeny; po wyborze domeny
  trzeba ją dopisać w README i w linkach (np. GitHub Pages).
- **Afiliacja** — dopiero po podpisaniu umów: `AFFILIATE_ENABLED = True`
  i podmiana w `affiliate_url()` w `sitegen.py`. Bez tego linki są zwykłe.
- **Link do grupy Telegram** — alerty już idą do grupy. Żeby strona
  pokazała link do niej, ustaw zmienną `PERELKI_TELEGRAM_URL`
  (`https://t.me/...`) tak samo jak mail kontaktowy.
- **Dane demo** — przed publikacją strona ma być wygenerowana z
  prawdziwego przebiegu skanera, nie z `data/demo_deals.json`.

## Telegram — alerty do grupy (włączony 9.12.2026)

- **Chmura:** workflow przekazuje sekrety repo `TELEGRAM_BOT_TOKEN` i
  `TELEGRAM_CHAT_ID` (te same co w poprzedniej wersji skanera). Każdy nowy
  deal (dedup 7 dni) idzie do grupy. Test bez skanu: Actions → „Perelki v3 -
  skan” → Run workflow → zaznacz „Wyslij tylko wiadomosc testowa”.
- **Lokalnie:** plik `.env` w katalogu projektu (jest w `.gitignore`):
  ```
  TELEGRAM_BOT_TOKEN=...
  TELEGRAM_CHAT_ID=...
  ```
  Bez niego lokalny skan działa, tylko nic nie wysyła (pisze to na starcie).
- **Błąd wysyłki nie jest cichy:** alert, który nie doszedł, wraca do kolejki
  (spróbuje za godzinę), a przebieg w Actions kończy się na czerwono z
  opisem błędu z Telegrama.
- Link do grupy na stronie: zmienna repo `PERELKI_TELEGRAM_URL`
  (np. `https://t.me/...`). Bez niej strona pisze tylko, że alerty idą na
  Telegram.

## Strona (GitHub Pages)

Workflow po każdym skanie publikuje katalog `site/` na GitHub Pages
(źródło: „GitHub Actions”, bo Pages z gałęzi umie tylko `/` albo `/docs`).

## Konfiguracja (`config/`)

- `rules.yaml` — progi (zatwierdzone przez Oskara, nie zmieniać bez jego
  zgody) i ustawienia skanu: `min_candidate_discount_pct` (kandydat od
  -20%), `fetch_workers` (ile sklepów naraz), `active_max_age_hours`
  (jak długo oferta bez potwierdzenia zostaje na stronie), blacklista
  (`blacklist_substrings`, `blacklist_words`, `blacklist_exceptions`).
  Gdy filtr odrzuca dobrą rzecz, dopisz frazę do `blacklist_exceptions`
  zamiast kasować słowo z listy.
- `models.yaml` — watchlista: `name`, `category` (`footwear`/`apparel`),
  `brands`, `keywords` (`a+b` = oba słowa, `re:` = regex).
- `stores.yaml` — sklepy chmury i lokalne (80 włączonych, tylko PLN/EUR/DKK/SEK/NOK).
  `stores_local.yaml` — dodatkowe sklepy tylko z polskiego IP.

## Co jeszcze do zrobienia

- **Test lokalny u Oskara (najważniejszy):** `scripts/run_local.bat --once`
  na polskim IP — te same 80 sklepów + Vinted z realną medianą. Tylko ten
  przebieg daje alerty VERIFIED. Bez pliku `.env` z tokenem lokalny skan
  nic nie wysyła na Telegram.
- **Tydzień ciągłych przebiegów** (GitHub co godzinę + lokalnie raz
  dziennie) i policzenie, ile NOWYCH deali wpada dziennie po dedupie.
  Dopiero to pokaże, czy cel „1 realna oferta na kilka dni” jest spełniony.
- Feedy Google Merchant / Awin (szablon w v2, wymaga kluczy afiliacyjnych).
- Supersklep i Warsaw Sneaker Store — ponowny test, jak zmienią blokady.
- Zablokowane butiki UE (Footshop, BSTN, Solebox itd.) — kandydaci do
  jednorazowego przebiegu lokalnego z polskiego IP, nie do chmury.

## Znane ograniczenia (uczciwie)

- Vinted w chmurze działa niestabilnie — nie obiecujemy, że działa.
  Po naprawie zapytań (marka + tytuł zamiast SKU) katalog odpowiada
  z tego IP, ale IP GitHub Actions może nadal blokować.
- Zniżki w outletach są liczone od zawyżonych cen „statt” — alert
  PRICE_ERROR to sygnał „sprawdź”, nie gwarancja błędu. Od 9.12.2026
  wymaga też sygnału popytu.
- HTML parser obsługuje JSON-LD, Shopware, Magento 2 (np. 8a.pl), karty
  IdoSell, Shoper, PrestaShop i kilka własnych szablonów (patrz wyżej) i czyta
  kolejne strony (do `max_pages`) po `rel="next"` albo przycisku „Następne”.
  Sklepy bez żadnego z tych formatów dadzą 0 ofert zamiast zgadywanych cen
  i pokażą się jako `empty` w raporcie sklepów. Ceny „z kodem rabatowym”
  są pomijane — liczy się cena, którą widać bez kodu.
- Część sklepów nie pokazuje starej ceny na liście (Desportivo, ATAF,
  Sportroom, Sporttiw) — ich oferty nie mają zniżki, więc nie będą alertem.
- Outlet46 liczy zniżki od UVP (cena katalogowa producenta), więc -80%
  tam bywa zwykłą ceną outletową. Takie alerty z chmury mają dopisek
  „sprawdź Vinted przed kupnem” i link do wyszukiwania na Vinted.
- Strona pokazuje tylko sklepy z Polski i Europy; wyłączone sklepy z USA/UK/Azji
  są pominięte.
- Baza stanu chmury (dedup 7 dni, cooldowny) jest w cache GitHub Actions,
  nie w repo. Cache nieużywany przez 7 dni GitHub kasuje — wtedy dedup
  zaczyna od zera.
- Skaner nie kupuje za Ciebie — decyzja i płatność zawsze Twoja.
- Stan na 9.12.2026: 149 sklepów w configu, włączone tylko 80 z Polski i Europy (PLN/EUR/DKK/SEK/NOK). 69 sklepów spoza Europy (USA/UK/Azja) wyłączonych decyzją Oskara z 9.12.2026, bo droga wysyłka i cło zjadały zysk.
  Pula działających z IP serwerowni jest wyczerpana; kolejne sklepy
  wymagają polskiego IP (lokalnie) albo nowych platform.

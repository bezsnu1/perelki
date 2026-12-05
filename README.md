# Perełki – skaner okazji pod resell na Vinted

> Dodatkowo w repo działa skaner elektroniki – patrz sekcja **Elektronika** na końcu.

Działa w całości za darmo w GitHub Actions. Jedno uruchomienie trwa ~5,5 h i skanuje co 15 min, na końcu samo startuje następne (zapas: harmonogram co 2 h). Alerty trafiają na Telegram.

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
Skaner nie wie, czy sklep dowozi do Polski – to trzeba sprawdzić w koszyku.

## Weryfikacja ceny katalogowej
Skaner szuka tego samego modelu w innych sklepach (po kodzie producenta ze SKU/tytułu, np. `1326799-390`, `DD1391-100`, `IG1234`):
- ✅ **potwierdzona** – inne sklepy mają podobną cenę regularną → rabat jest prawdziwy; wystarczy rabat ≥60%,
- ❌ **zawyżona** – „było" jest >1,4× wyższe niż cena regularna gdzie indziej → oferta odrzucona,
- ℹ️ **niepotwierdzona** – modelu nie ma w innych sklepach (albo nie ma kodu) → potrzebny rabat ≥70% (`no_vinted_min_discount`).
Sklepy spoza UE nie są brane jako punkt odniesienia.

## Ubrania dziecięce
Produkty dziecięce są rozpoznawane po tytule/typie/tagach (kids, junior, boys, girls, dziecięce, GS/PS/TD…) i dla nich
filtr rozmiarów jest wyłączony (92, 128, „6-7 lat", 30 EU…). Alert ma ikonę 👶. Wyłączenie: `config.json → kids.enabled=false`.
Marki: wszystkie z listy `brands` (m.in. Nike, Adidas, Puma, Reima).

## Buty i ubrania
- **Buty** (wykrywane po tytule/typie/tagach): popularne modele z `config.json → shoes.popular_models` przechodzą normalne progi;
  pozostałe modele tylko przy ogromnej zniżce (`shoes.other_min_discount`, domyślnie 85%) lub nagłym spadku ceny (błąd cenowy).
- **Ubrania**: tylko do `clothes_max_price_pln` (domyślnie 300 zł) po obniżce – tanie oryginalne ciuchy schodzą lepiej na Vinted.

---

# Elektronika – skaner nowej, oryginalnej elektroniki (osobny bot-alert)

Drugi, niezależny skaner w tym samym repo: szuka **nowej, nieużywanej, oryginalnej** elektroniki popularnych marek
(myszki, klawiatury, słuchawki, pady, Kindle, Garmin, SSD/RAM) w cenie zakupu do 300 zł, którą da się odsprzedać z zyskiem
(domyślnie zysk ≥ 60 zł i ROI ≥ 40%). Działa w GitHub Actions za darmo, kod w `elektronika/`, konfiguracja w `config.json → electronics`.

**Dlaczego to samo repo, a nie nowe?** Skaner reużywa kod `scanner.py` (Telegram, sesja Vinted, pętla 15 min, zapis stanu,
dedupe), a Actions i sekrety są już gotowe. Osobne są: **czat Telegram**, workflow (`elektronika.yml`) i gałąź stanu (`state-elektronika`),
więc nic się nie miesza z ubraniami.

## Konfiguracja (jednorazowo, ok. 3 min)
1. W Telegramie utwórz **nową grupę** (np. „Elektronika"), dodaj do niej swojego bota (tego samego co dla ubrań albo nowego).
2. Napisz w grupie cokolwiek i sprawdź ID czatu: `TELEGRAM_BOT_TOKEN=... python -m elektronika --get-chat-id`
   (dla grupy jest ujemne, np. `-1001234567890`).
3. W repo: **Settings → Secrets and variables → Actions** dodaj:
   - `ELEKTRONIKA_TELEGRAM_CHAT_ID` – **wymagany** (bez niego skaner nic nie wyśle, a nie wyśle też na czat ubrań),
   - `ELEKTRONIKA_TELEGRAM_BOT_TOKEN` – opcjonalny (domyślnie używany jest istniejący `TELEGRAM_BOT_TOKEN`).
4. **Actions → Skan elektroniki → Run workflow**, zaznacz `test_telegram` – na nowym czacie powinna przyjść wiadomość testowa.
5. Uruchom bez `test_telegram`. Pętla: ~5,5 h na uruchomienie, skan co 15 min, samo odnawianie łańcucha, zapas co 2 h.

Lokalnie: `python -m elektronika --dry-run --no-save` (wypisuje alerty zamiast wysyłać).

## Jak to działa
1. **Źródła** (`elektronika/sources/`, jeden moduł na źródło, ujednolicony format oferty): Vinted (reużyta klasa `scanner.Vinted`),
   OLX, Allegro Lokalnie. Co skan każde źródło odpytuje o `queries_per_run` modeli (rotacja – najdawniej sprawdzane pierwsze),
   z losowymi opóźnieniami, backoffem przy 429/403/503 i sprawdzeniem `robots.txt`.
2. **Dopasowanie do whitelisty** (`electronics.models`): ignoruje wielkość liter, polskie znaki i separatory
   („g502” = „G 502” = „G-502”), wygrywa najdłuższe słowo kluczowe. `exclude` odrzuca pokrewne modele, `must_have` wymusza kontekst
   (np. „razer” dla Vipera, „1tb” dla SSD).
3. **Wykluczenia**: podróbki/blokady (`exclude_hard`: replika, kopia, fake, podróbka, iCloud, blokada…), uszkodzone (`exclude_damaged`:
   uszkodzony, na części, do naprawy, dryf…), akcesoria (`exclude_accessories`: etui, nauszniki, kabel… – ale „Sony XM4 + etui” przechodzi),
   frazy zaprzeczające („bez uszkodzeń”, „nie podróbka”) są ignorowane. Stan: tylko **nowy** (`condition.require_new`) – wg pola źródła
   lub słów w opisie; „używany” w opisie przeważa nad polem źródła.
4. **Wycena**: mediana aktywnych ofert **tego samego modelu** ze wszystkich źródeł (próbka cache'owana `valuation.cache_hours`),
   × `haircut` (0,9), tylko gdy próbka ≥ `min_sample` (5) po odrzuceniu skrajnych (poza 0,4–2,5 × mediana oraz płotki IQR).
   Porównujemy nowe z nowymi; gdy nowych jest za mało, próbka jest mieszana (alert to zaznacza). `ref_price_pln` ucina wycenę od góry
   (`ref_cap_factor`), gdyby próbka była zawyżona.
5. **Zysk** = wycena − (cena + opłata kupującego + wysyłka, `costs`) − `sell_costs_pln`; wymagany `min_profit_pln` i `min_roi`.
6. **Podejrzanie tanio** (cena > `suspicious_below` = 60% poniżej mediany): tylko alert cichy z ostrzeżeniem o oszustwie.
7. **Poziom alertu**: 🔴 głośny – zysk ≥ `loud_profit_pln` albo wysoka pewność (próbka ≥ `high_confidence_sample` tego samego stanu,
   stan „nowy” podany przez źródło, ROI ≥ `loud_high_confidence_roi`); 🔕 cichy – reszta, podejrzanie tanie i tryb naprawy.
   Alert: model, cena, wycena, zysk i ROI, link, zdjęcie, miasto/wysyłka, ocena sprzedawcy (gdy źródło ją podaje).
8. **Bez duplikatów**: stan na gałęzi `state-elektronika`; ta sama oferta wraca tylko po spadku ceny ≥ 10%.
9. **Raport dzienny** (po 6:00 UTC): liczba przeskanowanych ofert, lejek (ile przeszło każdy filtr), status źródeł, top 5 okazji dnia,
   ostrzeżenia o blokadach. Zablokowane źródło jest pomijane z rosnącym opóźnieniem (30 min × liczba blokad, maks. 6 h), skan się nie wywraca.

## Sklepy internetowe (skan co godzinę)
Obok giełd (co 15 min) skaner co `shops.interval_min` (60) minut przegląda **dużą liczbę sklepów** z `candidates_elektronika_pl.txt` i
`candidates_elektronika_eu.txt` (dopisuj domeny dowolnie; `.pl` z listy UE liczy się jako polski). Każda domena jest testowana **raz**
(czy ma `/products.json` – format Shopify); niedziałające i blokujące są pomijane i sprawdzane ponownie dopiero po `shops.retest_days`
(14 dni), więc długa lista nie spowalnia skanu. Działające sklepy skanuje równolegle `shops.workers` wątków, z opóźnieniami i `robots.txt`.
Produkt ze sklepu = nowy towar po cenie katalogowej; jest dopasowywany do whitelisty i wyceniany **medianą z giełd** (sam nie wchodzi
do próbki), więc alert pojawia się przy promocji/błędzie cenowym. Koszt wysyłki: `costs.sklep_pl` (15 zł) i `costs.sklep_eu` (45 zł);
sklepy spoza UE (GBP, CHF…) są pomijane. Raport dzienny pokazuje, ile sklepów działa, które zawodzą i jakie nowe wykryto.
**Uwaga:** większość dużych sklepów (x-kom, morele, mediaexpert, mediamarkt…) nie jest na Shopify – takie domeny odpadną przy teście
i do ich obsługi potrzebny byłby osobny parser; drony, foto, hi-fi czy B2B z listy nie przejdą filtra ceny/whitelisty, ale nic nie kosztują.

## Komendy Telegrama (na czacie elektroniki)
`/status` – stan i źródła · `/pauza` – wstrzymaj skanowanie · `/start` – wznów · `/modele` – lista modeli z limitem ceny.
Komendy są sprawdzane co `telegram.command_poll_seconds` (60 s) także między skanami; reagują tylko na wiadomości z czatu elektroniki.

## Jak dodać model
Dopisz wpis do `electronics.models` w `config.json`:
```json
{"id": "logitech-g203", "name": "Logitech G203", "category": "myszki", "brand": "Logitech",
 "query": "logitech g203", "keywords": ["logitech g203", "g203", "g 203"],
 "ref_price_pln": 90, "max_buy_pln": 60,
 "exclude": ["g203 lightsync mini"], "must_have": [["logitech", "mysz", "myszka"]],
 "repair": {"issues": [{"label": "klikający przycisk", "keywords": ["klika", "dwuklik"], "cost_pln": 30}]}}
```
`query` to fraza wpisywana w wyszukiwarkę źródeł; `keywords` – warianty pisowni w tytule; `exclude` – słowa wykluczające pokrewny model;
`must_have` – lista grup, z każdej grupy musi wystąpić co najmniej jedno słowo; `repair` – opcjonalne objawy do trybu naprawy.
Nowy model sprawdza `python -I -m unittest discover -s tests` (dodaj przypadek do `tests/test_elektronika.py`).

## Jak dostroić progi
- Za mało alertów: obniż `min_profit_pln`/`min_roi`, podnieś `max_buy_pln` modeli, zmniejsz `valuation.min_sample` (kosztem pewności).
  Zobacz **lejek** w raporcie dziennym: pokazuje, na którym filtrze odpada najwięcej (np. `brak_probki_5_ofert` → za mało ofert modelu,
  `stan_nie_nowy` → źródła rzadko oznaczają „nowy”).
- Za dużo szumu: podnieś `loud_profit_pln`, `min_roi`, dopisz słowa do `exclude_accessories`/`exclude_hard`.
- `ref_price_pln` i `max_buy_pln` w startowej liście to **moje szacunki** – po kilku dniach popraw je według realnych cen (lejek i alerty pokażą, gdzie wycena jest zawyżona/zaniżona).
- **Tryb „do naprawy”**: `repair_mode.enabled = true`. Oferty niesprawne z objawem z `repair.issues` modelu (dryf w padach, klikający przycisk
  w myszkach, brak nauszników w słuchawkach), z ceną ≤ `max_price_ratio` (50%) mediany; koszt naprawy z configu jest odejmowany od zysku
  i pokazany w alercie. Alerty z trybu naprawy są zawsze ciche (`repair_mode.alert_loud`).
- Limity zapytań: `sources.*.queries_per_run`, `http.delay_min_s/delay_max_s`, `http.max_retries`, `http.block_after`.

## Ograniczenia i ryzyka
- **Podróbki i oszustwa**: filtry słów kluczowych nie wykryją podróbki opisanej jako oryginał ani oszusta. Alert „podejrzanie tanio” jest
  ostrzeżeniem, nie gwarancją. Sprawdzaj zdjęcia (numer seryjny, opakowanie), płać przez ochronę platformy (Vinted, OLX Dostawa), nie przelewem poza nią.
- **Dostępność źródeł nie jest gwarantowana**: Vinted i OLX nie udostępniają oficjalnego publicznego API wyszukiwania; używamy tych samych
  zapytań co ich strony. Format odpowiedzi może się zmienić, a regulamin serwisów może ograniczać automatyczne pobieranie – korzystasz na własną
  odpowiedzialność. Allegro Lokalnie nie ma API i może stosować ochronę przed botami; parser HTML jest „best effort”.
  Skaner **niczego nie omija**: przy 403/429 robi backoff i pomija źródło, przy zakazie w `robots.txt` je wyłącza (`http.respect_robots`),
  a raport dzienny ostrzega.
- **Stan „nowy”** zależy od uczciwości sprzedawcy; wiele ofert nie podaje stanu (wtedy odrzucamy – `condition.unknown_policy`).
- **Wycena to mediana cen ofertowych, nie sprzedaży** – realnie schodzi się niżej; stąd haircut 0,9 i wymagany zapas zysku. Zysk nie uwzględnia
  ewentualnych zwrotów, prowizji platform sprzedażowych (tu 0 zł na Vinted/OLX) ani podatku.
- Aktywne oferty z lat ubiegłych/modele wycofane (G Pro Wireless, WH-1000XM3) mają cienki rynek „nowych” – próbka może być mieszana.
- Zakup i wysyłka pozostają ręczne; skaner tylko powiadamia.

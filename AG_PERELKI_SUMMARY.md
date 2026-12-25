# Raport scalenia, audytu i utwardzenia — `ag-merge-and-hardening`

Gałąź robocza: `ag-merge-and-hardening` (utworzona z `origin/wip-sync` @ `ff98d36`, bezpiecznie scalona z `origin/main` @ `9890c62`).
Repozytorium jest **PUBLICZNE** — zweryfikowano brak kluczy, tokenów i danych prywatnych we wszystkich zmianach.

---

## 1. Bezpieczne scalenie `origin/wip-sync` z `origin/main`

### Analiza rozbieżności (merge-base `80cb7be`)
- `origin/wip-sync` (`ff98d36`) zawierał wyłącznie aktualizację `data/lens_live.json` (405 rekordów) i `data/store_prices.json` (436 rekordów) identyczną ze stanem `f7d01ce` na `origin/main` — **zero** rozbieżności w plikach kodu względem `origin/main`.
- `origin/main` otrzymał od punktu rozwidlenia `80cb7be` **11 nowszych automatycznych commitów skanów** (do `9890c62`), obejmujących:
  - `data/feeds7/server-fast.json` (nowszy `stamp: 1798160095`, 240 ofert, 5 usuniętych),
  - `data/feeds7/server-full.json` (nowszy `stamp: 1798159158`, 852 ofert, 10 usuniętych),
  - `data/lens_live.json` (2 nowsze rekordy z `f8c65d6`),
  - `data/store_prices.json` (+7 nowych adresów URL i 45 odświeżonych rekordów z `060c147`).

### Deterministyczne scalenie i weryfikacja integralności
Dodano deterministyczny skrypt [`scripts/merge_data_json.py`](scripts/merge_data_json.py) łączący pliki JSON po kluczach i timestampach (`--git-resolve`, `--verify`, tryb ręczny `--kind lens|stores|feed`):
- `data/lens_live.json`: `ours=405`, `theirs=405`, `both_same=403`, `both_merged=2` (`picked_theirs=2`), **`merged=405`**, utraconych kluczy: **0**.
- `data/store_prices.json`: `ours=436`, `theirs=443`, `only_theirs=7`, `both_same=391`, `both_merged=45` (`picked_theirs=45`), **`merged=443`**, utraconych kluczy: **0**.
- Zweryfikowano programowo: `set(merged) == set(wip-sync) | set(origin/main)`, wszystkie timestampy (`stamp`, `code_try`, `lens_try`, `at`) są monotoniczne (`>= max(wip, main)`), brak wartości `NaN`/`Inf`, poprawne schematy wszystkich 6 plików danych (`lens_live.json`, `store_prices.json`, `feeds7/*.json`).

---

## 2. Naprawa filtra adidasa i pełny audyt regexów, marek, SKU, cen i łączenia 3 maszyn

### A. Ekstraktory Google Lens i Google Search (`scripts/lens_extractor.js`, `scripts/code_extractor.js`)

| Obszar | Znalezione ryzyko (FP / FN) | Zastosowana poprawka |
|---|---|---|
| **adidas Z.N.E. (FP/FN)** | Wzorzec `z\.?n\.?e` (a nawet `\bz\.?\s?n\.?\s?e\b` w JS) miał dwie pułapki: brak granic łapał polskie przymiotniki na `-zne` (*antyelektrostatyczne*, *klasyczne*, *elastyczne*, *termiczne*), a w JS `\b` traktuje polskie znaki diakrytyczne jako `\W` (ryzyko dla *półzne*, *zneł*), opcjonalne `\s?` przepuszczało `z ne`/`zn e`, brak myślnika gubił URL `z-n-e`, a `tiro\b` bez lewej granicy łapało *retiro*/*stiro*. Dodatkowo gołe `originals` łapało *Jack & Jones Originals* / *Clarks Originals*. | Granice literowe uwzględniające polskie i niemieckie znaki `(?<![a-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])...(?![...])` (zgodne jednocześnie z JS i Python `re.I \| re.A`), ścisły wzorzec `(?:zne\|z\.n\.e\.?\|z[\s-]n[\s-]e)`, usunięte gołe `originals`, pełne granice na `adidas`, `tiro`, `terrex`, `firebird`, `beckenbauer`, `adicolor`, `trefoil`. |
| **Nike / Jordan / inne marki (FP/FN)** | `nike` bez granic łapało polskie *tunike*, *technike*, *mechanike*; `nsw\b` bez lewej granicy łapało *unsw*; `dri-?fit` gubiło `Dri FIT` ze spacją; `tech\s*fleece`/`air\s*max` gubiły myślniki w URL; `jordan` zawierało gołe `nike` (tanie bluzy Nike Club Fleece zaniżały medianę Jordana) i łapało *Jordania*; fallback `brandRx` bez granic łapał *evans* (Vans), *elegant* (Gant), *filament* (Fila) i gubił `Levi's`/`The North Face`/`Carhartt WIP` w URL. Ponadto `brandRx.test(href)` i `noiseRx.test(href)` skanowały losowy parametr `?srsltid=...`! | Pełne granice literowe dla wszystkich marek, `dri[\s_-]?fit`, `tech[\s-]*fleece`, `air[\s-]*max`, `air[\s-]*force`, dedykowane aliasy dla `Jordan` (`jordan\|jumpman\|nike m j\|nike w j\|aj1..`), aliasy dla 12 dodatkowych marek (m.in. `Levi's`, `The North Face`, `Carhartt WIP`, `New Balance`, `Under Armour`, `Ralph Lauren`), testowanie URL wyłącznie na `host + decoded pathname` (po odcięciu `?srsltid`, `utm_*`, `gclid`, `fbclid`). |
| **Polskie znaki w `garmentRejectMap` (FN)** | W JS `/\bbluz[ayę]\b/` **nigdy** nie dopasowywało słowa *„bluzę”* (bo `ę` to `\W` przed spacją `\W` → brak `\b`!). Brakowało też `sweatshirt`/`spodenki`/`legginsy` w filtrze `tee`, `koszulka`/`sweatshirt`/`legginsy` w `shorts` oraz niemieckich nazw (`jacke`, `hose`, `schuh`, `socken`). | Zastąpiono `\b` polsko/niemiecko-bezpiecznym `wb(...)`, rozszerzono odmiany `bluz(?:a\|y\|e\|ę\|ą\|ie\|o)?`, `sp[oó]dnic...`, `klap(?:k...\|ek)`, uzupełniono krzyżowe wykluczenia dla `tee`/`shorts` oraz słownictwo DE. |
| **`noiseRx` i polskie komunikaty Google (FP/FN)** | Gołe `temu` wycinało z Google wyniki zawierające polską datę (*„3 dni temu”*, *„2 godz. temu”*) oraz słowo *„systemu”*; `pepper` i `mango` wycinały kolory *Red Pepper* / *Bright Mango*; `house` wycinało *House of Tiro*; `1[0-7]\d cm` wycinało wzrost dorosłego modela (*„178 cm”*); brak form ASCII w `noiseRx` przepuszczał linki `/bluza-chlopieca-nike`. | Rozdzielono `noiseRx` (tytuły/URL — dopisano formy ASCII `chlopiec`, `dziewczec`, `mlodziez`, `uzywan`, `kinder`, `youth`; `cm` ograniczone do dziecięcego `80..164 cm`) i `storeNoiseRx` (`temu`, `pepper`, `house`, `mango`, `reserved` sprawdzane jako nazwa sklepu). Zsynchronizowano `badHostRx`/`badHost` z `match7.SECOND_HAND_RE`. |
| **Wykluczanie własnego sklepu `srcDom` (FP/FN)** | `srcClean` usuwało tylko `www.` i używało `srcClean.includes(host.split('.')[0])` oraz `store.includes(srcClean.split('.')[0])`. Dla `srcDom = "sklep.sizeer.com"` wycinało każdy sklep ze słowem *„Sklep”* (*Sklep Martes*, *Supersklep*), a **nie** wycinało *„Sizeer”* ani siostrzanego *„50style.pl”*! Dla `en.afew-store.com` prefiks `"en"` wycinał *Eastend* i *Ceneo*. | Normalizacja domen (`www\|en\|eu\|shop\|sklep\|m.`), mapa `sameSellerMap` (`sizeer.com` ↔ `50style.pl`, `sportspar.de` ↔ `sportrabat.pl`, `boozt.com` ↔ `booztlet.com`) i precyzyjne dopasowanie nazwy sprzedawcy. |
| **`trustedRx` (FP/FN)** | `8a`, `prm`, `asos`, `levi`, `nike` bez granic oznaczały losowe domeny (`shop8abc.pl`, `pasos.pl`, `televisions.pl`) jako zaufane; `about you` ze spacją nie łapało hosta `aboutyou.pl`. | Granice słów dla wszystkich sklepów w `trustedRx`, `about\s*you`, `r-?gol`, `11\s*teamsports`. |
| **Parsowanie cen (FP/FN — krytyczny!)** | W `lens_extractor.js` regex `(\d[\d\s\u00a0]*(?:[,.]\d{2})?)\s*zł` oraz w `code_extractor.js` spłaszczenie `\u00a0` przed `priceIn` powodowały sklejanie numeru modelu z ceną: **`"Jordan 1 399,00 zł"` → `1399 zł`**, **`"Air Force 1 299,00 zł"` → `1299 zł`**, **`"Air Max 90 349,00 zł"` → `90349` (odrzucone = `0`)**! Ponadto brakowało obsługi `249,00 PLN` (sufiks), `lens_extractor.js` brał pierwszą (często przekreśloną) cenę zamiast najniższej bieżącej, a okno `oldPrice` w `code_extractor.js` (26 znaków) ucinało *„Najniższa cena z 30 dni przed obniżką:”* i *„Bezpłatna dostawa przy zamówieniu od 200 zł”*. | Ścisłe grupowanie tysięcy z zachowaniem `\u00a0`/`\u202f`, strażnik przed sklejaniem numeru modelu (`Jordan 1`, `Air Force 1`, `Air Max 90`, `Tiro 24` itd.), okno `oldPrice` rozszerzone do 48 znaków (dzielone na granicach `zł`/`PLN`), obsługa `zł` i `PLN` (prefiks + sufiks), wybór najniższej bieżącej ceny. |
| **Dopasowywanie SKU i głosowanie (FP/FN)** | `hasOwnCode` używało `.replace(/[^A-Z0-9]/g, '').includes(ownCode)` — np. kod Champion `220726` dopasowywał się wewnątrz ID produktu Modivo `0000302207269`, a `CW2288-111` łapał `CW2288-1110`. W głosowaniu `lens_extractor.js` ignorował prawdziwe kody adidas `INxxxx` (np. realne `IN8145` w feedach!), łapał kody sezonów `SS2025`/`FW2025` i 6-cyfrowe numery Champion na stronach Nike/adidas. | Regexp z granicami kodu (jak `match7.own_code_rx`, dopuszcza sufiks rozmiaru np. `JW4751XL`, odrzuca nadmiarowe cyfry i doklejone znaki), głosowanie SKU per marka (z `432943-101` dla Nike i `B75806`/`IN8145` dla adidas), filtr kodów sezonów/krajów (`SS2025`, `FW2026`, `EU2025`, `PL1234`) bez blokowania `INxxxx`. |

### B. Filtry marek/modeli, odzieży i SKU w Pythonie (`scanner/`, `scripts/lens_store_checker.py`)

| Plik | Wykryty problem | Naprawa |
|---|---|---|
| `scanner/value7.py` | 1) `CODES['Nike']` (`\d{6}[- ]?\d{3}`) i `CODES["Levi's"]` (`\d{5}[- ]?\d{4}`) łapały gołe 9-cyfrowe ID z URL-i sklepów (np. Boozt `230689779`) jako kod producenta! 2) `codes()` przepuszczało kody sezonów (`SS2025`, `FW2026`, `EU2025`). 3) `HYPE_SUBLINE_RE` zawierało `z\.?n\.?e` i `xt-?6`, ale jest uruchamiane na `M.norm(title)` (gdzie kropki/myślniki stają się spacjami → **`z n e`** i **`xt 6`** **nigdy** nie trafiały!). 4) `MODEL_WHITELIST` dla Jordana miał `essential` zamiast `essentials?` (gubił *Jordan Essentials*!). 5) `GARMENT_RULES` sprawdzało `tee` (`top`, `polo`) **przed** `hoodie` — w produkcji realne bluzy *„Bluza damska adidas Adicolor Classics Track Top”* i *„Champion Reverse Weave track top”* wpadały jako **`tee`** (T-shirt!), *„Polo Ralph Lauren Hoodie”* wpadało jako **`tee`**, a angielskie *„Sweater”* (np. *Ralph Lauren Cable Knit Sweater*) wpadało jako **`other`**! | 1) Wymagany separator `[- ]` dla w pełni cyfrowych kodów Nike (`\d{6}[- ]\d{3}`) i Levi's (`\d{5}[- ]\d{4}`). 2) Filtr `_FALSE_CODE_RE` odrzuca sezony i prefiksy krajów/rozmiarów (bez ruszania `IN8145`/`IT2749`/`ID1481`). 3) Poprawiono `HYPE_SUBLINE_RE` (`zne\|z n e`, `xt ?6`), `MODEL_WHITELIST` (`essentials?`, `\b(?:zne\|z n e)\b`). 4) Dodano `TRACK_TOP_RE` przed `GARMENT_RULES`, `polo ralph lauren` do `BRAND_JEANS_STRIP_RE` i `sweater\w*` do reguły `hoodie`. |
| `scanner/match7.py` | `own_code_rx()` kończyło się samym `(?!\d)`, więc `U9060EC` pasowało do `U9060ECA`, `NF0A7ZIN` do `NF0A7ZINJK3`, a `JW4751` do `JW4751B`. | Końcówka `(?![A-Z0-9])` lub jawny sufiks rozmiaru odzieży (`2XS..3XL`). |
| `scanner/radar7.py` | `KIDS_SZ_RE` zawierało gołe `\bCM\b` — rozmiar dorosłego buta z długością wkładki np. *„EU 42 (27 cm)”* był odrzucany jako dziecięcy! `KIT_RE` nie obejmowało męskiej formy `domowy`/`wyjazdowy`. | Ograniczono `cm` w `KIDS_SZ_RE` do wzrostu dziecięcego `(?:8[06]\|9[28]\|1[0-6]\d\|170)\s*cm` z granicami słów dla liczb; `domow[aey]\|wyjazdow[aey]` w `KIT_RE`. |
| `scanner/core/vinted.py` | `extract_style_code()` nie wyciągało cyfrowych kodów Nike `432943-101` i przepuszczało kody sezonów `SS2025`/`FW2026`. | Dodano wzorzec `\d{6}-\d{3}`, filtr `_FALSE_STYLE_CODE_RE` i lokalną kontrolę `INTERNAL`. |
| `scripts/lens_store_checker.py` | `_names_brand()` wykonywało zwykłe `w in low` bez granic słów (łapało *tunike* jako Nike, *elegant* jako Gant, *profilaktyczna* jako Fila, *evans* jako Vans), gołe `originals` jako adidas (*Jack & Jones Originals*) oraz gołe `nike` jako Jordan przy dopasowaniach `similar`. | Przepisano `_names_brand()` na całe znormalizowane słowa/aliasy, dodano detekcję konfliktu marek, rozdzielono `allow_family=True` (tylko dla strażnika `gone_page` po exact-SKU) od ścisłego dopasowania `similar`. |

### C. Łączenie wyników z 3 maszyn (`scanner/engine7.py`, `scripts/push_prices.py`)

| Problem w łączeniu 3 maszyn | Naprawa |
|---|---|
| **Wskrzeszanie wyprzedanych ofert przez `server-fast`**: gdy `server-full` oznaczył ofertę w `removed`, nowszy wpis z listingu `server-fast` (`check='unknown'`, ale z listą rozmiarów z listingu) podbijał `proof` przez `known[(k,'sizes')]` i przywracał wyprzedaną ofertę! | Rozdzielono `confirmed_at`/`confirmed_sizes` (wyłącznie dla `check='confirmed'`) od niepotwierdzonych rozmiarów z listingu. `proof` używa wyłącznie `confirmed_at`. |
| **Nadpisywanie potwierdzonych rozmiarów przez szybki listing**: gdy `laptop-full` potwierdził na podstronie tylko `['M']`, nowszy `server-fast` (`check='unknown'`, listing `['S','M','L']`) nadpisywał potwierdzony stan. | W `combine()` świeże potwierdzone rozmiary (`confirmed_sizes` w oknie `READ_KEEP` i `> gone`) są zachowywane dla nowszego rekordu `check='unknown'`, przy jednoczesnym zachowaniu nowszej ceny. |
| **Niedeterminizm przy równym `stamp` oraz clock skew na `removed`**: kolejność plików decydowała o wygranym przy tym samym `stamp`; `removed` wymagało `0 <= now - stamp` (brak tolerancji zegara między laptopem/serwerem/chmurą). | Deterministyczny `_row_rank(d)` (`stamp`, `confirmed`, `read`, `sizes`, `sku`, `image`); tolerancja `-120 <= now - stamp <= 21600` również dla `removed` i `quotes` oraz `-300` w `page_memory`. |
| **Fałszywa deduplikacja PickSport `drop_twins()`**: regex końcówki URL mógł zderzyć dwa różne produkty kończące się słowem koloru (np. `-black`). | `_picksport_code()` wymaga co najmniej 3 cyfr w końcowym segmencie URL. |
| **Utrata linku w `overlay()`**: gdy `price_recheck.py` (deduplikujący po URL) odświeżył stronę sklepu dla oferty A (`ok=True`, `m={'A':'similar'}`), `overlay()` dla oferty B kasowało ten link. | Jeśli `p['ok']` jest `True`, a `item_id` nie ma w `p['m']` (przy `source != 'code'`), wpis `x` jest zachowywany zamiast usuwany. |
| **Kopiowanie nieaktualnego spadku ceny w `_merge_peer_history()`**: jeśli cena spadła wcześniej do 60 zł (`drop=40%`), a na innej maszynie wróciła do 110 zł, historia kopiowała fałszywy `drop=40%` na cenę 110 zł. | Dodano kontrolę wieku feedu (`now`) i zgodności ceny (`<= 2%`) przed przepisaniem `drop`/`prev` (z zachowaniem `low30` i najwcześniejszego `first_seen`). |
| **`scripts/push_prices.py` `merge()`**: `_age_key` wywoływało `time.time()` zamiast przekazanego `now`; nowsza pusta próba (`count=0`) z drugiej maszyny potrafiła nadpisać starszy rekord z ceną; przy scalaniu `store_prices.json` ginęła mapa `m` z drugiej maszyny. | `_age_key(rec, now)` jest w pełni deterministyczne, rekord z ceną zawsze wygrywa z pustym rekordem (zachowując `max(code_try, lens_try)`), a `_merge_shop_entry()` scala mapy `m` gdy oba odczyty są `ok=True`. |

---

## 3. Audyt workflowów GitHub Actions i wyścigów przy automatycznych commitach

Przeanalizowano `.github/workflows/scan.yml`, `.github/workflows/deploy-site.yml`, `scripts/push_prices.py`, `scripts/run_v7.py` oraz `scripts/install_linux_server.sh`:

1. **Wyścig `git pull --rebase` w `.github/workflows/scan.yml`** (krok *„Zapisz tylko oferty z GitHuba”*):
   - Skan w chmurze (`*:07`) kończy się ok. `*:10–*:20`, dokładnie gdy serwer wypycha `server-fast.json` (`*:0/10`) i `price_bridge` wypycha `lens_live.json`/`store_prices.json`.
   - Poprzedni skrypt używał `git commit` + `for i in 1 2 3; do git pull --rebase origin main && git push ...` na płytkim klonie (`fetch-depth: 1`), bez `git rebase --abort` i bez ochrony przed brudnym drzewem roboczym.
   - **Naprawa**: dodano bezkonfliktową funkcję `push_prices.push_feed()` (`--feed data/feeds7/cloud-full.json`), która w osobnej zmiennej `GIT_INDEX_FILE` składa commit bezpośrednio na wierzchu aktualnego `FETCH_HEAD` (`read-tree` → `hash-object` → `update-index` → `write-tree` → `commit-tree` → `push`), sprawdza monotoniczność `stamp` na każdej z **6 prób z backoffem i losowym jitterem**, nigdy nie robi `rebase` w katalogu roboczym.
2. **Nieaktualne dane wejściowe dla `price_recheck.py` w `.github/workflows/scan.yml`**:
   - Po 10–15 minutach skanu w chmurze `price_recheck.py` pracował na starych plikach `lens_live.json` / `store_prices.json` z początku joba, marnując budżet na linki odświeżone w międzyczasie przez serwer/laptop.
   - **Naprawa**: dodano `git fetch -q origin main && git restore --source=FETCH_HEAD --worktree -- data/lens_live.json data/store_prices.json data/feeds7` bezpośrednio przed `price_recheck.py`.
3. **Wyścig `git pull --rebase` w `scripts/run_v7.py` (`publish()`)**:
   - Poprzednia pętla robiła `git pull --rebase` po odrzuconym pushu (z ryzykiem konfliktu i zbędnym 3. rebase bez pusha na końcu).
   - **Naprawa**: przełączono `run_v7.publish()` na ten sam atomowy wzorzec `FETCH_HEAD` + `GIT_INDEX_FILE` + kontrola `stamp` + 5 prób z jitterem.
4. **`.github/workflows/deploy-site.yml`**:
   - Zweryfikowano poprawność YAML, `concurrency: { group: perelki-pages, cancel-in-progress: false }` (bezpieczne dla GitHub Pages — nie przerywa aktywnego wdrożenia, a kolejka zawsze buduje z najnowszego `ref: main`), oraz uruchamianie testów przed buildem.

---

## 4. Testy regresyjne i weryfikacja w sandboxie

Dodano nową baterię testów [`tests/test_hardening_regressions.py`](tests/test_hardening_regressions.py) (uruchamianą zarówno przez `python -m unittest discover -s tests` w CI, jak i przez `pytest`), obejmującą:
- bezpośrednie uruchomienie `scripts/lens_extractor.js` i `scripts/code_extractor.js` w **Node.js** na realistycznych makietach DOM (pułapki `antyelektrostatyczne`, `klasyczne`, `elastyczne`, `różne`, `półzne`, `retiro`, `tunike`, `Jordania`, `Jack & Jones Originals`, `3 dni temu`, `Bright Mango`, `Red Pepper`, `178 cm`, `bluzę`, `sklep.sizeer.com` vs `Sklep Martes`, `Jordan 1 399,00 zł`, `Air Force 1 299,00 zł`, `1\u202f199,00 zł`, `429,00 PLN`, długie opisy Omnibus/dostawy, `IN8145`, `SS2025`, `220726` vs Modivo ID),
- testy Python dla `value7.codes`, `value7.HYPE_SUBLINE_RE`, `value7.MODEL_WHITELIST`, `value7.garment_of`, `match7.own_code_rx`, `radar7.KIDS_SZ_RE`, `radar7.is_kit`, `vinted.extract_style_code`, `lens_store_checker._names_brand`,
- testy łączenia 3 maszyn (`engine7.combine`, `drop_twins`, `overlay`, `_merge_peer_history`),
- testy deterministycznego scalania (`merge_data_json.py`, `push_prices.merge`) oraz testy równoczesnego pusha w realnym repozytorium Git (`push_prices.push_feed`, `run_v7.publish`) i walidacji YAML workflowów.

### Wyniki weryfikacji w sandboxie
- `python3 -m pytest -v tests/test_hardening_regressions.py` — **24 passed** (w tym bezpośrednie uruchomienie `lens_extractor.js` i `code_extractor.js` w Node.js v22 oraz testy konfliktów i wyścigów w tymczasowym repozytorium Git).
- `python3 -m unittest discover -s tests` — **309 tests — OK** (identyczna komenda jak w `.github/workflows/scan.yml` i `.github/workflows/deploy-site.yml`).
- `python3 -m pytest -q` — **309 passed, 104 subtests passed**.
- `python3 scripts/merge_data_json.py --verify` — **`ok: true`** dla wszystkich 6 plików danych (`lens_live.json`: 405 wpisów, `store_prices.json`: 443 wpisy, 4 feedy `feeds7/*.json`).
- `python3 scripts/build_site.py /tmp/perelki_build_check` — poprawnie zbudowano `index.html` z 4 feedów (bez błędów).

---

## 5. Instrukcja bezpiecznego merge'a `ag-merge-and-hardening` do `main`

Ponieważ serwer, laptop i GitHub Actions cały czas dopisują nowe automatyczne commity skanów do `main` (co ~10 minut), poniższa procedura gwarantuje **zero utraconych skanów** i **brak ręcznego rozwiązywania zminimalizowanych JSON-ów**:

```bash
# 1. Pobierz najnowszy stan repozytorium
git fetch origin

# 2. Przejdź na lokalny main i zaktualizuj go do najnowszego origin/main
git checkout main
git pull --ff-only origin main

# 3. Rozpocznij merge gałęzi ag-merge-and-hardening (bez auto-commita)
git merge --no-ff --no-commit origin/ag-merge-and-hardening || true

# 4. Jeśli pojawiły się konflikty w plikach data/*.json (bo serwer zdążył zrobić nowsze skany),
#    rozwiąż je deterministycznie po kluczach i timestampach (zachowa WSZYSTKIE nowsze skany z main!):
python3 scripts/merge_data_json.py --git-resolve

# 5. Zweryfikuj integralność wszystkich plików JSON danych
python3 scripts/merge_data_json.py --verify

# 6. Uruchom pełny zestaw testów (identycznie jak GitHub Actions)
python3 -m unittest discover -s tests

# 7. Zrób commit scalający i wypchnij na main
git commit -m "merge: ag-merge-and-hardening (regex/SKU/merge/CI hardening)"
git push origin main
```

> **Uwaga przy wyścigu na kroku 7:** jeśli dokładnie w trakcie wykonywania kroków 4–7 serwer zdąży wypchnąć kolejny commit `server-fast` na `origin/main` i `git push origin main` zostanie odrzucony:
> - **NIE** rób `git push --force`!
> - Wykonaj `git fetch origin && git merge --no-commit origin/main || true`, uruchom ponownie `python3 scripts/merge_data_json.py --git-resolve && python3 scripts/merge_data_json.py --verify`, zrób `git commit --no-edit` i ponownie `git push origin main`.
> - Po scaleniu do `main` workflow `deploy-site.yml` automatycznie przetestuje kod i opublikuje stronę GitHub Pages z najnowszych danych.

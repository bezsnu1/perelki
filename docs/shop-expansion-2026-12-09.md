# Rozszerzenie listy sklepów — 2026-12-09

## Podsumowanie

- **Było:** 83 sklepy w `config/stores.yaml` (45 Shopify + 38 HTML).
- **Jest:** 137 sklepów (99 Shopify + 38 HTML).
- **Dodano:** 54 nowe sklepy Shopify (wszystkie zweryfikowane na żywo).
- **Przetestowano kandydatów:** 520 domen (+ warianty domen i kolekcje sale).
- **Odrzucono:** 466 domen (powody poniżej).
- **Oferty z weryfikacji:** prawdziwy connector Shopify (`scanner/connectors/shopify.py`, `max_pages=2`, kursy z `rules.yaml`) zwrócił łącznie **51569 ofert** (liczone per wariant/rozmiar) z 54 nowych sklepów.
- **Testy:** `python -m unittest discover -s tests` — 16/16 OK; `scanner.pipeline.load_stores` ładuje 137 sklepów cloud (99 Shopify + 38 HTML).

> **Uwaga: nie udało się osiągnąć celu 150 sklepów.** Powód: pula realnych, działających z IP serwerowni sklepów Shopify z markami z whitelisty jest ograniczona — największe butiki UE (Footshop, BSTN, Solebox, 43einhalb, Titolo, Hanon, SVD, Kickz, Sivasdescalzo, Footpatrol, Offspring, Size?, Schuh, Office itd.) blokują IP serwerowni (403 / zrywane połączenia) albo wyłączyły `/products.json` (404). Kolejne 13 działających sklepów odrzucono, bo ich waluty (CAD, AUD, HKD, TWD, MYR, PHP, SGD) nie są obsługiwane przez FX skanera — ceny byłyby liczone jak PLN (fałszywe okazje). Dalsze zwiększenie listy wymagałoby: (a) runnera lokalnego / polskiego IP dla zablokowanych butików UE, albo (b) rozszerzenia FX w kodzie o kolejne waluty (poza zakresem tego zadania), albo (c) connectorów do kolejnych platform (poza zakresem).

## Metodyka

1. Dla każdego kandydata: `GET /products.json?limit=250` (wariant bez `www` i z `www`), nagłówek Chrome. Liczenie: liczba produktów, liczba przecenionych (`compare_at_price > price`), liczba produktów z marką z whitelisty (vendor lub tytuł: Nike, Jordan, adidas, New Balance, The North Face, Carhartt WIP, Asics, Salomon, Puma, Ralph Lauren, Stüssy, Patagonia).
2. Dla sklepów z markami ale bez przecen na stronie głównej: próba kolekcji wyprzedażowych `/collections/<handle>/products.json` (handle: sale, sale-1, outlet, clearance, markdown(s), final-sale, on-sale, archive-sale, sale-all, sale-clothing, streetwear-sale, outlet-apparel, reductions, rea, saldi, rebajas, angebote, soldes, uitverkoop, last-chance, deals, promo, black-friday i inne). Baza sklepu w configu to wtedy URL kolekcji — connector dokleja `/products.json`, więc to działa bez zmian kodu.
3. Waluta każdego kandydata zweryfikowana przez `priceCurrency` w JSON-LD strony produktu albo `Shopify.currency` (wyjątek: campmor.com — sklep US, strona produktu daje 403, waluta USD wg siedziby i cen). Sklepy w walutach spoza FX (CAD/AUD/HKD/TWD/MYR/PHP/SGD) odrzucono, bo `fx.get(waluta, 1.0)` liczyłby ich ceny jak PLN.
4. Finalna weryfikacja **prawdziwym connectorem** (`scanner/connectors/shopify.py`, te same kursy co pipeline): każdy dodany sklep musiał zwrócić > 0 ofert. Dwa sklepy odpadły na tym etapie: Lovenskate (0 ofert — przecenione i markowe produkty to rozłączne zbiory) i City Gear (katalog w 100% identyczny z DTLR).
5. Outlety HTML testowane osobno: strona wyprzedaży 200 + bloki JSON-LD Product z marką i ceną albo kotwice Shopware (`product-name` / `product--title`). Żaden nowy outlet HTML nie przeszedł (albo 403/reset, albo strona JS bez parsowalnych danych, albo 0 ofert w prawdziwym connectorze — distance.pl).
6. `rate_limit_rps` / `cooldown_hours` z treści zadania **nie dodano**, bo kod ich nie obsługuje: cooldown po 403/429 jest globalny (`cooldown_hours_after_403_429: 12` w `rules.yaml`), a limity zapytań nie są implementowane. Nie wymyślano pól, których scanner nie czyta. `max_pages: 2` (stare wpisy mają zwykle 1) — większe pokrycie, connector domyślnie i tak pobiera 2 strony.
7. `shipping_to_pl` orientacyjne, jak w istniejących wpisach (UE 12–15, UK 15, US 25, DK 110 wg konwencji wpisów DKK).

## Dodane sklepy (54)

| id | sklep | waluta | baza | ofert w weryfikacji |
|---|---|---|---|---|
| `corsocomo_sale` | 10 Corso Como — Sale (IT/UE) | EUR | strona główna | 77 |
| `eightiescasual_sale` | 80s Casual Classics — Sale (UK) | GBP | strona główna | 105 |
| `amamaniere_sale` | A Ma Maniere — Markdowns (US) | USD | kolekcja sale | 659 |
| `antonioli_sale` | Antonioli — Sale (IT/UE) | EUR | kolekcja sale | 30 |
| `apbstore_sale` | APB Store — Sale (US) | USD | strona główna | 307 |
| `beng_sale` | Ben-G — Sale (NL/UE) | EUR | strona główna | 773 |
| `blacksheep_sale` | Black Sheep — Sale (UK) | GBP | strona główna | 3 |
| `blends_clearance` | Blends — Clearance (US) | USD | kolekcja sale | 50 |
| `thebossshop_sale` | Boss Shop — Sale (DK/UE) | DKK | strona główna | 9 |
| `braindead_sale` | Brain Dead — Sale (US) | USD | kolekcja sale | 143 |
| `campmor_sale` | Campmor — Sale (US) | USD | strona główna | 42 |
| `ccs_sale` | CCS — Clearance (US) | USD | kolekcja sale | 620 |
| `cooshti_sale` | Cooshti — Sale (UK) | GBP | kolekcja sale | 221 |
| `dogfish_sale` | Dogfish — Sale (UK) | GBP | kolekcja sale | 3 |
| `dtlr_sale` | DTLR — Sale (US) | USD | kolekcja sale | 844 |
| `ems_sale` | EMS — Sale (US) | USD | strona główna | 111 |
| `fatbuddha_sale` | Fat Buddha — Sale (UK) | GBP | kolekcja sale | 545 |
| `featheredfriends_sale` | Feathered Friends — Sale (US) | USD | strona główna | 100 |
| `feature_sale` | Feature — Sale Clothing (US) | USD | kolekcja sale | 317 |
| `footdistrict_sale` | Foot District — Sale (ES/UE) | EUR | strona główna | 1043 |
| `freshcotton_sale` | Freshcotton — Sale (NL/UE) | EUR | strona główna | 223 |
| `gearx_sale` | GearX — Sale (US) | USD | strona główna | 1 |
| `kickgame_sale` | Kick Game — Sale (UK) | GBP | strona główna | 939 |
| `lapstone_sale` | Lapstone & Hammer — On Sale (US) | USD | kolekcja sale | 2944 |
| `londonstore_sale` | London Store — Sale (IT/UE) | EUR | strona główna | 56 |
| `mainland_sale` | Mainland — Sale (US) | USD | strona główna | 23 |
| `mltd_sale` | MLTD — Sale (US) | USD | strona główna | 172 |
| `natterjacks_sale` | Natterjacks — Sale (UK) | GBP | kolekcja sale | 1913 |
| `shopnicekicks_sale` | Nice Kicks — Sale (US) | USD | kolekcja sale | 4614 |
| `noteshop_sale` | Note Shop — Sale (UK) | GBP | kolekcja sale | 581 |
| `notre_sale` | Notre — Sale (US) | USD | kolekcja sale | 861 |
| `oneness_sale` | Oneness — Sale (US) | USD | strona główna | 80 |
| `packershoes_sale` | Packer Shoes — Sale (US) | USD | kolekcja sale | 785 |
| `pufferreds_sale` | Puffer Reds — Markdown (US) | USD | kolekcja sale | 2550 |
| `renarts_sale` | Renarts — Sale (US) | USD | strona główna | 98 |
| `rockcitykicks_sale` | Rock City Kicks — Sale (US) | USD | kolekcja sale | 2901 |
| `rollersnakes_sale` | Rollersnakes — Sale (UK) | GBP | kolekcja sale | 104 |
| `shoegallerymiami_sale` | Shoe Gallery — Sale (US) | USD | strona główna | 47 |
| `shoepalace_sale` | Shoe Palace — Sale (US) | USD | kolekcja sale | 2376 |
| `sneakerpolitics_sale` | Sneaker Politics — Sale (US) | USD | kolekcja sale | 1508 |
| `sneakersnstuff_sale` | Sneakersnstuff — Sale (SE/UE) | EUR | kolekcja sale | 5004 |
| `socialstatus_sale` | Social Status — Final Sale (US) | USD | kolekcja sale | 822 |
| `soleclassics_sale` | Sole Classics — Sale (US) | USD | strona główna | 26 |
| `solefly_sale` | SoleFly — Sale (US) | USD | kolekcja sale | 2791 |
| `stadiumgoods_sale` | Stadium Goods — Sale (US) | USD | kolekcja sale | 3105 |
| `stickabush_sale` | Stickabush — Streetwear Sale (DE/UE) | EUR | kolekcja sale | 431 |
| `thelaststep_sale` | The Last Step — Sale (FR/UE) | EUR | strona główna | 365 |
| `titus_sale` | Titus — Sale (DE/UE) | EUR | kolekcja sale | 330 |
| `undefeated_sale` | Undefeated — Sale (US) | USD | kolekcja sale | 3057 |
| `unionla_sale` | Union LA — Sale (US) | USD | strona główna | 143 |
| `urbanjungle_sale` | Urban Jungle — Sale (IT/UE) | EUR | strona główna | 2259 |
| `wishatl_sale` | Wish ATL — On Sale (US) | USD | kolekcja sale | 477 |
| `shopwss_sale` | WSS — Clearance (US) | USD | kolekcja sale | 3215 |
| `xhibition_sale` | Xhibition — Sale (US) | USD | kolekcja sale | 766 |

Przykładowe oferty z weryfikacji (pierwsza oferta z connectora):

- **10 Corso Como — Sale (IT/UE)**: Salomon — _XT-Quest Expedition sneakers_ — 688.0 PLN (z 860.0 PLN)
- **80s Casual Classics — Sale (UK)**: Puma — _Puma Suede Forever Trainers Silver Fog/Gum_ — 404.0 PLN (z 505.0 PLN)
- **A Ma Maniere — Markdowns (US)**: Nike — _NIKE AIR FORCE 1 "CRACKED LEATHER"_ — 340.2 PLN (z 567.0 PLN)
- **Antonioli — Sale (IT/UE)**: Nike — _NIKE SNEAKERS BLACK WOMAN_ — 361.2 PLN (z 559.0 PLN)
- **APB Store — Sale (US)**: Nike — _NIKE BALTORO_ — 352.35 PLN (z 587.25 PLN)
- **Ben-G — Sale (NL/UE)**: Nike — _Nike SB Dunk Low_ — 361.2 PLN (z 516.0 PLN)
- **Black Sheep — Sale (UK)**: New Balance — _New Balance Numeric Athletic French Terry Hooded Sweatshirt New Spruce_ — 404.0 PLN (z 540.35 PLN)
- **Blends — Clearance (US)**: adidas — _ADIDAS HANDBALL SPEZIAL WELTMEISTER SHADOW RED SOLAR YELLOW_ — 303.75 PLN (z 486.0 PLN)
- **Boss Shop — Sale (DK/UE)**: New Balance — _New Balance Numeric Tom Knox NM600 -  White/Green_ — 145.0 PLN (z 463.42 PLN)
- **Brain Dead — Sale (US)**: adidas — _Brain Dead x adidas Climacool 2 - Grey_ — 364.5 PLN (z 729.0 PLN)
- **Campmor — Sale (US)**: Salomon — _Salomon Women's X Ultra 360 Gore-Tex Hiking Shoe_ — 564.98 PLN (z 627.75 PLN)
- **CCS — Clearance (US)**: New Balance — _New Balance Womens BBW550 Shoes - Black/White_ — 111.38 PLN (z 445.5 PLN)
- **Cooshti — Sale (UK)**: adidas — _Thames MMXX x Adidas - Blondey Pro Model - Indigo / Aurum_ — 505.0 PLN (z 676.7 PLN)
- **Dogfish — Sale (UK)**: Carhartt WIP — _Carhartt WIP Hooded Industry Sweat - Lumo Green_ — 227.25 PLN (z 757.5 PLN)
- **DTLR — Sale (US)**: Jordan — _Jordan Craig Sean Slim Denim Jeans_ — 161.92 PLN (z 283.5 PLN)
- **EMS — Sale (US)**: The North Face — _The North Face Men’s THERMOBALL™ Snow Triclimate™ Jacket_ — 1620.0 PLN (z 1701.0 PLN)
- **Fat Buddha — Sale (UK)**: Carhartt WIP — _Floyde Shorts - Graphite_ — 459.55 PLN (z 540.35 PLN)
- **Feathered Friends — Sale (US)**: Patagonia — _Torrentshell 3L Jacket Men's S26_ — 574.09 PLN (z 765.45 PLN)
- **Feature — Sale Clothing (US)**: Carhartt WIP — _Sid Pant - Cypress Rinsed_ — 380.7 PLN (z 546.75 PLN)
- **Foot District — Sale (ES/UE)**: Nike — _Jersey T-Shirt Nike x Kobe Bryant x FC Barcelona Away para hombre_ — 584.8 PLN (z 688.0 PLN)
- **Freshcotton — Sale (NL/UE)**: New Balance — _New Balance U204L5WW Sea Salt_ — 184.73 PLN (z 461.82 PLN)
- **GearX — Sale (US)**: Salomon — _Salomon X-Pro 10W 24_ — 81.0 PLN (z 324.0 PLN)
- **Kick Game — Sale (UK)**: Asics — _ASICS Gel 1130 'White Lavender Field'_ — 302.95 PLN (z 530.2 PLN)
- **Lapstone & Hammer — On Sale (US)**: Jordan — _AIR JORDAN 14 RETRO (GS) "FOREST GREEN"_ — 384.75 PLN (z 627.75 PLN)
- **London Store — Sale (IT/UE)**: Carhartt WIP — _Carhartt WIP Wiptopia II Keychain Michigon Multicolor - Multicoloured _ — 91.33 PLN (z 107.46 PLN)
- **Mainland — Sale (US)**: adidas — _Adidas Campus 00s Women's Shoes_ — 334.08 PLN (z 445.46 PLN)
- **MLTD — Sale (US)**: New Balance — _740_ — 344.21 PLN (z 445.46 PLN)
- **Natterjacks — Sale (UK)**: New Balance — _U740 - Dk Oliv/Silv_ — 338.35 PLN (z 681.75 PLN)
- **Nice Kicks — Sale (US)**: Nike — _Air Max 95 Big Bubble Greedy Mens Lifestyle Shoe - Black/Volt/White_ — 566.92 PLN (z 769.5 PLN)
- **Note Shop — Sale (UK)**: adidas — _adidas Water Short App Sky Rush/Shadow Navy_ — 156.55 PLN (z 308.05 PLN)
- **Notre — Sale (US)**: Asics — _Kiko Kostadinov Lyasa FF II Sneaker in Clay Green/Jasper Green_ — 645.98 PLN (z 931.5 PLN)
- **Oneness — Sale (US)**: adidas — _Adidas Yung 1 in Glow Green_ — 299.7 PLN (z 526.5 PLN)
- **Packer Shoes — Sale (US)**: adidas — _BADBO 1.0 "NIGHT NAVY"_ — 453.6 PLN (z 648.0 PLN)
- **Puffer Reds — Markdown (US)**: adidas — _Adidas x Bad Bunny Gazelle Indoor Solar Gold_ — 400.95 PLN (z 567.0 PLN)
- **Renarts — Sale (US)**: Carhartt WIP — _Carhartt WIP Mens OG Detroit Jacket_ — 986.58 PLN (z 1409.4 PLN)
- **Rock City Kicks — Sale (US)**: Nike — _Nike JA 4 (Bright Crimson/Multi-Color)_ — 303.75 PLN (z 526.5 PLN)
- **Rollersnakes — Sale (UK)**: Carhartt WIP — _Carhartt WIP Cotton Trunks Boxer Shorts 2 Pack Black/Black_ — 131.3 PLN (z 151.5 PLN)
- **Shoe Gallery — Sale (US)**: Asics — _ASICS SKYHAND OG Casual Shoe Black/White Style: 1203A452-001_ — 283.46 PLN (z 405.0 PLN)
- **Shoe Palace — Sale (US)**: Jordan — _Air Jordan 1 Retro Low OG Banned Mens Lifestyle Shoes (Black/Black/Var_ — 425.13 PLN (z 587.25 PLN)
- **Sneaker Politics — Sale (US)**: adidas — _Bad Bunny x Adidas F50 Ghost Sprint - Dark Marine/Light Blue_ — 356.4 PLN (z 648.0 PLN)
- **Sneakersnstuff — Sale (SE/UE)**: adidas — _Adistar Control 5 Mossy Oak_ — 361.2 PLN (z 516.0 PLN)
- **Social Status — Final Sale (US)**: Asics — _GEL LYTE III OG "BAKED PINK"_ — 368.55 PLN (z 526.5 PLN)
- **Sole Classics — Sale (US)**: Nike — _Youth Nike Dunk Low 'Dusty Cactus'_ — 255.15 PLN (z 364.5 PLN)
- **SoleFly — Sale (US)**: Nike — _WMNS Nike Pegasus Premium ESS_ — 809.96 PLN (z 891.0 PLN)
- **Stadium Goods — Sale (US)**: adidas — _Samba OG WMNS "Leopard / Cream Orange" JI2734_ — 332.1 PLN (z 526.5 PLN)
- **Stickabush — Streetwear Sale (DE/UE)**: adidas — _Adidas Originals Hockey Jersey - Aurora Ivy_ — 262.3 PLN (z 322.5 PLN)
- **The Last Step — Sale (FR/UE)**: Jordan — _Air Jordan Legacy 312 Low Chicago Red_ — 258.0 PLN (z 602.0 PLN)
- **Titus — Sale (DE/UE)**: adidas — _Samba ADV_ — 356.86 PLN (z 472.96 PLN)
- **Undefeated — Sale (US)**: Nike — _NIKE X KOBE ALPHA ELITE 2.0 BATTING GLOVE - HYPER ROYAL_ — 121.5 PLN (z 202.5 PLN)
- **Union LA — Sale (US)**: Nike — _Nike Air Max 95 Big Bubble "Solar Red"_ — 307.8 PLN (z 769.5 PLN)
- **Urban Jungle — Sale (IT/UE)**: Nike — _Therma-Fit Pacer Sphere Midweight Running Gloves Black_ — 86.0 PLN (z 172.0 PLN)
- **Wish ATL — On Sale (US)**: Asics — _Gel-Kayano 20_ — 344.25 PLN (z 688.5 PLN)
- **WSS — Clearance (US)**: Nike — _Nike Just Do It Hoody - Mens_ — 242.96 PLN (z 283.5 PLN)
- **Xhibition — Sale (US)**: Asics — _Gel-NYC_ — 425.25 PLN (z 607.5 PLN)

## Wszyscy kandydaci — wynik testu i decyzja

Przetestowano 520 domen. Status = odpowiedź `/products.json` (dla HTML: strony wyprzedaży). `prod.` = produkty na 1. stronie, `przec.` = przecenione, `marka` = z marką z whitelisty.

| domena | status | prod. | przec. | marka | przykładowa cena | decyzja | powód |
|---|---|---|---|---|---|---|---|
| 10corsocomo.com | 200 | 250 | 14 | 20 | Four Stitches billfold wallet in texture 225.0/375.0 | **DODANO** | 77 ofert w weryfikacji connectorem; EUR; https://10corsocomo.com |
| 18montrose.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| 24-kts.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| 24kilates.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| 43einhalb.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| 43einhalb.de | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| 4f.com.pl | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| 5pointz.co.uk | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| 80scasualclassics.co.uk | 200 | 250 | 152 | 18 | Kappa Merezo Track Top Red 55.0/75.0 | **DODANO** | 105 ofert w weryfikacji connectorem; GBP; https://80scasualclassics.co.uk |
| aboutyou.pl | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| absolutesnow.co.uk | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://absolutesnow.co.uk/sale status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| academy.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| aceandtate.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| acer.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| acronym.de | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| activerideshop.com | 401 | 0 | 0 | 0 |  | **ODRZUCONO** | status 401 dla /products.json — zablokowane / endpoint wyłączony |
| adidas.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| aimeleondore.com | 200 | 250 | 0 | 34 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 34 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| allike-store.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| alltricks.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://alltricks.com/promotions status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| alpineshop.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| alpinetrek.co.uk | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://alpinetrek.co.uk/outlet/ status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| altra.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| alyxstudio.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| amamaniere.com | 200 | 250 | 8 | 100 | RIPPLE 54.0/90.0 | **DODANO** | 659 ofert w weryfikacji connectorem; USD; https://amamaniere.com/collections/markdowns |
| amazon.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| amiri.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| answear.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| antonia.it | 200 | 250 | 0 | 27 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 27 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| antonioli.eu | 200 | 250 | 16 | 7 | Rib U Neck T-Shirt 123.0/190.0 | **DODANO** | 30 ofert w weryfikacji connectorem; EUR; https://antonioli.eu/collections/sale |
| apbstore.com | 200 | 250 | 13 | 108 | SHAI 001 "SLITHER" 90.0/150.0 | **DODANO** | 307 ofert w weryfikacji connectorem; USD; https://apbstore.com |
| aphrodite1994.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| apple.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| arcteryx.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| asics.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| asus.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| attitudeinc.co.uk | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| awakenyclothing.com | 401 | 0 | 0 | 0 |  | **ODRZUCONO** | status 401 dla /products.json — zablokowane / endpoint wyłączony |
| axelarigato.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| backcountry.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| baitme.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| bakerskateboards.com | 200 | 128 | 21 | 0 | Arch Logo Snapback 20.0/40.0 | **ODRZUCONO** | 200, 128 prod., przecen 21, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| ballzy.eu | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| bang-olufsen.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| barbour.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| basspro.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| belk.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| belstaff.com | 200 | 250 | 1 | 0 | D3O Viper Pro Level 2 Back Protector 33.0/55.0 | **ODRZUCONO** | 200, 250 prod., przecen 1, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| ben-g.nl | 200 | 250 | 67 | 47 | Rassvet Men La Melancolia Shadow Ss Shir 108.5/217.0 | **DODANO** | 773 ofert w weryfikacji connectorem; EUR; https://ben-g.nl |
| bergans.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| bergfreunde.de | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://bergfreunde.de/outlet/ status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| bergzeit.de | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://bergzeit.de/outlet/ status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| big5sportinggoods.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| billabong.com | 200 | 250 | 15 | 0 | Tweed Graphic Pullover Hoodie - Raven 24.97/65.0 | **ODRZUCONO** | 200, 250 prod., przecen 15, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| birkenstock.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| blackdiamondequipment.com | 200 | 250 | 51 | 0 | Stonehauler 45 L Duffel 94.98/189.95 | **ODRZUCONO** | 200, 250 prod., przecen 51, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| blacksheepstore.co.uk | 200 | 250 | 32 | 2 | Huf 420 CC T-Shirt Black 32.96/43.95 | **DODANO** | 3 ofert w weryfikacji connectorem; GBP; https://blacksheepstore.co.uk |
| blendsus.com | 200 | 250 | 0 | 125 |  | **DODANO** | 50 ofert w weryfikacji connectorem; USD; https://blendsus.com/collections/clearance |
| blue-tomato.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| bodega.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| boscovs.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| bose.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| briston.com | 441 | 0 | 0 | 0 |  | **ODRZUCONO** | status 441 dla /products.json — zablokowane / endpoint wyłączony |
| brooksrunning.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| brownsfashion.com | 200 | 250 | 0 | 22 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 22 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| bstn.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| burnrubberdetroit.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| buttergoods.com | 200 | 249 | 2 | 0 | Spike Jacket, Sandstone Plaid 99.0/279.95 | **ODRZUCONO** | 200, 249 prod., przecen 2, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| cabelas.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| calvinklein.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| campmor.com | 200 | 250 | 63 | 27 | Mountain Hardwear Women's Yumalina™ Acti 86.25/115.0 | **DODANO** | 42 ofert w weryfikacji connectorem; USD; https://campmor.com |
| capsuletoronto.com | 200 | 250 | 1 | 146 | CdGH Wool Drawstring Cargo Pant Black HN 360.0/720.0 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 1 przecen, 146 z marka), ale ceny byłyby liczone jak PLN |
| carhartt-wip.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| casio.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| ccs.com | 200 | 250 | 143 | 3 | Spitfire Formula Four 101d Lock Ins Skat 49.95/50.0 | **DODANO** | 620 ofert w weryfikacji connectorem; USD; https://ccs.com/collections/clearance |
| ccsskate.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| championstore.com | 200 | 250 | 49 | 0 | Men’s Future Memories Straight-Leg Pants 38.4/48.0 | **ODRZUCONO** | 200, 250 prod., przecen 49, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| champssports.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| citizenwatch.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| citygear.com | 200 | 250 | 17 | 105 | Nike Standard Issue Crystal Full-Zip Fle 159.98/200.0 | **ODRZUCONO** | duplikat: katalog w 100% identyczny z DTLR (121/121 ofert) — dodano tylko DTLR |
| civilistberlin.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| clarks.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| cloggs.co.uk | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| cluse.com | 200 | 250 | 3 | 0 | Gift Box La Tétragone Watch Steel, White 103.96/129.95 | **ODRZUCONO** | 200, 250 prod., przecen 3, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| cncepts.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| coggles.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| columbia.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| consortium.co.uk | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| converse.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| cooshti.com | 200 | 250 | 0 | 28 |  | **DODANO** | 221 ofert w weryfikacji connectorem; GBP; https://cooshti.com/collections/sale |
| coros.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| corporate.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| corsair.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| costco.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| cotswoldoutdoor.com | 404 | - | - | - |  | **ODRZUCONO** | HTML: https://cotswoldoutdoor.com/sale status 404, JSON-LD z marka: 0, kotwice Shopware: 0 |
| courtsidesneakers.com | 200 | 250 | 1 | 110 | LEGO®  Disney™ Frozen Advent Calendar ** 39.0/59.99 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 1 przecen, 110 z marka), ale ceny byłyby liczone jak PLN |
| crocs.com | 500 | 0 | 0 | 0 |  | **ODRZUCONO** | status 500 dla /products.json — zablokowane / endpoint wyłączony |
| crossoverconceptstore.com | 200 | 250 | 63 | 45 | Unit Tee | Black 134.95/269.9 | **ODRZUCONO** | waluta MYR nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 63 przecen, 45 z marka), ale ceny byłyby liczone jak PLN |
| cruisefashion.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| danielwellington.com | 200 | 244 | 1 | 0 | Steven Harrington x DW: Iconic Link Mult 109.5/219.0 | **ODRZUCONO** | 200, 244 prod., przecen 1, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| dcshoes.com | 200 | 250 | 77 | 0 | Men's Court Graffik Shoes 52.99/70.0 | **ODRZUCONO** | 200, 250 prod., przecen 77, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| deadstock.ca | 200 | 250 | 105 | 99 | Nike Air Max Goadome Low SP Black / Meta 145.0/245.0 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 105 przecen, 99 z marka), ale ceny byłyby liczone jak PLN |
| deathwishskate.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| decathlon.pl | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| defshop.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| defshop.de | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| dell.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| denimtears.com | 200 | 229 | 0 | 18 |  | **ODRZUCONO** | 200, 229 prod., przecen 0, z marka 18 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| depop.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| deporvillage.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://deporvillage.com/outlet status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| devold.com | 500 | 0 | 0 | 0 |  | **ODRZUCONO** | status 500 dla /products.json — zablokowane / endpoint wyłączony |
| dgk.com | 200 | 237 | 0 | 0 |  | **ODRZUCONO** | 200, 237 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| diadora.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| diamondsupplyco.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dickies.com | 200 | 249 | 29 | 0 | Denim Short Sleeve Button-Up Shirt 40.95/54.99 | **ODRZUCONO** | 200, 249 prod., przecen 29, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| dickssportinggoods.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| didriksons.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dillards.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| dimemtl.com | 200 | 250 | 0 | 27 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 27 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| distance.pl | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://distance.pl/wyprzedaz status 200, JSON-LD z marka: 0, kotwice Shopware: 40 — prawdziwy connector HTML: 0 ofert (distance.pl sprawdzone bezpośrednio) |
| dji.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dogfishmen.co.uk | 200 | 250 | 1 | 62 | Edwin Work Shirt - Green Red 52.0/130.0 | **DODANO** | 3 ofert w weryfikacji connectorem; GBP; https://dogfishmen.co.uk/collections/sale |
| doverstreetmarket.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dripdrops.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| drmartens.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| drome.co.uk | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| dsmny.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| dtlr.com | 200 | 250 | 17 | 105 | Nike Standard Issue Crystal Full-Zip Fle 159.98/200.0 | **DODANO** | 844 ofert w weryfikacji connectorem; USD; https://dtlr.com/collections/sale |
| dunhamssports.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dvsshoes.com | 200 | 45 | 20 | 0 | Comanche LT Getz 63.99/85.0 | **ODRZUCONO** | 200, 45 prod., przecen 20, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| dynafit.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| dyson.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| ekosport.com | 404 | - | - | - |  | **ODRZUCONO** | HTML: https://ekosport.com/promotions status 404, JSON-LD z marka: 0, kotwice Shopware: 0 |
| elementbrand.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| ellesse.com | 200 | 250 | 51 | 0 | Men's Acciano Tee Dark Green 12.5/25.0 | **ODRZUCONO** | 200, 250 prod., przecen 51, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| ellis-brigham.com | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://ellis-brigham.com/sale status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| emerica.com | 200 | 63 | 42 | 0 | Triangle Pullover 41.99/69.99 | **ODRZUCONO** | 200, 63 prod., przecen 42, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| ems.com | 200 | 250 | 119 | 23 | The North Face Men’s THERMOBALL™ Snow Tr 400.0/420.0 | **DODANO** | 111 ofert w weryfikacji connectorem; USD; https://ems.com |
| en.titoloshop.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| eobuwie.com.pl | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| etnies.com | 200 | 205 | 100 | 0 | CRANK TECH TEE 23.39/38.99 | **ODRZUCONO** | 200, 205 prod., przecen 100, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| etsy.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| eu.londonstore.it | 200 | 250 | 246 | 4 | Kangol Wool 504 Cocoa Powder - Coppola M 59.5/70.0 | **DODANO** | 56 ofert w weryfikacji connectorem; EUR; https://eu.londonstore.it |
| eu.stussy.com | 200 | 250 | 0 | 250 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 250 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| everysize.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| excelsiormilano.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| exclucitylife.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| extrabutter.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| fairphone.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| fanatics.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| farfetch.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| fatbuddhastore.com | 200 | 250 | 4 | 89 | Aaron Denim Pant - Black, Stone Wash 76.0/90.0 | **DODANO** | 545 ofert w weryfikacji connectorem; GBP; https://fatbuddhastore.com/collections/sale |
| fearofgod.com | 200 | 250 | 25 | 0 | Essentials Hawks Tee 35.0/70.0 | **ODRZUCONO** | 200, 250 prod., przecen 25, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| featheredfriends.com | 200 | 250 | 50 | 25 | Baffled Box 850 Down Comforter - Washed  623.2/779.0 | **DODANO** | 100 ofert w weryfikacji connectorem; USD; https://featheredfriends.com |
| feature.com | 200 | 250 | 0 | 18 |  | **DODANO** | 317 ofert w weryfikacji connectorem; USD; https://feature.com/collections/sale-clothing |
| featuresneakerboutique.com | 200 | 250 | 0 | 18 |  | **ODRZUCONO** | duplikat: ta sama sieć co feature.com — dodano tylko feature.com |
| fenom.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| fila.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| finishline.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| firmamentberlin.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| fjallraven.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| flannels.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| fleetfeet.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| flightclub.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| footasylum.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| footdistrict.com | 200 | 250 | 103 | 172 | Jersey T-Shirt Nike x Kobe Bryant x FC B 136.0/160.0 | **DODANO** | 1043 ofert w weryfikacji connectorem; EUR; https://footdistrict.com |
| footlocker.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footlocker.de | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footpatrol.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.cz | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.eu | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.hr | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.hu | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.ro | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.si | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| footshop.sk | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| fossil.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| fredperry.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| freshcotton.com | 200 | 250 | 40 | 78 | Drôle de Monsieur Slogan Nylon Jacket  N 109.98/274.95 | **DODANO** | 223 ofert w weryfikacji connectorem; EUR; https://freshcotton.com |
| fuckingawesomestore.com | 200 | 250 | 29 | 0 | Herringbone Miller Short 44.0/92.0 | **ODRZUCONO** | 200, 250 prod., przecen 29, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| funko.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| g-star.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| gant.com | 410 | 0 | 0 | 0 |  | **ODRZUCONO** | status 410 dla /products.json — zablokowane / endpoint wyłączony |
| garmin.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| gearx.com | 200 | 250 | 49 | 17 | Mana Threads - Terra Skort - Grafitti Bl 49.99/72.0 | **DODANO** | 1 ofert w weryfikacji connectorem; USD; https://gearx.com |
| glisshop.com | 404 | - | - | - |  | **ODRZUCONO** | HTML: https://glisshop.com/sale status 404, JSON-LD z marka: 0, kotwice Shopware: 0 |
| globebrand.com | 200 | 250 | 36 | 0 | Option Evo - Stone/Vanilla 74.99/110.0 | **ODRZUCONO** | 200, 250 prod., przecen 36, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| goat.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| golfwang.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| gooutdoors.co.uk | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://gooutdoors.co.uk/sale status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| gopro.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| gosport.pl | 503 | 0 | 0 | 0 |  | **ODRZUCONO** | status 503 dla /products.json — zablokowane / endpoint wyłączony |
| grailed.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| gramicci.com | 200 | 222 | 193 | 0 | G-Sail Tee 31.0/62.0 | **ODRZUCONO** | 200, 222 prod., przecen 193, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| grinmore.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| gshock.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| haglofs.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| hanon-shop.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| harrods.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| harveynichols.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| havenshop.ca | 200 | 250 | 6 | 12 | Denim Tote Indigo 125.0/230.0 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 6 przecen, 12 z marka), ale ceny byłyby liczone jak PLN |
| hbx.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| hellyhansen.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| heroinskateboards.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| hhv.de | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| hibbett.com | 410 | 0 | 0 | 0 |  | **ODRZUCONO** | status 410 dla /products.json — zablokowane / endpoint wyłączony |
| highsandlows.net.au | 200 | 250 | 19 | 76 | UB13-S Gel SD Lyte - Black Coffee / Midn 150.0/300.0 | **ODRZUCONO** | waluta AUD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 19 przecen, 76 z marka), ale ceny byłyby liczone jak PLN |
| hipstore.co.uk | ERR:TimeoutError:The read operation timed out | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError:The read operation timed out — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| hockeyskateboards.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| hoka.com | 410 | 0 | 0 | 0 |  | **ODRZUCONO** | status 410 dla /products.json — zablokowane / endpoint wyłączony |
| houdinisportswear.com | 200 | 250 | 103 | 0 | W's Rollercoaster Bib Pants - En Route R 3900.0/6500.0 | **ODRZUCONO** | 200, 250 prod., przecen 103, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| hp.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| huawei.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| hufworldwide.com | 200 | 250 | 51 | 0 | Parker Velour Long Sleeve Polo Shirt 64.0/80.0 | **ODRZUCONO** | 200, 250 prod., przecen 51, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| hunterboots.com | 200 | 250 | 106 | 0 | Women's Ginny Casual Lace-up Sneakers 79.6/160.0 | **ODRZUCONO** | 200, 250 prod., przecen 106, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| hyperx.com | 200 | 250 | 112 | 0 | HX3D Keycap - Capy Holidays 12.99/14.99 | **ODRZUCONO** | 200, 250 prod., przecen 112, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| icebreaker.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| independenttrucks.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| inov-8.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| insta360.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| intersport.pl | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| invincible.com.tw | 200 | 250 | 18 | 13 | NH . TEE SS-2 1290.0/2580.0 | **ODRZUCONO** | waluta TWD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 18 przecen, 13 z marka), ale ceny byłyby liczone jak PLN |
| irun.fr | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://irun.fr/promotions status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| isleskateboards.com | ERR:TimeoutError:The read operation timed out | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError:The read operation timed out — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| jackwolfskin.com | 200 | 250 | 102 | 0 | REAL STUFF BEANIE 12.0/18.0 | **ODRZUCONO** | 200, 250 prod., przecen 102, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| jbl.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| jcpenney.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| jdsports.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| jimmyjazz.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| jjjjound.com | 200 | 234 | 0 | 6 |  | **ODRZUCONO** | 200, 234 prod., przecen 0, z marka 6 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| joesnewbalanceoutlet.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| journeys.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| juicestore.com | 200 | 246 | 126 | 58 | 001 (Black) 1768.0/2080.0 | **ODRZUCONO** | waluta HKD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (246 prod., 126 przecen, 58 z marka), ale ceny byłyby liczone jak PLN |
| julbo.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| kappa.com | 200 | 250 | 59 | 0 | IDLEN - Skirts - Short - Woman - White-G 24.5/35.0 | **ODRZUCONO** | 200, 250 prod., przecen 59, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| kapten-son.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| kavu.com | 200 | 250 | 199 | 0 | Doe Bay Blanket 47.0/70.0 | **ODRZUCONO** | 200, 250 prod., przecen 199, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| keenfootwear.com | 200 | 250 | 136 | 0 | Women's Newport Slide  |  Drizzle/Englis 57.5/115.0 | **ODRZUCONO** | 200, 250 prod., przecen 136, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| keller-sports.de | 404 | - | - | - |  | **ODRZUCONO** | HTML: https://keller-sports.de/sale status 404, JSON-LD z marka: 0, kotwice Shopware: 0 |
| kickgame.co.uk | 200 | 250 | 129 | 80 | Cleens Pulse Runner 'Graphite' 129.99/189.99 | **DODANO** | 939 ofert w weryfikacji connectorem; GBP; https://kickgame.co.uk |
| kickscrew.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| kicksstore.pl | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://kicksstore.pl/wyprzedaz status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| kickz.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| kickz.de | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| kidsfootlocker.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| kith.com | 200 | 250 | 0 | 8 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 8 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| klattermusen.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| klekt.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| kohls.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| komono.com | 200 | 250 | 1 | 0 | Vita Lavender 48.3/69.0 | **ODRZUCONO** | 200, 250 prod., przecen 1, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| laced.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| lacoste.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| lakai.com | 200 | 225 | 197 | 0 | Cambridge XLK - White Suede Navy Gum 49.0/69.0 | **ODRZUCONO** | 200, 225 prod., przecen 197, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| lapstoneandhammer.com | 200 | 250 | 26 | 122 | AIR JORDAN 14 RETRO (GS) "FOREST GREEN" 95.0/155.0 | **DODANO** | 2944 ofert w weryfikacji connectorem; USD; https://lapstoneandhammer.com/collections/on-sale |
| larssonandjennings.com | 200 | 69 | 66 | 0 | Carré Édition Silver 31mm 89.0/225.0 | **ODRZUCONO** | 200, 69 prod., przecen 66, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| lasportiva.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| lecoqsportif.com | 200 | 210 | 18 | 0 | Chaussettes de sport hautes renforcées 13.3/19.0 | **ODRZUCONO** | 200, 210 prod., przecen 18, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| lego.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| lenovo.com | 503 | 0 | 0 | 0 |  | **ODRZUCONO** | status 503 dla /products.json — zablokowane / endpoint wyłączony |
| levi.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| lg.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| libertylondon.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| limitededt.com | 200 | 250 | 14 | 113 | Fleece Hoodie 'Birch Heather' 111.3/159.0 | **ODRZUCONO** | waluta SGD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 14 przecen, 113 z marka), ale ceny byłyby liczone jak PLN |
| livefastdieyoung.de | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| livestockcanada.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| logitech.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| lovenskate.com | 200 | 79 | 3 | 1 | 'DUNGEON X LOVENSKATE' - T-Shirt 26.0/32.0 | **ODRZUCONO** | prawdziwy connector: 0 ofert (przecenione produkty i produkty z marka to rozłączne zbiory) |
| luisaviaroma.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| lyleandscott.com | 200 | 250 | 2 | 0 | Heat Reactive Shell Jacket 120.0/200.0 | **ODRZUCONO** | 200, 250 prod., przecen 2, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| macys.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| magentaskateboards.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| main-source.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| mainlandskateandsurf.com | 200 | 250 | 4 | 40 | Cookies Utility Smell Proof Rucksack Bac 95.24/126.99 | **DODANO** | 23 ofert w weryfikacji connectorem; USD; https://mainlandskateandsurf.com |
| mammut.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| manifesto-clothing.co.uk | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| marshall.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| medicine.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| meijer.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| merrell.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| millet.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| mizuno.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| mlbshop.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| mltd.com | 200 | 250 | 18 | 22 | 9FORTY A-Frame Camo Snapback 54.99/59.99 | **DODANO** | 172 ofert w weryfikacji connectorem; USD; https://mltd.com |
| modivo.pl | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| monokeleyewear.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| montane.com | 200 | 250 | 22 | 0 | Montane Women's Dart Vest - AW25 18.0/30.0 | **ODRZUCONO** | 200, 250 prod., przecen 22, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| moosejaw.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| moscot.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| mountaingear.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| mrporter.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| msi.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| mvmt.com | 200 | 250 | 189 | 0 | Odyssey II Ceramic Fusion Grey 40mm 172.8/288.0 | **ODRZUCONO** | 200, 250 prod., przecen 189, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| mytheresa.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| nativeskatestore.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| natterjacks.com | 200 | 250 | 17 | 78 | Eagle Bend Cargo Pant - Mushroom 42.5/84.99 | **DODANO** | 1913 ofert w weryfikacji connectorem; GBP; https://natterjacks.com/collections/sale |
| net-a-porter.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| newbalance.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| nhsfunfactory.com | 200 | 250 | 2 | 0 | Motörhead Spade Independent Snapback Hat 21.95/29.95 | **ODRZUCONO** | 200, 250 prod., przecen 2, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| nike.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| nintendo.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| nixon.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| noahny.com | 200 | 250 | 51 | 0 | Wool CPO 498.0/598.0 | **ODRZUCONO** | 200, 250 prod., przecen 51, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| nordstrom.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| nordstromrack.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| norrona.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| norsestore.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| noteshop.co.uk | 200 | 250 | 17 | 13 | Venture V-Lights 5.2 Lo Skateboard Truck 45.6/76.0 | **DODANO** | 581 ofert w weryfikacji connectorem; GBP; https://noteshop.co.uk/collections/sale |
| nothing.tech | 200 | 45 | 9 | 0 | Ear (note) + 1 Year Unlimited Essential 179.0/229.0 | **ODRZUCONO** | 200, 45 prod., przecen 9, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| notre-shop.com | 200 | 240 | 36 | 71 | Chenal Lug Sole Oxford in Black 198.5/288.0 | **DODANO** | 861 ofert w weryfikacji connectorem; USD; https://notre-shop.com/collections/sale |
| nrml.ca | 200 | 250 | 9 | 89 | ANTHONY EDWARDS KIDS EASTER TEE 20.0/40.0 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 9 przecen, 89 z marka), ale ceny byłyby liczone jak PLN |
| oakley.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| octobersveryown.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| office.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| offspring.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| oipolloi.com | 200 | 250 | 0 | 53 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 53 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| on.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| oneill.com | 200 | 250 | 27 | 0 | Star Regular Snow Pants | Black Out 76.99/109.99 | **ODRZUCONO** | 200, 250 prod., przecen 27, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| onenessboutique.com | 200 | 250 | 23 | 86 | Adidas Yung 1 in Glow Green 74.0/130.0 | **DODANO** | 80 ofert w weryfikacji connectorem; USD; https://onenessboutique.com |
| oneplus.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| onlineskateshop.nl | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| opiumparis.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| ortovox.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| outdoorresearch.com | 200 | 238 | 101 | 0 | Women's SuperStrand XT Hoodie 137.5/275.0 | **ODRZUCONO** | 200, 238 prod., przecen 101, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| outdoorxl.com | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://outdoorxl.com/sale status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| packershoes.com | 200 | 250 | 19 | 129 | BADBO 1.1 "CHALK WHITE" 84.0/120.0 | **DODANO** | 785 ofert w weryfikacji connectorem; USD; https://packershoes.com/collections/sale |
| palaceskateboards.com | 200 | 0 | 0 | 0 |  | **ODRZUCONO** | 200, ale pusty katalog (0 produktów w /products.json) |
| palladiumboots.com | 200 | 203 | 179 | 0 | 98578-377-M | REVOLT SANDAL MONO | DUSKY 51.75/75.0 | **ODRZUCONO** | 200, 203 prod., przecen 179, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| paradeworld.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| passportskateboards.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| patagonia.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| peakperformance.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| persol.com | 200 | 250 | 119 | 0 | PO3354S 226.0/452.0 | **ODRZUCONO** | 200, 250 prod., przecen 119, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| petzl.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| philips.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| picture-organic-clothing.com | 200 | 250 | 70 | 0 | Poncho de bain mixte TASMAN 39.0/65.0 | **ODRZUCONO** | 200, 250 prod., przecen 70, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| playstation.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| polar.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| polarskateco.com | 200 | 250 | 32 | 0 | Football Scarf | Squares - Green/Brown 12.0/25.0 | **ODRZUCONO** | 200, 250 prod., przecen 32, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| premierstore.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| primitiveskate.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| privatesportshop.com | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://privatesportshop.com/sale status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| prm.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://prm.com/pl/wyprzedaz status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| protest.eu | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| psyche.co.uk | ERR:TimeoutError:The read operation timed out | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError:The read operation timed out — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| pufferreds.com | 200 | 250 | 0 | 207 |  | **DODANO** | 2550 ofert w weryfikacji connectorem; USD; https://pufferreds.com/collections/markdown |
| puma.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| quartersnacks.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| quasiskateboards.com | 200 | 249 | 87 | 0 | Quasi x Vans Skate Gym-Q [Tan] 35.0/70.0 | **ODRZUCONO** | 200, 249 prod., przecen 87, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| quiksilver.com | 200 | 250 | 36 | 0 | Poles Graphic Pullover Hoodie - Anthraci 24.97/69.0 | **ODRZUCONO** | 200, 250 prod., przecen 36, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| r-gol.com | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://r-gol.com/wyprzedaz-odziezy-lifestyle status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| rab.equipment | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| ray-ban.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| razer.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| reebok.com | 200 | 250 | 166 | 0 | Men's Zig Futaura 1.0 Shoes 49.99/70.0 | **ODRZUCONO** | 200, 250 prod., przecen 166, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| regatta.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| rei.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| renarts.com | 200 | 249 | 4 | 156 | Carhartt WIP Mens OG Detroit Jacket 243.6/348.0 | **DODANO** | 98 ofert w weryfikacji connectorem; USD; https://renarts.com |
| representclo.com | 200 | 250 | 0 | 8 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 8 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| restocks.net | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| rhudesigns.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| ripcurl.com | 200 | 250 | 150 | 0 | Mens Classic Short Sleeve Back Zip Sprin 77.99/129.95 | **ODRZUCONO** | 200, 250 prod., przecen 150, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| rockcitykicks.com | 200 | 250 | 37 | 146 | Nike ACG Radical AirFlow Adjustable Dri- 40.0/65.0 | **DODANO** | 2901 ofert w weryfikacji connectorem; USD; https://rockcitykicks.com/collections/sale |
| rockcreek.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| rollersnakes.co.uk | 200 | 250 | 3 | 16 | Billabong Larry EW Cord Pants Rustic Bro 45.0/70.0 | **DODANO** | 104 ofert w weryfikacji connectorem; GBP; https://rollersnakes.co.uk/collections/sale |
| rsvpgallery.com | 200 | 0 | 0 | 0 |  | **ODRZUCONO** | 200, ale pusty katalog (0 produktów w /products.json) |
| runnersneed.com | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://runnersneed.com/sale status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| runningwarehouse.eu | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| salewa.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| salomon.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| samsung.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sarenza.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| saucony.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| scarpa.com | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| scheels.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| schuh.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| scotch-soda.com | 200 | 250 | 100 | 0 | Girls The Wave Customised Wide Jeans — A 25.2/84.0 | **ODRZUCONO** | 200, 250 prod., przecen 100, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| scottsmenswear.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| seiko.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| selfridges.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sennheiser.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sevenstore.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| shakejunt.com | 200 | 48 | 3 | 0 | Box Logo Heather Gray Tee 15.0/35.0 | **ODRZUCONO** | 200, 48 prod., przecen 3, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| shiekh.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| shoegallerymiami.com | 200 | 183 | 14 | 51 | MITCHELL & NESS NBA SPACE KNIT SWINGMAN  105.0/150.0 | **DODANO** | 47 ofert w weryfikacji connectorem; USD; https://shoegallerymiami.com |
| shoepalace.com | 200 | 250 | 1 | 103 | SP x Keith Haring Heart Face Cropped Wom 24.98/30.0 | **DODANO** | 2376 ofert w weryfikacji connectorem; USD; https://shoepalace.com/collections/sale |
| shoezgallery.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| shopnicekicks.com | 200 | 250 | 7 | 203 | Air Jordan 12 Retro Idols Become Rivals  159.98/215.0 | **DODANO** | 4614 ofert w weryfikacji connectorem; USD; https://shopnicekicks.com/collections/sale |
| shopsimon.com | 200 | 250 | 239 | 0 | Parigi Suede Loafers - Extra Wide Width 449.99/795.0 | **ODRZUCONO** | 200, 250 prod., przecen 239, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| shopwss.com | 200 | 250 | 83 | 144 | Rancher Flag - Mens 119.99/139.99 | **DODANO** | 3215 ofert w weryfikacji connectorem; USD; https://shopwss.com/collections/clearance |
| sickboards.nl | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sierra.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sivasdescalzo.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| size.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sizeer.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| skagen.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| skateamerica.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| skatedeluxe.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| skatehut.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| skatepro.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| skatewarehouse.co.uk | 200 | 250 | 13 | 0 | Enuff Geometric Green Complete Skateboar 114.95/121.95 | **ODRZUCONO** | 200, 250 prod., przecen 13, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| skatewarehouse.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| slamjamsocialism.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| smartwool.com | 200 | 235 | 56 | 0 | Knit Mitt 16.8/28.0 | **ODRZUCONO** | 200, 235 prod., przecen 56, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| smithoptics.com | 200 | 243 | 117 | 0 | Hardline Mips® - Past Season 270.0/450.0 | **ODRZUCONO** | 200, 243 prod., przecen 117, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| sneak-a-venue.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| sneaker.de | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sneakerbaas.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sneakerdistrict.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sneakerjunkies.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| sneakerpolitics.com | 200 | 250 | 70 | 86 | Politics TX Plate Tee - White 15.0/40.0 | **DODANO** | 1508 ofert w weryfikacji connectorem; USD; https://sneakerpolitics.com/collections/sale |
| sneakersnstuff.com | 200 | 225 | 11 | 147 | Rumble In The Jungle T-Shirt 45.0/65.0 | **DODANO** | 5004 ofert w weryfikacji connectorem; EUR; https://sneakersnstuff.com/collections/sale |
| sneakerstudio.pl | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://sneakerstudio.pl/wyprzedaz status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| sneepcrew.com | 200 | 24 | 16 | 0 | Legacy "Cholo" 89.0/149.0 | **ODRZUCONO** | 200, 24 prod., przecen 16, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| snipes.com | 410 | 0 | 0 | 0 |  | **ODRZUCONO** | status 410 dla /products.json — zablokowane / endpoint wyłączony |
| snipes.de | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| snipes.fr | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| snowleader.com | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://snowleader.com/en/sale status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| snowpeak.com | 200 | 250 | 36 | 0 | Fire Tool Set Pro. 69.96/99.95 | **ODRZUCONO** | 200, 250 prod., przecen 36, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| socalskateshop.com | ERR:TimeoutError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| socialstatuspgh.com | 200 | 250 | 19 | 112 | RIPPLE 54.0/90.0 | **DODANO** | 822 ofert w weryfikacji connectorem; USD; https://socialstatuspgh.com/collections/final-sale |
| soleacademy.net | 200 | 250 | 93 | 168 | New Balance 9060 - Blue/Orange/Green U90 5877.0/9795.0 | **ODRZUCONO** | waluta PHP nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 93 przecen, 168 z marka), ale ceny byłyby liczone jak PLN |
| solebox.at | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| solebox.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| solebox.fr | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| soleclassics.com | 200 | 250 | 3 | 161 | Youth Nike Dunk Low 'Dusty Cactus' 63.0/90.0 | **DODANO** | 26 ofert w weryfikacji connectorem; USD; https://soleclassics.com |
| solefly.com | 200 | 250 | 33 | 170 | WMNS Nike Pegasus Premium ESS 199.99/220.0 | **DODANO** | 2791 ofert w weryfikacji connectorem; USD; https://solefly.com/collections/sale |
| solesupply.eu | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| soletrader.co.uk | 429 | 0 | 0 | 0 |  | **ODRZUCONO** | status 429 dla /products.json — zablokowane / endpoint wyłączony |
| sonos.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sotostore.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| spartoo.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| spitfirewheels.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sport-bittl.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://sport-bittl.com/sale status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| sport-conrad.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://sport-conrad.com/sale status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| sportano.pl | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://sportano.pl/sport?wyprzedaze=1 status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| sportofino.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sportscheck.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://sportscheck.com/sale/ status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| sportsdirect.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| sportsshoes.com | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://sportsshoes.com/sale status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| ssense.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| stadiumgoods.com | 200 | 250 | 13 | 59 | LeBron 19 "Strive For Greatness" CZ0203  106.0/200.0 | **DODANO** | 3105 ofert w weryfikacji connectorem; USD; https://stadiumgoods.com/collections/sale |
| startfitness.co.uk | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://startfitness.co.uk/sale status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| steelseries.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| steepandcheap.com | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| stickabush.com | 200 | 250 | 0 | 198 |  | **DODANO** | 431 ofert w weryfikacji connectorem; EUR; https://stickabush.com/collections/streetwear-sale |
| stockx.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| streetsupply.pl | ERR:RemoteDisconnected | - | - | - |  | **ODRZUCONO** | HTML: https://streetsupply.pl/wyprzedaz status ERR:RemoteDisconnected, JSON-LD z marka: 0, kotwice Shopware: 0 |
| stussy.com | 200 | 250 | 0 | 31 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 31 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| summithut.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| sunbuddieseyewear.com | 200 | 90 | 33 | 0 | Junior Deep Purple 400.0/1400.0 | **ODRZUCONO** | 200, 90 prod., przecen 33, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| supplystore.com.au | 200 | 250 | 16 | 41 | RIPSTOP OVERLAY XL TOTE BAG 129.95/259.95 | **ODRZUCONO** | waluta AUD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 16 przecen, 41 z marka), ale ceny byłyby liczone jak PLN |
| suprafootwear.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| supremenewyork.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| suunto.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| svd.com | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| swatch.com | ERR:TimeoutError:The read operation timed out | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError:The read operation timed out — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| sweatshop.co.uk | ERR:TimeoutError | - | - | - |  | **ODRZUCONO** | HTML: https://sweatshop.co.uk/sale status ERR:TimeoutError, JSON-LD z marka: 0, kotwice Shopware: 0 |
| tactics.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| target.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| tessuti.co.uk | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| tgmskateboards.com | 200 | 250 | 1 | 2 | Krown Longboard Complete Elite Drop Thro 64.95/82.95 | **ODRZUCONO** | 200, 250 prod., przecen 1, z marka 2 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); najlepsza kolekcja sale: /sale/ prod. 250, przecen 248, z marka 3 |
| the-broken-arm.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| thebossshop.dk | 200 | 250 | 60 | 12 | Vans Logo Track Suit YOUTH - Black 400.0/749.0 | **DODANO** | 9 ofert w weryfikacji connectorem; DKK; https://thebossshop.dk |
| thechimpstore.com | 402 | 0 | 0 | 0 |  | **ODRZUCONO** | status 402 dla /products.json — zablokowane / endpoint wyłączony |
| thehipstore.co.uk | ERR:JSONDecodeError | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:JSONDecodeError — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| thelaststep.fr | 200 | 250 | 16 | 188 | Air Jordan Legacy 312 Low Chicago Red 60.0/140.0 | **DODANO** | 365 ofert w weryfikacji connectorem; EUR; https://thelaststep.fr |
| thenorthface.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| theoutnet.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| therealreal.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| thinkempire.com | 200 | 250 | 1 | 10 | Wavy Classic Jeans 57.48/114.95 | **ODRZUCONO** | waluta CAD nieobsługiwana przez FX skanera (tylko PLN/EUR/GBP/USD/DKK/SEK/NOK/CHF/CZK); sklep działał (250 prod., 1 przecen, 10 z marka), ale ceny byłyby liczone jak PLN |
| thrasher.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| timberland.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| timex.com | 200 | 250 | 146 | 0 | Expedition Multifunction 43mm Silicone S 63.7/91.0 | **ODRZUCONO** | 200, 250 prod., przecen 146, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| tiso.com | 403 | - | - | - |  | **ODRZUCONO** | HTML: https://tiso.com/sale status 403, JSON-LD z marka: 0, kotwice Shopware: 0 |
| tissotwatches.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| titolo.ch | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| titus-shop.com | 200 | 143 | 87 | 24 | Replacement Lens Goggle Four 15.99/32.95 | **ODRZUCONO** | duplikat: ta sama sieć co titus.de — dodano tylko titus.de |
| titus.de | 200 | 142 | 86 | 24 | Replacement Lens Goggle Four 15.99/32.95 | **DODANO** | 330 ofert w weryfikacji connectorem; EUR; https://titus.de/collections/sale |
| tommy.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| topoathletic.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| tradeinn.com | 200 | - | - | - |  | **ODRZUCONO** | HTML: https://tradeinn.com/outlet status 200, JSON-LD z marka: 0, kotwice Shopware: 0 |
| transalpino.co.uk | 200 | 250 | 0 | 0 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| trendtvision.com | 200 | 250 | 7 | 0 | Slim Tee – Mix & Match 63.84/79.8 | **ODRZUCONO** | 200, 250 prod., przecen 7, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| trophyroomstore.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| uebervart.de | ERR:RemoteDisconnected:Remote end closed connection without response | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected:Remote end closed connection without response — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| ugg.com | 410 | 0 | 0 | 0 |  | **ODRZUCONO** | status 410 dla /products.json — zablokowane / endpoint wyłączony |
| umbro.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| undefeated.com | 200 | 250 | 63 | 112 | NIKE X KOBE ALPHA ELITE 2.0 BATTING GLOV 30.0/50.0 | **DODANO** | 3057 ofert w weryfikacji connectorem; USD; https://undefeated.com/collections/sale |
| unionlosangeles.com | 200 | 250 | 44 | 58 | First String Chuck Taylor All Star (Ches 100.0/250.0 | **DODANO** | 143 ofert w weryfikacji connectorem; USD; https://unionlosangeles.com |
| upthere.com.au | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| urbanjunglestore.com | 200 | 250 | 181 | 208 | Therma-Fit Pacer Sphere Midweight Runnin 20.0/40.0 | **DODANO** | 2259 ofert w weryfikacji connectorem; EUR; https://urbanjunglestore.com |
| vanmildert.com | ERR:TimeoutError:The read operation timed out | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:TimeoutError:The read operation timed out — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| vans.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| veja-store.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| vestiairecollective.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| volcom.com | 200 | 243 | 40 | 0 | Men's Wrecking Short Sleeve Tee 22.5/30.0 | **ODRZUCONO** | 200, 243 prod., przecen 40, z marka 0 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| vooberlin.com | 200 | 250 | 0 | 99 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 99 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| wahoofitness.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| walmart.com | 412 | 0 | 0 | 0 |  | **ODRZUCONO** | status 412 dla /products.json — zablokowane / endpoint wyłączony |
| warbyparker.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| wearebraindead.com | 200 | 250 | 58 | 11 | Brain Dead x Coach Striped Camp Shirt -  125.0/250.0 | **DODANO** | 143 ofert w weryfikacji connectorem; USD; https://wearebraindead.com/collections/sale |
| wearecivil.com | 200 | 250 | 0 | 50 |  | **ODRZUCONO** | 200, 250 prod., przecen 0, z marka 50 — za mało przecenionych produktów z marek whitelisty (connector zwróciłby 0 ofert); nie znaleziono dobrej kolekcji sale |
| wellgosh.com | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | ERR:RemoteDisconnected — połączenie zrywane/timeout (bot protection / brak dostępu z IP serwerowni) |
| wethenew.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| wishatl.com | 200 | 250 | 3 | 175 | Printed Hoodie 105.0/347.0 | **DODANO** | 477 ofert w weryfikacji connectorem; USD; https://wishatl.com/collections/on-sale |
| woei.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| woodwood.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| woovin.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| workingclassheroes.co.uk | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| worldbox.pl | ERR:RemoteDisconnected | 0 | 0 | 0 |  | **ODRZUCONO** | HTML: https://worldbox.pl/wyprzedaz status 404, JSON-LD z marka: 0, kotwice Shopware: 0 |
| xbox.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| xhibition.co | 200 | 250 | 51 | 73 | Women's Air Jordan 1 Retro High OG 92.5/185.0 | **DODANO** | 766 ofert w weryfikacji connectorem; USD; https://xhibition.co/collections/sale |
| xiaomi.com | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| yardsale.co.uk | 200 | - | - | - |  | **ODRZUCONO** | 200, ale /products.json nie zwraca JSON Shopify (sklep nie jest na Shopify) |
| yoox.com | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| zalando.pl | 403 | 0 | 0 | 0 |  | **ODRZUCONO** | status 403 dla /products.json — zablokowane / endpoint wyłączony |
| zappos.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| zumiez.ca | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |
| zumiez.com | 404 | 0 | 0 | 0 |  | **ODRZUCONO** | status 404 dla /products.json — zablokowane / endpoint wyłączony |

## Odrzucone — podsumowanie powodów

| powód | liczba |
|---|---|
| 404 dla /products.json (nie Shopify albo wyłączony endpoint) | 119 |
| blokada: 401/403/410/429/5xx dla /products.json | 112 |
| 200, brak przecenionych produktów z marek whitelisty | 83 |
| połączenie zrywane / timeout (bot protection) | 78 |
| HTML: brak parsowalnych ofert / blokada strony wyprzedaży | 33 |
| 200, ale /products.json nie zwraca JSON Shopify | 22 |
| waluta nieobsługiwana przez FX (CAD/AUD/HKD/TWD/MYR/PHP/SGD) | 13 |
| duplikat (ta sama sieć / identyczny katalog) | 3 |
| 200, pusty katalog (0 produktów) | 2 |
| prawdziwy connector: 0 ofert | 1 |

## Rekomendacje (poza zakresem tego zadania)

- Największe butiki UE są zablokowane dla IP serwerowni, ale działają z polskiego IP: Footshop, BSTN, Solebox, 43einhalb, Titolo, Hanon, SVD, Kickz, Sivasdescalzo, Footpatrol, Offspring, Size?, Schuh — kandydaci do `stores_local.yaml` / jednorazowego przebiegu lokalnego u Oskara.
- 13 działających sklepów w CAD/AUD/HKD/TWD/MYR/PHP/SGD (m.in. NRML, Haven, Deadstock, Limited Edt, Juice Store, Crossover, Supply, Sole Academy) stanie się użytecznych, jeśli FX w `scanner/pipeline.py` / `rules.yaml` obejmie te waluty (zmiana kodu + progów — do decyzji osobno).
- Sklepy marek własnych spoza whitelisty (Reebok, Palladium, Kappa, Ellesse, DC, Etnies, Lakai, Volcom, Rip Curl, Gramicci, Kavu, Smith, Persol, MVMT, Timex, HyperX i inne) mają duże przeceny, ale connector odrzuca je z braku marki z `BRANDS` — ich dodanie wymagałoby rozszerzenia whitelisty marek w `scanner/models.py`.

---

## Uzupełnienie 9.12.2026 — rozszerzenie FX i dodatkowe weryfikacje (poza raportem głównym)

Cel 150 sklepów nie został osiągnięty w raporcie głównym (137), bo 13 działających sklepów odrzucono tylko z powodu walut. Rozwiązano to rozszerzeniem FX w kodzie:

- `scanner/pipeline.py::fetch_rates` — dodano CAD, AUD, HKD, MYR, PHP, SGD (wszystkie w NBP tabela A, kursy na żywo).
- `config/rules.yaml` — fallback_rates dla CAD 2,87 / AUD 2,70 / HKD 0,52 / MYR 0,99 / PHP 0,064 / SGD 3,17 (NBP 9.12.2026) oraz TWD 0,13 (tylko fallback — NBP nie publikuje TWD).
- Nowy test regresji `tests/test_fx.py`: każda waluta w `stores.yaml` / `stores_local.yaml` musi mieć kurs zapasowy — żeby nigdy więcej obca waluta nie była liczona jak PLN.

Zweryfikowano prawdziwym connectorem (dodatkowe sprawdzenie, ten sam kod co w raporcie):

| sklep | waluta | ofert | decyzja |
|---|---|---|---|
| capsuletoronto.com | CAD | 11 | DODANO |
| crossoverconceptstore.com | MYR | 109 | DODANO |
| deadstock.ca | CAD | 1319 | DODANO |
| havenshop.ca/collections/sale | CAD | 44 | DODANO |
| juicestore.com | HKD | 478 | DODANO |
| limitededt.com | SGD | 273 | DODANO |
| nrml.ca | CAD | 58 | DODANO |
| soleacademy.net | PHP | 536 | DODANO |
| supplystore.com.au | AUD | 18 | DODANO |
| thinkempire.com/collections/sale | CAD | 103 | DODANO |
| extrabutterny.com | USD | 52 | DODANO |
| evo.com | USD | 46 | DODANO |
| courtsidesneakers.com | CAD | 0 | odrzucono (0 ofert w connectorze) |
| highsandlows.net.au | AUD | 0 | odrzucono (0 ofert w connectorze) |
| invincible.com.tw | TWD | 0 | odrzucono (0 ofert + tylko fallback FX) |

Dodatkowo przetestowano: kith.com, bodega.com, livestock.ca, offthehook.ca, exclucity.com, shiekh.com, jimmyjazz.com, eblens.com, sneakerroom.com, thehipstore.co.uk, oipolloi.com, woodwood.com, absolute-snow.co.uk, firmamentberlin.com, hervia.com, modes.com — wszystkie 0 ofert w connectorze. Undefeated, Sneaker Politics, Social Status, Notre, Shoe Palace, Wish ATL i Oneness były już w raporcie głównym (zduplikowane wpisy z weryfikacji dodatkowej usunięto).

**Stan końcowy: 149 sklepów chmurowych (111 Shopify + 38 HTML) + 8 lokalnych (6 włączonych).** Celu 150 zabrakło o 1 sklep — pula ~540 przetestowanych domen jest wyczerpana. Uczciwie: 149 to maks, co da się dziś zweryfikować z IP serwerowni.

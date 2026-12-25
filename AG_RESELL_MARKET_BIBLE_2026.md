# 📖 BIBLIA RESELLU SNEAKERSÓW 2026 — PL / EU + TOP 150 SKU BENCHMARKS

**Repozytorium:** Perełki Resell Engine (`ag-resell-finance-polish`) • **Baza referencyjna:** `data/resell_benchmarks.json` (**150 modeli SKU**, 6 marek) • **Stan:** Grudzień 2026
**Metodologia cen:** Rynek PL/EU 2026 (Vinted PL, OLX, Allegro Lokalnie, StockX EU, GOAT, Klekt/Restocks), pary **DS (Deadstock, nowe w pudełku)**, podatek **ryczałt 3%**, progi `break_even_buy_pln` (zysk netto = 0 zł) oraz `target_buy_pln` (min. +70 zł / 25% ROI dla HOT; +80 zł / 30% ROI dla MID; +95 zł / 40% ROI dla BRICK) przeliczone automatycznie przez `scripts/platform_fees.js`.

---

## 0. Architektura Zyskownego Resellu w Polsce i UE (2026)

### Dwa główne silniki zarabiania w 2026 roku
1. **Silnik 1 — EU / PL Retail Arbitrage (powtarzalny cashflow, 0 losowości):**
   - Zakup na sezonowych wyprzedażach, flash-sale i kodach rabatowych w sklepach **Tier 1 / Tier 2 z UE** (0% cła, 0 zł dopłaty VAT: **BSTN, Asphaltgold, SNS, SVD, Footshop, Queens, AFEW, Overkill, 43einhalb, eobuwie, MODIVO, Sizeer, PRM, Distance, Sportano**) i szybka odsprzedaż na **Vinted PL** (0% prowizji sprzedającego) lub **StockX/Klekt**.
   - Królowie arbitrażu 2026: **adidas Terrace** (Samba OG, Spezial, Gazelle Indoor/Bold, SL 72), **Y2K Mesh Runners** (New Balance 9060 / 2002R / 1906R / 990v6, Asics Gel-Kayano 14 / Gel-NYC / GT-2160, Nike Vomero 5 / P-6000) oraz **Gorpcore** (Salomon XT-6 GTX / ACS Pro).
2. **Silnik 2 — Hype Drops, Kolaboracje & Selektywny DS Hold:**
   - Ograniczona podaż lub zamknięta produkcja: **Air Jordan 4 Retro**, **AJ1 Low OG Travis Scott**, **Nike Kobe 4/6 Protro**, **SB Dunk Low Pro collabs**, **Yeezy post-production** (Slide, Foam RNNR, 350 V2 Zebra, 700 Wave Runner), **Asics Kayano 14 JJJJound**, **NB 2002R/1906D Protection Pack**.
   - **Złota zasada doboru platformy:** pary **≤ 900–1000 zł** sprzedawaj na **Vinted PL** (najwyższy zysk netto dzięki 0% prowizji); pary **> 1000 zł** i modele o ryzyku `extreme` (Travis, AJ4, Kobe, SB Dunk collabs, Yeezy 700/350) kieruj na **StockX EU / Klekt / GOAT** — uwierzytelnianie chroni przed oszustwami zwrotowymi (*return swap scam*) i zbijaniem ceny przez obawy kupujących.

### Mapa 6 marek i krytycznych pułapek rozmiarowych (`scripts/brand_size_matrix.js`)

| Marka | Liczba SKU w Top 150 | Skala EU | UK vs US Men | WMNS vs MENS | Strefa HOT (M / W) | Najdroższa pułapka rozmiarowa |
|---|---:|---|---|---|---|---|
| **Nike** | **40** | Połówki (`.5`) | `UK = US M - 1.0` | `+1.5 US` | M: `42–45` / W: `37.5–40.5` | GS kończy się na EU 40 (`7Y`); US 10W = tylko EU 42! |
| **Air Jordan** | **32** | Połówki (`.5`) | `UK = US M - 1.0` | `+1.5 US` | M: `42–45` / W: `37.5–40` & `42–44.5` | GS (`408452`, `575441`) i AJ1 Mid (`554724`) sprzedawane jako High OG |
| **adidas & Yeezy** | **30** | Ułamki `1/3`, `2/3` | `UK = US M - 0.5` | `+1.0 US` | M: `42–45 1/3` / W: `37 1/3–40 2/3` | Brak `.5` EU; Yeezy sizing `+0.5/+1 US`; Junior `J` mylone z damskimi |
| **New Balance** | **22** | Pomija `41 / 43.5 / 46` | `UK = US M - 0.5` | `+1.5 US` | Unisex: `37.5–40` & `42–45` | **NB UK 9 = EU 43** (u Nike UK 9 = EU 44!); brak EU 43.5 i 46 |
| **Asics** | **14** | Pomija `41 / 43 / 45.5` | `UK = US M - 1.0` | `+1.5 US` | Unisex: `37.5–40` & `42–45` | **Brak EU 43** (US 9.5 = EU 43.5); ćwiartki CM (`25.25`, `28.25`) są poprawne |
| **Salomon** | **12** | Ułamki `1/3`, `2/3` | `UK = US M - 0.5` | `+1.0 US` | Unisex: `38–40 2/3` & `42 2/3–45 1/3` | Wąskie kopyto EndoFit/GTX — klienci biorą `+0.5 US / +2/3 EU` w górę |
| **RAZEM** | **150** | — | — | — | — | **100% pokrycia w `brand_size_matrix.js` i `quick_flip.html`** |

### Żelazne reguły finansowe i podatkowe w Polsce (2026)
- **Import UK (Brexit) vs UE:** zakupy ze strefy **EUR** (DE/FR/ES/IT/NL/CZ/SE/DK) mają **0% cła i 0 zł VAT importowego**. Zakupy z **UK w GBP bez DDP** (np. Footpatrol UK, size? UK) wymagają doliczenia **23% VAT PL + opłaty agencji celnej DHL/UPS (~65–75 zł)**, a powyżej **150 EUR** dodatkowo **16,9% cła** (obuwie tekstylne/syntetyk) lub **8,0%** (skóra) — zawsze przepuszczaj oferty UK przez `scripts/import_cost_calc.js`!
- **Podatki PL (NDG 2026 / DAC7 / JDG):** monitoruj przychód kwartalny (limit NDG 2026 = **10 813,50 zł / kwartał**, progi alarmowe 70% / 85% / 95%) i próg raportowania platform **DAC7** (30 transakcji lub >2000 EUR rocznie na platformie) przez `scripts/resell_tax_pl.js`.
- **Koszt zamrożenia kapitału:** przy budżecie 2 000–5 000 zł nie mroź pieniędzy w Brick/GR na 6 miesięcy — celuj w **Quick Flip (3–12 dni)** z maksymalnym *Annualized ROI* (`scripts/hold_vs_flip_advisor.js` + `scripts/capital_allocator.js`).

---

## 1. NIKE — Analiza Rynku 2026, Checklista Legit-Check & Top 40 SKU

### 1.1 Dynamika rynku Nike 2026 (PL / EU)
- **Liderzy marży i rotacji (Drop + Premium):**
  - **Nike Kobe 4/6 Protro** (*Reverse Grinch* `FV4921-600`, *Grinch* `CW2190-300`, *Italian Camo* `FQ3546-001`, *Girl Dad* `FQ3545-300`) — najwyższa marża w segmencie performance/collector (1140–3100 zł). Wyjątek rozmiarowy: duże rozmiary koszykarskie **EU 45.5–47.5** na StockX/GOAT często mają premię zamiast dyskonta.
  - **SB Dunk Low Pro** — kolaboracje (*Jarritos* `FD0860-001`, *Yuto Horigome* `FQ1180-001`) to stabilne blue chipy; *J-Pack Chicago* (`BQ6817-600`), *Court Purple* (`BQ6817-500`) i seria Orange Label Gum (`CD2563-006`, `CD2563-101`) rotują w 4–6 dni.
  - **Shox TL & Air Max Plus TN** — europejski fenomen 2025–2026; *Shox TL Triple Black* (`AV3595-002`), *White Silver (W)* (`AR3566-100`) oraz *TN Triple Black / White / Voltage Purple* znikają z Vinted PL w 3–5 dni.
  - **Zoom Vomero 5 & P-6000** — *Supersonic* (`FN7649-110`) trzyma premię ponad retail, a GR-owe Vomero 5 i P-6000 z wyprzedaży EU to pewny, powtarzalny obrót.
  - **AF1 Supreme / NOCTA & Air Max 95 (Neon / Corteiz)** — stały popyt europejski; AF1 Supreme po każdym restocku (~549 zł) daje powtarzalny flip 700–720 zł.
- **Segment wyłącznie pod arbitraż outletowy / promo (-40% do -55%):** *Dunk Low GR* (Panda, Grey Fog, Rose Whisper), *AF1 '07 GR* (Triple White/Black), *Air Max 90/97 GR* i *Air Max Dn* — na Vinted sprzedają się poniżej retailu, więc zarabia się wyłącznie przy zakupie w okolicy Target Buy (260–340 zł).

### 1.2 Pułapki GS / WMNS oraz mapa batchy replik Nike
- **Prefiksy GS (max EU 40 / US 7Y — niższa cena o 20–35%):** Dunk Low GS: `CW1590`, `FB9109`; AF1 GS: `DH2920`, `314192`, `FV5951`; Air Max GS: `CD0609` (TN), `905348`/`CJ3906` (AM95), `CD6864` (AM90). **Prefiks GS na rozmiarze EU ≥ 41 = 100% podróbka.**
- **Najgroźniejsze batche replik:** `M batch` (top na Dunk/SB Dunk), `VT batch` (masowy budżet na Dunk GR — Vinted za 200–320 zł), `PK / PK 4.0` i `S2 / TOP` (kolaby SB Dunk + Kobe), `GX` (najgroźniejszy batch na **Kobe 6 Protro** i **Air Max 95 Corteiz/Neon**), `WKB` (często błędnie ma podwójny Zoom zamiast retailowego Zoom Turbo przód + Cushlon pięta w Kobe 6) oraz `GK / H12`.

### 1.3 10-Punktowa Checklista Legit-Check — Nike
1. **Metka rozmiaru (Size Tag):** ostrość czcionki i kerningu Nike, poprawność tabeli `US/UK/EUR/CM`, logiczne okno dwóch dat produkcji (4–12 tyg. odstępu), 9-cyfrowy kod UPC i wyraźny mikro-kod QR.
2. **Pudełko, etykieta, RFID i akcesoria:** właściwy typ pudełka (np. SB Dunk / łuski Kobe), ostry druk termiczny etykiety, wyczuwalny pod światło **chip RFID** pod kodem kreskowym w nowszych rocznikach, faktura bibuły i woreczki na dodatkowe sznurówki (SB/Supreme/NOCTA).
3. **Potrójna zgodność kodu SKU:** kod `XX0000-000` / `000000-000` musi być identyczny na metce lewego buta, prawego buta, etykiecie pudełka i w wyszukiwarce kolorystyki (wyłap podmiany WMNS/GS).
4. **Toebox, perforacja i bryła:** gęste, równe szwy noska, czyste i symetryczne otwory perforacji (w `VT` bywają poszarpane), brak zbyt wysokiego, kanciastego „boxy toebox”.
5. **Haft / branding na pięcie:** brak łączących nitek (*connected stitching*) między literami `N-I-K-E`, brak „pływającego E” (*floating E*), czyste logo `Tn Air`, równe czerwone Box Logo na AF1 Supreme i ostry podpis/Sheath w Kobe.
6. **Szew Strobel i spód wkładki:** po wyjęciu wkładki sprawdź regularny rytm i napięcie szwu strobel, równe paski kleju na spodzie wkładki, kod formy oraz w SB Dunk obecność poduszki Zoom Air pod piętą.
7. **Waga i amortyzacja:** odchylenie wagi >25–40 g od referencji retail to red flag; sprawdź sztywność podeszwy (test ścisku), układ Zoom Turbo + Cushlon w Kobe 6 oraz brak mętnych bąbli w poduszkach TN/AM95/Shox.
8. **Test latarką UV (365 nm):** brak świecących linii traserskich wzdłuż szwów/Swoosha, brak chińskich stempli fabrycznych i asymetrii fluorescencji między butami.
9. **Zapach i materiały:** ostry, słodkawo-chemiczny zapach kleju (*hydrofufu*), plastikowy połysk skóry PU w tanich Dunk/AF1, ząbki cięcia (*widow's peaks*) lub rozmyty gradient łusek TPU w Kobe 6.
10. **Audyt ogłoszenia Vinted/OLX:** cena <45% mediany dla hyped modeli, brak pudełka/dowodu zakupu, zdjęcia na zielonych matach QC (PandaBuy/CNFans) i konta z „pełną rozmiarówką 36–46, wysyłka 14 dni” = automatyczny OMIŃ.

### 1.4 Tabela Benchmarków — Top 40 Nike SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `DD1391-100` | **Dunk Low Retro** — White / Black (Panda) *(alt: `DD1503-101`)* | U | 499 zł | 420 / 385 / 310 zł | 365 zł | **≤ 294 zł** | ~4 dni | VINTED | extreme |
| 2 | `DD1391-103` | **Dunk Low Retro** — Grey Fog / White | U | 499 zł | 460 / 420 / 340 zł | 401 zł | **≤ 322 zł** | ~4 dni | VINTED | extreme |
| 3 | `DD1503-118` | **Dunk Low (W)** — Rose Whisper / White | W | 499 zł | 430 / 390 / 305 zł | 374 zł | **≤ 301 zł** | ~5 dni | VINTED | high |
| 4 | `CD2563-006` | **SB Dunk Low Pro** — Black / White Gum | U | 529 zł | 540 / 495 / 400 zł | 472 zł | **≤ 380 zł** | ~4 dni | VINTED | extreme |
| 5 | `CD2563-101` | **SB Dunk Low Pro** — White / Black Gum | U | 529 zł | 530 / 485 / 395 zł | 463 zł | **≤ 372 zł** | ~4 dni | VINTED | high |
| 6 | `CW2288-111` | **Air Force 1 '07** — Triple White *(alt: `DD8959-100`)* | U | 529 zł | 430 / 395 / 320 zł | 374 zł | **≤ 301 zł** | ~3 dni | VINTED | extreme |
| 7 | `CW2288-001` | **Air Force 1 '07** — Triple Black *(alt: `DD8959-001`)* | U | 529 zł | 420 / 385 / 315 zł | 365 zł | **≤ 294 zł** | ~4 dni | VINTED | extreme |
| 8 | `CJ9179-200` | **Air Force 1 '07 WB** — Flax / Wheat Gum | M | 579 zł | 490 / 450 / 360 zł | 428 zł | **≤ 344 zł** | ~5 dni | VINTED | high |
| 9 | `CN8490-100` | **Air Max 90** — Triple White *(alt: `DQ4071-100`)* | M | 649 zł | 470 / 430 / 340 zł | 410 zł | **≤ 329 zł** | ~6 dni | VINTED | high |
| 10 | `CI3705-001` | **Air Max 95 Essential** — Triple Black *(alt: `DQ3982-001`)* | M | 849 zł | 640 / 590 / 470 zł | 561 zł | **≤ 451 zł** | ~5 dni | VINTED | extreme |
| 11 | `604133-050` | **Air Max Plus TN** — Triple Black | M | 849 zł | 690 / 635 / 510 zł | 606 zł | **≤ 487 zł** | ~4 dni | VINTED | extreme |
| 12 | `CD6404-002` | **P-6000** — Metallic Silver / Flat Pewter *(alt: `CN0149-001`)* | U | 499 zł | 460 / 420 / 335 zł | 401 zł | **≤ 322 zł** | ~4 dni | VINTED | high |
| 13 | `FD0884-025` | **Zoom Vomero 5 (W)** — Photon Dust / Metallic Silver *(alt: `FQ6868-111`)* | W | 699 zł | 580 / 530 / 420 zł | 508 zł | **≤ 408 zł** | ~5 dni | VINTED | high |
| 14 | `FB7921-010` | **Tech Fleece Full-Zip Hoodie** — Black *(alt: `CU4489-010`)* | M | 549 zł | 340 / 305 / 235 zł | 298 zł | **≤ 229 zł** | ~4 dni | VINTED | extreme |
| 15 | `DD1391-102` | **Dunk Low Retro** — University Blue (UNC) | M | 499 zł | 580 / 525 / 410 zł | 508 zł | **≤ 408 zł** | ~5 dni | VINTED | extreme |
| 16 | `DD1503-124` | **Dunk Low (W)** — Cacao Wow / Sail | W | 499 zł | 510 / 460 / 355 zł | 445 zł | **≤ 358 zł** | ~4 dni | VINTED | high |
| 17 | `BQ6817-600` | **SB Dunk Low Pro** — J-Pack Chicago | U | 529 zł | 840 / 760 / 610 zł | 648 zł | **≤ 520 zł** | ~4 dni | STOCKX | extreme |
| 18 | `BQ6817-500` | **SB Dunk Low Pro** — Court Purple | U | 529 zł | 640 / 580 / 460 zł | 561 zł | **≤ 451 zł** | ~5 dni | VINTED | high |
| 19 | `FQ1180-001` | **SB Dunk Low Pro** — Yuto Horigome (Wolf Grey) | U | 599 zł | 1480 / 1340 / 1080 zł | 1183 zł | **≤ 947 zł** | ~4 dni | STOCKX | extreme |
| 20 | `FD0860-001` | **SB Dunk Low Pro** — Jarritos (Phantom / Malachite) | U | 599 zł | 2450 / 2200 / 1780 zł | 1995 zł | **≤ 1597 zł** | ~5 dni | STOCKX | extreme |
| 21 | `CU9225-100` | **Air Force 1 Low SP** — Supreme White | U | 549 zł | 720 / 660 / 540 zł | 633 zł | **≤ 508 zł** | ~3 dni | VINTED | extreme |
| 22 | `CU9225-001` | **Air Force 1 Low SP** — Supreme Black | U | 549 zł | 700 / 640 / 520 zł | 615 zł | **≤ 494 zł** | ~3 dni | VINTED | extreme |
| 23 | `CZ8065-100` | **Air Force 1 Low SP** — NOCTA Certified Lover Boy (White) | U | 699 zł | 760 / 695 / 560 zł | 669 zł | **≤ 537 zł** | ~5 dni | VINTED | extreme |
| 24 | `CT1689-001` | **Air Max 95 OG** — Neon (2020) | M | 849 zł | 1280 / 1160 / 920 zł | 1016 zł | **≤ 813 zł** | ~5 dni | STOCKX | extreme |
| 25 | `FB2709-300` | **Air Max 95 SP** — Corteiz Gutta Green (Sequoia) | M | 849 zł | 1850 / 1680 / 1350 zł | 1477 zł | **≤ 1182 zł** | ~5 dni | Klekt/Restocks | extreme |
| 26 | `DM0028-002` | **Air Max 97 OG** — Silver Bullet (2022) *(alt: `DQ9131-002`)* | U | 849 zł | 790 / 720 / 580 zł | 697 zł | **≤ 558 zł** | ~5 dni | VINTED | high |
| 27 | `BQ4567-001` | **Air Max 97** — Triple Black | M | 849 zł | 620 / 570 / 455 zł | 543 zł | **≤ 437 zł** | ~5 dni | VINTED | high |
| 28 | `604133-139` | **Air Max Plus TN** — Triple White | M | 849 zł | 680 / 625 / 500 zł | 597 zł | **≤ 480 zł** | ~4 dni | VINTED | extreme |
| 29 | `DX0755-500` | **Air Max Plus OG TN** — Voltage Purple (2024) | M | 849 zł | 820 / 750 / 600 zł | 724 zł | **≤ 580 zł** | ~5 dni | VINTED | high |
| 30 | `DV3337-008` | **Air Max Dn** — All Night (Black / Dark Smoke Grey) | M | 749 zł | 560 / 510 / 405 zł | 490 zł | **≤ 394 zł** | ~6 dni | VINTED | medium |
| 31 | `DQ3989-100` | **Air Max 1 '86 OG** — Big Bubble University Red | M | 699 zł | 780 / 710 / 560 zł | 598 zł | **≤ 481 zł** | ~5 dni | STOCKX | high |
| 32 | `FV4921-600` | **Kobe 6 Protro** — Reverse Grinch (Bright Crimson) | M | 849 zł | 1750 / 1580 / 1280 zł | 1409 zł | **≤ 1128 zł** | ~4 dni | STOCKX | extreme |
| 33 | `CW2190-300` | **Kobe 6 Protro** — Grinch (Green Apple / Volt) | M | 849 zł | 3100 / 2780 / 2250 zł | 2539 zł | **≤ 2032 zł** | ~6 dni | STOCKX | extreme |
| 34 | `FQ3546-001` | **Kobe 6 Protro** — Italian Camo (2024) | M | 849 zł | 1320 / 1190 / 960 zł | 1050 zł | **≤ 840 zł** | ~5 dni | STOCKX | extreme |
| 35 | `FQ3545-300` | **Kobe 4 Protro** — Girl Dad (Bicoastal) | M | 849 zł | 1140 / 1030 / 830 zł | 899 zł | **≤ 719 zł** | ~5 dni | STOCKX | high |
| 36 | `FN7649-110` | **Zoom Vomero 5** — Supersonic (White / Black / Sail) | M | 749 zł | 860 / 780 / 620 zł | 665 zł | **≤ 533 zł** | ~5 dni | STOCKX | high |
| 37 | `BV1358-002` | **Zoom Vomero 5** — Anthracite / Triple Black | M | 699 zł | 610 / 555 / 440 zł | 534 zł | **≤ 430 zł** | ~4 dni | VINTED | high |
| 38 | `CD6404-100` | **P-6000** — White / Metallic Platinum | U | 499 zł | 455 / 415 / 330 zł | 396 zł | **≤ 319 zł** | ~4 dni | VINTED | high |
| 39 | `AV3595-002` | **Shox TL** — Black / Metallic Hematite (Triple Black) *(alt: `AR3566-002`)* | U | 799 zł | 760 / 690 / 550 zł | 669 zł | **≤ 537 zł** | ~3 dni | VINTED | extreme |
| 40 | `AR3566-100` | **Shox TL (W)** — White / Metallic Silver | W | 799 zł | 730 / 665 / 530 zł | 642 zł | **≤ 515 zł** | ~4 dni | VINTED | high |

---

## 2. AIR JORDAN — Analiza Rynku 2026, Checklista Legit-Check & Top 32 SKU

### 2.1 Strategia rynku Air Jordan 2026 (PL / EU)
- **Król płynności i wartości — Air Jordan 4 & AJ1 Low OG:**
  - **AJ4 Retro** utrzymuje najsilniejszy popyt organiczny w Europie (szerokie spodnie, wysoka noszalność): *Black Cat* (`CU1110-010`), *Pine Green SB* (`DR5415-103`), *Military Black* (`DH6927-111`), *Frozen Moments (W)* (`AQ9129-001`), *Thunder*, *Military Blue*, *Bred Reimagined* i *White Thunder* dają zarówno szybki flip (3–5 dni), jak i mocną retencję w holdzie.
  - **AJ1 Low OG** wygrywa całorocznym popytem: kolaboracje **Travis Scott** (*Reverse Mocha* `DM7866-162`, *Olive (W)* `DZ4137-106`, *Medium Olive* `DM7866-200`) to najbardziej płynna „twarda waluta” segmentu 2000–5400 zł, a klasyczne GR (*Mocha*, *Black Toe*, *Shadow*) zapewniają powtarzalny obrót na Vinted PL.
- **AJ1 High OG GR & AJ1 Mid:** po wzroście retailu (849 zł High OG / 599–649 zł Mid) zwykłe kolorystyki często lądują poniżej retailu. Na **AJ1 High OG** zarabiaj na klasykach (*Lost & Found*, *Dark Mocha*, *University Blue*) lub skupując promo <550 zł (*UNC Toe*, *Palomino*, *Taxi*, *Black Toe Reimagined*). **AJ1 Mid** traktuj wyłącznie jako szybki flip po zakupie -40% do -55% — zero holda.
- **Sezonowość Q4 (Holiday AJ11 / AJ4 / AJ3):** 7–21 dni po dropie następuje dołek cenowy (*undercutting*) — najlepszy punkt wejścia (lub styczeń–luty Q1); szczyt sprzedaży na **AJ11 High** (*Gratitude*, *Legend Blue*), **AJ3** (*White/Black Cement*) i **AJ4** przypada na 1–18 grudnia oraz po 6–12 mies. od wyprzedania stocku.

### 2.2 Pułapki GS, AJ1 Mid jako High OG i rozmiarówka WMNS
- **Prefiksy GS Jordan (25–45% tańsze od M/W!):** AJ4 GS: `408452`, `FQ8213`, `BQ6931` (**tylko 5 dziurek w przednim plastikowym *waffle tabie* zamiast 9!**); AJ1 High GS: `575441`, `FD1437`; AJ3 GS: `398614`, `DM0967`; AJ11 GS: `378038`; AJ1 Low OG GS: `CZ0858`; AJ5 GS: `440888`; AJ1 Mid GS: `554725`, `DQ8423`.
- **AJ1 Mid sprzedawane jako High OG:** Mid ma SKU `554724` / `DQ8426` / `BQ6472` / `DV0991`, **8 oczek na sznurówki** (High OG ma **9**), **Jumpmana na języku** (High OG ma **NIKE AIR**) i czarne pudełko ze złotym Jumpmanem.
- **Rozmiarówka WMNS (+1.5 US):** `US 10.5W = US 9M = EU 42.5`; damskie AJ4 (*Frozen Moments* `AQ9129-001`) kończą się zazwyczaj na **EU 44.5 (US 12W)** — to właśnie **EU 42–44.5** oraz damskie **EU 37.5–40** generują najwyższe przebitki.
- **Batche replik:** AJ4: `GX` (najgroźniejszy top), `LJR / RFA / Y3`, budżetowe `KX / KZ` (plaga Vinted 450–700 zł); AJ1 High / Travis Low: `LJR`, `PK 4.0`, `FK`, `CVW`; AJ3/AJ5/AJ11: `DF`, `OG`, `Y3`, `LJR`.

### 2.3 10-Punktowa Checklista Legit-Check — Air Jordan
1. **AJ4 — Siatka boczna (Netting/Cage):** musi biec **równolegle po skosie** zgodnie z linią skrzydełka — nigdy pionowo/poziomo jak kratka w tanich replikach; elastyczna, matowa, bez nadlewek TPU.
2. **AJ4 — Backtab „Pop-Up Test” & pięta:** zapiętek wraca natychmiast po odgięciu (uwaga: batch `GX` też zdaje ten test — weryfikuj ostrość logo *Nike Air/Jumpman*, dystans od krawędzi i liczbę otworów w *waffle tabie*).
3. **AJ3 — Elephant Print:** wyraźnie wyczuwalna 3D faktura o stonowanym kontraście szarości/czerni (nie płaski nadruk ani zbyt grube czarne linie), niski i równy panel noska, symetryczne perforacje kołnierza.
4. **AJ1 — Hourglass Shape, Wings Logo & Travis Reverse Swoosh:** widok z tyłu na DS tworzy kształt klepsydry (*hourglass*); głębokie tłoczenie *Wings* (stykające się `R` i `D`); w Travis Low sprawdź osadzenie odwróconego Swoosha w podeszwie, haft `AIR JORDAN` / buźki Cactus Jack i subtelny połysk napisu bocznego.
5. **AJ11 — Patent Leather & Carbon Fiber:** równa krawędź lakierowanego panelu, wycentrowane `23` na pięcie, a pod spodem **prawdziwa twarda płytka z włókna węglowego 3D wyczuwalna pod paznokciem** (nigdy gładki plastik z nadrukiem szachownicy).
6. **AJ5 — Język 3M i „zęby rekina”:** gładki, równy łuk górnej krawędzi języka 3M bez falowania (*wavy tongue*), równomierny odblask flesza i ostre malowanie zębów rekina na podeszwie.
7. **Szew Strobel i spód wkładki:** gęsty, równy ścieg bez bałaganu klejowego, cienkie regularne paski kleju pod wkładką i fabryczny stempel.
8. **Metka rozmiarowa (Size Tag):** zgodność SKU z pudełkiem, kerning `EUR/UK/cm/BR`, kod fabryki (`LN3`, `LN4`, `LNM`, `SZ`, `XC`, `VJ`), logiczne daty produkcji (1–3 mies. przed premierą) i ostry QR.
9. **Pudełko i chip RFID:** właściwa gramatura kartonu, ostry druk termiczny etykiety, wyczuwalny chip RFID pod naklejką, poprawna bibuła i komplet sznurówek.
10. **Zapach kleju, UV 365 nm & płatny LC:** brak ostrego zapachu *hydrofufu* i ukrytych znaczników UV; dla każdej pary >900 zł kupowanej poza StockX/Klekt wykonuj dodatkowo płatny LC (**Legit App / CheckCheck / Poizon**).

### 2.4 Tabela Benchmarków — Top 32 Air Jordan SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `DZ5485-612` | **Air Jordan 1 Retro High OG** — Chicago Lost & Found | M | 849 zł | 1450 / 1320 / 1050 zł | 1158 zł | **≤ 927 zł** | ~4 dni | STOCKX | extreme |
| 2 | `DZ5485-400` | **Air Jordan 1 Retro High OG** — UNC Toe / University Blue | M | 849 zł | 820 / 760 / 610 zł | 724 zł | **≤ 580 zł** | ~6 dni | VINTED | extreme |
| 3 | `DZ5485-106` | **Air Jordan 1 Retro High OG** — Black Toe Reimagined | M | 849 zł | 790 / 730 / 590 zł | 697 zł | **≤ 558 zł** | ~6 dni | VINTED | extreme |
| 4 | `CZ0790-106` | **Air Jordan 1 Retro Low OG** — Black Toe | M | 699 zł | 640 / 590 / 470 zł | 561 zł | **≤ 451 zł** | ~5 dni | VINTED | extreme |
| 5 | `CZ0790-102` | **Air Jordan 1 Retro Low OG** — Mocha | M | 699 zł | 680 / 625 / 500 zł | 597 zł | **≤ 480 zł** | ~4 dni | VINTED | extreme |
| 6 | `DV0991-101` | **Air Jordan 1 Mid (W)** — Black / White (Panda) *(alt: `BQ6472-101`)* | W | 599 zł | 460 / 420 / 330 zł | 401 zł | **≤ 322 zł** | ~6 dni | VINTED | high |
| 7 | `DN3707-100` | **Air Jordan 3 Retro** — White Cement Reimagined | M | 999 zł | 1280 / 1180 / 940 zł | 1016 zł | **≤ 813 zł** | ~4 dni | STOCKX | extreme |
| 8 | `DH6927-111` | **Air Jordan 4 Retro** — Military Black | M | 999 zł | 1480 / 1360 / 1080 zł | 1183 zł | **≤ 947 zł** | ~3 dni | STOCKX | extreme |
| 9 | `FV5029-006` | **Air Jordan 4 Retro** — Bred Reimagined | M | 1049 zł | 1180 / 1080 / 860 zł | 932 zł | **≤ 746 zł** | ~4 dni | STOCKX | extreme |
| 10 | `FQ8138-001` | **Air Jordan 4 Retro** — White Thunder | M | 1049 zł | 1150 / 1060 / 840 zł | 907 zł | **≤ 726 zł** | ~4 dni | STOCKX | extreme |
| 11 | `555088-105` | **Air Jordan 1 Retro High OG** — Dark Mocha | M | 749 zł | 1720 / 1560 / 1240 zł | 1384 zł | **≤ 1108 zł** | ~4 dni | STOCKX | extreme |
| 12 | `555088-134` | **Air Jordan 1 Retro High OG** — University Blue (2021) | M | 749 zł | 1340 / 1210 / 960 zł | 1066 zł | **≤ 853 zł** | ~5 dni | STOCKX | extreme |
| 13 | `DZ5485-020` | **Air Jordan 1 Retro High OG** — Palomino | M | 849 zł | 880 / 800 / 640 zł | 779 zł | **≤ 623 zł** | ~6 dni | VINTED | high |
| 14 | `555088-711` | **Air Jordan 1 Retro High OG** — Taxi / Yellow Toe | M | 849 zł | 850 / 775 / 620 zł | 752 zł | **≤ 601 zł** | ~6 dni | VINTED | high |
| 15 | `DM7866-162` | **Air Jordan 1 Retro Low OG SP** — Travis Scott Reverse Mocha | M | 729 zł | 5400 / 4850 / 4100 zł | 4464 zł | **≤ 3572 zł** | ~4 dni | STOCKX | extreme |
| 16 | `DM7866-200` | **Air Jordan 1 Retro Low OG SP** — Travis Scott Medium Olive | M | 729 zł | 2250 / 2040 / 1720 zł | 1828 zł | **≤ 1463 zł** | ~3 dni | STOCKX | extreme |
| 17 | `DZ4137-106` | **Air Jordan 1 Retro Low OG SP (W)** — Travis Scott Olive | W | 729 zł | 3250 / 2920 / 2420 zł | 2642 zł | **≤ 2114 zł** | ~4 dni | Klekt/Restocks | extreme |
| 18 | `CZ0790-003` | **Air Jordan 1 Retro Low OG** — Shadow | M | 699 zł | 650 / 595 / 475 zł | 570 zł | **≤ 458 zł** | ~5 dni | VINTED | high |
| 19 | `DN3707-010` | **Air Jordan 3 Retro** — Black Cement (2024) | M | 999 zł | 1160 / 1060 / 850 zł | 916 zł | **≤ 733 zł** | ~4 dni | STOCKX | extreme |
| 20 | `FN0344-001` | **Air Jordan 3 Retro SP** — J Balvin Rio | M | 1149 zł | 1620 / 1480 / 1190 zł | 1301 zł | **≤ 1041 zł** | ~6 dni | STOCKX | extreme |
| 21 | `FJ9479-100` | **Air Jordan 3 Retro** — Craft Ivory | M | 999 zł | 960 / 880 / 710 zł | 852 zł | **≤ 682 zł** | ~6 dni | VINTED | high |
| 22 | `CT8532-140` | **Air Jordan 3 Retro** — Midnight Navy | M | 999 zł | 880 / 810 / 650 zł | 779 zł | **≤ 623 zł** | ~8 dni | VINTED | medium |
| 23 | `CU1110-010` | **Air Jordan 4 Retro** — Black Cat | M | 999 zł | 3200 / 2880 / 2350 zł | 2623 zł | **≤ 2099 zł** | ~3 dni | STOCKX | extreme |
| 24 | `FV5029-141` | **Air Jordan 4 Retro** — Military Blue / Industrial Blue | M | 1049 zł | 1240 / 1130 / 910 zł | 983 zł | **≤ 786 zł** | ~4 dni | STOCKX | extreme |
| 25 | `DR5415-103` | **Air Jordan 4 Retro SB** — Nike SB Pine Green | M | 1099 zł | 2150 / 1950 / 1580 zł | 1727 zł | **≤ 1382 zł** | ~4 dni | Klekt/Restocks | extreme |
| 26 | `DH6927-017` | **Air Jordan 4 Retro** — Thunder (2023) | M | 999 zł | 1320 / 1200 / 960 zł | 1050 zł | **≤ 840 zł** | ~4 dni | STOCKX | extreme |
| 27 | `AQ9129-001` | **Air Jordan 4 Retro (W)** — Frozen Moments | W | 999 zł | 1380 / 1240 / 980 zł | 1235 zł | **≤ 988 zł** | ~5 dni | VINTED | extreme |
| 28 | `HF3975-001` | **Air Jordan 5 Retro OG** — Black Metallic Reimagined | M | 999 zł | 1350 / 1220 / 980 zł | 1075 zł | **≤ 860 zł** | ~4 dni | STOCKX | extreme |
| 29 | `FZ5758-004` | **Air Jordan 5 Retro SP (W)** — A Ma Maniére Dawn | W | 1049 zł | 1180 / 1060 / 840 zł | 920 zł | **≤ 736 zł** | ~6 dni | Klekt/Restocks | high |
| 30 | `CT8012-170` | **Air Jordan 11 Retro** — Gratitude / DMP | M | 1099 zł | 1280 / 1170 / 940 zł | 1016 zł | **≤ 813 zł** | ~5 dni | STOCKX | extreme |
| 31 | `CT8012-104` | **Air Jordan 11 Retro** — Legend Blue / Columbia (2024) | M | 1099 zł | 1180 / 1080 / 860 zł | 932 zł | **≤ 746 zł** | ~5 dni | STOCKX | extreme |
| 32 | `FV5104-004` | **Air Jordan 11 Retro Low** — Space Jam | M | 899 zł | 960 / 880 / 700 zł | 852 zł | **≤ 682 zł** | ~6 dni | VINTED | high |

---

## 3. ADIDAS & YEEZY — Analiza Rynku 2026, Checklista Legit-Check & Top 30 SKU

### 3.1 Rynek adidas & Yeezy 2026 (PL / EU)
- **Terrace = najszybszy damski Quick Flip na Vinted PL:** *Samba OG*, *Handball Spezial*, *Gazelle Indoor*, *Gazelle Bold (W)* i *SL 72 OG* generują rekordową płynność 3–5 dni w damskich rozmiarach **EU 37 1/3 – 40 2/3**. Najwyższe przebitki robią sezonowe kolorystyki (*Maroon* `ID0477`, *Aluminium* `IF6562`, *True Pink* `IE0420`, *SL 72 Maroon* `IE3425`) oraz grailowe kolaby (**Samba Wales Bonner Leopard** `IE0578` — ~1350 zł na StockX).
- **Rynek post-Yeezy (zamknięta podaż, zero ryzyka restocku):** czyste pary DS systematycznie drożeją. *Yeezy Slide* (`HQ6448`, `FZ5897`) i *Foam RNNR Onyx* (`HP8739`) to całoroczny Quick Flip 460–540 zł (szczyt wiosna–lato), a *Boost 350 V2 Zebra* (`CP9652`), *Boost 700 Wave Runner* (`B75571`) i *Yeezy 500 Utility Black* (`F36640`) stanowią płynny segment high-ticket (1080–1550 zł DS na StockX/Klekt).

### 3.2 Pułapki rozmiarówki adidas & Yeezy oraz batche replik
- **Francuska skala ułamkowa `1/3` i `2/3`:** brak połówkowych EU (`42.5` / `44.5`) — zawsze kotwicz po US/UK/JP (`US 10.5 M = UK 10 = EU 44 2/3 = JP 285`). Przesunięcie damskie to **`+1.0 US`** (nie +1.5 jak w Nike!).
- **Yeezy Sizing:** 350 V2 i 500 wymagają **+0.5 US** (szeroka stopa +1.0 US); Slide i Foam RNNR produkowane są wyłącznie w pełnych US — kupujący biorą **+1 pełny rozmiar US w górę** (realny HOT przesuwa się do EU 43–46).
- **Pułapka Junior (`J`):** w EU 36–40 uważaj na wersje młodzieżowe (np. Samba OG J `IE3675`/`IE3676`, Campus 00s J `HQ6507`) wystawiane jako dorosłe `B75806`/`HQ8708` — nie przejdą weryfikacji StockX pod dorosłym ART!
- **Batche replik:** Yeezy: `LW` (absolutny top na Slide/Foam/350/700), `OG`, `ZOK`; Terrace: `VT` (masowy budżet Vinted), `M`, `S2` (najgroźniejszy batch na Wales Bonner).

### 3.3 10-Punktowa Checklista Legit-Check — adidas & Yeezy
1. **Metka wewnętrzna (Size Tag) — ART, PO# i `MALE/MÂLE`:** ostra czcionka, równo wyrównane kolumny `US/UK/FR/JP/CHN`, 100% zgodność 6-znakowego `ART` i `PO#` z pudełkiem.
2. **Kod QR na metce:** idealnie ostry z równym marginesem ciszy (w tanich batchach `VT` często rozmyty lub nieczytelny).
3. **Różne numery seryjne L ≠ R (Must-Check!):** dolny ciąg seryjny w **lewym i prawym bucie MUSI się różnić** — identyczny numer w obu butach to natychmiastowy 100% fake.
4. **Etykieta pudełka (EAN/UPC, PO#, RFID):** zgodność `PO#` z metką; wersja EU ma 6 pól rozmiarowych i EAN-13, wersja US ma 3 pola, UPC-12 i chip RFID `INSIDE`.
5. **Zamszowy nosek T-toe (Samba / Spezial / Gazelle):** smukły, symetryczny łuk i gęsty zamsz; batche `VT` mają zbyt szeroki/kwadratowy nosek; w Wales Bonner (`S2`) weryfikuj ręczne deco-stitching na pięcie.
6. **Złoty nadruk boczny i ząbkowane 3 paski:** cienki, równy napis `SAMBA`/`SPEZIAL`/`GAZELLE` idealnie równoległy do pierwszego paska, bez zlewania z szwem.
7. **Campus 00s — jakość zamszu i sztywność pięty:** żywy, gruby zamsz reagujący na dotyk, równe podwójne szwy przy oczkach, ostre tłoczenie Trefoil i sprężysty, nie zapadający się zapiętek.
8. **Yeezy Slide & Foam RNNR — pianka EVA i krawędzie odlewu:** matowa, równomiernie ziarnista, sprężysta pianka EVA bez nadlewek w otworach oraz wyraźne wewnętrzne tłoczenie `YEEZY`.
9. **Yeezy 350 V2 — Boost, pull-tab i fabryczne sznurowanie DS:** nieregularne, sprężyste granulki Boost z potrójnymi kreseczkami; w parach DS obowiązuje symetryczne sznurowanie *outside under inside* (zewnętrzna sznurówka pod wewnętrzną w obu butach).
10. **Szew Strobel, spód wkładki i test UV:** równy ścieg bez kleksów kleju, ostre odlewy na spodzie wkładki i brak fluorescencyjnych pieczątek/linii fabrycznych w świetle UV 365 nm.

### 3.4 Tabela Benchmarków — Top 30 adidas & Yeezy SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `B75806` | **Samba OG** — Cloud White / Core Black | U | 499 zł | 420 / 385 / 310 zł | 365 zł | **≤ 294 zł** | ~3 dni | VINTED | extreme |
| 2 | `B75807` | **Samba OG** — Core Black / Cloud White | U | 499 zł | 410 / 375 / 300 zł | 356 zł | **≤ 287 zł** | ~3 dni | VINTED | extreme |
| 3 | `HQ8717` | **Gazelle Indoor** — Collegiate Green / Gum | U | 499 zł | 430 / 395 / 315 zł | 374 zł | **≤ 301 zł** | ~5 dni | VINTED | high |
| 4 | `IE7002` | **Gazelle Indoor (W)** — Bliss Pink / Core Black | W | 499 zł | 470 / 430 / 340 zł | 410 zł | **≤ 329 zł** | ~4 dni | VINTED | high |
| 5 | `IF6490` | **Handball Spezial (W)** — Earth Strata / Gum | W | 479 zł | 460 / 420 / 330 zł | 401 zł | **≤ 322 zł** | ~4 dni | VINTED | high |
| 6 | `BD7632` | **Handball Spezial** — Light Blue / Gum | U | 479 zł | 430 / 395 / 315 zł | 374 zł | **≤ 301 zł** | ~5 dni | VINTED | high |
| 7 | `HQ8708` | **Campus 00s** — Core Black / Cloud White | U | 499 zł | 420 / 385 / 305 zł | 365 zł | **≤ 294 zł** | ~3 dni | VINTED | extreme |
| 8 | `HQ8707` | **Campus 00s** — Grey Three / Cloud White | U | 499 zł | 410 / 375 / 300 zł | 356 zł | **≤ 287 zł** | ~4 dni | VINTED | high |
| 9 | `IG2132` | **SL 72 RS** — Blue / Cloud White | M | 449 zł | 380 / 350 / 275 zł | 330 zł | **≤ 261 zł** | ~7 dni | VINTED | medium |
| 10 | `HQ6448` | **Yeezy Slide** — Onyx | U | 329 zł | 460 / 420 / 330 zł | 401 zł | **≤ 322 zł** | ~4 dni | VINTED | extreme |
| 11 | `ID0477` | **Samba OG** — Maroon / Cream White Gold | U | 499 zł | 470 / 430 / 335 zł | 410 zł | **≤ 329 zł** | ~4 dni | VINTED | high |
| 12 | `IG1024` | **Samba OG** — Cloud White / Collegiate Green Gum | U | 499 zł | 440 / 400 / 315 zł | 383 zł | **≤ 308 zł** | ~5 dni | VINTED | high |
| 13 | `IE0578` | **Samba Wales Bonner** — Pony Leopard / Cream White | U | 899 zł | 1350 / 1180 / 920 zł | 1075 zł | **≤ 860 zł** | ~4 dni | STOCKX | extreme |
| 14 | `IE1379` | **Samba XLG** — Core Black / Cloud White Gum | U | 549 zł | 460 / 420 / 330 zł | 401 zł | **≤ 322 zł** | ~5 dni | VINTED | high |
| 15 | `HQ8718` | **Gazelle Indoor** — Scarlet / Cloud White Gum | U | 499 zł | 460 / 420 / 330 zł | 401 zł | **≤ 322 zł** | ~4 dni | VINTED | high |
| 16 | `JI2060` | **Gazelle Indoor** — Core Black / Cloud White Gum | U | 499 zł | 450 / 410 / 325 zł | 392 zł | **≤ 315 zł** | ~4 dni | VINTED | high |
| 17 | `HQ6893` | **Gazelle Bold (W)** — Core Black / Cloud White Gum | W | 529 zł | 490 / 445 / 350 zł | 428 zł | **≤ 344 zł** | ~3 dni | VINTED | extreme |
| 18 | `IE0420` | **Gazelle Bold (W)** — True Pink / Collegiate Green Gum | W | 529 zł | 510 / 465 / 360 zł | 445 zł | **≤ 358 zł** | ~4 dni | VINTED | high |
| 19 | `DB3021` | **Handball Spezial** — Core Black / Cloud White Gum | U | 479 zł | 450 / 410 / 325 zł | 392 zł | **≤ 315 zł** | ~3 dni | VINTED | extreme |
| 20 | `BD7633` | **Handball Spezial** — Collegiate Navy / Clear Sky Gum | U | 479 zł | 440 / 400 / 315 zł | 383 zł | **≤ 308 zł** | ~5 dni | VINTED | high |
| 21 | `IF6562` | **Handball Spezial (W)** — Aluminium / Core Black Gum | W | 479 zł | 470 / 430 / 335 zł | 410 zł | **≤ 329 zł** | ~4 dni | VINTED | high |
| 22 | `H03472` | **Campus 00s** — Dark Green / Cloud White | U | 499 zł | 420 / 380 / 300 zł | 365 zł | **≤ 294 zł** | ~5 dni | VINTED | high |
| 23 | `GY0042` | **Campus 00s** — Crystal White / Core Black | U | 499 zł | 425 / 385 / 305 zł | 370 zł | **≤ 297 zł** | ~5 dni | VINTED | high |
| 24 | `IE3425` | **SL 72 OG (W)** — Maroon / Almost Yellow | W | 449 zł | 450 / 405 / 310 zł | 392 zł | **≤ 315 zł** | ~4 dni | VINTED | medium |
| 25 | `IG2133` | **SL 72 RS** — Core Black / Cloud White | M | 449 zł | 410 / 375 / 295 zł | 356 zł | **≤ 287 zł** | ~6 dni | VINTED | medium |
| 26 | `FZ5897` | **Yeezy Slide** — Bone | U | 329 zł | 490 / 445 / 345 zł | 428 zł | **≤ 344 zł** | ~4 dni | VINTED | extreme |
| 27 | `HP8739` | **Yeezy Foam RNNR** — Onyx | U | 399 zł | 540 / 485 / 375 zł | 472 zł | **≤ 380 zł** | ~4 dni | VINTED | extreme |
| 28 | `CP9652` | **Yeezy Boost 350 V2** — Zebra | U | 999 zł | 1180 / 1060 / 840 zł | 932 zł | **≤ 746 zł** | ~5 dni | STOCKX | extreme |
| 29 | `B75571` | **Yeezy Boost 700** — Wave Runner | U | 1299 zł | 1550 / 1400 / 1120 zł | 1242 zł | **≤ 994 zł** | ~5 dni | STOCKX | extreme |
| 30 | `F36640` | **Yeezy 500** — Utility Black | U | 949 zł | 1080 / 980 / 790 zł | 849 zł | **≤ 679 zł** | ~6 dni | STOCKX | extreme |

---

## 4. NEW BALANCE — Analiza Rynku 2026, Checklista Legit-Check & Top 22 SKU

### 4.1 Rynek New Balance 2026 & Arbitraż EU → PL
- **Organiczny popyt całoroczny:** **9060**, **2002R / Protection Pack / GORE-TEX**, **1906R / 1906D**, **990v6 Made in USA** oraz **1000** są w pełni unisex — oba końce siatki (`EU 37.5–40` i `EU 42–45`) rotują w 4–7 dni na Vinted PL.
- **Złoty szlak arbitrażowy (0% cła w UE):** polowanie na wyprzedaże -30% do -55% na **BSTN, Asphaltgold, SVD, Footshop, Solebox** (np. *990v6 Made in USA* kupione za €125–145 ≈ 540–625 zł → sprzedaż DS w PL za 850–920 zł = **+150–230 zł netto/para**).
- **Krytyczne pułapki rozmiarowe:** `UK = US M - 0.5` (**NB UK 9 = US 9.5 = EU 43**, a nie EU 44 jak u Nike!) oraz **brak rozmiarów EU 41, EU 43.5 i EU 46** w tabeli Men/Unisex (ogłoszenie „EU 43.5” lub „EU 46” to błąd lub podróbka!). *990v6* wypada o ok. 0.5 rozmiaru dłużej.
- **Batche replik:** `ZC batch` (top na 2002R Protection Pack i 990v6), `TOP` (masowo na 2002R PP, 1906R/1906D, 9060), `M batch` (1906R/9060/550) i budżetowe `G/DT`.

### 4.2 Checklista Legit-Check — New Balance
1. **Hologram UV (365 nm) na metce języka:** pod światłem UV oryginalna metka NB pokazuje wyraźne, regularne fluoryzujące znaki/hologram `NB`; sprawdź też czcionkę `MFG` i brak nieistniejących rozmiarów `41 / 43.5 / 46`.
2. **Zamsz i postrzępione cięcie (Protection Pack 2002R / 1906D):** gruby, żywy zamsz zmieniający odcień pod palcem i powtarzalne wielowarstwowe cięcia; repliki mają martwy nubuk i przesadnie żółtą podeszwę.
3. **Wykończenie logo `N` i `NB` na pięcie:** równa grubość obwódki `N` z gęstym ściegiem; w 9060 logo `NB` wycentrowane idealnie w trójkątnym okienku TPU; brak łączących nitek (*connected stitching*).
4. **Podeszwa ABZORB / N-ERGY / FuelCell:** matowe, sprężyste kapsuły bez nadlewek z formy; w 990v6 miękka, responsywna pianka **FuelCell** (w replikach twarda i „drewniana”).
5. **Kody `M`/`U` i Made in USA vs Vietnam:** 990v6 (`M990GL6`, `M990BK6`, `U990BB6`) muszą mieć oznaczenie `Made in USA` na języku/etykiecie i ostry haft `990`; pełna zgodność kodu SKU (bez myślników) między pudełkiem a metką.

### 4.3 Tabela Benchmarków — Top 22 New Balance SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `U9060MAC` | **9060** — Sea Salt / White | U | 849 zł | 740 / 680 / 540 zł | 651 zł | **≤ 523 zł** | ~4 dni | VINTED | extreme |
| 2 | `U9060GRY` | **9060** — Rain Cloud / Castlerock | U | 849 zł | 720 / 665 / 530 zł | 633 zł | **≤ 508 zł** | ~5 dni | VINTED | high |
| 3 | `U9060BPM` | **9060** — Triple Black | U | 849 zł | 750 / 690 / 550 zł | 660 zł | **≤ 530 zł** | ~4 dni | VINTED | high |
| 4 | `M2002RDA` | **2002R Protection Pack** — Rain Cloud | U | 799 zł | 980 / 900 / 720 zł | 765 zł | **≤ 612 zł** | ~5 dni | STOCKX | extreme |
| 5 | `ML2002RC` | **2002R** — Grey / Marblehead | U | 699 zł | 560 / 515 / 410 zł | 490 zł | **≤ 394 zł** | ~6 dni | VINTED | high |
| 6 | `M1906RA` | **1906R** — White / Metallic Silver Gold *(alt: `M1906REE`)* | U | 699 zł | 640 / 590 / 470 zł | 561 zł | **≤ 451 zł** | ~5 dni | VINTED | high |
| 7 | `MR530SG` | **530** — White / Silver Navy | U | 499 zł | 420 / 385 / 305 zł | 365 zł | **≤ 294 zł** | ~3 dni | VINTED | extreme |
| 8 | `BB550WT1` | **550** — White / Green | U | 549 zł | 410 / 375 / 295 zł | 356 zł | **≤ 287 zł** | ~8 dni | VINTED | high |
| 9 | `M2002RDB` | **2002R Protection Pack** — Phantom | U | 799 zł | 910 / 840 / 670 zł | 707 zł | **≤ 566 zł** | ~5 dni | STOCKX | extreme |
| 10 | `M2002RDC` | **2002R Protection Pack** — Sea Salt | U | 799 zł | 810 / 740 / 590 zł | 715 zł | **≤ 573 zł** | ~6 dni | VINTED | extreme |
| 11 | `M2002RXD` | **2002R GORE-TEX** — Black / Castlerock | U | 849 zł | 780 / 715 / 570 zł | 688 zł | **≤ 551 zł** | ~5 dni | VINTED | high |
| 12 | `U9060BLK` | **9060** — Black / Castlerock | U | 849 zł | 740 / 680 / 540 zł | 651 zł | **≤ 523 zł** | ~4 dni | VINTED | extreme |
| 13 | `U9060HSA` | **9060** — Quartz Grey / Team Cream | U | 849 zł | 760 / 700 / 560 zł | 669 zł | **≤ 537 zł** | ~4 dni | VINTED | high |
| 14 | `U9060MUS` | **9060** — Mushroom / Mindful Grey | U | 849 zł | 730 / 670 / 530 zł | 642 zł | **≤ 515 zł** | ~5 dni | VINTED | high |
| 15 | `U9060ECA` | **9060** — Ivory Cream / Turtledove | U | 849 zł | 770 / 710 / 565 zł | 679 zł | **≤ 544 zł** | ~4 dni | VINTED | extreme |
| 16 | `M1906DA` | **1906D Protection Pack** — Castlerock / Harbor Grey | U | 799 zł | 860 / 790 / 630 zł | 665 zł | **≤ 533 zł** | ~5 dni | STOCKX | extreme |
| 17 | `M1906RER` | **1906R** — White / Metallic Silver Spruce | U | 699 zł | 660 / 605 / 485 zł | 579 zł | **≤ 465 zł** | ~5 dni | VINTED | high |
| 18 | `M1906RON` | **1906R Action Bronson** — Rosewater | U | 849 zł | 1280 / 1160 / 920 zł | 1016 zł | **≤ 813 zł** | ~5 dni | STOCKX | extreme |
| 19 | `M990GL6` | **990v6 Made in USA** — Grey / Castlerock *(alt: `U990GL6`)* | U | 1099 zł | 900 / 830 / 670 zł | 797 zł | **≤ 638 zł** | ~6 dni | VINTED | high |
| 20 | `M990BK6` | **990v6 Made in USA** — Black / Grey *(alt: `U990BK6`)* | U | 1099 zł | 850 / 780 / 620 zł | 752 zł | **≤ 601 zł** | ~7 dni | VINTED | medium |
| 21 | `U990BB6` | **990v6 Made in USA** — Triple Black | U | 1099 zł | 920 / 845 / 680 zł | 815 zł | **≤ 652 zł** | ~5 dni | VINTED | high |
| 22 | `M1000SL` | **1000** — Silver Metallic / Black | U | 749 zł | 680 / 620 / 495 zł | 597 zł | **≤ 480 zł** | ~5 dni | VINTED | high |

---

## 5. ASICS — Analiza Rynku 2026, Checklista Legit-Check & Top 14 SKU

### 5.1 Rynek Asics SportStyle 2026 & Pułapki Rozmiarowe
- **Król trendu Y2K Mesh Runner:** **Gel-Kayano 14** (*Cream/Black* `1201A019-108`, *Birch* `1201A019-200`, *White/Midnight* `1201A019-105`, *JJJJound* `1201A457-100`), **Gel-NYC** i **GT-2160** dają w 2026 roku 25–45% ROI na arbitrażu EU → PL (zakup na Asphaltgold/Footshop/BSTN za €85–115 → odsprzedaż Vinted PL / StockX po 540–920 zł).
- **Krytyczne pułapki rozmiarowe:** **Asics pomija EU 41, EU 43 oraz EU 45.5!** Kluczowy przelicznik: **US 9.5 = EU 43.5 (27.5 cm)** — wystawiając parę na Vinted podawaj zawsze `EU 43.5 / US 9.5 / 27.5 cm`, żeby przechwycić kupujących szukających „43”. Nietypowe ćwiartki CM na metce (`25.25 cm`, `28.25 cm`) to oryginalny standard fabryczny Asics.
- **Batche replik:** `ZC / TOP / M / PE` na Kayano 14 (zwłaszcza JJJJound i Cream/Black) oraz fala tanich podróbek Kayano 14 i Gel-NYC z AliExpress/DHGate na Vinted (280–420 zł).

### 5.2 Checklista Legit-Check — Asics
1. **Metaliczne panele 3D i Tiger Stripes:** głębokie, satynowo-metaliczne panele z ostrym tłoczeniem (w fejkach płaska, świecąca folia winylowa) i symetryczne, smukłe paski Tiger Stripes; w JJJJound weryfikuj gęstość siatki i delikatność nadruku pięty.
2. **Metka z 12-znakowym kodem `XXXXAXXX-XXX`:** pełny kod (np. `1201A019-105`, `1203A383-100`) zgodny 1:1 z pudełkiem, cienka typografia tabeli `CM | US | EURO` i **brak nieistniejącego `EURO 43`**.
3. **Kapsuły GEL i mostek TRUSSTIC:** półprzezroczyste, lekko elastyczne pod paznokciem kapsuły GEL oraz czysty, matowy mostek *TRUSSTIC* pod łukiem stopy (w replikach twardy malowany plastik z klejem).
4. **Wkładka OrthoLite i ścieg Strobel:** otwartokomórkowa pianka OrthoLite z ostrym nadrukiem logo, pod wkładką gęsty, równy ścieg Strobel bez grubych kleksów kleju i taniej tektury.

### 5.3 Tabela Benchmarków — Top 14 Asics SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `1201A019-108` | **Gel-Kayano 14** — Cream / Black Metallic Plum | U | 699 zł | 880 / 810 / 650 zł | 681 zł | **≤ 546 zł** | ~4 dni | STOCKX | extreme |
| 2 | `1201A789-103` | **Gel-NYC** — Cream / Oyster Grey | U | 649 zł | 620 / 570 / 455 zł | 543 zł | **≤ 437 zł** | ~5 dni | VINTED | high |
| 3 | `1201A256-113` | **Gel-1130** — White / Cloud Grey *(alt: `1201A256-118`)* | U | 499 zł | 470 / 430 / 345 zł | 410 zł | **≤ 329 zł** | ~4 dni | VINTED | high |
| 4 | `1203A275-100` | **GT-2160** — White / Pure Silver | U | 549 zł | 490 / 450 / 360 zł | 428 zł | **≤ 344 zł** | ~6 dni | VINTED | medium |
| 5 | `1201A019-105` | **Gel-Kayano 14** — White / Midnight | U | 699 zł | 790 / 725 / 580 zł | 697 zł | **≤ 558 zł** | ~4 dni | VINTED | extreme |
| 6 | `1201A019-200` | **Gel-Kayano 14** — Birch / Dark Pewter | U | 699 zł | 920 / 840 / 670 zł | 715 zł | **≤ 573 zł** | ~4 dni | STOCKX | extreme |
| 7 | `1201A457-100` | **Gel-Kayano 14 JJJJound** — Silver / White | U | 799 zł | 1850 / 1680 / 1320 zł | 1493 zł | **≤ 1195 zł** | ~5 dni | STOCKX | extreme |
| 8 | `1203A537-100` | **Gel-Kayano 14** — White / Graphite Grey | U | 699 zł | 770 / 705 / 565 zł | 679 zł | **≤ 544 zł** | ~4 dni | VINTED | extreme |
| 9 | `1201A789-020` | **Gel-NYC** — Graphite Grey / Black | U | 649 zł | 640 / 585 / 470 zł | 561 zł | **≤ 451 zł** | ~4 dni | VINTED | extreme |
| 10 | `1203A383-100` | **Gel-NYC** — Ivory / Clay Grey | U | 649 zł | 650 / 595 / 475 zł | 570 zł | **≤ 458 zł** | ~4 dni | VINTED | high |
| 11 | `1203A383-001` | **Gel-NYC** — Black / Clay Grey | U | 649 zł | 610 / 560 / 445 zł | 534 zł | **≤ 430 zł** | ~5 dni | VINTED | high |
| 12 | `1203A275-101` | **GT-2160** — Cream / Black | U | 549 zł | 540 / 495 / 395 zł | 472 zł | **≤ 380 zł** | ~5 dni | VINTED | high |
| 13 | `1203A275-103` | **GT-2160** — White / Shamrock Green | U | 549 zł | 490 / 450 / 360 zł | 428 zł | **≤ 344 zł** | ~6 dni | VINTED | medium |
| 14 | `1201A256-001` | **Gel-1130** — Black / Pure Silver | U | 499 zł | 450 / 410 / 325 zł | 392 zł | **≤ 315 zł** | ~5 dni | VINTED | high |

---

## 6. SALOMON — Analiza Rynku 2026, Checklista Legit-Check & Top 12 SKU

### 6.1 Rynek Salomon Sportstyle 2026 & Sezonowość Gorpcore
- **Najbezpieczniejszy sezonowy Short Hold w 2026:** **XT-6 GORE-TEX** (`L47450600`, `L47445500`), **XT-6** (`L41086600`, `L41252900`, `L41086300`), **ACS Pro** (`L47179900`, `L47179800`, `L47179700`) oraz **XT-4 OG**. Strategia: skup na wiosenno-letnich wyprzedażach (Q2) na SVD/BSTN/Footshop/Sportano za €105–130 (450–560 zł) → sprzedaż w jesienno-zimowym szczycie (Q3–Q4) na Vinted PL za 740–850 zł (**+140–220 zł netto** bez loterii SNKRS).
- **Krytyczne pułapki rozmiarowe:** francuska skala ułamkowa `1/3` i `2/3` (`42 2/3`, `43 1/3`, `44 2/3`, `45 1/3`), `UK = US M - 0.5`, przesunięcie damskie tylko **`+1.0 US`** oraz **wąskie kopyto EndoFit / sztywna membrana GORE-TEX**, przez co klienci kupują realnie o **+0.5 US / +2/3 EU w górę** (strefa najszybszej rotacji to `EU 43 1/3 – 45 1/3`).
- **Ryzyko fake'ów:** bardzo duża fala podróbek XT-6 / XT-6 GTX z AliExpress/DHGate na Vinted (300–480 zł DS bez paragonu, często z podrobioną przywieszką GORE-TEX).

### 6.2 Checklista Legit-Check — Salomon
1. **System Quicklace i kieszonka języka:** cienka, zbita linka kevlarowa gładko przesuwająca się przez stoper z **ostrym, równym napisem `SALOMON`**; płasko wszyta, równa kieszonka *lace pocket* na szczycie języka (w fejkach odstaje i ma krzywe obszycie).
2. **Taśma języka i nadruki TPU (`SALOMON` / `LAB` / `XT-6`):** pionowa kolorowa taśma biegnąca idealnie w osi języka z matowym drukiem; boczny napis `S A L O M O N` na pięcie i oznaczenia `XT-6` / `GORE-TEX` na zgrzewach SensiFit bez rozstrzelenia i przesunięć.
3. **Bieżnik Contagrip, rama ACS & test kropli GORE-TEX:** ostre, głębokie kołki bez nadlewek, wyraźne logo `Contagrip` i sztywny szkielet *Agile Chassis System*; w wersjach **GORE-TEX** kropla wody na siatce musi się perlić zamiast wsiąkać w materiał.
4. **Etykieta pudełka `L4XXXXXXX` i test zapachu:** czarno-szare pudełko Sportstyle z 9-znakowym kodem `L4XXXXXXX` identycznym jak na metce buta oraz ułamkami `1/3`/`2/3` w skali EUR; ostry, duszący zapach rozpuszczalnika ze zgrzewów TPU i cena <450–500 zł za DS XT-6 GTX = natychmiastowy red flag.

### 6.3 Tabela Benchmarków — Top 12 Salomon SKU (PL/EU 2026)

| # | SKU | Model & Kolorystyka | Płeć | Retail | Resell HOT / MID / BRICK | Break-Even HOT | **Target Buy HOT** | Rotacja HOT | Platforma | Ryzyko Fake |
|---:|---|---|---:|---:|---|---:|---:|---:|---|---|
| 1 | `L41086600` | **XT-6** — Black / Phantom | U | 849 zł | 720 / 660 / 530 zł | 633 zł | **≤ 508 zł** | ~5 dni | VINTED | extreme |
| 2 | `L41252900` | **XT-6** — Vanilla Ice / Almond Milk | U | 849 zł | 740 / 680 / 540 zł | 651 zł | **≤ 523 zł** | ~5 dni | VINTED | extreme |
| 3 | `L47179900` | **ACS Pro** — Metal / Frost Gray | U | 899 zł | 760 / 700 / 560 zł | 669 zł | **≤ 537 zł** | ~6 dni | VINTED | high |
| 4 | `L47132900` | **XT-4 OG** — White / Lunar Rock | U | 899 zł | 730 / 670 / 535 zł | 642 zł | **≤ 515 zł** | ~6 dni | VINTED | high |
| 5 | `L47450600` | **XT-6 GORE-TEX** — Black / Ebony / Lunar Rock | U | 949 zł | 840 / 775 / 620 zł | 742 zł | **≤ 594 zł** | ~4 dni | VINTED | extreme |
| 6 | `L47445500` | **XT-6 GORE-TEX** — Safari / Black | U | 949 zł | 830 / 760 / 610 zł | 733 zł | **≤ 587 zł** | ~5 dni | VINTED | extreme |
| 7 | `L41086300` | **XT-6** — White / White / Lunar Rock | U | 849 zł | 730 / 670 / 535 zł | 642 zł | **≤ 515 zł** | ~5 dni | VINTED | extreme |
| 8 | `L41741200` | **XT-6 Expanse** — Black / Ebony / Magnet | U | 799 zł | 660 / 605 / 485 zł | 579 zł | **≤ 465 zł** | ~6 dni | VINTED | high |
| 9 | `L47179800` | **ACS Pro** — Black / Black | U | 899 zł | 770 / 705 / 565 zł | 679 zł | **≤ 544 zł** | ~5 dni | VINTED | high |
| 10 | `L47179700` | **ACS Pro** — White / Vanilla Ice | U | 899 zł | 750 / 690 / 550 zł | 660 zł | **≤ 530 zł** | ~6 dni | VINTED | high |
| 11 | `L47132800` | **XT-4 OG** — Black / Ebony | U | 899 zł | 740 / 680 / 540 zł | 651 zł | **≤ 523 zł** | ~6 dni | VINTED | high |
| 12 | `L47593600` | **Speedcross 3** — Black / Quiet Shade | U | 649 zł | 560 / 515 / 410 zł | 490 zł | **≤ 394 zł** | ~6 dni | VINTED | medium |

---

## 7. Protokół Anty-Scam Vinted/OLX & Komendy Operacyjne Systemu Perełki

### 5-sekundowa bramka bezpieczeństwa przed każdym zakupem na rynku wtórnym
1. **Sprawdź cenę vs `break_even_buy_pln` i `target_buy_pln`:** oferta dla modelu `extreme` fake risk poniżej **45% mediany rynkowej** (np. AJ4 Black Cat za 800 zł lub XT-6 GTX za 340 zł) = automatyczne podejrzenie repliki.
2. **Wymagaj 4 obowiązkowych zdjęć z kartką (nick + data):** (1) metka rozmiarowa obu butów, (2) szew strobel po wyjęciu wkładki + spód wkładki, (3) etykieta pudełka z kodem SKU/EAN, (4) zbliżenie detalu kluczowego dla marki (siatka AJ4 / UV NB / carbon AJ11 / Quicklace Salomon / heel Nike / Boost Yeezy).
3. **Zero płatności poza ochroną kupującego:** nigdy BLIK na telefon / przelew poza Vinted/OLX na koncie bez długiej historii realnych opinii.
4. **Przepuść ofertę 1 kliknięciem przez narzędzia systemu Perełki:**

```bash
# 1. Natychmiastowy skan 20 bezproblemowych sklepów Tier 1 (0 zł infra)
python3 -m scrapers.runner \
  --stores "$(node scripts/store_smoke_matrix.js --tier=1 --print-ids)" \
  --output data/multistore_deals.json --health data/store_health.json

# 2. Ocena pojedynczej okazji 1 kliknięciem (6 platform + cło UK/EU + Top 150 + Anti-Fake)
node scripts/quick_flip_evaluator.js --price 560 --currency PLN --source vinted_pl --sku L47450600 --size "44 2/3"

# 3. Decyzja Quick Flip vs Short/Long Hold + Annualized ROI
node scripts/hold_vs_flip_advisor.js --sku DH6927-111 --size 43 --buy 980 --profit 220 --quarter Q1

# 4. Optymalizacja budżetu zakupowego (Knapsack 0-1 dla 2000 / 5000 / 10000 zł)
node scripts/capital_allocator.js --file data/multistore_deals.json --simulate 2000,5000,10000

# 5. Tygodniowy raport trendów cenowych i zmienności (7d / 30d / 90d)
node scripts/market_movers.js --input data/sku_price_cache.json --format markdown

# 6. Spójny backup SHA-256 krytycznych baz JSON + weryfikacja integralności
node scripts/vault_backup.js backup --out-dir backups --label weekly --keep 10
```

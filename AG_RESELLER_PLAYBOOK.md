# 📘 Perełki Reseller Playbook — Podręcznik Operatora (v8)

> **Dla kogo:** Właściciel / operator skanera **Perełki Unified Resell Master v8** (**43 sklepy** PL/EU/UK/P2P + Web Resell Command Center `npm start`).  
> **Zasada #1 bezpieczeństwa:** To repozytorium jest **PUBLICZNE** — wszystkie klucze (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`) trzymaj **wyłącznie** w lokalnym pliku `.env` (gitignored) lub w GitHub Actions Secrets. Nigdy nie wklejaj tokenów w kod, testy ani commity.

---

## 1. Pre-Flight Checklist (Pierwsze 5 minut po mergu do `main`)

Zanim puścisz pierwszy automatyczny skan w `cron` lub GitHub Actions, odpal 1-komendowy **Live Readiness Switchboard** i **Web Resell Command Center**:

```bash
# 1. Pobierz najnowszy main i utwórz lokalny .env
git checkout main && git pull --ff-only origin main
cp .env.example .env
# Uzupełnij w .env (opcjonalnie): TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DISCORD_WEBHOOK_URL

# 2. Pre-Flight GO / NO-GO (waliduje .env, 43 sklepy, Circuit Breaker, benchmarki + podgląd Sniper --dry-run!)
npm run check:live-ready
# W trybie rygorystycznym (wymaga aktywnego Telegram lub Discord):
npm run check:live-ready -- --strict

# 3. Sprawdź zdrowie wszystkich 43 sklepów i stan Circuit Breakera
npm run scan:health
npm run circuit:status

# 4. Szybki próbny skan + uruchomienie lokalnego Web Resell Command Center (http://127.0.0.1:4343/)
npm run scan:all -- --stores skstore_pl,footshop_eu,slamjam_eu,halfprice_pl,bstn_eu
npm run alerts:dry-run
npm start

# 5. Pełna weryfikacja 709 testów (+ 803 subtestów) i integralności JSON
npm run test:all
```

**Interpretacja werdyktu Switchboardu:**
- **`🟢 GO`** — `.env`, kanały alertów, 43 sklepy, Circuit Breaker i dry-run Sniper są w 100% gotowe.
- **`🟡 GO (Z OSTRZEŻENIAMI)`** — skaner, dashboard i Daily Digest działają w pełni poprawnie, ale brak aktywnego Telegram/Discord (lub wybrane sklepy są w cooldownie).
- **`🔴 NO-GO`** — wykryto krytyczny bloker (np. błędny format tokena/webhooka, literówka w kursie FX typu `430` zamiast `4.30`, uszkodzony JSON lub masowa awaria Circuit Breakera). Napraw pozycje `[BLOKER]` z listy kontrolnej przed startem.

---

## 2. Dzienny Rytm Operatora (15 minut dziennie)

| Pora | Narzędzie / Komenda | Co sprawdzasz i jaką decyzję podejmujesz |
|---|---|---|
| **08:30** | `npm run digest:daily` (Telegram / Discord / Markdown) | Przeglądasz **Top 10 perełek 24h**, błędy cenowe (`PRICE_ERROR`), restocki rozmiarów HOT oraz raport zdrowia 33 sklepów i Circuit Breakera. |
| **Co godzinę (auto)** | `npm run scan:all` + `npm run alerts:send` | Odbierasz **wyłącznie** alerty spełniające progi (`≥100 zł` netto, `≥25% ROI`, rozmiar HOT, Anti-Fake `SAFE`). Zdarzenia `P0_CRITICAL` (`PRICE_ERROR` ≥45% i `HOT_SIZE_RESTOCK`) omijają cooldown! |
| **Podczas ręcznego szukania** | **Quick-Flip Bookmarklet** (`quick_flip.html`) | Przeglądasz Vinted / OLX / eobuwie / BSTN / END / Footpatrol → **1 klik w zakładkę** → natychmiastowy werdykt **`KUP` / `NEGOCJUJ` (z konkretną kwotą kontroferty!) / `OMIŃ`** po cłach, VAT i prowizjach 6 platform. |
| **Po zakupie / sprzedaży** | Zakładka **`💼 Flip Portfolio`** lub `scripts/flip_tracker.js` | Zapisujesz parę (SKU, rozmiar, cena zakupu, sklep). System automatycznie pilnuje **limitu NDG 2026**, **DAC7** oraz aktualizuje **Win-Rate Leaderboard** sklepów i marek. |
| **Raz w tygodniu (niedziela)** | Zakładka **`📅 Hype Calendar & Mapa EU`** + **`🇵🇱 Finanse PL`** | Korygujesz strategię pod nadchodzący szczyt sezonowy (akumulacja vs wyprzedaż stocku) i sprawdzasz wykorzystanie kwartalnego limitu NDG. |

---

## 3. Kalendarz Sezonowy Popytu (Q1–Q4) — Strategia Akumulacji i Sprzedaży

Moduł [`scripts/hype_calendar.js`](scripts/hype_calendar.js) (`npm run hype:calendar`) oraz zakładka **`📅 Hype Calendar & Mapa EU`** w dashboardzie prowadzą przez cały rok:

| Sylwetka | Marka | Q1 (Sty–Mar) | Q2 (Kwi–Cze) | Q3 (Lip–Wrz) | Q4 (Paź–Gru) | Kiedy AKUMULOWAĆ (tani zakup) | Kiedy SPRZEDAWAĆ (szczyt) |
|---|---|---:|---:|---:|---:|---|---|
| **Nike Dunk Low** (Retro / SB) | Nike | 69 | **88** | **88** | **86** | Styczeń–Luty, Lipiec | Kwiecień–Maj, Back-to-School (Sie–Wrz), Grudzień |
| **Air Jordan 1** (High / Low OG) | Jordan | 72 | 85 | 85 | **90** | Styczeń–Luty, Czerwiec–Lipiec (High) | Wrzesień–Grudzień (High), Kwiecień–Sierpień (Low) |
| **Air Jordan 4 Retro** | Jordan | 79 | 86 | **89** | **95** | Luty–Marzec, Lipiec | Sierpień–Wrzesień (BTS), **Listopad–Grudzień (szczyt roku!)** |
| **New Balance 2002R** (Protection Pack) | New Balance | 72 | **88** | 85 | 85 | Styczeń–Luty, Lipiec (EU Sales) | Kwiecień–Maj, Wrzesień–Październik (sucha jesień) |
| **New Balance 9060** | New Balance | 76 | 87 | **90** | **94** | Styczeń–Luty, Lipiec | Sierpień–Grudzień (król Unisex!) |
| **New Balance 1906R / 990v6** | New Balance | 70 | **92** | 87 | 71 | **Listopad–Luty (-40% w EU!)** | Kwiecień–Sierpień (przewiewny mesh) |
| **Asics Gel-Kayano 14 / Gel-NYC / GT-2160** | Asics | 71 | **95** | **90** | 71 | **Grudzień–Luty (wyprzedaże EU)** | Kwiecień–Wrzesień (najwyższe ROI wiosny!) |
| **Salomon XT-6 / GTX / ACS Pro** | Salomon | **84** | 63 | 75 | **96** | **Maj–Lipiec (kontr-sezon -40%!)** | **Wrzesień–Styczeń (deszcz/zima/GTX)** |
| **adidas Samba OG / Gazelle / Spezial** | adidas | 71 | **96** | **89** | 70 | Listopad–Luty (adidas Outlet) | Marzec–Czerwiec (damskie 37 1/3 – 40 2/3!) |
| **adidas Campus 00s** | adidas | 72 | 76 | **88** | **91** | Styczeń–Luty, Maj–Czerwiec | **Sierpień–Wrzesień (BTS)** i Listopad–Grudzień |

**Złota zasada kontr-sezonu:** największe marże (+40–70% ROI) robi się kupując **Salomon XT-6 w czerwcu**, **Asics Kayano 14 / NB 1906R / Samba w styczniu** oraz **AJ4 / NB 9060 / Campus 00s na lipcowym Summer Sale w sklepach EU** przed Back-to-School!

---

## 4. Mapa Opłacalności Rozmiarów EU & Pułapki Marekowe

| Profil sylwetki | Strefa **HOT★** (`+7%` ceny, ~4 dni) | Strefa **HOT** (`+2%`, ~7 dni) | Strefa **MID** (`-8%`, ~16 dni) | Strefa **BRICK** (`-20% do -28%`, 36–55 dni) |
|---|---|---|---|---|
| **Unisex Hype** (Dunk, AJ4, NB 9060) | `38, 38.5, 42.5, 43, 44` | `37.5, 39, 40, 42, 44.5, 45` | `36.5, 40.5, 41, 45.5, 46` | `≤36` oraz `≥47` |
| **Damskie / Terrace** (Samba, Gazelle, Campus) | `37.5, 38, 38.5, 39, 40` | `40.5, 42, 42.5, 43` | `36, 36.5, 41, 44–45` | `≤35.5` oraz `≥45.5` |
| **Męskie Streetwear** (AJ1 High) | `42.5, 43, 44` | `42, 44.5, 45` | `40–41, 45.5–46` | `≤39` (uwaga na GS!) oraz `≥47` |
| **Tech Runner / Trail** (NB 2002R, Kayano 14, XT-6) | `42, 42.5, 43, 44` | `38–39, 41, 44.5, 45` | `37.5, 40–40.5, 45.5–46` | `≤36.5` oraz `≥47` |

**5 pułapek rozmiarowych, które kosztują pieniądze:**
1. **adidas & Salomon ułamki `1/3` i `2/3`:** nie istnieje adidas `42.5` ani `43.5` — odpowiadają im `42 2/3` i `43 1/3`. Salomon ma wąski fason — kupujący biorą `+0.5` wyżej (`42 2/3`–`45 1/3`).
2. **Asics brak `EU 41`:** rozmiarówka skacze `40.5 → 41.5 → 42 → 42.5 → 43.5 → 44`. Zawsze porównuj po długości wkładki **CM / US**!
3. **Nike / Jordan `GS / TD / PS / Youth / Jr`:** rozmiar `EU 38.5 GS` jest tańszy w skupie i ma mniejszy resell niż `EU 38.5 WMNS` (inna jakość skóry i kod SKU!). Silnik Anti-Trap automatycznie to flaguje.
4. **Air Jordan 1 Mid vs High OG:** nigdy nie wyceniaj `Mid` (np. `554724`) jak `High OG` (`555088` / `DZ5485`).
5. **Brak pudełka (`NO_BOX`):** natychmiast wyklucza StockX i Klekt — zostają wyłącznie Vinted PL, OLX i GOAT (użyj opcji `NO_BOX` w Quick-Flip!).

---

## 5. Import Zagraniczny: Strefa EUR (UE) vs Pułapka UK DDU

Zanim klikniesz „Kup” w sklepie z Wielkiej Brytanii, uruchom `npm run finance:import` lub zakładkę **Quick-Flip / Finanse PL**:

- **Jednolity Rynek UE (`BSTN`, `AFEW`, `43einhalb`, `Overkill`, `Asphaltgold`, `SNS`, `SVD`, `Naked CPH`, `Kith EU`, `Courir`, `Solebox`, `Footshop`, `Queens`, `Sneakerbaas`, `Shinzo Paris`, `Slam Jam`):** **`0%` cła, `0 zł` VAT importowego, `0 zł` agencji celnej**. Płacisz cenę w EUR + wysyłkę (często `0 €` powyżej `140–250 €`) + spread karty ~`0,5%`.
- **UK DDP (`END. Clothing EU`, `ASOS EU`):** cło i VAT rozliczone z góry w koszyku — `0 zł` dopłat u kuriera.
- **UK DDU (`Footpatrol UK`, `size? UK`, `END. UK`, `Offspring UK` — GBP):**
  - Do `150 EUR` wartości towaru: `0%` cła, ALE **`+23% VAT PL`** od `(towar + wysyłka)` + **`65–75 zł` agencji celnej DHL/UPS**!
  - Powyżej `150 EUR`: **`+16,9%` cła** (buty syntetyczne/siatka) lub **`+8%`** (skórzane) lub **`+12%`** (odzież) **+ `23% VAT PL`** od sumy z cłem + **`75 zł` DHL**!
  - *Reguła kciuka:* para za `£145 GBP` z Footpatrol UK (`~732 zł` na metce) po odprawie kosztuje realnie ponad **`1 150 zł`** — niemal zawsze przegrywa z ofertą `€155 EUR` z BSTN DE (`~670 zł` na gotowo)!

---

## 6. Tarcza Anti-Fake na Vinted, OLX i Allegro Lokalnie

System blokuje podejrzane ogłoszenia automatycznie (`antiFakeBlocked: true`), ale przy zakupie ręcznym zawsze weryfikuj:
1. **Cena `< 45%` mediany rynku** na modelach wysokiego ryzyka (`AJ4`, `Dunk Panda`, `Travis`, `Yeezy`, `Samba`, `Salomon XT-6`).
2. **Słowa-pułapki:** `1:1`, `UA`, `batch` (`GX`, `PK`, `LJR`, `M batch`), `replika`, `jak oryginał`, `prezent bez paragonu`, `tylko BLIK poza portalem`.
3. **Dowód zakupu:** wymagaj elektronicznego potwierdzenia ze sklepu (SNKRS, eobuwie, Zalando, BSTN) z widocznym **SKU** zgodnym z metką w bucie i na pudełku.
4. **Ochrona kupującego:** na Vinted kupuj wyłącznie przez system Vinted (nigdy przelew poza aplikacją); na OLX korzystaj z Przesyłki OLX lub odbioru osobistego z legit-checkiem.

---

## 7. Finanse Resellera PL: Limit NDG 2026, DAC7 i Eksport dla Księgowej

1. **Limit Działalności Nierejestrowanej (NDG) — 2026:**
   - Od 2026 r. obowiązuje **limit kwartalny = `225%` płacy minimalnej** (`4 806 zł × 225% = 10 813,50 zł` przychodu należnego na kwartał).
   - **UWAGA:** do limitu liczy się **przychód ze sprzedaży (`sellPricePLN`)**, a NIE zysk netto! Towar niesprzedany (`in_stock`) i zwroty (`returned`) nie wchodzą w limit.
   - Progi alertowe w zakładce `🇵🇱 Finanse PL`: `70%` (żółty) → `85%` (pomarańczowy) → `95%` (alarm) → `100%` (`mustRegisterJdg: true` — ustawowe 7 dni na rejestrację JDG w CEIDG).
2. **Dyrektywa DAC7 (Vinted / OLX / Allegro):**
   - Przekroczenie **`≥ 30` transakcji** LUB **`> 2 000 EUR`** rocznie na jednej platformie powoduje raport platformy do KAS. Zakładka `🇵🇱 Finanse PL` śledzi oba liczniki per platforma.
3. **Comiesięczny eksport CSV dla księgowej / PIT-36:**
   ```bash
   npm run finance:tax -- --input data/flip_portfolio.json --year 2026 --export-csv ewidencja_2026.csv
   ```
   Plik ma **UTF-8 BOM (`EF BB BF`)**, polskie nagłówki, separator `;`, wiersz `SUMA` i ochronę przed CSV Formula Injection — otwiera się czysto jednym kliknięciem w polskim Excelu.

---

## 8. Runbook Operacyjny: Circuit Breaker i Awarie Sklepów

Gdy jeden z 43 sklepów zacznie zwracać `403` (WAF/Cloudflare), `429` (rate limit), `timeout` lub `0 ofert`:
- **Co robi system automatycznie:**
  - `403` / `blocked`: 2 błędy → **60 min** cooldown (`OPEN`).
  - `429`: 2 błędy → **45 min** cooldown.
  - `timeout` / `5xx`: 3 błędy → **30 min** cooldown.
  - `0 ofert` / `parse_error`: 4 błędy → **90 min** cooldown.
  - W stanie `OPEN` sklep jest pomijany w **`0 ms` i przy `0` żądaniach HTTP** — pozostałe 42 sklepy działają bez żadnego opóźnienia!
  - Po wygaśnięciu cooldownu system wykonuje lekką sondę `HALF_OPEN` (**1 URL, 0 retry**): sukces wraca do `CLOSED`, porażka podwaja cooldown (`×2`, maks. `360 min`).
- **Co robisz jako operator:**
  - Pojedynczy chip `⏸ COOLDOWN Xm`: **nic nie rób** — poczekaj na automatyczną sondę `HALF_OPEN`.
  - Ten sam sklep stale w `OPEN` przez >24h: sprawdź selektor / URL sklepu w [`config/stores.json`](config/stores.json), napraw i zresetuj: `npm run circuit:reset -- --store <store_id>`.
  - Flaga **`massOutageDetected` (`≥ 65%` sklepów w `OPEN`)**: problem po stronie IP/sieci serwera lub proxy, a nie pojedynczych sklepów — sprawdź łączność, a potem wykonaj `npm run circuit:reset -- --all`.

---

## 9. Kompletna Ściągawka Komend CLI (`npm ...`)

```bash
npm start                           # Uruchom kompletny Web Resell Command Center (http://127.0.0.1:4343/)
npm run test:release                # 1-komendowa bramka wydaniowa (8 bramek: 0 sekretów, CSP/CORS, 43 sklepy, 797 testów)
npm run command-center:build        # Zbuduj statyczny build_master/index.html + quick_flip.html (43 sklepy)
npm run check:live-ready            # Pre-Flight GO / NO-GO (.env + 43 sklepy + CB + Sniper dry-run)
npm run check:live-ready -- --strict # Tryb ścisły (wymaga aktywnego Telegram lub Discord)
npm run scan:health                 # Raport zdrowia 43 sklepów i Circuit Breakera
npm run scan:all                    # Pełny skan 43 sklepów + Diff + CB + budowa dashboardu
npm run circuit:status              # Stan Per-Store Circuit Breakera (-- --json)
npm run circuit:reset -- --all      # Ręczny reset cooldownów (lub --store <id>)
npm run hype:calendar               # Sezonowy kalendarz Q1–Q4 + mapa rozmiarów EU (-- --quarter Q3)
npm run hold:advise -- --sku DH6927-111 --size 43 --buy 980 --profit 220 --quarter Q1 --capcost 12
npm run capital:allocate -- --file data/multistore_deals.json --budget 5000 --strategy balanced
npm run market:movers -- --format markdown --limit 10   # Weekly Market Movers (7d/30d/90d + Volatility Score)
npm run vault:backup -- --label weekly --keep 10        # Atomowy backup SHA-256 5 krytycznych baz JSON
npm run vault:list                                      # Lista lokalnych snapshotów w backups/
npm run vault:verify -- backups/<snapshot>              # Kryptograficzna weryfikacja SHA-256 (exit 0/1)
npm run vault:restore -- backups/<snapshot> --dry-run   # Bezpieczny podgląd odtworzenia bez modyfikacji dysku
npm run alerts:dry-run              # Podgląd alertów Sniper bez wysyłki
npm run alerts:send                 # Wysyłka alertów Sniper (Telegram + Discord)
npm run digest:daily                # Dzienny raport rynku (-- --format telegram|discord --send)
npm run quickflip:eval -- --price 275 --currency PLN --source vinted --sku DD1391-100 --size 43
npm run quickflip:build             # Przebudowa samowystarczalnego scanner/quick_flip.html (40 domen retail)
npm run sizing:matrix               # Macierz rozmiarowa 6 marek (US/UK/CM -> EU + GS trap guard)
npm run finance:tax -- --input data/flip_portfolio.json --year 2026 --export-csv ewidencja_2026.csv
npm run finance:import -- --store footshop_eu --price 145 --category footwear --sale 980
npm run finance:leaderboard         # Ranking Win-Rate & ROI sklepów i marek
npm run portfolio:stats             # Statystyki Flip Portfolio
npm run test:all                    # Pełna weryfikacja: 26 skryptów JS + 3 HTML + 797 testów + JSON
```

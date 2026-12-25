# Podsumowanie wdrożenia: Resell Profit & Liquidity Engine (`ag-resell-engine`)

**Gałąź:** `ag-resell-engine` (utworzona z `origin/wip-sync`)  
**Audyt źródłowy:** `AG_RESELL_AUDIT.md`  
**Zależności:** Bez nowych zależności — nadal wyłącznie Python 3.12 stdlib + `PyYAML` (pełna zgodność z `requirements.txt` i GitHub Actions). Progi w `config/rules.yaml` nie zostały zmienione.

---

## 1. Co zostało zbudowane i zmienione

### Nowe moduły
1. **`scanner/resell_engine.py` — Resell Profit & Liquidity Engine**
   - **Kalkulator Net Profit (PLN) i ROI % (`calculate_profit`, `compare_platforms`)** z pełnym rozbiciem kosztów per platforma:
     - `vinted`: 0% prowizji sprzedającego + 6% bufor negocjacji,
     - `allegro_lokalnie`: 7,9% prowizji (limit 50 zł) + 3 zł + 3% negocjacji,
     - `allegro`: 10,5% prowizji + 4,99 zł Smart + 2% negocjacji,
     - `stockx`: 9,5% prowizji + 3% processing + 35 zł wysyłka/wypłata (automatyczna blokada kwalifikacji dla stanu innego niż `DS`),
     - `olx`: 0% prowizji + 8% negocjacji,
     - dodatkowo: pakowanie (8 zł buty / 4,5 zł odzież), spread FX 1,5% dla walut obcych oraz bufor ryzyka zwrotu zależny od pochodzenia sklepu (`PL` 2,5%, `DE/CZ/AT` 5%, daleka `UE/UK` 7,5%, ogłoszenia prywatne `OLX/Allegro Lokalnie` 10%).
   - **Size Curve Scoring (`normalize_shoe_size_eu`, `score_size_curve`)**:
     - Normalizacja rozmiarów `EU`, `UK` (w tym gołe rozmiary UK na MandM), `US` i ułamków adidas (`38 2/3`, `42 2/3`, `43 1/3`).
     - Podział na **HOT** (męskie buty EU 42–45, damskie EU 37.5–40; odzież męska M–XL, damska S–L), **MID** oraz **BRICK** (skrajne rozmiary wiszące miesiącami — twardy limit `resell_score <= 42`).
   - **Anti-Trap Filter (`detect_condition`, `check_lens_mismatch`, `detect_traps`)**:
     - **GS / TD / PS / Youth / Jr**: oznaczenia w tytule/URL, rozmiary `Y`/`C`/cm, podejrzane małe rozmiary bez oznaczenia damskiego oraz baza znanych prefiksów SKU GS/PS/TD (np. `CW1590`, `FB9109`, `DQ8423`, `553560`, `575441`, `408452`, `DH2920`).
     - **Ryzyko fake'ów / wiarygodność ceny**: słowa kluczowe (`1:1`, `replika`, `LJR/PK/GX batch`, `pandabuy`) + próg wiarygodności ceny względem wartości rynkowej w ogłoszeniach prywatnych (z zachowaniem pełnego zaufania dla legalnych głębokich przecen w autoryzowanych sklepach typu Sizeer / Nike / SportSpar).
     - **Stan produktu**: `DS` vs `NEW_NO_TAG` (-10%), `NO_BOX` (-15% buty, blokada StockX), `B_GRADE` / defekt (-32%), `USED` (-38% + krytyczna pułapka).
     - **Błędne dopasowania Google Lens**: macierz mylonych sylwetek per dopasowany wpis (`Court Vision` vs `Air Force 1`, `Jordan 1 Mid` vs `Retro High OG`, `Jordan 1 Low` vs `Low OG`, `Dunk Low` vs `SB Dunk`, `Grand Court / VL Court / Hoops` vs `Samba / Gazelle / Spezial / Campus`, `Club Fleece` vs `Tech Fleece`), konflikt kodów stylów (`LENS_MODEL_CLASH`), rozjazd kolorystyki (`LENS_COLORWAY_MISMATCH` po kodzie koloru SKU i nazwach kolorów) oraz zawyżenie ponad RRP (`LENS_PRICE_INFLATED`).
   - **Composite Resell Score (0–100)** łączący Zysk Netto (0–35 pkt) + ROI % (0–20 pkt) + Płynność rozmiaru i popyt (0–25 pkt) + Pewność dopasowania SKU/Lens (0–20 pkt) z twardymi bezpiecznikami dla pułapek i rozmiarów BRICK oraz czytelną etykietą:
     `Kup za X zł → Szac. resell Y zł → Zysk netto +Z zł (ROI R%) | Rozmiar HOT/MID/BRICK | Pewność: Wysoka/Średnia/Niska (P%)`.

2. **`scanner/sku_cache.py` + `data/sku_price_cache.json` — Baza wiedzy historycznych cen SKU**
   - Trwały, atomowo zapisywany cache indeksowany po `(brand, normalized_sku)` z 45-dniowym TTL, deduplikacją per sklep w oknie 12h, ważeniem czasem obserwacji, liczeniem trendu cenowego % oraz ostrożnym fallbackiem na rdzeń stylu (`style_fallback`, niska pewność).
   - Ochrona przed zatruciem cache'u przez pojedyncze nieodczytane snippety Google oraz wartości zawyżone powyżej ceny katalogowej RRP.
   - Wstępnie zasilony realnymi danymi z aktualnych feedów (`86` unikalnych SKU, `128` zweryfikowanych obserwacji).

3. **`scanner/resell_alerts.py` + `scripts/resell_ops.py` — Moduł szybkich alertów i CLI operacyjne**
   - Konfigurowalna polityka `AlertPolicy` (`min_net_profit_pln`, `min_roi_pct`, `min_confidence_score`, `min_resell_score`, `require_hot_size`, automatyczna blokada ryzykownych ofert, używanych, B-grade i BRICK).
   - Deduplikacja po stabilnym kluczu (`sku` / `id`) z ponownym powiadomieniem przy dodatkowym spadku ceny o min. 10%.
   - Gotowy format wiadomości pod Telegram / Discord / CLI z rozbiciem zysku netto na platformy.

### Integracje i aktualizacje istniejących plików
- **`scanner/engine7.py`**: `combine()` ładuje `SkuPriceCache`, wzbogaca każdą ofertę przez `resell_engine.enrich_deal()` i sortuje czyste perełki z najwyższym Composite Resell Score na górze.
- **`scanner/match7.py` i `scanner/radar7.py`**: wzmocnienie filtrów o `GS/PS/TD/BG/BP/BT`, `B-grade/defekt/no box`, `sac a dos` (francuskie plecaki klasyfikowane wcześniej jako buty Air Max) oraz `sędziowska`.
- **`scanner/page7.py`**: eksport wszystkich metryk Resell Engine oraz statystyk `resell_stats` do `data.json`, `deals.json` i `index.html` (przy zachowaniu pełnej wstecznej zgodności z polami v17).
- **`scanner/board7.html`**:
  - domyślny widok **`🏆 Top Resell`** i sortowanie po **Composite Resell Score (0–100)**,
  - przełącznik **Platformy sprzedaży** (`Vinted PL / Allegro Lokalnie / Allegro / StockX / OLX`) z przeliczaniem realnego zysku netto i ROI % na żywo,
  - filtry: **Minimalny zysk netto** (od 30 / 50 / 80 / 100 / 150 zł), **`🔥 Tylko HOT rozmiary`**, **`🛡️ Ukryj ryzykowne / GS / używane`** (domyślnie aktywny),
  - czytelna belka decyzyjna, odznaka Score (`🏆 XX/100`), kolorowe rozmiary (`HOT`/`MID`/`BRICK`), stan (`DS`/`Bez pudełka`/`B-grade`/`Używane`), blok ostrzeżeń `⚠ Anti-Trap` oraz pasek porównania platform.

---

## 2. Weryfikacja w sandboxie

- **Testy jednostkowe:** `python3 -B -m unittest discover -s tests -q` — **305 testów (285 istniejących + 20 nowych w `tests/test_resell_engine.py`), 100% zielone**.
- **Składnia JS w `scanner/board7.html`:** zweryfikowana przez `node --check`.
- **Budowa strony:** `python3 -B scripts/build_site.py <katalog>` generuje kompletny zestaw `index.html` + `data.json` + `deals.json`.
- **Odświeżenie bazy SKU i dry-run alertów:** zweryfikowane przez `python3 -B scripts/resell_ops.py --refresh-cache --alerts --dry-run`.

---

## 3. Instrukcja lokalnego podglądu, wdrożenia i merge'a

### A. Szybkie sprawdzenie lokalne przed merge'em
```bash
git fetch origin
git checkout ag-resell-engine

# 1. Uruchom wszystkie testy (305 testów)
python3 -B -m unittest discover -s tests -q

# 2. Zbuduj lokalny podgląd strony z Resell Engine
python3 -B scripts/build_site.py preview
# Otwórz preview/index.html w przeglądarce

# 3. Odśwież bazę historycznych cen SKU i podejrzyj topowe alerty (bez wysyłania)
python3 -B scripts/resell_ops.py --refresh-cache --alerts --dry-run --min-profit 50 --min-score 60
```

### B. Merge do `wip-sync` lub `main`
**Opcja 1 — przez Pull Request na GitHubie (zalecane):**
1. Otwórz PR z brancha `ag-resell-engine` do `wip-sync` (lub bezpośrednio do `main`).
2. Sprawdź diff i przejście testów, a następnie wykonaj **Merge pull request**.

**Opcja 2 — z linii poleceń:**
```bash
git fetch origin
git checkout main          # lub: git checkout wip-sync
git pull --ff-only
git merge --no-ff origin/ag-resell-engine -m "feat: Resell Profit & Liquidity Engine, Anti-Trap, SKU Cache i alerty"
python3 -B -m unittest discover -s tests -q
git push origin main       # lub: git push origin wip-sync
```

### C. Opcjonalna automatyzacja w GitHub Actions (do dopisania po merge'u do `main`)
Pliki `.github/workflows/*.yml` pozostały nietknięte na tym branchu dla bezpieczeństwa tokenów. Po merge'u możesz opcjonalnie:
1. W `.github/workflows/deploy-site.yml` dopisać `- "data/sku_price_cache.json"` w sekcji `on.push.paths`, aby aktualizacja bazy SKU automatycznie publikowała stronę.
2. W `.github/workflows/scan.yml` po kroku `price_recheck.py` dodać odświeżenie cache'u SKU i wysyłkę szybkich alertów (wymaga ustawionych GitHub Secrets `TELEGRAM_BOT_TOKEN` i `TELEGRAM_CHAT_ID`):
```yaml
      - name: Odśwież bazę SKU i wyślij topowe alerty resell
        continue-on-error: true
        env:
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
        run: |
          python -B scripts/resell_ops.py --refresh-cache --alerts --min-profit 65 --min-roi 40 --min-score 72
```
3. Na serwerze Linux zaktualizować kod komendą z `README.md`:
```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only"
```

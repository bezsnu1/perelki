# Perełki v17

Skaner outletów i polskich ogłoszeń. Szuka tanich ubrań **Nike, Jordan i adidas** na odsprzedaż i pokazuje je na stronie: https://bezsnu1.github.io/perelki/

Inne marki są dodatkiem. Buty pojawiają się tylko przy bardzo dużej przecenie.

## Co znaczy oferta na stronie

| Oznaczenie | Skąd się bierze |
|---|---|
| **Cena potwierdzona kodem** | Ten sam kod producenta (np. `KD7707`) na karcie produktu w innym sklepie, w sprzedaży, z odczytaną ceną. Najmocniejszy dowód. |
| **Cena ze zdjęcia** | Google Lens pokazał ten sam model w kilku sklepach. Cena jest ostrożna, sprawdź kolor i krój. |
| **Do sprawdzenia** | Wygląda dobrze, ale nikt jeszcze nie sprawdził ceny w innych sklepach. To nie jest obietnica zysku. |
| **Odrzucone** | W innym sklepie jest taniej albo podobnie. |

Vinted jest pokazane osobno i nie decyduje o ocenie, bo ceny z ogłoszeń nie mówią, za ile rzecz się sprzedała.

Szacowany zysk to 90% ostrożnej ceny minus zakup i dostawa. Nie obejmuje podatku, zwrotów ani pakowania. Gdy dostawa jest nieznana, strona to pisze.

## Jak to działa

1. **Skan.** Trzy niezależne maszyny czytają sklepy: komputer (co godzinę), serwer (szybki co około 10 minut, pełny co godzinę) i GitHub Actions (co godzinę). Każda zapisuje własny plik w `data/feeds7/`.
2. **Sprawdzenie ceny.** Komputer wyszukuje w Google kod producenta, a gdy go nie ma, zdjęcie w Google Lens. Potem program otwiera karty produktów i porównuje kod, markę, rodzaj ubrania, płeć i dostępność. Wynik: `data/lens_live.json`.
3. **Ponowna kontrola.** Ceny znalezionych kart są odświeżane bez Google. Wynik: `data/store_prices.json`.
4. **Strona.** `deploy-site.yml` łączy wszystko, uruchamia testy i publikuje. To jedyne miejsce, które publikuje stronę.

Oferty ze skanu wygasają po 6 godzinach, dowody ceny po 3 dniach.

## Najważniejsze pliki

| Plik | Zadanie |
|---|---|
| `scanner/engine7.py` | czytanie sklepów, czyszczenie, łączenie wyników trzech maszyn |
| `scanner/match7.py` | czy karta w innym sklepie to na pewno ta sama rzecz |
| `scanner/valuation7.py` | cena porównawcza, zysk, ocena, najwyższa opłacalna cena zakupu |
| `scanner/board7.html`, `scanner/page7.py` | strona |
| `scripts/price_bridge.py` | kolejka i zapis wyszukiwań Google |
| `scripts/price_recheck.py` | odświeżanie cen znalezionych kart |
| `scripts/push_prices.py` | bezpieczne wysyłanie dowodów ceny z kilku maszyn |
| `scripts/pc_scan.py` | cogodzinny skan na komputerze |
| `config/v7.json` | marki, progi, sklepy |

## Uruchomienie

```powershell
python -m pip install -r requirements.txt
python -B -m unittest discover -s tests -q
python -B scripts/run_v7.py --node laptop --once
python -B scripts/build_site.py podglad
```

Pierwszy skan zapisuje wynik tylko na dysku. Opcja `--sync` wysyła plik tej maszyny do repozytorium.

Aktualizacja kodu na serwerze (nie dzieje się sama):

```bash
sudo su - perelki -c "cd ~/perelki && git pull --ff-only"
```

## Zasady

- Google po serii wyszukiwań pokazuje CAPTCHA. Program jej nie omija: robi 3 godziny przerwy i wraca do kolejki.
- Sklep, który blokuje skaner, zostaje pominięty.
- Plik `.env` i hasła nigdy nie trafiają do repozytorium.
- Progi w `config/rules.yaml` zatwierdził Oskar. Nie zmieniaj ich bez jego zgody.

Starsze opisy: `docs/README-v3-archiwum.md` i `docs/README-v7-archiwum.md`.

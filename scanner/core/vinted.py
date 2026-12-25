"""Realne ceny Vinted PL - TYLKO lokalnie (polskie IP).

Uczciwie: w chmurze (GitHub Actions / serwerownia) Vinted czesto odpowiada
403/429 (Cloudflare/DataDome), wiec chmura w ogole go nie pyta (pipeline.py).
Lokalnie: max 50 zapytan na przebieg, cache 24 h, przy pierwszej blokadzie
modul wylacza sie na ten przebieg - skan NIGDY nie pada przez Vinted.

Zrodlo: publiczny katalog https://www.vinted.pl/catalog?search_text=...
Bez logowania. Kazde ogloszenie w HTML ma opis w atrybucie alt zdjecia:
"<tytul>, marka: <marka>, stan: <stan>, rozmiar: <rozmiar>, 58.60 zł, 64.43 zł"
(druga cena = z ochrona kupujacego, sprzedajacy dostaje pierwsza).

Poprawki 12.2026: mediana tylko z ogloszen, ktore pasuja do szukanego
produktu - ta sama marka (Vinted podsuwa tez inne marki), bez dzieciecych,
kompletow i podrobek, tytul z numerem modelu (Air Max 90 to nie Air Max 95).
Wczesniej mediana szla ze wszystkich 96 wynikow strony, czyli tez
z przypadkowych rzeczy. Gdy opisow nie da sie odczytac (zmiana strony
Vinted), zostaje stara metoda: same ceny.
"""
from __future__ import annotations

import html as htmllib
import json
import os
import math
import re
import sqlite3
import statistics
import time
from urllib.parse import quote_plus

from ..http import fetch, is_blocked
from . import matching as M

PRICE_RE = re.compile(
    r"product-item-id-\d+--price-text[^>]*>\s*(\d(?:[\d\s]|&nbsp;|&#160;)*[.,]\d{2})(?:\s|&nbsp;|&#160;)*(?:PLN|zł)",
    re.IGNORECASE,
)
# Stary regex z v2 lapal tez ceny w JSON (duplikaty). Ten jest scislejszy.
# \s we wzorcach tekstowych obejmuje tez twarde spacje (U+00A0, U+202F), ktorymi
# Vinted rozdziela tysiace ("1 234,00 zł"), wiec nie wpisujemy ich do kodu.


def parse_catalog_pln_prices(html: str) -> list[float]:
    prices: list[float] = []
    for raw in PRICE_RE.findall(html or ""):
        cleaned = re.sub(r"\s|&nbsp;|&#160;", "", raw).replace(",", ".")
        try:
            v = float(cleaned)
        except ValueError:
            continue
        if 1.0 <= v <= 100_000.0:
            prices.append(round(v, 2))
    # UWAGA: nie odduplikowujemy cen - ta sama cena wystepuje w wielu
    # roznych ogloszeniach. Kazde ogloszenie ma swoj product-item-id.
    return prices


_IMG_RE = re.compile(r'<img\b[^>]*?product-item-id-(\d+)--image--img[^>]*>', re.I | re.S)
_ALT_RE = re.compile(r'\salt="([^"]*)"', re.I)
_ITEM_RE = re.compile(
    r"^(?P<title>.*), marka: (?P<brand>.*?), stan: (?P<cond>.*?)"
    r"(?:, rozmiar: (?P<size>.*?))?, (?P<price>\d[\d\s.,]*) zł(?:, [\d\s.,]+ zł)?\s*$",
    re.S)


def _num(raw: str) -> float | None:
    s = re.sub(r"\s", "", raw or "")
    if "," in s and "." in s:
        s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_catalog_items(html: str) -> list[dict]:
    """Ogloszenia z katalogu: id, title, brand, condition, size, price.
    Pusta lista, gdy Vinted zmieni format opisu."""
    items, seen = [], set()
    for m in _IMG_RE.finditer(html or ""):
        item_id = m.group(1)
        if item_id in seen:
            continue
        alt = _ALT_RE.search(m.group(0))
        if not alt:
            continue
        im = _ITEM_RE.match(htmllib.unescape(alt.group(1)).strip())
        if not im:
            continue
        price = _num(im.group("price"))
        if price is None or not 1.0 <= price <= 100_000.0:
            continue
        seen.add(item_id)
        items.append({"id": item_id, "title": im.group("title").strip(),
                      "brand": im.group("brand").strip(), "condition": im.group("cond").strip(),
                      "size": (im.group("size") or "").strip(), "price": round(price, 2)})
    return items


_FILLER = {
    "z", "ze", "do", "dla", "i", "w", "na", "the", "and", "with", "mit", "für", "fur",
    "męska", "meska", "męskie", "meskie", "męski", "meski", "damska", "damskie", "damski",
    "men's", "mens", "men", "women's", "womens", "women", "wmns", "herren", "damen",
    "unisex", "membraną", "membrana", "nowa", "nowe", "new", "sale", "outlet",
    # Opisy kategorii ze sklepow PL/DE: model (np. "Vapor 16 Club") mowi Vinted
    # wiecej niz "korki piłkarskie na trawę", a te slowa wypychaja model z limitu.
    "korki", "piłkarskie", "pilkarskie", "trawę", "trawe", "halowe", "tkane",
    "kobiety", "mężczyźni", "mezczyzni", "wyjazdowa", "domowa", "trainings",
    # Niemieckie slowa z tytulow sklepow DE - na polskim Vinted daja 0 wynikow
    # (test 9.12.2026: "Puma Stade Rennes EVOSTRIPE Freizeit Shorts" = 0 ofert).
    "jacke", "hose", "jogginghose", "freizeit", "auswärts", "auswarts", "heim",
    "schweißbänder", "schweissbaender", "ringeranzug", "kinder", "trainingsjacke",
    "kapuzenpullover", "laufschuh", "laufschuhe", "sportschuh", "sportschuhe",
    "nachhaltige", "nachhaltiger", "nachhaltiges", "sportliche", "sportlicher", "ikonischem",
    "ikonische", "design",
    # Skroty wydan Nike i rekawa - sprzedajacy na Vinted ich nie pisza
    # (test 9.12.2026: "... Shox Magia QS" = 0 ofert, bez "QS" = 4 oferty).
    "qs", "sp", "nrg", "prm", "ss",
    # Niemieckie spojniki, kolory i opisy (sportspar, Outlet46, asphaltgold).
    # Test 9.12.2026: "adidas Mc80 Schwarz", "NMD_V3 Sneaker und BOOST Dämpfung",
    # "D.O.N Issue 4 ab Schuh-Größe" = 0 ofert (8 z 50 zapytan zmarnowanych).
    "und", "oder", "ab", "in", "im", "der", "die", "das", "den", "dem", "zum", "zur",
    "aus", "auf", "ohne", "vom", "ein", "eine",
    "schwarz", "weiß", "weiss", "grün", "gruen", "braun", "blau", "rot", "grau", "gelb",
    "hellgrau", "dunkelgrau", "hellblau", "dunkelblau", "dunkelgrün", "silber", "türkis",
    "bunt", "oliv", "anthrazit", "mehrfarbig", "weinrot", "marineblau",
    "dämpfung", "taschen", "alltags", "baumwolle", "baumwoll", "größe", "schuh", "schuhe",
    "leder", "echtleder", "wildleder", "bawełniana", "bawelniana", "bawełniany", "bawelniany",
    "bawełniane", "bawelniane", "przez", "głowę", "glowe", "recycled",
}
# Porownanie takze po normalizacji: "Weiß" = "weiss", "Grün" = "grun".
_FILLER_N = {M.norm(w).strip() for w in _FILLER} - {""}
# "x" miedzy marka a partnerem kolaboracji ("Speedcat OG x SNS"). Samo "x"
# w zapytaniu Vinted traktuje jak slowo i zwraca same kolaboracje (test
# 9.12.2026: "Puma Speedcat OG x" = Fenty, Sparco, atmos, ROSÉ - mediana 368 zl).
_COLLAB_X = {"x", "×"}
# Niemieckie zlozenia z opisu: "Golf-Schuhe", "Lightstrike-Dämpfung", "Cargo-Hose",
# "Winter-Trainingshose", "Schuh-Größe", "Basketballschuhe", "Laufjacke".
_DE_COMPOUND_RE = re.compile(
    r"^[a-zäöüß]{3,}-?[a-zäöüß]*(?:schuhe?|hose|jacke|weste|dämpfung|dampfung|sohle|größe|grösse)$",
    re.I)
# Kolory w zapisie "Schwarz/Grün", "White/Sail/Volt" - to opis wariantu, nie model.
_COLORS = set("""
white black grey gray blue red green yellow orange pink purple brown beige navy cream olive
silver gold sail volt bone khaki multi multicolor
scarlet crimson chalk sand mocha cacao sage slate taupe ivory cobalt indigo lilac lavender
tan rust emerald maroon plum bordeaux teal mint coral aqua turquoise charcoal stone ecru
ochre amber mustard pine forest royal sky orewood bicoastal hydrangeas watermelon
weiss schwarz grau blau rot grun gruen gelb rosa braun hellgrau dunkelgrau hellblau dunkelblau
silber oliv anthrazit bialy biale biala czarny czarne czarna szary szare szara niebieski
niebieskie czerwony czerwone zielony zielone granatowy granatowe brazowy bezowy
niebieska czerwona zielona granatowa brazowa brazowe bezowa bezowe rozowy rozowa rozowe
zolty zolta zolte fioletowy fioletowa fioletowe pomaranczowy pomaranczowa pomaranczowe
kremowy kremowa kremowe oliwkowy oliwkowa oliwkowe bordowy bordowa bordowe bordo burgundy
srebrny srebrna srebrne zloty zlota zlote
blanc noir gris bleu rouge vert bianco nero grigio blu rosso verde
""".split())
# Niemieckie nazwy krajow i miast (stroje pilkarskie z sklepow DE). Polscy
# sprzedajacy pisza "Milan", "Francja"; "Puma AC Mailand TECH ..." = 0 ofert.
_DE_NAMES = {
    "mailand": "Milan", "neapel": "Napoli",
    "frankreich": "Francja", "deutschland": "Niemcy", "spanien": "Hiszpania",
    "italien": "Włochy", "belgien": "Belgia", "niederlande": "Holandia",
    "osterreich": "Austria", "oesterreich": "Austria", "schweiz": "Szwajcaria",
    "kroatien": "Chorwacja", "polen": "Polska", "schweden": "Szwecja",
    "danemark": "Dania", "daenemark": "Dania", "norwegen": "Norwegia",
    "turkei": "Turcja", "tuerkei": "Turcja", "tschechien": "Czechy",
    "schottland": "Szkocja", "irland": "Irlandia", "ungarn": "Węgry",
    "brasilien": "Brazylia", "argentinien": "Argentyna", "kolumbien": "Kolumbia",
    "mexiko": "Meksyk", "marokko": "Maroko",
}
_SKU_RE = re.compile(
    r"^(?=.*\d)(?=.*[a-z])[a-z0-9]{2,}[-/][a-z0-9-]{2,}$"   # CW2288-111, NF0A3C8D-LE4
    r"|^(?=(?:.*\d){3})(?=.*[a-z])[a-z0-9]{6,}$"           # B75806
    r"|^\d{5,}(?:[-/]\d+)*$",                               # 778793-10, 157518-0043
    re.I)
# Kody New Balance uzywane jako tytul w sklepach UE (np. "BB550PWT - Sea Salt/Angora",
# "M2002RDA - Rain Cloud", "U9060ECA"): wyciagamy numer modelu (550, 2002R, 9060)
# zamiast odrzucac kod i szukac na Vinted samego koloru.
_NB_SKU_MODEL_RE = re.compile(
    r"^(?:BB|MR|ML|WL|MS|WS|CM|GM|GC|GR|MT|NM|M|U|W)"
    r"(327|530|550|574|610|740|860|9060|990|991|992|993|996|997|998|1000|1500|1906|2002)"
    r"([A-Z0-9]{1,4})$",
    re.I)


def _nb_model_from_sku(brand: str, token: str) -> str:
    if not token or "new balance" not in (brand or "").lower():
        return ""
    m = _NB_SKU_MODEL_RE.match(token)
    if not m:
        return ""
    num, suf = m.group(1), m.group(2).upper()
    if num in ("1906", "2002") and suf.startswith("R"):
        return f"{num}R"
    return num


_KEEP_LOWER_MODELS = {
    "terrex", "xperior", "climawarm", "tiro", "firebird", "beckenbauer", "adicolor",
    "originals", "trefoil", "essentials", "club", "fleece", "swoosh", "tech", "phoenix",
    "chase", "pierce", "rebel", "nimbus", "detroit", "glacier", "nuptse", "quest",
    "denali", "okemo", "alatna", "eisenhower", "oakport", "samba", "gazelle", "spezial",
    "campus", "dunk", "hoodie", "sweatshirt", "jogger", "joggers", "cargo", "anorak",
}


def _query_words(brand: str, title: str) -> list[str]:
    parts = re.split(r"\s[-–|]\s|\s\(", title or "")
    t = parts[0] if parts else ""
    if brand:
        t = re.sub(re.escape(brand), " ", t, flags=re.I)
    # Gdy sklep formatuje tytul jako "Marka - Model - Kolor" (np. "Nike SB - Vertebrae - white/violet"
    # albo "Nike - Meski T-shirt treningowy Dri-FIT"), pierwszy czlon po usunieciu marki ma <=1 slowo
    # (puste albo sam pod-brand "SB"/"ACG"/"Originals") - wtedy model jest w drugim czlonie.
    head_toks = [w.strip(",.;:*\"'„”“‘’") for w in t.split() if w.strip(",.;:*\"'„”“‘’")]
    head_is_nb_sku = len(head_toks) == 1 and bool(_nb_model_from_sku(brand, head_toks[0]))
    if len(head_toks) <= 1 and len(parts) >= 2 and not head_is_nb_sku:
        p1 = parts[1].strip()
        p1_words = [w.strip(",.;:*\"'„”“‘’") for w in p1.split() if w.strip()]
        p1_is_color = bool(p1_words) and all(
            all(M.norm(c).strip() in _COLORS for c in w.split("/") if c)
            for w in p1_words
        )
        if p1 and not p1_is_color:
            t = f"{t} {p1}".strip()
            if brand:
                t = re.sub(re.escape(brand), " ", t, flags=re.I)
    raw = [w.strip(",.;:*\"'„”“‘’") for w in t.split()]
    # Gdy model jest pisany wielka litera, slowa z malej to opis, nie model:
    # "adidas sportliche NMD_V3 Sneaker nachhaltige Lauf-Schuhe",
    # "Bluza rozpinana adidas Firebird". Tytul caly z malych liter zostaje bez zmian.
    mixed = sum(1 for w in raw if w[:1].isupper()) >= 2
    words, seen = [], set()
    for w in raw:
        nb_m = _nb_model_from_sku(brand, w)
        if nb_m:
            w = nb_m
        wl = w.lower()
        wn = M.norm(w).strip()
        w = _DE_NAMES.get(wn, w)
        if (not wl or wl in seen or wl in _FILLER or wn in _FILLER_N or wl in _COLLAB_X
                or _SKU_RE.match(wl) or _DE_COMPOUND_RE.match(wl)):
            continue
        parts = [p for p in w.split("/") if p]
        if (len(parts) >= 2 and all(p.isalpha() for p in parts)
                and any(M.norm(p).strip() in _COLORS for p in parts)):
            continue  # "Schwarz/Grün", "White/Sail" - kolor
        if mixed and len(w) >= 4 and w.isalpha() and w.islower() and wl not in _KEEP_LOWER_MODELS:
            continue
        seen.add(wl)  # "Nike SZORTY ... SZORTY" -> jedno "SZORTY"
        words.append(w)
    return words


def build_query(brand: str, title: str, max_words: int = 6) -> str:
    """Krotkie zapytanie do Vinted: marka + model, bez koloru, kodu i wypelniaczy.
    "Kurtka z membraną Arcteryx Alpha SV Jacket - dynasty/black"
      -> "Arcteryx Kurtka Alpha SV Jacket".
    Pelny tytul ze sklepu (kolor, SKU, "męskie") daje na Vinted malo trafien
    albo przypadkowe wyniki, czyli zla mediane."""
    words = _query_words(brand, title)
    q = " ".join([brand] + words[:max_words - 1]) if brand else " ".join(words[:max_words])
    return q.strip()


_CLOTHING_FLUFF = {"rozpinana", "rozpinany", "nierozpinana", "kapturem", "przez", "glowe", "bawelniana", "bawelniany", "bawelniane", "dlugi", "krotki", "rekaw", "dresowa", "dresowe", "dresowy", "treningowa", "treningowe", "treningowy", "sportowa", "sportowe", "adicolor", "sportswear", "nsw", "french", "terry", "woven", "mesh", "graphic", "oversized", "regular", "slim", "fit"}
_CATEGORY = {"buty", "but", "sneakersy", "trampki", "kurtka", "kurtki", "bluza", "bluzy",
             "koszulka", "t-shirt", "tshirt", "spodnie", "spodenki", "szorty", "kamizelka",
             "polar", "plecak", "czapka", "jacket", "hoodie", "shoes", "sneaker", "sneakers",
             "tee", "pant", "pants", "workpant", "workpants", "chino", "chinos",
             "shorts", "shirt", "sweatshirt", "vest", "longsleeve", "dres"}


def query_variants(brand: str, title: str) -> list[str]:
    """Najpierw czysty model (bez slow kategorii PL/DE/EN jak "Trampki", "Spodnie",
    "Sneaker", bo Vinted filtruje kategorie przez catalog_ids[], a slowa PL obcinaja
    ogloszenia z CZ/SK/DK i marnuja limit zapytan), potem krotsze warianty modelu.
    Nie schodzimy ponizej 3 slow modelu (poza kodami liczbowymi jak 874, 550, 1906R):
    "Nike Air Max" to cala rodzina butow i mediana bylaby przypadkowa."""
    words = _query_words(brand, title)
    model = [w for w in words if w.lower() not in _CATEGORY]
    head = [brand] if brand else []
    out = []
    if model:
        candidates = [
            " ".join(head + model[:5]),
            " ".join(head + model[:4]),
            " ".join(head + model[:3]),
        ]
    else:
        candidates = [" ".join(head + words[:5])]
    # Dla modeli definiowanych kodem liczbowym (np. "Dickies Original Fit Straight Leg 874",
    # "New Balance 1906R Utility") dodaj krotki wariant z glownym numerem modelu (bez lat 2010-2029).
    num_tok = next(
        (w for w in model
         if re.fullmatch(r"\d{3,4}[A-Z]?", w, re.I)
         and not re.fullmatch(r"20[12]\d", w)),
        "",
    )
    if num_tok:
        candidates.append(" ".join(head + [num_tok]))
    elif len(model) >= 2 and any(c.isdigit() for c in model[1]) and len(model) > 3:
        candidates.append(" ".join(head + model[:2]))
    core_m = [w for w in model if M.norm(w).strip() not in _CLOTHING_FLUFF]
    if 2 <= len(core_m) < len(model):
        candidates.append(" ".join(head + core_m[:3]))
    for q in candidates:
        q = q.strip()
        if q and q not in out and len(q.split()) >= 2 and _specific(q):
            out.append(q)
    return out


def watchlist_query(label: str) -> str:
    """Nazwa modelu z watchlisty jako ostatnie zapytanie, gdy tytul ze sklepu
    nic nie dal (np. niemiecki opis "adidas Superstar Damen Sneaker mit
    ikonischem Shell Toe ..." = 0 ofert). Modele z watchlisty sa konkretne,
    wiec "adidas Superstar" to nie przypadkowa rodzina butow.
    "Nike Air Max Plus (TN)" -> "Nike Air Max Plus",
    "Patagonia Synchilla / Retro-X" -> "Patagonia Synchilla"."""
    q = re.sub(r"\s*\([^)]*\)", "", label or "").split(" / ")[0]
    return " ".join(q.split())


# --- ktore ogloszenia licza sie do mediany ---------------------------------------
# Slowa, ktore nie opisuja modelu (kategorie PL/EN/DE, kolory, plec, marki).
_GENERIC = set(M.norm(" ".join(_CATEGORY | _FILLER)).split()) | set("""
men mens women womens wmns herren damen damski damska damskie meski meska meskie unisex
buty obuwie sneakersy trampki shoe shoes sneaker sneakers schuh schuhe bluza bluzy kurtka
hoodie hooded sweatshirt koszulka tshirt tee t shirt top spodnie pants shorts spodenki
white black grey gray blue red green yellow orange pink purple brown beige navy cream olive
weiss schwarz grau blau rot gruen gelb rosa braun bialy biale biala czarny czarne czarna szary
szare szara niebieski niebieskie czerwony czerwone zielony zielone granatowy granatowe brazowy
blanc noir gris bleu rouge vert bianco nero grigio blu rosso verde multi low mid high
originals sportswear premium og woven cargo
dri fit drifit therma thermafit aeroready climalite climacool climaproof drycell
""".split()) | _COLORS
_BRAND_TOKENS = {t for aliases in M.BRAND_ALIASES.values() for a in aliases for t in M.norm(a).split()}
_KIDS = M.compile_blacklist(
    ["dziec", "chlopi", "dziewcz", "niemowl", "kinder"],
    ["kids", "kid", "junior", "juniors", "jr", "jnr", "gs", "ps", "td", "bp", "bt", "bg", "gg",
     "yth", "crib", "preschool", "pre school", "grade school", "baby", "youth", "toddler",
     "infant", "infants", "teen", "teens", "enfant", "enfants", "bambino", "bambina", "lata", "lat"])
# Komplety i paczki zawyzaja cene, podrobki ja zanizaja - zadne nie jest
# porownaniem dla jednej oryginalnej rzeczy ze sklepu.
_NOT_COMPARABLE = M.compile_blacklist(
    ["podrob", "sznurow", "wkladk", "pudelko", "sitovk", "tkanick"],
    ["komplet", "zestaw", "paczka", "bundle", "lot", "replika", "replica", "fake", "kopia",
     "box only", "same pudelko", "puste pudelko", "karton", "laces", "insoles", "worek",
     "brelok", "naklejka", "prawidla", "impregnat", "szczotka", "pokrowiec", "deubre",
     "frotka", "opaska"])

# Edycje specjalne/premium (duzo drozsze niz zwykly model) - jesli oferta na Vinted
# ma takie slowo, a szukany produkt ze sklepu go NIE ma, odrzucamy z wyceny.
_SPECIAL_EDITIONS = (
    "gore-tex", "goretex", "gtx", "vibram", "cordura", "swarovski",
    "winterized", "waterproof", "lv8", "lx", "craft",
    "platform", "wedge", "lift", "lugged", "run star",
    "authentic", "player issue",
    "off white", "travis scott", "sacai", "jjjjound", "kith", "dior",
)

# Publiczne ID kategorii Vinted PL (tylko Dorosli: Meskie + Damskie, zero dzieciecych).
VINTED_CATALOG_IDS: dict[str, tuple[int, ...]] = {
    "shoes": (1231, 16),
    "shorts": (80, 15),
    "pants": (34, 9),
    "sweat": (79, 13),
    "jacket": (1206, 1037),
    "top": (76, 12),
    "jersey": (76, 12),
    "dress": (10,),
    "skirt": (11,),
}
_KIDS_SIZE_RE = re.compile(r"\bcm\b|\blat[a]?\b|\bmies|\bmonths?\b|\byears?\b", re.I)

# Rodzaj rzeczy. Zapytanie bez slowa "koszulka" ("Nike NFL Baltimore Ravens")
# zwraca koszulki, bluzy, czapki i drogie koszulki meczowe, a mediana z takiej
# mieszanki zawyza cene zwyklego T-shirtu (test 9.12.2026: 180 zl, podczas gdy
# "Nike Koszulka NFL Kansas City Chiefs" = 55 zl). Kolejnosc = pierwszenstwo:
# "Low Top Sneaker" to buty, "Jersey Shorts" to szorty, "Hooded Jacket" to kurtka.
# Vinted.pl pokazuje tez ogloszenia z CZ/SK/RO/HU/LT/IT/FR/ES ("Sportovní boty",
# "Lyžařská bunda", "Cizme"), wiec sa tez najczestsze slowa z tych jezykow.
_KIND_WORDS = (
    ("shoes", "buty but obuwie sneakersy sneakers sneaker trampki tenisowki shoes shoe schuhe schuh "
              "klapki sandaly sandals slides kozaki botki boots trzewiki korki mokasyny loafers "
              "laufschuh laufschuhe sportschuh sportschuhe "
              "boty tenisky topanky botasky cizme adidasi pantofi cipo cipok batai scarpe "
              "chaussures baskets zapatillas zapatos schoenen"),
    ("socks", "skarpety skarpetki socks ponozky"),
    ("headwear", "czapka czapki cap beanie kapelusz hat ksiltovka cepice"),
    ("bag", "plecak backpack torba torebka bag nerka saszetka batoh taska"),
    ("shorts", "szorty spodenki shorts short sweatshorts kratasy scurti pantaloncini sortai"),
    ("pants", "spodnie pant pants workpant workpants chino chinos joggers jogger trousers hose jogginghose sweatpants legginsy leggings "
              "tights jeansy jeans kalhoty teplaky nohavice pantaloni pantalon pantalones broek kelnes"),
    # "adidas FIGC SUKIENKA" bez rodzaju bralaby ceny koszulek meczowych FIGC.
    ("dress", "sukienka sukienki dress kleid saty rochie vestito vestido"),
    ("skirt", "spodnica spodniczka skirt sukne"),
    ("jacket", "kurtka kurtki jacket jacke trainingsjacke parka plaszcz coat kamizelka vest "
               "bezrekawnik windbreaker wiatrowka anorak puffer softshell "
               "bunda jacka geaca dzseki striuke giacca giubbotto veste blouson doudoune chaqueta"),
    ("sweat", "bluza bluzy hoodie hoody hooded sweatshirt sweater sweter crewneck pullover "
              "kapuzenpullover zip halfzip quarterzip mikina hanorac felpa sudadera trui dzemperis"),
    ("top", "koszulka koszulki tshirt shirt tee tees polo polowka longsleeve koszula jersey trikot "
            "tricko triko tricou maglietta maglia maillot camiseta marskineliai"),
)
_KIND_OF = {w: k for k, ws in _KIND_WORDS for w in ws.split()}
_KIND_RANK = {k: i for i, (k, _) in enumerate(_KIND_WORDS)}
# Niemieckie zlozenia: "Trainingshose", "Laufjacke", "Fußballschuhe", "Laufshorts",
# "Funktionsshirt", "Heimtrikot". "sweatshirt" przed "shirt" (Kapuzensweatshirt = bluza).
_KIND_SUFFIX = (("schuhe", "shoes"), ("schuh", "shoes"), ("hose", "pants"), ("jacke", "jacket"),
                ("weste", "jacket"), ("pullover", "sweat"), ("sweatshirt", "sweat"),
                ("shorts", "shorts"), ("tights", "pants"), ("kleid", "dress"),
                ("shirt", "top"), ("trikot", "top"))


def _word_kind(w: str) -> str:
    kind = _KIND_OF.get(w, "")
    if not kind and len(w) > 6:
        kind = next((k for suf, k in _KIND_SUFFIX if w.endswith(suf)), "")
    return kind
# Koszulka meczowa kosztuje kilka razy wiecej niz T-shirt z tym samym herbem.
_JERSEY = set("jersey trikot meczowa meczowy domowa wyjazdowa game limited elite vapor stitched "
              "maillot maglia".split())
_LETTER_SIZE_RE = re.compile(r"^\s*(?:\d?x{0,4}[sml]|uniwersalny|one size)\b", re.I)


def product_kind(title: str) -> str:
    """'shoes', 'sweat', 'top', 'jersey' (koszulka meczowa), ... albo '' (nie wiadomo)."""
    t = M.norm(title).replace(" polo ralph ", " ralph ").replace(" track top ", " track jacket ")
    words = t.split()
    kinds = {k for k in map(_word_kind, words) if k}
    if not kinds:
        return ""
    kind = min(kinds, key=_KIND_RANK.__getitem__)
    if kind == "top" and any(w in _JERSEY or (len(w) > 6 and w.endswith("trikot")) for w in words):
        return "jersey"
    return kind


def store_kind(title: str, category: str = "") -> str:
    """Rodzaj oferty ze sklepu; buty bez slowa "buty" w tytule poznajemy po kategorii.
    Gdy sklep oznaczyl oferte jako footwear, slowa w nazwie modelu (np. "Jogger" w
    "Converse 1908 Jogger OX") nie moga zmieniac jej w spodnie."""
    pk = product_kind(title)
    if category == "footwear":
        if pk in ("socks", "headwear", "bag"):
            return pk
        return "shoes"
    return pk


def _same_kind(kind: str, item_kind: str) -> bool:
    if not kind or not item_kind:
        return True  # nie wiadomo - nie odrzucamy
    if kind == "top" and item_kind == "jersey":
        return False
    fam = {"jersey": "top"}
    return fam.get(kind, kind) == fam.get(item_kind, item_kind)


def _model_tokens(query: str) -> list[str]:
    """Slowa, ktore opisuja model: bez marki, kolorow, plci i rodzaju rzeczy."""
    return [w for w in M.norm(query).split()
            if w not in _GENERIC and w not in _KIND_OF and w not in _BRAND_TOKENS]


def _specific(query: str) -> bool:
    """Czy zapytanie wskazuje model, a nie cala marke albo kolor: min. 2 slowa
    modelu albo jedno dluzsze (min. 4 znaki) lub z cyfra. Test 9.12.2026:
    "adidas Mc" (damskie buty golfowe) zebralo mediane 450 zl z kolaboracji
    Stella McCartney - falszywy alert z zyskiem 240 zl. "Nike Beige" = mediana
    wszystkich spodni Nike."""
    toks = _model_tokens(query)
    return len(toks) >= 2 or any(len(t) >= 4 or any(c.isdigit() for c in t) for t in toks)


def _token_in(tok: str, text_n: str) -> bool:
    if any(c.isdigit() for c in tok):
        # "550" pasuje do "bb550", ale nie do "5500"; "90" nie pasuje do "95".
        return re.search(r"(?<![0-9])" + re.escape(tok) + r"(?![0-9])", text_n) is not None
    return f" {tok} " in text_n


def _bad_words(title: str, query: str) -> bool:
    """Slowo dzieciece / komplet / podrobka w ogloszeniu, ktorego NIE ma
    w szukanym produkcie (np. kolor "Toro Bambino" w Jordan 4 to nie dzieciece).
    Dodatkowo symetryczna blokada pianki EVA (np. Birkenstock Boston EVA vs zamsz)."""
    t_n, q_n = M.norm(title), M.norm(query)
    if (" eva " in t_n) != (" eva " in q_n):
        return True
    for subs, words, _exc in (_KIDS, _NOT_COMPARABLE):
        if any(s in t_n and s not in q_n for s in subs):
            return True
        if any(f" {w} " in t_n and f" {w} " not in q_n for w in words):
            return True
    # Ochrona przed drogimi edycjami (Gore-Tex, Vibram, Cordura, LV8, LX, SB)
    # gdy szukamy zwyklego wydania.
    for ed in _SPECIAL_EDITIONS:
        ed_n = M.norm(ed).strip()
        if f" {ed_n} " in t_n and f" {ed_n} " not in q_n:
            return True
    if " sb " in t_n and " sb " not in q_n:
        return True
    # Zwykly model Low nie powinien brac cen z wersji Mid/High/Hi (i odwrotnie High/Hi z Low).
    if " low " in q_n and (" mid " in t_n or " high " in t_n or " hi " in t_n) and " low " not in t_n:
        return True
    if (" high " in q_n or " hi " in q_n) and " low " in t_n and " high " not in t_n and " hi " not in t_n:
        return True
    return False


_SIZE_NUM_RE = re.compile(r"^[wl]?\d+(?:[.,]\d+)?$", re.I)


def _foreign_collab(title: str, query: str, toks: list[str]) -> bool:
    """Ogloszenie z kolaboracja, ktorej nie ma w szukanym produkcie. Kolaboracje
    kosztuja 2-3 razy wiecej i zawyzaja mediane zwyklego modelu (test 9.12.2026:
    "PUMA x sparco Speedcat", "Puma speedcat x Fenty", "atmos pink x Puma
    Speedcat" przy zwyklej Pumie Speedcat). Obok "x" szukamy najblizszego slowa
    po obu stronach (kolory i "buty" pomijamy): slowo z zapytania (model, marka)
    jest OK, kazde inne to partner kolaboracji. Dlatego "adidas X Crazyfast"
    (linia butow X) przy zapytaniu o Crazyfast zostaje, "Puma x SNS Speedcat"
    zostaje przy zapytaniu o kolaboracje z SNS, a "32 x 34" (rozmiar) to nie
    kolaboracja."""
    words = (title or "").lower().split()
    q_words = set(M.norm(query).split())
    tok_set = set(toks)
    for i, w in enumerate(words):
        if w not in _COLLAB_X or i == 0 or i == len(words) - 1:
            continue
        if _SIZE_NUM_RE.match(words[i - 1]) and _SIZE_NUM_RE.match(words[i + 1]):
            continue
        for side in (reversed(words[:i]), words[i + 1:]):
            for nb in side:
                parts = M.norm(nb).split()
                if not parts:
                    continue
                if any(p in tok_set for p in parts) or all(p in q_words for p in parts):
                    break  # nasz model albo marka
                if all(p in _GENERIC or p in _KIND_OF for p in parts):
                    continue  # kolor, "buty", "og" - patrz dalej
                return True
    return False



_NEW_COND_TOKENS = (
    "nowy z metk", "nowy bez metk", "nowa z metk", "nowa bez metk",
    "nowe z metk", "nowe bez metk", "new with tag", "new without tag",
    "neu mit etikett", "neu ohne etikett", "brand new",
)


def is_new_condition(cond: str) -> bool:
    """Czy ogloszenie na Vinted to towar NOWY (z metka albo bez metki)."""
    c = M.norm(cond).strip()
    if not c:
        return True  # brak pola stanu (np. uproszczone testy) - nie odrzucamy
    return any(tok in c for tok in _NEW_COND_TOKENS)


# Prawdziwe kody stylowe producentow (nie wewnetrzne SKU sklepu typu XYZ-123-INTERNAL):
# Nike/Jordan: CW2288-111, IO9300-201, FZ5808-001
# adidas: JP7998, EG4957, IH1519, HN5500, B75806
# Puma: 403475-02, 398846-01
# The North Face: NF0A7ZIN, NF0A3C8D
# New Balance: U9060ECA, M2002RDA, BB550WWG
_STYLE_CODE_PATTERNS = (
    re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{4}-\d{3})(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])(\d{6}-\d{3})(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])(\d{6}-\d{2})(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])(NF0A[A-Z0-9]{4})(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,2}\d{3,4}[A-Z]{2,3})(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{4})(?![A-Za-z0-9])"),
)
_FALSE_STYLE_CODE_RE = re.compile(
    r"^(?:(?:SS|FW|AW|SP|FA|HO|SU|EU|PL|UK|US|DE|XL|XS|XX)20[123]\d|(?:PL|EU|UK|US|XL|XS|XX|NO)\d{4})$"
)


def extract_style_code(sku: str = "", title: str = "", url: str = "") -> str:
    """Wyciaga prawdziwy kod modelu producenta (np. CW2288-111, JP7998, 403475-02).
    Odrzuca wewnetrzne kody sklepow typu XYZ-123-INTERNAL, kody sezonow i czyste ciagi cyfr."""
    for source in (sku or "", title or "", url or ""):
        if not source:
            continue
        up = source.upper()
        for rx in _STYLE_CODE_PATTERNS:
            for m in rx.finditer(up):
                code = m.group(1)
                if code.isdigit() or _FALSE_STYLE_CODE_RE.match(code):
                    continue
                if "INTERNAL" in up and (source == (sku or "") or "INTERNAL" in up[max(0, m.start() - 12):m.end() + 12]):
                    continue
                return code
    return ""


def _quantile_price(prices: list[float], q: float = 0.5) -> float:
    """Kwantyl cen (0.5 = mediana, 0.25 = dolny prog szybkiej sprzedazy P25)."""
    s = sorted(prices)
    if len(s) == 1:
        return round(s[0], 2)
    if q >= 0.499 and q <= 0.501:
        return round(statistics.median(s), 2)
    pos = max(0.0, min(1.0, q)) * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    val = s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (pos - lo)
    return round(val, 2)


def match_score(item: dict, query: str, kind: str = "", only_new: bool = False,
                title_hint: str = "") -> float | None:
    """Jak dobrze ogloszenie z Vinted pasuje do szukanego produktu.
    Gdy zapytaniem jest kod producenta SKU (np. 'adidas B75806'), Vinted dopasowuje
    kod w opisie ogloszenia, a w tytule sprzedajacy pisze 'Nowe buty adidas Samba OG'.
    Wtedy title_hint pozwala potwierdzic zgodnosc modelu po tytule produktu."""
    if only_new and item.get("condition") and not is_new_condition(item.get("condition", "")):
        return None
    q_brand = M.brand_of(query) or (M.brand_of(title_hint) if title_hint else "")
    if q_brand:
        raw_brand = (item.get("brand") or "").strip()
        raw_brand_n = M.norm(raw_brand).strip()
        generic_brand = raw_brand_n in ("", "bez marki", "inna", "inna marka", "other", "no brand", "unbranded", "sonstige", "autre", "none")
        it_brand = M.brand_of(raw_brand) if not generic_brand else M.brand_of(item.get("title", ""))
        if not it_brand or M.brand_family(it_brand) != M.brand_family(q_brand):
            return None
    title = item.get("title", "")
    guard_q = f"{query} {title_hint}".strip() if title_hint else query
    if _bad_words(title, guard_q):
        return None
    guard_toks = _model_tokens(guard_q)
    if _foreign_collab(title, guard_q, guard_toks):
        return None
    size = item.get("size", "")
    if size and (_KIDS_SIZE_RE.search(size) or M.only_kids_sizes([size], "footwear" if kind == "shoes" else "")):
        return None
    if not _same_kind(kind, product_kind(title)):
        return None
    if kind == "shoes" and size and _LETTER_SIZE_RE.match(size):
        return None  # rozmiar M / XL / uniwersalny to nie buty
    if kind == "shoes" and not size and float(item.get("price") or 0) < 80.0:
        return None  # brak rozmiaru i niska cena w obuwiu = akcesoria/worek/pudelko
    toks = _model_tokens(query)
    if not toks:
        return 1.0
    text_n = M.norm(title)
    numeric = [t for t in toks if any(c.isdigit() for c in t)]
    direct_ok = not (numeric and not _token_in(numeric[0], text_n))
    if direct_ok:
        hits = sum(1 for t in toks if _token_in(t, text_n))
        if hits >= max(1, math.ceil(0.5 * len(toks))):
            return hits / len(toks)
    if title_hint:
        htoks = _model_tokens(title_hint)
        if htoks:
            hnum = [t for t in htoks if any(c.isdigit() for c in t)]
            if not (hnum and not _token_in(hnum[0], text_n)):
                hhits = sum(1 for t in htoks if _token_in(t, text_n))
                if hhits >= max(1, math.ceil(0.5 * len(htoks))):
                    return round(0.95 * (hhits / len(htoks)), 4)
    return None


def comparable(item: dict, query: str, kind: str = "", only_new: bool = False,
               title_hint: str = "") -> bool:
    """Czy ogloszenie z Vinted to ten sam produkt, ktorego szukamy."""
    return match_score(item, query, kind, only_new=only_new, title_hint=title_hint) is not None


def median_of_listings(items: list[dict], query: str, kind: str = "",
                       min_offers: int = 3, only_new: bool = False,
                       quantile: float = 0.5, title_hint: str = "") -> tuple[float | None, int]:
    """(cena_ref, liczba ogloszen) z najlepiej pasujacych ogloszen.
    quantile=0.5 -> mediana; quantile=0.25 -> dolny prog szybkiej sprzedazy (P25).
    only_new=True -> odrzuca rzeczy uzywane (porownujemy nowy towar ze sklepu
    wylacznie z nowymi ogloszeniami na Vinted)."""
    scored, seen = [], set()
    for it in items:
        if it["price"] < 5:
            continue
        score = match_score(it, query, kind, only_new=only_new, title_hint=title_hint)
        if score is None:
            continue
        # Ten sam sprzedawca/bot wystawiajacy 10 rozmiarow pod tym samym tytulem i cena
        # (np. 10x Campus 00s po 542 zl) nie moze liczyc sie jak 10 niezaleznych ofert.
        key = (M.norm(it.get("title", "")), round(float(it["price"])))
        if key in seen:
            continue
        seen.add(key)
        scored.append((score, it["price"]))
    prices: list[float] = []
    for level in (1.0, 0.75, 0.0):
        prices = [p for s, p in scored if s >= level - 1e-9]
        if len(prices) >= min_offers:
            break
    if not prices:
        return None, 0
    return _quantile_price(prices, quantile), len(prices)


class VintedChecker:
    """Wycena na Vinted PL + wspolny cennik 24/7 (data/vinted_prices.json).

    - Lokalnie (polskie IP): odpytuje Vinted z filtrem TYLKO nowych rzeczy
      (status_ids[]=6&status_ids[]=1), liczy dolny prog szybkiej sprzedazy (P25)
      zamiast mediany uzywek i zapisuje wyniki do vinted_prices.json.
    - W chmurze (GitHub Actions): max_queries=0 (zero zapytan sieciowych do
      Vinted), ale czyta vinted_prices.json z repo, wiec 24/7 zna realne ceny!
    """

    def __init__(self, db_path: str, mode: str = "local", max_queries: int = 80,
                 cache_ttl_hours: int = 24, min_interval: float = 2.0, min_offers: int = 3,
                 new_only: bool = True, price_quantile: float = 0.25,
                 price_book_path: str | None = None, price_book_ttl_days: float = 7.0,
                 persist_price_book: bool = True, brain=None):
        self.mode = mode
        self.brain = brain
        self._title_hint = "" 
        self.max_queries = max_queries
        self.min_offers = min_offers
        self.new_only = new_only
        self.price_quantile = price_quantile
        self.ttl = cache_ttl_hours * 3600
        self.min_interval = min_interval
        self.price_book_path = price_book_path
        self.price_book_ttl = price_book_ttl_days * 86400
        self.persist_price_book = persist_price_book
        self.price_book: dict[str, dict] = {}
        self._price_book_ci: dict[str, dict] = {}
        self._price_book_dirty = False
        self.queries_used = 0
        self.stats = {"queries": 0, "cache_hits": 0, "price_book_hits": 0,
                      "sku_hits": 0, "no_results": 0, "http_errors": 0,
                      "blocked": 0, "listings_seen": 0, "listings_used": 0,
                      "skipped_hopeless": 0, "skipped_vague": 0}
        self.blocked_for_run = False
        self.last_query = ""
        self.last_source = ""
        self._last_hit_source = ""
        self._last = 0.0
        self.db = sqlite3.connect(db_path)
        # v7: tylko nowe rzeczy + sortowanie od najtanszych (price_low_to_high)
        # + filtr kategorii catalog_ids[] + deduplikacja spamu rozmiarowego + prog P25.
        for old in ("vinted_cache", "vinted_cache_v2", "vinted_cache_v3",
                    "vinted_cache_v4", "vinted_cache_v5", "vinted_cache_v6"):
            self.db.execute(f"DROP TABLE IF EXISTS {old}")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS vinted_cache_v7 "
            "(query TEXT PRIMARY KEY, median REAL, offers INTEGER, ts REAL)"
        )
        self.db.commit()
        if price_book_path:
            self._load_price_book()

    def _load_price_book(self):
        if not self.price_book_path or not os.path.exists(self.price_book_path):
            return
        try:
            with open(self.price_book_path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "version" in data and int(data.get("version") or 0) < 7:
                self.price_book = {}
                return
            entries = data.get("entries", data) if isinstance(data, dict) else {}
            now = time.time()
            for k, v in (entries or {}).items():
                if not isinstance(v, dict):
                    continue
                ts = float(v.get("ts") or 0)
                if now - ts <= self.price_book_ttl and v.get("price") is not None:
                    entry = {
                        "price": float(v["price"]),
                        "offers": int(v.get("offers") or 0),
                        "ts": ts,
                    }
                    self.price_book[k] = entry
                    kl = k.lower()
                    prev = self._price_book_ci.get(kl)
                    if prev is None or ts >= float(prev.get("ts") or 0):
                        self._price_book_ci[kl] = entry
        except Exception:
            self.price_book = {}

    def save_price_book(self):
        if not (self.price_book_path and self.persist_price_book and self._price_book_dirty):
            return
        now = time.time()
        by_ci: dict[str, tuple[str, dict]] = {}
        for k, v in self.price_book.items():
            if now - float(v.get("ts") or 0) <= self.price_book_ttl and v.get("price") is not None:
                kl = k.lower()
                prev = by_ci.get(kl)
                if prev is None or float(v.get("ts") or 0) >= float(prev[1].get("ts") or 0):
                    by_ci[kl] = (k, v)
        fresh = {k: v for k, v in by_ci.values()}
        # Maksymalnie 1500 najnowszych wpisow (lekki plik ~150 KB w repo).
        if len(fresh) > 1500:
            items = sorted(fresh.items(), key=lambda kv: -float(kv[1].get("ts") or 0))[:1500]
            fresh = dict(items)
        os.makedirs(os.path.dirname(os.path.abspath(self.price_book_path)), exist_ok=True)
        payload = {
            "version": 7,
            "new_only": self.new_only,
            "quantile": self.price_quantile,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "count": len(fresh),
            "entries": fresh,
        }
        tmp = self.price_book_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.price_book_path)
        self._price_book_dirty = False

    def close(self):
        try:
            self.save_price_book()
        finally:
            self.db.close()

    @staticmethod
    def _key(query: str, kind: str = "") -> str:
        return f"{query} [{kind}]" if kind else query

    def _pb_get(self, key: str) -> dict | None:
        return self.price_book.get(key) or self._price_book_ci.get(key.lower())

    def _cached(self, key: str):
        row = self.db.execute(
            "SELECT median, offers, ts FROM vinted_cache_v7 WHERE query=? OR LOWER(query)=LOWER(?) ORDER BY ts DESC LIMIT 1",
            (key, key),
        ).fetchone()
        if not row or time.time() - row[2] > self.ttl:
            return None
        return row[0], row[1]

    def _store(self, key: str, median: float | None, offers: int):
        now = time.time()
        self.db.execute(
            "INSERT OR REPLACE INTO vinted_cache_v7 VALUES (?,?,?,?)",
            (key, median, offers, now),
        )
        self.db.commit()
        # Do wspolnego cennika trafiaja tylko wiarygodne wyceny (>= min_offers),
        # zeby pojedyncza zawyzona oferta nie zatruwala cennika na 7 dni.
        if self.price_book_path and median is not None and offers >= self.min_offers:
            entry = {"price": round(float(median), 2), "offers": int(offers), "ts": now}
            self.price_book[key] = entry
            self._price_book_ci[key.lower()] = entry
            self._price_book_dirty = True

    @staticmethod
    def summarize(body: str, query: str, kind: str = "", min_offers: int = 3,
                  only_new: bool = False, quantile: float = 0.5,
                  title_hint: str = "") -> tuple[float | None, int, int]:
        """(cena_ref, uzyte_ogloszenia, wszystkie_ogloszenia) z HTML katalogu Vinted."""
        items = parse_catalog_items(body)
        if items:
            ref, n = median_of_listings(items, query, kind, min_offers,
                                        only_new=only_new, quantile=quantile,
                                        title_hint=title_hint)
            return ref, n, len(items)
        prices = parse_catalog_pln_prices(body)
        if not prices:
            return None, 0, 0
        return _quantile_price(prices, quantile), len(prices), len(prices)

    def get_prices(self, query: str, kind: str = "") -> tuple[float | None, int] | None:
        """Zwraca (cena_ref_pln, liczba_ofert), (None, 0) gdy brak pasujacych ofert,
        albo None (brak danych: blokada, limit zapytan, tryb cloud bez wpisu w cenniku)."""
        key = self._key(query, kind)
        cached = self._cached(key)
        if cached:
            self.stats["cache_hits"] += 1
            self._last_hit_source = "cache"
            return cached
        pb = self._pb_get(key)
        if pb is not None:
            self.stats["price_book_hits"] += 1
            self._last_hit_source = "price_book"
            return pb["price"], pb["offers"]
        if self.brain is not None and self.brain.is_dead_query(key):
            self.stats["cache_hits"] += 1
            self._last_hit_source = "brain_dead"
            return None, 0
        if self.blocked_for_run or self.queries_used >= self.max_queries:
            return None
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        url = "https://www.vinted.pl/catalog?search_text=" + quote_plus(query)
        if self.new_only:
            url += "&status_ids[]=6&status_ids[]=1"
        url += "&order=price_low_to_high"
        for cid in VINTED_CATALOG_IDS.get(kind, ()):
            url += f"&catalog_ids[]={cid}"
        status, body = fetch(url, timeout=16.0)
        self._last = time.time()
        self.queries_used += 1
        self.stats["queries"] += 1
        if is_blocked(status):
            self.blocked_for_run = True
            self.stats["blocked"] += 1
            return None
        if status != 200:
            self.stats["http_errors"] += 1
            return None
        ref, n, seen = self.summarize(body, query, kind, self.min_offers,
                                      only_new=self.new_only, quantile=self.price_quantile,
                                      title_hint=self._title_hint)
        self.stats["listings_seen"] += seen
        self.stats["listings_used"] += n
        if ref is None:
            self.stats["no_results"] += 1
            self._store(key, None, 0)
            if self.brain is not None:
                self.brain.remember_dead_query(key)
            return None, 0
        self._store(key, ref, n)
        if self.brain is not None:
            self.brain.clear_dead_query(key)
        self._last_hit_source = "live"
        return ref, n

    def _fast_memory_hit(self, queries: list[str], kind: str) -> tuple[tuple[float, int], str, str] | None:
        """Zanim spalimy zapytanie sieciowe na rozbudowany 5-wyrazowy tytul ze sklepu,
        sprawdza czy w lokalnym cache albo wspolnym cenniku (price_book) mamy juz
        solidna wycene (>= min_offers) dla ktoregos z wariantow tego modelu."""
        for q in queries:
            key = self._key(q, kind)
            cached = self._cached(key)
            if cached and cached[0] is not None and cached[1] >= self.min_offers:
                self.stats["cache_hits"] += 1
                return cached, q, "cache"
            pb = self._pb_get(key)
            if pb is not None and pb.get("price") is not None and int(pb.get("offers") or 0) >= self.min_offers:
                self.stats["price_book_hits"] += 1
                return (pb["price"], pb["offers"]), q, "price_book"
        return None

    def lookup(self, brand: str, title: str, kind: str = "",
               extra: tuple[str, ...] = (), style_code: str = "") -> tuple[float, int] | None:
        """Szuka wyceny na Vinted:
        1) sprawdza wyuczone aliasy i pamiec cache / price_book (zero marnowania limitu),
        2) jesli jest prawdziwy kod producenta (style_code, np. CW2288-111), sprawdza
           dokladna kolorystyke (brand + style_code) z podpowiedzia tytulu dla match_score,
        3) inaczej schodzi po wariantach modelu (query_variants) i watchliscie (extra)."""
        self.last_query = ""
        self.last_source = ""
        is_eva = " eva " in M.norm(title)
        variants = []
        for q in query_variants(brand, title):
            if is_eva and " eva " not in M.norm(q):
                q = f"{q} EVA"
            if q not in variants:
                variants.append(q)
        base_sig = variants[0] if variants else ""

        queries: list[str] = []
        if self.brain is not None and base_sig:
            learned_q = self.brain.learned_alias(self._key(base_sig, kind))
            if learned_q and learned_q not in queries:
                queries.append(learned_q)

        sku_query = ""
        if style_code:
            sku_query = f"{brand} {style_code}".strip() if brand else style_code
            if is_eva and sku_query and " eva " not in M.norm(sku_query):
                sku_query = f"{sku_query} EVA"
            if sku_query and sku_query not in queries:
                queries.append(sku_query)

        for q in variants:
            if q not in queries:
                queries.append(q)
        for q in extra:
            if not q:
                continue
            if is_eva and " eva " not in M.norm(q):
                q = f"{q} EVA"
            if q not in queries and _specific(q):
                queries.append(q)
        if not queries:
            self.stats["skipped_vague"] += 1
            return None

        # Najpierw zawsze sprawdzamy pamiec (cache / price_book) dla wszystkich wariantow
        # (w tym SKU i modelu): oszczedza zbedne zapytania sieciowe do Vinted.
        mem = self._fast_memory_hit(queries, kind)
        if mem is not None:
            res_m, q_m, src_m = mem
            self.last_query = q_m
            self.last_source = src_m
            return res_m

        hint_for_sku = variants[-1] if variants else (extra[0] if extra else build_query(brand, title))
        best, best_q, best_src = None, "", ""
        sku_price_cap: float | None = None
        live_attempts = 0
        max_live_per_item = 2
        for q in queries:
            if live_attempts >= max_live_per_item:
                break
            q_before = self.queries_used
            self._last_hit_source = ""
            self._title_hint = hint_for_sku if (sku_query and q == sku_query) else ""
            try:
                res = self.get_prices(q, kind)
            finally:
                self._title_hint = ""
            if self.queries_used > q_before:
                live_attempts += 1
            if res is None:
                if self.blocked_for_run or not self.price_book:
                    break
                continue
            if res[0] is None:
                continue
            src = self._last_hit_source or "live"
            if q == sku_query and src == "live":
                src = "live_sku"
            elif src == "live":
                src = "live_model"
            # Jesli dokladne zapytanie po SKU zwrocilo 1..(min_offers-1) realnych ofert,
            # szerszy fallback po nazwie modelu nie moze zawyzyc ceny ponad dokladny SKU.
            if q == sku_query and res[1] > 0:
                sku_price_cap = res[0]
            eff_res = res
            if sku_price_cap is not None and q != sku_query and res[0] > sku_price_cap:
                eff_res = (sku_price_cap, res[1])
            if best is None or eff_res[1] > best[1]:
                best, best_q, best_src = eff_res, q, src
            if eff_res[1] >= self.min_offers:
                if q == sku_query:
                    self.stats["sku_hits"] += 1
                elif self.brain is not None and base_sig and q != base_sig:
                    self.brain.remember_query_alias(self._key(base_sig, kind), q, eff_res[1])
                break
        self.last_query = best_q
        self.last_source = best_src
        return best

    def _priority(self, cand, min_profit: float, min_mult: float) -> float:
        """Jak blisko jest oferta do progu zysku przy sprzedazy NOWEJ rzeczy
        za ok. 65% ceny katalogowej (z premia dla odziezy, polskich sklepow i wyuczonych zrodel)."""
        o = cand.offer
        cost = min(o.total_cost_pln, o.bundle_2x_cost_pln if o.shipping_pln > 25 else o.total_cost_pln, o.effective_promo_cost_pln if o.promo_price_pln else o.total_cost_pln)
        need = max(min_mult * cost, (cost + min_profit) / 0.9)
        ref_p = o.original_price_pln or (cand.market_median_pln if cand.market_stores >= 2 else None) or o.price_pln
        guess = 0.65 * ref_p
        bonus = 15.0 if o.category != "footwear" else 0.0
        if o.currency == "PLN":
            bonus += 10.0  # polskie sklepy: tani zwrot, mniejsze ryzyko
        if self.brain is not None:
            bonus += self.brain.store_priority_bonus(o.store_id)
        return guess - need + bonus

    def enrich(self, candidates: list, min_profit: float = 50.0, min_mult: float = 1.5) -> int:
        """Dopisz wycene Vinted do najlepszych kandydatow (z sieci lokalnie
        albo z cennika vinted_prices.json w chmurze) + ucz sie chodliwych modeli."""
        if not candidates:
            return 0

        def _has_demand_tag(c) -> bool:
            return bool(c.watchlist_match or getattr(c, "rising_match", ""))

        def _queue_tier(c) -> int:
            o = c.offer
            cap = 200.0 if o.category == "footwear" else 150.0
            in_code_budget = bool(o.promo_code and o.promo_price_pln and o.promo_price_pln <= cap + 30.0 and o.effective_promo_cost_pln <= 250.0)
            in_main_budget = (o.price_pln <= cap and o.total_cost_pln <= 250.0) or in_code_budget
            if in_main_budget and c.market_stores >= 2 and c.market_median_pln and o.price_pln <= c.market_median_pln * 0.50:
                return 0  # Podejrzanie niska cena wobec innych sklepow (np. cichy blad walutowy)
            if in_main_budget and _has_demand_tag(c):
                return 0  # Watchlista lub wyuczony hit Vinted w glownym budzecie
            if in_main_budget and ((o.discount_pct >= 60.0 and c.market_stores >= 2) or o.discount_pct >= 80.0):
                return 1  # Potencjalny MEGA_DEAL / PRICE_ERROR na stronie glownej
            if in_main_budget:
                return 2  # Pozostali kandydaci w glownym budzecie
            return 3      # Drozsze oferty (>250 zl) z zakladek pobocznych dopiero na koncu

        ordered = sorted(
            candidates,
            key=lambda c: (_queue_tier(c), 0 if _has_demand_tag(c) else 1, -self._priority(c, min_profit, min_mult)),
        )
        enriched = 0
        run_memo: dict[tuple[str, str, str, str], tuple] = {}
        tier3_live_cap = max(10, int(self.max_queries * 0.65)) if self.max_queries > 0 else 0
        for cand in ordered:
            o = cand.offer
            best_cost = min(o.bundle_2x_cost_pln if o.shipping_pln > 25 else o.total_cost_pln, o.effective_promo_cost_pln if o.promo_price_pln else o.total_cost_pln)
            if o.original_price_pln and o.original_price_pln * 0.9 - best_cost < min_profit:
                self.stats["skipped_hopeless"] += 1
                continue
            low_margin_no_live = bool(
                not _has_demand_tag(cand)
                and o.original_price_pln
                and o.original_price_pln * 0.74 - best_cost < min_profit
            )
            kind = store_kind(o.title, o.category)
            sc = extract_style_code(o.sku, o.title, o.url)
            bq = build_query(o.brand, o.title)
            memo_q = bq if (sc or len(bq.split()) >= 3) else f"{bq}|{M.norm(o.title)[:64]}"
            memo_k = (o.brand, memo_q, kind, sc)
            if memo_k in run_memo:
                res, lq, lsrc = run_memo[memo_k]
            else:
                extra_list = []
                if cand.watchlist_match:
                    extra_list.append(watchlist_query(cand.watchlist_match))
                elif getattr(cand, "rising_match", ""):
                    extra_list.append(cand.rising_match)
                # Dla drogich ofert z zakladek pobocznych (>250 zl) nie spalamy koncowki limitu sieciowego.
                saved_max = self.max_queries
                if low_margin_no_live or (_queue_tier(cand) >= 3 and self.queries_used >= tier3_live_cap):
                    self.max_queries = self.queries_used
                try:
                    res = self.lookup(o.brand, o.title, kind, tuple(extra_list), style_code=sc)
                finally:
                    self.max_queries = saved_max
                lq, lsrc = self.last_query, self.last_source
                if res is not None or not self.blocked_for_run:
                    run_memo[memo_k] = (res, lq, lsrc)
            if res is None:
                continue
            cand.vinted_median_pln, cand.vinted_offers = res
            if lq:
                cand.vinted_query = lq
            if lsrc:
                cand.vinted_source = lsrc
            if kind:
                cand.vinted_kind = kind
            if self.brain is not None and res[0] is not None and res[1] >= 12:
                self.brain.learn_rising_model(
                    brand=o.brand,
                    query=lq or build_query(o.brand, o.title),
                    category=o.category,
                    median_pln=res[0],
                    offers=res[1],
                    already_on_watchlist=bool(cand.watchlist_match),
                )
            enriched += 1
        return enriched

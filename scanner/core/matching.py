"""Dopasowanie ofert - jedno miejsce dla wszystkich connectorow i pipeline.

- marka: whitelist z aliasami i granicami slow. Producent (vendor / pole
  "marka" w sklepie) rozstrzyga; tytul tylko pomocniczo. Wczesniej marka
  byla szukana jako podciag tekstu, wiec np. "Kappa ... Nike Air" albo
  kolaboracje innych marek wpadaly jako Nike.
- kategoria: buty / odziez po typie produktu, slowach (PL/EN/DE/FR/IT/ES/
  skandynawskie) i nazwach modeli butow. Wczesniej np. "Nike Air Max 90"
  bez slowa "buty" byl liczony jako odziez (limit 150 zl zamiast 200 zl
  i cap butow 30% nie dzialal).
- smieci: dzieciece (GS/PS/TD, junior...), akcesoria i stroje druzynowe -
  filtrowane po calych slowach (lista w config/rules.yaml).
- watchlista: frazy z granicami slow ("jordan 1" nie lapie "jordan 11"),
  "a+b" = wszystkie czesci, "re:" = wyrazenie regularne. Buty z watchlisty
  nie pasuja do koszulek z tym samym modelem w nazwie i odwrotnie.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

# Kanoniczna marka -> aliasy (po normalizacji: male litery, bez ogonkow/umlautow).
BRAND_ALIASES: dict[str, list[str]] = {
    "Nike": ["nike"],
    "Reebok": ["reebok"], "Under Armour": ["under armour", "under armor"],
    "Champion": ["champion"], "Tommy Hilfiger": ["tommy hilfiger","tommy jeans"],
    "Calvin Klein": ["calvin klein"], "Gant": ["gant"], "Hugo Boss": ["hugo boss","boss","hugo"],
    "Fred Perry": ["fred perry"], "Superdry": ["superdry"], "Ellesse": ["ellesse"],
    "Napapijri": ["napapijri"], "Diesel": ["diesel"], "Guess": ["guess"],
    "Fila": ["fila"], "Kappa": ["kappa"], "Umbro": ["umbro"], "Gymshark": ["gymshark"],
    "Lyle & Scott": ["lyle scott","lyle and scott"], "EA7": ["ea7","emporio armani"],
    "Pepe Jeans": ["pepe jeans"], "G-Star RAW": ["g star raw","g star"], "Mizuno": ["mizuno"],
    "Jack Wolfskin": ["jack wolfskin"], "Arc'teryx": ["arc teryx","arcteryx"],
    "New Era": ["new era"], "4F": ["4f"],
    "Saucony": ["saucony"],
    "Jordan": ["air jordan", "jordan"],
    "adidas": ["adidas"],
    "New Balance": ["new balance", "newbalance"],
    "The North Face": ["the north face", "north face", "tnf"],
    "Carhartt WIP": ["carhartt wip", "carhartt"],
    "Asics": ["asics"],
    "Salomon": ["salomon"],
    "Puma": ["puma"],
    "Ralph Lauren": ["polo ralph lauren", "ralph lauren"],
    "Stüssy": ["stussy"],
    "Patagonia": ["patagonia"],
    "Birkenstock": ["birkenstock"],
    "Dickies": ["dickies"],
    "Timberland": ["timberland"],
    "Hoka": ["hoka one one", "hoka"],
    "On Running": ["on running"],
    "Levi's": ["levi s", "levis"],
    "Columbia": ["columbia"],
    "Helly Hansen": ["helly hansen"],
    "Vans": ["vans"],
    "Converse": ["converse"],
    "Lacoste": ["lacoste"],
    "Oakley": ["oakley"],
}
# Rodziny marek dla watchlisty (Air Jordan to Nike).
BRAND_FAMILY = {"Jordan": "Nike"}

_TRANS = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae",
                        "ß": "ss", "đ": "d", "œ": "oe"})


def norm(text: str) -> str:
    """'Air Force 1 '07 – Biały/Weiß' -> ' air force 1 07 bialy weiss '.
    Spacje na brzegach ulatwiaja dopasowanie calych slow: ' fraza ' in tekst."""
    t = (text or "").translate(_TRANS)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return f" {t} " if t else " "


def _has(text_n: str, phrase_n: str) -> bool:
    return f" {phrase_n.strip()} " in text_n


_ALIAS_N = [(brand, [norm(a).strip() for a in aliases]) for brand, aliases in BRAND_ALIASES.items()]


def _brand_hits(text_n: str) -> list[tuple[int, str]]:
    hits = []
    for brand, aliases in _ALIAS_N:
        for a in aliases:
            i = text_n.find(f" {a} ")
            if i >= 0:
                hits.append((i, brand))
                break
    return sorted(hits)


def brand_of(title: str, vendor: str = "") -> str:
    """Marka z whitelisty albo ''.
    - jest producent (vendor) z listy -> ta marka (pierwsza wg pozycji);
    - producent spoza listy (np. Kappa, Arcteryx) -> marka tylko wtedy, gdy
      tytul ZACZYNA sie od marki z listy (sklepy z vendorem = nazwa sklepu);
    - brak producenta -> pierwsza marka z listy w tytule."""
    v = norm(vendor)
    t = norm(title)
    if v.strip():
        hits = _brand_hits(v)
        if hits:
            return hits[0][1]
        hits = _brand_hits(t)
        if hits and hits[0][0] == 0:
            return hits[0][1]
        return ""
    hits = _brand_hits(t)
    return hits[0][1] if hits else ""


def brand_family(brand: str) -> str:
    return BRAND_FAMILY.get(brand, brand)


# --- kategoria -------------------------------------------------------------
_FOOTWEAR = (
    "shoe shoes sneaker sneakers trainer trainers boot boots footwear buty butow obuwie trampki "
    "sneakersy polbuty kozaki botki trzewiki schuh schuhe sneakerschuhe laufschuh laufschuhe "
    "sportschuh sportschuhe turnschuh turnschuhe stiefel halbschuhe sko skor chaussure chaussures "
    "scarpe scarpa zapatillas zapatilla baskets mule mules loafer loafers clog clogs slipper slippers "
    "klapki sandal sandals sandaly slide slides korki lanki halowki turfy espadrilles"
).split()
_APPAREL = (
    "t shirt|tshirt|t shirts|tshirts|tee|tees|shirt|shirts|hoodie|hoody|hoodies|hooded|sweatshirt|"
    "sweatshirts|sweater|sweaters|crewneck|jacket|jackets|kurtka|kurtki|bluza|bluzy|koszulka|koszulki|"
    "koszula|spodnie|pants|trousers|shorts|spodenki|szorty|jeans|dzinsy|dres|dresy|tracksuit|"
    "track top|track jacket|track pants|vest|kamizelka|bezrekawnik|cardigan|fleece|parka|coat|plaszcz|"
    "anorak|jersey|longsleeve|long sleeve|joggers|jogger|leggings|legginsy|jacke|hose|pullover|"
    "kapuzenpullover|veste|pantalon|chemise|felpa|giacca|pantaloni|maglia|maglietta|camiseta|"
    "sudadera|chaqueta|troja|byxor|jakke|bukser|genser|huppari|takki|housut|overshirt|windbreaker|"
    "wiatrowka|puffer|puchowka|gilet|bodywarmer|skirt|spodnica|dress|sukienka|polar|sweter|golf|"
    "kombinezon|jumpsuit|tank top|crop top|polo shirt|koszulka polo|sweatpants|sweat pants|tights"
)
_APPAREL_RE = re.compile(r" (?:%s) " % _APPAREL)
_FOOTWEAR_MODEL_RE = re.compile(
    r" (?:air max|air force|af ?1|dunk|jordan [1-9][0-9]?|aj ?[1-9]|blazer (?:low|mid)|cortez|"
    r"pegasus|vomero|samba|sambae|gazelle|campus|superstar|stan smith|spezial|ultra ?boost|nmd|"
    r"forum (?:low|mid|high|84)|ozweego|handball (?:spezial|top|pro)|sl 72|gel [a-z0-9]+|gel[0-9]+|kayano|nimbus|"
    r"xt ?6|xt ?4|acs pro|speedcross|9060|2002r|m2002r[a-z0-9]*|1906r|990v[0-9]|"
    r"(?:bb|u|mr|ml|gm|bbw)?(?:550|530|574|327|480|237)[a-z0-9]*|suede (?:classic|xl|vtg)|"
    r"palermo|speedcat|clyde|rs x|huarache|air presto|vapormax|air max plus|tn|p ?6000|yeezy|chuck 70|chuck taylor|one star) ")


def category_of(title: str, ptype: str = "") -> str:
    """'footwear' albo 'apparel'. Najpierw typ produktu ze sklepu, potem
    slowa w tytule, na koncu nazwy modeli butow. Domyslnie odziez."""
    p = norm(ptype).replace(" polo ralph lauren ", " ").replace(" golf wang ", " ").replace(" golf le fleur ", " ")
    t = norm(title).replace(" polo ralph lauren ", " ").replace(" golf wang ", " ").replace(" golf le fleur ", " ")
    for text in (p, t):
        if not text.strip():
            continue
        if any(f" {w} " in text for w in _FOOTWEAR):
            return "footwear"
        if _APPAREL_RE.search(text):
            return "apparel"
    if _FOOTWEAR_MODEL_RE.search(t):
        return "footwear"
    return "apparel"


def is_apparel_text(title: str) -> bool:
    return bool(_APPAREL_RE.search(
        norm(title).replace(" polo ralph lauren ", " ").replace(" golf wang ", " ").replace(" golf le fleur ", " ")
    ))


# --- smieci: dzieciece, akcesoria, stroje druzynowe ---------------------------
def _norm_list(items) -> list[str]:
    out = []
    for it in items or []:
        n = norm(str(it)).strip()
        if n and n not in out:
            out.append(n)
    return out


def compile_blacklist(substrings: list[str], words: list[str], exceptions: list[str] | None = None):
    """(podciagi, cale slowa, wyjatki) - wszystko po normalizacji, wiec
    "rękawicz" i "rekawicz" to jedno haslo, a "Rękawiczki" pasuje do obu."""
    return _norm_list(substrings), _norm_list(words), _norm_list(exceptions)


_URL_KIDS_WORDS = (
    "infant", "infants", "toddler", "preschool", "pre school", "grade school",
    "little kids", "big kids", "older kids", "younger kids",
    "kleinkind", "enfant", "enfants", "boys", "girls", "crib",
    "gs", "ps", "td", "bp", "bt", "bg", "gg", "jr", "jnr", "yth",
)


def junk_reason(title: str, ptype: str, blacklist, url: str = "") -> str:
    """Zwraca dopasowane haslo z czarnej listy albo ''.
    Sprawdza takze sciezke URL (np. 50style/Sizeer ukrywaja '-dla-malych-dzieci-'
    oraz '-dla-maluchow-i-niemowlat-' wylacznie w linku produktu, a nie w tytule!)."""
    subs, wds, exc = blacklist
    text = norm(f"{title} {ptype}")
    for e in exc:
        text = text.replace(f" {e} ", " ")
    for s in subs:
        if s in text:
            return s
    for w in wds:
        if f" {w} " in text:
            return w
    if url:
        u_path = norm(urlparse(url).path)
        for e in exc:
            u_path = u_path.replace(f" {e} ", " ")
        for s in subs:
            if len(s) >= 4 and s in u_path:
                return s
        for kw in _URL_KIDS_WORDS:
            if f" {kw} " in u_path:
                return kw
    return ""


_KIDS_SIZE_RE = re.compile(
    r"^\s*(?:us\s*)?\d{1,2}(?:[.,]5)?\s*[yc]\s*$"          # US 5Y, 10.5C
    r"|\b(?:us\s*)?\d{1,2}(?:[.,]5)?\s*[yc]\b"             # US 4.5Y / EU 36.5
    r"|^\s*(?:9[2-9]|1[0-5]\d|16[0-4])(?:\s*[-/]\s*(?:9[2-9]|1[0-5]\d|16[0-4]))?\s*(?:cm)?\s*$"  # 128, 128/134, 140 cm
    r"|^\s*(?:[2-5]t|(?:3|6|9|12|18|24)\s*m)\s*$"           # 2T-5T, 6M-24M
    r"|^\s*\d{1,2}\s*[-/]\s*\d{1,2}\s*(?:y|yrs|years|lat|lata|jahre|ans)\b", re.I)  # 8-10 years
_KIDS_EU_SHOE_RE = re.compile(r"^(?:EU\s*)?(1[6-9]|2\d|3[0-4])(?:[.,]5|\s*[12]/3)?$", re.I)


def only_kids_sizes(sizes: list[str], category: str = "") -> bool:
    """Wszystkie dostepne rozmiary dzieciece -> produkt dzieciecy."""
    raw = [str(s).strip() for s in sizes or [] if str(s).strip()]
    if not raw:
        return False
    for s in raw:
        tok = clean_size_token(s)
        if _KIDS_SIZE_RE.search(s) or _KIDS_SIZE_RE.search(tok):
            continue
        if category == "footwear" and _KIDS_EU_SHOE_RE.match(tok.replace(",", ".")):
            continue
        return False
    return True


# --- watchlista --------------------------------------------------------------
def _compile_kw(kw: str):
    kw = kw.strip()
    if kw.lower().startswith("re:"):
        rx = re.compile(kw[3:].strip())
        return lambda t: bool(rx.search(t))
    parts = [norm(p).strip() for p in kw.split("+") if norm(p).strip()]
    return lambda t: all(f" {p} " in t for p in parts)


def compile_watchlist(models: list[dict]) -> list[dict]:
    out = []
    for m in models:
        out.append({"category": m.get("category", "apparel"), "brand": m["brand"],
                    "model": m["model"], "label": f"{m['brand']} {m['model']}",
                    "matchers": [_compile_kw(k) for k in m.get("keywords", [])]})
    return out


def match_watchlist(title: str, brand: str, watchlist: list[dict], category: str = "") -> tuple[str, str]:
    """(etykieta modelu, kategoria modelu) albo ('', '').
    Model z butow nie pasuje do tytulu z odzieza ("Air Force 1 T-shirt"),
    model z odziezy nie pasuje do butow."""
    if not brand:
        return "", ""
    fam = brand_family(brand)
    text = norm(title)
    apparel_words = None
    for w in watchlist:
        if brand_family(w["brand"]) != fam:
            continue
        if not any(m(text) for m in w["matchers"]):
            continue
        if w["category"] == "footwear":
            if apparel_words is None:
                apparel_words = is_apparel_text(title)
            if apparel_words:
                continue
        elif category == "footwear":
            continue
        return w["label"], w["category"]
    return "", ""


def domain_of(url: str) -> str:
    """'https://www.sklep.pl/x' -> 'sklep.pl' (do liczenia roznych sklepow)."""
    host = urlparse(url or "").netloc.lower().split(":")[0]
    for p in ("www.", "en.", "eu.", "shop.", "m."):
        if host.startswith(p):
            host = host[len(p):]
    return host


# --- plynnosc rozmiarow i ryzyko zwrotu --------------------------------------
_CORE_APPAREL_SIZES = {"S", "M", "L", "XL", "S/M", "M/L", "L/XL"}
_EXTREME_APPAREL_SIZES = {"XXS", "2XS", "XXXS", "3XL", "XXXL", "4XL", "5XL"}
_US_UK_SHOE_RE = re.compile(r"^(?:(?:UK|US)\s*)?(\d{1,2}(?:[.,]5)?)$", re.I)
_EU_SHOE_RE = re.compile(r"^(?:EU\s*)?(3[4-9]|4\d|50)(?:[.,]5|\s*[12]/3)?$", re.I)
_LETTER_RE = re.compile(r"^(3?X{0,3}[SML]|2XS|2XL|3XL|4XL|XXS/XS|XS/S|S/M|M/L|L/XL|XL/XXL|OS|ONE SIZE)$", re.I)


_MULTI_EU_RE = re.compile(r"\bEU\s*(3[4-9]|4\d|50)(?:[.,](5|0)|\s*([12]/3))?\b", re.I)


def clean_size_token(raw: str) -> str:
    """'38 2/3 / Icy Pink / Black' -> '38 2/3', 'US4.0,EU36.0,UK3.5' -> 'EU 36', 'Black / L' -> 'L'."""
    s = str(raw or "").strip()
    if not s:
        return ""
    m_multi = _MULTI_EU_RE.search(s)
    if m_multi and ("," in s or "US" in s.upper() or "UK" in s.upper()):
        base = m_multi.group(1)
        half = ".5" if m_multi.group(2) == "5" else (f" {m_multi.group(3)}" if m_multi.group(3) else "")
        return f"EU {base}{half}"
    if " / " in s:
        parts = [p.strip() for p in s.split(" / ") if p.strip()]
        for p in parts:
            p_dot = p.replace(",", ".")
            p_up = p.upper().replace(" ", "")
            if (_EU_SHOE_RE.match(p_dot)
                    or _US_UK_SHOE_RE.match(p_dot)
                    or _LETTER_RE.match(p_up)
                    or re.match(r"^W?\d{2}(?:/L?\d{2})?$", p_up)):
                return p
        s = parts[0] if parts else s
    return s


_WOMENS_HINT_RE = re.compile(
    r"(?:^|[\s\-_/])(?:women|womens|wmns|damski[eh]?|damska|damen|w)(?:[\s\-_/]|$)",
    re.I,
)


def _is_womens_footwear(text: str) -> bool:
    return bool(text and _WOMENS_HINT_RE.search(text))


def _shoe_eu_estimate(token: str, women: bool = False) -> float | None:
    t = token.strip().upper().replace(",", ".")
    m_eu = _EU_SHOE_RE.match(t)
    if m_eu:
        base = float(m_eu.group(1))
        if ".5" in t or "1/3" in t or "2/3" in t:
            base += 0.5
        return base
    m_uk = _US_UK_SHOE_RE.match(t)
    if m_uk:
        val = float(m_uk.group(1))
        if 3.0 <= val <= 14.0:
            # Jawne UK jest o ~1.5 rozmiaru wieksze niz US. Gola liczba bez prefiksu
            # (np. Black Box Store Shopify: "4.5", "6") to najczesciej US, wiec
            # traktujemy ja konserwatywnie jako US (dla damskich US -> +31.0).
            if t.startswith("UK"):
                offset = 32.5 if women else 33.5
            else:
                offset = 31.0 if women else 32.5
            return round(val + offset, 1)
    return None


def size_liquidity(sizes: list[str], category: str = "apparel", title: str = "") -> str:
    """Ocena plynnosci rozmiarowki do szybkiej odsprzedazy na Vinted:
    - 'unknown': sklep nie podal rozmiarow
    - 'extreme': same skrajne/trudne rozmiary (<37.5, >46, XXS, 3XL+)
    - 'single': tylko 1 dostepny rozmiar (ryzyko zamrozenia kapitalu / szybkiego wykupienia)
    - 'good': min. 2 dostepne rozmiary, w tym chodliwe (EU 38-45.5 albo S-XL)."""
    cleaned = [clean_size_token(s) for s in (sizes or []) if clean_size_token(s)]
    # Usun duplikaty zachowujac kolejnosc
    uniq = list(dict.fromkeys(cleaned))
    if not uniq:
        return "unknown"
    core = 0
    recognized = 0
    if category == "footwear":
        # Ochrona przed lista ilosci sztuk ze sklepu (np. SportSpar 10..29) traktowana jak rozmiary US/UK.
        bare_ints = [int(t) for t in uniq if t.isdigit()]
        if len(bare_ints) >= 5 and any(15 <= v <= 33 for v in bare_ints):
            uniq = [t for t in uniq if not (t.isdigit() and int(t) < 34)]
            if not uniq:
                return "unknown"
        women = _is_womens_footwear(title)
        for tok in uniq:
            eu = _shoe_eu_estimate(tok, women=women)
            if eu is None:
                continue
            recognized += 1
            if 38.0 <= eu <= 45.5:
                core += 1
    else:
        for tok in uniq:
            up = tok.upper().replace(" ", "")
            if _LETTER_RE.match(up):
                recognized += 1
                if up in _CORE_APPAREL_SIZES:
                    core += 1
            else:
                # Rozmiary spodni W30-W36
                mw = re.match(r"^W?(\d{2})(?:/L?\d{2})?$", up)
                if mw:
                    recognized += 1
                    if 29 <= int(mw.group(1)) <= 36:
                        core += 1
    if recognized > 0 and core == 0:
        return "extreme"
    if len(uniq) == 1:
        return "single"
    if core >= 2 or (recognized == 0 and len(uniq) >= 2):
        return "good"
    return "single" if core == 1 else "extreme"


def return_risk_for_store(store_name: str, url: str = "", currency: str = "") -> str:
    """Ryzyko kosztownego zwrotu, jesli towar nie sprzeda sie w 14-30 dni.
    Jawny kraj zagraniczny w domenie lub nazwie (np. picksport.de/pl w PLN albo
    wloski butik z cenami PLN) ma pierwszenstwo przed waluta PLN."""
    dom = domain_of(url)
    name_u = (store_name or "").upper()
    cur = (currency or "").upper()
    if dom.endswith((".de", ".cz", ".sk")) or "(DE/" in name_u or "(CZ/" in name_u or "(SK/" in name_u:
        return "srednie (DE/CZ)"
    if re.search(r"\((?:IT|FR|ES|NL|BE|DK|SE|FI|PT|AT)/", name_u) or dom.endswith(
        (".it", ".fr", ".es", ".nl", ".be", ".dk", ".se", ".fi", ".pt", ".at")
    ):
        return "wysokie (UE)"
    if cur == "PLN" or dom.endswith(".pl") or "(PL)" in name_u:
        return "niskie (PL)"
    return "wysokie (UE)"

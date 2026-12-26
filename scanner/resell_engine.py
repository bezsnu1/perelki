"""Resell Profit & Liquidity Engine — serce oceny okazji pod realną odsprzedaż.

Cztery filary oceny każdej oferty (Nike, Jordan, adidas i pozostałe marki):
1. Kalkulacja realnego Net Profit (PLN), ROI % i marży po potrąceniu kosztów:
   prowizji platformy (Vinted / Allegro Lokalnie / Allegro / StockX / OLX),
   bufora negocjacji, pakowania/wysyłki, kosztu przewalutowania FX oraz bufora
   ryzyka zwrotu (PL vs DE/CZ vs UE vs ogłoszenie prywatne bez prawa zwrotu).
2. Size Curve Scoring (płynność rozmiaru): normalizacja EU/UK/US/ułamków adidas
   i podział na rozmiary HOT (męskie buty EU 42–45, damskie EU 37.5–40; odzież
   męska M–XL, damska S–L), MID oraz BRICK (skrajne rozmiary wiszące miesiącami).
3. Anti-Trap Filter: wykrywanie pułapek resellu — rozmiarówek GS/TD/PS/Youth/Jr
   (w tym znanych prefiksów SKU GS/PS/TD), ryzyka fake'ów / podejrzanie niskich
   cen na ogłoszeniach prywatnych, stanu produktu (DS vs brak pudełka/B-grade/używane)
   oraz błędnych dopasowań Google Lens (mylone sylwetki np. Court Vision vs AF1,
   Jordan 1 Mid vs High Retro OG, inna kolorystyka tego samego modelu).
4. Composite Resell Score (0–100) + czytelna etykieta decyzyjna dla każdej oferty:
   "Kup za X → Szac. resell Y → Zysk netto +Z zł (ROI R%) | Rozmiar HOT/MID/BRICK | Pewność".
"""
from __future__ import annotations

import re
from typing import Any

from . import match7, valuation7, value7
from .core import matching as M

HERO_BRANDS = frozenset({"Nike", "Jordan", "adidas"})

# Autoryzowane / znane sieci i outlety (głęboka przecena != podróbka).
TRUSTED_RETAIL_DOMAINS = frozenset({
    "nike.com", "adidas.pl", "adidas.de", "reebok.eu", "puma.com", "newbalance.pl", "converse.pl",
    "sklep.sizeer.com", "sizeer.com", "50style.pl", "jdsports.pl", "footlocker.pl", "footlocker.eu", "footlocker.de", "snipes.pl",
    "zalando.pl", "zalando-lounge.pl", "modivo.pl", "eobuwie.com.pl", "eobuwie.pl", "answear.com", "boozt.com",
    "booztlet.com", "aboutyou.pl", "prm.com", "warsawsneakerstore.com", "ws2.pl", "worldbox.pl", "distance.pl", "footshop.pl",
    "sportano.pl", "sportspar.de", "sportrabat.pl", "picksport.de", "outlet46.de", "mandm.com",
    "otrium.pl", "limango.pl", "eastend.pl", "pepegi.eu", "ubierzsie.com", "selectshop.pl",
    "bludshop.com", "californiaskateshop.pl", "11teamsports.pl", "top4running.pl", "weplayhandball.pl",
    "weplayvolleyball.pl", "r-gol.com", "basketzone.pl", "adrenaline.pl", "desportivo.pl",
    "streetstyle24.pl", "sklepmartes.pl", "intersport.pl", "butyjana.pl", "butysportowe.pl",
    "runcolors.pl", "xwearfactory.pl", "asphaltgold.com", "overkillshop.com", "slamjam.com",
    "afew-store.com", "sneakersnstuff.com", "nakedcph.com", "rezetstore.com", "baskets-store.com",
    "bstn.com", "endclothing.com", "sivasdescalzo.com", "solebox.com", "asos.com",
    "footpatrol.com", "size.co.uk", "courir.com", "43einhalb.com", "kith.com", "halfprice.eu",
    "skstore.eu", "ataf.pl", "chmielna20.pl", "footshop.eu", "footshop.pl",
    "queens.global", "sneakerbaas.com", "shinzo.paris",
    "bergzeit.pl", "8a.pl", "skalnik.pl", "decathlon.pl", "sportisimo.pl", "supersklep.pl",
    "patta.nl", "footdistrict.com", "oneblockdown.it", "caliroots.com",
})


def _is_trusted_retail_domain(domain: str) -> bool:
    d = str(domain or "").strip().lower().removeprefix("www.")
    if not d:
        return False
    return any(d == td or d.endswith("." + td) for td in TRUSTED_RETAIL_DOMAINS)

# Profile kosztowe platform odsprzedaży w Polsce / UE.
PLATFORMS: dict[str, dict[str, Any]] = {
    "vinted": {
        "label": "Vinted PL",
        "commission_pct": 0.0,
        "commission_cap": None,
        "processing_pct": 0.0,
        "fixed_fee_pln": 0.0,
        "outbound_shipping_pln": 0.0,   # kupujący płaci wysyłkę na Vinted
        "negotiation_pct": 0.06,        # realistyczny bufor na negocjacje/obniżkę ceny
        "requires_ds_box": False,
    },
    "allegro_lokalnie": {
        "label": "Allegro Lokalnie",
        "commission_pct": 0.079,        # 7,9% do 50 zł dla ogłoszeń z Kup Teraz
        "commission_cap": 50.0,
        "processing_pct": 0.0,
        "fixed_fee_pln": 3.0,           # dopłata Smart / pakiet
        "outbound_shipping_pln": 0.0,
        "negotiation_pct": 0.03,
        "requires_ds_box": False,
    },
    "allegro": {
        "label": "Allegro",
        "commission_pct": 0.105,        # ~10,5% kategoria Moda/Obuwie
        "commission_cap": None,
        "processing_pct": 0.0,
        "fixed_fee_pln": 4.99,          # średnia dopłata sprzedającego Allegro Smart
        "outbound_shipping_pln": 0.0,
        "negotiation_pct": 0.02,
        "requires_ds_box": False,
    },
    "stockx": {
        "label": "StockX",
        "commission_pct": 0.095,        # 9,5% prowizja sprzedającego (Level 1–2)
        "commission_cap": None,
        "processing_pct": 0.03,         # 3% payment processing
        "fixed_fee_pln": 0.0,
        "outbound_shipping_pln": 35.0,  # wysyłka UPS EU + opłata wypłaty
        "negotiation_pct": 0.0,         # sprzedaż po cenie Bid/Ask
        "requires_ds_box": True,        # wymaga wyłącznie DS z oryginalnym pudełkiem
    },
    "goat": {
        "label": "GOAT",
        "commission_pct": 0.095,        # 9,5% prowizja sprzedającego
        "commission_cap": None,
        "processing_pct": 0.029,        # 2,9% wypłata cash-out
        "fixed_fee_pln": 22.0,          # opłata stała (~5 USD)
        "outbound_shipping_pln": 40.0,  # wysyłka kurierska EU
        "negotiation_pct": 0.0,
        "requires_ds_box": True,
    },
    "klekt": {
        "label": "Klekt",
        "commission_pct": 0.14,         # ok. 14% marża/prowizja platformy EU
        "commission_cap": None,
        "processing_pct": 0.0,
        "fixed_fee_pln": 0.0,
        "outbound_shipping_pln": 25.0,  # wysyłka DPD/UPS w UE
        "negotiation_pct": 0.0,
        "requires_ds_box": True,
    },
    "olx": {
        "label": "OLX",
        "commission_pct": 0.0,
        "commission_cap": None,
        "processing_pct": 0.0,
        "fixed_fee_pln": 0.0,
        "outbound_shipping_pln": 0.0,
        "negotiation_pct": 0.08,        # mocniejsze negocjacje na OLX
        "requires_ds_box": False,
    },
}

# Tabele dokładnej konwersji rozmiarów UK/US -> EU (Nike/Jordan/adidas standard).
_UK_MEN_TO_EU = {
    5.5: 39.0, 6.0: 40.0, 6.5: 40.5, 7.0: 41.0, 7.5: 42.0, 8.0: 42.5,
    8.5: 43.0, 9.0: 44.0, 9.5: 44.5, 10.0: 45.0, 10.5: 45.5, 11.0: 46.0,
    11.5: 47.0, 12.0: 47.5, 12.5: 48.0, 13.0: 48.5, 14.0: 49.5, 15.0: 50.5,
}
_UK_WOMEN_TO_EU = {
    2.5: 35.5, 3.0: 36.0, 3.5: 36.5, 4.0: 37.5, 4.5: 38.0, 5.0: 38.5,
    5.5: 39.0, 6.0: 40.0, 6.5: 40.5, 7.0: 41.0, 7.5: 42.0, 8.0: 42.5,
    8.5: 43.0, 9.0: 44.0,
}
_US_MEN_TO_EU = {
    6.0: 38.5, 6.5: 39.0, 7.0: 40.0, 7.5: 40.5, 8.0: 41.0, 8.5: 42.0,
    9.0: 42.5, 9.5: 43.0, 10.0: 44.0, 10.5: 44.5, 11.0: 45.0, 11.5: 45.5,
    12.0: 46.0, 12.5: 47.0, 13.0: 47.5, 14.0: 48.5, 15.0: 49.5,
}
_US_WOMEN_TO_EU = {
    5.0: 35.5, 5.5: 36.0, 6.0: 36.5, 6.5: 37.5, 7.0: 38.0, 7.5: 38.5,
    8.0: 39.0, 8.5: 40.0, 9.0: 40.5, 9.5: 41.0, 10.0: 42.0, 10.5: 42.5,
    11.0: 43.0, 12.0: 44.5,
}

# Rozmiary odzieży per płeć.
_MEN_HOT_APPAREL = frozenset({"M", "L", "XL", "M/L", "L/XL", "48", "50", "52", "30", "31", "32", "33", "34", "W30", "W31", "W32", "W33", "W34"})
_MEN_MID_APPAREL = frozenset({"S", "S/M", "XXL", "2XL", "46", "54", "29", "36", "W29", "W36"})
_MEN_BRICK_APPAREL = frozenset({"XXS", "2XS", "XXXS", "XS", "XS/S", "3XL", "XXXL", "4XL", "5XL", "XLT", "XXLT", "2XLT", "44", "56", "58", "26", "27", "28", "W26", "W27", "W28", "38", "40", "W38", "W40"})

_WOMEN_HOT_APPAREL = frozenset({"S", "M", "L", "S/M", "M/L", "36", "38", "40", "26", "27", "28", "29", "30", "W26", "W27", "W28", "W29", "W30"})
_WOMEN_MID_APPAREL = frozenset({"XS", "XS/S", "XL", "L/XL", "34", "42", "25", "31", "32", "W25", "W31", "W32"})
_WOMEN_BRICK_APPAREL = frozenset({"XXS", "2XS", "XXXS", "XXL", "2XL", "3XL", "XXXL", "4XL", "5XL", "32", "44", "46", "24", "W24", "34", "36", "W34", "W36"})

# Najczęstsze prefiksy stylów Nike/Jordan GS/PS/TD mylone z dorosłymi modelami!
KNOWN_GS_STYLE_PREFIXES: dict[str, str] = {
    "CW1590": "Nike Dunk Low (GS)",
    "FB9109": "Nike Dunk Low (GS)",
    "DH9765": "Nike Dunk Low (GS)",
    "DB2179": "Nike Dunk Low (GS)",
    "CW1588": "Nike Dunk Low (PS)",
    "CW1589": "Nike Dunk Low (TD)",
    "554725": "Air Jordan 1 Mid (GS)",
    "DQ8423": "Air Jordan 1 Mid (GS)",
    "DQ8424": "Air Jordan 1 Mid (PS)",
    "DQ8425": "Air Jordan 1 Mid (TD)",
    "553560": "Air Jordan 1 Low (GS)",
    "575441": "Air Jordan 1 Retro High OG (GS)",
    "FD1437": "Air Jordan 1 Retro High OG (GS)",
    "FD1412": "Air Jordan 1 Retro High OG (PS)",
    "FD1413": "Air Jordan 1 Retro High OG (TD)",
    "408452": "Air Jordan 4 Retro (GS)",
    "FQ8213": "Air Jordan 4 Retro (GS)",
    "DH2920": "Nike Air Force 1 LE (GS)",
    "FV5951": "Nike Air Force 1 (GS)",
    "CT3839": "Nike Air Force 1 (GS)",
}

# Wyrażenia Anti-Trap: GS/młodzieżowe.
_GS_TEXT_RE = re.compile(
    r"\b(?:gs|ps|td|bg|bp|bt|gg|youth|yth|jr|jnr|junior\w*|kids?|grade\s*school|pre\s*school|"
    r"big\s*kids?|little\s*kids?|older\s*kids?|younger\s*kids?|toddler\w*|infant\w*|crib|"
    r"dzieci\w*|dziecko|mlodziez\w*|chlopie\w*|dziewcz\w*|kinder\w*|jugend\w*|enfant\w*)\b",
    re.I,
)
_GS_PARENTHESIS_RE = re.compile(r"[\(\[\s/](?:GS|PS|TD|BG|BP|BT|YTH|JR)[\)\]\s/]|(?:^|\s)(?:GS|PS|TD|BG|JR)$", re.I)
_KIDS_SIZE_TOKEN_RE = re.compile(
    r"^(?:US\s*)?\d{1,2}(?:[.,]5)?\s*[YCK]$"
    r"|^(?:8[06]|9[28]|1[0-5]\d|16[0-4])(?:\s*[-/]\s*(?:9[28]|1[0-6]\d))?(?:\s*CM)?$"
    r"|^[2-6]T$"
    r"|^(?:3|6|9|12|18|24)\s*M$"
    r"|^\d{1,2}\s*[-/]\s*\d{1,2}\s*(?:Y|YRS|YEARS|LAT|LATA|JAHRE)$",
    re.I,
)

# Wyrażenia Anti-Trap: podróbki / scam.
_FAKE_KEYWORD_RE = re.compile(
    r"\b(?:replik\w*|podrob\w*|fejk\w*|fake|1\s*:\s*1|ua\s*batch|ljr\s*batch|pk\s*batch|gx\s*batch|"
    r"y3\s*batch|og\s*batch|pandabuy|hagobuy|cnfans|dhgate|top\s*quality\s*rep|high\s*quality\s*rep|"
    r"nie\s+wiem\s+czy\s+oryginal|nie\s+gwarantuje\s+oryginalnosci|bez\s+gwarancji\s+oryginalnosci|"
    r"kupione\s+w\s+turcji|prezent\s+nietrafiony\s+bez\s+paragonu)\b",
    re.I,
)
_HIGH_FAKE_RISK_MODEL_RE = re.compile(
    r"\b(?:jordan\s*[134561]|air\s*jordan|dunk|air\s*force\s*1|af\s*1|tech\s*fleece|samba|gazelle|"
    r"campus\s*00s|spezial|yeezy|nuptse|travis\s*scott|off\s*white|air\s*max\s*(?:95|97|plus|tn))\b",
    re.I,
)

# Wyrażenia Anti-Trap: stan produktu (używane / defekty / B-grade / brak pudełka / brak metki).
_USED_RE = re.compile(
    r"\b(?:uzywan\w*|used|pre\s*owned|preowned|second\s*hand|secondhand|noszon\w*|worn|vnds|"
    r"raz\s+zalozon\w*|zalozon\w*\s+(?:raz|kilka|2|dwa|pare)|jak\s+now\w*|stan\s+bdb|stan\s+bardzo\s+dobr\w*|"
    r"stan\s+idealn\w*|stan\s+dobr\w*|przymierzan\w*|spran\w*|prane|vintage|[6789](?:[.,]5)?\s*/\s*10)\b",
    re.I,
)
_B_GRADE_RE = re.compile(
    r"\b(?:b\s*grade|b\s*ware|ii\s*gatun\w*|2\.?\s*gatun\w*|drugiego\s+gatunku|factory\s*second|"
    r"defekt\w*|z\s+wad[aey]\w*|wada\s+fabryczn\w*|skaz[ay]|powystawow\w*|ex\s*display|display\s*pair|"
    r"zwrot\s+konsumencki|uszkodzon\w*|damaged|przebarwien\w*|zabrudzen\w*|plam[ay]|dziur[ay]|rysa|zaciagniec\w*)\b",
    re.I,
)
_NO_BOX_RE = re.compile(
    r"\b(?:bez\s+pudelk\w*|brak\s+pudelk\w*|no\s*box|without\s*(?:original\s*)?box|missing\s*box|"
    r"pudelko\s+zastepcze|replacement\s*box|bez\s+wieczka|no\s*lid|missing\s*lid|uszkodzone\s+pudelko|damaged\s*box)\b",
    re.I,
)
_NO_TAG_RE = re.compile(
    r"\b(?:bez\s+metk\w*|nowe\s+bez\s+metk\w*|without\s*tags?|no\s*tags?|nwot)\b",
    re.I,
)
_DS_EXPLICIT_RE = re.compile(
    r"\b(?:deadstock|\bds\b|now[aeiy]\s+z\s+metk\w*|z\s+metkami|nwt|fabrycznie\s+now\w*|oryginalne\s+pudelko)\b",
    re.I,
)

# Wyrażenia Anti-Trap: niszowy sport / akcesoria / stroje klubowe mylące popyt.
_NICHE_ACCESSORY_RE = re.compile(
    r"\b(?:sac\s+a\s+dos|plecak|backpack|rucksack|sedziow\w*|referee|schiedsrichter\w*|"
    r"bramkar\w*|goalkeeper|torwart\w*|rugby|kolarsk\w*|cycling|zapasnicz\w*|wrestling)\b",
    re.I,
)

# Macierz mylonych sylwetek Google Lens: (nazwa_pułapki, wzorzec_oferty, wzorzec_błędnego_dopasowania_Lens, severity, opis).
_LENS_CONFUSION_RULES: tuple[tuple[str, re.Pattern, re.Pattern, str, str], ...] = (
    (
        "LENS_LOOKALIKE_MODEL",
        re.compile(r"\b(?:court\s*vision|ebernon|court\s*borough|full\s*force|gamma\s*force|court\s*royale)\b", re.I),
        re.compile(r"\b(?:air\s*force\s*1|af\s*1|dunk\s*(?:low|high))\b", re.I),
        "critical",
        "Google Lens dopasował budżetowy model (Court Vision/podobny) jako Air Force 1 / Dunk",
    ),
    (
        "LENS_CUT_MISMATCH",
        re.compile(r"\bjordan\s*1\b.*\bmid\b|\bmid\b.*\bjordan\s*1\b|\baj\s*1\s*mid\b", re.I),
        re.compile(r"\b(?:high\s*og|retro\s*high|jordan\s*1\s*high|aj\s*1\s*high)\b", re.I),
        "critical",
        "Google Lens dopasował Jordan 1 Mid jako droższy Jordan 1 Retro High OG",
    ),
    (
        "LENS_CUT_MISMATCH",
        re.compile(r"\bjordan\s*1\b.*\blow\b(?!.*\bog\b)|\baj\s*1\s*low\b(?!.*\bog\b)", re.I),
        re.compile(r"\b(?:low\s*og|retro\s*high|high\s*og|travis\s*scott)\b", re.I),
        "high",
        "Google Lens dopasował zwykły Jordan 1 Low jako limitowany Low OG / High / kolaborację",
    ),
    (
        "LENS_SUBMODEL_MISMATCH",
        re.compile(r"\bdunk\s*low\b(?!.*\bsb\b)", re.I),
        re.compile(r"\b(?:sb\s*dunk|dunk\s*low\s*sb|travis\s*scott|off\s*white|union\s*la|dunk\s*high)\b", re.I),
        "high",
        "Google Lens dopasował zwykły Nike Dunk Low jako droższy SB Dunk / kolaborację / High",
    ),
    (
        "LENS_LOOKALIKE_MODEL",
        re.compile(r"\b(?:revolution\s*[567]|downshifter|nike\s*quest|winflo|run\s*defy|flex\s*experience|interact\s*run)\b", re.I),
        re.compile(r"\b(?:pegasus|vomero|vaporfly|alphafly|invincible|air\s*max)\b", re.I),
        "critical",
        "Google Lens dopasował budżetowe buty biegowe Nike jako Pegasus / Vomero / Air Max",
    ),
    (
        "LENS_LOOKALIKE_MODEL",
        re.compile(r"\bair\s*max\s*(?:sc|excee|systm|solo|axis|intrlk|alpha|impact|bolt)\b", re.I),
        re.compile(r"\bair\s*max\s*(?:90|95|97|1|plus|tn|dn)\b", re.I),
        "critical",
        "Google Lens dopasował budżetowy Air Max (SC/Excee/Systm) jako klasyczny Air Max 90/95/97/1/TN",
    ),
    (
        "LENS_LOOKALIKE_MODEL",
        re.compile(r"\b(?:grand\s*court|vl\s*court|advantage|breaknet|hoops\s*[234]?|daily\s*[34]|barreda|run\s*70s|runfalcon|duramo|galaxy\s*[567]|strutter|tensaur)\b", re.I),
        re.compile(r"\b(?:samba|gazelle|handball\s*spezial|spezial|campus\s*00s|campus|stan\s*smith|sl\s*72|superstar|ultraboost)\b", re.I),
        "critical",
        "Google Lens dopasował budżetowy model adidas (Grand Court/VL Court/Hoops) jako Samba/Gazelle/Spezial/Campus",
    ),
    (
        "LENS_LINE_MISMATCH",
        re.compile(r"\b(?:club\s*fleece|park\s*20|academy\s*2[135]|team\s*club|essentials|entrada|squadra|core\s*18)\b", re.I),
        re.compile(r"\b(?:tech\s*fleece|solo\s*swoosh|acg|z\s*n\s*e|zne|firebird|beckenbauer|terrex)\b", re.I),
        "high",
        "Google Lens dopasował podstawową linię odzieży jako droższą serię premium (Tech Fleece/ACG/Firebird/Z.N.E.)",
    ),
)

# Grupy kolorystyczne (do wykrywania rozjazdu kolorystyki między ofertą a dopasowaniem Lens).
_COLOR_GROUPS: dict[str, tuple[str, ...]] = {
    "black": ("black", "schwarz", "czarn", "noir", "nero", "triple black", "onyx", "anthracite"),
    "white": ("white", "weiss", "bial", "blanc", "bianco", "triple white", "sail", "ivory", "cream", "ecru"),
    "grey": ("grey", "gray", "grau", "szar", "wolf grey", "smoke grey", "cool grey", "silver", "srebrn"),
    "blue": ("blue", "blau", "niebies", "granat", "navy", "royal", "cobalt", "unc", "university blue", "sky"),
    "red": ("red", "rot", "czerwon", "crimson", "bred", "chicago", "burgundy", "bordow", "maroon"),
    "green": ("green", "grun", "zielon", "olive", "oliwkow", "pine", "mint", "mieto", "sage", "khaki"),
    "pink": ("pink", "rozow", "rosa", "fuchsia", "magenta", "coral", "salmon", "rose"),
    "yellow": ("yellow", "zolt", "gelb", "volt", "neon", "lime", "limonk", "gold", "zlot"),
    "orange": ("orange", "pomarancz", "tangerine", "peach"),
    "purple": ("purple", "fiolet", "violet", "lilac", "lavender"),
    "brown": ("brown", "brazow", "mocha", "tan", "beige", "bezow", "sand", "wheat", "gum"),
}
_NEUTRAL_COLOR_GROUPS = frozenset({"black", "white", "grey", "brown"})
_LOUD_COLOR_GROUPS = frozenset({"pink", "yellow", "orange", "purple"})


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val) if val not in (None, "") else default
    except (TypeError, ValueError):
        return default


def extract_color_groups(text: str) -> set[str]:
    """Wyciąga ujednolicone rodziny kolorów z tytułu produktu / sklepu."""
    normed = M.norm(text)
    if not normed.strip():
        return set()
    words = normed.split()
    hits: set[str] = set()
    for group, stems in _COLOR_GROUPS.items():
        for stem in stems:
            if " " in stem:
                if f" {stem} " in normed:
                    hits.add(group)
                    break
            else:
                if any(w == stem or (len(stem) >= 4 and w.startswith(stem)) for w in words):
                    hits.add(group)
                    break
    return hits


def detect_return_risk_tier(domain: str = "", url: str = "", currency: str = "PLN", source_type: str = "store") -> tuple[str, str]:
    """Zwraca (kod_ryzyka, etykieta_PL): low_pl | med_de_cz | high_eu | local."""
    if source_type == "local":
        return "local", "wysokie (ogłoszenie prywatne, brak zwrotu 14 dni)"
    dom = M.domain_of(url or (f"https://{domain}/" if domain else ""))
    cur = (currency or "PLN").upper()
    if dom.endswith((".de", ".cz", ".sk", ".at")):
        return "med_de_cz", "średnie (DE/CZ/AT)"
    if dom.endswith((".fr", ".it", ".es", ".nl", ".be", ".dk", ".se", ".fi", ".pt", ".uk", ".co.uk", ".ie")):
        return "high_eu", "wysokie (UE/UK)"
    if dom.endswith(".pl") or dom in valuation7.POLISH_COM or (cur == "PLN" and _is_trusted_retail_domain(dom)):
        return "low_pl", "niskie (PL)"
    if cur != "PLN":
        return "high_eu", "wysokie (UE/zagranica)"
    return "med_de_cz", "średnie (sprawdź zwrot)"


def _return_risk_cost(buy_price_pln: float, tier: str) -> float:
    if buy_price_pln <= 0:
        return 0.0
    if tier == "local":
        return round(min(40.0, max(5.0, buy_price_pln * 0.10)), 2)
    if tier == "high_eu":
        return round(min(35.0, max(6.0, buy_price_pln * 0.075)), 2)
    if tier == "med_de_cz":
        return round(min(25.0, max(4.0, buy_price_pln * 0.05)), 2)
    return round(min(15.0, max(2.0, buy_price_pln * 0.025)), 2)


def condition_multiplier(condition_grade: str, is_shoe: bool = False) -> float:
    """Mnożnik realnej ceny odsprzedaży względem ceny DS (nowe z metką i pudełkiem)."""
    return {
        "DS": 1.00,
        "NEW_NO_TAG": 0.90,
        "NO_BOX": 0.85 if is_shoe else 0.95,
        "B_GRADE": 0.68,
        "USED": 0.62,
    }.get(condition_grade, 1.00)


def calculate_profit(
    buy_price_pln: float,
    est_resale_pln: float,
    *,
    inbound_shipping_pln: float = 0.0,
    platform: str = "vinted",
    is_shoe: bool = False,
    currency: str = "PLN",
    domain: str = "",
    url: str = "",
    source_type: str = "store",
    condition_grade: str = "DS",
    shipping_unknown: bool = False,
) -> dict[str, Any]:
    """Kalkuluje realny Net Profit (PLN), ROI %, marżę i pełne rozbicie kosztów dla danej platformy."""
    plat_key = platform if platform in PLATFORMS else "vinted"
    p = PLATFORMS[plat_key]

    buy_price = max(0.0, float(buy_price_pln or 0.0))
    gross_resale = max(0.0, float(est_resale_pln or 0.0))
    inbound_ship = max(0.0, float(inbound_shipping_pln or 0.0))
    if shipping_unknown and inbound_ship == 0.0:
        inbound_ship = 14.0
    elif source_type == "rss" and inbound_ship == 0.0:
        inbound_ship = 15.0

    dom = M.domain_of(url or (f"https://{domain}/" if domain else ""))
    cur = (currency or "PLN").upper()
    is_fx = cur != "PLN" or (bool(dom) and not dom.endswith(".pl") and dom not in valuation7.POLISH_COM and dom not in ("otrium.pl", "mandm.com", "limango.pl"))
    fx_spread_pln = round(buy_price * 0.015, 2) if (is_fx and cur != "PLN") else 0.0

    ret_tier, ret_label = detect_return_risk_tier(domain=domain, url=url, currency=cur, source_type=source_type)
    return_risk_pln = _return_risk_cost(buy_price, ret_tier)

    cond_mult = condition_multiplier(condition_grade, is_shoe=is_shoe)
    effective_resale = round(gross_resale * cond_mult, 2)

    commission_raw = effective_resale * p["commission_pct"]
    if p["commission_cap"] is not None:
        commission_raw = min(commission_raw, p["commission_cap"])
    processing_pln = round(effective_resale * p["processing_pct"], 2)
    platform_fee_pln = round(commission_raw + processing_pln + p["fixed_fee_pln"], 2)
    negotiation_pln = round(effective_resale * p["negotiation_pct"], 2)
    outbound_shipping_pln = float(p["outbound_shipping_pln"])
    packaging_pln = (5.0 if plat_key in ("stockx", "goat", "klekt") else 8.0) if is_shoe else 4.5

    platform_eligible = not (p["requires_ds_box"] and condition_grade != "DS")

    total_buy_cost_pln = round(buy_price + inbound_ship + fx_spread_pln, 2)
    selling_costs_pln = round(platform_fee_pln + negotiation_pln + outbound_shipping_pln + packaging_pln + return_risk_pln, 2)
    net_profit_pln = round(effective_resale - selling_costs_pln - total_buy_cost_pln, 2) if effective_resale > 0 else round(-total_buy_cost_pln, 2)
    roi_pct = round(100.0 * net_profit_pln / total_buy_cost_pln, 1) if total_buy_cost_pln > 0 and effective_resale > 0 else 0.0
    margin_pct = round(100.0 * net_profit_pln / effective_resale, 1) if effective_resale > 0 else 0.0

    return {
        "platform": plat_key,
        "platform_label": p["label"],
        "platform_eligible": platform_eligible,
        "buy_price_pln": round(buy_price, 2),
        "inbound_shipping_pln": round(inbound_ship, 2),
        "fx_spread_pln": fx_spread_pln,
        "total_buy_cost_pln": total_buy_cost_pln,
        "gross_resale_pln": round(gross_resale, 2),
        "condition_multiplier": cond_mult,
        "effective_resale_pln": effective_resale,
        "platform_fee_pln": platform_fee_pln,
        "negotiation_buffer_pln": negotiation_pln,
        "outbound_shipping_pln": outbound_shipping_pln,
        "packaging_pln": packaging_pln,
        "return_risk_tier": ret_tier,
        "return_risk_label": ret_label,
        "return_risk_pln": return_risk_pln,
        "selling_costs_pln": selling_costs_pln,
        "net_profit_pln": net_profit_pln,
        "roi_pct": roi_pct,
        "margin_pct": margin_pct,
    }


def compare_platforms(
    buy_price_pln: float,
    est_resale_pln: float,
    *,
    inbound_shipping_pln: float = 0.0,
    is_shoe: bool = False,
    currency: str = "PLN",
    domain: str = "",
    url: str = "",
    source_type: str = "store",
    condition_grade: str = "DS",
    shipping_unknown: bool = False,
) -> dict[str, dict[str, Any]]:
    """Porównuje realny Net Profit i ROI % na wszystkich kluczowych platformach resell (PL + EU)."""
    keys = (
        ("vinted", "allegro_lokalnie", "allegro", "olx", "stockx", "goat", "klekt")
        if is_shoe
        else ("vinted", "allegro_lokalnie", "allegro", "olx")
    )
    return {
        k: calculate_profit(
            buy_price_pln,
            est_resale_pln,
            inbound_shipping_pln=inbound_shipping_pln,
            platform=k,
            is_shoe=is_shoe,
            currency=currency,
            domain=domain,
            url=url,
            source_type=source_type,
            condition_grade=condition_grade,
            shipping_unknown=shipping_unknown,
        )
        for k in keys
    }


# --- Size Curve Scoring (HOT / MID / BRICK) -----------------------------------

_FRACTION_EU_RE = re.compile(r"^(?:EU|EUR|FR)?\s*(3[4-9]|4\d|5[0-2])\s*(?:([12])/3|[.,](5|0))?$", re.I)
_PREFIX_UK_US_RE = re.compile(r"^(UK|US)\s*(\d{1,2}(?:[.,]5)?)$", re.I)
_BARE_NUM_RE = re.compile(r"^(\d{1,2}(?:[.,]5)?)$")


def _lookup_conversion(val: float, table: dict[float, float], fallback_offset: float) -> float:
    if val in table:
        return table[val]
    nearest = min(table, key=lambda k: abs(k - val))
    if abs(nearest - val) <= 0.5:
        return round(table[nearest] + (val - nearest) * 1.3, 1)
    return round(val + fallback_offset, 1)


def normalize_shoe_size_eu(token: str, gender: str = "u", domain: str = "") -> tuple[float | None, bool]:
    """Konwertuje token rozmiaru buta (EU, UK, US, 42 2/3, 5Y) na (rozmiar_EU, czy_dzieciecy)."""
    raw = M.clean_size_token(str(token or "")).strip()
    if not raw:
        return None, False
    up = raw.upper().replace(",", ".").strip()

    if _KIDS_SIZE_TOKEN_RE.match(up) or re.search(r"\b\d{1,2}(?:\.5)?\s*[YCK]\b", up):
        return None, True

    m_eu = _FRACTION_EU_RE.match(up)
    if m_eu:
        base = float(m_eu.group(1))
        if m_eu.group(2) == "1":
            val = round(base + 0.33, 2)
        elif m_eu.group(2) == "2":
            val = round(base + 0.67, 2)
        elif m_eu.group(3) == "5":
            val = base + 0.5
        else:
            val = base
        return val, val < 35.5

    m_pref = _PREFIX_UK_US_RE.match(up)
    women = gender == "w"
    if m_pref:
        sys_code = m_pref.group(1).upper()
        num = float(m_pref.group(2))
        if sys_code == "UK":
            eu = _lookup_conversion(num, _UK_WOMEN_TO_EU if women else _UK_MEN_TO_EU, 33.5 if women else 34.5)
        else:
            eu = _lookup_conversion(num, _US_WOMEN_TO_EU if women else _US_MEN_TO_EU, 31.0 if women else 33.0)
        return eu, eu < 35.5

    m_bare = _BARE_NUM_RE.match(up)
    if m_bare:
        num = float(m_bare.group(1))
        if 16.0 <= num < 35.5:
            return num, True
        if 35.5 <= num <= 52.0:
            return num, False
        if 2.5 <= num <= 15.0:
            # MandM i brytyjskie sklepy podają gołe rozmiary UK; pozostałe najczęściej US.
            dom = (domain or "").lower()
            if "mandm" in dom or dom.endswith(".co.uk"):
                eu = _lookup_conversion(num, _UK_WOMEN_TO_EU if women else _UK_MEN_TO_EU, 33.5 if women else 34.5)
            else:
                eu = _lookup_conversion(num, _US_WOMEN_TO_EU if women else _US_MEN_TO_EU, 31.0 if women else 33.0)
            return eu, eu < 35.5
    return None, False


def _classify_shoe_eu_tier(eu: float, gender: str) -> str:
    """Klasyfikuje pojedynczy rozmiar EU buta na HOT / MID / BRICK zależnie od płci."""
    if gender == "m":
        if 42.0 <= eu <= 45.0:
            return "HOT"
        if (40.5 <= eu < 42.0) or (45.0 < eu <= 46.0):
            return "MID"
        return "BRICK"
    if gender == "w":
        if 37.5 <= eu <= 40.0:
            return "HOT"
        if (36.0 <= eu < 37.5) or (40.0 < eu <= 42.0):
            return "MID"
        return "BRICK"
    # Unisex: obejmuje oba szczyty popytu (damski 37.5–40 oraz męski 42–45).
    if (37.5 <= eu <= 40.0) or (42.0 <= eu <= 45.0):
        return "HOT"
    if (36.5 <= eu < 37.5) or (40.0 < eu < 42.0) or (45.0 < eu <= 46.0):
        return "MID"
    return "BRICK"


def _classify_apparel_tier(token: str, gender: str) -> tuple[str | None, bool]:
    """Zwraca (HOT|MID|BRICK|None, is_kids) dla pojedynczego rozmiaru odzieży."""
    raw = M.clean_size_token(str(token or "")).strip()
    if not raw:
        return None, False
    up = raw.upper().replace(" ", "")
    if _KIDS_SIZE_TOKEN_RE.match(up) or re.search(r"\b(?:YTH|JR|CM)\b", up):
        return None, True
    # Rozmiary spodni W32/L32 -> W32
    m_wl = re.match(r"^(W?\d{2})(?:/L?\d{2})?$", up)
    base = m_wl.group(1) if m_wl else up.split("/")[0] if up not in ("S/M", "M/L", "L/XL", "XS/S") else up

    if gender == "w":
        if base in _WOMEN_HOT_APPAREL:
            return "HOT", False
        if base in _WOMEN_MID_APPAREL:
            return "MID", False
        if base in _WOMEN_BRICK_APPAREL:
            return "BRICK", False
    else:
        if base in _MEN_HOT_APPAREL:
            return "HOT", False
        if base in _MEN_MID_APPAREL:
            return "MID", False
        if base in _MEN_BRICK_APPAREL:
            return "BRICK", False
    return None, False


def score_size_curve(
    sizes: list[str] | tuple[str, ...] | None,
    *,
    is_shoe: bool = False,
    gender: str = "u",
    domain: str = "",
) -> dict[str, Any]:
    """Ocenia krzywą płynności rozmiarów: HOT (szybka rotacja) / MID / BRICK / UNKNOWN."""
    raw_sizes = [str(s).strip() for s in (sizes or []) if str(s).strip()]
    g = gender if gender in ("m", "w", "u") else "u"
    hot: list[str] = []
    mid: list[str] = []
    brick: list[str] = []
    kids: list[str] = []
    normalized: list[str] = []
    seen_norm: set[str] = set()

    if is_shoe:
        # Ochrona przed listą ilości sztuk ze sklepu (np. 10..29) udającą rozmiary.
        bare_ints = [int(t) for t in raw_sizes if t.isdigit()]
        if len(bare_ints) >= 5 and any(15 <= v <= 33 for v in bare_ints):
            raw_sizes = [t for t in raw_sizes if not (t.isdigit() and int(t) < 34)]

        for s in raw_sizes:
            eu, is_kids = normalize_shoe_size_eu(s, gender=g, domain=domain)
            if is_kids:
                kids.append(s)
                continue
            if eu is None:
                continue
            lbl = f"EU {eu:g}" if eu == round(eu, 1) else f"EU {eu:.1f}"
            if lbl in seen_norm:
                continue
            seen_norm.add(lbl)
            normalized.append(lbl)
            tier = _classify_shoe_eu_tier(eu, g)
            if tier == "HOT":
                hot.append(lbl)
            elif tier == "MID":
                mid.append(lbl)
            else:
                brick.append(lbl)
    else:
        for s in raw_sizes:
            tier, is_kids = _classify_apparel_tier(s, g)
            if is_kids:
                kids.append(s)
                continue
            if tier is None:
                continue
            clean = M.clean_size_token(s).upper().strip()
            if clean in seen_norm:
                continue
            seen_norm.add(clean)
            normalized.append(clean)
            if tier == "HOT":
                hot.append(clean)
            elif tier == "MID":
                mid.append(clean)
            else:
                brick.append(clean)

    total_adult = len(hot) + len(mid) + len(brick)
    if hot:
        size_tier = "HOT"
        # Pełniejsza rozmiarówka HOT = wyższy score (szybsza rotacja + możliwość zakupu kilku par).
        size_score = min(98, 84 + 4 * min(3, len(hot) - 1) + (2 if len(mid) >= 1 else 0))
        note = f"Rozmiary HOT ({', '.join(hot[:4])}) — najszybsza rotacja"
    elif mid:
        size_tier = "MID"
        size_score = min(74, 58 + 5 * min(3, len(mid) - 1))
        note = f"Rozmiary MID ({', '.join(mid[:4])}) — umiarkowana rotacja"
    elif brick:
        size_tier = "BRICK"
        size_score = 18
        note = f"Tylko rozmiary BRICK ({', '.join(brick[:4])}) — wysokie ryzyko mrożenia kapitału"
    else:
        size_tier = "UNKNOWN"
        size_score = 40
        note = "Brak potwierdzonych rozmiarów — sprawdź dostępność w sklepie"

    return {
        "size_tier": size_tier,
        "size_score": size_score,
        "hot_sizes": hot,
        "mid_sizes": mid,
        "brick_sizes": brick,
        "kids_sizes": kids,
        "normalized_sizes": normalized,
        "adult_size_count": total_adult,
        "size_note": note,
    }


# --- Anti-Trap Filter ---------------------------------------------------------

def detect_condition(title: str, description: str = "", source_type: str = "store") -> tuple[str, list[dict[str, str]]]:
    """Rozpoznaje stan towaru (DS | NEW_NO_TAG | NO_BOX | B_GRADE | USED) i zwraca listę ostrzeżeń."""
    text = M.norm(f"{title} {description}")
    traps: list[dict[str, str]] = []
    if _USED_RE.search(text):
        traps.append({
            "code": "USED_ITEM",
            "category": "condition",
            "severity": "critical",
            "reason": "Towar używany / przymierzany / ze śladami użytkowania (nie jest DS)",
        })
        return "USED", traps
    if _B_GRADE_RE.search(text):
        traps.append({
            "code": "B_GRADE_DEFECT",
            "category": "condition",
            "severity": "high",
            "reason": "B-grade / II gatunek / defekt / powystawowe — drastycznie niższa cena i płynność",
        })
        return "B_GRADE", traps
    if _NO_BOX_RE.search(text):
        traps.append({
            "code": "NO_BOX",
            "category": "condition",
            "severity": "medium",
            "reason": "Brak oryginalnego pudełka / pudełko bez wieczka — niższa cena resell i brak sprzedaży na StockX",
        })
        return "NO_BOX", traps
    if _NO_TAG_RE.search(text):
        traps.append({
            "code": "NEW_NO_TAG",
            "category": "condition",
            "severity": "medium",
            "reason": "Nowe bez metki — trudniejsza sprzedaż jako DS na Vinted",
        })
        return "NEW_NO_TAG", traps
    if source_type == "local" and not _DS_EXPLICIT_RE.search(text):
        traps.append({
            "code": "LOCAL_UNVERIFIED_DS",
            "category": "condition",
            "severity": "medium",
            "reason": "Ogłoszenie prywatne bez jednoznacznego potwierdzenia DS / metki i pudełka",
        })
    return "DS", traps


def check_lens_mismatch(
    offer_title: str,
    offer_brand: str,
    offer_sku: str,
    lens_rec: dict[str, Any] | None,
    *,
    proof: str = "",
    clash: str = "",
    shops: list[dict[str, Any]] | None = None,
    original_price_pln: float = 0.0,
) -> list[dict[str, str]]:
    """Wykrywa błędne dopasowania Google Lens: mylone sylwetki, cięcia (Mid vs High),
    inne kolorystyki tego samego modelu, konflikt kodów SKU oraz podejrzanie zawyżone wyceny."""
    traps: list[dict[str, str]] = []
    rec = lens_rec if isinstance(lens_rec, dict) else {}
    if not rec and not clash and not shops:
        return traps

    # 1. Konflikt innego modelu po kodzie SKU z Lens.
    lens_sku = str(rec.get("sku") or "").strip().upper()
    lens_votes = int(_safe_float(rec.get("sku_votes"), 0))
    if clash:
        traps.append({
            "code": "LENS_MODEL_CLASH",
            "category": "lens_mismatch",
            "severity": "high",
            "reason": f"Google Lens rozpoznał kod innego modelu ({clash}) niż kod oferty ({offer_sku})",
        })
    elif offer_sku and lens_sku and lens_votes >= 2:
        o_style, o_col = match7.split_code(offer_brand, offer_sku)
        l_style, l_col = match7.split_code(offer_brand, lens_sku)
        if o_style and l_style and o_style != l_style:
            traps.append({
                "code": "LENS_MODEL_CLASH",
                "category": "lens_mismatch",
                "severity": "high",
                "reason": f"Google Lens wskazuje inny styl ({lens_sku} vs {offer_sku})",
            })
        elif o_style and l_style and o_style == l_style and o_col and l_col and o_col != l_col:
            traps.append({
                "code": "LENS_COLORWAY_MISMATCH",
                "category": "lens_mismatch",
                "severity": "high",
                "reason": f"Ten sam model, ale inna kolorystyka w Google Lens ({offer_sku} vs {lens_sku}) — ryzyko błędnej wyceny",
            })

    # Jeśli wycena pochodzi z potwierdzonego dokładnego kodu SKU w sklepach PL, pomijamy pułapki wizualne Lens.
    if proof == "code":
        return traps

    # Zbieramy wszystkie nazwy/tytuły dopasowane przez Lens (osobno per wpis, żeby mieszane wyniki też wyłapać).
    matched_texts: list[str] = []
    for k in ("matched_title", "title", "query"):
        if rec.get(k):
            matched_texts.append(str(rec[k]))
    for entry in (rec.get("live_stores") or []) + (shops or []):
        if isinstance(entry, dict):
            parts = []
            if entry.get("name"):
                parts.append(str(entry["name"]))
            if entry.get("url"):
                parts.append(match7.url_text(str(entry["url"])))
            if parts:
                matched_texts.append(" ".join(parts))
    for entry in (rec.get("stores") or []) + (rec.get("matched_urls") or []):
        if isinstance(entry, dict):
            parts = []
            if entry.get("title"):
                parts.append(str(entry["title"]))
            if entry.get("name"):
                parts.append(str(entry["name"]))
            if entry.get("url"):
                parts.append(match7.url_text(str(entry["url"])))
            if parts:
                matched_texts.append(" ".join(parts))

    norm_entries = [M.norm(t) for t in matched_texts if t and M.norm(t).strip()]
    matched_blob = " | ".join(norm_entries)
    offer_norm = M.norm(offer_title)

    # 2. Macierz mylonych sylwetek i wariantów (Court Vision vs AF1, Jordan 1 Mid vs High OG itd.).
    seen_codes: set[str] = {t["code"] for t in traps}
    if norm_entries:
        for code, offer_rx, lens_rx, severity, reason in _LENS_CONFUSION_RULES:
            if offer_rx.search(offer_norm):
                polluted = any(lens_rx.search(e) and not offer_rx.search(e) for e in norm_entries)
                if polluted and code not in seen_codes:
                    traps.append({
                        "code": code,
                        "category": "lens_mismatch",
                        "severity": severity,
                        "reason": reason,
                    })
                    seen_codes.add(code)

        # Ogólna kontrola kroju buta (Mid vs High, Low vs High) dla linii Nike/Jordan.
        if "LENS_CUT_MISMATCH" not in seen_codes and re.search(r"\b(?:jordan|dunk|blazer|air\s*force|forum)\b", offer_norm):
            o_mid = bool(re.search(r"\bmid\b", offer_norm))
            o_low = bool(re.search(r"\blow\b", offer_norm))
            cut_polluted = any(
                (o_mid and re.search(r"\bhigh\b", e) and not re.search(r"\bmid\b", e))
                or (o_low and re.search(r"\bhigh\b", e) and not re.search(r"\blow\b", e))
                for e in norm_entries
            )
            if cut_polluted:
                traps.append({
                    "code": "LENS_CUT_MISMATCH",
                    "category": "lens_mismatch",
                    "severity": "critical" if "jordan" in offer_norm else "high",
                    "reason": "Rozjazd wysokości cholewki (Low/Mid vs High) między ofertą a dopasowaniem Google Lens",
                })
                seen_codes.add("LENS_CUT_MISMATCH")

        # 3. Rozjazd kolorystyki w tytułach Lens (np. oferta różowa/neon, a Lens wycenia czarne/białe).
        if "LENS_COLORWAY_MISMATCH" not in seen_codes:
            offer_colors = extract_color_groups(offer_title)
            matched_colors = extract_color_groups(" ".join(matched_texts))
            if offer_colors and matched_colors and offer_colors.isdisjoint(matched_colors):
                loud_to_neutral = bool(offer_colors & _LOUD_COLOR_GROUPS) and bool(matched_colors & _NEUTRAL_COLOR_GROUPS)
                traps.append({
                    "code": "LENS_COLORWAY_MISMATCH",
                    "category": "lens_mismatch",
                    "severity": "high" if loud_to_neutral else "medium",
                    "reason": f"Inna kolorystyka w dopasowaniu Lens (oferta: {', '.join(sorted(offer_colors))} vs Lens: {', '.join(sorted(matched_colors))})",
                })
                seen_codes.add("LENS_COLORWAY_MISMATCH")

        # 4. Pułapka: oferta dorosła, a Lens porównał z dziecięcym GS/Kids (lub odwrotnie).
        if _GS_TEXT_RE.search(matched_blob) and not _GS_TEXT_RE.search(offer_norm):
            traps.append({
                "code": "LENS_GS_COMPARISON",
                "category": "lens_mismatch",
                "severity": "medium",
                "reason": "Wyniki Google Lens zawierają wersję młodzieżową/dziecięcą (GS/Kids)",
            })

    # 5. Zbyt duży rozrzut cen Lens lub cena Lens wyraźnie wyższa niż retail dla zwykłego modelu.
    lens_p25 = _safe_float(rec.get("trusted_p25") or rec.get("p25") or rec.get("low"))
    lens_med = _safe_float(rec.get("trusted_med") or rec.get("median"))
    is_limited_hype = bool(re.search(r"\b(?:retro\s*high\s*og|travis|off\s*white|sb\s*dunk|jordan\s*4|yeezy|nuptse)\b", offer_norm))
    if lens_p25 > 0 and original_price_pln > 0 and lens_p25 > original_price_pln * 1.25 and not is_limited_hype:
        traps.append({
            "code": "LENS_PRICE_INFLATED",
            "category": "lens_mismatch",
            "severity": "high",
            "reason": f"Wycena Lens ({lens_p25:.0f} zł) przekracza cenę katalogową ({original_price_pln:.0f} zł) — prawdopodobnie droższy model",
        })
    elif lens_p25 > 0 and lens_med > 0 and (lens_med / lens_p25) > 2.1:
        traps.append({
            "code": "LENS_HIGH_SPREAD",
            "category": "lens_mismatch",
            "severity": "medium",
            "reason": f"Bardzo duży rozrzut cen Google Lens ({lens_p25:.0f}–{lens_med:.0f} zł) — niepewne dopasowanie",
        })

    return traps


def detect_traps(
    deal: dict[str, Any],
    *,
    size_info: dict[str, Any],
    market_ref_pln: float,
    proof: str = "",
) -> tuple[str, list[dict[str, str]]]:
    """Uruchamia pełny Anti-Trap Filter: GS/Kids, fake/credibility, stan (DS vs defekt/used),
    błędne dopasowania Google Lens oraz niszowe pułapki płynności."""
    title = str(deal.get("title") or "")
    desc = str(deal.get("description") or "")
    url = str(deal.get("url") or "")
    domain = M.domain_of(url or (f"https://{deal.get('domain')}/" if deal.get("domain") else ""))
    brand = str(deal.get("brand") or "")
    sku = str(deal.get("sku") or "")
    source_type = str(deal.get("source_type") or "store")
    is_shoe = bool(deal.get("shoe") or deal.get("category") == "footwear")
    buy_price = _safe_float(deal.get("price") or deal.get("price_pln"))
    original_price = _safe_float(deal.get("original") or deal.get("original_price_pln"))

    condition_grade, traps = detect_condition(title, desc, source_type=source_type)

    # 1. Wykrywanie GS / TD / PS / Youth / Jr (rozmiarówki młodzieżowe udające dorosłe).
    title_url_blob = f"{title} {match7.url_text(url)} {deal.get('ptype') or ''}"
    norm_blob = M.norm(title_url_blob)
    gs_hit = bool(_GS_TEXT_RE.search(norm_blob) or _GS_PARENTHESIS_RE.search(title))
    style_prefix = match7.split_code(brand, sku)[0] if sku else ""
    known_gs_model = KNOWN_GS_STYLE_PREFIXES.get(style_prefix, "")

    if gs_hit or known_gs_model or (size_info.get("kids_sizes") and size_info.get("adult_size_count", 0) == 0):
        detail = f"kod {style_prefix} = {known_gs_model}" if known_gs_model else (
            f"rozmiary dziecięce: {', '.join(size_info['kids_sizes'][:4])}" if size_info.get("kids_sizes")
            else "oznaczenie GS/PS/TD/Youth/Jr w tytule lub URL"
        )
        traps.append({
            "code": "KIDS_GS_TRAP",
            "category": "kids_gs",
            "severity": "critical",
            "reason": f"Pułapka rozmiarówki młodzieżowej/dziecięcej ({detail}) — niższa wartość i popyt niż model dorosły",
        })
    elif is_shoe and deal.get("gender") != "w" and size_info.get("normalized_sizes"):
        # Sprawdź ukryte GS w męskich/unisex butach (wszystkie rozmiary wyłącznie EU 35.5–38.5).
        eus = []
        for s in deal.get("sizes") or []:
            eu, _ = normalize_shoe_size_eu(str(s), gender=str(deal.get("gender") or "u"), domain=domain)
            if eu is not None:
                eus.append(eu)
        if eus and max(eus) <= 38.5 and min(eus) <= 37.5 and brand in ("Nike", "Jordan"):
            traps.append({
                "code": "SUSPECTED_GS_SIZING",
                "category": "kids_gs",
                "severity": "high",
                "reason": f"Podejrzenie rozmiarówki GS (wszystkie rozmiary EU {min(eus):g}–{max(eus):g} bez oznaczenia Damskie/WMNS)",
            })

    # 2. Ryzyko fake'ów i podejrzanie niskich cen poniżej progu wiarygodności.
    if _FAKE_KEYWORD_RE.search(M.norm(f"{title} {desc} {match7.url_text(url)}")):
        traps.append({
            "code": "FAKE_KEYWORD",
            "category": "fake_risk",
            "severity": "critical",
            "reason": "Słowa kluczowe wskazujące na replikę / podróbkę / brak gwarancji oryginalności",
        })

    is_hype_counterfeit = bool(_HIGH_FAKE_RISK_MODEL_RE.search(M.norm(title)))
    is_trusted_retail = _is_trusted_retail_domain(domain) and source_type != "local"
    if market_ref_pln > 0 and buy_price > 0:
        ratio = buy_price / market_ref_pln
        if source_type == "local":
            cred_floor = 0.38 if is_hype_counterfeit else 0.28
            if ratio < cred_floor:
                traps.append({
                    "code": "FAKE_PRICE_TOO_LOW",
                    "category": "fake_risk",
                    "severity": "critical",
                    "reason": f"Podejrzanie niska cena ({round(ratio * 100)}% ceny rynkowej {market_ref_pln:.0f} zł) w ogłoszeniu prywatnym — wysokie ryzyko fake/scam",
                })
            elif is_hype_counterfeit and not sku and ratio < 0.55:
                traps.append({
                    "code": "LOCAL_NO_SKU_HYPE",
                    "category": "fake_risk",
                    "severity": "high",
                    "reason": "Ogłoszenie prywatne często podrabianego modelu bez kodu SKU i dowodu zakupu",
                })
        elif not is_trusted_retail and ratio < 0.16:
            traps.append({
                "code": "SUSPICIOUS_LOW_PRICE",
                "category": "fake_risk",
                "severity": "high",
                "reason": f"Cena ({buy_price:.0f} zł) stanowi tylko {round(ratio * 100)}% rynku w niezweryfikowanym sklepie — ryzyko scam/błędnego produktu",
            })

    # 3. Błędne dopasowania Google Lens.
    traps.extend(
        check_lens_mismatch(
            title,
            brand,
            sku,
            deal.get("lens_live"),
            proof=proof,
            clash=str(deal.get("clash") or ""),
            shops=deal.get("shops"),
            original_price_pln=original_price,
        )
    )

    # 4. Pułapki płynności: wyłącznie rozmiary BRICK, niszowe sporty / akcesoria / stroje klubowe.
    if size_info.get("size_tier") == "BRICK":
        traps.append({
            "code": "BRICK_SIZE_ONLY",
            "category": "liquidity",
            "severity": "medium",
            "reason": f"Wyłącznie skrajne rozmiary ({', '.join(size_info.get('brick_sizes') or [])}) — towar będzie długo zalegać",
        })
    if _NICHE_ACCESSORY_RE.search(M.norm(title)):
        traps.append({
            "code": "NICHE_OR_ACCESSORY",
            "category": "liquidity",
            "severity": "high",
            "reason": "Niszowy sprzęt sportowy (sędziowski/rugby/bramkarski) lub akcesorium — bardzo słaba rotacja",
        })

    # Usuwamy duplikaty po kodzie, zachowując kolejność i wyższą wagę.
    dedup: dict[str, dict[str, str]] = {}
    sev_rank = {"critical": 0, "high": 1, "medium": 2}
    for t in traps:
        code = t["code"]
        if code not in dedup or sev_rank.get(t["severity"], 9) < sev_rank.get(dedup[code]["severity"], 9):
            dedup[code] = t
    ordered_traps = sorted(dedup.values(), key=lambda x: sev_rank.get(x["severity"], 9))
    return condition_grade, ordered_traps


# --- Confidence & Composite Resell Score (0–100) ------------------------------

def _piecewise_score(value: float, breakpoints: tuple[tuple[float, float], ...]) -> float:
    if value <= breakpoints[0][0]:
        return breakpoints[0][1]
    for (x0, y0), (x1, y1) in zip(breakpoints, breakpoints[1:]):
        if value <= x1:
            t = (value - x0) / max(1e-9, x1 - x0)
            return y0 + t * (y1 - y0)
    return breakpoints[-1][1]


def compute_confidence(
    deal: dict[str, Any],
    *,
    proof: str,
    sku_cache_hit: dict[str, Any] | None,
    traps: list[dict[str, str]],
) -> tuple[int, str]:
    """Oblicza pewność wyceny SKU/Lens (0–100) oraz czytelną etykietę (Wysoka / Średnia / Niska / Brak)."""
    exact_n = int(deal.get("exact_n") or 0)
    seen_n = int(deal.get("seen_n") or 0)
    lens_conf = str(deal.get("lens_confidence") or "")
    has_sku = bool(deal.get("sku"))
    lens_traps = [t for t in traps if t["category"] == "lens_mismatch"]

    if proof == "code":
        if exact_n >= 2 or (exact_n >= 1 and seen_n >= 1):
            score = 95
        elif exact_n == 1 or seen_n >= 2:
            score = 84
        else:
            score = 62
    elif proof == "sku_cache" and sku_cache_hit:
        if sku_cache_hit.get("match_type") == "exact_sku":
            c_lvl = str(sku_cache_hit.get("confidence") or "low")
            cnt = int(sku_cache_hit.get("obs_count") or 0)
            if c_lvl == "high":
                score = 84 if cnt >= 3 else 78
            elif c_lvl == "medium":
                score = 72 if cnt >= 2 else 64
            else:
                score = 36
        else:
            score = 32
    elif proof == "vinted":
        score = 80 if has_sku else 68
    elif proof == "benchmark":
        score = 76 if has_sku else 58
    elif proof == "lens":
        if lens_conf == "high":
            score = 76 if has_sku else 66
        elif lens_conf == "medium":
            score = 56 if has_sku else 48
        else:
            score = 30
    else:
        score = 18

    for t in lens_traps:
        if t["severity"] == "critical":
            score -= 55
        elif t["severity"] == "high":
            score -= 32
        else:
            score -= 14

    if deal.get("source_type") == "local" and not has_sku:
        score = min(score, 42)
    if deal.get("shipping_unknown"):
        score -= 8

    score = max(0, min(100, int(round(score))))
    if score >= 75:
        label = "Wysoka"
    elif score >= 50:
        label = "Średnia"
    elif score >= 25:
        label = "Niska"
    else:
        label = "Brak"
    return score, label


def format_resell_label(
    *,
    buy_cost_pln: float,
    est_resale_pln: float,
    net_profit_pln: float,
    roi_pct: float,
    size_tier: str,
    confidence_label: str,
    confidence_score: int,
    traps: list[dict[str, str]] | None = None,
) -> str:
    """Buduje czytelną etykietę decyzyjną dla resellera."""
    sign = "+" if net_profit_pln > 0 else ("-" if net_profit_pln < 0 else "")
    profit_str = f"{sign}{abs(round(net_profit_pln))} zł"
    roi_str = f"ROI {round(roi_pct)}%"
    sz = size_tier if size_tier in ("HOT", "MID", "BRICK") else "NIEZNANY"
    base = (
        f"Kup za {round(buy_cost_pln)} zł → Szac. resell {round(est_resale_pln)} zł "
        f"→ Zysk netto {profit_str} ({roi_str}) | Rozmiar {sz} | Pewność: {confidence_label} ({confidence_score}%)"
    )
    severe = [t for t in (traps or []) if t.get("severity") in ("critical", "high")]
    if severe:
        base += f" | ⚠ {severe[0]['code']}"
    return base


def evaluate_offer(
    deal: dict[str, Any],
    *,
    platform: str = "vinted",
    single_mode: bool = False,
    sku_cache: Any = None,
    now: int | None = None,
) -> dict[str, Any]:
    """Kompleksowa ocena jednej oferty przez Resell Profit & Liquidity Engine.

    Zwraca słownik gotowy do dopisania do rekordu oferty lub użycia w testach / alertach.
    """
    brand = str(deal.get("brand") or "")
    title = str(deal.get("title") or "")
    sku = str(deal.get("sku") or "")
    url = str(deal.get("url") or "")
    domain = str(deal.get("domain") or M.domain_of(url))
    source_type = str(deal.get("source_type") or "store")
    is_shoe = bool(deal.get("shoe") or deal.get("category") == "footwear")
    gender = str(deal.get("gender") or "")
    if gender not in ("m", "w", "u"):
        t_n = M.norm(title)
        if M._is_womens_footwear(title) or match7.GENDER_W.search(t_n):
            gender = "w"
        elif match7.GENDER_M.search(t_n):
            gender = "m"
        else:
            gender = "u"

    buy_price = _safe_float(deal.get("price") if deal.get("price") is not None else deal.get("price_pln"))
    if single_mode or source_type == "local":
        inbound_ship = _safe_float(deal.get("fee") if deal.get("fee") is not None else deal.get("shipping_pln"))
    else:
        if deal.get("basket_fee") is not None:
            inbound_ship = _safe_float(deal.get("basket_fee"))
        elif deal.get("basket_cost") is not None and buy_price > 0:
            inbound_ship = max(0.0, round(_safe_float(deal.get("basket_cost")) - buy_price, 2))
        else:
            inbound_ship = _safe_float(deal.get("fee") if deal.get("fee") is not None else deal.get("shipping_pln"))

    # 1. Krzywa rozmiarów (HOT / MID / BRICK).
    size_info = score_size_curve(deal.get("sizes") or [], is_shoe=is_shoe, gender=gender, domain=domain)

    # 2. Ustalenie ceny odsprzedaży i dowodu (exact code > SKU cache > Lens > Vinted quote > peer market > guess band).
    proof = str(deal.get("proof") or "")
    sku_cache_hit = None
    if sku_cache is not None and brand and sku:
        sku_cache_hit = sku_cache.lookup(brand, sku, now=now)

    gross_resale = 0.0
    market_ref_pln = 0.0
    resale_source = "guess"

    if deal.get("est_resale_pln") not in (None, "", 0):
        gross_resale = _safe_float(deal["est_resale_pln"])
        market_ref_pln = _safe_float(deal.get("market_ref_pln") or deal.get("lens_anchor") or gross_resale)
        resale_source = proof or "direct"
    elif proof == "code" and _safe_float(deal.get("lens_resale")) > 0:
        gross_resale = _safe_float(deal.get("lens_resale"))
        market_ref_pln = _safe_float(deal.get("lens_anchor") or gross_resale)
        resale_source = "code"
    elif sku_cache_hit and sku_cache_hit.get("match_type") == "exact_sku" and sku_cache_hit.get("confidence") in ("high", "medium") and _safe_float(sku_cache_hit.get("est_resale_pln")) > 0:
        # Jeżeli live Lens już zweryfikowało ofertę, łączymy ostrożnie; gdy to było 'guess', SKU cache ratuje wycenę!
        cache_resale = _safe_float(sku_cache_hit["est_resale_pln"])
        cache_ref = _safe_float(sku_cache_hit.get("retail_low") or sku_cache_hit.get("resale_p25") or cache_resale)
        if proof == "lens" and _safe_float(deal.get("lens_resale")) > 0:
            gross_resale = round(min(_safe_float(deal["lens_resale"]), cache_resale * 1.15), 2)
            market_ref_pln = min(_safe_float(deal.get("lens_anchor") or cache_ref), cache_ref)
            resale_source = "lens+sku_cache"
        else:
            gross_resale = cache_resale
            market_ref_pln = cache_ref
            proof = "sku_cache"
            resale_source = "sku_cache"
    elif proof == "lens" and _safe_float(deal.get("lens_resale")) > 0:
        gross_resale = _safe_float(deal.get("lens_resale"))
        market_ref_pln = _safe_float(deal.get("lens_anchor") or gross_resale)
        resale_source = "lens"
    elif _safe_float(deal.get("ref")) > 0:
        gross_resale = _safe_float(deal.get("ref"))
        market_ref_pln = gross_resale
        proof = proof or "vinted"
        resale_source = "vinted"
    elif _safe_float(deal.get("market")) > 0:
        market_ref_pln = _safe_float(deal.get("market"))
        gross_resale = round(market_ref_pln * 0.78, 2)
        resale_source = "peer_market"
    elif sku_cache_hit and _safe_float(sku_cache_hit.get("est_resale_pln")) > 0:
        gross_resale = _safe_float(sku_cache_hit["est_resale_pln"])
        market_ref_pln = _safe_float(sku_cache_hit.get("retail_low") or gross_resale)
        proof = proof or "sku_cache"
        resale_source = "sku_cache_style"
    else:
        band = deal.get("band") or []
        if isinstance(band, (list, tuple)) and len(band) >= 2 and _safe_float(band[1]) > 0:
            gross_resale = _safe_float(band[1])
            market_ref_pln = _safe_float(deal.get("original") or gross_resale)
        else:
            g_type = str(deal.get("garment") or value7.garment_of(title, str(deal.get("ptype") or ""), "footwear" if is_shoe else "apparel"))
            real = value7.market_realism(g_type, brand, title, buy_price, inbound_ship, None, bool(deal.get("shipping_unknown")), original=_safe_float(deal.get("original")) or None)
            gross_resale = _safe_float(real["band"][1])
            market_ref_pln = _safe_float(deal.get("original") or gross_resale)
        resale_source = "guess"

    ceiling = _safe_float(deal.get("retail_ceiling"))
    if ceiling > 0:
        gross_resale = min(gross_resale, ceiling)

    # Bezpiecznik RRP: zwykły produkt GR nie sprzeda się na Vinted powyżej własnej ceny katalogowej.
    orig_pln = _safe_float(deal.get("original") or deal.get("original_price_pln"))
    is_limited_hype = bool(re.search(r"\b(?:retro\s*high\s*og|travis|off\s*white|sb\s*dunk|jordan\s*4|yeezy|nuptse|protection\s*pack|kayano\s*14|xt\s*6|990v6|9060|gel\s*nyc)\b", M.norm(title)))
    if orig_pln > buy_price * 1.05 and not is_limited_hype and gross_resale > orig_pln * 0.92:
        gross_resale = round(orig_pln * 0.90, 2)

    # Jeśli na karcie było tylko 'guess', ale znamy oryginalną cenę retail wyższą od estymacji,
    # dla detekcji fake używamy bezpiecznej wartości odniesienia.
    fake_ref = max(market_ref_pln, gross_resale)

    # 3. Anti-Trap Filter (GS/TD/PS, fake, stan produktu, błędne dopasowania Lens).
    condition_grade, traps = detect_traps(
        deal,
        size_info=size_info,
        market_ref_pln=fake_ref,
        proof=proof,
    )

    # 4. Kalkulacja Net Profit (PLN) & ROI % po wszystkich kosztach.
    currency = str(deal.get("currency") or "PLN")
    shipping_unknown = bool(deal.get("shipping_unknown"))
    platform_map = compare_platforms(
        buy_price,
        gross_resale,
        inbound_shipping_pln=inbound_ship,
        is_shoe=is_shoe,
        currency=currency,
        domain=domain,
        url=url,
        source_type=source_type,
        condition_grade=condition_grade,
        shipping_unknown=shipping_unknown,
    )
    chosen = platform_map.get(platform) or calculate_profit(
        buy_price,
        gross_resale,
        inbound_shipping_pln=inbound_ship,
        platform=platform,
        is_shoe=is_shoe,
        currency=currency,
        domain=domain,
        url=url,
        source_type=source_type,
        condition_grade=condition_grade,
        shipping_unknown=shipping_unknown,
    )

    # 5. Pewność dopasowania SKU/Lens (0–100).
    confidence_score, confidence_label = compute_confidence(
        deal,
        proof=proof,
        sku_cache_hit=sku_cache_hit,
        traps=traps,
    )

    # 6. Composite Resell Score (0–100):
    #    - Zysk netto (0–35 pkt)
    #    - ROI % (0–20 pkt)
    #    - Płynność rozmiaru + popyt marki/serii (0–25 pkt)
    #    - Pewność dopasowania SKU/Lens (0–20 pkt)
    net_profit = chosen["net_profit_pln"]
    roi_pct = chosen["roi_pct"]

    profit_pts = _piecewise_score(net_profit, ((0.0, 0.0), (30.0, 10.0), (60.0, 20.0), (120.0, 30.0), (220.0, 35.0)))
    roi_pts = _piecewise_score(roi_pct, ((0.0, 0.0), (25.0, 6.0), (50.0, 13.0), (100.0, 18.0), (160.0, 20.0)))

    size_pts = size_info["size_score"] * 0.18  # 0..17.64 pkt
    brand_pts = 3.0 if brand in HERO_BRANDS else (1.5 if brand in value7.TIER2_STREET_BRANDS else 0.0)
    hype_line = str(deal.get("hype_line") or "")
    if not hype_line:
        g_type = str(deal.get("garment") or value7.garment_of(title, "", "footwear" if is_shoe else "apparel"))
        hype_line, _ = value7.match_whitelist(brand, title, g_type)
    if hype_line:
        brand_pts += 2.5
    color_tier = str(deal.get("color_tier") or value7.color_tier_of(title))
    if color_tier == "neutral":
        brand_pts += 1.5
    elif color_tier == "loud" and not hype_line:
        brand_pts -= 2.0
    if deal.get("kit"):
        brand_pts -= 3.5
    if value7.SPORT_NICHE_RE.search(M.norm(title)):
        brand_pts -= 4.0
    liquidity_pts = max(0.0, min(25.0, size_pts + brand_pts))

    confidence_pts = confidence_score * 0.20  # 0..20 pkt

    raw_score = profit_pts + roi_pts + liquidity_pts + confidence_pts

    # Kary i twarde bezpieczniki anty-pułapkowe.
    crit_traps = [t for t in traps if t["severity"] == "critical"]
    high_traps = [t for t in traps if t["severity"] == "high"]
    med_traps = [t for t in traps if t["severity"] == "medium"]

    raw_score -= len(crit_traps) * 35.0 + len(high_traps) * 20.0 + len(med_traps) * 8.0

    # Guardrails: skrajny rozmiar, strata, brak dowodu albo krytyczna pułapka nigdy nie mogą być „super-perełką”.
    if size_info["size_tier"] == "BRICK":
        raw_score = min(raw_score, 42.0)
    if net_profit <= 0:
        raw_score = min(raw_score, 20.0)
    if confidence_score < 30:
        raw_score = min(raw_score, 58.0)
    if high_traps:
        raw_score = min(raw_score, 45.0)
    if crit_traps:
        raw_score = min(raw_score, 22.0)

    resell_score = max(0, min(100, int(round(raw_score))))

    if crit_traps:
        risk_level = "critical"
    elif high_traps or len(med_traps) >= 2:
        risk_level = "high"
    elif med_traps or size_info["size_tier"] == "BRICK" or confidence_score < 40:
        risk_level = "medium"
    else:
        risk_level = "low"

    is_risky = risk_level in ("critical", "high") or condition_grade in ("USED", "B_GRADE") or any(
        t["category"] in ("kids_gs", "fake_risk", "lens_mismatch") and t["severity"] in ("critical", "high")
        for t in traps
    )

    label = format_resell_label(
        buy_cost_pln=chosen["total_buy_cost_pln"],
        est_resale_pln=chosen["effective_resale_pln"],
        net_profit_pln=net_profit,
        roi_pct=roi_pct,
        size_tier=size_info["size_tier"],
        confidence_label=confidence_label,
        confidence_score=confidence_score,
        traps=traps,
    )

    return {
        "resell_score": resell_score,
        "net_profit_pln": net_profit,
        "roi_pct": roi_pct,
        "margin_pct": chosen["margin_pct"],
        "resell_gross_pln": chosen["effective_resale_pln"],
        "resell_base_pln": chosen["gross_resale_pln"],
        "total_buy_cost_pln": chosen["total_buy_cost_pln"],
        "selling_costs_pln": chosen["selling_costs_pln"],
        "platform_fee_pln": chosen["platform_fee_pln"],
        "negotiation_buffer_pln": chosen["negotiation_buffer_pln"],
        "packaging_pln": chosen["packaging_pln"],
        "return_risk_pln": chosen["return_risk_pln"],
        "return_risk_tier": chosen["return_risk_tier"],
        "return_risk_label": chosen["return_risk_label"],
        "resell_platform": chosen["platform"],
        "resell_source": resale_source,
        "platform_profits": {
            k: {
                "net_profit_pln": v["net_profit_pln"],
                "roi_pct": v["roi_pct"],
                "selling_costs_pln": v["selling_costs_pln"],
                "eligible": v["platform_eligible"],
            }
            for k, v in platform_map.items()
        },
        "size_tier": size_info["size_tier"],
        "size_score": size_info["size_score"],
        "hot_sizes": size_info["hot_sizes"],
        "mid_sizes": size_info["mid_sizes"],
        "brick_sizes": size_info["brick_sizes"],
        "size_note": size_info["size_note"],
        "condition_grade": condition_grade,
        "traps": traps,
        "trap_codes": [t["code"] for t in traps],
        "risk_level": risk_level,
        "is_risky": is_risky,
        "confidence_score": confidence_score,
        "confidence_label": confidence_label,
        "resell_label": label,
        "sku_cache_used": bool(sku_cache_hit and resale_source.startswith(("sku_cache", "lens+sku_cache"))),
        "sku_cache_ref": sku_cache_hit if sku_cache_hit else None,
        "score_breakdown": {
            "profit": round(profit_pts, 1),
            "roi": round(roi_pts, 1),
            "liquidity": round(liquidity_pts, 1),
            "confidence": round(confidence_pts, 1),
        },
    }


def enrich_deal(
    deal: dict[str, Any],
    *,
    platform: str = "vinted",
    single_mode: bool = False,
    sku_cache: Any = None,
    now: int | None = None,
) -> dict[str, Any]:
    """Dopisuje pola Resell Profit & Liquidity Engine bezpośrednio do słownika oferty (bez niszczenia pól v17)."""
    res = evaluate_offer(deal, platform=platform, single_mode=single_mode, sku_cache=sku_cache, now=now)
    deal.update(res)
    return deal

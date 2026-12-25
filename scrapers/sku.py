"""Precision 6-Brand SKU / Style Code Extractor (Python mirror of scripts/sku_extractor.js).

Keeps SKU extraction, brand detection, model detection, colorway parsing, and
false-positive guards 100% consistent between Python scrapers and Node.js tools.
"""
from __future__ import annotations

import re
from urllib.parse import unquote

DEFAULT_ENABLED_BRANDS = (
    "Nike",
    "Jordan",
    "adidas",
    "New Balance",
    "Asics",
    "Salomon",
)

# Explicit ASCII + Polish + German boundary checks.
_B_BEFORE = r"(?<![A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])"
_B_AFTER = r"(?![A-Za-z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßÄÖÜ])"

_FALSE_PREFIXES_2L4D = frozenset({
    "SS", "FW", "AW", "SP", "FA", "HO", "SU", "WI",
    "EU", "PL", "UK", "US", "DE", "FR", "ES", "IT", "NL", "CZ", "SK", "GB", "CH", "AT", "BE", "SE", "DK",
    "XL", "XS", "XX", "NO", "NR", "PO", "DO", "NA", "OD", "ZA", "ZE", "WE", "KU",
    "GT", "RS", "UV", "HD", "TV", "PC", "IP", "OS", "OK", "VS", "AM", "PM",
})

_FALSE_YEAR_STOPWORDS_2L = frozenset({
    "BY", "CO", "IN", "IS", "OF", "ON", "OR", "TO", "AS", "AN", "AT", "UP", "SO", "GO", "ME", "MY", "WE", "HE",
})

_ADIDAS_KNOWN_PREFIXES = frozenset({
    "GZ", "GW", "GX", "GY", "HQ", "HP", "HR", "HS", "HT", "HU", "HV", "HW", "HX", "HY", "HZ",
    "ID", "IE", "IF", "IG", "IH", "II", "IJ", "IK", "IL", "IM", "IN", "IO", "IP", "IQ", "IR", "IS", "IT", "IU", "IV", "IW", "IX", "IY", "IZ",
    "JH", "JI", "JJ", "JK", "JL", "JM", "JN", "JO", "JP", "JQ", "JR", "JS", "JT", "JU", "JV", "JW", "JX", "JY", "JZ",
    "FX", "FY", "FZ", "FV", "EF", "EG", "EH", "EE", "DB", "DC", "DD", "DA", "CQ", "CP", "CM", "CG", "BB", "BA", "BD", "BY", "BZ",
    "H0", "Q4", "S2", "S7", "S8", "B7", "B4", "B3", "B2", "M2", "F3", "G2", "G5", "G6", "KI", "KJ", "KK", "KL",
})

_NIKE_FALSE_PREFIXES = frozenset({
    "SS", "FW", "AW", "SP", "EU", "PL", "UK", "US", "DE", "XL", "XS", "XX", "NO", "NR", "GT",
})

_NB_PREFIXES = r"(?:M|W|U|MR|ML|WL|MS|WS|CM|GM|GC|GR|MT|NM|BB|WR|UX|MX|WX)"
_NB_SERIES = r"(?:2002|9060|1906|1000|1500|1600|2000|990|991|992|993|996|997|998|860|740|610|580|574|550|530|480|327)"

BRAND_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "Nike": (
        re.compile(_B_BEFORE + r"([A-Z]{2}\d{4})[-\s_]?(\d{3})" + _B_AFTER, re.I),
        re.compile(_B_BEFORE + r"(\d{6})[-\s_](\d{3})" + _B_AFTER, re.I),
    ),
    "Jordan": (
        re.compile(_B_BEFORE + r"([A-Z]{2}\d{4})[-\s_]?(\d{3})" + _B_AFTER, re.I),
        re.compile(_B_BEFORE + r"(\d{6})[-\s_](\d{3})" + _B_AFTER, re.I),
    ),
    "adidas": (
        re.compile(_B_BEFORE + r"([A-Z]{2}\d{4})" + _B_AFTER, re.I),
        re.compile(_B_BEFORE + r"([BFGHMQS]\d{5})" + _B_AFTER, re.I),
    ),
    "New Balance": (
        re.compile(_B_BEFORE + rf"({_NB_PREFIXES}{_NB_SERIES}[A-Z][A-Z0-9]{{1,4}})" + _B_AFTER, re.I),
    ),
    "Asics": (
        re.compile(_B_BEFORE + r"(1[02]0[1-4][A-Z]\d{3})(?:[-\s_]?(\d{3}))?" + _B_AFTER, re.I),
        re.compile(_B_BEFORE + r"(101[12][A-Z]\d{3})(?:[-\s_]?(\d{3}))?" + _B_AFTER, re.I),
    ),
    "Salomon": (
        re.compile(_B_BEFORE + r"(L[4C]\d{6,7})" + _B_AFTER, re.I),
    ),
}

_BRAND_DETECT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Jordan", re.compile(_B_BEFORE + r"(?:air\s+jordan|jordan\s+brand|jordan\s+(?:1|3|4|5|6|11|12|13|retro|spizike|stadium|flight|jumpman|brooklyn|essentials)|jumpman|aj[13456]|aj11)" + _B_AFTER, re.I)),
    ("Nike", re.compile(_B_BEFORE + r"(?:nike|air\s+force\s*1|air\s+max\s*(?:1|90|95|97|98|plus|tn|dn)|dunk\s+(?:low|high|sb)|p[-\s]?6000|zoom\s+vomero|vomero\s*5|shox\s+tl|cortez|tech\s+fleece)" + _B_AFTER, re.I)),
    ("adidas", re.compile(_B_BEFORE + r"(?:adidas|yeezy|samba\s+og|handball\s+spezial|campus\s*00s|gazelle\s+(?:indoor|bold)|sl\s*72|terrex)" + _B_AFTER, re.I)),
    ("New Balance", re.compile(_B_BEFORE + r"(?:new\s+balance|nb\s*(?:2002r|9060|1906r|550|530|990v?6|991|992|993)|2002r|9060|1906r|990v6)" + _B_AFTER, re.I)),
    ("Asics", re.compile(_B_BEFORE + r"(?:asics|gel[-\s]?kayano\s*14|gel[-\s]?nyc|gt[-\s]?2160|gel[-\s]?1130|gel[-\s]?quantum|gel[-\s]?venture)" + _B_AFTER, re.I)),
    ("Salomon", re.compile(_B_BEFORE + r"(?:salomon|xt[-\s]?6|xt[-\s]?4|acs\s+pro|speedcross|xa\s+pro\s*3d)" + _B_AFTER, re.I)),
)

MODEL_RULES: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "Nike": (
        ("Dunk Low", re.compile(r"\bdunk\s+low\b", re.I)),
        ("Dunk High", re.compile(r"\bdunk\s+high\b", re.I)),
        ("Air Force 1", re.compile(r"\b(?:air\s*force\s*(?:1|one)|af[- ]?1)\b", re.I)),
        ("Air Max 95", re.compile(r"\bair\s*max\s*95\b", re.I)),
        ("Air Max 90", re.compile(r"\bair\s*max\s*90\b", re.I)),
        ("Air Max 1", re.compile(r"\bair\s*max\s*1\b", re.I)),
        ("Air Max Plus (TN)", re.compile(r"\bair\s*max\s*(?:plus|tn)\b", re.I)),
        ("P-6000", re.compile(r"\bp[-\s]?6000\b", re.I)),
        ("Zoom Vomero 5", re.compile(r"\bvomero\s*5\b", re.I)),
        ("Shox TL", re.compile(r"\bshox\s*tl\b", re.I)),
        ("Tech Fleece", re.compile(r"\btech\s*fleece\b", re.I)),
        ("ACG", re.compile(r"\b(?:nike\s+)?acg\b", re.I)),
    ),
    "Jordan": (
        ("Air Jordan 1", re.compile(r"\b(?:air\s*jordan\s*1|jordan\s*1|aj\s*1)\b", re.I)),
        ("Air Jordan 3", re.compile(r"\b(?:air\s*jordan\s*3|jordan\s*3|aj\s*3)\b", re.I)),
        ("Air Jordan 4", re.compile(r"\b(?:air\s*jordan\s*4|jordan\s*4|aj\s*4)\b", re.I)),
        ("Air Jordan 5", re.compile(r"\b(?:air\s*jordan\s*5|jordan\s*5|aj\s*5)\b", re.I)),
        ("Air Jordan 11", re.compile(r"\b(?:air\s*jordan\s*11|jordan\s*11|aj\s*11)\b", re.I)),
        ("Jordan Spizike", re.compile(r"\bspizike\b", re.I)),
    ),
    "adidas": (
        ("Samba OG", re.compile(r"\bsamba(?:\s+(?:og|adv|lt|xl|decon))?\b", re.I)),
        ("Handball Spezial", re.compile(r"\b(?:handball\s+)?spezial\b", re.I)),
        ("Campus 00s", re.compile(r"\bcampus\s*(?:00s|80s)?\b", re.I)),
        ("Gazelle", re.compile(r"\bgazelle(?:\s+(?:indoor|bold|85))?\b", re.I)),
        ("SL 72", re.compile(r"\bsl\s*72(?:\s*(?:rs|og))?\b", re.I)),
        ("Superstar", re.compile(r"\bsuperstar\b", re.I)),
        ("Terrex", re.compile(r"\bterrex\b", re.I)),
        ("Firebird", re.compile(r"\bfirebird\b", re.I)),
        ("Z.N.E.", re.compile(_B_BEFORE + r"(?:z\.n\.e\.?|z\s+n\s+e|zne)" + _B_AFTER, re.I)),
    ),
    "New Balance": (
        ("2002R", re.compile(r"\b(?:m|u|w)?2002\s*r(?:[a-z0-9]{0,3})?\b", re.I)),
        ("9060", re.compile(r"\b(?:u|m|w)?9060(?:[a-z0-9]{0,4})?\b", re.I)),
        ("1906R", re.compile(r"\b(?:m|u|w)?1906\s*[ruad](?:[a-z0-9]{0,3})?\b", re.I)),
        ("550", re.compile(r"\b(?:bb)?550(?:[a-z0-9]{2,4})?\b", re.I)),
        ("990v6", re.compile(r"\b(?:990\s*v6|(?:m|u|w)990[a-z]{2}6)\b", re.I)),
        ("990", re.compile(r"\b(?:m|u|w)?990(?:v[1-6])?\b", re.I)),
        ("530", re.compile(r"\b(?:mr)?530(?:[a-z]{2})?\b", re.I)),
        ("574", re.compile(r"\b(?:ml|u|wl)?574\b", re.I)),
        ("1000", re.compile(r"\b(?:m|u)1000[a-z0-9]{1,3}\b", re.I)),
    ),
    "Asics": (
        ("Gel-Kayano 14", re.compile(r"\b(?:gel[-\s]?)?kayano\s*14\b", re.I)),
        ("Gel-NYC", re.compile(r"\bgel[-\s]?nyc(?:\s*2055)?\b", re.I)),
        ("GT-2160", re.compile(r"\bgt[-\s]?2160\b", re.I)),
        ("Gel-1130", re.compile(r"\bgel[-\s]?1130\b", re.I)),
        ("Gel-Quantum", re.compile(r"\bgel[-\s]?quantum(?:\s*360|\s*kinetic)?\b", re.I)),
    ),
    "Salomon": (
        ("XT-6", re.compile(r"\bxt[-\s]?6(?:\s*(?:gtx|gore[-\s]?tex|expanse))?\b", re.I)),
        ("ACS Pro", re.compile(r"\bacs\s*pro(?:\s*gtx)?\b", re.I)),
        ("XT-4", re.compile(r"\bxt[-\s]?4(?:\s*og)?\b", re.I)),
        ("Speedcross", re.compile(r"\bspeedcross(?:\s*[3-6])?\b", re.I)),
        ("XA Pro 3D", re.compile(r"\bxa\s*pro\s*3d\b", re.I)),
    ),
}

_COLORWAY_TOKENS = (
    "black", "white", "grey", "gray", "cream", "sail", "beige", "olive", "navy", "blue",
    "red", "green", "brown", "tan", "pink", "purple", "silver", "metallic", "gold", "gum",
    "panda", "bred", "chicago", "obsidian", "rain cloud", "phantom", "bone", "chalk", "graphite",
    "czarny", "czarne", "biały", "białe", "szary", "szare", "beżowy", "beżowe", "granatowy",
    "zielony", "czerwony", "brązowy", "niebieski", "kremowy", "srebrny",
)
_COLORWAY_RE = re.compile(
    _B_BEFORE + r"(" + "|".join(re.escape(c) for c in _COLORWAY_TOKENS) + r")" + _B_AFTER,
    re.I,
)
_NB_FULL_RE = re.compile(rf"^{_NB_PREFIXES}{_NB_SERIES}[A-Z][A-Z0-9]{{1,4}}$")
_NB_BARE_R_RE = re.compile(rf"^{_NB_PREFIXES}(?:2002|1906)R$")


def sanitize_input(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw)
    s = re.sub(r"([?&])(srsltid|utm_[^=]+|gclid|fbclid|gad_[^=]+|clickid|ref|tracking)=[^&\s]+", " ", s, flags=re.I)
    s = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", " ", s, flags=re.I)
    s = re.sub(r"(?<!\d)\d{12,14}(?!\d)", " ", s)
    try:
        s = unquote(s)
    except Exception:
        pass
    return s


def canonical_brand(brand_hint: str | None) -> str:
    if not brand_hint:
        return ""
    b = str(brand_hint).strip().lower()
    if not b:
        return ""
    if "jordan" in b:
        return "Jordan"
    if "nike" in b:
        return "Nike"
    if "adidas" in b:
        return "adidas"
    if "new balance" in b or b == "nb":
        return "New Balance"
    if "asics" in b:
        return "Asics"
    if "salomon" in b:
        return "Salomon"
    return ""


def detect_brand(text: str, brand_hint: str = "") -> str:
    hinted = canonical_brand(brand_hint)
    if hinted:
        return hinted
    clean = sanitize_input(text)
    for brand, rx in _BRAND_DETECT_RULES:
        if rx.search(clean):
            return brand
    return ""


def detect_model(brand: str, text: str) -> str:
    b = canonical_brand(brand) or detect_brand(text)
    if not b or b not in MODEL_RULES:
        return ""
    clean = sanitize_input(text)
    for model, rx in MODEL_RULES[b]:
        if rx.search(clean):
            return model
    return ""


def extract_colorway(text: str, explicit_color: str = "") -> str:
    if explicit_color and str(explicit_color).strip():
        return re.sub(r"\s+", " ", str(explicit_color).strip())[:80]
    if not text:
        return ""
    hits: list[str] = []
    for m in _COLORWAY_RE.finditer(text):
        tok = m.group(1).strip().title()
        if tok not in hits:
            hits.append(tok)
        if len(hits) >= 3:
            break
    return " / ".join(hits)


def normalize_sku(raw_sku: str, brand: str) -> str:
    if not raw_sku:
        return ""
    compact = re.sub(r"[^A-Z0-9]", "", str(raw_sku).upper())
    b = canonical_brand(brand)
    if b in ("Nike", "Jordan") and re.match(r"^(?:[A-Z]{2}\d{7}|\d{9})$", compact):
        return f"{compact[:6]}-{compact[6:]}"
    if b == "Asics" and re.match(r"^(?:1[02]0[1-4]|101[12])[A-Z]\d{6}$", compact):
        return f"{compact[:8]}-{compact[8:]}"
    return compact


def is_false_positive_sku(candidate: str, brand: str, context: str = "") -> bool:
    if not candidate:
        return True
    compact = re.sub(r"[^A-Z0-9]", "", str(candidate).upper())
    b = canonical_brand(brand)
    if len(compact) < 6 or len(compact) > 14:
        return True
    if re.match(r"^0+$", compact) or re.match(r"^(\d)\1{5,}$", compact):
        return True

    if b in ("Nike", "Jordan"):
        if re.match(r"^[A-Z]{2}\d{7}$", compact):
            if compact[:2] in _NIKE_FALSE_PREFIXES or compact[2:6] == "0000":
                return True
            return False
        if re.match(r"^\d{9}$", compact):
            if compact.startswith(("000", "202", "201")):
                return True
            return False
        return True

    if b == "adidas":
        if re.match(r"^[A-Z]{2}\d{4}$", compact):
            prefix = compact[:2]
            num = int(compact[2:])
            if prefix in _FALSE_PREFIXES_2L4D or num == 0:
                return True
            if 2015 <= num <= 2035 and prefix in _FALSE_YEAR_STOPWORDS_2L:
                return True
            if context and re.search(r"kod\s+poczt|telefon|nip\b|ean\b", context, re.I):
                return True
            if (
                prefix not in _ADIDAS_KNOWN_PREFIXES
                and re.match(r"^[A-F]{2}\d{4}$", compact)
                and context
                and not re.search(r"adidas|samba|gazelle|spezial|campus|terrex", context, re.I)
            ):
                return True
            return False
        if re.match(r"^[BFGHMQS]\d{5}$", compact):
            digits = compact[1:]
            if int(digits) == 0 or len(set(digits)) == 1:
                return True
            return False
        return True

    if b == "New Balance":
        if compact in ("2002R", "1906R", "9060", "550", "530", "574", "990V6"):
            return True
        if not _NB_FULL_RE.match(compact):
            return True
        if _NB_BARE_R_RE.match(compact):
            return True
        return False

    if b == "Asics":
        return not bool(re.match(r"^(?:1[02]0[1-4]|101[12])[A-Z]\d{3}(?:\d{3})?$", compact))

    if b == "Salomon":
        if re.match(r"^L[4C]\d{6,7}$", compact):
            return bool(re.match(r"^L[4C]0+$", compact))
        return True

    return True


def extract_all_skus(
    text: str,
    *,
    brand: str = "",
    enabled_brands: list[str] | tuple[str, ...] | set[str] | None = None,
) -> list[dict]:
    clean = sanitize_input(text)
    if not clean:
        return []
    if enabled_brands:
        enabled_set = {canonical_brand(b) for b in enabled_brands if canonical_brand(b)}
    else:
        enabled_set = set(DEFAULT_ENABLED_BRANDS)

    explicit_brand = canonical_brand(brand)
    detected_brand = explicit_brand or detect_brand(clean)

    brands_to_try: list[str] = []
    if detected_brand and detected_brand in enabled_set:
        brands_to_try.append(detected_brand)
        if detected_brand == "Nike" and "Jordan" in enabled_set:
            brands_to_try.append("Jordan")
        elif detected_brand == "Jordan" and "Nike" in enabled_set:
            brands_to_try.append("Nike")
    elif not detected_brand:
        for b in ("Asics", "Salomon", "New Balance", "Nike", "Jordan", "adidas"):
            if b in enabled_set:
                brands_to_try.append(b)

    seen: set[str] = set()
    results: list[dict] = []

    for b in brands_to_try:
        for rx in BRAND_PATTERNS.get(b, ()):
            for m in rx.finditer(clean):
                raw = m.group(0)
                joined = f"{m.group(1)}-{m.group(2)}" if m.lastindex and m.lastindex >= 2 and m.group(2) else m.group(1)
                norm = normalize_sku(joined, b)
                if not norm or f"{b}:{norm}" in seen:
                    continue
                ctx = clean[max(0, m.start() - 24): min(len(clean), m.end() + 24)]
                if b == "adidas" and re.match(r"^[A-Z]{2}\d{4}[-_\s]?\d{3}(?![A-Za-z0-9])", clean[m.start(): m.start() + 12], re.I):
                    continue
                if is_false_positive_sku(norm, b, ctx):
                    continue
                dedup_key = f"NJ:{norm}" if b in ("Nike", "Jordan") else f"{b}:{norm}"
                if dedup_key in seen:
                    continue
                seen.add(dedup_key)
                seen.add(f"{b}:{norm}")

                conf = 0.98 if detected_brand == b else 0.85
                if b == "Asics" and "-" in norm:
                    conf = 0.99
                if b == "adidas" and not detected_brand and norm[:2] not in _ADIDAS_KNOWN_PREFIXES:
                    conf = 0.65

                resolved_b = detected_brand if (detected_brand in ("Nike", "Jordan") and b in ("Nike", "Jordan")) else b
                results.append({"sku": norm, "brand": resolved_b, "raw": raw.strip(), "confidence": conf})

    results.sort(key=lambda x: (-x["confidence"], -len(x["sku"])))
    return results


def extract_sku(
    *,
    title: str = "",
    sku: str = "",
    url: str = "",
    brand: str = "",
    description: str = "",
    enabled_brands: list[str] | tuple[str, ...] | set[str] | None = None,
) -> dict:
    url_base = (url or "").split("?")[0]
    combined = " ".join(p for p in (sku, title, url_base, description) if p)
    resolved_brand = detect_brand(combined, brand)

    candidates: list[dict] = []
    if sku:
        candidates = extract_all_skus(sku, brand=resolved_brand or brand, enabled_brands=enabled_brands)
    if not candidates:
        candidates = extract_all_skus(combined, brand=resolved_brand or brand, enabled_brands=enabled_brands)

    best = candidates[0] if candidates else None
    final_brand = (best["brand"] if best else "") or resolved_brand
    model = detect_model(final_brand, title or combined)
    return {
        "sku": best["sku"] if best else "",
        "styleCode": best["sku"] if best else "",
        "brand": final_brand,
        "model": model,
        "confidence": best["confidence"] if best else 0.0,
        "candidates": candidates,
    }

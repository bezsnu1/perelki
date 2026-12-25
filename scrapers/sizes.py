"""US/UK/CM/JP -> EU size mapping, HOT size filtering, kids (GS/TD/PS) & fake/used guards."""
from __future__ import annotations

import re
from typing import Iterable

# Standard Men's/Unisex Nike / Jordan / NB / Asics / Salomon US -> EU table.
US_MEN_TO_EU: dict[float, str] = {
    3.5: "35.5", 4.0: "36", 4.5: "36.5", 5.0: "37.5", 5.5: "38",
    6.0: "38.5", 6.5: "39", 7.0: "40", 7.5: "40.5", 8.0: "41",
    8.5: "42", 9.0: "42.5", 9.5: "43", 10.0: "44", 10.5: "44.5",
    11.0: "45", 11.5: "45.5", 12.0: "46", 12.5: "47", 13.0: "47.5",
    14.0: "48.5", 15.0: "49.5",
}

# Standard Women's US -> EU table (US W = US M + 1.5).
US_WOMEN_TO_EU: dict[float, str] = {
    5.0: "35.5", 5.5: "36", 6.0: "36.5", 6.5: "37.5", 7.0: "38",
    7.5: "38.5", 8.0: "39", 8.5: "40", 9.0: "40.5", 9.5: "41",
    10.0: "42", 10.5: "42.5", 11.0: "43", 11.5: "44", 12.0: "44.5",
}

# adidas US Men's -> EU (1/3 and 2/3 scale).
ADIDAS_US_MEN_TO_EU: dict[float, str] = {
    4.0: "36", 4.5: "36 2/3", 5.0: "37 1/3", 5.5: "38", 6.0: "38 2/3",
    6.5: "39 1/3", 7.0: "40", 7.5: "40 2/3", 8.0: "41 1/3", 8.5: "42",
    9.0: "42 2/3", 9.5: "43 1/3", 10.0: "44", 10.5: "44 2/3",
    11.0: "45 1/3", 11.5: "46", 12.0: "46 2/3", 12.5: "47 1/3", 13.0: "48",
}

# UK -> EU table (Men's/Unisex footwear; standard Nike/NB/Asics/Salomon).
UK_TO_EU: dict[float, str] = {
    3.0: "35.5", 3.5: "36", 4.0: "36.5", 4.5: "37.5", 5.0: "38",
    5.5: "38.5", 6.0: "40", 6.5: "40.5", 7.0: "41", 7.5: "42",
    8.0: "42.5", 8.5: "43", 9.0: "44", 9.5: "44.5", 10.0: "45",
    10.5: "45.5", 11.0: "46", 11.5: "47", 12.0: "47.5", 13.0: "48.5",
}

ADIDAS_UK_TO_EU: dict[float, str] = {
    3.5: "36", 4.0: "36 2/3", 4.5: "37 1/3", 5.0: "38", 5.5: "38 2/3",
    6.0: "39 1/3", 6.5: "40", 7.0: "40 2/3", 7.5: "41 1/3", 8.0: "42",
    8.5: "42 2/3", 9.0: "43 1/3", 9.5: "44", 10.0: "44 2/3",
    10.5: "45 1/3", 11.0: "46", 11.5: "46 2/3", 12.0: "47 1/3",
}

# adidas US Women's -> EU (US W = US M + 1.0, NOT +1.5 like Nike!).
ADIDAS_US_WOMEN_TO_EU: dict[float, str] = {
    5.0: "36", 5.5: "36 2/3", 6.0: "37 1/3", 6.5: "38", 7.0: "38 2/3",
    7.5: "39 1/3", 8.0: "40", 8.5: "40 2/3", 9.0: "41 1/3", 9.5: "42",
    10.0: "42 2/3", 10.5: "43 1/3", 11.0: "44",
}

ADIDAS_JP_TO_EU: dict[float, str] = {
    22.0: "36", 22.5: "36 2/3", 23.0: "37 1/3", 23.5: "38", 24.0: "38 2/3",
    24.5: "39 1/3", 25.0: "40", 25.5: "40 2/3", 26.0: "41 1/3", 26.5: "42",
    27.0: "42 2/3", 27.5: "43 1/3", 28.0: "44", 28.5: "44 2/3", 29.0: "45 1/3",
    29.5: "46", 30.0: "46 2/3", 30.5: "47 1/3", 31.0: "48",
}

# New Balance Men's / Unisex (UK = US M - 0.5; skips EU 41, 43.5, 46).
NB_US_MEN_TO_EU: dict[float, str] = {
    4.0: "36", 4.5: "37", 5.0: "37.5", 5.5: "38", 6.0: "38.5",
    6.5: "39.5", 7.0: "40", 7.5: "40.5", 8.0: "41.5", 8.5: "42",
    9.0: "42.5", 9.5: "43", 10.0: "44", 10.5: "44.5", 11.0: "45",
    11.5: "45.5", 12.0: "46.5", 12.5: "47", 13.0: "47.5", 14.0: "49",
}

NB_US_WOMEN_TO_EU: dict[float, str] = {
    5.0: "35", 5.5: "36", 6.0: "36.5", 6.5: "37", 7.0: "37.5",
    7.5: "38", 8.0: "39", 8.5: "40", 9.0: "40.5", 9.5: "41",
    10.0: "41.5", 10.5: "42.5", 11.0: "43",
}

NB_UK_TO_EU: dict[float, str] = {
    3.5: "36", 4.0: "37", 4.5: "37.5", 5.0: "38", 5.5: "38.5",
    6.0: "39.5", 6.5: "40", 7.0: "40.5", 7.5: "41.5", 8.0: "42",
    8.5: "42.5", 9.0: "43", 9.5: "44", 10.0: "44.5", 10.5: "45",
    11.0: "45.5", 11.5: "46.5", 12.0: "47", 12.5: "47.5", 13.5: "49",
}

NB_CM_TO_EU: dict[float, str] = {
    22.0: "36", 22.5: "37", 23.0: "37.5", 23.5: "38", 24.0: "38.5",
    24.5: "39.5", 25.0: "40", 25.5: "40.5", 26.0: "41.5", 26.5: "42",
    27.0: "42.5", 27.5: "43", 28.0: "44", 28.5: "44.5", 29.0: "45",
    29.5: "45.5", 30.0: "46.5", 30.5: "47", 31.0: "47.5", 32.0: "49",
}

# Asics Men's / Unisex (UK = US M - 1.0; skips EU 41, 43, 45.5 — US 9.5 = EU 43.5!).
ASICS_US_MEN_TO_EU: dict[float, str] = {
    4.0: "36", 4.5: "37", 5.0: "37.5", 5.5: "38", 6.0: "39",
    6.5: "39.5", 7.0: "40", 7.5: "40.5", 8.0: "41.5", 8.5: "42",
    9.0: "42.5", 9.5: "43.5", 10.0: "44", 10.5: "44.5", 11.0: "45",
    11.5: "46", 12.0: "46.5", 12.5: "47", 13.0: "48", 14.0: "49",
}

ASICS_US_WOMEN_TO_EU: dict[float, str] = {
    5.0: "35.5", 5.5: "36", 6.0: "37", 6.5: "37.5", 7.0: "38",
    7.5: "39", 8.0: "39.5", 8.5: "40", 9.0: "40.5", 9.5: "41.5",
    10.0: "42", 10.5: "42.5", 11.0: "43.5",
}

ASICS_UK_TO_EU: dict[float, str] = {
    3.0: "36", 3.5: "37", 4.0: "37.5", 4.5: "38", 5.0: "39",
    5.5: "39.5", 6.0: "40", 6.5: "40.5", 7.0: "41.5", 7.5: "42",
    8.0: "42.5", 8.5: "43.5", 9.0: "44", 9.5: "44.5", 10.0: "45",
    10.5: "46", 11.0: "46.5", 11.5: "47", 12.0: "48", 13.0: "49",
}

ASICS_CM_TO_EU: dict[float, str] = {
    22.5: "36", 23.0: "37", 23.5: "37.5", 24.0: "38", 24.5: "39",
    25.0: "39.5", 25.5: "40.5", 26.0: "41.5", 26.5: "42", 27.0: "42.5",
    27.5: "43.5", 28.0: "44", 28.5: "45", 29.0: "46", 29.5: "46.5",
    30.0: "47", 30.5: "48", 31.0: "49",
}

# Salomon Men's / Women's (French 1/3 & 2/3 scale; UK = US M - 0.5; WMNS = MENS + 1.0 US).
SALOMON_US_MEN_TO_EU: dict[float, str] = dict(ADIDAS_US_MEN_TO_EU)
SALOMON_US_WOMEN_TO_EU: dict[float, str] = dict(ADIDAS_US_WOMEN_TO_EU)
SALOMON_UK_TO_EU: dict[float, str] = dict(ADIDAS_UK_TO_EU)
SALOMON_CM_TO_EU: dict[float, str] = dict(ADIDAS_JP_TO_EU)

# CM (Mondo / JP / 10) -> EU table (Nike / Jordan default).
CM_TO_EU: dict[float, str] = {
    22.5: "36", 23.0: "36.5", 23.5: "37.5", 24.0: "38", 24.5: "38.5",
    25.0: "40", 25.5: "40.5", 26.0: "41", 26.5: "42", 27.0: "42.5",
    27.5: "43", 28.0: "44", 28.5: "44.5", 29.0: "45", 29.5: "45.5",
    30.0: "46", 30.5: "47", 31.0: "47.5", 32.0: "48.5",
}

_BRAND_TABLES: dict[str, dict[str, dict[float, str]]] = {
    "nike": {
        "us_men": US_MEN_TO_EU,
        "us_women": US_WOMEN_TO_EU,
        "uk": UK_TO_EU,
        "cm": CM_TO_EU,
    },
    "adidas": {
        "us_men": ADIDAS_US_MEN_TO_EU,
        "us_women": ADIDAS_US_WOMEN_TO_EU,
        "uk": ADIDAS_UK_TO_EU,
        "cm": ADIDAS_JP_TO_EU,
    },
    "new_balance": {
        "us_men": NB_US_MEN_TO_EU,
        "us_women": NB_US_WOMEN_TO_EU,
        "uk": NB_UK_TO_EU,
        "cm": NB_CM_TO_EU,
    },
    "asics": {
        "us_men": ASICS_US_MEN_TO_EU,
        "us_women": ASICS_US_WOMEN_TO_EU,
        "uk": ASICS_UK_TO_EU,
        "cm": ASICS_CM_TO_EU,
    },
    "salomon": {
        "us_men": SALOMON_US_MEN_TO_EU,
        "us_women": SALOMON_US_WOMEN_TO_EU,
        "uk": SALOMON_UK_TO_EU,
        "cm": SALOMON_CM_TO_EU,
    },
}


def canonical_sizing_brand(brand: str = "") -> str:
    """Resolve brand name to one of the 5 sizing tables (nike/jordan, adidas, new_balance, asics, salomon)."""
    b = (brand or "").replace("\x00", "").strip().lower()
    if b in ("adidas", "adidas originals") or "adidas" in b or "yeezy" in b:
        return "adidas"
    if b in ("new balance", "new_balance", "nb") or "new balance" in b:
        return "new_balance"
    if b == "asics" or "asics" in b:
        return "asics"
    if b == "salomon" or "salomon" in b:
        return "salomon"
    return "nike"


DEFAULT_HOT_FOOTWEAR_EU = frozenset({
    "41", "41 1/3", "41.5", "42", "42.5", "42 2/3",
    "43", "43 1/3", "43.5", "44", "44.5", "44 2/3", "45", "45 1/3",
})
DEFAULT_HOT_APPAREL = frozenset({"M", "L", "XL"})

APPAREL_ORDER = ("XXS", "2XS", "XS", "S", "M", "L", "XL", "XXL", "2XL", "3XL")
_APPAREL_SET = frozenset(APPAREL_ORDER)

# Kids / GS / TD / PS / Infant / Junior detection (both EN and PL).
_KIDS_TITLE_RE = re.compile(
    r"(?<![A-Za-z0-9ąćęłńóśźż])(?:"
    r"gs|td|ps|bg|bp|bt|cb|child(?:ren)?|infant|toddler|preschool|pre[\s-]*school|"
    r"grade\s*school|big\s*kids?|little\s*kids?|younger\s*kids?|older\s*kids?|"
    r"kids?|youth|junior|jr\.?|dzieci[eę]c\w*|m[łl]odzie[żz]ow\w*|ch[łl]opi[eę]c\w*|"
    r"dziewcz[eę]c\w*|niemowl[eę]c\w*|dla\s+dzieci"
    r")(?![A-Za-z0-9ąćęłńóśźż])",
    re.I,
)
_KIDS_SIZE_TOKEN_RE = re.compile(r"^(?:\d{1,2}(?:[.,]5)?\s*[YC]|(?:EU\s*)?(?:1[6-9]|2\d|3[0-5])(?:\.5)?)$", re.I)

# Fake / Replica / Box-only / Damaged red flags for PL resale platforms.
_FAKE_RE = re.compile(
    r"(?<![A-Za-z0-9ąćęłńóśźż])(?:"
    r"replik[aiąeę]?|replicas?|fake|fejk\w*|podr[oó]b\w*|nieoryginaln\w*|"
    r"1\s*[:/]\s*1|1to1|best\s*batch|top\s*batch|ljr\s*batch|gx\s*batch|pk\s*batch|"
    r"vt\s*batch|m\s*batch|pandabuy|hagobuy|cnfans|sugargoo|wegobuy|dhgate|"
    r"ua\s*quality|unauthorized|mirror\s*quality|aa+\s*quality|"
    r"(?:tylko|samo|same)\s+pude[łl]k\w*|box\s+only|empty\s+box|puste\s+pude[łl]k\w*|"
    r"zamiennik|inspirowan\w*|a['’]?la\b"
    r")(?![A-Za-z0-9ąćęłńóśźż])",
    re.I,
)

_USED_RE = re.compile(
    r"(?<![A-Za-z0-9ąćęłńóśźż])(?:"
    r"u[żz]ywan\w*|used|pre[\s-]*owned|worn|second[\s-]*hand|noszon\w*|"
    r"raz\s+za[łl]o[żz]on\w*|kilka\s+razy|stan\s+(?:dobry|bardzo\s+dobry|bdb|db|zadowalaj\w*|widoczny)|"
    r"z\s+wad[aą]|uszkodzon\w*|defekt|do\s+czyszczenia|do\s+od[śs]wie[żz]enia|delikatne\s+[śs]lady"
    r")(?![A-Za-z0-9ąćęłńóśźż])",
    re.I,
)

_NEW_NO_TAG_RE = re.compile(r"now[ea]\s+bez\s+met|new\s+without\s+tag|bez\s+metek|bez\s+pude[łl]ka|no\s+box", re.I)
_NEW_TAG_RE = re.compile(r"now[ea]\s+z\s+met|new\s+with\s+tag|deadstock|\bds\b|ds\s+og\s+all|\bnowe\b|\bnowy\b|\bnew\b", re.I)


def _fmt_eu_float(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.1f}".rstrip("0").rstrip(".")


def _nearest_lookup(table: dict[float, str], val: float) -> str:
    if val in table:
        return table[val]
    # Round to nearest 0.5 step if within 0.26 tolerance
    half = round(val * 2.0) / 2.0
    if abs(half - val) <= 0.26 and half in table:
        return table[half]
    return ""


def normalize_size_to_eu(
    raw_size: str,
    *,
    gender: str = "u",
    brand: str = "",
    category: str = "footwear",
) -> str:
    """Normalize a single size token (EU, US, UK, CM, JP, Shopify multi-label, apparel) to EU."""
    if raw_size is None or isinstance(raw_size, bool):
        return ""
    s = str(raw_size).replace("\x00", "").lstrip("\ufeff").strip()
    if not s:
        return ""
    # Normalize Unicode fraction glyphs early so fractional EU guards work uniformly.
    s = s.replace("⅓", " 1/3").replace("⅔", " 2/3").replace("½", ".5")
    s = re.sub(r"\s+", " ", s).strip()

    # Handle Shopify style "42 / Black / White" or "Black / L"
    if " / " in s or "/" in s:
        parts = [p.strip() for p in re.split(r"\s*/\s*", s) if p.strip()]
        # Keep fractional sizes like "42 2/3" and "EU 38 2/3" intact!
        if not re.match(r"^(?:(?:EU|EUR|FR)\s*)?\d{2}\s+[12]/3$", s, re.I):
            for p in parts:
                if re.search(r"^(?:EU|EUR|US|UK|CM|JP|M|W|FR|IT)?\s*\d|^(?:XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$", p, re.I):
                    s = p
                    break

    # Handle multi-region comma label: "US9.0,EU42.5,UK8.0" -> prefer explicit EU
    m_eu = re.search(r"(?:EU|EUR|FR)\s*[:=]?\s*(\d{2}(?:[.,]\d)?(?:\s+[12]/3)?)", s, re.I)
    if m_eu:
        tok = m_eu.group(1).replace(",", ".").strip()
        if " " in tok:
            return re.sub(r"\s+", " ", tok)
        val = float(tok)
        if 16.0 <= val <= 52.0:
            return _fmt_eu_float(val)

    # Check apparel tokens
    s_up = s.upper().strip()
    if s_up in _APPAREL_SET:
        return s_up
    m_app = re.match(r"^(?:EU|INT|SIZE)?\s*(XXS|2XS|XS|S|M|L|XL|XXL|2XL|3XL)$", s_up)
    if m_app:
        return m_app.group(1)

    if category == "apparel":
        m_w = re.match(r"^(W\d{2}(?:/L\d{2})?)$", s_up)
        if m_w:
            return m_w.group(1)

    brand_key = canonical_sizing_brand(brand)
    tables = _BRAND_TABLES[brand_key]
    is_women = (gender or "").strip().lower() in ("w", "f", "women", "female", "wmns", "kobiety", "damskie")

    # Fractional EU without prefix (e.g. "42 2/3", "43 1/3", "42⅔")
    m_frac = re.match(r"^(?:(?:EU|EUR|FR)\s*)?(\d{2})\s*([12]/3)$", s, re.I)
    if m_frac:
        return f"{m_frac.group(1)} {m_frac.group(2)}"

    # Explicit US Women's ("US W 8.5", "W 8.5", "US8.5W")
    m_usw = re.search(r"(?:US\s*W|W\s*US|US\s*(\d{1,2}(?:[.,]\d)?)\s*W|^W\s*(\d{1,2}(?:[.,]\d)?)$)", s, re.I)
    if m_usw:
        num_s = m_usw.group(1) or m_usw.group(2)
        if not num_s:
            m_n = re.search(r"(\d{1,2}(?:[.,]\d)?)", s)
            num_s = m_n.group(1) if m_n else ""
        if num_s:
            eu = _nearest_lookup(tables["us_women"], float(num_s.replace(",", ".")))
            if eu:
                return eu

    # Explicit US size ("US 9.5", "9.5 US", "US9", "M 9.5")
    m_us = re.search(r"(?:(?:US|M)\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)|(\d{1,2}(?:[.,]\d)?)\s*US\b)", s, re.I)
    if m_us:
        val = float((m_us.group(1) or m_us.group(2)).replace(",", "."))
        if is_women and not re.search(r"\bM\s*\d", s, re.I):
            eu = _nearest_lookup(tables["us_women"], val)
        else:
            eu = _nearest_lookup(tables["us_men"], val)
        if eu:
            return eu

    # Explicit UK size ("UK 8.5", "8.5 UK")
    m_uk = re.search(r"(?:UK\s*[:=]?\s*(\d{1,2}(?:[.,]\d)?)|(\d{1,2}(?:[.,]\d)?)\s*UK\b)", s, re.I)
    if m_uk:
        val = float((m_uk.group(1) or m_uk.group(2)).replace(",", "."))
        eu = _nearest_lookup(tables["uk"], val)
        if eu:
            return eu

    # Explicit CM or JP/mm size ("27.5 CM", "CM 27.5", "JP 275", "275 mm")
    m_cm = re.search(r"(?:CM\s*[:=]?\s*(\d{2}(?:[.,]\d)?)|(\d{2}(?:[.,]\d)?)\s*CM\b)", s, re.I)
    if m_cm:
        val = float((m_cm.group(1) or m_cm.group(2)).replace(",", "."))
        eu = _nearest_lookup(tables["cm"], val)
        if eu:
            return eu

    m_jp = re.search(r"(?:JP\s*[:=]?\s*(\d{3})|(\d{3})\s*(?:JP|MM)\b)", s, re.I)
    if m_jp:
        mm = float(m_jp.group(1) or m_jp.group(2))
        eu = _nearest_lookup(tables["cm"], mm / 10.0)
        if eu:
            return eu

    # Plain numeric footwear size
    m_plain = re.match(r"^(\d{1,2}(?:[.,]\d)?)$", s)
    if m_plain:
        val = float(m_plain.group(1).replace(",", "."))
        if 34.0 <= val <= 50.0:
            return _fmt_eu_float(val)
        if 3.5 <= val <= 15.0:
            # Bare US size (common in EU/US feeds without prefix)
            table = tables["us_women"] if is_women else tables["us_men"]
            eu = _nearest_lookup(table, val)
            if eu:
                return eu

    return ""


def _size_sort_key(tok: str) -> tuple[int, float, str]:
    if tok in _APPAREL_SET:
        return (1, float(APPAREL_ORDER.index(tok)), tok)
    m = re.match(r"^(\d{2})(?:\.(\d)|\s+([12])/3)?$", tok)
    if m:
        base = float(m.group(1))
        if m.group(2):
            base += float(f"0.{m.group(2)}")
        elif m.group(3):
            base += int(m.group(3)) / 3.0
        return (0, base, tok)
    return (2, 0.0, tok)


def normalize_sizes_list(
    raw_sizes: Iterable[str] | None,
    *,
    gender: str = "u",
    brand: str = "",
    category: str = "footwear",
) -> list[str]:
    if not raw_sizes:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_sizes:
        norm = normalize_size_to_eu(str(item), gender=gender, brand=brand, category=category)
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    out.sort(key=_size_sort_key)
    return out


def extract_hot_sizes(
    sizes_eu: Iterable[str] | None,
    *,
    hot_footwear: Iterable[str] | None = None,
    hot_apparel: Iterable[str] | None = None,
    category: str = "footwear",
) -> list[str]:
    if not sizes_eu:
        return []
    allowed = set(hot_apparel or DEFAULT_HOT_APPAREL) if category == "apparel" else set(hot_footwear or DEFAULT_HOT_FOOTWEAR_EU)
    return [s for s in sizes_eu if s in allowed]


def is_kids_or_youth(title: str, url: str = "", raw_sizes: Iterable[str] | None = None) -> tuple[bool, str]:
    """Detect kids/GS/TD/PS/Junior footwear or apparel so adult resell feeds stay clean."""
    t = f"{title or ''} {url.split('?')[0] if url else ''}"
    m = _KIDS_TITLE_RE.search(t)
    if m:
        return True, f"kids_keyword:{m.group(0).strip().lower()}"
    if raw_sizes:
        tokens = [str(s).strip() for s in raw_sizes if str(s).strip()]
        if tokens and all(_KIDS_SIZE_TOKEN_RE.match(tok) for tok in tokens):
            return True, "kids_sizes_only"
    return False, ""


def detect_condition_and_authenticity(
    title: str,
    description: str = "",
    condition_raw: str = "",
    *,
    is_resale: bool = False,
) -> tuple[str, bool, str]:
    """Return (normalized_condition, is_suspicious_fake, reason)."""
    blob = f"{title or ''} {description or ''}"
    cond_blob = f"{condition_raw or ''} {blob}"

    mf = _FAKE_RE.search(blob)
    if mf:
        return "rejected_fake", True, f"fake_flag:{mf.group(0).strip().lower()}"

    if not is_resale:
        return "new", False, ""

    c_raw = (condition_raw or "").strip().lower()
    if c_raw in ("new_with_tags", "nowe z metką", "nowy z metką", "nowe z metkami"):
        if _USED_RE.search(blob):
            return "used", False, "used_in_text"
        return "new_with_tags", False, ""
    if c_raw in ("new_without_tags", "nowe bez metki", "nowy bez metki"):
        if _USED_RE.search(blob):
            return "used", False, "used_in_text"
        return "new_without_tags", False, ""
    if c_raw in ("used", "używane", "używany", "bardzo dobry", "dobry", "zadowalający", "very good", "good"):
        return "used", False, f"condition:{c_raw}"

    if _USED_RE.search(cond_blob):
        return "used", False, "used_keyword"
    if _NEW_NO_TAG_RE.search(cond_blob):
        return "new_without_tags", False, ""
    if _NEW_TAG_RE.search(cond_blob) or c_raw in ("new", "nowe", "nowy"):
        return "new_with_tags", False, ""
    return "unknown", False, ""

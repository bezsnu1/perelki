"""Normalizacja tekstu i dopasowanie słów kluczowych (warianty pisowni, bez polskich znaków)."""
import re
import unicodedata

_PL = str.maketrans({"ł": "l", "Ł": "l"})


def norm(s):
    """Małe litery, bez diakrytyków, każdy ciąg znaków niealfanumerycznych → pojedyncza spacja."""
    s = unicodedata.normalize("NFKD", str(s or "").lower().translate(_PL))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tokens(kw):
    return re.findall(r"[a-z]+|\d+", norm(kw))


def kw_regex(kw):
    """Dokładne słowo kluczowe modelu. „g502”, „g 502”, „g-502” to ten sam wzorzec; „g502x” też pasuje do „g502”
    (po liczbie nie może stać cyfra, po wyrazie litera)."""
    toks = _tokens(kw)
    if not toks:
        return None
    end = r"(?!\d)" if toks[-1].isdigit() else r"(?![a-z])"
    return re.compile(r"(?<![a-z0-9])" + r"\s*".join(re.escape(t) for t in toks) + end)


def stem_regex(stem):
    """Rdzeń słowa (odmiany): „uszkodzon” pasuje do „uszkodzony/uszkodzona”. Początek musi być granicą wyrazu."""
    n = norm(stem)
    if not n:
        return None
    return re.compile(r"(?<![a-z0-9])" + r"\s+".join(re.escape(t) for t in n.split()))


def compile_stems(stems):
    return [r for r in (stem_regex(s) for s in stems) if r]


def strip_negations(ntext, negations):
    """Usuwa frazy typu „bez uszkodzeń”, „nie podróbka” (znormalizowany tekst), żeby nie wyzwalały wykluczeń."""
    for n in negations:
        nn = norm(n)
        if nn:
            ntext = re.sub(r"(?<![a-z0-9])" + r"\s+".join(map(re.escape, nn.split())), " ", ntext)
    return ntext


def first_match(regexes, ntext):
    for rx in regexes:
        m = rx.search(ntext)
        if m:
            return m
    return None

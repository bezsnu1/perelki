"""Whitelista modeli: dopasowanie tytułu oferty do modelu, wykluczenia, stan (nowy/używany), naprawialność."""
from .text import compile_stems, first_match, kw_regex, norm, strip_negations


class Catalog:
    """Skompilowana whitelista z config.json → electronics. Cała logika wykluczeń pochodzi z configu."""

    def __init__(self, ecfg):
        self.cfg = ecfg
        self.models = []
        for m in ecfg["models"]:
            self.models.append({
                "m": m,
                "kw": [(norm(k), kw_regex(k)) for k in m["keywords"] if kw_regex(k)],
                "excl": compile_stems(m.get("exclude", [])),
                "must": [compile_stems(g) for g in m.get("must_have", [])],
                "issues": [(i, compile_stems(i["keywords"])) for i in (m.get("repair") or {}).get("issues", [])],
            })
        self.by_id = {x["m"]["id"]: x["m"] for x in self.models}
        c = ecfg["condition"]
        self.new_status = tuple(norm(p) for p in c["new_status_prefixes"])
        self.new_kw = compile_stems(c["new_keywords"])
        self.used_kw = compile_stems(c["used_keywords"])
        self.hard = compile_stems(ecfg["exclude_hard"])
        self.damaged = compile_stems(ecfg["exclude_damaged"])
        self.accessories = compile_stems(ecfg["exclude_accessories"])
        self.negations = ecfg["negation_phrases"]
        self.acc_target = compile_stems(["do", "dla", "for", "pasuje", "kompatybiln", "na"])

    # ------------------------------------------------------------------ model
    def match(self, title):
        """(model, dopasowane_słowo) albo None. Wygrywa najdłuższe dopasowane słowo kluczowe."""
        nt = norm(title)
        best = None
        for x in self.models:
            if x["excl"] and first_match(x["excl"], nt):
                continue
            if any(not first_match(g, nt) for g in x["must"]):
                continue
            for text, rx in x["kw"]:
                m = rx.search(nt)
                if m and (best is None or len(text) > len(best[1])):
                    best = (x["m"], text, m.start())
        return (best[0], best[1]) if best else None

    # ------------------------------------------------------------------ wykluczenia
    def classify_text(self, title, desc=""):
        """Flagi z tytułu i opisu: fake (twarde wykluczenie), damaged, accessory, issues (naprawialne objawy)."""
        nt = strip_negations(norm(title), self.negations)
        nd = strip_negations(norm(desc), self.negations)
        both = nt + " | " + nd
        return {
            "fake": bool(first_match(self.hard, both)),
            "damaged": bool(first_match(self.damaged, both)),
            "accessory": self._is_accessory(nt),
            "nt": nt, "nd": nd,
        }

    def _is_accessory(self, nt):
        """Akcesorium = słowo-akcesorium jest PRZED nazwą modelu albo zaraz po nim stoi „do/dla/for”
        („Sony XM4 + etui” jest ok, „Etui do Sony XM4” nie)."""
        for rx in self.accessories:
            for m in rx.finditer(nt):
                found = self.match(nt)
                if not found:
                    return True
                pos = min((kx.search(nt).start() for t, kx in self._kws_of(found[0]) if kx.search(nt)), default=len(nt))
                if m.start() < pos:
                    return True
                tail = nt[m.end():].split()
                if tail and tail[0] in ("do", "dla", "for", "pasuje", "kompatybilny", "kompatybilne"):
                    return True
        return False

    def _kws_of(self, model):
        for x in self.models:
            if x["m"] is model:
                return x["kw"]
        return []

    def repair_issue(self, model, nt, nd=""):
        """Naprawialny objaw modelu (dryf, klikający przycisk, brak nauszników…) albo None."""
        for x in self.models:
            if x["m"] is model:
                for issue, rxs in x["issues"]:
                    if first_match(rxs, nt) or first_match(rxs, nd):
                        return issue
        return None

    # ------------------------------------------------------------------ stan
    def condition(self, cond_raw, nt, nd=""):
        """'new' | 'used' | 'unknown'. Słowa „używany” w tytule/opisie mają pierwszeństwo nad polem źródła."""
        text = nt + " | " + nd
        if first_match(self.used_kw, text):
            return "used"
        if cond_raw:
            n = norm(cond_raw)
            return "new" if n.startswith(self.new_status) else "used"
        if first_match(self.new_kw, text):
            return "new"
        return "unknown"

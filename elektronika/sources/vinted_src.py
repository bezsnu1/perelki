"""Vinted – używa istniejącej klasy scanner.Vinted (sesja z ciasteczkami, licznik błędów) + uprzejmego GET-a."""
import scanner
from ..http import Polite, SourceError
from .base import make_offer, to_float


class VintedSource:
    name = "vinted"

    def __init__(self, scfg, http: Polite, vstate):
        self.cfg, self.http = scfg, http
        # reużycie sesji i inicjalizacji ciasteczek z głównego skanera
        self.v = scanner.Vinted({"vinted_domain": scfg["domain"]}, vstate)
        self.v.s.headers.update(http.s.headers)

    def fetch(self, model):
        if not self.v._init():
            raise SourceError(f"Vinted: strona główna odpowiada {self.v.stats.get('last')}")
        r = self.http.get(f"https://{self.cfg['domain']}/api/v2/catalog/items",
                          params={"search_text": model["query"], "order": "newest_first",
                                  "per_page": self.cfg["per_page"], "page": 1, "currency": "PLN"},
                          headers={"Accept": "application/json"}, session=self.v.s,
                          robots=self.cfg.get("respect_robots"))
        try:
            items = r.json().get("items", [])
        except ValueError as exc:
            raise SourceError("Vinted: odpowiedź nie jest JSON-em") from exc
        return [o for o in (self.parse(it) for it in items) if o]

    def parse(self, it):
        p = it.get("price")
        price = to_float(p)
        cur = (p.get("currency_code") if isinstance(p, dict) else it.get("currency")) or "PLN"
        if price is None or price <= 0 or cur != "PLN" or not it.get("id"):
            return None
        u = it.get("user") or {}
        rep = u.get("feedback_reputation")
        rating = round(float(rep) * 5, 1) if isinstance(rep, (int, float)) else None
        photo = it.get("photo") or {}
        return make_offer(
            "vinted", it["id"], it.get("title"), price,
            it.get("url") or f"https://{self.cfg['domain']}/items/{it['id']}",
            desc=it.get("description", ""), image=photo.get("full_size_url") or photo.get("url"),
            city=None, shipping="wysyłka Vinted", condition_raw=it.get("status"),
            seller={"name": u.get("login"), "rating": rating,
                    "reviews": u.get("feedback_count") if isinstance(u.get("feedback_count"), int) else None})

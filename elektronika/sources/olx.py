"""OLX – frontendowe API wyszukiwarki (JSON, bez logowania). Nieoficjalne: format może się zmienić,
a robots.txt/regulamin może je zabraniać – wtedy źródło zostaje wyłączone, a raport dzienny ostrzega.
(Oficjalne API OLX dotyczy tylko zarządzania własnymi ogłoszeniami.)"""
from ..http import Polite, SourceError
from .base import make_offer, to_float


class Olx:
    name = "olx"

    def __init__(self, scfg, http: Polite, vstate=None):
        self.cfg, self.http = scfg, http

    def fetch(self, model):
        r = self.http.get(f"{self.cfg['base_url']}/api/v1/offers/",
                          params={"offset": 0, "limit": self.cfg["limit"], "query": model["query"],
                                  "sort_by": "created_at:desc"},
                          headers={"Accept": "application/json"}, robots=self.cfg.get("respect_robots"))
        try:
            data = r.json().get("data", [])
        except ValueError as exc:
            raise SourceError("OLX: odpowiedź nie jest JSON-em") from exc
        return [o for o in (self.parse(d) for d in data) if o]

    def parse(self, d):
        params = {p.get("key"): p for p in d.get("params", []) if isinstance(p, dict)}
        pv = (params.get("price") or {}).get("value") or {}
        price = to_float(pv.get("value"))
        if price is None or price <= 0 or (pv.get("currency") or "PLN") != "PLN" or not d.get("id"):
            return None
        sv = (params.get("state") or {}).get("value") or {}
        loc = d.get("location") or {}
        photos = d.get("photos") or []
        img = photos[0].get("link", "").replace("{width}", "800").replace("{height}", "600") if photos else None
        delivery = ((d.get("delivery") or {}).get("rock") or {}).get("active")
        u = d.get("user") or {}
        return make_offer(
            "olx", d["id"], d.get("title"), price, d.get("url"), desc=d.get("description", ""),
            image=img, city=(loc.get("city") or {}).get("name"),
            shipping="OLX Dostawa" if delivery else "odbiór osobisty",
            condition_raw=sv.get("key") or sv.get("label"), seller={"name": u.get("name"), "rating": None, "reviews": None})

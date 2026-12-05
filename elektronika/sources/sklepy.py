"""Sklepy internetowe (Shopify /products.json) – skan raz na `shops.interval_min` minut, wiele stron równolegle.

Domeny z candidates_elektronika_pl.txt / _eu.txt są testowane raz (czy mają /products.json); sklepy, które go nie mają
albo blokują, są pomijane i ponawiane dopiero po `retest_days`. Oferta ze sklepu = nowy produkt z ceną katalogową;
trafia do tego samego potoku co oferty z giełd, ale NIE wchodzi do próbki wyceny (wycenia ją rynek)."""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scanner
from ..http import Blocked, Polite, SourceError
from .base import make_offer

SOURCE = {"pl": "sklep_pl", "eu": "sklep_eu"}


def region_of(domain, file_region):
    return "pl" if domain.endswith(".pl") else file_region


class ShopScanner:
    def __init__(self, scfg, hcfg, maincfg, root, polite_factory=None):
        self.cfg, self.maincfg, self.root = scfg, maincfg, Path(root)
        h = dict(hcfg, delay_min_s=scfg["delay_min_s"], delay_max_s=scfg["delay_max_s"], respect_robots=scfg["respect_robots"])
        self.polite = polite_factory or (lambda: Polite(h))

    def candidates(self):
        out = {}
        for reg, fname in self.cfg["candidates_files"].items():
            path = self.root / fname
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    d = line.strip().lower()
                    if d and not d.startswith("#"):
                        out.setdefault(d, region_of(d, reg))
        return out

    def currency(self, domain, region):
        if region == "pl":
            return "PLN"
        return scanner.fix_currency({"domain": domain, "currency": scanner.guess_currency(domain)}, self.maincfg)["currency"]

    # ------------------------------------------------------------------ odkrywanie
    def _probe(self, domain):
        try:
            r = self.polite().get(f"https://{domain}/products.json", params={"limit": 1})
            return bool(r.json().get("products")), None
        except Blocked as exc:
            return False, f"blokada: {exc}"
        except (SourceError, ValueError, AttributeError) as exc:
            return False, f"brak /products.json ({exc})"

    def discover(self, state, ts):
        info, cands = state["shopinfo"], self.candidates()
        retest = self.cfg["retest_days"] * 86400
        todo = [d for d in cands if d not in info or (not info[d]["ok"] and ts - info[d]["tested"] > retest)]
        found = []
        with ThreadPoolExecutor(max_workers=self.cfg["workers"]) as ex:
            results = list(ex.map(lambda d: (d, self._probe(d)), todo[:self.cfg["discover_per_run"]]))
        for d, (ok, why) in results:
            info[d] = {"ok": ok, "why": why, "region": cands[d], "tested": ts, "fails": 0, "last_try": 0, "count": 0}
            if ok:
                found.append(d)
        for d in list(info):                                   # domena usunięta z listy → przestajemy ją skanować
            if d not in cands:
                del info[d]
        return found

    # ------------------------------------------------------------------ skan
    def _fetch_all(self, domain):
        p, products = self.polite(), []
        for page in range(1, self.cfg["max_pages"] + 1):
            items = p.get(f"https://{domain}/products.json", params={"limit": 250, "page": page}).json().get("products", [])
            products += items
            if len(items) < 250:
                break
        return products

    def _work(self, domain):
        try:
            return domain, self._fetch_all(domain), None
        except (Blocked, SourceError, ValueError, AttributeError) as exc:
            return domain, None, str(exc)

    def scan(self, state, ts, rates):
        """[oferta, …] ze wszystkich działających sklepów + statystyki w state['shopstat']."""
        info = state["shopinfo"]
        active = [d for d, i in info.items() if i["ok"]
                  and not (i["fails"] >= self.cfg["fails_before_cooldown"] and ts - i["last_try"] < self.cfg["fail_cooldown_h"] * 3600)]
        with ThreadPoolExecutor(max_workers=self.cfg["workers"]) as ex:
            results = list(ex.map(self._work, active))
        offers, failed, products_n = [], [], 0
        for domain, products, err in results:
            i = info[domain]
            i["last_try"] = ts
            if products is None:
                i["fails"] += 1
                i["why"] = err
                failed.append(domain)
                continue
            i["fails"], i["count"] = 0, len(products)
            products_n += len(products)
            cur = self.currency(domain, i["region"])
            if cur in self.maincfg["non_eu_currencies"] or cur not in rates:
                continue
            offers += [o for o in (self.to_offer(p, domain, i["region"], rates[cur]) for p in products) if o]
        state["shopstat"] = {"total": len(info), "working": sum(1 for i in info.values() if i["ok"]),
                             "scanned": len(active) - len(failed), "failed": failed, "products": products_n, "ts": ts}
        return offers

    def to_offer(self, p, domain, region, rate):
        prices = []
        for v in p.get("variants", []):
            try:
                if v.get("available") and float(v["price"]) > 0:
                    prices.append(float(v["price"]))
            except (TypeError, ValueError, KeyError):
                continue
        if not prices or not p.get("id"):
            return None
        price = min(prices) * rate
        if price > self.cfg["max_price_pln"]:                  # tanie wczesne odcięcie (modele mają własne max_buy_pln)
            return None
        title, vendor = str(p.get("title", "")), str(p.get("vendor", ""))
        tags = p.get("tags") or []
        desc = " ".join([str(p.get("product_type", "")), tags if isinstance(tags, str) else " ".join(map(str, tags))])
        img = (p.get("images") or [{}])[0].get("src") if p.get("images") else None
        return make_offer(SOURCE[region], f"{domain}:{p['id']}", title if vendor.lower() in title.lower() else f"{vendor} {title}",
                          round(price, 2), f"https://{domain}/products/{p.get('handle')}", desc=desc, image=img,
                          city=domain, shipping="sklep PL" if region == "pl" else "sklep UE", condition_raw="nowy")

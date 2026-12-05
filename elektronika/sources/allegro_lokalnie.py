"""Allegro Lokalnie – brak oficjalnego API, więc czytamy publiczną stronę wyników (HTML).
Parser jest „best effort” (JSON-LD, potem karty ofert) i NIE był testowany na żywo. Strona może stosować
ochronę przed botami – wtedy dostaniemy 403/429, źródło zostanie pominięte, a raport dzienny ostrzeże."""
import html
import json
import re
from urllib.parse import quote

from ..http import Polite
from .base import make_offer, to_float

LD_RE = re.compile(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', re.S | re.I)
CARD_RE = re.compile(r'<a[^>]+href="(?P<href>/oferta/[^"#?]+)[^"]*"[^>]*>(?P<body>.*?)</a>', re.S | re.I)
PRICE_RE = re.compile(r'(\d[\d\s\xa0]*(?:[.,]\d{1,2})?)\s*zł', re.I)


class AllegroLokalnie:
    name = "allegro_lokalnie"

    def __init__(self, scfg, http: Polite, vstate=None):
        self.cfg, self.http = scfg, http

    def fetch(self, model):
        r = self.http.get(f"{self.cfg['base_url']}/oferty/q/{quote(model['query'])}",
                          params={"sort": "startingTime-desc"}, headers={"Accept": "text/html"},
                          robots=self.cfg.get("respect_robots"))
        return self.parse_html(r.text)

    def parse_html(self, text):
        out = []
        for blob in LD_RE.findall(text):
            try:
                js = json.loads(blob)
            except ValueError:
                continue
            for node in (js if isinstance(js, list) else [js]):
                for el in (node.get("itemListElement") or []) if isinstance(node, dict) else []:
                    item = el.get("item", el) if isinstance(el, dict) else {}
                    off = item.get("offers") or {}
                    price = to_float(off.get("price") if isinstance(off, dict) else None)
                    url = item.get("url")
                    if price and url and item.get("name"):
                        img = item.get("image")
                        out.append(make_offer("allegro_lokalnie", url.rstrip("/").rsplit("-", 1)[-1], item["name"], price,
                                              url, desc=item.get("description", ""),
                                              image=img[0] if isinstance(img, list) and img else img,
                                              shipping=None, condition_raw=None))
        if out:
            return out
        for m in CARD_RE.finditer(text):                 # awaryjnie: karty ofert z tekstem i ceną
            body = m.group("body")
            pm = PRICE_RE.search(body)
            title = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<img[^>]*>", "", body)))
            title = re.sub(PRICE_RE, " ", re.sub(r"\s+", " ", title)).strip()
            price = to_float(pm.group(1).replace("\xa0", "")) if pm else None
            if not (price and title):
                continue
            img = re.search(r'<img[^>]+src="([^"]+)"', body)
            href = m.group("href")
            out.append(make_offer("allegro_lokalnie", href.rstrip("/").rsplit("-", 1)[-1], title, price,
                                  self.cfg["base_url"] + href, image=img.group(1) if img else None))
        return out

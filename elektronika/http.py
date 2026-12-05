"""Uprzejme pobieranie: losowe opóźnienia, backoff przy 429/403/503, robots.txt, wykrywanie blokady źródła.

Niczego nie omijamy: gdy źródło odpowiada 403/429 mimo ponowień albo robots.txt zabrania ścieżki, zgłaszamy
`Blocked` i źródło jest pomijane (ostrzeżenie trafia do raportu dziennego)."""
import random
import time
import urllib.robotparser
from urllib.parse import urlsplit

import requests


class Blocked(Exception):
    """Źródło blokuje zapytania (403/429/robots.txt) – nie ponawiamy w tym przebiegu."""


class SourceError(Exception):
    """Błąd techniczny źródła (timeout, nie-JSON, 5xx)."""


class Polite:
    def __init__(self, hcfg, session=None, sleep=time.sleep, uniform=random.uniform):
        self.cfg, self.sleep, self.uniform = hcfg, sleep, uniform
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": hcfg["user_agent"], "Accept-Language": hcfg["accept_language"]})
        self._robots = {}
        self.requests = 0

    def pause(self):
        self.sleep(self.uniform(self.cfg["delay_min_s"], self.cfg["delay_max_s"]))

    def allowed(self, url, robots=None):
        """Czy robots.txt (User-agent: *) pozwala na ten adres. Nie da się go pobrać → zakładamy, że tak.
        robots=None → ustawienie globalne http.respect_robots; True/False → nadpisanie per źródło."""
        if not (self.cfg["respect_robots"] if robots is None else robots):
            return True
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.s.get(base + "/robots.txt", timeout=self.cfg["timeout_s"])
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                else:
                    rp.parse([])                      # brak robots.txt (404 itp.) = brak ograniczeń
            except requests.RequestException:
                rp.parse([])
            self._robots[base] = rp
        return rp.can_fetch("*", url)

    def get(self, url, params=None, headers=None, session=None, robots=None):
        """GET z opóźnieniem i backoffem. Zwraca Response (200) albo rzuca Blocked / SourceError."""
        s = session or self.s
        if not self.allowed(url, robots):
            raise Blocked("robots.txt zabrania tej ścieżki")
        last = None
        for attempt in range(self.cfg["max_retries"] + 1):
            self.pause()
            self.requests += 1
            try:
                r = s.get(url, params=params, headers=headers, timeout=self.cfg["timeout_s"])
            except requests.RequestException as exc:
                last = f"połączenie: {exc.__class__.__name__}"
                if attempt < self.cfg["max_retries"]:
                    self.sleep(self.backoff(attempt))
                    continue
                raise SourceError(last)
            if r.status_code == 200:
                return r
            last = r.status_code
            if r.status_code in (401, 403, 429, 503):
                if attempt < self.cfg["max_retries"]:
                    self.sleep(self.backoff(attempt, r.headers.get("Retry-After")))
                    continue
                raise Blocked(f"HTTP {r.status_code}")
            raise SourceError(f"HTTP {r.status_code}")
        raise SourceError(str(last))

    def backoff(self, attempt, retry_after=None):
        try:
            if retry_after:
                return min(float(retry_after), self.cfg["backoff_max_s"])
        except (TypeError, ValueError):
            pass
        return min(self.cfg["backoff_base_s"] * (2 ** attempt), self.cfg["backoff_max_s"]) * self.uniform(0.8, 1.3)

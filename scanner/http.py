"""HTTP na stdlib (urllib) z naglowkami Chrome.

Celowo bez httpx: to samo podejscie przeszlo test lokalny u Oskara
(9.12.2026) i z chmury - Vinted katalog 200, PickSport 200, 8a.pl lokalnie 200.
curl-cffi jest uzywane automatycznie, JESLI jest zainstalowane (lepszy TLS
dla Vinted); jesli nie, urllib wystarcza.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
}
JSON_HEADERS = dict(HEADERS, Accept="application/json")


def fetch(url: str, timeout: float = 20.0, accept_json: bool = False) -> tuple[int | str, str]:
    """Zwraca (status, tresc). Status to int albo opis bledu (str).
    Przy 401/403/429 nie ponawiamy - to blokada, trzeba cooldown."""
    # Opcjonalnie curl-cffi (lepsza impersonacja Chrome dla Vinted).
    try:
        from curl_cffi import requests as creq  # type: ignore
        try:
            r = creq.get(url, headers=JSON_HEADERS if accept_json else HEADERS,
                         impersonate="chrome", timeout=timeout)
            return r.status_code, r.text
        except Exception:
            pass  # spadamy do urllib
    except ImportError:
        pass
    req = urllib.request.Request(url, headers=JSON_HEADERS if accept_json else HEADERS)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
        return e.code, body
    except Exception as e:  # timeout, DNS, zerwane polaczenie
        return f"ERR: {e}", ""


def is_blocked(status) -> bool:
    return status in (401, 403, 429)

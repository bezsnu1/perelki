"""HTTP na stdlib (urllib) z naglowkami Chrome.

Celowo bez httpx: to samo podejscie przeszlo test lokalny u Oskara
(9.12.2026) i z chmury - Vinted katalog 200, PickSport 200, 8a.pl lokalnie 200.
curl-cffi jest uzywane automatycznie, JESLI jest zainstalowane (lepszy TLS
dla Vinted); jesli nie, urllib wystarcza.

Poprawki 12.2026: kompresja gzip (strony sklepow 3-8x mniejsze = szybszy
skan), kodowanie znakow z naglowka, jedna ponowna proba po bledzie sieci
albo 5xx (chwilowe padniecie sklepu nie wylacza go z calego przebiegu),
zamykanie odpowiedzi z bledem (bez ResourceWarning).
"""
from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.request
import zlib

CHROME_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
}
JSON_HEADERS = dict(HEADERS, Accept="application/json")
RETRY_DELAY = 2.0


def _decode(raw: bytes, encoding: str | None, charset: str | None) -> str:
    enc = (encoding or "").lower()
    try:
        if enc == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            try:
                raw = zlib.decompress(raw)
            except zlib.error:
                raw = zlib.decompress(raw, -zlib.MAX_WBITS)
    except (OSError, EOFError, zlib.error):
        pass  # uszkodzona kompresja - oddaj to, co jest
    try:
        return raw.decode(charset or "utf-8", errors="ignore")
    except LookupError:
        return raw.decode("utf-8", errors="ignore")


def _fetch_once(url: str, timeout: float, accept_json: bool) -> tuple[int | str, str]:
    req = urllib.request.Request(url, headers=JSON_HEADERS if accept_json else HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, _decode(raw, resp.headers.get("Content-Encoding"),
                                        resp.headers.get_content_charset())
    except urllib.error.HTTPError as e:
        try:
            body = _decode(e.read(), e.headers.get("Content-Encoding") if e.headers else None,
                           e.headers.get_content_charset() if e.headers else None)
        except Exception:
            body = ""
        finally:
            e.close()
        return e.code, body
    except Exception as e:  # timeout, DNS, zerwane polaczenie
        return f"ERR: {type(e).__name__}: {e}"[:200], ""


def fetch(url: str, timeout: float = 20.0, accept_json: bool = False,
          retries: int = 1) -> tuple[int | str, str]:
    """Zwraca (status, tresc). Status to int albo opis bledu (str).
    Przy 401/403/429 nie ponawiamy - to blokada, trzeba cooldown.
    Blad sieci / 5xx: jedna ponowna proba po 2 s."""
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
    status, body = _fetch_once(url, timeout, accept_json)
    for _ in range(max(0, retries)):
        if isinstance(status, int) and status < 500:
            break
        time.sleep(RETRY_DELAY)
        status, body = _fetch_once(url, timeout, accept_json)
    return status, body


def is_blocked(status) -> bool:
    return status in (401, 403, 429)

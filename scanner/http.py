"""Szybki klient HTTP na stdlib + opcjonalne curl-cffi z polaczeniami Keep-Alive.

Optymalizacje pod duza skale (200+ zrodel):
- Reuzycie sesji TLS/Keep-Alive per watek dla curl-cffi (brak powtarzania pelnego
  TLS handshake przy paginacji sklepow i kolejnych zapytaniach do Vinted).
- Szybkie przerywanie bledow trwalych (401/403/404/410/429 oraz bledy DNS/SSL nie
  traca czasu na powtorne odpytywanie).
- Kompresja gzip/deflate, poprawne kodowanie znakow, brak wyciekow gniazd.
"""
from __future__ import annotations

import gzip
import threading
import time
import urllib.error
import urllib.request
import zlib

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}
JSON_HEADERS = dict(HEADERS, Accept="application/json")
RETRY_DELAY = 1.2

_TLS_LOCAL = threading.local()
_HAS_CURL_CFFI: bool | None = None


def _get_curl_session():
    global _HAS_CURL_CFFI
    if _HAS_CURL_CFFI is False:
        return None
    sess = getattr(_TLS_LOCAL, "curl_session", None)
    if sess is not None:
        return sess
    try:
        from curl_cffi import requests as creq  # type: ignore
        _HAS_CURL_CFFI = True
        sess = creq.Session(impersonate="chrome")
        _TLS_LOCAL.curl_session = sess
        return sess
    except Exception:
        _HAS_CURL_CFFI = False
        return None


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
        pass
    try:
        return raw.decode(charset or "utf-8", errors="ignore")
    except LookupError:
        return raw.decode("utf-8", errors="ignore")


def _fetch_once(url: str, timeout: float, accept_json: bool) -> tuple[int | str, str]:
    req = urllib.request.Request(url, headers=JSON_HEADERS if accept_json else HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, _decode(
                raw, resp.headers.get("Content-Encoding"), resp.headers.get_content_charset()
            )
    except urllib.error.HTTPError as e:
        try:
            body = _decode(
                e.read(),
                e.headers.get("Content-Encoding") if e.headers else None,
                e.headers.get_content_charset() if e.headers else None,
            )
        except Exception:
            body = ""
        finally:
            e.close()
        return e.code, body
    except Exception as e:
        return f"ERR: {type(e).__name__}: {e}"[:200], ""


def _is_permanent_net_error(status) -> bool:
    if not isinstance(status, str):
        return False
    low = status.lower()
    return any(
        tok in low
        for tok in (
            "getaddrinfo failed",
            "name or service not known",
            "nodename nor servname",
            "no address associated",
            "certificate_verify_failed",
            "ssl",
        )
    )


def fetch(
    url: str, timeout: float = 14.0, accept_json: bool = False, retries: int = 1
) -> tuple[int | str, str]:
    """Zwraca (status, tresc). Status to int albo opis bledu (str).
    Przy 4xx (w tym 401/403/404/429) oraz trwalych bledach DNS/SSL nie ponawiamy.
    Chwilowy blad sieci / 5xx: jedna szybka ponowna proba."""
    sess = _get_curl_session()
    if sess is not None:
        try:
            r = sess.get(
                url,
                headers=JSON_HEADERS if accept_json else HEADERS,
                timeout=timeout,
            )
            if r.status_code < 500 or retries <= 0:
                return r.status_code, r.text
        except Exception:
            pass  # spadamy do stdlib urllib

    status, body = _fetch_once(url, timeout, accept_json)
    for _ in range(max(0, retries)):
        if isinstance(status, int) and status < 500:
            break
        if _is_permanent_net_error(status):
            break
        time.sleep(RETRY_DELAY)
        status, body = _fetch_once(url, timeout, accept_json)
    return status, body


def is_blocked(status) -> bool:
    return status in (401, 403, 429)

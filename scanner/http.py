"""Szybki klient HTTP na stdlib + opcjonalne curl-cffi z polaczeniami Keep-Alive
oraz opcjonalnym trwalym cache warunkowym (ETag / Last-Modified -> 304 + fresh_ttl).

Optymalizacje pod duza skale (200+ zrodel):
- Reuzycie sesji TLS/Keep-Alive per watek dla curl-cffi (brak powtarzania pelnego
  TLS handshake przy paginacji sklepow i kolejnych zapytaniach do Vinted).
- Warunkowy cache HTTP (If-None-Match / If-Modified-Since): niezmienione strony
  zwracaja lekkie 304 Not Modified bez pobierania calego HTML/JSON.
- Opcjonalny fresh_ttl dla rzadko zmienianych zasobow (/cart.js, podstrony produktow).
- Szybkie przerywanie bledow trwalych (401/403/404/410/429 oraz bledy DNS/SSL nie
  traca czasu na powtorne odpytywanie).
"""
from __future__ import annotations

import gzip
import math
from email.utils import parsedate_to_datetime
import http.client
import os
import sqlite3
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import deque

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": CHROME_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}
JSON_HEADERS = dict(HEADERS, Accept="application/json")
RETRY_DELAY = 1.0

_TLS_LOCAL = threading.local()
_HAS_CURL_CFFI: bool | None = None

_CACHE_LOCK = threading.Lock()
_CACHE_CONN: sqlite3.Connection | None = None
_CACHE_PATH: str | None = None
_CACHE_STATS = {"requests": 0, "fresh_hits": 0, "revalidated_304": 0}


def configure_cache(db_path: str | None) -> None:
    """Wlacza (lub wylacza przy None) trwaly cache HTTP (SQLite WAL)."""
    global _CACHE_CONN, _CACHE_PATH
    with _CACHE_LOCK:
        if _CACHE_CONN is not None:
            try:
                _CACHE_CONN.close()
            except Exception:
                pass
            _CACHE_CONN = None
        _CACHE_PATH = db_path
        if not db_path:
            return
        try:
            parent = os.path.dirname(os.path.abspath(db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            conn = sqlite3.connect(db_path, timeout=10.0, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS http_cache (
                    url TEXT PRIMARY KEY,
                    etag TEXT,
                    last_modified TEXT,
                    body_z BLOB,
                    ts REAL
                )"""
            )
            cutoff = time.time() - 7 * 86400
            conn.execute("DELETE FROM http_cache WHERE ts < ?", (cutoff,))
            conn.commit()
            _CACHE_CONN = conn
        except Exception:
            _CACHE_CONN = None


def reset_cache_stats() -> None:
    with _CACHE_LOCK:
        _CACHE_STATS["requests"] = 0
        _CACHE_STATS["fresh_hits"] = 0
        _CACHE_STATS["revalidated_304"] = 0


def cache_stats() -> dict[str, int]:
    with _CACHE_LOCK:
        return dict(_CACHE_STATS)


def _cache_get(url: str) -> tuple[str, str, str, float] | None:
    with _CACHE_LOCK:
        if _CACHE_CONN is None:
            return None
        try:
            row = _CACHE_CONN.execute(
                "SELECT etag, last_modified, body_z, ts FROM http_cache WHERE url=?",
                (url,),
            ).fetchone()
        except Exception:
            return None
    if not row:
        return None
    etag, lm, body_z, ts = row
    try:
        body = zlib.decompress(body_z).decode("utf-8", errors="ignore") if body_z else ""
    except Exception:
        return None
    return etag or "", lm or "", body, float(ts or 0.0)


def _cache_put(url: str, etag: str, lm: str, body: str) -> None:
    if not body:
        return
    try:
        body_z = zlib.compress(body.encode("utf-8", errors="ignore"), level=4)
    except Exception:
        return
    now = time.time()
    with _CACHE_LOCK:
        if _CACHE_CONN is None:
            return
        try:
            _CACHE_CONN.execute(
                "INSERT OR REPLACE INTO http_cache (url, etag, last_modified, body_z, ts) VALUES (?,?,?,?,?)",
                (url, etag or "", lm or "", body_z, now),
            )
            _CACHE_CONN.commit()
        except Exception:
            pass


def _cache_touch(url: str) -> None:
    now = time.time()
    with _CACHE_LOCK:
        if _CACHE_CONN is None:
            return
        try:
            _CACHE_CONN.execute("UPDATE http_cache SET ts=? WHERE url=?", (now, url))
            _CACHE_CONN.commit()
        except Exception:
            pass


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


_SSL_CTX = ssl.create_default_context()

# SportSpar i SportRabat maja wspolny serwer i razem pozwalaja na 100 stron w 60 s z jednego adresu,
# a potem odmawiaja (429) przez 10 minut. Zostajemy wyraznie ponizej, liczac listy i strony produktow.
_SHARED_SERVER = {"sportspar.de": "sportspar", "sportrabat.pl": "sportspar"}
PER_MINUTE = 60
_TURNS: dict[str, deque] = {}
_TURNS_LOCK = threading.Lock()
_REFUSALS: dict[str, tuple[int, int]] = {}


def _record_refusal(url, status, retry_after=None):
    if status not in (401, 403, 429):
        return
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    now = time.time()
    until = math.ceil(now + (60 if status == 429 else 3600))
    if retry_after:
        raw = str(retry_after).strip()
        try:
            requested = now + int(raw) if raw.isdecimal() else parsedate_to_datetime(raw).timestamp()
            until = max(until, math.ceil(requested))
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    with _TURNS_LOCK:
        if until > _REFUSALS.get(host, (0, 0))[1]:
            _REFUSALS[host] = (status, until)


def refusal(url):
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    with _TURNS_LOCK:
        status, until = _REFUSALS.get(host, (0, 0))
        return (status, until) if until > time.time() else (0, 0)


def _wait_turn(url: str) -> None:
    """Czeka, az w ostatniej minucie bedzie wolne miejsce na kolejna strone z tego serwera."""
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    server = _SHARED_SERVER.get(host)
    if server is None:
        return
    while True:
        with _TURNS_LOCK:
            turns, now = _TURNS.setdefault(server, deque()), time.monotonic()
            while turns and now - turns[0] >= 60:
                turns.popleft()
            if len(turns) < PER_MINUTE:
                turns.append(now)
                return
            wait = 60 - (now - turns[0])
        time.sleep(max(wait, 0.05))


def _get_pool() -> dict[tuple[str, int], http.client.HTTPSConnection]:
    pool = getattr(_TLS_LOCAL, "https_pool", None)
    if pool is None:
        pool = {}
        _TLS_LOCAL.https_pool = pool
    return pool


def _fetch_keepalive(
    url: str, timeout: float, accept_json: bool, extra_headers: dict[str, str] | None = None
) -> tuple[int | str, str, dict[str, str]] | None:
    """Szybkie polaczenie HTTPS Keep-Alive per watek (stdlib, bez zewnetrznych bibliotek).
    Zwraca None gdy trzeba spasc do urllib (np. proxy lub non-HTTPS)."""
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or os.environ.get("ALL_PROXY"):
        return None
    hdrs = dict(JSON_HEADERS if accept_json else HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    pool = _get_pool()
    cur_url = url
    for _ in range(5):
        u = urllib.parse.urlsplit(cur_url)
        if u.scheme != "https" or not u.hostname:
            return None
        port = u.port or 443
        key = (u.hostname.lower(), port)
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        resp = None
        for attempt in range(2):
            conn = pool.get(key)
            if conn is None:
                conn = http.client.HTTPSConnection(u.hostname, port, timeout=timeout, context=_SSL_CTX)
                pool[key] = conn
            else:
                conn.timeout = timeout
            try:
                conn.request("GET", path, headers=hdrs)
                resp = conn.getresponse()
                break
            except (http.client.HTTPException, OSError, BrokenPipeError, ConnectionResetError):
                try:
                    conn.close()
                except Exception:
                    pass
                pool.pop(key, None)
                if attempt == 1:
                    return None
        if resp is None:
            return None
        status = resp.status
        if status in (301, 302, 303, 307, 308):
            loc = resp.getheader("Location")
            resp.read()
            if not loc:
                return status, "", {}
            cur_url = urllib.parse.urljoin(cur_url, loc)
            continue
        raw = resp.read()
        if (resp.getheader("Connection") or "").lower() == "close":
            try:
                pool.pop(key, None).close()
            except Exception:
                pass
        if status == 304:
            return 304, "", {}
        ct = resp.getheader("Content-Type") or ""
        cs = None
        if "charset=" in ct.lower():
            cs = ct.lower().split("charset=", 1)[1].split(";", 1)[0].strip().strip('"')
        resp_hdrs = {
            "retry-after": resp.getheader("Retry-After") or "",
            "etag": resp.getheader("ETag") or "",
            "last-modified": resp.getheader("Last-Modified") or "",
        }
        return status, _decode(raw, resp.getheader("Content-Encoding"), cs), resp_hdrs
    return None


def _fetch_once(
    url: str, timeout: float, accept_json: bool, extra_headers: dict[str, str] | None = None
) -> tuple[int | str, str, dict[str, str]]:
    ka = _fetch_keepalive(url, timeout, accept_json, extra_headers)
    if ka is not None:
        return ka
    hdrs = dict(JSON_HEADERS if accept_json else HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            resp_hdrs = {
                "etag": resp.headers.get("ETag") or "",
                "last-modified": resp.headers.get("Last-Modified") or "",
            }
            return resp.status, _decode(
                raw, resp.headers.get("Content-Encoding"), resp.headers.get_content_charset()
            ), resp_hdrs
    except urllib.error.HTTPError as e:
        if e.code == 304:
            e.close()
            return 304, "", {}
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
        return e.code, body, {"retry-after": e.headers.get("Retry-After", "") if e.headers else ""}
    except Exception as e:
        return f"ERR: {type(e).__name__}: {e}"[:200], "", {}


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
    url: str,
    timeout: float = 14.0,
    accept_json: bool = False,
    retries: int = 1,
    fresh_ttl: float = 0.0,
    use_cache: bool = True,
) -> tuple[int | str, str]:
    """Zwraca (status, tresc). Status to int albo opis bledu (str).
    Przy 4xx (w tym 401/403/404/429) oraz trwalych bledach DNS/SSL nie ponawiamy.
    Gdy wlaczony cache HTTP:
    - jesli fresh_ttl > 0 i wpis w cache jest swiezy -> zwraca (200, body) bez sieci;
    - jesli mamy ETag lub Last-Modified -> wysyla zadanie warunkowe i przy 304
      zwraca (200, cached_body) bez pobierania calej strony."""
    if "vinted.pl/catalog" in (url or ""):
        use_cache = False
    cached = _cache_get(url) if use_cache else None
    if cached is not None:
        c_etag, c_lm, c_body, c_ts = cached
        if fresh_ttl > 0 and c_body and (time.time() - c_ts) <= fresh_ttl:
            with _CACHE_LOCK:
                _CACHE_STATS["fresh_hits"] += 1
            return 200, c_body
    else:
        c_etag, c_lm, c_body = "", "", ""

    cond_headers: dict[str, str] = {}
    if cached is not None and c_body:
        if c_etag:
            cond_headers["If-None-Match"] = c_etag
        if c_lm:
            cond_headers["If-Modified-Since"] = c_lm

    with _CACHE_LOCK:
        _CACHE_STATS["requests"] += 1

    _wait_turn(url)
    blocked, _ = refusal(url)
    if blocked:
        return blocked, ""
    sess = _get_curl_session()
    if sess is not None:
        try:
            hdrs = dict(JSON_HEADERS if accept_json else HEADERS)
            if cond_headers:
                hdrs.update(cond_headers)
            r = sess.get(url, headers=hdrs, timeout=timeout)
            if r.status_code in (401, 403, 429):
                _record_refusal(url, r.status_code, r.headers.get("Retry-After"))
                return r.status_code, ""
            if r.status_code == 304 and c_body:
                with _CACHE_LOCK:
                    _CACHE_STATS["revalidated_304"] += 1
                _cache_touch(url)
                return 200, c_body
            if r.status_code == 200 and use_cache:
                r_etag = r.headers.get("etag") or r.headers.get("ETag") or ""
                r_lm = r.headers.get("last-modified") or r.headers.get("Last-Modified") or ""
                if fresh_ttl > 0 or r_etag or r_lm:
                    _cache_put(url, r_etag, r_lm, r.text)
            if r.status_code < 500 or retries <= 0:
                return r.status_code, r.text
        except Exception:
            pass  # spadamy do stdlib urllib

    status, body, resp_hdrs = _fetch_once(url, timeout, accept_json, cond_headers or None)
    for _ in range(max(0, retries)):
        if isinstance(status, int) and status < 500:
            break
        if _is_permanent_net_error(status):
            break
        time.sleep(RETRY_DELAY)
        status, body, resp_hdrs = _fetch_once(url, timeout, accept_json, cond_headers or None)

    if status in (401, 403, 429):
        _record_refusal(url, status, resp_hdrs.get("retry-after"))
    if status == 304 and c_body:
        with _CACHE_LOCK:
            _CACHE_STATS["revalidated_304"] += 1
        _cache_touch(url)
        return 200, c_body
    if status == 200 and use_cache and body:
        r_etag = resp_hdrs.get("etag", "")
        r_lm = resp_hdrs.get("last-modified", "")
        if fresh_ttl > 0 or r_etag or r_lm:
            _cache_put(url, r_etag, r_lm, body)
    return status, body


def is_blocked(status) -> bool:
    return status in (401, 403, 429)

"""Rate-limited HTTP client with header rotation, exponential retry/backoff, and testable transport."""
from __future__ import annotations

import gzip
import random
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlparse

USER_AGENTS: tuple[str, ...] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64; rv:134.0) Gecko/20100101 Firefox/134.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
)

ACCEPT_LANGUAGES: tuple[str, ...] = (
    "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
    "pl-PL,pl;q=0.95,en;q=0.8",
    "en-GB,en;q=0.9,pl-PL;q=0.8,pl;q=0.7",
)

RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
BLOCKED_MARKERS = (
    "cf-challenge",
    "just a moment...",
    "attention required! | cloudflare",
    "access denied",
    "px-captcha",
    "datadome",
    "perimeterx",
)


@dataclass
class FetchResult:
    url: str
    status: int
    text: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    latency_ms: int = 0
    error_type: str = "none"  # none | http_403 | http_429 | timeout | http_5xx | network_error | blocked
    error_message: str = ""
    retries: int = 0
    blocked: bool = False

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.blocked and self.error_type == "none"


TransportFn = Callable[[str, dict[str, str], float], FetchResult]


class RateLimitedHttpClient:
    """Per-domain rate-limited HTTP client with header rotation & retry/backoff."""

    def __init__(
        self,
        *,
        default_rate_limit_ms: int = 900,
        timeout_sec: float = 18.0,
        max_retries: int = 3,
        backoff_base_sec: float = 0.8,
        transport: TransportFn | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.default_rate_limit_ms = max(0, int(default_rate_limit_ms))
        self.timeout_sec = float(timeout_sec)
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = float(backoff_base_sec)
        self._transport = transport or self._urllib_transport
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._last_domain_ts: dict[str, float] = {}
        self._ua_idx = 0

    def rotated_headers(self, extra_headers: dict[str, str] | None = None, accept_json: bool = False) -> dict[str, str]:
        ua = USER_AGENTS[self._ua_idx % len(USER_AGENTS)]
        lang = ACCEPT_LANGUAGES[self._ua_idx % len(ACCEPT_LANGUAGES)]
        self._ua_idx += 1
        headers = {
            "User-Agent": ua,
            "Accept": "application/json, text/plain, */*" if accept_json else "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": lang,
            "Accept-Encoding": "gzip",
            "Cache-Control": "no-cache",
            "Sec-Fetch-Dest": "empty" if accept_json else "document",
            "Sec-Fetch-Mode": "cors" if accept_json else "navigate",
            "Sec-Fetch-Site": "same-origin" if accept_json else "none",
            "Upgrade-Insecure-Requests": "1",
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _wait_rate_limit(self, url: str, rate_limit_ms: int | None) -> None:
        interval_ms = self.default_rate_limit_ms if rate_limit_ms is None else max(0, int(rate_limit_ms))
        if interval_ms <= 0:
            return
        domain = (urlparse(url).hostname or "").lower()
        now = self._clock()
        last = self._last_domain_ts.get(domain)
        if last is not None:
            wait = (interval_ms / 1000.0) - (now - last)
            if wait > 0:
                self._sleep(wait)
        self._last_domain_ts[domain] = self._clock()

    def _urllib_transport(self, url: str, headers: dict[str, str], timeout_sec: float) -> FetchResult:
        req = urllib.request.Request(url, headers=headers, method="GET")
        t0 = self._clock()
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                raw = resp.read()
                if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                    try:
                        raw = gzip.decompress(raw)
                    except OSError:
                        pass
                text = raw.decode("utf-8", errors="replace")
                latency_ms = int((self._clock() - t0) * 1000)
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return FetchResult(url=url, status=int(resp.status), text=text, headers=hdrs, latency_ms=latency_ms)
        except urllib.error.HTTPError as exc:
            latency_ms = int((self._clock() - t0) * 1000)
            hdrs = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            body = ""
            try:
                raw = exc.read()
                if hdrs.get("content-encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                body = raw.decode("utf-8", errors="replace")
            except Exception:
                pass
            err_type = f"http_{exc.code}" if exc.code in (403, 429) else ("http_5xx" if exc.code >= 500 else f"http_{exc.code}")
            return FetchResult(
                url=url,
                status=int(exc.code),
                text=body,
                headers=hdrs,
                latency_ms=latency_ms,
                error_type=err_type,
                error_message=str(exc),
                blocked=exc.code == 403,
            )
        except (TimeoutError, socket.timeout) as exc:
            latency_ms = int((self._clock() - t0) * 1000)
            return FetchResult(url=url, status=0, latency_ms=latency_ms, error_type="timeout", error_message=str(exc))
        except Exception as exc:
            latency_ms = int((self._clock() - t0) * 1000)
            is_to = "timed out" in str(exc).lower()
            return FetchResult(
                url=url,
                status=0,
                latency_ms=latency_ms,
                error_type="timeout" if is_to else "network_error",
                error_message=str(exc),
            )

    @staticmethod
    def _detect_bot_block(res: FetchResult) -> FetchResult:
        if res.status == 403:
            res.blocked = True
            res.error_type = "http_403"
            return res
        if res.status == 200 and res.text and len(res.text) < 40000:
            low = res.text.lower()
            if any(marker in low for marker in BLOCKED_MARKERS) and "<script type=\"application/ld+json\"" not in low:
                res.blocked = True
                res.error_type = "http_403"
                res.error_message = "Anti-bot / Cloudflare challenge detected"
        return res

    def get(
        self,
        url: str,
        *,
        rate_limit_ms: int | None = None,
        extra_headers: dict[str, str] | None = None,
        accept_json: bool = False,
        timeout_sec: float | None = None,
    ) -> FetchResult:
        timeout = self.timeout_sec if timeout_sec is None else float(timeout_sec)
        last_res = FetchResult(url=url, status=0, error_type="network_error", error_message="No attempt executed")

        for attempt in range(self.max_retries + 1):
            self._wait_rate_limit(url, rate_limit_ms)
            headers = self.rotated_headers(extra_headers=extra_headers, accept_json=accept_json)
            res = self._transport(url, headers, timeout)
            res.retries = attempt
            res = self._detect_bot_block(res)
            last_res = res

            if res.ok:
                return res

            # Do not burn retries on hard 403 / 404
            if res.status in (400, 401, 403, 404) or res.blocked:
                return res

            should_retry = res.status in RETRYABLE_STATUSES or res.error_type in ("timeout", "network_error")
            if not should_retry or attempt >= self.max_retries:
                return res

            retry_after = res.headers.get("retry-after")
            delay = self.backoff_base_sec * (2 ** attempt) + random.uniform(0.0, 0.25)
            if retry_after:
                try:
                    delay = max(delay, min(float(retry_after), 30.0))
                except ValueError:
                    pass
            self._sleep(delay)

        return last_res

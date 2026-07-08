"""EdgarClient — the only path to SEC EDGAR (rate-limited, retried, cached).

CLAUDE.md hard rule: all sec.gov traffic goes through this client — never raw
httpx to sec.gov elsewhere. It enforces SEC fair-access limits (a real
User-Agent and ≤ N req/s), is resilient (retries transient 5xx / throttle
responses with backoff), and is frugal (an on-disk cache of immutable filing
responses, so re-runs and the idempotent backfill don't refetch).

Determinism seam: ``clock`` and ``sleep`` are injected (defaulting to real
monotonic time / ``asyncio.sleep``), so the rate limiter and the retry backoff
are fully testable with a fake clock and zero real waiting.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections import deque
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

# SEC throttles with 403 (not only 429) and returns 5xx during maintenance;
# these transient statuses are worth retrying. Other 4xx are the caller's fault
# and are never retried.
_RETRYABLE_STATUSES = frozenset({403, 429, 500, 502, 503, 504})


class RateLimiter:
    """Admits at most ``rps`` requests in any rolling 1-second window.

    A sliding-window limiter (equivalently a token bucket of capacity ``rps``
    refilled over a 1-second window): it permits up to ``rps`` requests to start
    within any second — matching SEC's "10 requests/second" limit exactly — and
    makes the next request wait until the oldest in-window request ages out.

    Why not simple min-spacing at ``1/rps``: that sits exactly on the limit, so
    with float accumulation ``rps + 1`` requests can fall inside a single rolling
    second (a hypothesis property test found this). Tracking the window directly
    caps any rolling second at ``rps`` robustly. Backfill requests are issued
    sequentially, so the burst allowance is never actually exercised there.
    """

    def __init__(
        self,
        rps: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if rps <= 0:
            raise ValueError("rps must be positive")
        self._rps = rps
        self._clock = clock
        self._sleep = sleep
        self._recent: deque[float] = deque()  # start times within the last second

    async def acquire(self) -> None:
        """Block until fewer than ``rps`` requests sit in the trailing second."""
        now = self._clock()
        # Drop request times that have aged out of the trailing 1-second window.
        while self._recent and self._recent[0] <= now - 1.0:
            self._recent.popleft()
        if len(self._recent) >= self._rps:
            # Window full: remove the oldest and wait until it turns a second old,
            # which frees exactly one slot. Popping here (rather than re-evicting
            # after the sleep) avoids a float-boundary loop where `now` lands a
            # hair short of the cutoff and the oldest is never dropped.
            oldest = self._recent.popleft()
            # max() guards the float edge where `oldest + 1.0 - now` rounds <= 0.
            await self._sleep(max(0.0, oldest + 1.0 - now))
            now = self._clock()
        self._recent.append(now)


class FileCache:
    """Content cache for immutable EDGAR responses, keyed by URL (sha256)."""

    def __init__(self, cache_dir: str | Path) -> None:
        self._dir = Path(cache_dir)

    def _path_for(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self._dir / f"{digest}.body"

    def get(self, url: str) -> bytes | None:
        path = self._path_for(url)
        return path.read_bytes() if path.exists() else None

    def set(self, url: str, body: bytes) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._path_for(url).write_bytes(body)


class EdgarClient:
    """Fetches EDGAR URLs through the rate limiter, retry loop, and cache."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        user_agent: str,
        cache: FileCache,
        max_rps: int = 10,
        max_retries: int = 3,
        backoff_base: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http
        self._user_agent = user_agent
        self._cache = cache
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._sleep = sleep
        self._limiter = RateLimiter(max_rps, clock=clock, sleep=sleep)

    async def get_bytes(self, url: str) -> bytes:
        """Return the response body for ``url``, from cache if present."""
        cached = self._cache.get(url)
        if cached is not None:
            return cached
        body = (await self._request_with_retry(url)).content
        self._cache.set(url, body)
        return body

    async def get_text(self, url: str) -> str:
        """Return the response body for ``url`` decoded as UTF-8."""
        return (await self.get_bytes(url)).decode("utf-8")

    async def _request_with_retry(self, url: str) -> httpx.Response:
        headers = {"User-Agent": self._user_agent, "Accept-Encoding": "gzip"}
        attempt = 0
        while True:
            await self._limiter.acquire()
            response = await self._http.get(url, headers=headers)
            if response.status_code < 400:
                return response
            if (
                response.status_code in _RETRYABLE_STATUSES
                and attempt < self._max_retries
            ):
                attempt += 1
                await self._sleep(self._backoff_base * 2 ** (attempt - 1))
                continue
            # Non-retryable client error, or retries exhausted: always raises.
            response.raise_for_status()

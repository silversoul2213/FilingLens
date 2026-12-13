"""EdgarClient — rate limiting, retry/backoff, on-disk cache, real User-Agent.

Fully offline: HTTP is mocked with respx; time is a `FakeClock` injected as the
single determinism seam (no real sleeping). The rate-limiter property test drives
the async `acquire()` synchronously — the fake `sleep` never truly suspends, so
`coro.send(None)` runs the coroutine to completion without an event loop, which
sidesteps the hypothesis↔asyncio interaction entirely.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from hypothesis import given
from hypothesis import settings as hyp_settings
from hypothesis import strategies as st

from ingestion.client import EdgarClient, FileCache, RateLimiter

_UA = "FilingLens test suite@example.com"
_URL = "https://data.sec.gov/probe.json"


class FakeClock:
    """Deterministic monotonic clock + async sleep that advances it, no real wait."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleep_calls = 0
        self.total_slept = 0.0

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    async def sleep(self, seconds: float) -> None:
        assert seconds >= 0.0
        self.sleep_calls += 1
        self.total_slept += seconds
        self.now += seconds


def _run(coro: Coroutine[Any, Any, Any]) -> Any:
    """Run a coroutine that never really suspends (fake sleep) to completion."""
    try:
        coro.send(None)
    except StopIteration as exc:
        return exc.value
    raise AssertionError("coroutine suspended — the fake sleep must not await")


def _make_client(
    http: httpx.AsyncClient, cache_dir: Path, clock: FakeClock, **kw: Any
) -> EdgarClient:
    return EdgarClient(
        http,
        user_agent=_UA,
        cache=FileCache(cache_dir),
        max_rps=10,
        clock=clock.time,
        sleep=clock.sleep,
        **kw,
    )


# --------------------------------------------------------------------------- #
# Rate limiter — the ≤10 rps guarantee.
# --------------------------------------------------------------------------- #


@hyp_settings(max_examples=200, derandomize=True)
@given(
    n=st.integers(min_value=1, max_value=40),
    gaps=st.lists(
        st.floats(min_value=0.0, max_value=0.5, allow_nan=False, allow_infinity=False),
        max_size=40,
    ),
)
def test_rate_limiter_never_exceeds_10_rps(n: int, gaps: list[float]) -> None:
    rps = 10
    clock = FakeClock()
    limiter = RateLimiter(rps, clock=clock.time, sleep=clock.sleep)

    grants: list[float] = []
    for i in range(n):
        if i < len(gaps):
            clock.advance(gaps[i])  # caller-side work before this request
        _run(limiter.acquire())
        grants.append(clock.time())

    # The invariant SEC enforces: no rolling 1-second window holds more than rps
    # request starts. (Checked at every grant, which is a valid window start.)
    for start in grants:
        in_window = sum(1 for t in grants if start <= t < start + 1.0)
        assert in_window <= rps


async def test_concurrent_callers_share_the_rolling_window() -> None:
    clock = FakeClock()

    async def sleep(seconds: float) -> None:
        wake_at = clock.time() + seconds
        await asyncio.sleep(0)  # allow other requests to arrive during this wait
        clock.now = max(clock.time(), wake_at)

    limiter = RateLimiter(2, clock=clock.time, sleep=sleep)

    async def request() -> float:
        await limiter.acquire()
        return clock.time()

    grants = await asyncio.gather(*(request() for _ in range(9)))
    for start in grants:
        assert sum(start <= grant < start + 1 for grant in grants) <= 2


def test_rate_limiter_rejects_rates_above_edgar_limit() -> None:
    with pytest.raises(ValueError):
        RateLimiter(11)


def test_rate_limiter_admits_a_full_second_burst_then_waits() -> None:
    rps = 10
    clock = FakeClock()
    limiter = RateLimiter(rps, clock=clock.time, sleep=clock.sleep)

    grants = []
    for _ in range(rps + 1):
        _run(limiter.acquire())
        grants.append(clock.time())

    # Token-bucket semantics: a full second's worth (rps) is admitted at once;
    # only the (rps+1)-th must wait for the window to roll over.
    assert grants[:rps] == [0.0] * rps
    assert clock.sleep_calls == 1
    assert grants[rps] >= 1.0 - 1e-9


def test_rate_limiter_rejects_nonpositive_rps() -> None:
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_rate_limiter_does_not_throttle_a_slow_caller() -> None:
    clock = FakeClock()
    limiter = RateLimiter(10, clock=clock.time, sleep=clock.sleep)

    for _ in range(5):
        _run(limiter.acquire())
        clock.advance(0.2)  # caller is slower than the 0.1s interval

    assert clock.sleep_calls == 0


# --------------------------------------------------------------------------- #
# HTTP behaviour — UA, retry, cache. respx mocks the network.
# --------------------------------------------------------------------------- #


async def test_client_sends_real_user_agent(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(return_value=httpx.Response(200, text="{}"))
        async with httpx.AsyncClient() as http:
            await _make_client(http, tmp_path, clock).get_text(_URL)

    assert route.calls.last.request.headers["User-Agent"] == _UA


async def test_client_retries_on_5xx_then_succeeds(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(503),
                httpx.Response(200, text="recovered"),
            ]
        )
        async with httpx.AsyncClient() as http:
            body = await _make_client(http, tmp_path, clock).get_text(_URL)

    assert body == "recovered"
    assert route.call_count == 3
    assert clock.sleep_calls >= 2  # backed off before each retry, via injected sleep


async def test_client_retries_on_403_throttle(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(
            side_effect=[httpx.Response(403), httpx.Response(200, text="ok")]
        )
        async with httpx.AsyncClient() as http:
            body = await _make_client(http, tmp_path, clock).get_text(_URL)

    assert body == "ok"
    assert route.call_count == 2


async def test_client_raises_after_exhausting_retries(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as http:
            client = _make_client(http, tmp_path, clock, max_retries=3)
            with pytest.raises(httpx.HTTPStatusError):
                await client.get_text(_URL)

    assert route.call_count == 4  # initial attempt + 3 retries


async def test_client_does_not_retry_on_404(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(return_value=httpx.Response(404))
        async with httpx.AsyncClient() as http:
            client = _make_client(http, tmp_path, clock)
            with pytest.raises(httpx.HTTPStatusError):
                await client.get_text(_URL)

    assert route.call_count == 1  # client errors are not retried


async def test_client_caches_body_on_disk(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        route = respx.get(_URL).mock(return_value=httpx.Response(200, text="cached!"))
        async with httpx.AsyncClient() as http:
            client = _make_client(http, tmp_path, clock)
            first = await client.get_text(_URL)
            second = await client.get_text(_URL)  # served from disk, no 2nd HTTP

    assert first == second == "cached!"
    assert route.call_count == 1
    assert any(tmp_path.iterdir())  # a cache file was written


async def test_refresh_http_failure_keeps_legacy_and_refreshed_bodies(
    tmp_path: Path,
) -> None:
    import hashlib

    root, facts = f"{_URL}/submissions", f"{_URL}/facts"
    legacy_path = tmp_path / (hashlib.sha256(root.encode()).hexdigest() + ".body")
    legacy_path.write_bytes(b"legacy")
    cache = FileCache(tmp_path)
    cache.set(facts, b"last good facts")

    with respx.mock:
        respx.get(root).mock(return_value=httpx.Response(200, text="new root"))
        respx.get(facts).mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as http:
            client = _make_client(http, tmp_path, FakeClock(), max_retries=0)
            with pytest.raises(httpx.HTTPStatusError), client.refresh_feeds() as feeds:
                assert await feeds.get_text(root) == "new root"
                await feeds.get_text(facts)
    assert cache.get(root) == b"legacy"
    assert cache.get(facts) == b"last good facts"


async def test_retry_applies_bounded_jitter_to_backoff(tmp_path: Path) -> None:
    clock = FakeClock()
    with respx.mock:
        respx.get(_URL).mock(
            side_effect=[httpx.Response(503), httpx.Response(503), httpx.Response(200)]
        )
        async with httpx.AsyncClient() as http:
            client = _make_client(http, tmp_path, clock, jitter=lambda: 0.5)
            await client.get_text(_URL)
    assert clock.total_slept == pytest.approx(3.375)

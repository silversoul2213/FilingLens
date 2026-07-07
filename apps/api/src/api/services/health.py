"""Health use-case: turn a DB probe into a domain health report.

The router maps ``HealthReport`` onto the HTTP response; this layer owns the
semantics (up→ok, down→degraded, unexpected→error) and is TOTAL — it never
raises, so ``/health`` can never escape into the error-envelope handler.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

HealthStatus = Literal["ok", "degraded", "error"]
DbState = Literal["up", "down"]


class DbHealthChecker(Protocol):
    """Seam: something that can report whether the DB is reachable."""

    async def ping(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class HealthReport:
    status: HealthStatus
    db: DbState


async def check_health(checker: DbHealthChecker) -> HealthReport:
    """Probe the DB and classify overall health. Never raises.

    up -> ok/up; clean down -> degraded/down; an unexpected failure of the check
    itself -> error/down. The total-catch keeps ``/health`` from ever escaping
    into the error-envelope handler (the web contract only accepts ``{status}``).
    """
    try:
        db_up = await checker.ping()
    except Exception:
        return HealthReport(status="error", db="down")
    if db_up:
        return HealthReport(status="ok", db="up")
    return HealthReport(status="degraded", db="down")

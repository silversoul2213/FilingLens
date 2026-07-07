"""``GET /health`` — reports process + DB health as HTTP 200 always.

Contract (consumed by the web HealthBadge): 200 with
``{"status": "ok"|"degraded"|"error", "db": "up"|"down"}``. This endpoint is
total: a down/erroring DB is reported in-body, never as a non-2xx.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.deps import get_db_checker
from api.services.health import DbHealthChecker, DbState, HealthStatus, check_health

router = APIRouter()


class HealthResponse(BaseModel):
    # Literals (not str) so OpenAPI emits enums and `make api-types` yields a TS
    # union matching the web zod schema.
    status: HealthStatus
    db: DbState


@router.get("/health", response_model=HealthResponse)
async def health(
    checker: Annotated[DbHealthChecker, Depends(get_db_checker)],
) -> HealthResponse:
    report = await check_health(checker)
    return HealthResponse(status=report.status, db=report.db)

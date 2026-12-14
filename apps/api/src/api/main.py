"""FastAPI application factory.

Use ``create_app()`` (and run via ``uvicorn --factory api.main:create_app``).
There is deliberately no module-level ``app = create_app()``: that would read
settings at import time and couple ``import api.main`` to ``DATABASE_URL``.
Settings are read only inside the lifespan.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.db import (
    build_engine,
    build_sync_engine,
    make_sessionmaker,
    make_sync_sessionmaker,
)
from api.errors import register_exception_handlers
from api.middleware import RequestIdMiddleware
from api.routers.ask import router as ask_router
from api.routers.calculate import router as calculate_router
from api.routers.health import router as health_router
from api.routers.risk import router as risk_router
from api.routers.sections import router as sections_router
from common.config import get_settings
from common.logging import configure_logging

# The web app fetches the API cross-origin from the browser (human dev server on
# :3000, e2e on :3100), so the API must echo ``Access-Control-Allow-Origin`` or the
# browser blocks the read and the health badge is stuck on "unreachable". Kept as a
# ``create_app`` default rather than read from ``Settings`` so the factory stays
# decoupled from the required ``DATABASE_URL`` (see the module docstring). Deploy
# origins go env-driven later (Phase 10), when a non-localhost origin first exists.
DEFAULT_DEV_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://localhost:3100",
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    # Same database, sync psycopg driver: the /ask retrieval pipeline is
    # synchronous by design and runs on worker threads (api/repos/retrieval.py).
    sync_engine = build_sync_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.sync_sessionmaker = make_sync_sessionmaker(sync_engine)
    try:
        yield
    finally:
        await engine.dispose()
        sync_engine.dispose()


def create_app(cors_origins: Sequence[str] = DEFAULT_DEV_ORIGINS) -> FastAPI:
    configure_logging()
    app = FastAPI(title="FilingLens API", lifespan=lifespan)
    app.add_middleware(RequestIdMiddleware)
    # Added after RequestIdMiddleware so CORS is the OUTERMOST middleware (Starlette
    # runs the last-added first): a preflight is answered before anything else sees it.
    # allow_credentials stays False — we send no cookies, and a credentialed "*" is
    # illegal — so the simple GET the badge makes just needs its origin echoed.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(ask_router)
    app.include_router(calculate_router)
    app.include_router(sections_router)
    app.include_router(risk_router)
    return app

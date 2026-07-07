"""FastAPI application factory.

Use ``create_app()`` (and run via ``uvicorn --factory api.main:create_app``).
There is deliberately no module-level ``app = create_app()``: that would read
settings at import time and couple ``import api.main`` to ``DATABASE_URL``.
Settings are read only inside the lifespan.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.db import build_engine, make_sessionmaker
from api.errors import register_exception_handlers
from api.middleware import RequestIdMiddleware
from api.routers.health import router as health_router
from common.config import get_settings
from common.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    app.state.sessionmaker = make_sessionmaker(engine)
    try:
        yield
    finally:
        await engine.dispose()


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(title="FilingLens API", lifespan=lifespan)
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app

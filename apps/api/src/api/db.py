"""Async database engine plumbing.

Engine/session *plumbing* only — no SQL lives here (that belongs in ``repos/``).
The engine is built once in the app lifespan and its session factory stored on
``app.state``; requests get it via the ``get_sessionmaker`` dependency.
"""

from typing import cast

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def build_engine(dsn: str) -> AsyncEngine:
    """Create a lazy async engine (no connection is opened until first query)."""
    return create_async_engine(dsn, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory bound to ``engine``."""
    return async_sessionmaker(engine, expire_on_commit=False)


def get_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    """FastAPI dependency: the app-scoped session factory built in the lifespan."""
    return cast("async_sessionmaker[AsyncSession]", request.app.state.sessionmaker)

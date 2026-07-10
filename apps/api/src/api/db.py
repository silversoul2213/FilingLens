"""Database engine plumbing — async (request path) and sync (threadpool path).

Engine/session *plumbing* only — no SQL lives here (that belongs in ``repos/``).
Both engines are built once in the app lifespan and their session factories
stored on ``app.state``; requests get them via the ``get_*sessionmaker``
dependencies. The sync engine exists because the retrieval pipeline is
synchronous by design and runs on a worker thread via ``run_in_threadpool``.
"""

from typing import cast

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker


def build_engine(dsn: str) -> AsyncEngine:
    """Create a lazy async engine (no connection is opened until first query)."""
    return create_async_engine(dsn, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Session factory bound to ``engine``."""
    return async_sessionmaker(engine, expire_on_commit=False)


def get_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    """FastAPI dependency: the app-scoped session factory built in the lifespan."""
    return cast("async_sessionmaker[AsyncSession]", request.app.state.sessionmaker)


def sync_dsn(dsn: str) -> URL:
    """The async DSN with its driver swapped to sync psycopg (same DB)."""
    return make_url(dsn).set(drivername="postgresql+psycopg")


def build_sync_engine(dsn: str) -> Engine:
    """Lazy sync engine for the threadpool retrieval pipeline."""
    return create_engine(sync_dsn(dsn), pool_pre_ping=True)


def make_sync_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    """Sync session factory; sessions are opened/closed on worker threads."""
    return sessionmaker(engine, expire_on_commit=False)


def get_sync_sessionmaker(request: Request) -> sessionmaker[Session]:
    """FastAPI dependency: the app-scoped sync session factory from the lifespan."""
    return cast("sessionmaker[Session]", request.app.state.sync_sessionmaker)

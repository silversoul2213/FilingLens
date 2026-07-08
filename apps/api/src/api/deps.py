"""FastAPI dependency providers (composition root).

Keeps routers free of repo/SQLAlchemy wiring and repos free of FastAPI: this is
the one place that assembles a concrete repo from the app-scoped session
factory and hands it back typed as the ``DbHealthChecker`` protocol.
"""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from api.db import get_sessionmaker
from api.repos.health import SqlDbHealthChecker
from api.services.health import DbHealthChecker


def get_db_checker(
    sessionmaker: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_sessionmaker)
    ],
) -> DbHealthChecker:
    return SqlDbHealthChecker(sessionmaker)

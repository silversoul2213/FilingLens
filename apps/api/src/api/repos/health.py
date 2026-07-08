"""DB health repository — the only SQL in the health path (``SELECT 1``)."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class SqlDbHealthChecker:
    """Reports DB reachability by issuing ``SELECT 1`` through a session."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def ping(self) -> bool:
        """True if ``SELECT 1`` succeeds; False on any connection/SQL error."""
        try:
            async with self._sessionmaker() as session:
                await session.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError):
            return False
        return True

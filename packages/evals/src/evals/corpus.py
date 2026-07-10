"""Read-only corpus lookups for golden-set validation.

The single SELECT below is the only database touch the evals package makes:
the accession set that ``verify_accessions_in_corpus`` (pure) checks against.
Evals never writes to Postgres.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def fetch_corpus_accessions(database_url: str) -> frozenset[str]:
    """Accession numbers of every filing actually in the corpus."""
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT accession_number FROM filings"))
            return frozenset(result.scalars().all())
    finally:
        await engine.dispose()

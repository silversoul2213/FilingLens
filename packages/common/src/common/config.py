"""Application configuration via pydantic-settings.

Single source of truth for env-derived config across the workspace (API and,
later, ingestion/retrieval/agents). Fails fast: a required var with no default
raises ``ValidationError`` at construction time rather than surfacing as a
confusing runtime error deep in a request.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Env-derived settings. ``DATABASE_URL`` is required (fail-fast)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # The shared .env carries many keys (POSTGRES_*, LANGFUSE_*); ignore the
        # ones this model does not declare. NOTE: extra="forbid" is for *inbound
        # request* schemas, never for Settings.
        extra="ignore",
    )

    # Required, no default → missing env raises pydantic ValidationError.
    database_url: str

    # EDGAR / SEC ingestion — consumed by packages/ingestion.EdgarClient. All have
    # defaults so unit tests and the API construct Settings without these in .env.
    # The User-Agent default is a PLACEHOLDER: SEC 403-blocks generic/missing
    # User-Agents, so the live backfill must set EDGAR_USER_AGENT to a real
    # "AppName contact@email" in .env (the real contact email lives there /
    # in .env.example, never as a source default). The backfill CLI refuses to
    # run against live EDGAR while this is still the placeholder.
    edgar_user_agent: str = (
        "FilingLens/0.1 (set EDGAR_USER_AGENT to a real contact email)"
    )
    edgar_api_base_url: str = "https://data.sec.gov"
    edgar_archives_base_url: str = "https://www.sec.gov/Archives"
    edgar_cache_dir: str = ".edgar_cache"
    edgar_max_rps: int = 10


@lru_cache
def get_settings() -> Settings:
    """Process-wide cached settings. Tests must ``get_settings.cache_clear()``."""
    return Settings()

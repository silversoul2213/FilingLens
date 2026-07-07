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

    # skeleton: placeholder default (removed in the feat commit) so the
    # fail-fast behavior is genuinely red before it is implemented.
    database_url: str = ""


@lru_cache
def get_settings() -> Settings:
    """Process-wide cached settings. Tests must ``get_settings.cache_clear()``."""
    return Settings()

"""Settings fail fast on a missing required var, and read it when present."""

from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from common.config import Settings, get_settings


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> Iterator[None]:
    # Otherwise whichever test runs first pins the cached Settings for the session.
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_settings_fail_fast_on_missing_required_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)  # kill any ambient value
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # _env_file=None suppresses the real .env


def test_settings_reads_required_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dsn = "postgresql+asyncpg://u:p@localhost:5432/db"
    monkeypatch.setenv("DATABASE_URL", dsn)
    settings = Settings(_env_file=None)  # env only, no file
    assert settings.database_url == dsn  # the value we injected, not copied output


def test_settings_edgar_defaults_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.delenv("EDGAR_USER_AGENT", raising=False)

    settings = Settings(_env_file=None)

    assert settings.edgar_api_base_url == "https://data.sec.gov"
    assert settings.edgar_archives_base_url == "https://www.sec.gov/Archives"
    assert settings.edgar_cache_dir == ".edgar_cache"
    assert settings.edgar_max_rps == 10
    # The default UA is a placeholder; the live backfill must override it (SEC
    # 403-blocks generic/missing User-Agents), so the guard string must be present.
    assert "set EDGAR_USER_AGENT" in settings.edgar_user_agent


def test_settings_edgar_user_agent_overridable_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.setenv("EDGAR_USER_AGENT", "FilingLens research contact@example.com")

    settings = Settings(_env_file=None)

    assert settings.edgar_user_agent == "FilingLens research contact@example.com"


def test_settings_retrieval_model_defaults_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    for var in (
        "EMBEDDING_MODEL",
        "EMBEDDING_DIMENSION",
        "EMBEDDING_QUERY_INSTRUCTION",
        "RERANKER_MODEL",
        "RERANKER_MAX_LENGTH",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = Settings(_env_file=None)

    # bge-small-en-v1.5 is the pinned CPU embedder; its 384-d width is the one
    # value the chunks.embedding column + its migration are sized to, so it must
    # not drift silently (a guard test in ingestion asserts the model matches).
    assert settings.embedding_model == "BAAI/bge-small-en-v1.5"
    assert settings.embedding_dimension == 384
    # bge English v1.5 retrieval wants a query-side instruction prefix.
    assert (
        settings.embedding_query_instruction
        == "Represent this sentence for searching relevant passages:"
    )
    assert settings.reranker_model == "BAAI/bge-reranker-base"
    # The cross-encoder truncates (query, chunk) pairs past this many tokens.
    assert settings.reranker_max_length == 512


def test_settings_embedding_dimension_overridable_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/db")
    monkeypatch.setenv("EMBEDDING_DIMENSION", "768")

    settings = Settings(_env_file=None)

    assert settings.embedding_dimension == 768  # env override, int-coerced

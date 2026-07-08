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

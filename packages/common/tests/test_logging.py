"""configure_logging() emits JSON carrying the bound request id."""

import json

import pytest
import structlog

from common.logging import configure_logging


def test_configure_logging_emits_json_with_bound_request_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id="rid-xyz")
    try:
        structlog.get_logger().info("health_checked", db="up")
    finally:
        structlog.contextvars.clear_contextvars()

    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["event"] == "health_checked"
    assert payload["request_id"] == "rid-xyz"
    assert payload["db"] == "up"
    assert payload["level"] == "info"

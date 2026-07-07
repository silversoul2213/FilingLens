"""Structured JSON logging (structlog) configuration.

One `configure_logging()` call sets up JSON output with a bound request id
(merged from contextvars) so every log line downstream is machine-parseable and
correlatable. Never log secrets or full user questions here — that policy is
enforced by callers, not this module.
"""

import logging


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structlog for JSON output. Idempotent."""
    # skeleton — implemented in the feat commit
    return None

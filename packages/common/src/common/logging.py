"""Structured JSON logging (structlog) configuration.

One `configure_logging()` call sets up JSON output with a bound request id
(merged from contextvars) so every log line downstream is machine-parseable and
correlatable. Never log secrets or full user questions here — that policy is
enforced by callers, not this module.
"""

import logging

import structlog


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structlog for JSON output with contextvars merged in.

    Idempotent. ``cache_logger_on_first_use`` is disabled so a reconfigure
    (between tests, or a second ``create_app()``) always takes effect.
    """
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )

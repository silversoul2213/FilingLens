"""Typed domain exceptions and the single error-envelope mapping.

Raise an ``AppError`` (or subclass) anywhere in the request path; a single
exception handler renders it as the documented envelope:

    {"error": {"code": "not_found", "message": "...", "request_id": "..."}}

Unhandled exceptions become a generic 500 with the same shape and NEVER leak
internals. NOTE: ``/health`` is intentionally *total* and must never reach these
handlers — the web health contract only accepts ``{status}``.
"""

from fastapi import FastAPI
from pydantic import BaseModel


class AppError(Exception):
    """Base typed domain error. Carries a stable ``code`` and an HTTP status."""

    code: str = "internal_error"
    http_status: int = 500

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    """A requested entity (filing, company, ...) does not exist."""

    code = "not_found"
    http_status = 404


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


def register_exception_handlers(app: FastAPI) -> None:
    """Register the AppError handler + generic 500 fallback on ``app``."""
    # skeleton — implemented in the feat commit
    return None

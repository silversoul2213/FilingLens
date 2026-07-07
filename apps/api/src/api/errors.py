"""Typed domain exceptions and the single error-envelope mapping.

Raise an ``AppError`` (or subclass) anywhere in the request path; a single
exception handler renders it as the documented envelope:

    {"error": {"code": "not_found", "message": "...", "request_id": "..."}}

Unhandled exceptions become a generic 500 with the same shape and NEVER leak
internals. NOTE: ``/health`` is intentionally *total* and must never reach these
handlers — the web health contract only accepts ``{status}``.
"""

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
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


def _envelope(status_code: int, code: str, message: str) -> JSONResponse:
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    body = ErrorEnvelope(
        error=ErrorBody(code=code, message=message, request_id=request_id)
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Register the AppError handler + generic 500 fallback on ``app``."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _envelope(exc.http_status, exc.code, exc.message)

    @app.exception_handler(Exception)
    async def _handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        # Log the real cause server-side (with the bound request id); the client
        # only ever sees a generic message.
        structlog.get_logger().error("unhandled_exception", exc_info=exc)
        return _envelope(500, "internal_error", "Internal Server Error")

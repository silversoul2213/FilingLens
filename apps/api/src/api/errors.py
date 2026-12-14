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

from api.middleware import REQUEST_ID_HEADER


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


class CalculationUnavailableError(AppError):
    """The indexed facts cannot support the requested calculation."""

    code = "calculation_unavailable"
    http_status = 409


class ModelUnavailableError(AppError):
    """The answer model is unconfigured/misconfigured — an operator must fix it."""

    code = "answer_model_unavailable"
    http_status = 503


class UpstreamModelError(AppError):
    """The answer model failed transiently upstream; the client may retry."""

    code = "upstream_model_error"
    http_status = 502


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


def _envelope(
    request: Request, status_code: int, code: str, message: str
) -> JSONResponse:
    # Prefer the id stashed on the scope by RequestIdMiddleware (it survives the
    # contextvar teardown on the unhandled-500 path, which runs in the OUTER
    # ServerErrorMiddleware). The contextvars read is a defensive fallback for the
    # rare case this handler runs for a request that never hit RequestIdMiddleware.
    request_id: str | None = getattr(request.state, "request_id", None)
    if request_id is None:
        request_id = structlog.contextvars.get_contextvars().get("request_id")
    body = ErrorEnvelope(
        error=ErrorBody(code=code, message=message, request_id=request_id)
    )
    # Echo the id on the response too — the 500 path bypasses the middleware's
    # send wrapper, so set it here (deduped there for the AppError path).
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse(
        status_code=status_code, content=body.model_dump(), headers=headers
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register the AppError handler + generic 500 fallback on ``app``."""

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _envelope(request, exc.http_status, exc.code, exc.message)

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Contextvars are already cleared here, so bind the id explicitly; the
        # client only ever sees a generic message (never the real cause).
        request_id = getattr(request.state, "request_id", None)
        structlog.get_logger().error(
            "unhandled_exception", exc_info=exc, request_id=request_id
        )
        return _envelope(request, 500, "internal_error", "Internal Server Error")

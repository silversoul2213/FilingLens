"""Pure-ASGI request-id middleware.

Reads an inbound ``X-Request-ID`` (or generates a uuid4), binds it into
structlog contextvars for the duration of the request so every log line carries
it, echoes it on the response, and clears the binding afterwards.

Deliberately a pure-ASGI middleware, NOT ``BaseHTTPMiddleware``: the latter runs
the app in a separate task, so contextvars bound here would not reach the
endpoint, and it interferes with streaming/SSE responses added in later phases.
"""

import uuid

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "x-request-id"
_HEADER = REQUEST_ID_HEADER.encode()
_MAX_LEN = 200


class RequestIdMiddleware:
    """Bind a per-request id into structlog contextvars and echo it back."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = self._resolve(scope)
        # Stash on the ASGI scope so it survives the contextvar teardown below and is
        # readable (via request.state.request_id) from the unhandled-500 handler, which
        # runs in Starlette's OUTER ServerErrorMiddleware after this finally has fired.
        scope.setdefault("state", {})["request_id"] = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                # The error handlers set the header themselves; don't duplicate it on
                # the AppError path (that response still flows back out through here).
                if not any(key.lower() == _HEADER for key, _ in headers):
                    headers.append((_HEADER, request_id.encode()))
                    message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            # Never bleed a request id into the next request on this task.
            structlog.contextvars.clear_contextvars()

    @staticmethod
    def _resolve(scope: Scope) -> str:
        headers: dict[bytes, bytes] = dict(scope["headers"])
        raw = headers.get(_HEADER)
        if raw is not None:
            value = raw.decode("latin-1").strip()
            # Cheap hardening: ignore absurd / non-printable inbound ids.
            if value and value.isprintable() and len(value) <= _MAX_LEN:
                return value
        return str(uuid.uuid4())

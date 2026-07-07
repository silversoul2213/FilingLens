"""Pure-ASGI request-id middleware.

Reads an inbound ``X-Request-ID`` (or generates a uuid4), binds it into
structlog contextvars for the duration of the request so every log line carries
it, echoes it on the response, and clears the binding afterwards.

Deliberately a pure-ASGI middleware, NOT ``BaseHTTPMiddleware``: the latter runs
the app in a separate task, so contextvars bound here would not reach the
endpoint, and it interferes with streaming/SSE responses added in later phases.
"""

from starlette.types import ASGIApp, Receive, Scope, Send


class RequestIdMiddleware:
    """Bind a per-request id into structlog contextvars and echo it back."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # skeleton — implemented in the feat commit (pass-through for now)
        await self.app(scope, receive, send)

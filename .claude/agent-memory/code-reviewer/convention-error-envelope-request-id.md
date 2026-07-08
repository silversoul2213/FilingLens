---
name: convention-error-envelope-request-id
description: How I rule on the request-id/error-envelope boundary in apps/api — the Starlette ServerErrorMiddleware gotcha and severity calls.
metadata:
  type: feedback
---

Rulings established reviewing the Phase 0 `/health` + error-envelope + request-id stack (apps/api).

**The gotcha:** the base-`Exception` handler registered via `@app.exception_handler(Exception)`
runs inside Starlette's `ServerErrorMiddleware`, which is the OUTERMOST layer — outside the
custom `RequestIdMiddleware` and `CORSMiddleware`. Consequences on the unhandled-500 path:

- `RequestIdMiddleware`'s `finally: clear_contextvars()` already ran, so the envelope's
  `request_id` is `null` AND the `unhandled_exception` log line carries no `request_id`.
- the 500 response also skips CORS headers and the echoed `x-request-id` response header.
  Verified empirically (drove a `/_kaboom` route through ASGITransport).

**Ruling on severity:** if the only live endpoints are total (never 500 — like `/health`),
this is P1 "fix before a fallible endpoint ships", NOT P0 — the walking skeleton's real paths
are intact. It becomes P0 the moment an endpoint that can raise (e.g. `/ask`, Phase 1) lands
without the fix.
**Fix I endorse:** stash the id on the ASGI `scope["state"]` (survives contextvar teardown) in
the middleware, and have the exception handlers read `request.state.request_id` + re-bind it for
the log line. See [[convention-makefile-stubs]] for the "honest not silently-green" sibling rule.

**Status (verified 2026-07-08, W1 closed):** the endorsed fix landed. Middleware sets
`scope.setdefault("state", {})["request_id"]` before clearing contextvars; `_envelope(request, ...)`
reads `request.state.request_id` for both body and an echoed `x-request-id` header (the 500 path
bypasses the middleware send-wrapper, so the header must be set in `_envelope`). Middleware's
`send_with_header` now dedupes (`if not any(key == _HEADER ...)`) so the AppError path — which flows
back out through the wrapper AND sets the header in `_envelope` — emits exactly ONE header. Verified
empirically: 1 header on AppError/500/200 paths, 500 log line carries request_id, no leak.
Convention for this area: exactly one `x-request-id` on every path; `_envelope` owns the header,
middleware dedupes. The contextvars fallback in `_envelope` is belt-and-suspenders (unreachable as
useful once the middleware always stashes the id) — fine to keep, but don't let its comment claim it
serves the in-band AppError path (that path reads scope-state too).

**Also flag (P2 watch):** custom envelope only covers `AppError` + base `Exception`.
`RequestValidationError` (422) and Starlette `HTTPException` still return FastAPI's default
`{"detail": ...}` shape — inconsistent with the "single error envelope" claim once request
bodies exist.

**CORS ruling:** specific dev-origin allow-list + `allow_credentials=False` + `["*"]`
methods/headers is fine (a credentialed `*` would be the bug). Require a test asserting an
unknown Origin gets NO `access-control-allow-origin` header, so the list can't silently
regress to `*`.

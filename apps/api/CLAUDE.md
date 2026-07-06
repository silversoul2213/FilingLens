# apps/api — FastAPI service

Layering is strict: `routers/` (HTTP shapes only) → `services/` (use-cases,
orchestration) → `repos/` (all SQL). Routers never touch SQLAlchemy; repos never
import FastAPI. Domain logic that isn't HTTP-specific belongs in `packages/*`, not
here.

## Conventions
- Pydantic v2 models at every boundary; request/response schemas live beside their
  router; internal domain models in `packages/common`. `model_config` forbids extra
  fields on inbound schemas.
- Async end-to-end: async SQLAlchemy 2.0 (typed, `Mapped[...]`), async httpx.
  Session-per-request dependency; no session leaks across requests.
- Money and XBRL values: `Decimal` (serialized as strings in JSON). Datetimes:
  timezone-aware UTC only. Names carry semantics: `fiscal_year`, `fiscal_period`.
- Errors: raise typed domain exceptions; a single exception handler maps them to the
  documented error envelope. No bare `except`, no stringly-typed errors.
- Logging: structlog, JSON, bound request id; log prompt hashes and token counts,
  never full user questions at info level, never secrets at any level.
- Config: pydantic-settings from env; fail fast on missing required vars; every var
  documented in `.env.example`.
- Migrations: Alembic, autogenerate then hand-review; never edit an applied
  migration — write a new one. Migration per schema change, no drive-by edits.
- All sec.gov traffic goes through `packages/ingestion.EdgarClient` (rate limit +
  UA). Raw httpx to sec.gov anywhere else is a review-blocking bug.
- SSE endpoints send heartbeats and honor client disconnects; long work is
  cancellable.

## Commands
- `uv run pytest apps/api -m "not integration"` — fast unit loop
- `uv run pytest apps/api` — full (needs `make dev` services)
- `uv run alembic upgrade head` / `uv run alembic revision --autogenerate -m "..."`
- OpenAPI must stay in sync: after contract changes run `make api-types` and commit
  the regenerated frontend types in the same PR.

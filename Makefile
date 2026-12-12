# FilingLens — task runner. Every target promised in CLAUDE.md is present.
# Phase 0 task 1 implements the Python side; web / docker / CI / eval targets
# are honest, clearly-labelled stubs replaced in later Phase 0 tasks.

.PHONY: setup dev test-fast test test-api test-web e2e e2e-live lint typecheck \
        eval eval-full gate api-types record-cassettes migrate backfill

GOLDEN ?= packages/evals/golden/golden_v1.jsonl
REPLAY ?= data/evals/replay.jsonl

setup:
	uv python install 3.12
	uv sync --all-packages --all-groups
	uv run pre-commit install
	@if [ -f apps/web/package.json ]; then \
		corepack enable && pnpm install; \
	else \
		echo "⏳ pnpm/web workspace lands in Phase 0 task 2 — skipping pnpm install"; \
	fi

# Wait for Postgres, apply any pending migrations, then start the local app.
dev:
	@docker info >/dev/null 2>&1 || { echo "❌ Docker unreachable — is Colima running? Try: colima start  (see docs/ENVIRONMENT.md)"; exit 1; }
	docker compose up -d --wait db
	uv run --locked alembic -c apps/api/alembic.ini upgrade head
	@uv run --locked --group models uvicorn --factory api.main:create_app --host 127.0.0.1 & \
	api_pid=$$!; \
	trap 'kill "$$api_pid" 2>/dev/null || true' EXIT; \
	trap 'exit 130' INT TERM; \
	pnpm --filter web dev --hostname localhost

test-fast:
	uv run pytest -m "not integration and not live"

test:
	uv run pytest --cov -m "not live"

# Honest stub until apps/api has tests, then real pytest. The find patterns mirror
# pytest's DEFAULT python_files (test_*.py / *_test.py); if pyproject ever overrides
# python_files, update these to match. Once tests exist we tolerate ONLY exit 5
# ("nothing collected" — e.g. every api test is integration-marked and deselected);
# failures (1) and collection/usage errors (2) are never masked.
test-api:
	@if find apps/api \( -name 'test_*.py' -o -name '*_test.py' \) 2>/dev/null | grep -q .; then \
		uv run pytest apps/api -m "not integration"; ec=$$?; \
		[ $$ec -eq 0 ] || [ $$ec -eq 5 ] || exit $$ec; \
	else \
		echo "⏳ no apps/api tests yet — API tests land in Phase 0 task 4"; \
	fi

test-web:
	pnpm --filter web test

# Mocked-backend Playwright suite: offline (page.route), no API/DB. The single @live
# smoke is deselected here (pnpm e2e runs --grep-invert @live). Preconditions: a prior
# `make setup` (pnpm install) and a one-time `pnpm --filter web exec playwright install chromium`.
e2e:
	pnpm --filter web e2e

# The single @live browser smoke against the REAL stack (web -> API -> DB). Brings up
# Postgres and waits until it actually reports HEALTHY (not merely listening) before the
# browser loads: the health badge fetches once with no retry, so a half-ready DB would
# stick it on a non-"ok" state and fail the smoke. Playwright itself boots uvicorn +
# next dev (E2E_LIVE=1). Docker runs via Colima here (see docs/ENVIRONMENT.md + DNS
# gotcha). Preconditions as for `make e2e`, plus a reachable Docker.
e2e-live:
	@docker info >/dev/null 2>&1 || { echo "❌ Docker unreachable — is Colima running? Try: colima start  (see docs/ENVIRONMENT.md)"; exit 1; }
	docker compose up -d db
	@echo "⏳ waiting for Postgres to report healthy…"
	@cid=$$(docker compose ps -q db); \
	for _ in $$(seq 1 60); do \
		[ "$$(docker inspect -f '{{.State.Health.Status}}' $$cid 2>/dev/null)" = "healthy" ] && break; \
		sleep 1; \
	done; \
	[ "$$(docker inspect -f '{{.State.Health.Status}}' $$cid 2>/dev/null)" = "healthy" ] \
		|| { echo "❌ Postgres did not become healthy within 60s (check: docker compose ps)"; exit 1; }
	E2E_LIVE=1 \
	DATABASE_URL=postgresql+asyncpg://$${POSTGRES_USER:-filinglens}:$${POSTGRES_PASSWORD:-filinglens}@localhost:$${POSTGRES_PORT:-5432}/$${POSTGRES_DB:-filinglens} \
	NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 \
	pnpm --filter web e2e:live

# --no-cache: the gate must measure the tree as it is. A cached "green" once
# masked an I001 on main (2026-07-10) — same honest-measurement rule as METRICS.
lint:
	uv run ruff check --no-cache .
	uv run ruff format --no-cache --check .

# Source packages (strict) and their test suites are checked in separate mypy runs —
# mypy refuses to mix -p PACKAGE with file paths in one invocation. The test dirs are
# auto-discovered (every tests/ dir that actually holds a .py file, so .gitkeep-only
# dirs are skipped) — a new package's tests can never silently escape strict checking.
typecheck:
	uv run mypy -p common -p ingestion -p retrieval -p agents -p evals -p api
	@dirs=$$(for d in $$(find packages apps -type d -name tests); do \
		find "$$d" -name '*.py' | grep -q . && printf '%s ' "$$d"; done); \
	[ -z "$$dirs" ] || uv run mypy $$dirs

eval:
	@if [ -f "$(GOLDEN)" ] && [ -f "$(REPLAY)" ]; then \
		uv run --locked python -m evals run --golden "$(GOLDEN)" --replay "$(REPLAY)"; \
	else \
		echo "Replay pending. Supply the authored GOLDEN and recorded REPLAY files to score answers."; \
	fi

eval-full:
	mkdir -p "$$(dirname "$(REPLAY)")"
	uv run --locked python -m evals record --golden "$(GOLDEN)" --out "$(REPLAY)"
	$(MAKE) eval GOLDEN="$(GOLDEN)" REPLAY="$(REPLAY)"

gate:
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test
	$(MAKE) eval

api-types:
	@echo "⏳ 'make api-types' (openapi-typescript) lands in Phase 0 task 5"

record-cassettes:
	@echo "stub: cassette recording lands with the first LLM/EDGAR calls (Phase 1+)"

# Apply DB migrations. Track A owns the schema; Alembic config lives in apps/api
# (env.py imports ingestion.models.Base). Needs Postgres up (`make dev`).
migrate:
	@docker info >/dev/null 2>&1 || { echo "❌ Docker unreachable — is Colima running? Try: colima start  (see docs/ENVIRONMENT.md)"; exit 1; }
	uv run alembic -c apps/api/alembic.ini upgrade head

# Ingest the pinned 5-company universe from live EDGAR into Postgres, then chunk +
# embed each section (real bge model, so the `models` group is required). Hits the
# network through EdgarClient (rate-limited, real User-Agent) — set a real
# EDGAR_USER_AGENT in .env first. Idempotent (ON CONFLICT DO NOTHING); pass
# ARGS="--rebuild-chunks" to re-embed cleanly after a model change.
backfill:
	uv run --group models python -m ingestion.backfill --all $(ARGS)

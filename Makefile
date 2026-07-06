# FilingLens — task runner. Every target promised in CLAUDE.md is present.
# Phase 0 task 1 implements the Python side; web / docker / CI / eval targets
# are honest, clearly-labelled stubs replaced in later Phase 0 tasks.

.PHONY: setup dev test-fast test test-api test-web e2e lint typecheck \
        eval eval-full gate api-types record-cassettes

setup:
	uv python install 3.12
	uv sync --all-packages --all-groups
	uv run pre-commit install
	@if [ -f apps/web/package.json ]; then \
		corepack enable && pnpm install; \
	else \
		echo "⏳ pnpm/web workspace lands in Phase 0 task 2 — skipping pnpm install"; \
	fi

dev:
	@echo "⏳ 'make dev' (docker compose: pgvector + langfuse, API, web) lands in Phase 0 task 3"

test-fast:
	uv run pytest -m "not integration"

test:
	uv run pytest --cov

test-api:
	@if find apps/api \( -name 'test_*.py' -o -name '*_test.py' \) 2>/dev/null | grep -q .; then \
		uv run pytest apps/api -m "not integration"; \
	else \
		echo "⏳ no apps/api tests yet — API tests land in Phase 0 task 4 (then this runs pytest with NO exit-code masking)"; \
	fi

test-web:
	@echo "⏳ 'make test-web' (Vitest + RTL + MSW) lands in Phase 0 task 2"

e2e:
	@echo "⏳ 'make e2e' (Playwright) lands in Phase 0 task 5"

lint:
	uv run ruff check .
	uv run ruff format --check .

# Source packages (strict) and their test suites are checked in separate mypy runs —
# mypy refuses to mix -p PACKAGE with file paths in one invocation. Add each test dir
# to the second run as a package gains its first test (mirrors coverage source_pkgs).
typecheck:
	uv run mypy -p common -p ingestion -p retrieval -p agents -p evals -p api
	uv run mypy packages/common/tests

eval:
	@echo "stub: dev-subset eval — no golden dataset until Phase 3"

eval-full:
	@echo "stub: full live eval — no golden dataset until Phase 3 (and costs money; ask first)"

gate:
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test
	$(MAKE) eval

api-types:
	@echo "⏳ 'make api-types' (openapi-typescript) lands in Phase 0 task 5"

record-cassettes:
	@echo "stub: cassette recording lands with the first LLM/EDGAR calls (Phase 1+)"

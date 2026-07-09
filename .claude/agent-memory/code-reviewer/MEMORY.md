# Code-reviewer memory index

- [Makefile stub philosophy](convention-makefile-stubs.md) — honest labelled stubs > silent green; how to judge masking/guards.
- [Pytest exit codes](reference-pytest-exit-codes.md) — which pytest exit codes are safe to mask in Make guards.
- [Error-envelope + request-id](convention-error-envelope-request-id.md) — ServerErrorMiddleware drops request-id on 500s; severity + CORS/envelope rulings.
- [ON CONFLICT DO NOTHING](convention-on-conflict-do-nothing.md) — in-batch dup = silent drop not crash; derived-key divergence; rowcount reliability.
- [Alembic async env](convention-alembic-async-env.md) — DSN from Settings, no batch mode on PG, run from repo root; downgrade drop-order gotcha.
- [Raw SQL text search](convention-raw-sql-text-search.md) — db_search.py filter f-string is allowlist-safe (not SQLi); pgvector literal safe; token_count/chunk_id idempotency caveats.
- [Rebuild delete + savepoint](convention-rebuild-delete-savepoint.md) — destructive rebuilds: delete must live inside the per-filing savepoint; parser _body_item_starts fail-closed hole.

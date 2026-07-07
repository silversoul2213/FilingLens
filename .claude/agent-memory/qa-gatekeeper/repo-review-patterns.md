---
name: repo-review-patterns
description: FilingLens-specific checks a QA gatekeeper should run first — gate structure, TDD-history verification, coverage scoping, money coercion pitfalls.
metadata:
  type: project
---

Recurring checks for gatekeeping FilingLens tasks.

**Why:** repo enforces strict TDD + anti-gaming rules (CLAUDE.md, .claude/rules/testing.md);
these are the spots most likely to hide a laundered/tautological test or a silently-green gate.

**How to apply:** run these first before deeper spelunking.

- **Gate order:** `make lint` (ruff check + format --check), `make typecheck`
  (TWO mypy runs, strict: `mypy -p common ... -p api` for source pkgs, then a second run
  over test dirs — mypy can't mix `-p` with paths), `make test-fast`
  (`pytest -m "not integration"`), `make test` (`pytest --cov`, fail_under=85).
  Recipe lines are separate shells so make aborts on the first non-zero — no masking
  between the two mypy runs. All green through Phase 0 task-1 + tooling delta thru 2353b9f.
- **typecheck 2nd run is now AUTO-DISCOVERED (as of 2353b9f):** `dirs=$(find packages apps
-type d -name tests ...)` keeping only dirs that hold a `.py` file, then `[ -z "$dirs" ]
|| mypy $dirs`. Verified: type-error scratch in a previously `.gitkeep`-only dir IS caught
  (make RED); `.gitkeep`-only dirs are skipped (no "no .py files" hard error); empty-dirs
  case guarded by `[ -z ]`. Same-basename files across two test dirs do NOT trip mypy
  "duplicate module" — `consider_namespace_packages=true` resolves them distinctly (tested).
- **Verify TDD is real via git, not narration:** `git show <test-commit>:<impl_file>` — the
  red-step impl should be a deliberately-wrong stub that fails on assertions/DID-NOT-RAISE,
  not on import. Confirm the test file is byte-identical between the test-commit and the
  feat-commit (`git diff <test>..<feat> -- <testfile>`), so only the impl flipped red→green.
  KNOWN NON-BLOCKING PRECEDENT (Phase 0 /health task, 55ee291): ONE test
  (`test_request_id_ignores_absurd_inbound_value`) + its middleware hardening
  (`_MAX_LEN`/`isprintable`) landed together in the GREEN commit, NOT tests-first in RED.
  It's still behavioral (inverting the cap makes `returned != junk` fail), so it's a
  sequencing nit not laundering — but this is why the byte-identical test-file diff check
  matters: it surfaces these. RED tree re-run (`git worktree add --detach <red>`) gave 13
  behavioral fails + clean collection (no import errors) → genuine red→green confirmed.
  /health endpoint totality is real: RED `check_health` raised NotImplementedError → generic
  500 handler → endpoint test's `==200` failed. Coverage was 98.48% (fail_under=85), api IS
  in source_pkgs now, NO suppressions, NO `raise NotImplementedError`/pragma left in shipped src.
- **Coverage scoping:** root `pyproject.toml` `[tool.coverage.run] source_pkgs` is intentionally
  scoped to only packages that contain executable code (Phase 0 = just `common`). Legit while the
  other 5 members are docstring-only `__init__.py` (0 stmts). Flag if a package gains real code but
  is NOT added to `source_pkgs` — that would hide low coverage. Comment in the file documents this.
- **Makefile stub honesty:** `dev/test-web/e2e/api-types/eval/eval-full/record-cassettes` are
  echo stubs in early Phase 0. Only `eval` sits inside `make gate`, and it's a permitted stub
  (no golden dataset until Phase 3) — so `gate` PASS is NOT eval-verified. `test-api` uses a
  `find apps/api \( -name 'test_*.py' -o -name '*_test.py' \) | grep -q .` existence guard →
  honest stub while only `.gitkeep` exists. Once tests land it runs `pytest apps/api -m "not
integration"; ec=$?; [ $ec -eq 0 ] || [ $ec -eq 5 ] || exit $ec` — i.e. tolerates ONLY exit 5
  ("nothing collected", e.g. all api tests integration-marked & deselected). Verified end-to-end
  at 2353b9f: (a) all-integration test → pytest exit 5 → make GREEN; (b) failing unit → pytest
  exit 1 → make RED (not masked); (c) broken import → pytest exit 2 → make RED (not masked).
  GOTCHA still live: the two find patterns are hard-coded to pytest's DEFAULT `python_files`; if
  pyproject ever overrides `python_files`, the guard goes stale (prints stub while real tests exist).
- **money.to_decimal pitfalls to inversion-test:** (1) the `bool` guard MUST precede the `int`
  branch — bool is an int subclass, so removing it makes `to_decimal(True)` return `Decimal(1)`
  instead of raising. (2) non-numeric-string test relies on `InvalidOperation` NOT being a
  `ValueError` subclass, so the except→ValueError re-raise is genuinely load-bearing. (3) Known
  edge that WAS a gap, now CLOSED at commit d847629 (`fix(common): reject NaN/Infinity/sNaN`):
  `"NaN"`/`"Infinity"`/sNaN are now rejected. Confirm any future regression here.
- **Suppressions:** any new skip/xfail/`# type: ignore`/noqa/eslint-disable requires a row in the
  `docs/METRICS.md` "Threshold & test changelog" (currently empty) — absence there = auto-FAIL.
- Tests ARE now strict-mypy-checked (auto-discovered second mypy run, see gate note above),
  so test files must satisfy `strict = true` too. A `value: object`
  boundary signature vs a `str|int|Decimal` union is still a design call (runtime guard for
  untrusted XBRL/user input → `object` is fine).
- **Web tasks (apps/web) review checklist (verified clean thru Phase 0 task 2 / c2b399b):**
  (1) Python gate (`make gate|test-fast|test|typecheck|lint`) is intentionally Python-ONLY — no
  web step; web runs via `make test-web` = `pnpm --filter web test`. Confirm the separation still
  holds (web breakage must not pass `make gate`, and vice-versa). (2) `pnpm --filter web typecheck`
  MUST run BOTH legs: `tsc --noEmit && tsc -p e2e/tsconfig.json --noEmit` — the e2e tsconfig
  overrides the parent's `exclude:["e2e"]` (via `include:["**/*.ts"], exclude:[]`) so Playwright
  specs are actually checked; a single-leg script lets e2e type errors escape. (3) Vitest
  `include` is scoped to `{app,components,lib}/**/*.test.{ts,tsx}` and `exclude:["e2e"]` — Playwright
  `.spec.ts` must never be collected by Vitest (global collision). (4) MSW `test/setup.ts` must use
  `onUnhandledRequest:"error"` + listen/resetHandlers/close lifecycle; Playwright mocked spec uses
  `page.route` NOT MSW. (5) TDD-red web stub convention here: stub renders a deliberately-wrong
  literal (e.g. HealthBadge `api: unknown`) so co-located tests fail on ASSERTIONS not import;
  confirm `git diff <red>..<green> -- <testfile> <spec>` is EMPTY.
- **docker-compose review:** `docker compose config --services` = only `db` by default;
  `--profile langfuse config --services` adds `langfuse`+`langfuse-db` (langfuse OFF by default).
  Plain `docker compose config` must exit 0 with NO .env (interpolation `${VAR:-default}` on every
  var). Pin check: `pgvector/pgvector:pg16`. Confirm pg_isready healthcheck + named volumes, and
  that `.env.example` documents EVERY interpolated var. NOTE: `.env`/`.env.example` reads are
  permission-DENIED to the Read tool — use `git show <commit>:.env.example` instead.
- **`.claude/agent-memory/` is now TRACKED** (un-ignored in `b529dbd`; the earlier ignore
  `8a47a86` was reversed on purpose). This dir and the rest of `.claude/` (agents, commands,
  hooks, rules, settings.json) are shared team config committed to the repo, so teammates/CI
  DO see accumulated review patterns. The durable environment lessons are also promoted to
  the human-facing `docs/ENVIRONMENT.md`.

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
- **CORS / @live e2e task (Phase 0 task 5, verified clean at 24680dd):** the CORS unit tests
  (`apps/api/tests/test_cors.py`) are BOTH real guards against a lazy `allow_origins=["*"]`:
  Starlette with `allow_credentials=False` + `["*"]` returns `access-control-allow-origin: *`
  for ANY origin, so the positive test (`== "http://localhost:3100"`) AND the negative test
  (`header not in resp.headers` for evil origin) each fail under `*`. Red-run confirmation:
  worktree at the red commit needs `uv run pytest` WITHOUT `--no-sync` (fresh worktree venv is
  empty; `--no-sync` gives `ModuleNotFoundError: api`). Positive test fails red with
  `KeyError: 'access-control-allow-origin'`; negative test PASSES even with no middleware, so
  it alone does NOT guard middleware existence. CORS added AFTER RequestIdMiddleware =
  outermost (Starlette runs last-added first). `create_app(cors_origins=…)` keeps the factory
  decoupled from `DATABASE_URL` (default `DEFAULT_DEV_ORIGINS`); confirm no `Settings` read at
  construction. E2E_LIVE gating: mocked `pnpm e2e` = `--grep-invert @live` (only next dev boots,
  offline), live `e2e:live` = `--grep @live` (config adds a 2nd `uvicorn --factory` webServer).
  Verify grep selection with `playwright test --list`. NOTE: docs/comments reference
  `.github/workflows/ci.yml` which does NOT exist yet (Phase 0 task 6, deferred) — dangling
  forward-ref, non-blocking.
- **CI workflow (`.github/workflows/ci.yml`, Phase 0 task 6, verified clean at a8c7482):** jobs
  `changes` (dorny/paths-filter@v3), `api`, `web`, `e2e-mocked`, `e2e-live`. Adversarial results:
  (1) GREEN IS REAL — run 28887041495 (head 2f91e27) api job: cold `uv sync --all-packages
--all-groups --locked` ("Prepared 56 packages"), full `uv run pytest --cov` (NO `-m "not
integration"`, so integration ran: `test_health_integration.py .` PASSED vs the pgvector
  service, not skipped), `fail_under=85` enforced by pytest-cov ("Required test coverage of 85.0%
  reached. Total coverage: 98.50%", 180 stmts). Locally reproduced: `DATABASE_URL=...localhost
:5432... uv run --no-sync pytest --cov` → 30 passed, 98.50%. (2) The gate CAN fail: run
  28885553973 (head a4631c2, BEFORE `2f91e27` granted `pull-requests: read`) FAILED with
  `##[error]Resource not accessible by integration` on paths-filter → `changes` red → downstream
  `needs: changes` jobs skipped → overall run failure. Honest red→green, not silent-green.
  (3) NO masking constructs (`continue-on-error`/`if: always()`/`|| true` all absent); only
  `if: !cancelled()` on the coverage upload (does NOT flip a failed job to success) + `if-no-files
-found: error`. (4) e2e-live is EVENT-gated (`github.event_name == workflow_dispatch || (push &&
ref==refs/heads/main)`), NOT `needs: changes` — correct (dispatch has no diff base); SKIPPED on
  every PR run.
  GOTCHA / TASK-BRIEF CORRECTION: dorny/paths-filter on a `pull_request` diffs against the PR BASE
  (main), NOT the single pushed commit — so a docs-ONLY commit (a8c7482, only docs/METRICS.md) still
  RAN api/web/e2e-mocked (run 28887287077, all success), because the cumulative PR diff touches
  apps/api+packages+apps/web+ci.yml. "Path-filter skips the job" only holds on a single-commit
  `push` OR a PR whose entire base-diff misses those paths. Jobs running+passing here is honest, not
  gamed — don't flag the non-skip as wrong.
  UNVERIFIED-IN-PRACTICE (non-blocking): every observed run SKIPPED e2e-live (all PR events); PR #1
  never merged, so the `push:main` branch + the @live smoke YAML have NEVER executed — a latent
  webServer/dual-toolchain error there wouldn't surface until first main push. Exit-gate "CI green
  on a real PR" is satisfied; @live-on-main is the human's explicit deferral.
  PATH-FILTER BLIND SPOT (P2, non-blocking): root files in NEITHER filter — `Makefile`,
  `.pre-commit-config.yaml`, root `conftest.py`, `docs/**` — skip both api+web jobs; e.g. a
  Makefile-only breakage (the api job runs `make lint`/`make typecheck`) could merge with CI not
  running. Accepted path-filtering trade-off. (Node 20-deprecation warning on paths-filter@v3 is
  cosmetic.)
- **PHASE 0 EXIT GATE (verified clean at HEAD f067669, whole-phase diff 2358038..HEAD):**
  Local gate green — lint ✓, typecheck ✓ (both mypy runs), `make test-fast` 29 passed/1
  deselected 0.09s, `make test` 29 passed + 1 integration-skipped, cov 97.50% ≥ fail_under=85
  (enforced: "Required test coverage of 85.0% reached"). CI run 28887917645 on exact HEAD =
  success (changes/web/e2e-mocked/api real steps, e2e-live main-only-SKIPPED). Two live
  inversion probes (edit→run→`git checkout` restore, tree left clean): inverting the /health
  degraded→ok classification turned test_health_endpoint[False] RED; adding a default to
  `database_url` turned test_settings_fail_fast RED — both are genuine guards, not tautologies.
  COVERAGE-DELTA EXPLAINED (97.5 local vs 98.5 CI): unit-only misses exactly deps.py:23 +
  db.py:31 (real dependency-wiring lines only a live request through the lifespan hits) +
  middleware.py 29-30 (non-http ASGI branch); NONE is core health logic. main.py lifespan is
  100% locally (covered by test_lifespan_builds_and_disposes_engine, a unit test). eef20ab
  ("trigger api job on Makefile changes") is a GOOD-FAITH fix acting on my earlier
  path-filter-blind-spot flag — no masking added. `make gate` = lint+typecheck+test+eval
  (eval is the permitted Phase-0 stub). Web QueryClient retry:false in BOTH prod
  (providers.tsx:12) and tests (utils.tsx:9) → unit tests faithfully mirror prod badge.
  RESIDUAL (non-blocking, human-accepted): the full browser→API→DB single request is proven
  ONLY by the committed-but-NEVER-EXECUTED @live Playwright smoke (health.live.spec.ts; runs
  only on push:main / `make e2e-live`, PR #1 unmerged). Each leg IS independently tested
  offline (integration test = real API→DB vs pgvector, green in CI; CORS units = web→API HTTP
  layer). Before calling the skeleton "walked," a human should run `make e2e-live` once.
  P2: `make api-types` is still an echo stub at phase end; its inline "lands in Phase 0 task 5"
  comment is now stale (task 5 shipped CORS/e2e without it). Not in gate, hand-authored zod
  HealthSchema is a legit runtime boundary regardless.
- **DAY-1 FROZEN CONTRACT (`packages/common/retrieval_types.py`, Track A, verified clean pre-impl-commit):**
  This stub is FROZEN once on main — both parallel tracks import it, neither edits — so contract
  fidelity to `docs/CONTRACT_DAY1.md` §2 is the whole game: a wrong field name/type/order silently
  breaks Track B and the freeze makes it costly. HOW TO VERIFY: introspect the LIVE module, don't
  eyeball — `fields(dc)` for name+order+default, `f.type` for the verbatim annotation string
  (all 20 fields must match §2: Chunk 12 + RetrievedChunk 4 + SearchFilters 4), `inspect.signature`
  for the 3 protocol methods (Embedder.embed_documents/embed_query + `dimension:int`, Reranker.rerank,
  HybridSearcher.search), `__dataclass_params__.frozen` + `hasattr(__slots__)` for `frozen=True,slots=True`,
  `_is_runtime_protocol` for @runtime_checkable. PROVE the lock test isn't tautological by MUTATING a
  /tmp copy (reorder ticker↔cik → test_chunk_field...:61 RED; rename score→relevance → test_retrieved...:78 RED)
  via PYTHONPATH shadow — never edit the file under review. KNOWN NON-BLOCKING: §5 fixture writes CIK
  non-padded ("320193") vs PROJECT_FACTS 10-digit ("0000320193"); field is `str`, test round-trips the
  value (`chunk.cik == data["cik"]`) rather than pinning padding, discrepancy flagged in a code comment
  for humans — reasonable, NOT a defect (padding is an ingestion-normalization decision, not a type-contract one).
  `Sequence` from `collections.abc` (ruff UP035 forbids typing.Sequence). `score:float` is a RANKING float,
  legitimately not money — no Decimal/datetime fields belong on a retrieval chunk. GOOD SIGN not to punish:
  the impl-commit working tree REMOVED a `# type: ignore[misc]` from the immutability test by switching
  `chunk.text=...` → `setattr(SAMPLE_CHUNK, field_name, ...)` (variable name defeats mypy's static
  read-only check so the runtime FrozenInstanceError is actually exercised) — a suppression DELETION, not add.
  TDD real: impl absent from `git ls-tree <test-commit>` → genuinely red. `module-not-measured`
  coverage warning is benign (module imported at collection before coverage started); retrieval_types.py
  still shows real 100% (37 stmts, 0 miss) — re-confirm with `--cov=common.retrieval_types` if unsure.
- **`.claude/agent-memory/` is now TRACKED** (un-ignored in `b529dbd`; the earlier ignore
  `8a47a86` was reversed on purpose). This dir and the rest of `.claude/` (agents, commands,
  hooks, rules, settings.json) are shared team config committed to the repo, so teammates/CI
  DO see accumulated review patterns. The durable environment lessons are also promoted to
  the human-facing `docs/ENVIRONMENT.md`.

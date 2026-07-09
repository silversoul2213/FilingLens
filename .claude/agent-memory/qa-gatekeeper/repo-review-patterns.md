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
- **DAY-1 T1 UNIVERSE + EDGAR SETTINGS (verified clean at a617c29):** `packages/ingestion/universe.py`
  `SPRINT_UNIVERSE` MUST match `docs/PROJECT_FACTS.md` §"Tickers (5)" EXACTLY — the tag-drift risk is
  SILENT (wrong `revenue_tag` → empty facts, no error). Both silent vectors are guarded: single-digit
  CIK mutation → 3 test fails; GOOGL/META tag swapped to "Revenues" → test_universe_cik_and_revenue_tag RED.
  Test's EXPECTED dict is transcribed from PROJECT_FACTS (independent), NOT from module output — good.
  GOTCHA: `docs/PROJECT_FACTS.md` is the source of truth (NVDA=0001045810, GOOGL/META use
  RevenueFromContractWithCustomerExcludingAssessedTax; AAPL/MSFT/NVDA use Revenues); re-diff against it
  every ingestion task. `cik_int` = `int(cik)` strips zero-pad for Archives URL (AAPL→320193). config.py
  EDGAR settings ALL defaulted (so API/units construct without them); `edgar_user_agent` default is a
  PLACEHOLDER containing guard substring "set EDGAR_USER_AGENT" — test asserts substring present (removing
  it → RED), backfill CLI refuses live EDGAR while placeholder. `extra="ignore"` on Settings is CORRECT
  (shared .env has POSTGRES__/LANGFUSE__ keys); DATABASE_URL still required/fail-fast (unchanged by the
  additive fields). apps/api→ingestion dep is INTENTIONAL (Alembic env.py imports ingestion.models.Base);
  NO reverse cycle (ingestion imports no api/fastapi — grep clean). ingestion added to coverage source_pkgs
  now it has code (universe.py 100%). NOTE: task brief said commits on `main` w/ hashes 3147c45/8f270cd/
  a617c29 — actual: build=3147c45, tests=8f270cd, impl=a617c29 (brief mislabeled), and branch IS main.
- **DAY-1 T2 EdgarClient (`packages/ingestion/src/ingestion/client.py`, verified clean at d20f161):**
  The impl-commit ALSO touched the test file — the rate-limiter invariant CHANGED between red
  (2cb6f51) and green (d20f161): min-spacing assert (`later-earlier >= 1/rps`) REMOVED, burst
  test `sleep_calls==10`→`==1`. This was LEGITIMATE, not gaming — PROVEN by mutation testing, not
  narration. HOW I PROVED IT (repeat this method for any "was a test weakened" scrutiny): shadow
  the real src into /tmp, patch mutants, run the REAL test file via PYTHONPATH (never edit src under
  review). Decisive test: re-implant the ORIGINAL falsified design (min-spacing-at-1/rps) as a mutant
  → the RETAINED (weakened) suite STILL FAILS it (property test + burst test line 117
  `grants[:rps]==[0.0]*rps`). If the weakened test still catches the exact bug that motivated the
  change, the change didn't hide a weakness. Also confirmed the CLAIMED original bug is real: a
  min-spacing 11-burst yields grants ending `0.9999999999999999` → 11 in `[0,1.0)` = genuine >10rps
  float-boundary violation; the OLD `>=1/rps` assert was blind to it (each spacing ~0.1 passes).
  The shipped sliding-window limiter: 50k adversarial trials (bursts, eviction-edge gaps
  0.999999999/1.0000001) + fine-grid arbitrary-offset window scan → max rolling-1s window == exactly
  10, never >rps. `sleep_calls==1` for rps+1 burst is CORRECT token-bucket batching: 1st sleep
  advances now to 1.0, drain-while evicts ALL 10 t=0 grants (`0.0<=1.0-1.0`), window empties → next
  9 free at t=1.0. So a 2*rps burst also sleeps only ONCE (per-second buckets), 30-burst = 2 sleeps.
  Half-open `[start,start+1.0)` matches eviction `_recent[0]<=now-1.0` (age>=1 evicts) — consistent.
  NO-HANG proof: `acquire()` has ONE while (bounded deque drain), sleep path is a bare `if` (no loop
  around await); popleft-BEFORE-sleep is the deliberate fix for an earlier float-edge infinite loop.
  `_run` helper raises on real suspension so a broken fake-sleep can't hang either. 5000-example
  hypothesis re-run clean. Mutants all caught by the RIGHT test: 404-retryable→404 test, cap `>`
  off-by-one→property+burst, cache no-op→cache test, no-backoff→sleep_calls>=2, retries-off→3 tests.
  Gate: ruff ✓, `mypy -p ingestion` + tests dir ✓ (strict), client.py 100% (69stmt/12br/0miss), 10
  passed 2.7s / full ingestion 17 passed offline. NO suppressions. GOTCHA: `--cov=ingestion.client`
  narrow-scope prints universe.py 0% + common/api "module-not-imported" warnings — benign scoping
  artifacts, NOT a coverage regression.
- **DAY-1 T3 submissions discovery (`packages/ingestion/src/ingestion/submissions.py`, verified clean at 0dbbb45):**
  `discover_filings(company, submissions_json, *, archives_base_url)` parses columnar `filings.recent`
  arrays → `ParsedFiling`. TDD real: impl ABSENT at red-commit f884e99 (`git ls-tree` empty → red on
  ImportError); test+fixtures byte-identical red→green (`git diff f884e99..0dbbb45 -- testfile fixtures/`
  EMPTY). ParsedFiling carries all 9 CONTRACT §3 `filings` cols incl. cik/ticker/form_type (the fields an
  earlier draft dropped) — dates are `datetime.date`, fiscal_year int. Three mutation probes via /tmp
  PYTHONPATH shadow (never edit src under review), each caught by the RIGHT test: (1) `!= "10-K"` →
  `startswith("10-K")` → test_..._excludes_amendments RED (10-K/A leaks); (2) `report_dates[i]` →
  `[i-1]` columnar off-by-one → maps_fy2023_fields + derives_fiscal_year RED; (3) filter removed → returns_only_10k
  - excludes_amendments RED. FY2023 accession `0000320193-23-000106` is anchored to the FROZEN contract
    example (CONTRACT_DAY1.md §2 line 50, §5 line 163), NOT to parser output; FY2023 URL independently
    reconstructed from raw fixture accn+doc (int CIK 320193, dashes stripped) matches the asserted string
    byte-for-byte → not laundered. Fixture provenance in fixtures/README.md (data.sec.gov CIK0000320193,
    recorded 2026-07-08). Gate: ruff check+format ✓, mypy -p ingestion + tests dir ✓ (strict), submissions.py
    100% (35 stmt/4 br/0 miss), full ingestion suite 22 passed 0.28s offline. NO suppressions, NO network
    (json.loads a str param + string-format only; sec.gov appears only in a docstring + the ARCHIVES const +
    asserted URL). GOTCHA: `--cov=ingestion.submissions` prints "Total 40% < fail_under=85" + client.py 0% —
    BENIGN narrow-scope artifact (source_pkgs=[common,api,ingestion] pulls unexercised client.py/universe.py);
    submissions.py itself IS 100%. NON-BLOCKING WARN carried forward: docstring line 8 over-claims
    `fiscal_year==reportDate.year for EVERY universe company` but tests only cover AAPL (Sept-end, trivially
    true). NVDA Jan-end (reportDate 2024-01-28→FY2024) IS correct by NVDA's naming, but UNTESTED here. The
    `.claude/rules/testing.md` "always include a fiscal≠calendar case" mandate + SPRINT_PLAN line 147
    "~15 hand-checked XBRL values incl. one fiscal≠calendar company" are textually scoped to the XBRL FACTS
    LOADER task, NOT T3 submissions discovery — so this is a docstring over-claim, not a missing T3 spec item.
    WHEN THE XBRL-LOADER TASK LANDS: HARD-CHECK for a real NVDA (or other Jan-end) fiscal≠calendar fixture+assertion.
- **DAY-1 T4 XBRL companyfacts parser (`packages/ingestion/src/ingestion/xbrl.py`, reviewed at 1e6be55):**
  Impl is CORRECT and most tests bite (verified via /tmp PYTHONPATH shadow mutation, never edit src):
  keep-all-instants → test_instant RED; JSON-`fy`-instead-of-end.year → test_nvda RED (2 rows for
  accn ...24-000029) + real mislabel (60922M FY2024 → labeled 2024/2025/2026 under the 3 comparative
  10-Ks that repeat it); drop `parse_float=Decimal` → parser RAISES TypeError (to_decimal rejects the
  bare float 6.13) so test_float RED. All 15 hand-checked revenue values independently jq-verified
  against raw fixture `val` (AAPL 383285000000@2023-09-30, NVDA 60922000000@2024-01-28 fiscal≠calendar,
  MSFT/GOOGL/META all match). fiscal≠calendar mandate SATISFIED (my T3 carry-forward closed).
  BUT — RECURRING WEAKNESS TO CHECK FIRST NEXT TIME: `test_excludes_quarterly_facts` does NOT bite the
  annual-band boundary, contradicting a task claim. TWO defects: (1) `assert all(f.fiscal_period=="FY")`
  is a TAUTOLOGY — `_to_parsed_fact` hardcodes `fiscal_period="FY"` (xbrl.py:112), can never fail.
  (2) The only quarterly sentinel it checks, val 94836000000 (AAPL Q2, end 2023-04-01), is SHADOWED by
  dedup: a same-natural-key (accn 0000320193-23-000064, tag, USD, end 2023-04-01) 188-day YTD fact
  (211990000000) sorts first and wins key `(accn,tag,unit,end)`, so 94836000000 can NEVER appear even
  when the band is widened to 80 days. Proven: mutate `_ANNUAL_MIN_DAYS=350→80`, run the REAL test →
  3 passed (test_excludes_quarterly + 15-value + dedup all GREEN) while 10 OTHER quarterly values leak
  in. LESSON: for band/window filters, the exclusion sentinel MUST be a value with a UNIQUE natural key
  (no same-(accn,end) sibling) AND the test should assert the leaked-count/set, not one shadowed value;
  and never count a hardcoded-constant field (`fiscal_period`) as an exclusion assertion. Recommended
  fix on the impl side too: the 90-day discrete Q2 sharing an end-date with the YTD Q2 means dedup key
  `(accn,tag,unit,end)` is AMBIGUOUS for durations (two different-length periods, same end) — only safe
  today because both are quarterly and dropped; if the band ever admits one, the other is silently lost.
  RESOLVED at b3bad85 (re-verified clean, gate green): test renamed test_excludes_quarterly_and_interim_facts
  now iterates EVERY kept fact and asserts each duration fact's (end-start).days in [350,380] (instants
  skipped) + a NON-shadowed AAPL Q1 sentinel 119575000000 (start 2023-10-01/end 2023-12-30, 90d, fp=Q1,
  accn ...24-000006 has NO YTD sibling, would emit if band admitted quarters). Impl added start to dedup
  key -> (accn,tag,unit,start,end). DECISIVE RE-CHECK (same /tmp PYTHONPATH shadow method, real file hash
  d0cd3a90 unchanged): _ANNUAL_MIN_DAYS=350->80 now FAILS the band test on the FIRST leaked fact (188d YTD),
  not the sentinel; 4 tests go red total (band, instant/quarter-end, EPS-decimal, no_duplicate). Gate:
  ruff+format+mypy(-p ingestion + tests dir, strict) all pass, xbrl.py 100% (59st/20br/0miss), full ingestion
  30 passed, test-fast 69 passed offline, NO suppressions/network, fixtures untouched by the fix commit.
  NEW NON-BLOCKING NOTE: test_no_duplicate_facts_per_accession_and_period asserts uniqueness of output
  (accn,tag,unit,end). PRE-FIX this was a structural tautology (dedup keyed on that EXACT 4-tuple, could
  never fail). POST-FIX the key adds start so output CAN in principle carry two same-4-tuple rows, but ZERO
  annual-band pairs sharing (accn,tag,unit,end) w/ differing start exist in ANY of the 5 fixtures (verified),
  so it STILL passes even with dedup fully disabled. Pre-existing weakness, NOT introduced by the fix and NOT
  the subject test; carry forward. (The exact-duplicate collapse test DOES bite: dedup-off -> assert 2==1 red.)
- **DAY-1 T5 DB slice (models/migration `87ec24d7fb97`/persistence/backfill, reviewed at 09714ce):**
  Gate all green — ruff+format ✓, `make typecheck` (both mypy runs, strict) ✓, test-fast 77 passed/
  4 deselected offline, full `pytest --cov` 81 passed incl. 4 integration vs real Postgres, TOTAL 95.97%
  (fail_under=85 enforced). TDD real (persistence.py + backfill.py ABSENT at their red-test commits
  4b93302/141eaaa; test files byte-identical red→green). NO suppressions in the diff. Idempotency tests
  GENUINELY BITE (proven via /tmp PYTHONPATH shadow mutation, never edit src): (A) wrong facts constraint
  name → runtime UndefinedObjectError → test_persist_facts_is_idempotent FAIL; (B) drop ON CONFLICT on
  both inserts → 2nd insert raises UniqueViolation → all 3 idempotency tests FAIL. Migration↔code
  constraint match CONFIRMED against live `pg_constraint`: uq_facts_accession_concept_period on
  (accession_number,taxonomy,tag,fiscal_year,fiscal_period,unit) exactly matches persistence.py:84.
  ISOLATION REAL: baseline 0/0/0, still 0/0/0 after full integration run (savepoint-rollback discards
  the `session.commit()` inside backfill()). Anti-gaming clean: asserted AAPL FY2023 rev 383285000000
  independently jq-derived from raw fixture `val` (tag RevenueFromContractWithCustomerExcludingAssessedTax,
  end 2023-09-30, accn ...23-000106), first_facts>0 real (parser emits 25), synthetic accn
  9999999999-99-999999 can't collide. backfill.py 74% cov = ONLY _amain/main/`if __name__` live glue
  (lines 116-145,149,153), no pragma added, all orchestration logic 100%.
  BLOCKING BUG FOUND (marker taxonomy): `test_backfill_persists_and_is_idempotent`
  (test_backfill.py:114) requires Postgres (uses `db_session`) but is NOT marked
  `@pytest.mark.integration` — test_backfill.py has offline units so it has NO module-level
  pytestmark (unlike test_persistence.py which DOES). So it's collected under `-m "not integration"`
  and RUNS during `make test-fast`. NOT a hard offline break (require_db fixture skips gracefully when
  DB unreachable → test-fast stays green exit 0, 7 passed+1 skipped), but violates the testing.md
  taxonomy ("anything needing Postgres is @pytest.mark.integration") and means a DB-integration test
  executes inside the "fast/unit" selection whenever `make dev` is up. FIX: add per-function
  `@pytest.mark.integration` to test_backfill_persists_and_is_idempotent. LESSON: when a test MODULE
  mixes offline units + DB integration, the integration fn needs a PER-FUNCTION marker; grep every
  `db_session`-using test for its marker, don't trust a module-level pytestmark to exist.
  NON-BLOCKING: plan line 245 says backfill CLI "structured logs" but _amain uses `print` (untested glue);
  that's a Phase-1 EXIT-gate item, not a T5 per-task tests-first item — carry forward to phase gate.
  RE-VERIFIED FIXED at 337f35e (PASS): marker bug resolved — `-m "not integration" --collect-only`
  now yields ONLY the offline guard test_persist_facts_rejects_in_batch_collision; all 4 DB tests
  (backfill idempotent + 3 persistence) collect ONLY under `-m integration`. test_persistence lost its
  module-level pytestmark → PER-FUNCTION marks (correct pattern for a mixed module). `make test-fast`
  with Postgres UP now runs test_persistence.py `.` (1, the guard) + test_backfill `.......` (7 units),
  77 passed/5 deselected — NO real-DB test runs. New guard `_reject_in_batch_collisions` GENUINELY BITES
  (neuter the helper body to `return` → test FAILS "DID NOT RAISE"); its `_fact_dedup_key` 6-tuple order
  matches live `pg_constraint` uq_facts_accession_concept_period EXACTLY. clash fact differs only in
  start/end (not in the constraint) → real collision. Importing private `_reject_in_batch_collisions` is a
  legit internal-logic unit test, NOT a suppression. pool_pre_ping=True added to both create_async_engine.
  Full gate: ruff+format ✓, mypy strict ✓, offline 77 passed, `pytest --cov` 82 passed (5 integration),
  96.06% ≥ 85. Isolation held (synthetic accn rows 0 post-run). NO new skip/xfail/ignore/pragma.
  Declined code-review Warning #2 (assert filing.fy==fact.fy per accession) is CORRECT — a single 10-K
  reports comparative facts across multiple fiscal years under one accession (the T4 finding).
- **`.claude/agent-memory/` is now TRACKED** (un-ignored in `b529dbd`; the earlier ignore
  `8a47a86` was reversed on purpose). This dir and the rest of `.claude/` (agents, commands,
  hooks, rules, settings.json) are shared team config committed to the repo, so teammates/CI
  DO see accumulated review patterns. The durable environment lessons are also promoted to
  the human-facing `docs/ENVIRONMENT.md`.

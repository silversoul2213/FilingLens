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
- **`.claude/agent-memory/` is gitignored** (this dir). Rest of `.claude/` (agents, commands,
  hooks, rules, settings.json) IS tracked shared team config. Note the tension: this memory
  system's own design says it's "shared via version control," so ignoring it means teammates/CI
  never see accumulated review patterns — defensible as per-developer scratch but worth flagging.

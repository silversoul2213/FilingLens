---
name: convention-makefile-stubs
description: FilingLens Makefile convention — honest labelled stubs and the anti-silent-green rule for gate/test targets
metadata:
  type: feedback
---

The FilingLens Makefile uses "honest, clearly-labelled stubs" for targets not yet
implemented (echo "⏳ ... lands in Phase 0 task N"). Reviewing changes to build/test
tooling, judge against two ranked failure modes: **silent-green is worse than
spurious-red**.

**Why:** CLAUDE.md hard rule — never weaken a failing test/threshold to pass a gate;
a target that reports green having run nothing hides real gaps and defeats the phase
gate. Loud failure is the project's chosen safe default.

**How to apply:**
- A guard that emits an honest stub when no tests exist (vs unconditionally masking a
  pytest exit code) is the preferred pattern — it removes false-green.
- When a target masks an exit code, check exactly WHICH codes it masks. Masking pytest
  exit 5 (no tests collected) is safe; masking 1 (failures) or 2 (collection error) is
  a silent-green defect. See [[reference-pytest-exit-codes]].
- `make gate` = lint, typecheck, test, eval. `test-api`/`test-web`/`e2e` are dev
  convenience targets, NOT in the gate — a false-red there is lower stakes than in gate
  targets, but still worth flagging.
- Watch manually-maintained lists (e.g. per-package test dirs added one line at a time
  to a second mypy run, coverage source_pkgs): forgetting to extend them silently drops
  a package from checking = silent-green drift. Prefer auto-discovery or flag the risk.

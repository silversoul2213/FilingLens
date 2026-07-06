---
name: reference-pytest-exit-codes
description: pytest process exit codes — which are safe to mask in Makefile guards
metadata:
  type: reference
---

pytest exit codes (used when reviewing Makefile `|| [ $? -eq N ]` masks):

- 0 — all collected tests passed
- 1 — tests were collected and some FAILED (never mask; masking = silent-green)
- 2 — collection error / interrupted (never mask)
- 3 — internal error
- 4 — usage / CLI error
- 5 — no tests were collected (safe to mask: means "nothing to run", not "failure").
  Occurs when a scoped run like `pytest apps/api -m "not integration"` matches zero
  tests — e.g. the dir has only integration-marked tests. `pytest <path>` as an
  explicit positional overrides `testpaths` and collects recursively from that path.

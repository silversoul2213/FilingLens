---
paths:
  - "packages/evals/**"
---

# Evals package rules

The evals package is the project's measurement instrument. Bugs here are worse than
bugs in the product: they make every reported number a lie.

- **Metrics are pure functions** in `packages/evals/metrics/`: no I/O, no globals,
  fully typed, and every metric ships with known-answer unit tests covering each
  branch (scale/unit normalization, tolerance edges, citation overlap rules, NLI
  direction) BEFORE the metric is used in a run.
- **golden/ is frozen; holdout/ is sealed.** A PreToolUse hook blocks writes. Do not
  read holdout contents in any dev session — holdout executes only inside
  `/phase-gate` from Phase 8 on. If you believe a golden item is wrong, write it up
  and stop; the human triggers the governance process (plan §5).
- Dataset changes are **add-only** (`golden_v2_additions.jsonl`); every version bump
  gets a `docs/METRICS.md` changelog row. Item ids are immutable and never reused.
- The runner must be **deterministic in replay mode**: fixed seeds, temperature 0
  recordings, stable ordering. Two consecutive replay runs must produce identical
  reports — there is a test asserting this; keep it passing.
- Reports always include **exact n per slice**, mode (replay/live), git SHA, prompt
  hashes, and model ids. Percentages without n are bugs.
- Never use golden items as few-shot examples, router training data, or cache
  warmers. Provenance fields exist so the eval-auditor can verify this — populate
  them.
- Live-mode runs cost money: they are manual (`make eval-full`), announced, and
  their cost is recorded in the report.

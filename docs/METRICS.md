# FilingLens — Metrics Scoreboard

> **CURRENT PHASE: 0 — Foundations & walking skeleton**
> (Claude: read this line at session start, then open only that phase in
> `IMPLEMENTATION_PLAN.md`.)

This file is the single source of truth for progress. Rules:

- Every measured metric gets a row with **date, value, and exact n**.
- Targets are copied from the plan once and never edited in place — changes go in
  the changelog at the bottom with a justification and a human sign-off.
- The `/phase-gate` command appends a gate report here before tagging a phase.

---

## Phase status

| Phase | Name | Gate passed | Tag | Notes |
|---|---|---|---|---|
| 0 | Foundations & walking skeleton | — | — | |
| 1 | EDGAR ingestion & parsing | — | — | |
| 2 | Chunk, index, hybrid retrieval | — | — | |
| 3 | Golden dataset & eval harness | — | — | |
| 4 | Fast path + /ask API | — | — | |
| 5 | Router cascade | — | — | |
| 6 | Frontend v1 | — | — | |
| 7 | Deep path agents | — | — | |
| 8 | Verifier + ablations | — | — | |
| 9 | Frontend v2 + LLMOps | — | — | |
| 10 | Ship | — | — | |

---

## Measurements

Append rows as metrics are measured. Never overwrite history — add a new row.

| Date | Phase | Metric | Target | Actual | n | Mode (replay/live) | Notes |
|---|---|---|---|---|---|---|---|
| 2026-07-07 | 0 | PR CI wall time | ≤ 10 min | ~1.6 min | — | n/a | Run 28887041495 on PR #1: `changes`+`api`+`web`+`e2e-mocked` green on a clean runner (COLD `uv sync` + `pnpm install`); `e2e-live` is main-only |
| 2026-07-07 | 0 | `make test-fast` | ≤ 60 s | 0.9 s | 29 | n/a | offline unit suite, no docker |
| 2026-07-07 | 0 | Backend coverage (common+api) | ≥ 85% | 98.5% | 180 stmts | n/a | `pytest --cov`, unit+integration vs pgvector service; `main.py` 100% (CORS incl.) |
| 2026-07-07 | 0 | Lint/type errors (ruff, mypy --strict, eslint, tsc) | 0 | 0 | — | n/a | `api`+`web` CI jobs green |

## Baselines (measured once, kept for the README)

| Date | Configuration | Faithfulness | Numeric exact | Cost/query | P95 latency | n |
|---|---|---|---|---|---|---|
| | Dense-only retrieval | | | | | |
| | FTS-only retrieval | | | | | |
| | Hybrid (no rerank) | | | | | |
| | Hybrid + rerank | | | | | |
| | All-frontier, no cascade, no verifier | | | | | |

## Ablation matrix (Phase 8)

| Configuration | Faithfulness | Numeric exact | Abstention | Cost/query | P95 | n |
|---|---|---|---|---|---|---|
| cascade ✗ · verifier ✗ | | | | | | |
| cascade ✓ · verifier ✗ | | | | | | |
| cascade ✗ · verifier ✓ | | | | | | |
| cascade ✓ · verifier ✓ (shipping config) | | | | | | |

## Holdout runs (gate-only, Phase 8+)

| Date | Phase gate | Dev score | Holdout score | Gap | Auditor verdict |
|---|---|---|---|---|---|
| | | | | | |

---

## Threshold & test changelog

Any lowered threshold, deleted/skipped test, or golden-dataset change is recorded
here **before** it merges. Entries without a human sign-off are invalid.

| Date | What changed | Old → New | Justification | Human sign-off | Auditor verdict |
|---|---|---|---|---|---|
| | | | | | |

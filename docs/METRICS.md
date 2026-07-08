# FilingLens — Metrics Scoreboard

> **CURRENT PHASE: 1 — EDGAR ingestion & parsing**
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
| 0 | Foundations & walking skeleton | ✅ 2026-07-08 | `phase-0-complete` | CI green on PR #1; qa-gatekeeper + code-reviewer PASS; W1 (request-id on 500s) fixed in-gate |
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

## Gate reports

### Phase 0 — passed 2026-07-08 · tag `phase-0-complete`

- **Quality gate (`make gate`):** lint ✓ · mypy `--strict` ✓ · tests 30 passed / 1 integration-skipped (offline, `DATABASE_URL` unset) · coverage **96.7% local** (unit-only) / **98.5% CI** (with the pgvector service) ≥ 85 · eval stub (no golden until Phase 3).
- **Targets:** PR CI ~1.6 min (≤ 10) · `make test-fast` 0.9 s (≤ 60) · 0 lint/type errors — all met.
- **Subagents:** qa-gatekeeper **PASS** (full phase diff `2358038..HEAD`) · code-reviewer **APPROVED** (full phase diff + focused re-review of the W1 fix). eval-auditor **n/a** (Phase 0 touched no evals/prompts/thresholds).
- **In-gate fix (W1):** code-reviewer found request-id was lost on the unhandled-500 path (envelope + log + `x-request-id` header all null) — a real defect in the "request-id middleware" deliverable, latent while `/health` is total. Fixed via TDD in the gate (test `5d66bfb`, fix `2f92476`): id stashed on the ASGI scope + echoed by the envelope; re-verified APPROVED.
- **Changelog:** none — no threshold weakened, no test deleted/skipped.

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

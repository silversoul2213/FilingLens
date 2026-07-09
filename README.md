# FilingLens

**A verified SEC-filings analyst — designed so that every number is re-derived from source data and cited, or the system abstains.**

![Status](https://img.shields.io/badge/status-Phase%200%20complete%20·%20Phase%201%20in%20progress-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Backend](https://img.shields.io/badge/backend-Python%203.12%20·%20FastAPI-3776AB)
![Frontend](https://img.shields.io/badge/frontend-Next.js%20·%20TypeScript-000000)
![Data](https://img.shields.io/badge/data-Postgres%2016%20·%20pgvector%20·%20FTS-336791)
![Method](https://img.shields.io/badge/method-strict%20TDD%20·%20phase%20gates-red)

FilingLens is a hybrid **retrieval-augmented + agent** pipeline over SEC EDGAR, designed around a single
uncompromising stance: **an LLM may narrate, but it must never do the arithmetic.** Every numeric claim the
system reports is designed to be re-derived from the source XBRL facts by a deterministic table engine, tied
back to the exact filing and tag that produced it, and independently checked by an adversarial verifier — and
when a claim cannot be supported, the system is designed to **abstain rather than guess.** The goal is a
financial-QA system you can actually trust with a number, because the number is provenance-carrying by
construction rather than by hope.

The project is being built **phase by phase under strict test-driven development**, with an evaluation harness
and a hand-authored golden dataset constructed _before_ the features they measure. This README describes the
**complete designed system and its ambition** — and is scrupulously honest about **exactly what runs today.**
See [Project status](#project-status) for the ground truth.

---

## Project status

> **Currently at Phase 1 of 11** (Phases 0–10). **Phase 0 — Foundations & walking skeleton — is built and
> gate-passed** (`phase-0-complete`, 2026-07-08). Phase 1 — EDGAR ingestion — is the current phase: its
> `EdgarClient`, section parser, and XBRL facts loader are built and unit-tested and a 5-company backfill
> loads clean, but the phase gate has not yet run. The retrieval **algorithms** (chunker, RRF hybrid fusion,
> reranker) are also built and unit-tested against fixtures, with their live pgvector + FTS index and real
> bge models not yet wired. Everything from the answerer onward is **designed and planned, not yet built** —
> no router, deep-path agent, or verifier is operational today.

This status table is the honest core of the README. It maps directly to the single source of truth,
[`docs/METRICS.md`](docs/METRICS.md), and the full plan in [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

**Legend:** ✅ Built (gate-passed) · 🟡 In progress · ⚪ Planned (designed, not built)

| Phase  | Name                                            | Status             | Notes                                                                                                                                                                                             |
| ------ | ----------------------------------------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **0**  | Foundations & walking skeleton                  | ✅ **Built**       | Gate passed 2026-07-08 (`phase-0-complete`). CI green on PR #1; qa-gatekeeper + code-reviewer PASS. One request flows web → API → DB.                                                             |
| **1**  | EDGAR ingestion & parsing                       | 🟡 **In progress** | Current phase. `EdgarClient` (≤ 10 req/s), submissions discovery, thin section parser, and XBRL facts loader implemented and unit-tested; 5-company backfill loads clean. Phase gate not yet run. |
| **2**  | Chunking, indexing, hybrid retrieval + reranker | ⚪ Planned         | Section-aware chunker, bge embedder, pgvector + FTS hybrid search (RRF), cross-encoder reranker, retrieval golden set.                                                                            |
| **3**  | Golden QA dataset, eval harness, tracing        | ⚪ Planned         | The measurement system, built before the features. Hand-authored golden set, metrics library, Langfuse + cost meter. _(Portfolio crown jewel.)_                                                   |
| **4**  | Fast path: cited answerer + `/ask` API          | ⚪ Planned         | Contract-first SSE `/ask`, retrieve → rerank → small-model cited answer, semantic cache, prompt registry.                                                                                         |
| **5**  | Router cascade                                  | ⚪ Planned         | Fine-tuned classifier deciding fast vs deep, with an expensive-by-default fail-safe.                                                                                                              |
| **6**  | Frontend v1: the ask experience                 | ⚪ Planned         | Streamed cited answer, citation chips → source panel, abstention state, meta badge.                                                                                                               |
| **7**  | Deep path: planner, agents, table engine        | ⚪ Planned         | Typed agent loop, planner, retrieval agent, deterministic **TableAgent** (DSL → pandas over facts), synthesizer.                                                                                  |
| **8**  | Verifier, abstention, ablation study            | ⚪ Planned         | Per-claim NLI + numeric re-derivation with retry-or-abstain; perturbation set; cost/quality ablation matrix; first sealed-holdout run. _(The differentiator.)_                                    |
| **9**  | Frontend v2 + LLMOps hardening                  | ⚪ Planned         | Risk-factor YoY diff, per-claim verification badges, rate limiting + budget caps, nightly eval alarm.                                                                                             |
| **10** | Ship: deploy, README, demo, writeup             | ⚪ Planned         | Deployed demo, actuals-only README, 3-minute demo, blog writeup.                                                                                                                                  |

A compressed **3-day sprint** ([`docs/SPRINT_PLAN.md`](docs/SPRINT_PLAN.md)) is threading a _thin vertical
slice_ — ingest 5 companies → index → cited `/ask` → verifier → web UI — ahead of the full phase order, so a
demo-able thread exists early. Those slice pieces remain **In progress / Planned** until their gate passes and
`docs/METRICS.md` records them: the status table above, not the sprint's ambition, is what is true right now.

---

## Architecture

This section describes the **complete designed system**. Today the Phase 0 skeleton and the Phase 1
ingestion spine are built; the online answering pipeline below is still designed, not built (see
[Project status](#project-status)). Each stage is tagged with the phase that delivers it.

The shape is two pipelines meeting at one Postgres datastore:

- **Offline (build the knowledge base):** SEC EDGAR → parse sections + load XBRL facts → section-aware
  chunk + embed → indexes. Runs periodically, never on the request path.
- **Online (answer a query):** query → router cascade → **fast path** _or_ **deep path** → verifier →
  cited answer or abstention.
- **Spanning both:** an eval harness + golden dataset that gates every phase, and Langfuse tracing + a cost
  meter on every LLM/retrieval/agent step.

![FilingLens system architecture](arch_diagrams/filinglens_system_architecture_overview.png)

_Rendered concept diagrams live under [`arch_diagrams/`](arch_diagrams/) (system overview, fast-vs-deep routing,
verifier claim-check loop). The authoritative, phase-tagged flow is below._

```mermaid
flowchart TB
    subgraph offline["Offline — build the knowledge base (Phases 1–3, planned)"]
        direction LR
        EDGAR["SEC EDGAR<br/>submissions + companyfacts JSON"] --> PARSE["Section parser<br/>+ XBRL facts loader"]
        PARSE --> CHUNK["Section-aware chunker<br/>+ bge embedder"]
    end

    subgraph store["Postgres 16 — one datastore"]
        direction LR
        VEC[("pgvector<br/>dense vectors")]
        FTS[("FTS<br/>tsvector / websearch")]
        FACTS[("facts tables<br/>normalized XBRL")]
        CACHE[("semantic cache")]
    end

    CHUNK --> VEC
    CHUNK --> FTS
    PARSE --> FACTS

    subgraph online["Online — answer a query (Phases 4–8, planned)"]
        Q["User query"] --> ROUTER{"Router cascade<br/>fast vs deep · P5"}
        ROUTER -->|simple lookup| FAST["Fast path · P4<br/>hybrid retrieve → rerank → cited answer (Haiku)"]
        ROUTER -->|numeric / multi-step| DEEP["Deep path · P7<br/>planner → retrieval + table agents → synthesizer (Sonnet)"]
        FAST --> VERIFY{"Verifier · P8<br/>per-claim NLI + numeric re-derivation"}
        DEEP --> VERIFY
        VERIFY -->|all claims supported| ANS["Cited answer<br/>+ provenance + cost / latency meta"]
        VERIFY -->|claim fails| RETRY["regenerate ×2<br/>then drop peripheral / abstain"]
        RETRY --> ANS
    end

    VEC -. hybrid search .-> FAST
    FTS -. hybrid search .-> FAST
    FACTS -. deterministic re-derivation .-> DEEP
    FACTS -. numeric check .-> VERIFY
    CACHE -. replay .-> FAST

    subgraph cross["Spans everything"]
        EVAL["Eval harness + golden dataset<br/>gates every phase · P3"]
        TRACE["Langfuse tracing + cost meter"]
    end
```

**How the online path is designed to work**

1. **Router cascade** _(Phase 5, planned)._ A small fine-tuned classifier will decide whether a query needs the
   cheap fast path or the analytical deep path. Its fail-safe direction is deliberately _expensive, not wrong_:
   low confidence or any numeric signal routes to the deep path rather than risk an uncited number.
2. **Fast path** _(Phase 4, planned)._ Hybrid retrieval (dense + keyword) → cross-encoder rerank → a
   small model (Haiku) that answers in a strict `[accession:section]` citation format, refusing when no chunk
   supports the claim. A semantic cache is designed to replay near-duplicate questions cheaply.
3. **Deep path** _(Phase 7, planned)._ A typed, framework-free agent loop: a planner decomposes the question; a
   retrieval agent gathers evidence per sub-query; a deterministic **TableAgent** translates the question into a
   validated query DSL executed by **pandas over the facts table** (never LLM-generated code), returning
   `Decimal` values with provenance; a synthesizer narrates using _only_ those verbatim numbers and quoted
   chunks.
4. **Verifier** _(Phase 8, planned)._ Every claim is split out and adversarially checked: numeric claims must
   match a table-engine result within tolerance; prose claims are checked by an NLI model against their cited
   chunk. Failing claims trigger regeneration (up to twice), then are dropped if peripheral or **force
   abstention** if core — with the reason surfaced in the response.

**Design stances worth defending**

- Small specialized models where they suffice; frontier models only where reasoning genuinely requires them.
- The LLM narrates; the deterministic table engine computes. All numbers carry provenance.
- Verification is a **separate adversarial step**, not a prompt instruction to "be accurate."
- A query **DSL executed by pandas**, never LLM-generated code — deterministic, unit-testable, no `exec` risk.
- **Evals exist before the features they measure.** The golden dataset gates every phase from Phase 3 on.
- One Postgres for vectors + FTS + facts + cache — hybrid search without extra infrastructure.

---

## Engineering approach

The methodology _is_ the portfolio piece. FilingLens is built the way a system you intend to trust with
numbers has to be built — and the discipline is enforced by tooling and independent review, not by good
intentions.

### Strict TDD, no exceptions

Every change — including "trivial" ones — follows one loop:

```
red:      write a failing test that specifies the behavior
verify:   run it — confirm it fails for the RIGHT reason (assertion, not import error)
commit:   test(scope): <behavior specified>
green:    minimal implementation until it passes
refactor: clean up while green; run make test-fast
commit:   feat|fix(scope): <what changed>
verify:   an independent QA subagent reviews the task
```

Tests assert **behavior at a boundary** (function contract, API contract, metric value), not implementation
details. A test written after the implementation is documentation, not TDD. A threshold is **never** weakened,
and a test is **never** deleted, skipped, or xfail-ed to make a gate pass — that requires an explicit human
decision recorded in the threshold changelog. The human decides; the agent does not negotiate the bar down.

### Phase gates

A phase is complete only when `/phase-gate <N>` passes: `make gate` (lint → typecheck → full tests →
dev-subset eval) → metrics measured against targets and recorded in `docs/METRICS.md` → then sign-off from
**three adversarial review subagents.** Any FAIL restarts the gate. There are no partial passes; if a target is
genuinely unreachable, it is renegotiated with the human and logged — never silently shipped.

### Three adversarial review subagents (the review layer)

| Subagent        | Role                                                                                   | When                                                                                                      |
| --------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `qa-gatekeeper` | Adversarial test/quality verification; issues a PASS/FAIL verdict.                     | After **every** completed task and inside every phase gate.                                               |
| `code-reviewer` | Senior review of the diff for correctness, security, and convention.                   | Before every phase gate; after any security-sensitive change (auth, SQL, fetchers, prompts, money/dates). |
| `eval-auditor`  | Guards evaluation integrity: data leakage, threshold gaming, metric bugs, overfitting. | Before merging any change under `packages/evals/**`, prompts, model choices, or thresholds.               |

**A gatekeeper PASS is the definition of "done" for a task; all three PASS is the definition of "done" for a
phase.** This is not theater: in the Phase 0 gate, `code-reviewer` caught a real defect — the request-id was
lost on the unhandled-500 path (envelope, log, and `x-request-id` header all null). It was fixed _inside the
gate_ via TDD (a regression test first, then the fix) and re-verified before the phase was allowed to close.

### Evals before features, and eval governance

The evaluation system is built in Phase 3, **before** the answerer it measures — so scores start low, which is
the point. Its integrity is protected by an explicit governance process:

- **Golden dataset is hand-authored.** Gold answers are derived from XBRL/filings by a human reading source
  data — _never_ generated by the pipeline under test. This is the sentence that makes every other number
  believable.
- **`packages/evals/golden/` is frozen** after Phase 3 sign-off; a PreToolUse hook blocks writes to it.
  Legitimate changes are add-only and pass through the eval-auditor.
- **A 20% holdout split is sealed** — created in Phase 3, never read during development, executed only inside
  phase gates from Phase 8 on. A dev-vs-holdout gap over 10 points flags overfitting for investigation.
- **Report exact `n` with every percentage;** seeds are fixed, and two replay runs must produce identical
  scores.

### Guardrails that are law, not prose

Some of these are enforced today; the ones for not-yet-built code become enforced as each phase lands. Each is
tagged accordingly.

- **Hooks over honor _(in force today)_:** writes to `packages/evals/golden/` are blocked by a PreToolUse hook
  (the golden set is frozen once authored in Phase 3); every edited file is auto-formatted by a PostToolUse
  hook.
- **Offline, deterministic tests _(in force today)_:** unit tests never call live LLM or EDGAR endpoints —
  recorded cassettes and committed fixtures only. `make test-fast` runs with no network and no Docker.
- **Money is `Decimal`, never float _(in force today, in `packages/common`)_.** Datetimes are timezone-aware
  UTC. Fiscal vs calendar year is explicit in every name (`fiscal_year`, not `year`).
- **EDGAR access will be polite by contract _(Phase 1)_:** ≤ 10 req/s, a real User-Agent with a contact email,
  only through `EdgarClient` — the client that enforces this is not yet built.
- **Retrieved filing text will be treated as untrusted data, never instructions** _(prompt-injection posture,
  binding on the retrieval/answer path as it is built)_.
- **Audit trail:** conventional commits + `phase-N-complete` tags and an append-only `docs/METRICS.md`
  scoreboard are in force today; Langfuse tracing + a cost meter on every LLM/retrieval/agent step are wired in
  Phase 3, once there are pipeline steps to trace.

---

## Hugging Face NLP task mapping

The complete designed system maps onto eight Hugging Face task families. This is what makes FilingLens a
breadth-of-NLP project rather than a single-model wrapper. **All eight are part of the designed pipeline and
planned; none is built yet** (Phase 0 is infrastructure only). "Phase" is where the component is built —
several are then _consumed_ by a later phase.

| #   | HF task family                               | Where in FilingLens                                                                               | Model / method (planned)                                        | Phase         |
| --- | -------------------------------------------- | ------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- | ------------- |
| 1   | **Sentence Similarity / Feature Extraction** | Dense retrieval + semantic cache similarity                                                       | `bge-m3` / `bge-small-en-v1.5` sentence-transformers embeddings | 2 · used in 4 |
| 2   | **Text Ranking**                             | Reranking fused candidates before answering                                                       | `bge-reranker-v2-m3` cross-encoder (top-50 → top-8)             | 2 · used in 4 |
| 3   | **Text Classification**                      | Router deciding fast vs deep path                                                                 | Fine-tuned DistilBERT / ModernBERT-base classifier              | 5             |
| 4   | **Natural Language Inference (entailment)**  | Verifier faithfulness of prose claims vs cited chunks                                             | MiniCheck (`flan-t5-large`) purpose-built claim checker         | 8             |
| 5   | **Token Classification**                     | Section-boundary detection; claim splitting with numeric-span detection; entity/period extraction | Rule + span models over normalized text                         | 1, 7, 8       |
| 6   | **Table Question Answering**                 | TableAgent: NL → query DSL → pandas over normalized XBRL facts                                    | Deterministic DSL executor (no code-gen)                        | 7             |
| 7   | **Question Answering (retrieval-augmented)** | The cited answerer over retrieved filing context                                                  | Claude Haiku (fast) / Sonnet (deep), strict citation format     | 4, 7          |
| 8   | **Text Generation / Summarization**          | Answer narration; risk-factor YoY diff one-line summaries                                         | Claude Haiku / Sonnet                                           | 4, 7, 9       |

---

## Metrics

**Two tables, kept strictly separate.** The first is **targets** — goals copied from the plan, _not_ results.
The second is **measured actuals** — only numbers the system has actually produced, each with its `n` and date.
Where a metric has not been measured, it says so.

### North-star targets _(goals, not results)_

> These are the aspirational bars from [`IMPLEMENTATION_PLAN.md §2`](IMPLEMENTATION_PLAN.md). Nothing here has
> been achieved yet unless it also appears in the _Measured actuals_ table below. Baselines are measured in
> Phases 3–4; targets may be ratcheted **up** freely and lowered **only** through the logged changelog process.

| Area      | Metric                                          | Target            |
| --------- | ----------------------------------------------- | ----------------- |
| Ingestion | Section extraction accuracy (labeled fixtures)  | ≥ 95%             |
| Ingestion | XBRL fact exact-match vs hand-checked values    | ≥ 98%             |
| Retrieval | recall@10, hybrid                               | ≥ 0.85            |
| Retrieval | Reranker nDCG@5 lift over fused order           | ≥ +10%            |
| Retrieval | P95 retrieve+rerank latency (warm)              | < 500 ms          |
| Router    | Held-out accuracy / macro-F1                    | ≥ 0.90 / ≥ 0.85   |
| Router    | Numeric queries misrouted to fast path          | ≤ 5%              |
| Cascade   | Queries resolved without a frontier model       | ≥ 60%             |
| Answers   | Numeric exactness, numeric slice (deep path)    | ≥ 0.95            |
| Answers   | Faithfulness post-verifier (dev suite)          | ≥ 0.92            |
| Answers   | Citation precision                              | ≥ 0.90            |
| Answers   | Correct abstention on unanswerable set          | ≥ 0.85            |
| Verifier  | Catch rate on injected-error (perturbation) set | ≥ 0.90            |
| Verifier  | False-positive rate on known-good answers       | ≤ 0.10            |
| Cost      | Blended cost reduction vs all-frontier baseline | ≥ 70%             |
| Latency   | Fast path P95 / deep path P95                   | ≤ 3 s / ≤ 20 s    |
| Eng       | Coverage: backend core / web components         | ≥ 85% / ≥ 80%     |
| Eng       | mypy --strict, tsc, ruff, eslint                | 0 errors          |
| Eng       | PR CI wall time / `make test-fast`              | ≤ 10 min / ≤ 60 s |

### Measured actuals

> Copied verbatim from [`docs/METRICS.md`](docs/METRICS.md). These four Phase-0 foundation metrics are the
> **only** measured numbers so far. Ingestion, retrieval, answer, verifier, cost, and latency metrics are
> **not yet measured** (their features are not built).

| Date       | Phase | Metric                                                | Target   | **Actual**                 | n         |
| ---------- | ----- | ----------------------------------------------------- | -------- | -------------------------- | --------- |
| 2026-07-07 | 0     | PR CI wall time                                       | ≤ 10 min | **~1.6 min**               | —         |
| 2026-07-07 | 0     | `make test-fast` (offline unit suite)                 | ≤ 60 s   | **0.9 s**                  | 29 tests  |
| 2026-07-07 | 0     | Backend coverage (common + api)                       | ≥ 85%    | **98.5% CI / 96.7% local** | 180 stmts |
| 2026-07-07 | 0     | Lint / type errors (ruff, mypy --strict, eslint, tsc) | 0        | **0**                      | —         |

Phase 0 gate summary: 30 tests passed / 1 integration-skipped offline (29 of which run under `make test-fast`) ·
coverage 96.7% local (98.5% CI with the pgvector service) · qa-gatekeeper **PASS** · code-reviewer **APPROVED**.

_Only the four Phase-0 foundation metrics above are measured. Every other metric — ingestion, retrieval,
answer, verifier, cost, latency, router — is **not yet measured.**_

---

## Tech stack

_Do not swap without asking — these choices are deliberate and interview-defensible._

| Layer            | Choice                                                                             |
| ---------------- | ---------------------------------------------------------------------------------- |
| Language / build | Python 3.12 + `uv` workspace · TypeScript + `pnpm` workspace · one monorepo        |
| API              | FastAPI + Pydantic v2 · SQLAlchemy 2 + Alembic                                     |
| Data             | Postgres 16 + pgvector + FTS (vectors, keyword, facts, and cache in one datastore) |
| Retrieval        | sentence-transformers (bge embedder) + cross-encoder reranker · RRF hybrid fusion  |
| LLMs             | Anthropic SDK direct (no LangChain) — Haiku fast path, Sonnet deep path            |
| Verification     | MiniCheck (`flan-t5-large`) NLI · deterministic pandas table engine                |
| Tracing / cost   | Langfuse (self-hosted compose profile) + a per-request cost meter                  |
| Frontend         | Next.js App Router (TS strict) · TanStack Query · Tailwind                         |
| Testing          | pytest + hypothesis + respx · Vitest + RTL + MSW + Playwright                      |

**Why these:** one datastore avoids extra infra; a plain typed Python agent loop (no framework) stays
debuggable; a query DSL → pandas is deterministic and unit-testable with no `exec` risk; recorded cassettes make
CI offline and free; small models run on CPU during development.

## Repository structure

```
FilingLens/
├── apps/
│   ├── api/          FastAPI service (routers → services → repos)      ✅ /health skeleton built
│   └── web/          Next.js App Router app                            ✅ health-badge shell built
└── packages/
    ├── common/       settings, logging, Decimal money, cost meter      ✅ built
    ├── ingestion/    EdgarClient, section parser, XBRL loader, backfill 🟡 built · gate pending (Phase 1)
    ├── retrieval/    chunker, RRF hybrid fusion, reranker (in-memory)   🟡 algorithms built (Phase 2)
    ├── agents/       planned: router, planner, table/retrieval agents,  ⚪ scaffold (Phases 5, 7, 8)
    │                 synthesizer, verifier
    └── evals/        planned: metrics, runner, hand-authored golden     ⚪ scaffold (Phase 3)
                      set, sealed holdout, perturbation set
                      (golden frozen / holdout sealed at the Phase 3 gate)
docs/METRICS.md            living scoreboard — current phase, targets vs actuals, threshold log
IMPLEMENTATION_PLAN.md     phase-by-phase plan and full architecture
docs/SPRINT_PLAN.md        the compressed 3-day thin-slice execution plan
docs/PROJECT_FACTS.md      pinned universe (tickers ↔ CIKs ↔ XBRL revenue tags), sector, contact
```

Today `apps/api`, `apps/web`, `packages/common`, `packages/ingestion`, and `packages/retrieval` contain
implemented code; `packages/agents` and `packages/evals` remain typed scaffolds (only `__init__.py` +
`py.typed`) awaiting their phase.

## Running it locally

Prerequisites: Python 3.12, Node ≥ 20, `uv`, `pnpm`, and Docker (via Colima on macOS — run `colima start`
first; see [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md)).

```bash
make setup       # install everything: uv sync + pnpm install + pre-commit
make dev         # docker compose up (postgres+pgvector, langfuse) + API + web
make test-fast   # unit tests only, offline, < 60s
make test        # full suite: unit + integration (needs make dev services)
make lint        # ruff + eslint
make typecheck   # mypy --strict + tsc --noEmit
make gate        # lint + typecheck + test + eval — what CI and /phase-gate run
```

What works end-to-end today: `make dev` brings up the stack, the API serves `/health` (checking the DB), and
the Next.js page renders that health status live. That is the Phase 0 walking skeleton — deliberately thin, and
the honest current extent of the running system.

---

## Limitations & honest current state

Naming the limits is the point, not an apology.

- **Only Phase 0 has passed its gate.** The Phase 0 walking skeleton — a `/health` API with DB check,
  request-id middleware, an error-envelope taxonomy, CORS, and a Next.js page that renders live health — is
  gate-passed. Phase 1 ingestion is built and a 5-company backfill loads clean, and the retrieval algorithms
  are unit-tested, but neither has passed a phase gate yet. **There is no answering, router, or verifier
  running yet**, and retrieval is not yet wired to a live index.
- **The headline capabilities are designed, not demonstrated.** The verifier, the deterministic table engine,
  the router cascade, and the deep-path agents are specified in detail in the plan and are the reason the
  project exists — but nothing about the running system proves them yet. Treat every claim about them as
  _design intent_ until `docs/METRICS.md` shows a measured result.
- **Deliberately narrow scope to start.** The pinned universe is **5 US large-cap tech companies** (AAPL, MSFT,
  NVDA, GOOGL, META), 10-K/10-Q only, amendments recorded but ignored in v1. The first golden set is
  hand-authored: **~25 questions** in the 3-day sprint slice, growing toward the full Phase-3 target of
  **100–150 items** — small `n` by design, because a human derives every gold number from source XBRL rather
  than generating it.
- **No metrics above the foundation exist.** Retrieval quality, answer faithfulness, numeric exactness, verifier
  catch-rate, cost reduction, and latency are all **not yet measured.** Any number for them in this README would
  be fabricated; there are none.
- **Known hard parts, acknowledged up front.** EDGAR HTML is genuinely hostile to parse (95% with logged
  failures is the target, not 100%); XBRL values are raw units where fiscal-vs-calendar alignment is where
  financial QA dies; and overfitting a small golden set is a real risk — hence the sealed holdout and
  eval-auditor.

### What's next

Phase 1 (current): `EdgarClient` with a ≤ 10 req/s token bucket, submissions-API filing discovery, a
two-strategy section parser, and the XBRL facts loader are implemented under TDD against committed fixtures,
and a 5-company backfill loads clean; the phase gate is still to run. From there: wire the hybrid retrieval
index + reranker over real filings (Phase 2), the golden dataset and eval harness (Phase 3), the cited
fast-path `/ask` (Phase 4), and onward to the router, deep path, and verifier that make the numbers mean
something.

---

## License

MIT — see [`LICENSE`](LICENSE). Filing data is public-domain SEC EDGAR content; XBRL facts are re-derived from
official `companyfacts` APIs.

# FilingLens

**Ask questions about SEC annual reports and inspect the filing evidence behind each answer.**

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

The local demo covers annual reports for Apple, Microsoft, NVIDIA, Alphabet, and Meta. It retrieves SEC
excerpts with hybrid search and checks supported annual monetary claims against the cited filing's XBRL facts.
The browser opens the exact excerpt and reports abstention when a proposed answer fails verification.

---

## Project status

See the [remaining implementation milestones](IMPLEMENTATION_PLAN.md#remaining-work-after-the-five-company-sprint) for the execution order and phase gates.

> Phase 0 has passed its gate. The local demo from the [three-day sprint](docs/SPRINT_PLAN.md) includes
> ingestion, hybrid retrieval, the cited ask API, the browser experience, and a verifier for selected annual
> amounts. Phase 1 is still the current formal phase.

This status table is the honest core of the README. It maps directly to the single source of truth,
[`docs/METRICS.md`](docs/METRICS.md), and the full plan in [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

**Legend:** ✅ Built (gate-passed) · 🟡 In progress · ⚪ Planned (designed, not built)

| Phase  | Name                                            | Status         | Notes                                                                                                                                 |
| ------ | ----------------------------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| **0**  | Foundations & walking skeleton                  | ✅ **Built**   | Gate passed 2026-07-08 (`phase-0-complete`). CI green on PR #1; qa-gatekeeper + code-reviewer PASS. One request flows web → API → DB. |
| **1**  | EDGAR ingestion & parsing                       | 🟡 In progress | The 25-issuer corpus covers FY2023–FY2025. Section and fact samples meet their targets. Independent review is pending.                |
| **2**  | Chunking, indexing, hybrid retrieval + reranker | 🟡 In progress | 60-query local benchmark. Hybrid recall@10 was 0.967 and warm p95 was 326 ms. Cross-encoder reranking is optional.                    |
| **3**  | Golden QA dataset, eval harness, tracing        | 🟡 In progress | Draft questions and seeded record/replay with citation recall, latency and cost. Reference answers and tracing are pending.           |
| **4**  | Fast path with the cited ask API                | 🟡 In progress | Cited JSON and SSE, stage timings and estimated token cost. Live answer scores remain pending.                                        |
| **5**  | Router cascade                                  | 🟡 In progress | Explicit annual delta questions route to a model-free calculation. The learned router and held-out evaluation remain pending.         |
| **6**  | Frontend v1                                     | 🟡 In progress | Ask form, filters for 25 issuers, streamed results, citation excerpts, XBRL evidence and local question history.                      |
| **7**  | Deep path: planner, agents, table engine        | 🟡 In progress | Typed annual, quarter and YTD calculations. Annual change questions cite both filings in the ask flow.                                |
| **8**  | Verifier, abstention, ablation study            | 🟡 In progress | The demo checks selected annual amounts with XBRL and checks qualitative answers against complete cited sentences.                    |
| **9**  | Frontend v2 + LLMOps hardening                  | 🟡 In progress | Full-section citation highlighting, annual risk-factor comparison, and a tested PostgreSQL restore runbook.                           |
| **10** | Ship: deploy, README, demo, writeup             | 🟡 In progress | Fresh local checkout, migrations and build verified. Hosted release and walkthrough remain pending.                                   |

---

## Architecture

The diagrams describe the full design. In the local demo, the ask API uses hybrid retrieval, cited
synthesis, and deterministic verification. A separate `/calculate` request reads exact XBRL facts from PostgreSQL and returns a Decimal result with filing provenance for each operand.

The local implementation follows these request paths:

```mermaid
flowchart LR
    SEC[SEC EDGAR filings and XBRL] --> Build[Parse, chunk and embed]
    Build --> PG[(PostgreSQL and pgvector)]
    Web[Next.js workspace] --> Ask[FastAPI ask]
    Web --> Risks[Source viewer and Item 1A comparison]
    Ask --> Search[Scoped dense and lexical retrieval]
    Search <--> PG
    Search --> Answer[Cited synthesis and verification]
    Search --> Delta[Annual comparison with verified operands]
    Delta --> Calc[Decimal calculation engine]
    Plan[Typed calculation API and CLI] --> Calc
    Calc <--> PG
    Risks <--> PG
```

The full design combines two pipelines at one Postgres datastore:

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
2. **Fast path** _(Phase 4)._ Hybrid retrieval and cross-encoder reranking feed a small model
   (Haiku). The model cites chunks with `[accession:section:chunk_index]` tags and can abstain.
   The planned semantic cache will replay near-duplicate questions.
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
  through `EdgarClient`, which applies the project's rate limit and contact header.
- **Retrieved filing text will be treated as untrusted data, never instructions** _(prompt-injection posture,
  binding on the retrieval/answer path as it is built)_.
- **Audit trail:** conventional commits + `phase-N-complete` tags and an append-only `docs/METRICS.md`
  scoreboard are in force today; Langfuse tracing + a cost meter on every LLM/retrieval/agent step are wired in
  Phase 3, once there are pipeline steps to trace.

---

## Hugging Face NLP task mapping

The complete designed system maps onto eight Hugging Face task families. This is what makes FilingLens a
breadth-of-NLP project. "Phase" is where the component is built —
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

> The following foundation metrics are from the Phase 0 gate. The
> [scoreboard](docs/METRICS.md) also records later corpus and verifier checks.

| Date       | Phase | Metric                                                | Target   | **Actual**                 | n         |
| ---------- | ----- | ----------------------------------------------------- | -------- | -------------------------- | --------- |
| 2026-07-07 | 0     | PR CI wall time                                       | ≤ 10 min | **~1.6 min**               | —         |
| 2026-07-07 | 0     | `make test-fast` (offline unit suite)                 | ≤ 60 s   | **0.9 s**                  | 29 tests  |
| 2026-07-07 | 0     | Backend coverage (common + api)                       | ≥ 85%    | **98.5% CI / 96.7% local** | 180 stmts |
| 2026-07-07 | 0     | Lint / type errors (ruff, mypy --strict, eslint, tsc) | 0        | **0**                      | —         |

Phase 0 gate summary: 30 tests passed / 1 integration-skipped offline (29 of which run under `make test-fast`) ·
coverage 96.7% local (98.5% CI with the pgvector service) · qa-gatekeeper **PASS** · code-reviewer **APPROVED**.

Golden-set quality scores are pending the completed hand-authored dataset and a recording.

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
│   ├── api/          FastAPI health, JSON ask, and SSE ask endpoints
│   └── web/          Next.js ask form and filing evidence panel
└── packages/
    ├── common/       Settings, logging, retrieval contracts, Decimal money
    ├── ingestion/    EDGAR client, section parser, XBRL loader, backfill
    ├── retrieval/    Chunking, pgvector, full-text search, RRF, reranking
    ├── agents/       Context assembly, synthesis, citations, and verification
    └── evals/        Golden drafts, validation, recording, replay, and scores
docs/METRICS.md            living scoreboard — current phase, targets vs actuals, threshold log
IMPLEMENTATION_PLAN.md     phase-by-phase plan and full architecture
docs/SPRINT_PLAN.md        the compressed 3-day thin-slice execution plan
docs/PROJECT_FACTS.md      pinned universe (tickers ↔ CIKs ↔ XBRL revenue tags), sector, contact
```

## Running it locally

Install Python 3.12, Node 20.19 or Node 22.12 and later, `uv`, `pnpm`, and Docker. Start Docker before running
the app. On macOS with Colima, see [the environment notes](docs/ENVIRONMENT.md).

1. Run `make setup` and copy `.env.example` to `.env` if you are starting from a fresh clone.
2. Set `ANTHROPIC_API_KEY` in `.env` to enable the answer model. Set an EDGAR contact in
   `EDGAR_USER_AGENT` before ingesting filings.
3. Run `make dev`. It starts Postgres, applies migrations, and launches the API and web app.
4. Run `make backfill` from a second terminal if the database is empty. Open
   [localhost:3000](http://localhost:3000) and choose an example question to try the ask flow.

`POST /ask` returns JSON. `POST /ask/stream` sends heartbeats while the pipeline runs and
emits the final answer or abstention after verification.

To include older annual filings from SEC submission archives, run
`make backfill ARGS="--since-fy 2023"` for all five companies, or
`uv run --group models python -m ingestion.backfill --ticker META --since-fy 2023`
for one company. The lower bound applies to the filing's fiscal year. Comparative
facts reported in a selected filing retain their original periods. Existing chunks
are reused on repeat runs. To discover newer filings, use
`make backfill ARGS="--since-fy 2023 --refresh-feeds"`. This refreshes submissions,
the historical submission pages selected for the run, and companyfacts. Each issuer's
refreshed responses enter the cache together after its backfill succeeds. Later runs
read that snapshot and reuse cached filing documents.

The `filing_amendments` table records 10-K/A and 10-Q/A metadata by accession for
every amendment observed on the submissions pages read, including earlier years.
Only original filings enter the search index.

For quarterly filings, run `make backfill ARGS="--form 10-Q --since-fy 2026"`.
This indexes Part I and Part II separately. Each filing contributes current
quarter-end balances and durations whose dates match the reported quarter or
year-to-date window. For Q2 and Q3, the ledger uses separate period labels
such as `Q2` and `Q2_YTD`. The answer verifier currently supports annual
numeric lookups.

To ingest the original 25-issuer corpus for FY2023–FY2025, run both forms:

```sh
make backfill UNIVERSE=phase1 ARGS="--form 10-K --since-fy 2023 --through-fy 2025"
make backfill UNIVERSE=phase1 ARGS="--form 10-Q --since-fy 2023 --through-fy 2025"
```

Repeat backfills reuse existing sections. Use `--rebuild-sections` to apply a
parser update to a previously indexed filing.

## Evaluation

Run `make eval-ingestion` with the Phase 1 corpus and FY2026 quarterly demo data
to score the labeled section boundaries and source fact sample.
See the [ingestion references](packages/ingestion/tests/fixtures/phase1/README.md).

Run `make eval-corpus` against the seeded PostgreSQL database and cached retrieval
models. It checks eight public SEC fixture cases from the original five-issuer sprint, reports exact
figure retrieval at rank eight, and checks whether the verifier accepts the known-correct
claims. The verifier also exercises six corruptions per accepted control.
The fixture run uses no model API calls.

Run `make eval-retrieval ARGS='--torch-threads 4 --rerank-k 20'` against the
full local corpus to score dense, FTS, hybrid and reranked retrieval on 60 labeled
section queries. The answer API uses hybrid ranking by default. Set `ANSWER_RERANK_ENABLED=true`
to add cross-encoder reranking over 20 candidates, configurable with
`ANSWER_RERANK_CANDIDATE_K`.

The [25-question draft](packages/evals/drafts/golden_draft.jsonl) is ready for the maintainer to
fill from source XBRL using the [authoring guide](packages/evals/drafts/README.md).
After authoring, validate the file and check its accessions against the corpus. Run a paid
recording explicitly, then rerun the scores offline with the saved answers.

```bash
uv run python -m evals validate packages/evals/golden/golden_v1.jsonl --check-corpus
make eval-full  # calls the running ask API and can incur model charges
make eval       # scores the saved replay offline
```

Scores are numeric exactness for USD and USD/share, filing citation precision by accession,
citation recall, and correct abstention on unanswerable items. Reports carry the
model IDs, prompt hashes and denominators. Recordings with token cost and latency
also report mean cost and p95 latency. Pass `EVAL_ARGS='--subset 20 --seed 42'` to
both Make commands for the same seeded sample. The [scoreboard](docs/METRICS.md) records measured results.

Open **Compare risk factors** in the app to compare Item 1A in two annual
filings from the same issuer. The comparison shows added, removed and updated
passages with both SEC filing links. Local BGE embeddings and word overlap
align the indexed passages.

Run `make load-ask` to exercise 20 concurrent in-process HTTP requests against
the seeded database with real retrieval and scripted synthesis. The default
three-batch run checks each cited amount and uses zero model API calls.

See the [backup and restore runbook](docs/BACKUP_RESTORE.md) for recovering the
local PostgreSQL corpus.

## Filing fact calculations

In the ask workspace, choose **Apple revenue change** to compute the difference
between FY2023 and FY2024. This route finds a matching amount and filing excerpt
for each period before computing the delta. It uses zero model API calls.

With the corpus loaded, submit a validated plan to `POST /calculate` or save
the same JSON to `plan.json` and run
`uv run python scripts/calculate_filing_facts.py plan.json`.

```json
{
  "operation": "delta",
  "inputs": [
    {
      "ticker": "AAPL",
      "fiscal_year": 2023,
      "accession": "0000320193-23-000106",
      "metric": "revenue"
    },
    {
      "ticker": "AAPL",
      "fiscal_year": 2024,
      "accession": "0000320193-24-000123",
      "metric": "revenue"
    }
  ]
}
```

The result is `"7750000000"` USD with the reported dates, metric values, SEC
accessions and XBRL tags for both inputs. Omit `fiscal_period` to select
`FY`, or set it to `Q1`, `Q2`, `Q3`, `Q2_YTD` or `Q3_YTD` with the
corresponding 10-Q accession. Durations include their start and end dates.
Operations include `value`, `sum`,
`delta`, `growth_pct` and `ratio`. Delta and growth take the earlier value
first. Ratio takes the denominator first. The calculation uses no model API call.

## Demo scope

- The verifier supports consolidated annual revenue, net income, operating income, R&D
  expense, total assets, and diluted EPS. It checks the quoted amount against the same
  annual filing's XBRL fact and shows the raw value and tag alongside the answer.
- Qualitative answers use complete number-free sentences found in the cited excerpt.
  The demo abstains when any proposed claim fails verification.
- The cited `/ask` flow supports explicit annual changes. Quarterly numeric answers, broader analytical questions and paraphrase verification remain in the plan.
  The [implementation plan](IMPLEMENTATION_PLAN.md) covers formal phases, the router,
  analytical agents, tracing, ablation studies, and deployment.

## License

MIT — see [`LICENSE`](LICENSE). Filing data is public-domain SEC EDGAR content; XBRL facts are re-derived from
official `companyfacts` APIs.

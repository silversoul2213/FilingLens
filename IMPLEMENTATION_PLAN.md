# FilingLens — Implementation Plan

A phase-gated, test-driven plan for building a verified financial-filings analyst:
hybrid RAG + agent pipeline over SEC EDGAR where every numeric claim is re-derived
from source XBRL data and cited, or the system explicitly abstains.

**How to read this file:** never load the whole plan into a session. Read §1 once at
the start of the project, then in each session read only the current phase (tracked at
the top of `docs/METRICS.md`) plus §2 and §5 when relevant.

---

## Remaining work after the five-company sprint

Updated 2026-12-14. Phase 0 has passed its gate. The local demo already runs annual
filings through hybrid retrieval, a cited answer, XBRL verification and a web source
panel. The phase checklists below retain their original targets. Current measurements
and sample sizes are in [the scoreboard](docs/METRICS.md).

| Order                                         | Work to execute                                                                                                                                                                                                                                                                                                                                                                                                                         | Evidence needed to close it                                                                                                                                                                                                                                        |
| --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1 · Ingestion (Phase 1)                       | Annual and quarterly backfills support the original 25 issuers. Section and fact samples pass locally. Complete independent verification.                                                                                                                                                                                                                                                                                               | Backfill three fiscal years across 25 issuers in under 60 min and repeat without duplicates. Check at least 50 labeled sections across 10 filings and 40 hand-checked XBRL values across at least two issuers. Meet the original 95% section and 98% fact targets. |
| 2 · Retrieval and reference data (Phases 2–3) | The 60-query development benchmark measures dense, lexical, fused and reranked retrieval. Improve reranker lift and latency. Complete the 25 human-authored sprint answers, then expand the stratified dataset and seal the holdout.                                                                                                                                                                                                    | Publish recall@10, MRR@10, nDCG@5 and warm p95 for each retrieval configuration. Validate the split, source citations and at least 20 unanswerables. Add the faithfulness judge, trace/cost recording and CI replay.                                               |
| 3 · Fast answers and web (Phases 4 and 6)     | The ask flow returns estimated model cost, saves local question history and highlights the cited spans in a full-section viewer. Record a live development run after model spend approval. Add filter-scoped caching and accessibility checks.                                                                                                                                                                                          | Report answer quality, abstention, cost and warm/cached latency. Exercise a cited answer through the browser and inspect its source span.                                                                                                                          |
| 4 · Routing and calculations (Phases 5 and 7) | The typed calculation API and CLI compute values, sums, deltas, growth and ratios with SEC provenance. Explicit annual delta requests resolve both source filings and route to the calculation engine. Build broader planning and the learned router. Train the classifier after its human-reviewed training and test sets exist.                                                                                                       | Check both source periods for every derived value. Run the 10 deep-path scenarios and report held-out router accuracy, macro-F1 and numeric misroutes.                                                                                                             |
| 5 · Verification (Phase 8)                    | Add prose entailment, bounded regeneration and a 40-answer perturbation set. Run the four combinations of router and verifier on the same development questions.                                                                                                                                                                                                                                                                        | Publish catch rate, false-positive rate, faithfulness, numeric accuracy, cost and latency. Run the sealed holdout for the first time at the Phase 8 gate.                                                                                                          |
| 6 · Operations and release (Phases 9–10)      | The source viewer highlights citation spans in full filing sections. The risk-factor view compares annual Item 1A passages. Build the run inspector. A local 20-request concurrency smoke passes with scripted synthesis. Add budgets, rate limits, and nightly regression checks. The PostgreSQL backup/restore runbook has passed a fresh local restore drill. Then deploy the demo, verify a fresh setup and record the walkthrough. | Verify five scripted queries on the hosted stack, five green nightlies, the 20-user load check, and the 15-minute fresh-machine setup. Publish measured results and release tags.                                                                                  |

Phase 1 scored 60/60 on the labeled section sample and 47/47 on the
transcribed XBRL sample. Run `make eval-ingestion` to reproduce both results.
The formal gate still requires independent QA and code review. Quarterly
numeric answers still need a period-aware request and verifier.

Phase 2 measured hybrid recall@10 of 0.967 and warm p95 of 326 ms with
the scoped lexical fallback. Reranking 20 candidates lowered nDCG@5 from
0.7919 to 0.7543 and raised warm p95 to 2.47 s. The answer API defaults
to hybrid ranking and offers reranking through configuration. Phase 3 includes seeded record and replay subsets with latency,
cost and citation recall. Phase 7 can execute exact-accession annual, quarter and year-to-date
calculations through `POST /calculate`. The `/ask` route also computes explicit
annual changes after resolving exact citations for both operands. Broader
analytical forms still need a planner.

---

## 1. Operating manual — how Claude Code runs this plan

### 1.1 Session ritual

1. Start of session: check `docs/METRICS.md` header for the current phase and open
   that phase's section here. Pick exactly one unchecked task.
2. For any non-trivial task, enter **plan mode**, produce a short design (files to
   touch, tests to write, edge cases), and get it approved before editing.
3. Execute the TDD loop (below). One task, one or two commits.
4. Invoke `@agent-qa-gatekeeper` on the completed task. Fix everything it blocks on.
5. Check the task off in this file, note anything learned, `/clear`, next task.

### 1.2 The TDD loop (non-negotiable)

```
red:      write failing test(s) that specify the behavior
verify:   run them — they must fail for the RIGHT reason (assertion, not import error)
commit:   test(scope): <behavior specified>
green:    minimal implementation until tests pass
refactor: clean up while green; run make test-fast
commit:   feat|fix(scope): <what changed>
verify:   @agent-qa-gatekeeper reviews the task
```

Rules that make TDD real rather than theater:

- A test written after the implementation is documentation, not TDD. If you catch
  yourself implementing first, stash the implementation, write the test, watch it
  fail, then restore.
- Tests assert **behavior at a boundary** (function contract, API contract, metric
  value), not implementation details (internal call order, private attributes).
- Every bug found later gets a regression test _before_ the fix.
- Deleting/skipping/xfail-ing a test or lowering a threshold requires an explicit
  human decision recorded in `docs/METRICS.md` → Threshold & test changelog.

### 1.3 Phase gates

A phase ends only via `/phase-gate <N>`, which runs: `make gate` (lint, typecheck,
full tests, dev-subset eval) → metrics vs targets → `@agent-qa-gatekeeper` →
`@agent-code-reviewer` on the phase diff → `@agent-eval-auditor` if evals/prompts/
thresholds changed → record actuals in `docs/METRICS.md` → commit
`chore(phase-N): gate passed` → tag `phase-N-complete`.

Any FAIL from any check restarts the gate after fixes. No partial passes. If a target
is unreachable, the phase does not silently ship — the target is renegotiated with the
human and the change is logged.

### 1.4 Monitoring & audit trail

- **Runtime:** every LLM call, retrieval, and agent step traced in Langfuse with
  request IDs; cost meter on every request.
- **Progress:** `docs/METRICS.md` is the single scoreboard — current phase, per-phase
  targets vs actuals with dates, ablation results, threshold changelog.
- **History:** conventional commits + `phase-N-complete` tags; nightly eval workflow
  appends results so regressions are visible within a day.
- **Hard guardrails (hooks, not prose):** writes to `packages/evals/golden/**` are
  blocked by a PreToolUse hook; every edited file is auto-formatted by a PostToolUse
  hook. Hooks are law; CLAUDE.md is guidance.

### 1.5 Parallelism (optional, weeks 7–11)

Frontend and backend phases that don't share files may run in parallel Claude Code
sessions using git worktrees (`git worktree add ../filinglens-web feature/web-v2` or
Claude Code's `--worktree`). Each worktree session follows the same ritual. Merge
order: backend contract first, then frontend consuming it. Never two sessions in the
same worktree.

### 1.6 Cost discipline (student budget)

- Development runs on the Claude Max plan via Claude Code — no API cost.
- Runtime/eval API calls use small purchased credits: Haiku for the fast path and
  synthesis drafts during development, Sonnet only where the plan says so.
- CI never calls live LLMs: unit/integration tests use recorded cassettes; the CI
  eval job runs in replay mode. `make eval-full` (live) is manual and announced.
- Small models (embedder, reranker, NLI, router) run locally on CPU during dev;
  deploy them to Modal free tier or the API host later.

---

## 2. North-star metrics

Initial targets. Baselines are measured in Phase 3–4; targets may be _ratcheted up_
freely and _lowered_ only via the changelog process. Actuals live in `docs/METRICS.md`.

| Area      | Metric                                                     | Target            |
| --------- | ---------------------------------------------------------- | ----------------- |
| Ingestion | Section extraction accuracy (labeled fixture set)          | ≥ 95%             |
| Ingestion | XBRL fact exact-match vs hand-checked values               | ≥ 98%             |
| Retrieval | recall@10, hybrid (retrieval golden set)                   | ≥ 0.85            |
| Retrieval | Reranker nDCG@5 lift over fused order                      | ≥ +10%            |
| Retrieval | P95 retrieve+rerank latency (warm)                         | < 500 ms          |
| Router    | Held-out accuracy / macro-F1                               | ≥ 0.90 / ≥ 0.85   |
| Router    | Numeric queries misrouted to fast path                     | ≤ 5%              |
| Cascade   | Queries resolved without a frontier model                  | ≥ 60%             |
| Answers   | Numeric exactness, numeric slice (deep path)               | ≥ 0.95            |
| Answers   | Faithfulness post-verifier (dev suite)                     | ≥ 0.92            |
| Answers   | Citation precision                                         | ≥ 0.90            |
| Answers   | Correct abstention on unanswerable set                     | ≥ 0.85            |
| Verifier  | Catch rate on perturbation (injected-error) set            | ≥ 0.90            |
| Verifier  | False-positive rate on known-good answers                  | ≤ 0.10            |
| Cost      | Blended cost reduction vs all-frontier baseline (ablation) | ≥ 70%             |
| Latency   | Fast path P95 / deep path P95                              | ≤ 3 s / ≤ 20 s    |
| Eng       | Coverage: backend core packages / web components           | ≥ 85% / ≥ 80%     |
| Eng       | mypy --strict, tsc, ruff, eslint                           | 0 errors          |
| Eng       | PR CI wall time / `make test-fast`                         | ≤ 10 min / ≤ 60 s |

---

## 3. Architecture recap

Offline: EDGAR (submissions + companyfacts JSON APIs) → parser (HTML sections, XBRL
facts) → section-aware chunks → indexes (pgvector dense + Postgres FTS + normalized
facts tables). Online: query → fine-tuned router → **fast path** (hybrid retrieve →
cross-encoder rerank → small-model cited answer, semantic cache) or **deep path**
(planner → retrieval agent + deterministic table agent over facts → synthesizer →
verifier: per-claim NLI + numeric re-derivation with retry, else abstain). Everything
traced; eval harness + golden dataset gate every phase.

Key design stances (defend these in interviews): small specialized models where they
suffice; the LLM narrates but never computes; verification is a separate adversarial
step; a query DSL executed by pandas instead of LLM-generated code; evals exist
_before_ the features they measure.

---

## 4. Repo layout & stack rationale

```
filinglens/
├── CLAUDE.md  .claude/  IMPLEMENTATION_PLAN.md  docs/METRICS.md
├── Makefile  docker-compose.yml  .github/workflows/{ci,nightly-eval}.yml
├── apps/
│   ├── api/        # FastAPI: routers/ services/ repos/ + alembic/ + tests/
│   └── web/        # Next.js App Router: app/ components/ lib/ e2e/ + CLAUDE.md
└── packages/
    ├── common/     # settings, logging, cost meter, shared pydantic models
    ├── ingestion/  # edgar_client, section_parser, xbrl_facts, backfill CLI
    ├── retrieval/  # chunker, embedder, hybrid_search, reranker
    ├── agents/     # router/, planner, retrieval_agent, table_agent (DSL), synthesizer, verifier
    └── evals/      # metrics/, runner CLI, golden/ (FROZEN), holdout/ (SEALED), perturbation/
```

| Choice                                     | Why                                              |
| ------------------------------------------ | ------------------------------------------------ |
| uv workspace + pnpm workspace, one repo    | single clone, shared CI, matches team monorepos  |
| Postgres for vectors + FTS + facts + cache | one datastore; hybrid search without extra infra |
| Plain Python agent loop, no LangChain      | typed, debuggable, interview-defensible          |
| Query DSL → pandas, never code-gen         | deterministic, unit-testable, no exec risk       |
| respx / recorded cassettes for LLM+HTTP    | offline deterministic tests, $0 CI               |
| Langfuse (self-host compose profile)       | traces, cost, prompt versions — free             |
| MiniCheck (flan-t5-large) for NLI          | purpose-built claim checker, runs on CPU         |

---

## 5. Eval governance (read before touching anything in packages/evals)

1. `golden/` is **frozen** after Phase 3 sign-off. A PreToolUse hook blocks writes.
   Legitimate change = human sets `ALLOW_GOLDEN_EDITS=1` for the session → edit →
   `@agent-eval-auditor` reviews → version bump note in `docs/METRICS.md`. Additions
   are add-only files (`golden_v2_additions.jsonl`), never edits to shipped items.
2. `holdout/` is **sealed**: 20% split created in Phase 3, never read during
   development, executed only inside phase gates from Phase 8 onward. Dev-vs-holdout
   gap > 10 points = overfitting flag → eval-auditor investigation.
3. Golden answers are derived from XBRL/filings by hand (with the table engine as a
   calculator at most) — never generated by the pipeline under test.
4. Every metric implementation has known-answer unit tests before it is trusted.
5. Prompts must never reference golden entities/IDs; eval-auditor greps for leakage.
6. Report exact n alongside every percentage; fix seeds; two runs of the replay suite
   must produce identical scores.

---

## 6. Phases

Format per phase: Objective · Build · Tests first · Exit gate · Targets · Watch out.
Estimated calendar assumes ~15 focused hrs/week. Check tasks off as `[x]`.

---

### Phase 0 — Foundations & walking skeleton (week 1)

**Objective:** a cloneable monorepo where `make gate` passes, CI is green, and one
request flows web → API → DB.

**Build**

- [x] uv workspace (apps/api + packages/*), pnpm workspace (apps/web), Makefile with
      every target promised in CLAUDE.md (stubs allowed for eval targets).
- [x] docker-compose: `pgvector/pgvector:pg16`, optional `langfuse` profile; volumes;
      healthchecks. `.env.example` with every variable documented.
- [x] Tooling: ruff (lint+format), mypy --strict, pytest + coverage, eslint,
      prettier, tsc, Vitest + RTL + MSW, Playwright; pre-commit (ruff, prettier).
- [x] FastAPI skeleton: `/health` (checks DB), pydantic-settings config, structlog
      JSON logging with request IDs, error handler taxonomy.
- [x] Next.js shell: one page showing API health via TanStack Query.
- [x] GitHub Actions `ci.yml`: path-filtered api/web jobs (lint → typecheck → tests
      → coverage artifact) + e2e smoke on main; caching for uv/pnpm.
      (Web coverage artifact deferred to Phase 6 with its ≥80% target; backend uploads one.)
- [x] `docs/METRICS.md` scoreboard initialized; `.claude/` kit committed.

**Tests first**

- [x] `test_health_endpoint_reports_db_status` (httpx AsyncClient, DB up and down).
- [x] `test_settings_fail_fast_on_missing_required_env`.
- [x] Web: health badge component test (MSW ok/error states).
- [x] Playwright smoke: page loads against compose stack, shows "api: ok".

**Exit gate:** CI green on a real PR; fresh-clone `make setup && make dev && make
test` works; gatekeeper + code-reviewer PASS.

**Targets:** PR CI ≤ 10 min · `make test-fast` ≤ 60 s · 0 lint/type errors.

**Watch out:** uv workspace member paths; Node ≥ 20; don't gold-plate the shell UI.

---

### Phase 1 — EDGAR ingestion & parsing (weeks 1–2)

**Objective:** for a 25-company universe (one sector, e.g. semiconductors), reliably
fetch 10-K/10-Q filings, extract clean sections, and load normalized XBRL facts.

**Build**

- [x] `EdgarClient`: httpx, token-bucket ≤ 10 req/s, `User-Agent: FilingLens/<ver>
(<your email>)`, retries with backoff + jitter, on-disk raw cache keyed by URL.
- [x] Universe config (tickers ↔ CIKs) + submissions-API filing discovery
      (10-K, 10-Q, ignore amendments in v1 but record them).
- [x] `SectionParser`: primary-doc HTML → canonical sections (Item 1, 1A, 2, 3, 7,
      7A, 8 for 10-K; Part I Items 1–4 / Part II for 10-Q). The parser uses heading
      order on normalized text and consults linked annual contents when the
      heading order is ambiguous. Output:
      section id, title, char span into normalized doc, text.
- [x] `XbrlFacts` loader: companyfacts JSON → `facts` table (cik, tag, unit, fiscal
      year, fiscal period, start/end dates, value as Decimal, accession, frame),
      deduped by (accn, tag, period, unit).
- [x] Persistence: `filings`, `sections`, `facts` tables + Alembic migration;
      idempotent upserts; `backfill` CLI with progress + structured logs.

**Tests first**

- [x] Commit 5 real fixture filings (mix of eras/formats — EDGAR data is public
      domain) + hand-labeled expected sections as JSON expectation files.
- [x] `test_rate_limiter_never_exceeds_10_rps` (property test, fake clock).
- [x] `test_client_retries_on_5xx_and_gives_up_after_n` (respx).
- [x] Per-fixture section tests: exact boundaries vs labels + text-hash snapshot.
- [x] Property tests: sections non-overlapping; spans reconstruct source text.
- [x] XBRL: 40+ hand-checked values across 2 companies (read them off the actual
      filings yourself) → exact-match tests, including a fiscal≠calendar company.
- [x] `test_backfill_is_idempotent` (run twice → identical row counts).

**Exit gate:** full backfill (25 companies × 3 fiscal years) completes locally;
zero rate-limit violations in logs; gatekeeper + code-reviewer PASS.

**Targets:** section accuracy ≥ 95% on ≥ 50 labeled sections across ≥ 10 filings ·
XBRL exact-match ≥ 98% on the hand-checked sample · backfill < 60 min · idempotent.

**Watch out:** EDGAR HTML is genuinely hostile (this is the blog post). Timebox
parser polish; 95% with failures logged beats 100% and week 4. XBRL values are raw
units — never assume thousands/millions scaling. Respect sec.gov fair-access rules.

---

### Phase 2 — Chunking, indexing, hybrid retrieval + reranker (week 3)

**Objective:** given a query, return the right chunks — measured, not vibes.

**Build**

- [ ] Section-aware chunker: ~800-token targets, 100 overlap, sentence-boundary
      splits, metadata (ticker, cik, form, fiscal_year, section, char span).
- [ ] `Embedder` protocol + sentence-transformers impl (bge-m3, or bge-small-en-v1.5
      if CPU-bound); batching; normalized vectors; dimension from config.
- [ ] pgvector column + HNSW index; Postgres FTS (tsvector + websearch_to_tsquery).
- [ ] Hybrid search: reciprocal rank fusion (k=60) over dense + FTS with metadata
      filters (ticker, form, fiscal_year, section).
- [ ] `Reranker` protocol + cross-encoder impl (bge-reranker-v2-m3): rerank top-50 →
      top-8.
- [ ] **Retrieval golden set** (before wiring hybrid): 60–80 (query → expected
      section/chunk) pairs authored from the fixture corpus, stratified by section
      type. Lives in `packages/evals/golden/retrieval.jsonl`.
- [ ] `evals run --suite retrieval`: recall@k, MRR@10, nDCG@5, latency; thresholds
      asserted; baselines (dense-only, FTS-only) recorded once in METRICS.md.

**Tests first**

- [ ] Chunker property tests: max token bound; offsets reconstruct source; no
      mid-word splits; metadata present.
- [ ] Deterministic `FakeEmbedder` (seeded hash → vector) for all unit tests.
- [ ] Integration: tiny corpus in dockerized PG → known query returns known chunk;
      filters actually filter.
- [ ] Retrieval eval runner asserts thresholds (marked `integration`).

**Exit gate:** retrieval suite green with thresholds; baselines vs hybrid vs
+reranker table in METRICS.md; gatekeeper + code-reviewer + eval-auditor
(retrieval golden set review) PASS.

**Targets:** recall@10 ≥ 0.85 hybrid · reranker nDCG@5 lift ≥ +10% · P95 retrieve+
rerank < 500 ms warm · full-corpus index build < 10 min.

**Watch out:** tokenizer used for chunk sizing must match the embedder's; model
weights cached outside git; HNSW build params documented.

---

### Phase 3 — Golden QA dataset, eval harness, tracing (week 4)

**Objective:** the measurement system exists before the system it measures.
This phase is the portfolio crown jewel — do not rush it.

**Build**

- [ ] Golden schema (pydantic): id, question, type ∈ {lookup, numeric, multi_filing,
      comparative, unanswerable}, gold_answer, gold_numeric {value, unit, scale,
      tolerance_pct}, gold_citations [{accession, section}], difficulty, author note.
- [ ] Author 100–150 items, stratified, ≥ 20 unanswerable (plausible but absent from
      the corpus). Numbers derived from XBRL by hand. Timebox: 3 evenings, ~40/each.
- [ ] Split 80/20 → `golden/` (dev) and `holdout/` (sealed, §5).
- [ ] Metrics library (pure functions): numeric_exact (unit+scale aware, tolerance),
      citation precision/recall, faithfulness via `FaithfulnessJudge` protocol
      (MiniCheck flan-t5-large impl), abstention correctness.
- [ ] Runner CLI: `evals run --suite dev --subset 40 --mode replay|live` → JSON +
      markdown report; per-type breakdown; exact n everywhere; seeded.
- [ ] Langfuse wired: trace decorator on LLM/retrieval/agent calls; cost meter
      (token counts × price table) attached to traces and API responses.
- [ ] CI: `eval-subset` job (replay mode) on PRs touching prompts/agents/evals;
      `nightly-eval.yml` full dev suite, fails on > 3-point regression.

**Tests first**

- [ ] Known-answer tests for every metric branch: "$1.2B" vs 1_200_000_000 (scale)
      → match; tolerance edges; citation partial overlap; NLI premise/hypothesis
      direction (a deliberately contradicted claim must score unfaithful).
- [ ] Golden schema validation test over all files; duplicate-id test.
- [ ] Runner smoke on committed 3-item mini-suite; determinism test (same seed →
      identical report twice).

**Exit gate:** `@agent-eval-auditor` signs off the dataset (leakage sweep,
distribution, unanswerable quality); golden/ frozen (hook live); baseline eval run
recorded (scores will be low — that is the point); gatekeeper + reviewer PASS.

**Targets:** n ≥ 100 dev + sealed holdout · ≥ 20 unanswerable · metric comparator
branch coverage 100% · dev-subset replay run ≤ 15 min · determinism verified.

**Watch out:** authoring requires actually reading filings — schedule it like a
workout, not "when inspired". Do not generate golden answers with any LLM pipeline.

---

### Phase 4 — Fast path: baseline RAG answerer, cache, /ask API (week 5)

**Objective:** a cited answer over HTTP, contract-first, measured against Phase 3.

**Build**

- [ ] Contract first: OpenAPI for `POST /ask` {question, filters?} → SSE stream of
      {token} events + terminal {citations[], meta{path, model, cost_usd,
      latency_ms, cached}}; error and abstain response shapes.
- [ ] `AnswerService` (fast): retrieve → rerank → prompt with strict citation format
      `[accession:section]` → Haiku; structured citation parser; refuse-if-no-
      support instruction.
- [ ] Semantic cache: exact hash + embedding similarity ≥ 0.97 within identical
      filters → replay with `cached: true`; Postgres-backed; TTL + invalidation on
      reingest.
- [ ] Prompt registry: prompts as versioned files in `packages/agents/prompts/`,
      hash logged to Langfuse per call.
- [ ] `make api-types` → openapi-typescript output consumed later by web.

**Tests first**

- [ ] Contract tests generated/handwritten from the OpenAPI schema (shapes, SSE
      framing, error cases).
- [ ] `AnswerService` units with FakeRetriever + recorded LLM cassettes: happy path,
      no-relevant-chunks → abstain, malformed-citation → repair-or-drop.
- [ ] Citation parser property tests (never emits citations absent from context).
- [ ] Cache: hit, miss, near-duplicate hit, different-filters miss, invalidation.

**Exit gate:** dev-subset eval (lookup slice) meets targets below; cost per query
visible in traces and response meta; gatekeeper + reviewer PASS (reviewer focus:
prompt-injection posture — retrieved text is data).

**Targets (lookup slice, dev):** faithfulness ≥ 0.80 · citation precision ≥ 0.85 ·
P95 ≤ 3 s warm · cached replay < 300 ms · $/query logged with n.

**Watch out:** never cache across different filters; SSE + proxies need heartbeats;
log prompts hashes, not full user text, at info level.

---

### Phase 5 — Router cascade (week 6)

**Objective:** a small classifier decides fast vs deep, with a fail-safe default.

**Build**

- [ ] Query taxonomy + labeling guideline doc (with 3 examples per class).
- [ ] v0 heuristic router (rules/regex) to unblock end-to-end wiring.
- [ ] Labeled set: 400–500 queries — rephrasings of dev questions + LLM-generated
      candidates **individually human-reviewed** (mark provenance) + 80-item
      held-out router test set, stratified.
- [ ] Fine-tune DistilBERT/ModernBERT-base classifier; training script (seeded,
      config-driven) + model registry dir with version + metrics card.
- [ ] `Router` protocol impl with confidence threshold; below threshold or any
      `numeric` signal → deep path (fail-safe direction is _expensive_, not wrong).
- [ ] Wire into `/ask`; `meta.path` + router confidence in traces.

**Tests first**

- [ ] Heuristic router unit tests (goldens per class).
- [ ] Training smoke test: 2 epochs on 32 examples, deterministic, saves artifact.
- [ ] Held-out accuracy/F1 asserted in an integration-marked test.
- [ ] Fail-safe tests: low confidence → deep; "what was revenue" → never fast-path'd
      to an uncited answer.

**Exit gate:** cascade live behind `/ask`; router metrics card committed;
gatekeeper + reviewer PASS; eval-auditor PASS (labeled data provenance + leakage
check between router training set and answer golden set).

**Targets:** held-out accuracy ≥ 0.90, macro-F1 ≥ 0.85 · numeric→fast misroutes
≤ 5% · fast-path share ≥ 60% on a 100-query realistic replay log · router latency
≤ 30 ms CPU.

**Watch out:** class imbalance (weight or augment); the misroute _direction_ matters
more than accuracy — tune the threshold on the cheap-mistake side.

---

### Phase 6 — Frontend v1: the ask experience (week 7)

**Objective:** a clean, tested UI: ask → streamed cited answer → inspect sources.

**Build**

- [ ] Ask page: input with example prompts, streamed answer rendering, citation
      chips inline, source panel (section text, cited span highlighted), meta badge
      (path · model · latency · cost · cached), abstention state design, local
      history.
- [ ] Generated API client from `make api-types`; zod-parse all responses at the
      boundary; typed SSE reader with abort.
- [ ] MSW handler set mirroring the full contract (happy, abstain, error, slow).
- [ ] Error/loading/empty states; keyboard navigation for citations; axe pass.

**Tests first**

- [ ] Component tests: stream renderer (token batching), citation chip → panel,
      meta badge permutations, abstention view.
- [ ] MSW integration tests for all contract states.
- [ ] Playwright: mocked-backend suite (fast, runs in CI) + 1 live smoke against
      compose stack (main branch only).
- [ ] a11y: axe checks on ask page in CI.

**Exit gate:** e2e suite green in CI; gatekeeper + code-reviewer PASS (reviewer
focus: no `any`, XSS-safe rendering of model output, no secrets in client).

**Targets:** web component coverage ≥ 80% · mocked e2e suite < 5 min · LCP < 2.5 s
on local prod build · 0 ts/eslint errors · 0 serious axe violations.

**Watch out:** render model output as text (no dangerouslySetInnerHTML); SSE through
the Next proxy needs flush handling; don't over-design — v2 adds the fancy views.

---

### Phase 7 — Deep path: planner, agents, table engine, synthesis (weeks 8–9)

**Objective:** multi-step analytical questions answered with numbers that carry
provenance. The LLM narrates; the table engine computes.

**Build**

- [ ] Minimal typed agent loop in `packages/agents`: step records, tool registry,
      max-steps, structured outputs via Pydantic with parse-retry (n=2). No
      framework.
- [ ] Planner (Sonnet): question → `Plan{subqueries[], needs_tables, entities[],
periods[]}` with schema-validated output.
- [ ] RetrievalAgent: per-subquery hybrid+rerank, cross-subquery dedupe, source pack
      assembly.
- [ ] **TableAgent**: NL → `QueryPlan` DSL (pydantic: metric tags with synonym map →
      XBRL tags, tickers, fiscal periods, op ∈ {value, sum, delta, growth_pct,
      ratio}) → validator → pandas executor over `facts` → `Result{value: Decimal,
unit, period, provenance{accession, tag}}`. No generated code, ever.
- [ ] Synthesizer (Sonnet): compose answer using ONLY TableAgent results (verbatim
      numbers) + quoted chunks; citation markers; declares which claims are numeric.
- [ ] Wire deep path into `/ask`; step-level Langfuse spans.

**Tests first**

- [ ] Plan schema goldens: 12 questions → expected plan shape (recorded cassettes).
- [ ] TableAgent executor pure-function tests on fixture facts: 15+ cases — single
      value, YoY growth, ratio, fiscal≠calendar company, missing period → typed
      NotFound, unit normalization, Decimal precision.
- [ ] DSL validator rejects unknown tags/ops/periods (property test on fuzzed plans).
- [ ] Agent loop: max-steps stop, tool-error recovery, parse-retry then typed fail.
- [ ] 10 recorded end-to-end deep scenarios (cassettes) asserting final answer
      structure + provenance completeness (every number traces to a Result).

**Exit gate:** dev-subset numeric + multi_filing slices meet targets; provenance
completeness check green; gatekeeper + reviewer PASS (focus: DSL injection surface,
Decimal handling); refresh-cassettes procedure documented.

**Targets (dev):** numeric exactness ≥ 0.95 (numeric slice) · multi_filing correct
≥ 0.75 · deep P95 ≤ 20 s · mean deep-path cost measured and reported (aim < $0.05).

**Watch out:** fiscal alignment is where financial QA dies — encode FY/FP explicitly
end-to-end; keep the synonym map (revenue → us-gaap:Revenues et al) versioned and
tested; cassette staleness — date them.

---

### Phase 8 — Verifier, abstention, ablation study (week 10)

**Objective:** the differentiator — an adversarial check on every claim, and the
numbers that prove the architecture (cost/quality ablations).

**Build**

- [ ] Claim splitter: sentence-level with numeric-span detection (value+unit parse).
- [ ] Numeric re-derivation: each numeric claim must match a TableAgent Result in
      the provenance ledger within tolerance → else FAIL that claim.
- [ ] NLI check (MiniCheck) per non-numeric claim vs its cited chunks; threshold in
      config.
- [ ] Retry loop: failed claims → synthesizer regenerates with verifier feedback
      (max 2) → still failing: drop claim if peripheral, abstain if core; abstention
      reason surfaced in response meta.
- [ ] Perturbation set generator: 40 verified-correct answers → corrupted variants
      (digit swap, scale/unit swap, entity swap, added unsupported claim) committed
      as fixtures under `packages/evals/perturbation/`.
- [ ] Ablation runner: {cascade on/off} × {verifier on/off} on the dev suite →
      quality/cost/latency matrix written to `docs/METRICS.md`.

**Tests first**

- [ ] Splitter units (numbers in text, ranges, percents, "$1.2 billion").
- [ ] Matcher tolerance + scale-mismatch units.
- [ ] Verifier over perturbation fixtures: catch/FPR asserted.
- [ ] Retry state machine: fail→regen→pass, fail→fail→drop, core-fail→abstain.
- [ ] Contract test: abstain shape through `/ask` and rendered by web (MSW).

**Exit gate:** perturbation + FPR targets met; **first sealed-holdout run** executed
inside the gate and recorded; ablation table published; all three subagents PASS
(eval-auditor: holdout procedure + dev/holdout gap ≤ 10 pts).

**Targets:** catch ≥ 0.90 · FPR ≤ 0.10 · post-verifier faithfulness ≥ 0.92 dev
(holdout reported) · correct abstention ≥ 0.85 · cost reduction vs all-frontier
≥ 70% with < 2–3 pt quality delta (report actuals — these are the README numbers).

**Watch out:** batch NLI calls or latency explodes; never tune anything on holdout;
if targets miss, iterate on dev only and re-gate.

---

### Phase 9 — Frontend v2 + LLMOps hardening (week 11)

**Objective:** the product moments that demo well, and the ops proof that it runs
unattended.

**Build**

- [ ] Risk-factor diff: backend endpoint aligning Item 1A paragraphs YoY (embedding
      similarity + Hungarian/greedy match) → added/removed/changed; web side-by-side diff view. The current implementation
      aligns normalized passage lines and preserves source offsets. Passage
      summaries and paragraph boundary handling remain open.
- [x] Source viewer upgrade: full section with all cited spans highlighted, jump
      between citations.
- [ ] Per-claim verification badges (verified / regenerated / dropped) with
      tooltips; run inspector (Langfuse deep link, cost breakdown).
- [ ] Ops: API rate limiting + budget cap middleware; nightly eval posting summary
      artifact + regression alarm; load smoke (k6/locust: 20 concurrent fast-path);
      backup/restore runbook; docker images build in CI.

**Tests first**

- [ ] Diff algorithm units on hand-made fixture pairs (golden diffs).
- [ ] Diff endpoint contract tests; web diff view component + e2e flow.
- [ ] Rate-limit and budget-cap middleware tests.
- [ ] Load smoke thresholds asserted in the (manual-trigger) workflow.

**Exit gate:** demo script runs clean through diff + verified-answer flows; nightly
green streak started; gatekeeper + reviewer PASS.

**Targets:** diff alignment sanity ≥ 90% on 10 hand-checked pairs · fast P95 ≤ 3 s
at 20 concurrent · nightly eval green 5 consecutive days by Phase 10 gate.

---

### Phase 10 — Ship: deploy, README, demo, writeup (week 12)

**Objective:** deployed, documented, and presentable with real numbers.

**Build**

- [ ] Deploy: web → Vercel; API + small models → student-credit host (Azure/DO
      container, or API on host + models on Modal free tier); DB → Neon/hosted PG
      with pgvector; secrets via platform env; demo mode (query allowlist + daily
      budget cap + seeded corpus).
- [ ] README: architecture diagram, **actuals** table from METRICS.md (never
      aspirational numbers), ablation table, quickstart, eval-harness section,
      honest **Failure modes & limitations** section.
- [ ] 3-minute demo video (script: numeric question → provenance → perturbed-claim
      caught → risk diff); blog post: the EDGAR parsing war story; resume bullets
      with the ablation numbers.

**Exit gate (project definition of done)**

- [ ] Fresh machine: clone → `make setup && make dev && make test` in ≤ 15 min.
- [ ] Deployed demo answers the 5 scripted queries live.
- [ ] README metrics == METRICS.md actuals; failure-modes section exists and is real.
- [ ] All phase tags present; nightly evals green; final gatekeeper + reviewer +
      eval-auditor PASS on the release tag.

---

## 7. Risk register

| Risk                            | Mitigation                                                                               |
| ------------------------------- | ---------------------------------------------------------------------------------------- |
| EDGAR parsing rabbit hole       | Timebox; 95% + logged failures is the target, not 100%                                   |
| Golden-set authoring fatigue    | Scheduled evenings, 40 items/session, quality over count                                 |
| Models too slow on laptop       | bge-small + flan-t5-large CPU; Modal free tier as relief valve                           |
| API cost creep                  | Replay cassettes in CI; Haiku default; budget cap middleware; `make eval-full` is manual |
| Router misroutes numeric → fast | Fail-safe threshold toward deep path; misroute metric gated ≤ 5%                         |
| Overfitting to golden set       | Sealed holdout, gate-only runs, auditor gap check                                        |
| Scope creep                     | Anything not in a phase goes to §8 backlog, not into the sprint                          |
| Solo blind spots                | Subagent gates + honest failure-modes doc + nightly regression alarm                     |

## 8. Backlog (post-v1, explicitly out of scope)

Multi-sector corpora · earnings-call transcripts · translation path for foreign
private issuers · mutation testing (mutmut) on core packages · DSPy-style prompt
optimization measured on dev suite · reranker distillation · auth + multi-user ·
comparative screening queries across the whole universe.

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

| Phase | Name                           | Gate passed   | Tag                | Notes                                                                                                                                      |
| ----- | ------------------------------ | ------------- | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| 0     | Foundations & walking skeleton | ✅ 2026-07-08 | `phase-0-complete` | CI green on PR #1; qa-gatekeeper + code-reviewer PASS; W1 (request-id on 500s) fixed in-gate                                               |
| 1     | EDGAR ingestion & parsing      | —             | —                  | Local data and quality checks complete. Independent review pending.                                                                        |
| 2     | Chunk, index, hybrid retrieval | —             | —                  | 60-query development benchmark. Hybrid recall and latency meet target. Reranking misses its lift and latency targets.                      |
| 3     | Golden dataset & eval harness  | —             | —                  | Seeded record and replay subsets, citation recall, latency and cost. Reference answers await authoring.                                    |
| 4     | Fast path + /ask API           | —             | —                  | Cited JSON and SSE with stage timings and estimated model cost. Recorded answer quality remains unmeasured.                                |
| 5     | Router cascade                 | —             | —                  | Explicit annual delta questions route to deterministic retrieval and calculation. Classifier training and held-out validation remain open. |
| 6     | Frontend v1                    | —             | —                  | All 25 issuers selectable. The browser stores the five latest successful question/filter combinations locally.                             |
| 7     | Deep path agents               | —             | —                  | Typed annual, quarter and YTD calculations. The ask API resolves and cites both operands for explicit annual deltas.                       |
| 8     | Verifier + ablations           | —             | —                  | Eight known-correct annual fixture claims accepted on the expanded corpus. Live ablations remain pending.                                  |
| 9     | Frontend v2 + LLMOps           | —             | —                  | Full-section citation highlighting, annual risk comparisons, and a successful PostgreSQL restore drill.                                    |
| 10    | Ship                           | —             | —                  |                                                                                                                                            |

---

## Measurements

Append rows as metrics are measured. Never overwrite history — add a new row.

| Date       | Phase  | Metric                                                     | Target                                                                                 | Actual                                                                                  | n                                                                             | Mode (replay/live)                        | Notes                                                                                                                                                                                                                                                                                                                                                                                                              |
| ---------- | ------ | ---------------------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2026-07-07 | 0      | PR CI wall time                                            | ≤ 10 min                                                                               | ~1.6 min                                                                                | —                                                                             | n/a                                       | Run 28887041495 on PR #1: `changes`+`api`+`web`+`e2e-mocked` green on a clean runner (COLD `uv sync` + `pnpm install`); `e2e-live` is main-only                                                                                                                                                                                                                                                                    |
| 2026-07-07 | 0      | `make test-fast`                                           | ≤ 60 s                                                                                 | 0.9 s                                                                                   | 29                                                                            | n/a                                       | offline unit suite, no docker                                                                                                                                                                                                                                                                                                                                                                                      |
| 2026-07-07 | 0      | Backend coverage (common+api)                              | ≥ 85%                                                                                  | 98.5%                                                                                   | 180 stmts                                                                     | n/a                                       | `pytest --cov`, unit+integration vs pgvector service; `main.py` 100% (CORS incl.)                                                                                                                                                                                                                                                                                                                                  |
| 2026-07-07 | 0      | Lint/type errors (ruff, mypy --strict, eslint, tsc)        | 0                                                                                      | 0                                                                                       | —                                                                             | n/a                                       | `api`+`web` CI jobs green                                                                                                                                                                                                                                                                                                                                                                                          |
| 2026-07-10 | 1      | Corpus completeness — NVDA section chars per 10-K          | persisted == parser's own full extraction (nothing dropped)                            | 294k–339k/filing, byte-exact vs parser (was 62k–73k, ~79% silently dropped)             | 6 filings                                                                     | live                                      | Line-start parser fix + `--rebuild-sections` NVDA re-ingest; root cause: cross-ref `Item N.` matches + ON CONFLICT DO NOTHING. Peers re-verified byte-identical (28/28 filings match DB); NVDA financials live under `item_15` (its Item 8 is a cross-ref pointer — source-faithful). qa-gatekeeper PASS (after 1 FAIL round: rebuild savepoint + guard wiring + body-start check), code-reviewer findings closed. |
| 2026-07-10 | 1      | Chunk vector integrity — NVDA re-embed                     | 384-d, L2-norm 1.0, passage path (no query prefix)                                     | dim min=max=384; norm min=max=1.000000; 0 orphans/stale                                 | 1049 chunks                                                                   | live                                      | All 3 live smokes green (AAPL revenue, AAPL offset seam, new NVDA FY2026 revenue citing `item_15`); NVDA offset seam reconciled ad-hoc on re-ingested item_7+item_15 chunks. Zero EDGAR egress during rebuild (cache census unchanged, 38 files).                                                                                                                                                                  |
| 2026-12-12 | 1–2    | Local corpus snapshot                                      | Five-company sprint                                                                    | 28 filings, 56,205 facts, 4,678 chunks                                                  | 5 companies                                                                   | live                                      | Read from the existing PostgreSQL corpus after bringing Colima back up.                                                                                                                                                                                                                                                                                                                                            |
| 2026-12-12 | 8      | Verifier rejection of injected claim errors                | Reject every injected case                                                             | 6/6 rejected                                                                            | 6 altered claims                                                              | offline                                   | Seven-case HTTP fixture. Rejected a changed digit, a segment figure, the wrong scale, company, year, and metric. The unmodified claim passed (1/1).                                                                                                                                                                                                                                                                |
| 2026-12-12 | 8      | Verifier round trip against the indexed corpus             | One cited annual amount with exact XBRL evidence                                       | Passed                                                                                  | 1 question                                                                    | live retrieval, scripted synthesis        | A real pgvector/FTS search and the production fact reader verified the NVIDIA FY2026 claim. The answer model was a fixture.                                                                                                                                                                                                                                                                                        |
| 2026-12-12 | 1      | XBRL ledger agreement with recorded SEC data               | Match value, unit, tag, and period end                                                 | 8/8                                                                                     | 8 annual facts, 5 issuers                                                     | live DB, SEC fixtures                     | Improved from 7/8 after recognizing the SEC unit `USD/shares` for diluted EPS.                                                                                                                                                                                                                                                                                                                                     |
| 2026-12-12 | 2      | Exact figure and accession hit@8                           | Both present in a retrieved chunk                                                      | 8/8                                                                                     | 8 annual questions, 5 issuers                                                 | live retrieval, SEC fixtures              | Counts presence of the reference figure and correct filing accession in at least one of the first eight chunks.                                                                                                                                                                                                                                                                                                    |
| 2026-12-12 | 8      | Verifier acceptance of known-correct annual claims         | Accept a matching retrieved citation                                                   | 8/8                                                                                     | 8 annual questions, 5 issuers                                                 | live corpus, constructed claims           | Checks whether a claim based on the reference fact passes with a retrieved citation.                                                                                                                                                                                                                                                                                                                               |
| 2026-12-12 | 8      | Rejection of out-of-scope or incomplete model replies      | Reject every invalid reply                                                             | 7/7                                                                                     | 7 invalid replies                                                             | scripted HTTP fixtures                    | A valid cited figure was substituted for the wrong question in five cases. Two further replies added unsupported text. The valid control passed.                                                                                                                                                                                                                                                                   |
| 2026-12-12 | 2      | Retrieval latency with batched reranking                   | Preserve exact-figure hit@8 and reduce wall time                                       | p50 3.98 s, p95 12.22 s                                                                 | 8 questions per run                                                           | live retrieval, SEC fixtures              | Single-pair scoring measured p50 5.32 s and p95 12.73 s. Both runs include cold startup. Hit@8 remained 8/8.                                                                                                                                                                                                                                                                                                       |
| 2026-12-12 | 1      | Cached repeat backfill before archive expansion            | Idempotent                                                                             | 22.27 s, zero rows added                                                                | 28 filings across 5 issuers                                                   | local DB, cached SEC responses and BGE    | Timed `HF_HUB_OFFLINE=1 make backfill` from process start. The 60-minute cold backfill target still needs a 25-issuer run.                                                                                                                                                                                                                                                                                         |
| 2026-12-12 | 1      | Indexed annual coverage for FY2023–FY2025                  | Three years for each sprint issuer                                                     | 15/15 company-years                                                                     | 5 issuers × 3 fiscal years                                                    | live DB, SEC archive                      | Recovered Meta FY2023 accession `0001326801-24-000012` with 22 sections and 255 chunks. The ledger already held 490 facts for the accession. SQL found chunks and facts for all 15 filings. A second Meta archive backfill inserted zero rows.                                                                                                                                                                     |
| 2026-12-12 | 1–2    | Corpus after historical backfill                           | Five-company sprint                                                                    | 29 annual filings, 56,205 facts, 617 sections, 4,933 chunks                             | 5 issuers                                                                     | live DB                                   | PostgreSQL totals include annual filings outside the three-year window.                                                                                                                                                                                                                                                                                                                                            |
| 2026-12-12 | 1–2, 8 | SEC fixture rerun after archive expansion                  | Preserve ledger agreement, exact evidence in top 8, and known-correct claim acceptance | 8/8 on each check, retrieval p50 5.86 s and p95 12.22 s                                 | 8 annual questions across 5 issuers                                           | live DB and retriever, constructed claims | `make eval-corpus`, cold startup included. End-to-end model answer quality still awaits a recording.                                                                                                                                                                                                                                                                                                               |
| 2026-12-13 | 1      | Quarterly discovery and indexing from FY2026 onward        | Repeat ingestion without duplicate rows                                                | 11 filings, 103 sections, 958 chunks and 2,006 quarterly or YTD facts                   | 5 issuers                                                                     | live DB, SEC snapshot                     | The selection includes NVIDIA FY2027 Q1. A second five-issuer run added zero rows in all four tables.                                                                                                                                                                                                                                                                                                              |
| 2026-12-13 | 1      | Quarterly revenue ledger vs primary filing inline XBRL     | Match exact reported period, tag, unit and amount                                      | 16/16                                                                                   | 11 standalone quarters and 5 YTD durations                                    | live DB, cached 10-Q documents            | Automated comparison with unsegmented USD facts at the same start and end dates, applying the filing's scale and sign. This measures revenue only.                                                                                                                                                                                                                                                                 |
| 2026-12-13 | 1–2, 8 | Annual fixture results on mixed-form index                 | Retain all three annual checks                                                         | 8/8 ledger, 8/8 exact figure and accession in top 8, 8/8 known-correct claim acceptance | 8 annual questions, 5 issuers                                                 | real retrieval, constructed claims        | `make eval-corpus` measured p50 3.92 s and p95 13.40 s including cold startup.                                                                                                                                                                                                                                                                                                                                     |
| 2026-12-13 | 1      | Mutable SEC feed refresh and cached replay                 | Discover new originals and record amendments by accession                              | Added 2 annual and 8 quarterly filings. Both cached repeat runs added zero rows.        | 5 issuers, 50 indexed originals after refresh                                 | live SEC feeds and PostgreSQL             | Annual selection from FY2023, quarterly from FY2026. Two historical Alphabet 10-K/A accessions were observed on the fetched pages, recorded once each and had zero indexed chunks.                                                                                                                                                                                                                                 |
| 2026-12-13 | 1      | Revenue ledger vs primary filing inline XBRL after refresh | Exact tag, USD amount and reporting dates                                              | 31/31                                                                                   | 19 standalone quarters and 12 YTD durations across 5 issuers                  | live DB, cached primary documents         | All 19 quarterly filings contributed a standalone revenue fact. The corpus now has 31 annual and 19 quarterly filings, 838 sections, 7,172 chunks and 60,913 facts.                                                                                                                                                                                                                                                |
| 2026-12-13 | 1–2, 8 | Annual fixture rerun after feed refresh                    | Preserve evidence retrieval and verification                                           | 8/8 ledger, 8/8 exact figure and accession in top 8, 8/8 known-correct claims accepted  | 8 annual questions, 5 issuers                                                 | real retrieval, constructed claims        | `make eval-corpus` measured p50 4.26 s and p95 12.79 s including cold startup.                                                                                                                                                                                                                                                                                                                                     |
| 2026-12-14 | 1      | Consolidated revenue vs inline XBRL for FY2023–FY2025      | Exact accession, tag, USD amount and dates                                             | 450/450                                                                                 | 75 annual, 225 standalone quarters and 150 YTD observations across 25 issuers | live DB, SEC filing documents             | 447 matched the primary documents directly. Three annual IBM values matched their linked annual report exhibits using the contexts and units in the primary 10-K. This automated check covers consolidated revenue.                                                                                                                                                                                                |
| 2026-12-14 | 1      | Filing coverage and chunk offsets for FY2023–FY2025        | Every expected original has period facts and searchable sections                       | 300/300 filings, 35,534/35,534 chunks with correct offsets                              | 25 issuers, 75 annual and 225 quarterly filings                               | live DB, SEC submissions                  | Matched accessions and fiscal dates using the reporting intervals between annual filings. The first pass took 25 min 59 s with the SEC cache primed during source checks and the five-issuer seed already present. A second pass repaired 21 filings in 10 min 14 s. No overlapping section spans were found.                                                                                                      |
| 2026-12-14 | 1      | Cached rerun of both filing forms                          | Idempotent                                                                             | Zero filings, facts, sections, chunks, or amendment records added                       | 25 issuers per form                                                           | live DB, cached SEC documents             | Annual took 80.71 s while checks also ran. Quarterly took 33.54 s. The SEC submissions reconciliation still found all 300 accessions after the rerun.                                                                                                                                                                                                                                                              |
| 2026-12-14 | 1–2, 8 | Annual fixture rerun on the 25-issuer index                | Preserve retrieval evidence and verifier acceptance                                    | 8/8 ledger, 8/8 figure and accession in top 8, 8/8 known-correct claims accepted        | 8 annual questions, 5 sprint issuers                                          | real retrieval, constructed claims        | Standalone run after backfill and tests. Retrieval p50 11.74 s and p95 23.99 s including cold startup. This measures the sprint query set against the larger index.                                                                                                                                                                                                                                                |
| 2026-12-14 | 1      | Labeled section accuracy                                   | ≥ 95% on ≥ 50 sections across ≥ 10 filings                                             | 60/60 (100%)                                                                            | 10 filings across 7 issuers                                                   | live DB, cached SEC filings               | Exact starts, ends, and normalized text hashes derived from the issuers' linked contents. The current parser also matched all 60 on the cached source documents.                                                                                                                                                                                                                                                   |
| 2026-12-14 | 1      | Financial statement fact sample                            | ≥ 98% on ≥ 40 hand-checked values                                                      | 47/47 (100%)                                                                            | 47 values across 2 issuers and 3 filings                                      | live DB, SEC financial statements         | Compared transcribed amount, unit, period and accession. The sample includes annual durations, instants, negative values, EPS, shares, standalone quarterly revenue, and year-to-date revenue.                                                                                                                                                                                                                     |
| 2026-12-14 | 1      | SEC request rate verification                              | ≤ 10 in any rolling second                                                             | Peak 4 requests/s, 25/25 HTTP 200                                                       | 25 issuer submissions requests                                                | live SEC                                  | Measured request starts through EdgarClient during a fresh submissions read across the 25 issuers.                                                                                                                                                                                                                                                                                                                 |

## Retrieval development benchmark

Measured 2026-12-14 with 60 questions over 30 indexed annual and Q3 filings
from 15 issuers. Each query has one labeled accession and section. Searches
used ticker, fiscal-year and form filters. Warm latency was timed in a
standalone process with four Torch threads and local model weights.

| Configuration                            | Recall@10 | MRR@10 | nDCG@5 | Warm p50 (ms) | Warm p95 (ms) |   n |
| ---------------------------------------- | --------: | -----: | -----: | ------------: | ------------: | --: |
| Dense, before scope indexes              |    0.9500 | 0.7172 | 0.7758 |         213.9 |         351.1 |  60 |
| FTS, before scope indexes                |    0.1500 | 0.1274 | 0.1272 |          14.9 |          46.8 |  60 |
| Hybrid, before scope indexes             |    0.9500 | 0.7394 | 0.7925 |         231.3 |         439.2 |  60 |
| Hybrid + rerank 50, before scope indexes |    0.9500 | 0.6821 | 0.7310 |        4681.6 |        5496.7 |  60 |
| Dense, indexed                           |    0.9500 | 0.7172 | 0.7758 |          88.7 |         221.6 |  60 |
| FTS, indexed                             |    0.1500 | 0.1274 | 0.1272 |           8.5 |          17.4 |  60 |
| Hybrid, indexed                          |    0.9500 | 0.7394 | 0.7925 |          97.0 |         228.2 |  60 |
| Hybrid + rerank 20, indexed              |    0.9500 | 0.7093 | 0.7644 |        1944.0 |        2276.9 |  60 |

The indexed hybrid run meets the 0.85 recall target. With reranking enabled,
nDCG@5 fell 3.5% relative to the indexed hybrid score, below the +10% lift
target. Warm p95 exceeded the 500 ms retrieval-plus-rerank target. On a single
scoped SQL plan comparison, the chunk filter changed from a sequential scan
to a bitmap index scan and execution fell from 592.17 ms to 22.96 ms.

The rerank-20 configuration passed all three checks on a separate eight-question
annual fixture run. It matched eight ledger values, retrieved the exact
amount and accession in the first eight chunks for all eight queries, and
accepted all eight constructed correct claims. This run included startup
and measured retrieval p50 of 1.78 s and p95 of 9.86 s. Both suites used zero
model API calls.

Reproduce the section benchmark with
`make eval-retrieval ARGS='--torch-threads 4 --rerank-k 20'`. See the
[development labels](../packages/evals/drafts/retrieval_dev.jsonl).

### Scoped lexical fallback and current default, 2026-12-15

The same 60-query development suite exercised the fallback. For a scoped
natural-language query with zero strict FTS hits, FTS tries individual terms
and normalizes the scores by chunk length. Phrase and negation operators
retain their original behavior.

| Configuration                           | Recall@10 | MRR@10 | nDCG@5 | Warm p50 (ms) | Warm p95 (ms) |   n |
| --------------------------------------- | --------: | -----: | -----: | ------------: | ------------: | --: |
| Dense                                   |    0.9500 | 0.7172 | 0.7758 |          82.9 |         305.5 |  60 |
| FTS with scoped fallback                |    0.9500 | 0.6512 | 0.7152 |          25.1 |          77.3 |  60 |
| Hybrid with scoped fallback             |    0.9667 | 0.7486 | 0.7919 |         107.9 |         325.5 |  60 |
| Hybrid with scoped fallback + rerank 20 |    0.9500 | 0.6954 | 0.7543 |        1944.4 |        2472.4 |  60 |

The API defaults to hybrid with scoped fallback. Cross-encoder reranking
remains configurable. It missed the section nDCG@5 lift and combined latency
targets on this run.

| Configuration                           | Ledger match | Exact figure and accession in top 8 | Correct claims accepted | Perturbations rejected | Retrieval p50 (s) | Retrieval p95 (s) |
| --------------------------------------- | -----------: | ----------------------------------: | ----------------------: | ---------------------: | ----------------: | ----------------: |
| Hybrid with scoped fallback             |          8/8 |                                 8/8 |                     8/8 |                  48/48 |              0.04 |              5.99 |
| Hybrid with scoped fallback + rerank 20 |          8/8 |                                 8/8 |                     8/8 |                  48/48 |              1.76 |              8.78 |

These annual fixture runs include cold startup and use the same eight
constructed correct claims. The 48 variants change an amount, scale, issuer,
year or metric, or append an unsupported claim. The observed false rejection
count was 0/8 per configuration. This sample measures the structural and
numeric verifier. Faithfulness from live model responses remains unmeasured.

| Date       | Phase | Check                                                     | Result                                                        | Scope                                                                                                                                                                                                                                                  |
| ---------- | ----- | --------------------------------------------------------- | ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 2026-12-15 | 7     | Exact quarterly and YTD source windows                    | 2/2 exact values and dates, mismatched filing period rejected | Apple FY2024 Q3, accession `0000320193-24-000081`. The quarter was $85.777B and YTD was $296.105B.                                                                                                                                                     |
| 2026-12-15 | 9     | PostgreSQL backup and fresh restore                       | 128 MB, checksum and catalog counts matched, 92.96 s total    | 335 filings, 4 amendments, 138,787 facts, 4,241 sections and 39,954 chunks. Health, section and calculation requests passed on the restored database.                                                                                                  |
| 2026-12-15 | 9     | Risk-factor source offsets                                | 389/389 exact emitted spans                                   | FY2024 to FY2025 for Apple and NVIDIA. Apple returned 66 changed, 10 added and 18 removed passages. NVIDIA returned 82 changed, 43 added and 22 removed passages.                                                                                      |
| 2026-12-15 | 9     | Risk-factor alignment spot check                          | 9 clear matches, 1 partial match                              | Five evenly spaced changed pairs per issuer. One NVIDIA supply passage was split across multiple lines. This is a local development review of matched pairs.                                                                                           |
| 2026-12-15 | 9     | Concurrent ask load smoke                                 | 60/60 verified, p50 0.532 s, p95 0.737 s                      | Three batches of 20 after one warmup. In-process ASGI HTTP, real PostgreSQL and BGE, scripted synthesis for one NVIDIA question. Paid model latency and network overhead were outside this run.                                                        |
| 2026-12-15 | 5, 7  | Annual change routing and provenance                      | 3/3 JSON responses, 1/1 SSE response                          | Apple FY2023–24 revenue changed by $7.750B, Microsoft by $33.207B and NVIDIA FY2024–26 by $155.016B. All carry both exact filings and ledger facts. The repeated NVIDIA request used SSE.                                                              |
| 2026-12-15 | 9     | Concurrent ask load after serializing embedding inference | 60/60 verified, p50 0.262 s, p95 0.466 s                      | Three batches of 20 on the same in-process scripted-synthesis load smoke.                                                                                                                                                                              |
| 2026-12-15 | 10    | Fresh local checkout and empty schema setup               | 28 s                                                          | Existing dependency caches and local pgvector service. Fresh checkout, environment installation, all migrations against an empty database, health checks and optimized web build. Corpus backfill and cold dependency downloads were outside this run. |

## Current local validation, 2026-12-15

- `make gate` passed lint, strict type checking and 458 tests with 92.67% coverage.
- Nine live-corpus tests passed. The web passed ten unit tests, three mocked
  Playwright scenarios, lint, type checking and a production build.
- The production browser also passed a local smoke against FastAPI and the
  seeded database. It computed the Apple annual delta, opened the matching
  section highlight and compared the Apple annual risk disclosures. The test
  made zero model API calls.
- The final annual corpus rerun matched 8/8 ledger values, found 8/8 exact
  figures with their accessions in the first eight chunks, accepted all eight
  valid claims and rejected 48/48 corruptions. Retrieval p50 was 0.04 s
  and p95 was 4.89 s, including cold startup.

## Gate reports

### Phase 0 — passed 2026-07-08 · tag `phase-0-complete`

- **Quality gate (`make gate`):** lint ✓ · mypy `--strict` ✓ · tests 30 passed / 1 integration-skipped (offline, `DATABASE_URL` unset) · coverage **96.7% local** (unit-only) / **98.5% CI** (with the pgvector service) ≥ 85 · eval stub (no golden until Phase 3).
- **Targets:** PR CI ~1.6 min (≤ 10) · `make test-fast` 0.9 s (≤ 60) · 0 lint/type errors — all met.
- **Subagents:** qa-gatekeeper **PASS** (full phase diff `2358038..HEAD`) · code-reviewer **APPROVED** (full phase diff + focused re-review of the W1 fix). eval-auditor **n/a** (Phase 0 touched no evals/prompts/thresholds).
- **In-gate fix (W1):** code-reviewer found request-id was lost on the unhandled-500 path (envelope + log + `x-request-id` header all null) — a real defect in the "request-id middleware" deliverable, latent while `/health` is total. Fixed via TDD in the gate (test `5d66bfb`, fix `2f92476`): id stashed on the ASGI scope + echoed by the envelope; re-verified APPROVED.
- **Changelog:** none — no threshold weakened, no test deleted/skipped.

### Phase 1 — local checks passed 2026-12-14 · independent review pending

- `make gate` passed lint, strict type checking and 411 tests at 92.87% coverage.
- `make eval-ingestion` passed 60/60 labeled sections across ten filings and
  47/47 transcribed XBRL facts across Apple and Microsoft.
- The SEC submissions reconciliation found all 300 expected filings in the
  25-issuer FY2023–FY2025 corpus. The backfill and repair took 36 min 13 s with a
  primed SEC cache and the existing five-issuer data. Both cached repeats inserted
  zero rows.
- The final parser reprocessed all 300 cached filings in 136.9 s. All 3,765
  extracted spans were ordered, non-overlapping, and matched their source slices.
- The 25-request submissions check peaked at four starts in a rolling second and
  received HTTP 200 for every request.
- The current phase and release tag await the independent QA and code review
  required by the phase gate.

## Baselines (measured once, kept for the README)

| Date | Configuration                         | Faithfulness | Numeric exact | Cost/query | P95 latency | n   |
| ---- | ------------------------------------- | ------------ | ------------- | ---------- | ----------- | --- |
|      | Dense-only retrieval                  |              |               |            |             |     |
|      | FTS-only retrieval                    |              |               |            |             |     |
|      | Hybrid (no rerank)                    |              |               |            |             |     |
|      | Hybrid + rerank                       |              |               |            |             |     |
|      | All-frontier, no cascade, no verifier |              |               |            |             |     |

## Ablation matrix (Phase 8)

| Configuration                            | Faithfulness | Numeric exact | Abstention | Cost/query | P95 | n   |
| ---------------------------------------- | ------------ | ------------- | ---------- | ---------- | --- | --- |
| cascade ✗ · verifier ✗                   |              |               |            |            |     |     |
| cascade ✓ · verifier ✗                   |              |               |            |            |     |     |
| cascade ✗ · verifier ✓                   |              |               |            |            |     |     |
| cascade ✓ · verifier ✓ (shipping config) |              |               |            |            |     |     |

## Holdout runs (gate-only, Phase 8+)

| Date | Phase gate | Dev score | Holdout score | Gap | Auditor verdict |
| ---- | ---------- | --------- | ------------- | --- | --------------- |
|      |            |           |               |     |                 |

---

## Threshold & test changelog

Any lowered threshold, deleted/skipped test, or golden-dataset change is recorded
here **before** it merges. Entries without a human sign-off are invalid.

| Date | What changed | Old → New | Justification | Human sign-off | Auditor verdict |
| ---- | ------------ | --------- | ------------- | -------------- | --------------- |
|      |              |           |               |                |                 |

# FilingLens

**Ask questions about SEC filings and inspect the evidence behind each answer.**

![Status](https://img.shields.io/badge/status-local%20demo%20verified-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Backend](https://img.shields.io/badge/backend-Python%203.12%20·%20FastAPI-3776AB)
![Frontend](https://img.shields.io/badge/frontend-Next.js%20·%20TypeScript-000000)
![Data](https://img.shields.io/badge/data-Postgres%2016%20·%20pgvector%20·%20FTS-336791)

FilingLens indexes **300 original 10-K and 10-Q filings from 25 issuers for FY2023–FY2025**.
The local app retrieves filing passages, checks supported annual amounts against reported
XBRL facts, and opens citations in a full-section viewer.

Select **Apple revenue change** to calculate the **$7.75 billion** difference
between FY2023 and FY2024 revenue with both source filings. Use **Compare risk factors**
to review additions, removals, and changes in Item 1A across two annual reports.
The typed calculation API also accepts quarterly and year-to-date facts.

[Run locally](#running-it-locally) · [Measured results](#measured-actuals) · [Architecture](#architecture)

## Project status

**December 15, 2026.** The local production browser flow has been verified against
the seeded corpus. Phase 0 has a formal sign-off. Phase 1 passed its local corpus
checks and awaits independent review.

| Phase               | Current progress                                                                         | Remaining milestone                                                 |
| ------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| 0 · Foundations     | Complete under `phase-0-complete`                                                        |                                                                     |
| 1 · EDGAR ingestion | 25 issuers with three fiscal years of annual and quarterly coverage                      | Independent gate review                                             |
| 2 · Retrieval       | Scoped hybrid search is the default. Cross-encoder reranking is configurable.            | Reranker quality and latency targets                                |
| 3 · Evaluation      | Seeded record and replay with numeric, citation, abstention, latency, and cost metrics   | Human-authored references, sealed holdout, and tracing              |
| 4 · Cited answers   | JSON and SSE with citations, abstention, total latency, and estimated token cost         | Recorded live answer evaluation and caching                         |
| 5 · Routing         | Explicit annual change questions route to deterministic calculations                     | Learned router and held-out routing evaluation                      |
| 6 · Frontend        | Company filters, streamed results, XBRL evidence, and local question history             | Accessibility review and remaining UI scenarios                     |
| 7 · Calculations    | Typed annual, quarterly, and YTD calculations. Annual change answers cite both filings.  | Broader analytical planning and quarterly questions in the ask flow |
| 8 · Verification    | Numeric source checks, extractive prose checks, and fixture perturbation tests           | Prose entailment, bounded regeneration, and holdout ablations       |
| 9 · Operations      | Full-section highlights, annual risk comparison, a restore drill, and a local load smoke | Rate and spend controls, scheduled evals, and hosted load checks    |
| 10 · Release        | Fresh local checkout, empty-schema migrations, and production build verified             | Hosted release and walkthrough                                      |

See the [implementation plan](IMPLEMENTATION_PLAN.md#remaining-work-after-the-five-company-sprint)
for phase exit criteria and the [scoreboard](docs/METRICS.md) for review status.

## Architecture

The backfill parses SEC filings and XBRL facts. It stores normalized sections,
period-tagged facts, BGE embeddings, and full-text search indexes in PostgreSQL.
The Next.js workspace calls FastAPI for answers, filing sections, and risk
comparisons.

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

- **Cited answers** use scoped dense retrieval and PostgreSQL full-text search.
  Claude Haiku 4.5 proposes a cited response. The verifier checks supported
  annual values against the exact filing's XBRL facts and checks qualitative
  claims against complete sentences in cited excerpts. A failed claim triggers
  abstention.
- **Annual change questions** retrieve evidence for two fiscal years, verify both
  operands, and compute the difference with Python `Decimal`. The typed
  calculation endpoint and CLI use the same engine.
- **Source inspection** resolves citation offsets against the full normalized
  filing section. Risk comparison uses BGE embeddings and word overlap to align
  Item 1A passages across two annual filings.

The [implementation plan](IMPLEMENTATION_PLAN.md) and [concept diagrams](arch_diagrams/)
describe the broader router, analytical agents, and verifier design.

## Engineering approach

Regression tests cover the API, retrieval, ingestion, and web contracts. Unit
tests use local fixtures and recorded responses. Integration tests exercise
PostgreSQL, and the live-corpus tests use indexed SEC filings and local models.
The [implementation plan](IMPLEMENTATION_PLAN.md) documents the TDD workflow,
independent reviews, and formal phase gates.

Gold references are authored from source filings and XBRL. The eval workflow
records exact sample sizes and preserves replay determinism with seeded subsets.
The planned sealed holdout is reserved for phase-gate evaluation once the
reference set is complete. The [scoreboard](docs/METRICS.md) preserves historical
results and records approved changes to thresholds.

## Metrics

### Measured actuals

Latest local results as of December 15, 2026.

| Check                              | Result                                                                                                                                      | Sample and conditions                                                                       |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| Corpus coverage                    | 300/300 expected filings and 35,534/35,534 valid chunk offsets                                                                              | 75 annual and 225 quarterly filings, 25 issuers, FY2023–FY2025                              |
| Ingestion accuracy                 | 60/60 labeled sections and 47/47 hand-checked XBRL facts                                                                                    | Section boundaries and text hashes, plus exact period, unit, and value                      |
| Consolidated revenue               | 450/450 ledger observations matched to filing XBRL                                                                                          | 75 annual, 225 standalone quarterly, and 150 YTD observations                               |
| Default hybrid retrieval           | 96.67% recall@10, 0.7486 MRR@10, 0.7919 nDCG@5, 326 ms warm p95                                                                             | 60 labeled development queries from 15 issuers                                              |
| Hybrid with 20-candidate reranking | 95.00% recall@10, 0.7543 nDCG@5, 2.47 s warm p95                                                                                            | Same 60 queries and corpus                                                                  |
| Annual evidence and verification   | 8/8 ledger values matched, 8/8 exact amount-and-accession hits in the top eight, 8/8 valid claims accepted, 48/48 corrupted claims rejected | Eight annual fixtures and six variants per claim, zero model API calls                      |
| Concurrent local asks              | 60/60 verified, 466 ms p95                                                                                                                  | 20 concurrent requests per batch, real retrieval and scripted synthesis in-process          |
| Regression checks                  | 458 tests passed at 92.67% coverage, plus 9 live-corpus, 10 web unit, and 3 mocked browser tests                                            | Local lint, type checking, production build, and a separate production browser smoke passed |

The reranker missed its ranking lift and combined latency targets. Hybrid
ranking is the default. End-to-end faithfulness, numeric exactness, citation
quality, abstention, and cost on live model answers await completed reference
answers and a recording.

See the [scoreboard](docs/METRICS.md) for benchmark conditions, the latest
restore drill, risk comparison checks, and earlier results. Formal targets are
in the [implementation plan](IMPLEMENTATION_PLAN.md).

## Tech stack

| Layer                         | Current implementation                                                                             |
| ----------------------------- | -------------------------------------------------------------------------------------------------- |
| API                           | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, and Alembic                                       |
| Storage                       | PostgreSQL 16, pgvector, and PostgreSQL full-text search                                           |
| Retrieval                     | `BAAI/bge-small-en-v1.5` embeddings, reciprocal rank fusion, and optional `BAAI/bge-reranker-base` |
| Synthesis                     | Anthropic SDK with Claude Haiku 4.5 and a structured citation format                               |
| Verification and calculations | XBRL amount checks, extractive prose checks, and typed Python `Decimal` operations                 |
| Frontend                      | Next.js App Router, TypeScript, TanStack Query, and Tailwind                                       |
| Observability                 | Structured request logs, stage timings, and estimated model token costs                            |
| Testing                       | pytest, Hypothesis, Vitest, Testing Library, MSW, and Playwright                                   |

## Repository structure

```
FilingLens/
├── apps/
│   ├── api/          FastAPI answers, calculations, filing sections, and risk comparisons
│   └── web/          Next.js workspace with citation highlights and risk comparisons
└── packages/
    ├── common/       Settings, logging, retrieval contracts, Decimal money
    ├── ingestion/    EDGAR client, section parser, XBRL loader, backfill
    ├── retrieval/    Chunking, pgvector, full-text search, RRF, reranking
    ├── agents/       Cited synthesis, question routing, verification, and Decimal calculations
    └── evals/        Golden drafts, validation, recording, replay, and scores
docs/METRICS.md            living scoreboard — current phase, targets vs actuals, threshold log
IMPLEMENTATION_PLAN.md     phase-by-phase plan and full architecture
docs/SPRINT_PLAN.md        the compressed 3-day thin-slice execution plan
docs/PROJECT_FACTS.md      pinned universe (tickers ↔ CIKs ↔ XBRL revenue tags), sector, contact
```

## Running it locally

Install Python 3.12, Node 20.19+ in the Node 20 series or Node 22.12+, `uv`,
`pnpm`, and Docker. Start Docker first. On macOS with Colima, see the
[environment notes](docs/ENVIRONMENT.md).

Set up and start the app from a fresh clone.

```sh
make setup
cp .env.example .env
```

Set `EDGAR_USER_AGENT` with a contact email in `.env` before ingesting.
The ask API checks `ANTHROPIC_API_KEY` at the API boundary, including for annual
change requests. Annual changes are computed locally with zero model API calls.
The typed calculation and risk comparison endpoints work without an Anthropic key.

Run `make dev` to start PostgreSQL, apply migrations, and launch the
[web app](http://localhost:3000) and [API docs](http://localhost:8000/docs).
Use a second terminal to ingest the FY2023–FY2025 benchmark window.

```sh
make backfill UNIVERSE=phase1 ARGS='--form 10-K --since-fy 2023 --through-fy 2025'
make backfill UNIVERSE=phase1 ARGS='--form 10-Q --since-fy 2023 --through-fy 2025'
```

Run `make backfill` for the default five-issuer annual demo. To ingest only
one issuer, run `uv run --group models python -m ingestion.backfill --ticker META --since-fy 2023`.
Use `--refresh-feeds` to discover newer filings and `--rebuild-sections` to
apply parser changes to previously indexed filings. Repeat backfills reuse
existing sections and chunks. Amendments are recorded by accession, and the
search index uses original filings.

| API                                               | What it returns                                                            |
| ------------------------------------------------- | -------------------------------------------------------------------------- |
| `POST /ask`                                       | JSON answer with citations, verification evidence, or an abstention reason |
| `POST /ask/stream`                                | Heartbeats followed by the verified result or error                        |
| `POST /calculate`                                 | Decimal result and exact XBRL provenance for every operand                 |
| `GET /filings/{accession}/sections/{section_key}` | Full normalized section text used by citation offsets                      |
| `GET /risk-factors`                               | Item 1A passage changes across two annual filings from one issuer          |

## Evaluation

| Command                                                      | What it measures                                                                                                                                                                                     |
| ------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `make eval-ingestion`                                        | 60 section labels and 47 XBRL facts on the benchmark corpus and FY2026 quarterly demo filings. See the [ingestion references](packages/ingestion/tests/fixtures/phase1/README.md).                   |
| `make eval-corpus`                                           | Eight annual fixtures covering exact evidence retrieval, verifier acceptance, and claim perturbations. Requires the seeded corpus, including NVIDIA FY2026 annual data, and cached retrieval models. |
| `make eval-retrieval ARGS='--torch-threads 4 --rerank-k 20'` | Dense, lexical, hybrid, and reranked retrieval on the same 60 section queries.                                                                                                                       |
| `make load-ask`                                              | Three batches at 20 concurrent requests against the seeded database with scripted synthesis.                                                                                                         |
| `make gate`                                                  | Lint, strict type checking, tests, and replay when the reference and recording files are available.                                                                                                  |

For the extra FY2026 fixtures used by the corpus, ingestion, and load checks,
add NVIDIA’s annual filing and the sprint issuers’ quarterly filings.

```sh
uv run --group models python -m ingestion.backfill --ticker NVDA --form 10-K --since-fy 2026 --through-fy 2026
make backfill ARGS='--form 10-Q --since-fy 2026 --through-fy 2026'
```

The fixture, retrieval, and load commands use local models with zero Anthropic
API calls. To add cross-encoder reranking to the ask API, set
`ANSWER_RERANK_ENABLED=true`. Adjust the default candidate pool of 20 with
`ANSWER_RERANK_CANDIDATE_K`.

The [25-question draft](packages/evals/drafts/golden_draft.jsonl) is awaiting
source-backed reference answers from the maintainer. The
[authoring guide](packages/evals/drafts/README.md) describes how to fill them.

```bash
uv run python -m evals validate packages/evals/golden/golden_v1.jsonl --check-corpus
make eval-full  # Records through the running ask API and can incur model charges.
make eval       # Scores the saved recording offline.
```

Reports include numeric exactness for USD and USD/share, filing citation
precision and recall, and correct abstention. Recordings with telemetry also
report estimated cost and p95 latency. Pass `EVAL_ARGS='--subset 20 --seed 42'`
to both Make commands for the same seeded sample.

The [backup and restore runbook](docs/BACKUP_RESTORE.md) describes the local
PostgreSQL recovery procedure verified on a fresh database.

## Filing fact calculations

In the ask workspace, choose **Apple revenue change** to compute the difference
between FY2023 and FY2024. Each operand includes a filing excerpt, its exact
SEC accession, and the corresponding XBRL fact.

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
Operations include `value`, `sum`, `delta`, `growth_pct`, and `ratio`. Delta
and growth take the earlier value first. Ratio takes the denominator first. The calculation uses no model API call.

## Demo scope

- The cited ask verifier supports consolidated annual revenue, net income,
  operating income, R&D expense, total assets, and diluted EPS. For numeric
  claims, it checks the cited amount against the same filing's XBRL fact and
  displays the reported value and tag. Qualitative claims use complete
  number-free sentences from a cited excerpt.
- The browser stores the five most recent successful question and filter
  combinations locally. The full-section viewer highlights the cited spans
  and links to the original SEC filing.
- **Compare risk factors** shows added, removed, and changed Item 1A passages
  with links to both SEC filings. A two-issuer spot check found nine clear
  matches and one partial match across ten sampled alignments.
- Quarterly and year-to-date values are available through typed calculations.
  Quarterly questions in the cited ask flow and broader natural-language
  calculations remain on the roadmap.

## License

MIT. See [LICENSE](LICENSE). Filing documents and XBRL facts come from SEC EDGAR.

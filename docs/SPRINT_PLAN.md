# FilingLens — 3-Day Sprint Plan (thin slice + verifier)

A compressed, honest execution plan for building a **demo-able vertical slice** of
FilingLens in three focused days on Claude Max, then a stretch into the one
differentiator that makes the numbers mean something: the verifier.

**Read this first — what this plan is and isn't.**
This does NOT finish the 12-week project. It builds one thin thread all the way
through — ingest a few companies → index → answer a question with a citation over
HTTP → show it in the web UI → verify every claim — and stops there. The router,
deep-path agents, ablation study, sealed holdout, and perturbation set are
explicitly deferred. What you get is a running, cited, self-checking demo sitting on
the full architecture you already designed, with real (small-n) numbers. That is a
strong, truthful portfolio artifact. A half-built attempt at all 10 phases is not.

**The three rules that do not bend, even at hour 15:**
1. **Citation discipline** — every answer traces each claim to a source. This is the
   identity of the project; without it you have a generic RAG toy.
2. **Honest numbers** — report what your golden set actually shows, with n stated.
   Never a target as if it were a result.
3. **The golden set stays human-authored.** You paste real numbers read from SEC
   data. Claude may draft phrasings and format the file; it may NOT invent gold
   answers. This is the sentence in your README that makes every other number
   believable: "gold answers hand-derived from source XBRL, n=25."

If you break rule 3 to save time, you have not saved time — you have deleted the
reason the project is worth building.

---

## 0. Pre-sprint setup (~45 min, do before Day 1)

### 0.1 Pick a tag-consistent 5-company universe
The SEC XBRL API is free, no key, 10 req/s, needs a real User-Agent. But **not all
companies use the same XBRL tag** for the same concept (some report `Revenues`,
others `RevenueFromContractWithCustomerExcludingAssessedTax`). For a 3-day sprint you
want companies that report the common `us-gaap` tags cleanly. Safe large-cap tech
picks (all long XBRL history, standard tags): **AAPL, MSFT, NVDA, GOOGL, META** — but
verify each before committing (step 0.2). Your PROJECT_FACTS already says US large-cap
tech, so this fits.

### 0.2 Sanity-check the data source by hand (10 min — do this yourself)
For each ticker, open the CompanyConcept endpoint in a browser and confirm the tag
returns clean annual values. CIKs must be 10-digit zero-padded:

```
https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/Revenues.json   # AAPL
https://data.sec.gov/api/xbrl/companyconcept/CIK0000789019/us-gaap/Revenues.json   # MSFT
```

(AAPL CIK 320193, MSFT 789019; look up the other three via
`https://data.sec.gov/submissions/company_tickers.json`.) If `Revenues` is empty for
a company, note the alternate tag now. **This 10 minutes prevents Day 2 surprises.**
Values are raw units (Apple FY2023 revenue = 383,285,000,000, no scaling) — this is
what makes hand-authoring gold answers fast: the number and its `accn` accession are
right there in the JSON.

### 0.3 Worktree hygiene (5 min)
Claude Code has native worktrees via `--worktree`/`-w`, creating isolated dirs under
`.claude/worktrees/` each on its own branch. Two facts drive the setup:
- Worktrees isolate **files**, not the **database, env vars, or running services**.
  Both backend worktrees share your one Postgres — so the parallel work must not have
  two sessions running migrations/writes against the same DB at the same time. The
  plan schedules around this (see Day 1).
- A worktree is a fresh checkout: gitignored files like `.env` are NOT copied. Add a
  `.worktreeinclude` (`.gitignore` syntax) listing `.env` and `.env.local` so each
  worktree gets them. Do this once now.

```
# .worktreeinclude  (repo root)
.env
.env.local
```

Add `.claude/worktrees/` to `.gitignore`. Practical ceiling for a solo operator is
**two** parallel sessions — monitoring more costs more than it saves.

### 0.4 Sleep plan (non-negotiable)
Three 14-hr days with degrading judgment ships worse output than 2.5 good days. Bank
one real night's sleep mid-sprint. Your review quality is the asset; protect it.

---

## 1. Scope: what's IN and what's OUT

| Component | In the 3 days? | Why |
|---|---|---|
| EDGAR ingestion (5 companies) | ✅ thin | The data spine; everything needs it |
| Section parsing | ✅ minimal | Enough for retrieval context; skip 95% accuracy chase |
| XBRL facts load | ✅ | Free structured truth; powers citations + verifier |
| Chunk + hybrid index (pgvector + FTS) | ✅ | The retrieval core |
| Cross-encoder rerank | ✅ | Cheap quality lift, small code |
| Golden set (n≈25, hand-authored) | ✅ **you** | The measurement system; gate for real numbers |
| Fast-path `/ask` (retrieve→rerank→cited answer) | ✅ | The demo's beating heart |
| Web ask UI (streamed cited answer) | ✅ thin | What makes it a *product*, not a script |
| **Verifier** (numeric re-derivation + NLI) | ✅ stretch (Day 3) | The differentiator; makes numbers trustworthy |
| Router cascade | ❌ defer | Impressive but adds a whole training loop |
| Deep-path planner + agents | ❌ defer | Highest effort, most human-in-loop |
| Semantic cache | ⚪ optional | Add only if Day 2 runs ahead |
| Ablation study / sealed holdout / perturbation set | ❌ defer | Needs breadth + time you don't have |
| Risk-factor diff (Phase 9) | ❌ defer | Demo-nice, not core |

Everything deferred goes into the plan's §8 backlog with a one-line pointer, so it
reads as *scoped*, not *forgotten*.

---

## 2. Parallelization model

Two tracks per day where the work is genuinely independent. **You are the serial
bottleneck** — your review and your golden-set authoring can't be parallelized, so
they get front-loaded each day while a session builds ahead against an agreed
contract.

- **Track A (primary terminal, main branch):** the day's backbone task. You review
  and approve its plans in real time.
- **Track B (`-w` worktree):** an independent buildout against a fixture/contract
  agreed at the start of the day. It writes tests + code that don't touch Track A's
  files, and does NOT write to Postgres while Track A is migrating.

Merge discipline: Track B rebases onto main and merges only after its own gate passes
and you've read the diff. Never merge unread to keep pace.

---

## 3. Day 1 — ingestion + retrieval (the data spine)

**Goal:** 5 companies fetched, parsed, XBRL loaded, chunked, and hybrid-searchable.
End state: a query against the index returns the right chunks.

**Contract to agree first thing (unblocks parallel work):** the row shapes for
`filings`, `sections`, `facts`, and `chunks`, plus the `Embedder` / `Reranker`
protocol signatures. Once these are fixed, the two tracks can't collide.

| Block | Track A (main) | Track B (`-w retrieval`) |
|---|---|---|
| AM | EdgarClient + submissions discovery + XBRL facts loader → Postgres (owns migrations/writes) | Against fixture chunks: chunker + Embedder protocol + FakeEmbedder + hybrid search (RRF over pgvector + FTS) as pure/unit-tested code |
| PM | Section parser (thin: anchor + header-regex fallback) → sections table | Cross-encoder reranker behind Reranker protocol; retrieval smoke on a tiny seeded corpus |
| Late | Merge B → run real backfill (5 co × ~3 yrs); confirm no rate-limit violations | (review + rebase) |

**DB-collision rule:** only Track A runs Alembic migrations and real ingestion writes
today. Track B works against committed fixtures and the FakeEmbedder until the merge,
then reads. No two sessions writing the schema at once.

**Tests-first (keep it honest, keep it thin):** rate-limiter ≤10 rps (fake clock);
client retries on 5xx; 2–3 fixture filings with hand-labeled section boundaries;
~15 hand-checked XBRL values (read from the JSON, incl. one fiscal≠calendar company);
chunker offset/҂token property tests; hybrid search returns known chunk on a seeded
corpus. Skip the 50-section accuracy set — spot-check and log failures instead.

**Day-1 done when:** `make backfill` loads 5 companies clean, and a retrieval smoke
test returns the expected chunk for a known query. Don't gold-plate the parser.

---

## 4. Day 2 — golden set + fast-path `/ask` (the answer)

**Goal:** a cited answer over HTTP, measured against a real (small) golden set.

### 4.1 FIRST 2–3 HOURS — you author the golden set (do NOT delegate)
While a Track B session scaffolds the `/ask` endpoint shape, you sit with the SEC JSON
and write ~25 Q&A by hand. The procedure (fast because the number + citation are in
one response):

1. Open `companyconcept/CIK.../us-gaap/<Concept>.json` for a company+concept.
2. Read a value and its `accn`, `fy`, `fp`, `form` straight from the JSON.
3. Write the question ("What was NVIDIA's revenue in FY2023?") and the gold answer
   (the raw value + unit + the accession as the citation).
4. Store as JSONL in `packages/evals/golden/`. Include:
   - ~15 numeric lookups across your 5 companies / 2–3 years,
   - ~5 comparative or multi-year ("How did R&D change from FY2022 to FY2023?" —
     you compute the delta by hand from two JSON values),
   - ~5 **unanswerable** (plausible but genuinely not in your 5-company corpus —
     these prove the system can abstain).

Claude may draft question wordings and format/validate the file. **You supply every
gold number and citation.** Freeze the file when done (the hook already blocks edits).

Time-box hard: 2–3 hours, ~10 items/hour. This is the irreducible human core — it is
the project.

### 4.2 REST OF DAY — fast-path answerer + API
| Block | Track A (main) | Track B (`-w evals`) |
|---|---|---|
| Midday | `/ask` service: retrieve→rerank→prompt with strict `[accession:section]` citation format→small model (Haiku); citation parser; refuse-if-no-support | Metrics as pure functions: numeric-exact (unit/scale/tolerance), citation precision, abstention correctness — each with known-answer unit tests |
| PM | SSE streaming on `/ask`; error + abstain response shapes; cost meter on response meta | Eval runner CLI: run the golden set (replay mode), emit per-type report with exact n |
| Late | Merge; run the eval → record REAL numbers in `docs/METRICS.md` | (review) |

**Tests-first:** contract tests from the `/ask` shape; AnswerService units with
FakeRetriever + recorded Haiku cassettes (happy / no-support→abstain / malformed
citation→repair-or-drop); citation parser never emits a citation absent from context;
metric known-answer tests.

**Day-2 done when:** `curl` (or the runner) returns a cited answer, and the eval
prints faithfulness + citation numbers on your ~25-question set with n stated. These
are your first real metrics — whatever they are, they're the truth.

---

## 5. Day 3 — verifier + web UI + honest README (the differentiator + the demo)

**Goal:** the system catches a wrong number, shows a cited answer in the browser, and
ships with a truthful writeup.

### 5.1 The verifier (the piece that makes the numbers matter)
| Block | Track A (main) | Track B (`-w web`) |
|---|---|---|
| AM | Claim splitter (sentence + numeric-span detect); numeric re-derivation vs the XBRL facts ledger within tolerance; NLI faithfulness (MiniCheck flan-t5-large) per prose claim vs cited chunk; on fail → drop-if-peripheral / abstain-if-core | Wire the existing HealthBadge-style web skeleton to a real ask box: streamed cited answer, citation chips → source panel, abstain state, meta badge (cost/latency) |
| PM | A tiny **injected-error demo set** (~8 answers with a digit/scale swapped) to show catch-rate — this is a demo asset, kept separate from golden | Web tests (MSW happy/abstain/error) + one live click-through |
| Late | Merge; run verifier over golden + injected set; record catch numbers | (review) |

**Why the injected set is allowed here (and isn't cheating):** it's a *demonstration*
of the verifier catching known corruptions, clearly labeled as such — not a
ground-truth eval. Your honest metrics still come from the human-authored golden set.

**Tests-first:** splitter units ("$1.2 billion", percents, ranges); numeric matcher
tolerance + scale-mismatch; verifier over the injected set asserts it catches them;
abstain shape renders in web via MSW.

### 5.2 The README (2 hours, end of Day 3 — while rested enough to be honest)
- Architecture diagram (you have it) + the thin-slice-vs-full-design framing.
- **Measured** numbers table from your ~25-question set, **n stated**, replay mode.
- Verifier catch demo on the injected set (labeled as a demo, with n).
- A real **"Status & what's next"** section: core slice working; router, deep-path
  agents, ablation, holdout designed and deferred — link to IMPLEMENTATION_PLAN.md.
- An honest **"Limitations"** section: small n, 5 companies, fast-path only. Naming
  your limits is a senior signal, not a weakness.
- Resume line, true as written: *"Built a verified SEC-filings QA slice that answers
  with source citations and re-derives every numeric claim from XBRL, abstaining when
  it can't verify — on a hand-authored golden set (n=25)."*

**Day-3 done when:** browser demo answers a golden question with citations, the
verifier visibly catches an injected wrong number, and the README's numbers equal the
METRICS.md numbers exactly.

---

## 6. Guardrails that stay on all three days

- **TDD loop holds** for every code task: failing test → verify it fails for the
  right reason → commit test → implement → green → refactor → `@agent-qa-gatekeeper`.
  Thin scope is not an excuse to skip the red step.
- **You review every plan** before approving. Tiredness included. If you can't review
  it properly, stop for the night — an unread approval is how the project's one real
  edge (verification discipline) quietly dies.
- **colima up** before anything touches Docker each day.
- **One DB writer at a time** across worktrees.
- **Freeze the golden set** once authored; never let any session regenerate it.
- **Commit conventionally; merge only read diffs.**

## 7. If you fall behind (cut in this order)

1. Drop the injected-error web demo (keep the verifier + its unit test).
2. Drop the reranker (hybrid-only retrieval; note it).
3. Drop unanswerable items to ~2 (keep some — abstention is a headline feature).
4. Drop the verifier's NLI leg; keep numeric re-derivation (the more impressive half).
5. Last resort: web UI becomes a single static screenshot + `curl` demo in the README.

Never cut: citation discipline, human-authored golden numbers, honest-n reporting.

## 8. If you run ahead (add in this order)

1. Semantic cache on `/ask` (cheap, demos well).
2. A second retrieval baseline (dense-only vs hybrid) → a real 2-row ablation.
3. Grow the golden set toward 40 (more human hours = more credible n).
4. Risk-factor diff endpoint for one company pair.

---

## 9. Copy-paste kickoff prompts

Paste at the start of each day's primary (Track A) session. Track B prompts are
below each. `/clear` between days. Always review the plan before approving edits.

### Day 1 — Track A (main terminal)
```
Fresh session on FilingLens. We are running a compressed 3-day sprint to build a
thin vertical slice — read docs/SPRINT_PLAN.md §3 (Day 1) in full first, then
IMPLEMENTATION_PLAN.md Phases 1–2 for reference only (we are doing a THIN version,
not the full phases).

Today, Track A: EDGAR ingestion for a 5-company universe (see docs/PROJECT_FACTS.md
+ SPRINT_PLAN §0.1). Enter plan mode and propose: the row-shape contract for
filings/sections/facts/chunks and the Embedder/Reranker protocol signatures (so a
parallel session can build retrieval without colliding), then EdgarClient +
submissions discovery + XBRL facts loader → Postgres, then the thin section parser.
This session OWNS all Alembic migrations and DB writes today — no other session
writes the schema. Thin scope: skip the 50-section accuracy chase; spot-check and
log. Tests-first per SPRINT_PLAN §3. Stop for my approval before editing.

Hold the TDD loop; @agent-qa-gatekeeper after each task. colima is up. Do not run
/phase-gate.
```
### Day 1 — Track B (second terminal: `claude -w retrieval`)
```
This is an isolated worktree for FilingLens retrieval, running parallel to a
session building ingestion on main. Read docs/SPRINT_PLAN.md §3 and the row/protocol
contract in the file docs/CONTRACT_DAY1.md (Track A commits it first — wait for it,
or ask me to paste it). Build ONLY retrieval, against committed fixture chunks and a
deterministic FakeEmbedder — do NOT write to Postgres or run migrations (another
session owns the DB today). Deliver: section-aware chunker, Embedder protocol +
FakeEmbedder, hybrid search (RRF over pgvector + FTS) as unit-tested code, then the
cross-encoder reranker behind a Reranker protocol. Tests-first. @agent-qa-gatekeeper
after. Stop for my approval before editing.
```

### Day 2 — Track A (main)
```
Fresh session, FilingLens sprint Day 2. Read docs/SPRINT_PLAN.md §4 fully. I am
hand-authoring the golden set myself this morning (do NOT generate gold answers).
Your Track A job: the fast-path /ask service — retrieve → rerank → prompt with strict
[accession:section] citation format → Haiku → citation parser → refuse-if-no-support,
then SSE streaming + abstain/error response shapes + cost meter on response meta.
Enter plan mode; list files, tests-first (contract tests, AnswerService units with
FakeRetriever + recorded cassettes, citation-parser property test). Stop for approval.
Hold the TDD loop; @agent-qa-gatekeeper after. colima up. Do not run /phase-gate.
```
### Day 2 — Track B (`claude -w evals`)
```
Isolated worktree, FilingLens evals, parallel to the /ask build on main. Read
SPRINT_PLAN §4. Build the measurement system only: metrics as PURE functions
(numeric-exact with unit/scale/tolerance, citation precision, abstention
correctness), each with known-answer unit tests written first; then an eval runner
CLI that loads the golden JSONL and emits a per-type report with exact n, replay
mode, deterministic seed. Do NOT author or modify golden data — I own that. Do NOT
call live models. Tests-first. @agent-qa-gatekeeper after. Stop for my approval.
```

### Day 3 — Track A (main)
```
Fresh session, FilingLens sprint Day 3. Read docs/SPRINT_PLAN.md §5 fully. Track A:
the verifier. Enter plan mode for — claim splitter (sentence + numeric-span detect),
numeric re-derivation of each numeric claim vs the XBRL facts ledger within tolerance,
NLI faithfulness (MiniCheck flan-t5-large) per prose claim vs its cited chunk, and on
failure drop-if-peripheral / abstain-if-core. Then a small LABELED injected-error demo
set (~8 answers with a digit/scale swapped) to demonstrate catch-rate — kept separate
from the golden set, never mixed into real metrics. Tests-first (splitter units,
numeric matcher tolerance/scale, verifier catches the injected set). Stop for approval.
Hold the TDD loop; @agent-qa-gatekeeper after. colima up. Do not run /phase-gate.
```
### Day 3 — Track B (`claude -w web`)
```
Isolated worktree, FilingLens web, parallel to the verifier build on main. Read
SPRINT_PLAN §5. Wire the existing Next.js skeleton to a real ask experience: an ask
box calling /ask, streamed cited-answer rendering, citation chips → source panel with
the cited span, an abstain state, and a meta badge (cost/latency/cached). Zod-parse
every response at the boundary; render model output as text (no dangerouslySetInnerHTML).
Tests-first: MSW component tests for happy/abstain/error, one live click-through.
@agent-qa-gatekeeper after. Stop for my approval.
```

---

## 10. The one-paragraph honest pitch (for you, for the README, for interviews)

FilingLens answers questions about SEC filings and re-derives every number it reports
from the source XBRL data, citing the exact filing — and abstains when it can't verify
the claim. This three-day build is the working vertical slice: ingestion for five
companies, hybrid retrieval with reranking, a cited fast-path answerer, a
claim-level verifier, and a web UI — measured against a hand-authored golden set of
~25 questions (numbers derived from source data, not generated). The router cascade,
deep-path analytical agents, and the full ablation/holdout evaluation are designed and
documented as the next phase. It is deliberately small, deliberately honest about its
limits, and every number in the README is one the system actually produced.
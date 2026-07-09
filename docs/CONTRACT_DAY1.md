# Day 1 Contract — ingestion ‖ retrieval

The interface that lets two Claude Code sessions build in parallel without colliding.
Commit this (and the shared stubs it defines) to **main** before launching either
session, so both branch from a main that already carries the contract.

**Track A first action:** reconcile the shared types below with what already exists in
`packages/common` (money/Decimal helpers, existing models, settings), then commit the
stubs. Do NOT redesign them mid-day — if a change is needed, change it here first and
tell the other session. **Track B does not start until the stubs are on main.**

---

## 1. Ownership map (the collision-prevention core)

Each path is owned by exactly one track today. Do not write outside your column.

| Path | Owner | Notes |
|---|---|---|
| `packages/ingestion/**` | A | EdgarClient, submissions discovery, section parser, XBRL loader, backfill CLI |
| `apps/api/alembic/**` (migrations) | A | **A is the only migrator today** |
| `filings` / `sections` / `facts` tables + their models | A | A owns all schema + DB writes today |
| `packages/retrieval/**` | B | chunker, hybrid search, reranker |
| `Embedder` / `Reranker` implementations | B | behind the shared protocols |
| `packages/common/retrieval_types.py` (shared stubs) | **A commits once, then FROZEN** | both import; neither edits after |
| `packages/common/**` (other) | A | coordinate any addition here in chat first |

**Shared surface = `packages/common`.** It is the one place a collision could happen,
so the rule is: A commits the stub file below once, up front; after that it is frozen
for Day 1 and B only imports from it.

---

## 2. Shared domain types  (`packages/common/retrieval_types.py`)

Proposed stubs. Track A: reconcile with existing conventions (Decimal money, tz-aware
UTC, `py.typed`) and commit. These are the contract — both tracks import them.

```python
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable

# The atom of retrieval. `filing_accession` is what makes citation possible —
# every chunk carries the accession of the filing it came from.
@dataclass(frozen=True, slots=True)
class Chunk:
    chunk_id: str
    filing_accession: str      # SEC accession, e.g. "0000320193-23-000106"
    ticker: str
    cik: str
    form_type: str             # "10-K" | "10-Q"
    fiscal_year: int
    section_key: str           # canonical, e.g. "item_1a", "item_7"
    chunk_index: int
    text: str
    char_start: int            # offsets into the section's normalized text
    char_end: int
    token_count: int

@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    chunk: Chunk
    score: float               # fused or rerank score (higher = better)
    dense_rank: int | None = None
    lexical_rank: int | None = None

@dataclass(frozen=True, slots=True)
class SearchFilters:
    ticker: str | None = None
    form_type: str | None = None
    fiscal_year: int | None = None
    section_key: str | None = None

@runtime_checkable
class Embedder(Protocol):
    dimension: int
    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...

@runtime_checkable
class Reranker(Protocol):
    def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], top_k: int
    ) -> list[RetrievedChunk]: ...

@runtime_checkable
class HybridSearcher(Protocol):
    def search(
        self, query: str, filters: SearchFilters, k: int
    ) -> list[RetrievedChunk]: ...
```

Rationale worth defending in an interview: retrieval logic depends only on these
protocols and the `Chunk` dataclass — never on SQLAlchemy or a concrete embedder — so
every unit test uses a `FakeEmbedder`/fixtures and runs offline, and the real models
slot in behind the same seam.

> **Offset frames — the seam the merge must translate (Track A note, Day 1).**
> `Chunk.char_start/char_end` above are **SECTION-relative** (offsets into the
> section's own normalized text). But the `sections` table (§3) stores
> `char_start/char_end` as **FILING-relative** (offsets into the whole filing's
> normalized text). These are two different coordinate frames. The merge-time
> chunk builder (§6) that turns a `sections` row into `Chunk`s **must rebase**:
> when it splits `section.text`, each `Chunk.char_start/end` is measured from the
> start of that section's text — i.e. subtract the section's filing-relative
> `char_start` from any filing-level position. Getting this wrong silently
> misaligns every citation span (a known Track-A vs Track-B integration risk).

---

## 3. Table shapes (Track A implements; B reads the shape only)

Columns + types. Money/XBRL values are `Decimal` (SQLAlchemy `Numeric`), never float.
Datetimes are tz-aware UTC. Fiscal vs calendar is explicit in names.

**filings** — one row per fetched filing
`id` PK · `cik` str · `ticker` str · `accession_number` str UNIQUE · `form_type` str ·
`fiscal_year` int · `fiscal_period` str ("FY"|"Q1"|"Q2"|"Q3") · `filed_date` date ·
`period_end_date` date · `primary_doc_url` str · `created_at` datetime(UTC)

**sections** — canonical sections of a filing
`id` PK · `filing_id` FK→filings · `section_key` str · `title` str ·
`char_start` int · `char_end` int · `text` text · `created_at` datetime(UTC)
Constraint: sections of a filing are non-overlapping; spans index into the filing's
normalized text.

**facts** — normalized XBRL (powers citations + the Day-3 verifier)
`id` PK · `cik` str · `taxonomy` str ("us-gaap") · `tag` str · `unit` str ·
`fiscal_year` int · `fiscal_period` str · `start_date` date|null · `end_date` date ·
`value` Numeric (Decimal, raw units — NO scaling) · `accession_number` str ·
`form_type` str · `frame` str|null · `created_at` datetime(UTC)
Dedupe UNIQUE: (`accession_number`, `taxonomy`, `tag`, `fiscal_year`, `fiscal_period`,
`unit`).

**chunks** — retrieval units (see §4 for who writes these when)
`id`/`chunk_id` · `filing_id` FK · `section_id` FK · `filing_accession` str ·
`ticker` · `cik` · `form_type` · `fiscal_year` int · `section_key` str ·
`chunk_index` int · `text` text · `char_start` int · `char_end` int ·
`token_count` int · `embedding` vector(D) · `tsv` tsvector (FTS) · `created_at`
Indexes: HNSW on `embedding`; GIN on `tsv`. `D` = the embedder dimension from config.

---

## 4. The DB-collision boundary (read this — it's the whole point)

Worktrees isolate files, **not** the database or running services. Two sessions
migrating/writing the same Postgres tables at once corrupts state. Resolution for
Day 1:

- **Track A owns Postgres today** — the only session running Alembic and writing
  `filings`/`sections`/`facts` (and, at merge, `chunks`).
- **Track B builds pure logic, no DB writes.** The chunker, the RRF fusion, and the
  reranker are all algorithm — fully unit-testable with a `FakeEmbedder` and fixture
  `Chunk`s (§5), zero database. This is most of retrieval's real content.
- **The DB-backed `HybridSearcher` (pgvector + FTS) is wired at merge**, late Day 1,
  against Track A's now-existing schema. Its integration smoke runs then.

If you'd rather run B's pgvector integration test *during* parallel work instead of
deferring it, the alternative (from the worktree docs) is to give Track B its **own
Postgres schema** (e.g. `SET search_path TO retrieval_dev`) or a separate test DB so
the two sessions never touch the same tables. Default to the deferral — it's simpler
and lower-risk for a 3-day sprint.

---

## 5. Fixture format for Track B  (`packages/retrieval/tests/fixtures/chunks.jsonl`)

Track B authors ~15–20 fixture chunks in this exact shape so its logic is tested
against the real `Chunk` contract. One JSON object per line:

```json
{"chunk_id":"c0001","filing_accession":"0000320193-23-000106","ticker":"AAPL","cik":"320193","form_type":"10-K","fiscal_year":2023,"section_key":"item_7","chunk_index":0,"text":"Net sales increased ...","char_start":0,"char_end":512,"token_count":118}
```

Include a couple from the same company/section (to test ordering) and across
companies (to test filters). Real chunks Track A produces at merge must validate
against the same `Chunk` dataclass — so if a field feels wrong, fix it in §2 first.

---

## 6. Merge protocol (late Day 1)

1. Track B rebases its worktree branch onto main, runs its own gate, you read the diff.
2. Merge B → main.
3. On main, Track A wires the DB-backed `HybridSearcher` (the thin adapter mapping
   `chunks` rows → `RetrievedChunk`) and runs the real backfill (5 companies × ~3 FY).
4. Run the retrieval smoke against the real index (pgvector + FTS): a known query
   returns the expected chunk. Confirm zero rate-limit violations in the backfill log.

**Offset translation (see the §2 note).** The chunk builder slices `section.text`
and must emit **SECTION-relative** `Chunk.char_start/char_end`: subtract the
section's **filing-relative** `char_start` from any filing-level position. Section
spans (DB) are filing-relative; Chunk spans (contract) are section-relative — do
not pass one through as the other.

Integration point = the `chunks` table + the `HybridSearcher` adapter. Everything
upstream (chunker→embed) and the ranking logic were already built and tested by B in
isolation; merge just connects them to real rows.

---

## 7. Day 1 definition of done

- 5 companies fetched, parsed, XBRL loaded; `make backfill` idempotent, no rate-limit
  violations.
- Chunker, RRF hybrid fusion, and reranker unit-tested green against fixtures
  (FakeEmbedder, offline).
- Post-merge: DB-backed hybrid search returns the expected chunk for a known query.
- ~15 hand-checked XBRL values pass exact-match (incl. one fiscal≠calendar company).
- `@agent-qa-gatekeeper` PASS on both tracks. No gold-plating the parser.
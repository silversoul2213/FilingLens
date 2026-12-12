# Golden-set drafts (NOT the golden set)

This directory holds **drafts** of golden-set questions. It is deliberately outside
`packages/evals/golden/` and `packages/evals/holdout/` (both write-blocked by
`.claude/hooks/protect_golden.sh`). Nothing in here is ever read by metrics, the
runner, or any prompt.

**Hard boundary:** every `expected_value`, `unit`, `accession`, and `source_note` in
`golden_draft.jsonl` is `null` and is filled **by the human only**, pasted by hand from
source XBRL (`companyconcept/CIK.../us-gaap/<Concept>.json` — value + `accn` in one
entry). Claude drafts question phrasings and validates structure; it never authors,
generates, or infers a gold number or citation.

## Item schema (one JSON object per line)

| Field | Type | Filled by | Meaning |
|---|---|---|---|
| `id` | str `gq-NNN` | draft | Unique, stable item id. |
| `answer_type` | `numeric` \| `comparative` \| `unanswerable` | draft | Drives per-type reporting and validation rules. |
| `question` | str | draft | The phrasing. Never references Item numbers (NVDA's financial statements live under `item_15`, not `item_8` — questions ask about metrics, not sections, so citations stay source-faithful per company). |
| `company` | str ticker | draft | `AAPL/MSFT/NVDA/GOOGL/META` for answerable items; may be out-of-universe for unanswerable ones (that's the point). |
| `fiscal_year` | int | draft | Anchor fiscal year, **SEC fiscal-year label** (equals period-end calendar year for all five companies; NVDA FY ends late January, so NVDA FY2026 ended 2026-01-25). |
| `compare_fiscal_year` | int \| null | draft | Comparative items only: the earlier year. Delta = anchor − earlier, signed. |
| `fiscal_period` | `FY` \| `Q1` \| `Q2` \| `Q3` | draft | Corpus holds only `FY` (10-Ks); a `Q*` item is therefore unanswerable today. |
| `metric` | str | draft | Stable snake_case label for grouping/reporting (e.g. `revenue`, `research_and_development_expense`). Not a us-gaap tag — tag suggestions live in `author_hint`. |
| `expected_value` | str \| null | **HUMAN** | Decimal-as-string, raw units exactly as in the XBRL JSON (no scaling — `Decimal`, never float). Signed for deltas. Stays `null` forever for unanswerable items. |
| `unit` | str \| null | **HUMAN** | `USD`, `USD/share`, `shares` — raw XBRL units. |
| `accession` | str \| null | **HUMAN** | Dashed EDGAR format `\d{10}-\d{2}-\d{6}` (fake example: `0000000000-00-000000`), exactly as stored in `filings.accession_number`. For comparative items: the **later** filing (its statements carry both years). Stays `null` for unanswerable items. |
| `tolerance` | str | draft (human may loosen) | Relative tolerance as a Decimal string. `"0"` = exact match after Decimal normalization. |
| `source_note` | str \| null | **HUMAN** | Where you read it (concept JSON path, entry end-date), for auditability. |
| `unanswerable_reason` | str \| null | draft | Unanswerable items only: `company_not_in_corpus`, `fiscal_year_not_in_corpus`, `period_granularity_not_in_corpus`, `metric_not_disclosed`. |
| `author_hint` | str \| null | draft | Pointer for the human filler: CIK + suggested concept JSON. Names only, never values. Ignored by all tooling. |

## Filling workflow (SPRINT_PLAN §4.1)

1. Open `companyconcept/CIK<10-digit>/us-gaap/<Concept>.json` per the item's `author_hint`.
2. Pick the annual entry whose **`end` date matches the fiscal year** (form `10-K`,
   `fp: FY`). Gotcha (see `packages/ingestion/src/ingestion/xbrl.py:8`): the JSON `fy`
   field is the *filing's* fiscal year, not the value's — match on `end`, not `fy`.
3. Paste `val` into `expected_value` (as a string), the entry's `accn` into
   `accession`, set `unit`, and note the JSON path + end date in `source_note`.
4. Comparative items: read both years' values, compute the delta by hand
   (anchor − earlier, signed), cite the later filing's `accn`.
5. Unanswerable items: leave `expected_value`/`unit`/`accession` as `null` — a filled
   value there is an error the validation harness rejects.

CIKs: AAPL `0000320193` · MSFT `0000789019` · NVDA `0001045810` · GOOGL `0001652044` · META `0001326801`.

Suggested revenue concepts (per `docs/PROJECT_FACTS.md`): AAPL/MSFT/GOOGL/META
`RevenueFromContractWithCustomerExcludingAssessedTax` (AAPL FY2015–2017 vintage:
`SalesRevenueNet`); NVDA `Revenues`.

## Promotion to golden (human-only)

When filled: you review every line, then in a session with `ALLOW_GOLDEN_EDITS=1` move
the file to `packages/evals/golden/golden_v1.jsonl` and freeze it. The validation
harness must pass fail-closed checks first (real number + citation on every answerable
item, accession exists in the corpus, no placeholders). `@agent-eval-auditor` reviews
before any merge touching `packages/evals/**`. After the freeze, changes are add-only
via the eval-governance process.

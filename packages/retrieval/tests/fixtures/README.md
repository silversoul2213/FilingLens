# Retrieval test fixtures

## `chunks.jsonl`

~17 hand-authored fixture chunks in the `CONTRACT_DAY1.md` §5 `Chunk` shape (one
JSON object per line). They seed every offline retrieval unit test — chunker
consumers, lexical/dense ranking, RRF fusion, the in-memory hybrid searcher, and
the reranker — so the suite never touches Postgres or a real embedder.

**Provenance & honesty.** The `filing_accession` / `cik` / `ticker` / `form_type`
/ `fiscal_year` / `section_key` values are the real SEC identifiers for those
filings. The `text` is **illustrative prose** approximating each section's
content — it is *not* verbatim filing text, and must not be cited as such. This
is deliberate: these fixtures exercise ranking/fusion logic (which depends only
on term overlap with the test queries), not filing-parse accuracy. Track A's real
chunker validates against the same `Chunk` dataclass at merge (§5).

**Offsets.** `char_start`/`char_end` are contiguous within each
`(filing_accession, section_key)` section and satisfy `char_end - char_start ==
len(text)` exactly (generated from the real string length, never hand-computed).
`token_count` is a whitespace word count — sufficient for fixtures; the real
chunker uses a tokenizer.

**Coverage.** All five universe companies (AAPL, MSFT, NVDA, GOOGL, META), both
form types (10-K, 10-Q), NVDA as the documented fiscal≠calendar case, and several
sections with multiple ordered chunks (e.g. AAPL `item_7`) for ranking-order tests.

The `test_fixtures.py` guards assert every row honors the frozen contract; if a
field drifts, they fail before any ranking test can build on bad data.

---
name: convention-raw-sql-text-search
description: Rulings on the raw text() SQL in retrieval/db_search.py — injection surface, pgvector literal, FTS query, filter allowlist.
metadata:
  type: convention
---

Rulings for `DbHybridSearcher` (`packages/retrieval/src/retrieval/db_search.py`), the sync
pgvector+FTS adapter behind the frozen `HybridSearcher` protocol.

- **The f-string in the WHERE clause is SAFE and NOT an injection.** `_filter_clause` only
  interpolates field NAMES drawn from the hardcoded `_FILTER_FIELDS` allowlist
  (`ticker, form_type, fiscal_year, section_key`); every user VALUE is a bound param
  (`:ticker` etc). The `:{field}` bind-name is also allowlist-derived. Do not flag this as
  SQLi. The correct guard is "field name comes only from the module-level tuple" — if a
  future change lets a caller pass arbitrary column names into that tuple, re-open it.
- **`_vector_literal` using `str(float(x))` is SAFE for pgvector.** Postgres float input
  (which pgvector's `vector` type reuses) accepts scientific notation (`1e-07`), which is
  what `str(float(...))` emits for near-zero components. The value is also a bound param
  (`:qvec`) cast `::vector`, not string-concatenated into SQL. Not a bug.
- **FTS empty/stopword query degrades gracefully.** `websearch_to_tsquery('english','')`
  yields an empty tsquery, `tsv @@ ''` matches nothing → lexical leg returns [], dense leg
  still returns candidates. Correct hybrid behavior, no guard needed.
- **`websearch_to_tsquery` is evaluated twice** in the lexical leg (WHERE + ORDER BY
  ts_rank_cd) with the same `:q`. Minor redundant compute, not a correctness issue; a CTE
  would dedupe it. Suggestion-tier at most.
- Retrieved filing text is only ever a SELECTed/compared value, never interpolated as SQL —
  consistent with the untrusted-text rule.

## token_count semantics (chunker vs models)

- `chunk_section` writes `token_count` = WHITESPACE token count (its default tokenizer), but
  the bge embedder and cross-encoder count SUBWORD tokens. So `chunks.token_count` is a rough
  whitespace proxy, NOT the model's sequence length. This is a known, documented seam (the
  reranker re-counts with the real tokenizer at score time and warns on truncation). Do not
  treat stored `token_count` as authoritative for model-length decisions.

## chunk_id idempotency caveat

- chunk_id = `{accession}:{section_key}:{index}`. ON CONFLICT (chunk_id) DO NOTHING means a
  re-backfill of a filing whose SECTION TEXT CHANGED keeps the STALE chunk row (same id, old
  text+vector). `--rebuild-chunks` (delete-then-insert) is the only path that refreshes
  content. Flag as Warning when a non-rebuild re-ingest of mutated source is plausible; for
  the frozen 5-co universe filings are immutable so it can't fire today.

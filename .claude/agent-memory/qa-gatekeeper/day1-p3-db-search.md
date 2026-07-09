---
name: day1-p3-db-search
description: Part-3 DB-backed DbHybridSearcher (pgvector+FTS) review — PASS with a real dense-leg-ranking test gap; injection-safe f-string allowlist; sync psycopg adapter behind frozen sync protocol.
metadata:
  type: project
---

Part 3 (`packages/retrieval/src/retrieval/db_search.py` + `test_db_search.py` + `conftest.py` sync_db_session/require_db + pyproject psycopg/sqlalchemy, reviewed at HEAD fbde79e on `main`, scope eaad533..fbde79e). Verdict: PASS (no gate failure, injection-safe, guards mostly bite). See [[repo-review-patterns]], [[day1-trackb-retrieval]], [[day1-p2-chunks-schema]].

**Gate green:** lint ✓, typecheck ✓ (both mypy runs, 36 src + 29 test files strict), test-fast 153 passed/15 deselected offline (import retrieval pulls NO sqlalchemy/psycopg, db_search NOT in **init**). Integration `pytest test_db_search.py -m integration` = 9 collected / 9 passed (NONE skip, DB up). db_search.py 100% (46 stmt/6 br/0 miss). Full `make test` = 1 failed/167 passed, cov 97.36%≥85 — the 1 failure is the KNOWN pre-existing dirty-dev-DB artifact (test_backfill_persists_and_is_idempotent `assert 0 == 2` at test_backfill.py:138, 28 committed dev filings, NOT in this diff). NO suppressions in diff. TDD real (impl absent at eaad533 → ImportError red; test+conftest byte-identical eaad533..fbde79e).

**SQL-injection SAFE (fetcher review):** `_filter_clause` f-string interpolates ONLY `field` from the FIXED `_FILTER_FIELDS=("ticker","form_type","fiscal_year","section_key")` allowlist (== all 4 SearchFilters fields), values → bound `:field` params. `_CHUNK_COLUMNS` is a const. Query text → bound `:q` into websearch_to_tsquery. Vector literal built from `str(float(x))` of embedder output AND bound as `:qvec` (not concatenated). No user-controlled string reaches raw SQL.

**Guards that BITE (verified /tmp PYTHONPATH shadow mutation, real src pristine, pyc cleared):**

- drop filter `AND` (or param) → 4 fail (empty-filter-yields-[] contract leg + ticker + section + combined).
- filter AND→OR → same 4 fail (intersection guarded).
- ignore `k` (`return fused` not `fused[:k]`) → test_result_count_respects_k (assert 17==3) + contract `len<=3` fail.
- drop `if k<=0: raise` → test_nonpositive_k_raises + contract leg fail (DID NOT RAISE).

**BLIND SPOT — dense pgvector leg RANKING is UNGUARDED (non-blocking, the recurring one to check first next time):** neutering `ORDER BY embedding <=> (:qvec)::vector` to `ORDER BY chunk_id`, INVERTING it to `<=> ... DESC`, AND swapping cosine `<=>`→L2 `<->` ALL pass 9/9. Root cause: the only dense-sensitive test is test_known_query_returns_expected_chunk_first, but for "Azure..." c0017 is the SOLE lexical hit (Azure in exactly 1 chunk) so RRF floats it to fused-#1 on the LEXICAL leg alone; `dense_rank is not None` only proves c0017 is somewhere in the 50-candidate window (trivial for a 17-row corpus), NOT that the dense leg orders by cosine. So the entire pgvector cosine-ordering contract has zero biting assertion. Recommended fix: a known-answer whose top result is dense-ONLY (semantically near, low lexical overlap) OR assert a specific dense_rank ordering / that dense_rank tracks cosine proximity. LESSON: for hybrid searchers, a single known-answer that is ALSO the unique lexical hit cannot certify the dense leg — always add a dense-only (or lexical-only) sentinel so each leg's ranking is independently falsifiable.

**Tautology (non-blocking):** test_results_are_sorted_by_score_descending asserts scores==sorted(desc), but search returns `reciprocal_rank_fusion(...)[:k]` and RRF unconditionally sorts by -score (fusion.py:57) — always true for this adapter, no DB-leg mutation can fail it. Harmless (RRF sort is tested in Track B fusion tests), low value.

**Sync-adapter design confirmed correct:** frozen `HybridSearcher.search` is sync; adapter uses `postgresql+psycopg` sync engine via conftest `sync_db_session` (savepoint + outer rollback, mirrors ingestion async db_session, leaves 28 dev rows untouched). asyncpg stays for ingestion writes. NO retrieval→ingestion runtime import (db_search only names "ingestion" in its docstring; test importing ingestion.models to SEED is acceptable). Reuses pure reciprocal_rank_fusion (not reimplemented).

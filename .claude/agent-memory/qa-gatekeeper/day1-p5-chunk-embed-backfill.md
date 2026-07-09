---
name: day1-p5-chunk-embed-backfill
description: Part-5 chunk+embed backfill step (_load_chunks/persist_chunks/rebuild) + hermetic AAPL-purge test fix — PASS; the purge is legit hermeticity (proven load-bearing), make test now fully green.
metadata:
  type: project
---

Part 5 (`ingestion/backfill.py` `_load_chunks` + `backfill(embedder)` 4-tuple + `--rebuild-chunks`;
`ingestion/persistence.py` `persist_chunks`/`sections_for_filing`/`delete_chunks_for_filing`;
new `test_backfill_chunks.py` + rewrite of `test_backfill.py` with `_purge_aapl` hermetic fix;
Makefile `--group models`+`ARGS`; retrieval added as ingestion dep). Reviewed at HEAD fdaff80 on
`main`, scope b75058f..HEAD (test 0c04db0, feat e5adc75, make fdaff80). Verdict PASS, no blocking
issues. See [[repo-review-patterns]], [[day1-p2-chunks-schema]], [[day1-p4-bge-cross-encoder]], [[day1-t6-section-parser]].

**THE DIRTY-DEV-DB `make test` FAILURE I FLAGGED IN PARTS 2/3/4 IS NOW RESOLVED — `make test`
FULLY GREEN (180 passed, 0 failed).** The fix (`_purge_aapl` in test_backfill.py) is a LEGITIMATE
hermeticity fix, NOT test-weakening — PROVEN, not narrated:

- Assertions UNCHANGED/strong: still `first_filings==2`, `second_*==0`, absolute `filing_count==2`
  - `section_count==first_sections` + `chunk_count==first_chunks`. No `==`→`>=`, no deletions.
- Purge touches NO committed data: baseline 28 filings/11 AAPL/56205 facts/595 sections/3908 chunks
  IDENTICAL before==after both the targeted run AND full `make test`; synthetic accn rows=0. The
  db_session savepoint (join_transaction_mode=create_savepoint + outer rollback) discards BOTH the
  purge DELETEs and the backfill writes.
- Purge is LOAD-BEARING (proven): dropped the `_purge_aapl` call in a tests-dir probe copy → on the
  dirty dev DB (11 committed AAPL filings) the test FAILS with the exact `assert 0 == 2` I flagged in
  P2. With the purge it passes. So the purge supplies the empty-DB precondition the absolute-count
  assertions need; it does NOT relax them. (Probe file removed, git clean.)
- Does NOT hide an idempotency regression: MUTANT D (persist_filings WITHOUT ON CONFLICT) → 2nd
  backfill raises UniqueViolation on filings_accession_number_key → hermetic test FAILS. So real
  idempotency logic is still exercised. Captured stdout also shows the FY2024 log-and-continue
  (section_parse_failed accession=...24-000123) branch is hit.

**All 3 new guards BITE (mutation-verified via /tmp/qa_shadow PYTHONPATH + sitecustomize sys.path.insert,
real src NEVER edited, pyc cleared, git clean after):**

- MUTANT A (`text=section.text` → `text=" "*section.char_start + section.text`, i.e. filing-relative
  offsets) → test_load_chunks_writes_section_relative_chunks FAILS: `section.text[5000:5060]==''` !=
  chunk.text. So the section-relative round-trip (contract §6) IS genuinely guarded, NOT trivially true.
- MUTANT B (persist_chunks WITHOUT ON CONFLICT) → test_load_chunks_is_idempotent FAILS UniqueViolation
  on uq_chunks_chunk_id (chunk_id `9999999999-99-999999:item_7:0` deterministic-repeats). Real guard.
- MUTANT C (rebuild skips delete_chunks_for_filing) → test_load_chunks_rebuild_re_inserts FAILS
  `assert 0 == first` (all-conflict no-op instead of re-insert). Idempotency test asserts second==0,
  rebuild asserts rebuilt==first — the two together pin normal-vs-rebuild semantics; not tautologies.

**NON-BLOCKING test-quality nit (NOT a defect):** the two seed sections in test_backfill_chunks are
~60 chars < 350-token window → each yields exactly ONE chunk with char_start=0/char_end=len. So the
UNIT round-trip `section.text[0:len]==text` is trivially true for the pristine single-chunk case; it's
Mutant A's char_start=5000 shift that makes the assertion bite. Real-DB is the stronger proof: all 3908
production chunks (many multi-chunk, non-zero char_start) round-trip `substring(s.text ...)==c.text`
with 0 failures + 0 chunks with char_end>len(section.text) → section-relativity is real end-to-end.
Could strengthen with a >350-token multi-chunk fixture section (non-zero char_start in-test), but
Mutant A + real-DB already certify the contract.

**Gate green:** lint ✓ (ruff check + format, 73 files), typecheck ✓ (both mypy runs: 37 src + 32 test,
strict), test-fast 162 passed/18 deselected 1.75s OFFLINE, targeted 4 integration passed, `make test`
180 passed cov 95.91% ≥ 85. TDD real: `_load_chunks`/`persist_chunks`/`sections_for_filing`/
`delete_chunks_for_filing` ABSENT at red commit 0c04db0 (only old `backfill()` existed → red on
ImportError); both test files byte-identical 0c04db0..e5adc75. NO suppressions (the lone grep hit
"skipping" is a docstring word, not a marker). NO live network (sec.gov strings = FakeEdgarClient URL
keys, dict-lookup replay; test_backfill_chunks uses injected FakeEmbedder, no settings/BgeEmbedder).

**Offline discipline HOLDS:** `import ingestion.backfill` (which imports BgeEmbedder at module top,
line 50) pulls NO torch/sentence_transformers/transformers (their loads are lazy inside
from_settings/_load_cross_encoder — see [[day1-p4-bge-cross-encoder]]). Fast path injects FakeEmbedder.
Makefile `backfill` target now `uv run --group models ... $(ARGS)` (real bge on the LIVE path only).

**Coverage misses are all defensive/live-glue (accepted precedent):** backfill.py 82% = filing_id-None
guards (100,134) + _amain/main/**name** live glue (235-266,273,277); persistence.py 97% = line 174
(persist_chunks empty-rows `return 0` — the exact defensive line the brief asked about; acceptable,
same class as persist_filings/facts/sections empty guards). No `# pragma` added.

**Real-DB spot-check (I ran psql myself, did NOT re-run backfill):** 3908 chunks (AAPL 1469/GOOGL 555/
META 530/MSFT 1075/NVDA 279 — matches brief), 0 null embedding, all exactly 384-d (1 distinct dim), 0
null tsv, all 3908 L2-norm=1.0000, 0 orphan section FK, distinct_chunk_ids==3908 (real-DB idempotency:
no dupes), 0 null section_id/filing_id/token_count.

---
name: day1-trackb-retrieval
description: DAY-1 Track B (packages/retrieval) chunker/embedder/lexical/fusion/search/reranker review — mutation-verified guards, offline discipline, and the stale-.pyc mutation-testing gotcha.
metadata:
  type: project
---

DAY-1 Track B (`packages/retrieval/**`, branch `track-b/retrieval` off `main`@3aaf96f, reviewed at HEAD 23fe166). Verdict: PASS, no blocking issues. See [[repo-review-patterns]].

**Scope discipline is real:** `git diff --name-only 3aaf96f` = only retrieval files + root pyproject.toml (`source_pkgs` += "retrieval", sanctioned by that file's own comment) + uv.lock (+6 lines, just the `common` editable dep). Frozen contract `common/retrieval_types.py` UNTOUCHED. 2 `make lint` I001 errors are BOTH pre-existing Track A files (`packages/ingestion/tests/test_parser.py`, `test_submissions.py`), NOT in Track B diff — documented env fact, don't count against B.

**Gate green:** ruff check+format ✓ (retrieval clean), `make typecheck` both mypy runs ✓ (35 src + 27 test files strict), retrieval suite 62 tests, `make test-fast` 147 passed/5 deselected, offline `--cov` = 90.63% aggregate + retrieval package 100% line+branch (all 7 modules). `make test` (DB down) 147 passed/5 skipped. NO suppressions (skip/xfail/type:ignore/noqa/pragma) in diff. NO network refs. NO MagicMock (fakes over mocks). The 5 deselected/skipped integration tests are all Track A (ingestion/api), zero retrieval tests marked integration/skip.

**TDD real (all 6):** each impl module ABSENT at its `test(...)` commit (`git ls-tree` empty → red on ImportError). Test files byte-identical red→green for B2-B6; B1 chunker had a COSMETIC-ONLY red→green change (import reorder + `zip(...,strict=True)`→`itertools.pairwise`, assertion `cur.char_start <= prev.char_end` UNCHANGED) — refactor-while-green, not laundering.

**Guards mutation-verified to BITE** (method: edit real src in place, run real test, `cp` restore — see pyc gotcha below):

- Embedder cross-process hash test: swap blake2b→built-in `hash()` → `test_embedding_is_stable_across_process_hash_seeds` FAILS (spawns subprocesses w/ PYTHONHASHSEED 0/1/42, asserts identical vec). This is the load-bearing determinism guard. subprocess = local python -c, OFFLINE not network.
- RRF: drop the rank term (`k+dr`→`k+0`) → `test_known_fusion_order_and_scores` + `test_default_k_is_60` FAIL. Known-answer scores derived by hand at k=1 (A=1/2+1/4, B=1/3+1/2) + default 1/61 — independent, not copied.
- Chunker: corrupt `char_end=window[-1][1]`→`[0]` → 5 tests fail incl. offset-reconstruction property test + both known-answer windowing. OFFSET RECONSTRUCTION IS GUARDED HERE (the recurring chunker weakness — covered).
- Reranker: `score=scorer(...)`→`score=rc.score` (ignore scorer) → override/truncate/score-update/tie-break all FAIL. Injected scorer {alpha:.9,bravo:.2,charlie:.7} designed so rerank order ≠ input order ≠ input scores.

**Fixture honesty:** `tests/fixtures/README.md` explicitly labels `text` as ILLUSTRATIVE prose ("not verbatim filing text, must not be cited as such"); real SEC ids (accession/cik/ticker). "Azure" appears in exactly ONE chunk (c0017) — so the search/lexical `c0017-first` assertions are grounded in real term-overlap, not laundered. Corpus = 17 chunks, 5 companies, both 10-K/10-Q, NVDA fiscal≠calendar present. Fixture guard `test_spans_are_internally_consistent` checks `char_end-char_start==len(text)` (fixture-coherence, correct for hand-authored data). DB-backed HybridSearcher + real bge/cross-encoder deliberately deferred to §6 merge (correct scope, not a gap).

**GOTCHA — stale .pyc masquerading as a failure during mutation testing:** my `cp /tmp/orig.py src.py` restore rewrote the file with an IDENTICAL mtime to the mutated version, so Python REUSED the mutated `__pycache__/*.pyc` and a later `make test` showed the 5 chunker mutation-failures on PRISTINE source (git status clean, line 66 correct). FIX: after any in-place-edit-then-restore mutation run, `find <pkg> -name __pycache__ -type d -exec rm -rf {} +` before trusting a re-run — mtime-based pyc invalidation is defeated by `cp`-restore. (Prefer `touch`ing the restored file, or restore via `git checkout -- <file>` which updates mtime.) Confirmed pristine-green after cache clear: 147 passed/5 skipped.

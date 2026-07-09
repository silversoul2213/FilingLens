---
name: day1-p4-bge-cross-encoder
description: Part-4 real bge embedder + cross-encoder scorer review (PASS) — offline discipline via lazy live-glue imports; the load-bearing-vs-dead mypy-override distinction; all 7 guards mutation-verified.
metadata:
  type: project
---

Part 4 (`packages/retrieval/src/retrieval/bge.py` new `BgeEmbedder` + `reranker.py`
`cross_encoder_scorer`/`_load_cross_encoder`, reviewed at HEAD b01cf72 on `main`,
scope 6c28806..HEAD = test-commit 0dc5445 + feat-commit b01cf72). Verdict PASS, no
blocking issues. See [[repo-review-patterns]], [[day1-trackb-retrieval]], [[day1-p2-chunks-schema]].

**Gate green:** lint ✓, typecheck ✓ (37 src + 31 test, both mypy runs strict),
test-fast 162 passed/15 deselected 1.81s OFFLINE, `make test` 176 passed + the ONE
pre-existing dirty-dev-DB fail (`test_backfill_persists_and_is_idempotent` assert
0==2, 28 committed filings, NOT in diff — see [[day1-p2-chunks-schema]]), cov 96.19%
≥ 85. NO in-code suppressions in diff.

**Offline discipline is the crux and HOLDS:** `sentence-transformers` is in a
lock-only `models` dependency-group (uv.lock line 31), NOT installed in the dev venv
(`find_spec` None; torch also absent). The two real model loads are lazy-imported
INSIDE `BgeEmbedder.from_settings` (bge.py:50) and `_load_cross_encoder`
(reranker.py:95), so `import retrieval, retrieval.bge, retrieval.reranker` pulls
neither torch nor sentence_transformers (proven via sys.modules probe → both False).
Unit tests inject fake encode/predict/count_tokens seams — pure fakes, NO MagicMock,
NO network.

**All 7 guards mutation-verified to BITE** (/tmp/qa_shadow PYTHONPATH shadow method,
real src NEVER edited, git stayed clean; PYTHONPATH=/tmp/qa_shadow beats the editable
install, confirmed retrieval.**file** resolves to shadow):

- drop query-instruction prefix (`f"{q_instr} {text}"`→`f"{text}"`) → prefix test RED (seen != "Represent: net sales").
- skip L2-norm (return raw vec) → 2 tests RED (query + docs normalization). Expected 0.6/0.8 = 3-4-5 triangle, independently derivable NOT laundered.
- remove zero-vector guard (`if norm==0.0`) → test_zero_vector_stays_zero_not_nan RED with ZeroDivisionError (the NaN-poisons-pgvector guard).
- remove truncation warning branch → warn test RED (assert []).
- invert `n_tokens > max_length`→`<` → BOTH warn AND silent-within tests RED (two-sided boundary properly guarded; proves silent test not vacuous).
- neuter score passthrough (return 0.0) → returns-score + silent tests RED.
- swap pair to `(text, query)` → test_scorer_scores_the_exact_query_chunk_pair RED (exact-pair-order guard).

**MYPY-OVERRIDE DISTINCTION (recurring — check this every deferred-dep task):** the
`[[tool.mypy.overrides]] module=["sentence_transformers.*"] ignore_missing_imports`
IS load-bearing here (unlike the DEAD pgvector override I flagged in Part 2). Proof:
removing it → `mypy -p retrieval` errors `import-not-found` on BOTH bge.py:50 +
reranker.py:95, because the module is genuinely uninstalled (deferred `models` group).
So it's justified AND used (import present in shipped src → not a dead "unused
section"). SUBTLETY (non-blocking): the comment says "ships no type stubs"
(implies `import-untyped`), but with the dep uninstalled the override actually masks
`import-not-found` (whole module missing). Once `make setup`'s `uv sync --all-groups`
installs `models`, whether it downgrades to import-untyped depends on whether
sentence-transformers ships py.typed — couldn't introspect locally (not installed).
Either way the override is needed for the deferred-install typecheck to pass.
KEY RULE: a mypy CONFIG override (ignore_missing_imports) is NOT one of the
changelog-tracked suppressions (testing.md enumerates skip/xfail/`# type: ignore`/
noqa/eslint-disable) → NO METRICS changelog entry required. Same precedent as pgvector.

**Live-glue correctness-by-reading (uncovered, accepted like backfill.main()):**
bge.py:50-57 + reranker.py:76,95-105 are the model-load glue, 0% offline coverage,
no core logic, no `# pragma` added — consistent with the accepted backfill.py 78%
CLI-glue precedent. from_settings reads settings.embedding_model /
embedding_dimension / embedding_query_instruction — all THREE verified to exist on
live Settings (BAAI/bge-small-en-v1.5, 384, standard bge s2p instruction) so no
latent AttributeError on the live path. encode/predict coerce numpy→float (pgvector-
safe). count_tokens uses `model.tokenizer(query,text)["input_ids"]` = the HF paired-
input call matching what predict feeds the model → token count reflects true joint
length. `CrossEncoder(name, max_length=...)` sets max_length correctly.

TDD real: bge.py absent + cross_encoder_scorer absent from reranker at test-commit
0dc5445; test files byte-identical 0dc5445..b01cf72. structlog added as retrieval dep
(used by the truncation warning + tested via structlog.testing.capture_logs).

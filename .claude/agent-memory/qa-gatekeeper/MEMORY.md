# Memory index

- [Repo review patterns](repo-review-patterns.md) — recurring things to check first when gatekeeping FilingLens changes.
- [Day-1 T6 section parser](day1-t6-section-parser.md) — parser/persistence/backfill review; the `{s.key: s}` dict-collapse that hides the TOC-skip defect; shadow-mutation method (sitecustomize sys.path.insert).
- [Day-1 Track B retrieval](day1-trackb-retrieval.md) — chunker/embedder/lexical/fusion/search/reranker PASS; mutation-verified guards; the stale-.pyc-after-cp-restore mutation-testing gotcha.
- [Day-1 P2 chunks schema](day1-p2-chunks-schema.md) — bge config + chunks pgvector/FTS schema; 3-way dim pin bites; pre-existing test_backfill dirty-dev-DB FAIL; unnecessary pgvector mypy override (ships py.typed).
- [Day-1 P3 DB search](day1-p3-db-search.md) — DbHybridSearcher (pgvector+FTS) PASS; injection-safe f-string allowlist; dense-leg RANKING is unguarded (sole-lexical-hit known-answer masks it) — check first on hybrid searchers.
- [Day-1 P4 bge + cross-encoder](day1-p4-bge-cross-encoder.md) — real BgeEmbedder + cross_encoder_scorer PASS; offline via lazy live-glue imports; LOAD-BEARING-vs-dead mypy-override distinction (deferred models group); all 7 guards mutation-verified.
- [Day-1 P5 chunk+embed backfill](day1-p5-chunk-embed-backfill.md) — _load_chunks/persist_chunks/rebuild PASS; the dirty-dev-DB fail is FIXED, make test fully green; _purge_aapl proven legit-hermetic (not weakening); 3 guards + real-DB round-trip bite.
- [Day-1 P6 live smokes](day1-p6-live-smokes.md) — AAPL FY2023 revenue + offset round-trip go/no-go PASS; the "rebase" round-trip asserts are algebraic tautologies (dressing), line 96 s_text-slice + accession pin carry weight; live-marker wiring correct.
- [Day-1 NVDA section fix](day1-nvda-section-fix.md) — FAIL then remediation PASS (991e8a8+451587f): mutants B/C/D + outside-savepoint rebuild all killed; equivalent-mutant caveat (delete-inside-savepoint survives, correctly). Always run call-site-unwiring mutants.
- [Day-2 /ask fast-path](day2-ask-fastpath.md) — FAIL→remediation PASS; RED-first proven via worktree PYTHONPATH shadow; symmetric-normalization fixes need BOTH-direction tests (identity mutant).

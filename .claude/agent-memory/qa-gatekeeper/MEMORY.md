# Memory index

- [Repo review patterns](repo-review-patterns.md) — recurring things to check first when gatekeeping FilingLens changes.
- [Day-1 T6 section parser](day1-t6-section-parser.md) — parser/persistence/backfill review; the `{s.key: s}` dict-collapse that hides the TOC-skip defect; shadow-mutation method (sitecustomize sys.path.insert).
- [Day-1 Track B retrieval](day1-trackb-retrieval.md) — chunker/embedder/lexical/fusion/search/reranker PASS; mutation-verified guards; the stale-.pyc-after-cp-restore mutation-testing gotcha.
- [Day-1 P2 chunks schema](day1-p2-chunks-schema.md) — bge config + chunks pgvector/FTS schema; 3-way dim pin bites; pre-existing test_backfill dirty-dev-DB FAIL; unnecessary pgvector mypy override (ships py.typed).

---
name: day1-nvda-section-fix
description: NVDA section under-extraction fix — initial FAIL (cd0ae92..25510fb) RESOLVED at 991e8a8+451587f (re-review PASS); all mutants B/C/D + outside-savepoint rebuild mutant now killed; lessons on call-site mutants + equivalent mutants retained.
metadata:
  type: project
---

Review of the NVDA parser/persistence data-loss fix, 5 commits cd0ae92..25510fb. Verdict: FAIL
(gates all green; core fix solid; blocking = untested fail-closed wiring + rebuild data-loss edge).
See [[day1-t6-section-parser]] (this bug is exactly the dict-collapse/dup-key weakness flagged there).

**RESOLVED at 991e8a8 (tests) + 451587f (fix) — re-review verdict PASS.** All three blockers closed,
mutation-verified live (edit src → run → git checkout restore + rm **pycache**): mutant B keep-FIRST
(`reversed(starts)`) → 2 fails (reprinted-header + stray-late-crossref); mutant C (delete
`_validate_sections` call) → 2 fails DID-NOT-RAISE; mutant D (delete `_reject_in_batch_section_collisions`
call) → wiring test fails via AttributeError-not-ValueError on a `cast(AsyncSession, object())` sentinel
(nice pattern: proves guard fires before ANY session touch). Rebuild mutant hoisting the delete OUTSIDE
the savepoint → test_rebuild_sections_survives_a_failed_reparse fails at `section_count == first_sections`.
NOTE: the delete-before-parse-but-INSIDE-savepoint mutant SURVIVES and that is CORRECT — behaviorally
equivalent (rollback undoes the delete); don't flag it. Red-first genuine: 991e8a8 is parent of 451587f,
test .py files byte-identical across the pair (fix commit touched only fixtures/README.md in tests/);
checking out 991e8a8 src against HEAD tests gave exactly the 3 claimed REDs (`assert 0 == 11` + 2×
DID-NOT-RAISE). New `_validate_sections` first-key check (body must start at item_1) re-verified against
the full real corpus: all 28 cached .edgar_cache filings parse clean (10 JSON skipped). Full gate green:
lint/mypy-strict, test-fast 179, ingestion 79 (integration incl.), make test 201 passed cov 96.11%.
Residual non-blocking: `sections[-1].char_end == len(normalized)` in the NVDA cover test is by-construction
for parse_sections output (last span always ends at len(text)); behavioral weight there is carried by
`char_start < 0.15*len` + `captured > 300_000` + count==22 — still strictly stronger than the removed identity.

**What held up (don't re-litigate):** line-start filter genuinely red→green (old parser: 6 behavioral
fails; mutant "drop filter" → 7 fails). Fixture nvda_10k_2026.htm real 1,967,816 B. Smoke constant
215,938 independently confirmed vs DB facts (cik 0001045810, tag Revenues, FY2026 = 215938000000).
DB post-ingest verified: dup keys 0 corpus-wide, NVDA FY2026 chars 330,506, 1049 chunks, 0 orphans.
NVDA live smoke re-run independently: 1 passed 32.5s. No suppressions, golden untouched, offline OK.

**RECURRING PATTERN #1 — guards tested at the helper, never at the call site.** Both fail-closed
layers can be UNWIRED with a fully green suite: mutant C (delete `_validate_sections(sections)` call
in parse_sections) and mutant D (delete `_reject_in_batch_section_collisions(sections)` call in
persist_sections) survive ALL tests. Same pattern as the T5 facts guard (helper imported directly).
ALWAYS run the call-site-removal mutant, not just the helper-body neuter.

**RECURRING PATTERN #2 — defensive branches that never fire on any fixture/corpus.** The keep-last
dedup (`last_start_by_key`) fires on ZERO committed fixtures AND zero of the 6 cached real NVDA 10-Ks
(no dup line-start keys survive the filter — check: scan .edgar_cache *.body files). Mutant B
(keep-FIRST) survives 19/19. Worse: in the no-TOC+reprint scenario the comment claims to handle,
`_body_item_starts`' FIRST-reset heuristic eats everything before the reprint (item_1 silently
dropped, validator satisfied) — keep-last only works when a TOC precedes (empirically confirmed both
ways with synthetic HTML). Commit 081fc19's message narrative ("duplicate line-start keys ...
collapse to the last occurrence", NVDA) is empirically false for the shipped filter.

**Rebuild data-loss edge (blocking):** backfill() calls `_drop_sections_and_chunks` (line ~227-228)
in the OUTER transaction, BEFORE `_load_sections`' per-filing savepoints (line 108). A parse failure
during `--rebuild-sections` = sections+chunks deleted, warning logged, deletion COMMITTED at line 233.
The `_load_sections` docstring's "no half-written filing" claim is false under rebuild. Only the
happy path is tested. Fix direction: drop+reparse+persist atomically inside one savepoint per filing.

**Method notes:** shadow-mutation via /tmp + sitecustomize works, BUT when running a test file COPIED
out of its tests dir, `Path(__file__).parent/"fixtures"` breaks — symlink the fixtures dir into the
shadow or AAPL tests fail for the wrong reason (FileNotFoundError masquerading as behavioral red).
`uv run --no-sync` must be invoked from the repo root (cwd /tmp → no venv → ModuleNotFoundError).
Validator monotonic check IS reachable (stray line-start cross-ref to an earlier item later in the
body → non-monotonic after sort); the contiguity check is dead-by-construction inside parse_sections
(spans built end=next-start) but directly unit-tested. TDD sequencing: parser had a proper red commit;
a3f7b12/885d1c4 landed tests+impl together (sequencing nit, bite verified by mutation instead).

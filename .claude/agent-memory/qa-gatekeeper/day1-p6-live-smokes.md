---
name: day1-p6-live-smokes
description: Part-6 go/no-go live retrieval smokes (AAPL FY2023 revenue + offset round-trip) — PASS; the round-trip "rebase" assertions are algebraic tautologies (dressing), the load-bearing guards are line 96 (s_text slice) + accession pin.
metadata:
  type: project
---

Part 6 (`packages/retrieval/tests/test_smoke_live.py` new, 2 `@pytest.mark.live` tests;
`pyproject.toml` registers `live` marker; `Makefile` test-fast → `-m "not integration and not live"`,
test → `--cov -m "not live"`). Reviewed at HEAD 026aeb5 on `main`, scope HEAD~1..HEAD. Verdict PASS,
no blocking issues. See [[repo-review-patterns]], [[day1-p3-db-search]], [[day1-p5-chunk-embed-backfill]], [[day1-p4-bge-cross-encoder]].

**Marker/CI wiring CORRECT (verified by `--collect-only`):** test-fast selector deselects 20
(18 integration + 2 live), test selector deselects exactly the 2 live (integration STILL runs:
health_integration/backfill_persists/db_search/persistence all collected under `-m "not live"`).
`live` marker registered in pyproject → `--strict-markers` OK. The `-m "not live"` on `make test`
is NOT a suppression/threshold-lowering: the 2 live tests are NEW in this same commit (never in the
gate path before), and they need real bge models + populated index that CI lacks — same out-of-band
pattern as `integration`. NO METRICS changelog needed (nothing existing weakened).

**Gate green:** lint ✓, typecheck ✓ (37 src + 33 test, both mypy runs strict — the +1 test file is
this smoke), test-fast 162 passed/20 deselected 1.16s OFFLINE, `make test` 180 passed/2 deselected
cov 95.91% ≥ 85 (DB up). NO suppressions in diff (grep clean). NO live-network in the new test
(only local Postgres via sync_db_session; bge/cross-encoder loads are lazy inside from_settings/
cross_encoder_scorer — offline-import-safe per [[day1-p4-bge-cross-encoder]]).

**OFFSET TEST — the round-trip "rebase" assertions (lines 104-105 first leg) are ALGEBRAIC
TAUTOLOGIES (presentation dressing):** `filing_start` is DEFINED as `s_start + c_start` (line 102),
so line 104 `filing_start - s_start == c_start` reduces to `c_start == c_start` — cannot fail under
ANY bug. Line 105 first leg `filing_end - filing_start == c_end - c_start` likewise cancels. The
LOAD-BEARING guards are: **line 96** `s_text[c_start:c_end] == c_text` (the real §6 section-relativity
guard) and **line 105 second leg** `c_end - c_start == len(c_text)` (span-width consistency). PROVEN
line 96 BITES via real-DB bug-sim (I queried the DB, did not re-run the test): real chunk
`0000320193-23-000106:item_7:1` has c_start=1885/c_end=3972/s_start=113644/len(s_text)=15592; line 96
== True. Under the filing-relative-offset bug (chunk.char_start would be s_start+c_start=115529, past
the 15592-char section) the slice is `''` → line 96 False. So the "filing-relative offsets stored in
chunks" defect (the recurring §6 chunker weakness) IS caught. The task author explicitly flagged the
tautology risk and was RIGHT — line 96 carries the weight, the arithmetic round-trip is dressing.
Non-blocking (the real assertion exists); would be cleaner to delete lines 104 + 105-first-leg.

**AAPL SMOKE not laundered, fiscal_year scoping is FAIR (not a hidden weakness):** `383,285` is the
independently-sourced XBRL figure (docs/PROJECT_FACTS.md:37 "AAPL FY2023 = 383,285,000,000"), NOT
copied from pipeline output. Real-DB: 6 chunks in the FY2023 10-K (`0000320193-23-000106`, item_7+
item_8) contain "383,285". The figure ALSO appears as a comparative in the FY2024 (`...24-000123`)
and FY2025 (`...25-000079`) 10-Ks (6 chunks each). The `fiscal_year=2023` filter + the
`filing_accession == "0000320193-23-000106"` assertion TOGETHER close the comparative loophole: if
retrieval returned the wrong-year filing (also containing the substring), the accession pin FAILS. So
the smoke IS go/no-go (fails if reranker drops the revenue chunk OR wrong filing returned). Substring

- accession + fiscal_year + section_key∈{item_7,item_8} are all meaningful.

**Truncation-guard-fires observation (non-blocking, flagging-not-fixing is ACCEPTABLE at this thin
scope):** the cross-encoder truncation warning fired (chunks ~350 whitespace tokens > 512 subword
window) — a real chunk-size-vs-bge-subword tuning item, correctly surfaced (structlog warn, not
silent, per [[day1-p4-bge-cross-encoder]]). Not in scope for a go/no-go smoke; carry forward as a
Phase-1 tuning note, not a P6 defect.

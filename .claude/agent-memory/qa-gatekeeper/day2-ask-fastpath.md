---
name: day2-ask-fastpath
description: Day-2 Track A /ask fast-path — initial FAIL (unlogged type-ignore + untested keyless-503) then remediation PASS in 5 commits; RED-first verified via worktree PYTHONPATH shadow; by_tag asymmetry fixed with normalize_tag.
metadata:
  type: project
---

Day-2 Track A cited /ask answerer (range e97b769..HEAD, 15 commits + e97b769 itself
= the context-builder test commit; task briefs keep mislabeling range boundaries —
always check whether the range START is a test commit of the same task).

**Verdict: FAIL (2 blocking), everything else clean.** Gate was fully green
(lint/typecheck/test-fast 240 in 1.8s/test 262 @ 95.52%).

- **BLOCKER 1 (the recurring suppression check paid off):**
  `packages/agents/tests/test_synthesizer.py:30` `# type: ignore[no-any-return]` on
  `json.loads(raw)` with NO docs/METRICS.md changelog row — task brief even claimed
  "there should be NONE". Fix is `cast("dict[str, Any]", ...)`. Grep every diff for
  suppressions even when the brief promises none.
- **BLOCKER 2:** `deps.get_answer_model` fail-closed keyless→503 branch
  (deps.py:112-116) untested ANYWHERE (unit deps 54% cov; live smoke builds its own
  wiring, bypassing deps). Probed manually: it DOES return the 503 envelope
  (dependency-raised AppError IS caught by the handler), so untested-not-broken.
  Pattern: overriding `get_answer_service` in every endpoint test means NO test ever
  exercises the real provider chain — check provider-level fail-closed branches on
  every new endpoint.
- **Mutation-verified guards (PYTHONPATH shadow, both killed):** (a) no-offload
  mutant (call sync pipeline directly on loop) → killed by
  `test_sync_search_runs_off_the_event_loop_thread` (thread-ident compare is real);
  (b) fuzzy-repair mutant (≤1-char-distance tag fallback) → killed by the near-miss
  accession test. NOTE: `test_search_and_rerank_share_one_threadpool_hop` PASSED
  under the no-offload mutant — same-thread-id cannot distinguish 1 hop from 2 (or 0) because anyio reuses idle workers; the test name over-claims.
- **Latent defect to re-check when section keys/accessions ever change shape:**
  `citations._normalize_tag` lowercases lookups but `context.build_context.by_tag`
  keys are RAW `citation_tag` output — an uppercase section_key would silently drop
  ALL its citations (systematic abstention). Safe today (all 23 DB section keys
  lowercase, accessions numeric). Recommend by_tag keys be normalized too.
- **e2e honesty caveat:** offline e2e filters (ticker+fy) shrink the 9-row fixture
  corpus to ≤3 chunks which ALL fit in max_context_chunks=8 — so it proves
  filters+plumbing+grounded-echo, NOT ranking/fusion. Grounded fake
  (`GroundedExtractiveAnswerModel`) is genuinely non-circular: regex-echoes
  comma-grouped figures from the prompt only. Post-test-commit fake fixes
  (33b3f58/a4a91ad) verified benign (broadened echo, still prompt-only).
- **Loosened live assertion:** test_ask_live.py:106 `section_key in {"item_8",
"item_15"}` contradicts its own docstring's item_15 regression-guard claim
  (offline e2e keeps the strict `== "item_15"`). Non-blocking (live-only) but flag
  if the strict offline guard ever disappears.
- TDD verified via git for all 6 pairs (impl absent at test commit, test files
  byte-identical red→green). Cassette 412/31 hand-authored w/ provenance README;
  ask_chunks.jsonl rows verbatim-from-DB w/ per-row provenance table.

**Remediation PASS (2026-07-10, commits 4508579..6d0ad88):** all blockers + all 4
notes fixed. Verified, not just diffed:

- type-ignore → `cast("dict[str, Any]", ...)`; net range diff has ZERO suppressions.
- keyless-503 test runs the REAL get_answer_model (fresh create_app per test, no
  fixture override; only deps.get_settings monkeypatched + get_retriever nulled).
  Deleting the fail-closed branch would 500 via `None.get_secret_value()` → test bites.
- by_tag asymmetry: RED-first PROVEN via `git worktree add /tmp/... <test-commit>` +
  PYTHONPATH=worktree-srcs shadow (cleaner than sitecustomize; no stale-.pyc risk
  since it's a fresh dir) — uppercase-source test fails 'abstained'=='answered'
  pre-fix. Fix: normalize_tag in agents/context.py, by_tag keyed on it.
  IMPORTANT mutant note: the uppercase-SOURCE test alone does NOT kill an
  identity-normalize_tag mutant (both sides raw still match); the pre-existing
  uppercase-MODEL-tag test (test_citations.py:110) kills that one. Symmetric
  normalization needs BOTH directions tested — check this pattern on future
  canonical-form fixes.
- live NVDA guard now strict `== "item_15"` w/ do-not-loosen comment; re-ran live
  smoke myself (3 passed, 35s, grounded fake so no LLM cost — cheap to re-verify
  when Postgres+models are up, do it rather than trusting the commit message).
- Residual (tiny, noted non-blocking): normalized by_tag dict can collapse two
  chunks whose identities differ only by case — unreachable without an upstream
  data-integrity bug. Same dict-collapse family as [[day1-t6-section-parser]].
  Final gate: lint/typecheck clean, test-fast 242 in 2.3s, full 264 @ 95.78%.

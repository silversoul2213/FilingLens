---
name: convention-rebuild-delete-savepoint
description: Destructive rebuild paths (delete + re-insert) must be atomic per filing — delete outside the per-filing savepoint + log-and-skip except = committed data loss.
metadata:
  type: convention
---

Ruling from the cd0ae92..25510fb review (--rebuild-sections backfill path).

- **Delete + re-insert must share one savepoint.** `backfill.py` pattern: per-filing
  `session.begin_nested()` around fetch/parse/persist, `except (ValueError, KeyError):
log + continue`, one `session.commit()` per company. If the rebuild DELETE runs
  _before/outside_ the savepoint, a caught re-parse failure rolls back only the insert;
  the company commit then persists the delete with no replacement → the filing silently
  vanishes from the index. This is Critical, not Warning — it is the "silently missing
  data" class. Fix shape: pass `rebuild: bool` into the loader and do
  delete-chunks → delete-sections → persist inside the same `begin_nested()` block,
  after a successful parse.
- Exceptions NOT in the caught tuple (httpx errors, IntegrityError) propagate → the
  whole company tx never commits → deletes undone → safe. The loss window is exactly
  the caught log-and-skip class. Check the except tuple when auditing these paths.
- Double chunk-delete (drop helper + `_load_chunks(rebuild=True)` per-filing delete)
  is harmless/idempotent: second delete rowcount 0, each filing's delete precedes only
  its own insert. Not a finding by itself.
- FK note: `chunks.section_id -> sections.id` has **no `ondelete`** (Postgres default
  NO ACTION, checked immediately — behaves like RESTRICT here). Delete order
  chunks-then-sections is required and complete (nothing else references sections).
  Docstrings saying "ON DELETE RESTRICT" are a nit, not wrong behavior.

Parser ruling (same review), see also [[convention-on-conflict-do-nothing]]:

- `parse_sections` contiguity in `_validate_sections` is tautological by construction
  (spans built from consecutive starts) — it can never fire for its own output.
- Fail-closed hole: `_body_item_starts` breaks at the FIRST ordinal reset (TOC→body).
  A no-TOC filing with a late hyperlinked cross-reference (`get_text("\n")` makes
  inline `<a>Item 1A. Risk Factors</a>` line-start) creates a third run → body start
  misidentified → most of the body silently discarded as "TOC" while validation
  passes. Repro confirmed. Cheap hardening: require `sections[0].section_key ==
"item_1"` in `_validate_sections`. With a TOC the same input fails closed
  (non-monotonic ValueError) — which is what makes the delete-outside-savepoint bug
  destructive on rebuild runs.

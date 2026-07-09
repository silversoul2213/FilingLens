---
name: convention-on-conflict-do-nothing
description: Rulings on bulk INSERT ... ON CONFLICT DO NOTHING in ingestion persistence (in-batch dup silent-drop, rowcount, derived-key divergence).
metadata:
  type: convention
---

Rulings for `pg_insert(...).on_conflict_do_nothing(...)` in `packages/ingestion/persistence.py`.

- **In-batch duplicate conflict targets are NOT a crash for DO NOTHING.** Unlike `DO UPDATE`
  (which raises "ON CONFLICT DO UPDATE command cannot affect row a second time"), `DO NOTHING`
  silently skips the second colliding row in the same `executemany`. So the hazard is silent
  data-loss, not an error. Flag as Warning, not Critical, when it can occur.
- **Derived-key divergence is the real risk.** When the parser dedups on one tuple but the DB
  UNIQUE constraint is a _different_ (often derived) tuple, two parser-distinct rows can map to
  one DB tuple and one is silently dropped. Example found in facts: parser key includes
  `start_date` + raw `end`; DB unique uses derived `fiscal_year=end.year` and drops `start_date`.
  Two annual facts ending in different months of the same calendar year collide on the DB key.
  For the pinned 5-co universe this can't fire today (one FY-end per calendar year each), so it's
  a Warning with a "guard when scope widens" note, not a blocker.
- **`CursorResult.rowcount` after DO NOTHING = rows actually inserted** (conflicts excluded) on
  asyncpg/psycopg with Postgres — reliable for the "+N inserted" report. The `cast("CursorResult[Any]", result)`
  is the accepted way to get rowcount off the `Result[Any]` that `session.execute` is typed to return.
- Idempotency proof belongs in an _integration_ test against the real migrated schema (second
  insert returns 0), not a unit test — the constraint only exists in Postgres.
- **2026-07 update: the predicted silent-drop DID fire** — the section parser emitted duplicate
  `section_key`s (mid-sentence "Item N." matches) and DO NOTHING kept the stub, dropping the real
  100k+ blocks for all 6 NVDA 10-Ks. Established convention: every DO NOTHING writer gets an
  in-batch collision rejector (`_reject_in_batch_collisions`, `_reject_in_batch_section_collisions`)
  that raises ValueError BEFORE any execute. Missing guard on a new DO NOTHING writer = Warning
  minimum; Critical if a producer can plausibly emit in-batch duplicates.

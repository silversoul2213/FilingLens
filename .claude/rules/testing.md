---
paths:
  - "**/tests/**"
  - "**/test_*.py"
  - "**/conftest.py"
  - "**/*.test.{ts,tsx}"
  - "**/e2e/**"
---

# Testing conventions

## Taxonomy & markers
- **unit**: pure, offline, no docker, no network — this is what `make test-fast`
  runs. Anything needing Postgres/compose is `@pytest.mark.integration`. Playwright
  lives in `apps/web/e2e` and never mixes with Vitest suites.
- Test names state behavior: `test_rate_limiter_never_exceeds_10_rps`, not
  `test_limiter_2`. One behavior per test; Arrange-Act-Assert visually separated.

## Determinism (hard requirements)
- No live network in unit tests: EDGAR via committed fixtures + respx; LLM calls via
  recorded cassettes only. Refreshing cassettes is a deliberate, documented act
  (`make record-cassettes`), never a side effect of a test run.
- Seed everything (random, numpy, torch, model temperature=0 in recordings). No
  `sleep`-based waits — use fake clocks / polling with timeout helpers.
- Fakes over mocks at seams: prefer `FakeEmbedder` / `FakeRetriever` implementing
  the protocol over `MagicMock` patch chains. Never mock the unit under test.

## Financial-data test hygiene
- Numeric assertions use `Decimal` with explicit tolerance; include unit and scale
  in the expected value construction so a thousands/millions bug cannot pass.
- Always include a fiscal≠calendar company case when testing anything period-based.
- Fixture filings are real EDGAR documents (public domain); label files carry the
  authoring source ("read from p. 47 of the 10-K") so expectations are auditable.

## Anti-gaming rules (qa-gatekeeper enforces these)
- Never assert on values copy-pasted from the implementation's own output; derive
  expected values independently.
- No new `skip`/`xfail`/`# type: ignore`/`eslint-disable` without a
  `docs/METRICS.md` changelog entry.
- Snapshot tests only for parser text output, with hashes, and reviewed on update.

## Frontend specifics
- Component tests use Testing Library queries by role/label (a11y-first), MSW for
  all network, and cover loading/error/abstain states, not just happy paths.
- Playwright: mocked-backend suite is the default; exactly one live smoke tagged
  `@live` runs against the compose stack on main.

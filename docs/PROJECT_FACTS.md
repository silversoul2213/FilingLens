# FilingLens — Project Facts

Human-supplied facts captured during bootstrap (`BOOTSTRAP.md` Part B, step 7).
These are inputs the build depends on. Update this file when any of them change.

| Fact | Value |
|---|---|
| EDGAR contact email (SEC User-Agent) | `somilstudy001@gmail.com` |
| Sector / analysis universe | US large-cap Technology |
| License | MIT (see `LICENSE`) |

## Tickers (5 — sprint universe)

Narrowed to a tag-consistent 5 for the 3-day thin slice (see `docs/SPRINT_PLAN.md`
§0.1), from the original bootstrap 25-ticker universe. Each row carries the 10-digit
zero-padded CIK and the exact `us-gaap` XBRL tag that company uses for annual revenue —
checked by hand against the SEC CompanyConcept API (§0.2). Track A ingestion and the
Day-2 golden set both key off this mapping; a wrong tag silently yields empty facts for
that company. The system ingests only these companies' filings; the golden eval set is
written against them.

| Ticker | CIK (10-digit) | Revenue XBRL tag (`us-gaap:`) |
|---|---|---|
| AAPL | `0000320193` | `RevenueFromContractWithCustomerExcludingAssessedTax` |
| MSFT | `0000789019` | `RevenueFromContractWithCustomerExcludingAssessedTax` |
| NVDA | `0001045810` | `Revenues` |
| GOOGL | `0001652044` | `RevenueFromContractWithCustomerExcludingAssessedTax` |
| META | `0001326801` | `RevenueFromContractWithCustomerExcludingAssessedTax` |

_Pinned: 2026-07-08 (narrowed from the bootstrap 25-ticker universe; revenue tags
hand-checked via the SEC CompanyConcept API)._

_Corrected 2026-07-08 (Day-1 T4): AAPL and MSFT were originally pinned to
`us-gaap:Revenues`, but that concept is stale for both — AAPL's `Revenues` ends
at FY2018 and MSFT's at ~FY2010; both now report revenue under
`RevenueFromContractWithCustomerExcludingAssessedTax` (verified against live
CompanyConcept data: AAPL FY2023 = 383,285,000,000). Only NVDA still files
`us-gaap:Revenues`. The stale tags would have yielded empty revenue facts for the
sprint's target years._

# Ingestion test fixtures — provenance

All fixtures are trimmed slices of **real, public-domain SEC EDGAR responses**,
recorded once with a proper `User-Agent`. Unit tests run fully offline against
these; live EDGAR is only ever hit by the manual `make backfill`.

| File                    | Source                                                | Recorded   | Notes                                                                                                                                                                                                            |
| ----------------------- | ----------------------------------------------------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `submissions_aapl.json` | `https://data.sec.gov/submissions/CIK0000320193.json` | 2026-07-08 | Trimmed to 4 real filings (2× 10-K, 1× 10-Q, 1× 8-K) to exercise 10-K filtering. The FY2023 10-K accession `0000320193-23-000106` matches the frozen contract example. Primary-doc URL for it verified HTTP 200. |

When adding a fixture, record the exact source URL + date here, and keep values
verbatim from SEC (do not hand-edit numbers).

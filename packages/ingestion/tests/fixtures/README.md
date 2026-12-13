# Ingestion test fixtures — provenance

All fixtures are trimmed slices of **real, public-domain SEC EDGAR responses**,
recorded once with a proper `User-Agent`. Unit tests run fully offline against
these; live EDGAR is only ever hit by the manual `make backfill`.

| File                                            | Source                                                                                                                                                                               | Recorded   | Notes                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `submissions_aapl.json`                         | `https://data.sec.gov/submissions/CIK0000320193.json`                                                                                                                                | 2026-07-08 | Trimmed to 4 real filings (2× 10-K, 1× 10-Q, 1× 8-K) to exercise 10-K filtering. The FY2023 10-K accession `0000320193-23-000106` matches the frozen contract example. Primary-doc URL for it verified HTTP 200.                                                                                                                                                                                                                                                                                                                                                                     |
| `companyfacts_{aapl,msft,nvda,googl,meta}.json` | `https://data.sec.gov/api/xbrl/companyconcept/CIK.../us-gaap/{tag}.json` reshaped into `companyfacts` form (revenue tag per company; AAPL also `Assets` + `EarningsPerShareDiluted`) | 2026-07-08 | Trimmed to facts with period end-year ≥ 2023 (recent annual + quarterly + restatements). Revenue tag is `Revenues` for NVDA, `RevenueFromContractWithCustomerExcludingAssessedTax` for the rest. 15 annual revenue values hand-read via jq; AAPL FY2023 (383.285B) and NVDA FY2024 (60.922B, ends 2024-01-28) cross-checked against public figures.                                                                                                                                                                                                                                  |
| `aapl_10k_2023_excerpt.htm`                     | `https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/aapl-20230930.htm`                                                                                                | 2026-07-08 | AAPL FY2023 10-K primary document (inline XBRL). Trimmed to a real prefix through Item 8 (dropping the financial-statement tables + exhibits tail) to keep the fixture ~470 KB instead of 1.5 MB. Exercises the section parser end-to-end (TOC + body Items 1–8, inline-XBRL stripping).                                                                                                                                                                                                                                                                                             |
| `nvda_10k_2026.htm`                             | `https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm`                                                                                               | 2026-07-10 | NVDA fiscal-2026 10-K primary document (inline XBRL), **full, untrimmed** (~1.97 MB). The pathology it exercises spans the whole document — mid-sentence `Item N.` cross-references (e.g. "appearing under Item 9A." inside the auditor's report) that fooled the naive header regex, and the financial statements presented under Part IV Item 15 — so a trim would not reproduce it. Acceptance fixture for the line-start section parser: recover ~330 k chars (nothing dropped), `item_7` = MD&A, `item_15` = the consolidated financial statements, one span per `section_key`. |

When adding a fixture, record the exact source URL + date here, and keep values
verbatim from SEC (do not hand-edit numbers).

## Quarterly filings

Both fixtures contain the complete SEC primary document, compressed losslessly.
Apple FY2026 Q2 has two Item 1 sections and separate three- and six-month revenue
contexts ending March 28, 2026. Microsoft FY2026 Q3 repeats part and item labels
on individual pages and splits words in the body headings across inline elements.

| Fixture                   | Recorded   | Primary document                                                                                           |
| ------------------------- | ---------- | ---------------------------------------------------------------------------------------------------------- |
| `aapl_10q_2026_q2.htm.gz` | 2026-12-12 | [Apple FY2026 Q2](https://www.sec.gov/Archives/edgar/data/320193/000032019326000013/aapl-20260328.htm)     |
| `msft_10q_2026_q3.htm.gz` | 2026-12-12 | [Microsoft FY2026 Q3](https://www.sec.gov/Archives/edgar/data/789019/000119312526191507/msft-20260331.htm) |

## Phase 1 section and XBRL references

`csco_10k_2023.htm.gz` is the complete Cisco FY2023 10-K, recorded on 2026-12-13.
It includes a line-start reference to Item 1 inside Risk Factors. The offline
regression uses Cisco's linked contents to check the first six body boundaries.
[SEC primary document](https://www.sec.gov/Archives/edgar/data/858877/000085887723000023/csco-20230729.htm)

The [Phase 1 reference files](phase1/README.md) document the scored sample and
how to reproduce both checks.

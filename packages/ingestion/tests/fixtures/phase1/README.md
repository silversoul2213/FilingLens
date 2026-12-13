# Phase 1 ingestion references

Run `make eval-ingestion` from the repository root with the 25-issuer corpus and
the FY2026 quarterly demo filings in PostgreSQL. The gate measures 60 section
spans and 47 XBRL observations. The source URL is included on each row.

- `sections.jsonl` covers the first six linked body items from each of ten SEC
  filings. The sample represents five 10-Ks and five 10-Qs across seven issuers.
  The reference boundaries start at the headings reached by the issuer's
  table-of-contents links. They end at the next included item, the next part
  heading, or the document end. Offsets and SHA-256 hashes are measured over the
  filing's normalized text. The labels came from the filing anchors without
  consulting the retrieved sections or the ingester's header selection.
- `facts.jsonl` transcribes the displayed amounts in the FY2024 Apple and Microsoft
  Item 8 financial statements and the Apple FY2026 Q2 Part I Item 1 income
  statement. The source contexts supply the fiscal dates and the inline values
  supply the sign and scale. The sample covers annual durations, balance-sheet
  instants, shares, earnings per share, signed amounts, and two durations ending
  on the same quarterly reporting date. USD rows from the annual statements
  are displayed in millions. Apple's weighted-average shares are displayed in
  thousands. Microsoft's weighted-average shares are displayed in millions.

Three sampled source documents also run as offline parser regressions. Their
tests use the same fixed boundaries and hashes.

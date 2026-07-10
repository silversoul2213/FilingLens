# /ask e2e fixture corpus — provenance

`ask_chunks.jsonl` rows are **verbatim copies of rows in the backfilled
`chunks` table**, read on 2026-07-10 with read-only SELECTs (script inline in
the commit that added this file). Nothing is paraphrased; `char_start`/
`char_end`/`token_count` are the ingested values and satisfy
`char_end - char_start == len(text)` (asserted at generation time). Offsets are
section-relative per the chunker contract.

| chunk_id                                                                                             | why it is here                                                                                                                                                                              |
| ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `0000320193-23-000106:item_7:3`                                                                      | AAPL FY2023 net-sales-by-category table — carries **Total net sales $383,285** (hand-verified against XBRL in the Day-1 smoke). The citable evidence for the AAPL e2e.                      |
| `0000320193-23-000106:item_7:2`                                                                      | AAPL FY2023 net sales by region — overlapping window that also carries 383,285; makes ranking order irrelevant to the figure assertion.                                                     |
| `0000320193-23-000106:item_1a:0`                                                                     | AAPL risk factors, **no comma-grouped figures** — the retrieved-but-unsupported abstain case.                                                                                               |
| `0001045810-26-000021:item_15:48`                                                                    | NVDA FY2026 segment-information note — carries **Total revenue $215,938** under **item_15** (financials live there; item_8 is a pointer). The citable evidence for the NVDA regression e2e. |
| `0001045810-26-000021:item_15:47`                                                                    | NVDA pension note whose overlap tail reaches into the same revenue table (also carries 215,938, same section).                                                                              |
| `0001045810-26-000021:item_8:0`                                                                      | The NVDA **item_8 cross-reference pointer stub** — the exact artifact of the fixed section-parser regression, kept as a realistic distractor.                                               |
| `0000950170-25-100235:item_1a:0`, `0001628280-26-003942:item_1a:0`, `0001652044-26-000018:item_1a:0` | MSFT / META / GOOGL risk-factor openers — figure-free corpus noise so retrieval has something to rank against.                                                                              |

Regenerating requires a populated corpus (`make backfill`) and is a deliberate
act: re-run the SELECTs, re-verify the two hand-checked figures (AAPL 383,285;
NVDA 215,938) against XBRL, and update this table. e2e assertions key on
accession + figure-in-quote, never `chunk_index`, so re-chunking does not
silently invalidate them.

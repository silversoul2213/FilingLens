# Agents test fixtures — provenance

- `anthropic_messages_response.json` — a **hand-authored** replay cassette in the
  documented Anthropic `/v1/messages` response shape (message envelope, one text
  content block, `usage.input_tokens`/`output_tokens`). Authored 2026-07-10 from the
  Messages API reference; the token counts (412/31) and message id are invented
  fixture values, chosen so tests assert them independently of any implementation
  output. The text block deliberately carries a citation tag in the strict
  `[accession:section_key:chunk_index]` format.
- Error bodies (401 authentication_error, 529 overloaded_error) are inlined in
  `test_synthesizer.py` — one-line envelopes from the same API reference.

Refreshing these with genuinely recorded responses is a deliberate act
(`make record-cassettes`, still a stub) — never a side effect of a test run.
No test in this package performs live network I/O (`respx.mock` intercepts all).

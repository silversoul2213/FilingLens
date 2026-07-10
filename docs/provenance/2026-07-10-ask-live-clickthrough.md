# /ask live click-through — 2026-07-10 (Day-2 park evidence)

**Status: evidence, not ground truth.** These are real live-model outputs captured
for provenance. They must NEVER seed a gold answer (golden data is hand-authored
from source XBRL only).

Setup: main @ 6d0ad88, `uv run --group models uvicorn --factory api.main:create_app`,
live Postgres corpus (5-co backfill), model `claude-haiku-4-5` (served as
`claude-haiku-4-5-20251001`), temperature 0 (hardcoded in `AnthropicAnswerModel`),
prompt `answer_v1` (hash `70e1a1b4ba3e`). Pricing used for spend: $1/MTok in, $5/MTok out.

## Call 1 — AAPL FY2023 total net sales · ⚠️ PARTIAL (flagged, not waved)

- Question: "What was Apple's total net sales in fiscal 2023?" filters `{ticker: AAPL, fiscal_year: 2023}`
- HTTP 200 `status=answered` in 34.9s (cold start: bge + cross-encoder loaded on first request)
- Answer: **"Apple's total net sales in fiscal 2023 were $383.285 billion."**
- Citation: `0000320193-23-000106:item_7:0` (MD&A, right filing + section), span 0–2184,
  **span verified**: `sections.text[char_start:char_end] == quote` exactly (2184 chars)
- Meta: one Haiku call, 5311 in / 39 out tokens → **$0.0055**

Acceptance breakdown:

- ✅ right filing + section (`0000320193-23-000106:item_7`)
- ✅ span resolves exactly on the live path
- ✅ meta sane (single call, tokens logged, spend derived)
- ❌ **verbatim-figure grounding failed**: the answer states `$383.285 billion`, but the
  cited quote says `$383.3 billion` — the model took `383,285` ($M) from a _different_
  context chunk (the item_7 net-sales table; its precision proves it was in context),
  **converted the scale to billions**, and attached the narrative chunk's tag. This
  violates answer_v1 rule 3 (copy numbers verbatim, never convert). The fast-path
  citation machinery held (tag valid, span exact); what it cannot catch is that the
  quoted span does not contain the stated figure — that is precisely the Day-3
  verifier's job (numeric re-derivation vs XBRL + NLI per claim vs cited chunk).
  Known open gap at park; do not overclaim fast-path faithfulness in the README.

## Call 2 — NVDA FY2026 total revenue · ✅ PASS (all criteria)

- Question: "What was NVIDIA's total revenue in fiscal year 2026?" filters `{ticker: NVDA, fiscal_year: 2026}`
- HTTP 200 `status=answered` in 13.8s (warm models)
- Answer: **"NVIDIA's total revenue in fiscal year 2026 was $215,938 million."** (verbatim figure)
- Citation: `0001045810-26-000021:item_15:49`, section **item_15** (NOT the item_8
  cross-reference pointer stub — the live-path regression check the fixtures guarded),
  quote contains `215,938`, span 93006–95188 **verified exact** against the stored section
- Meta: one Haiku call, 5745 in / 40 out tokens → **$0.0059**

Total live spend this click-through: **≈ $0.0114** (plus $0.00003 for the key-verification ping).

Raw envelopes captured at `/tmp/ask_aapl_live.json`, `/tmp/ask_nvda_live.json` during the
session (ephemeral); the material fields are transcribed above.

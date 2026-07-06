---
description: Run the full exit gate for a phase — quality checks, evals vs targets, and independent subagent sign-off — then record results and tag. Usage: /phase-gate <phase-number>
argument-hint: <phase-number>
---

Run the exit gate for **Phase $1** of FilingLens. Follow these steps exactly, in
order. Do not skip, reorder, or soften any step. If any step fails, stop, report,
fix, and restart the gate from step 2.

1. **Preflight.** Confirm the working tree contains only this phase's intended
   changes (`git status`). Open the Phase $1 section of `IMPLEMENTATION_PLAN.md`
   and list its exit-gate checklist and target metrics in your response so the
   human can see exactly what is being gated.

2. **Quality gate.** Run `make gate`. If any command fails, paste the exact failing
   output, stop the gate, and fix via the normal TDD loop before restarting.

3. **Metrics vs targets.** For every target in the Phase $1 table, state
   target vs measured actual (with n and mode replay/live). Any unmet target stops
   the gate: either fix and restart, or explicitly ask the human to renegotiate the
   target (which requires a `docs/METRICS.md` changelog entry) — never proceed
   silently.

4. **Independent verification (all must PASS):**
   a. Invoke `@agent-qa-gatekeeper` on the full phase diff.
   b. Invoke `@agent-code-reviewer` on the full phase diff.
   c. If this phase touched `packages/evals/**`, prompts, model choices, or any
      threshold — invoke `@agent-eval-auditor`. (Phases 2, 3, 5, and 8 always
      require it.)
   Fix everything blocking, then restart from step 2. Do not argue a FAIL away.

5. **Record.** Append a gate report to `docs/METRICS.md`: date, phase, each metric
   target→actual (with n), subagent verdicts, and any changelog entries created.
   Update the phase-status table and the CURRENT PHASE header to Phase $1 + 1.
   Check off completed tasks in `IMPLEMENTATION_PLAN.md`.

6. **Seal.** Commit `chore(phase-$1): gate passed — <one-line metric summary>` and
   tag `phase-$1-complete`.

7. **Report.** Print a compact gate summary: what passed, the headline numbers, any
   renegotiated targets, and the first task of the next phase.

A phase is complete ONLY when steps 1–6 all succeeded in a single uninterrupted pass.

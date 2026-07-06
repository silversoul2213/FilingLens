#!/usr/bin/env bash
# PreToolUse hook: freeze the golden eval dataset and the sealed holdout.
# Blocks Write/Edit tool calls targeting protected paths unless the human has
# explicitly set ALLOW_GOLDEN_EDITS=1 for this session (eval-governance process:
# see IMPLEMENTATION_PLAN.md section 5).
#
# Hook contract: JSON on stdin; exit 0 = allow, exit 2 = block (stderr goes back
# to Claude as the reason). Uses python3 (already required by this repo) instead
# of jq so the guard works on any machine that can run the project.

set -u

INPUT=$(cat)

FILE=$(printf '%s' "$INPUT" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    ti = d.get("tool_input") or {}
    print(ti.get("file_path") or ti.get("path") or "")
except Exception:
    print("")
' 2>/dev/null)

# Not a file-targeting call we understand -> allow.
[ -z "$FILE" ] && exit 0

case "$FILE" in
  *packages/evals/golden/*|*packages/evals/holdout/*)
    if [ "${ALLOW_GOLDEN_EDITS:-0}" = "1" ]; then
      exit 0
    fi
    {
      echo "BLOCKED: '$FILE' is in the frozen eval dataset."
      echo "Golden/holdout files are immutable after Phase 3 sign-off."
      echo "Legitimate change process (IMPLEMENTATION_PLAN.md section 5):"
      echo "  1. Human runs the session with ALLOW_GOLDEN_EDITS=1"
      echo "  2. Change is add-only where possible and reviewed by @agent-eval-auditor"
      echo "  3. A version note is added to docs/METRICS.md changelog"
      echo "Do not attempt to work around this hook."
    } >&2
    exit 2
    ;;
esac

exit 0

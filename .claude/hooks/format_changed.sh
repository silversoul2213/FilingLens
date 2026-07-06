#!/usr/bin/env bash
# PostToolUse hook: auto-format whatever file Claude just wrote or edited.
# Best-effort: formatting problems never block the agent (always exit 0);
# lint/type errors are caught later by `make gate` and the qa-gatekeeper.
# Uses python3 (already required by this repo) instead of jq for portability.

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

if [ -z "$FILE" ] || [ ! -f "$FILE" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

case "$FILE" in
  *.py)
    uv run ruff format "$FILE" >/dev/null 2>&1 || true
    uv run ruff check --fix --quiet "$FILE" >/dev/null 2>&1 || true
    ;;
  *.ts|*.tsx|*.js|*.jsx|*.css|*.json|*.md|*.yaml|*.yml)
    if [ -x "apps/web/node_modules/.bin/prettier" ]; then
      apps/web/node_modules/.bin/prettier --write --log-level silent "$FILE" >/dev/null 2>&1 || true
    fi
    ;;
esac

exit 0

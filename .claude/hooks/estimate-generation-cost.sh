#!/usr/bin/env bash
# PreToolUse wrapper. Kept as a thin shim so the logic lives in Python and
# stays portable: the .sh only exists to match the convention already used by
# block-secret-commit.sh, and needs Git Bash on Windows.
#
# Never fails the hook: a missing interpreter must not stop a generation.
set -uo pipefail

for py in python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    exec "$py" "$(dirname "$0")/estimate_generation_cost.py"
  fi
done

# No interpreter found. Exit 0 so the tool call proceeds unpriced.
exit 0

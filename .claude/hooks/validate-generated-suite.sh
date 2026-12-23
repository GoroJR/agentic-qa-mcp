#!/usr/bin/env bash
# PostToolUse wrapper. See estimate-generation-cost.sh for why this shim exists.
set -uo pipefail

for py in python3 python py; do
  if command -v "$py" >/dev/null 2>&1; then
    exec "$py" "$(dirname "$0")/validate_generated_suite.py"
  fi
done
exit 0

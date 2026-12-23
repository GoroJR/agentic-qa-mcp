#!/usr/bin/env bash
# PostToolUse wrapper. A thin shim so the logic stays in Python; needs Git Bash on
# Windows, like block-secret-commit.sh.
#
# THE PROJECT VENV COMES FIRST, AND THAT IS THE WHOLE POINT OF THIS FILE.
# The hooks import pydantic through evals/schemas.py. A bare `python` on PATH
# is the system interpreter, which does not have the project's dependencies -
# so picking PATH first made the validator exit 0 and report nothing, on a
# machine where it looked installed. Silence reads as "clean", which is the
# worst answer a checker can give.
#
# Never fails the hook: a missing interpreter must not stop a generation.
set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
script="$here/validate_generated_suite.py"

for candidate in \
  "$repo/.venv/Scripts/python.exe" \
  "$repo/.venv/bin/python" \
  "$repo/venv/Scripts/python.exe" \
  "$repo/venv/bin/python"
do
  [ -x "$candidate" ] && exec "$candidate" "$script"
done

for py in python3 python py; do
  command -v "$py" >/dev/null 2>&1 && exec "$py" "$script"
done

exit 0

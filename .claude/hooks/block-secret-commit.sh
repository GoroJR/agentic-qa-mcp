#!/usr/bin/env bash
# PreToolUse hook: refuse to commit credentials or generated artifacts.
#
# This repo keeps live Jira and Anthropic credentials in .env, and writes
# generated suites, caches and logs into output/. All of it is gitignored --
# but `git add -f`, a stray `git add .` after an ignore-rule edit, or a
# rebase that resurrects an old path all route around .gitignore. This hook
# checks what is actually staged at the moment of commit, which is the only
# state that matters.
#
# Exit 0 = allow, exit 2 = block and show the message to Claude.

set -uo pipefail

payload=$(cat)

command=$(printf '%s' "$payload" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
print(data.get("tool_input", {}).get("command", ""))
' 2>/dev/null)

# Only interested in commits.
case "$command" in
  *"git commit"*) ;;
  *) exit 0 ;;
esac

project_dir="${CLAUDE_PROJECT_DIR:-$(pwd)}"
cd "$project_dir" 2>/dev/null || exit 0

staged=$(git diff --cached --name-only 2>/dev/null) || exit 0
[ -z "$staged" ] && exit 0

blocked=$(printf '%s\n' "$staged" | grep -E '(^|/)\.env$|(^|/)\.env\.[^/]*$|(^|/)output/|(^|/)extraction\.log$|\.key$|\.pem$' | grep -v '\.env\.example$')

if [ -n "$blocked" ]; then
  {
    echo "Blocked: the staged changes include files that must not be committed."
    echo
    printf '%s\n' "$blocked" | sed 's/^/  /'
    echo
    echo "These hold credentials or generated output. Unstage them and commit again:"
    echo
    printf '%s\n' "$blocked" | sed 's/^/  git restore --staged /'
  } >&2
  exit 2
fi

exit 0

#!/usr/bin/env bash
#
# Set up this project on a fresh macOS or Linux machine: virtualenv,
# dependencies, .env, verification. Idempotent - safe to re-run. It never
# overwrites an existing .env, and never prints or asks for your API key.
#
#   ./scripts/setup.sh            # full setup
#   ./scripts/setup.sh --no-tests # skip the verification run
#   ./scripts/setup.sh --force    # recreate the virtualenv
#
set -euo pipefail

MIN_MAJOR=3
MIN_MINOR=10

if [ -t 1 ]; then
    CYAN=$'\033[36m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'; OFF=$'\033[0m'
else
    CYAN=''; GREEN=''; YELLOW=''; RED=''; OFF=''
fi
step() { printf '\n%s==> %s%s\n' "$CYAN" "$1" "$OFF"; }
ok()   { printf '    %sok    %s%s\n' "$GREEN" "$1" "$OFF"; }
note() { printf '    %snote  %s%s\n' "$YELLOW" "$1" "$OFF"; }
die()  { printf '\n%sSETUP FAILED: %s%s\n' "$RED" "$1" "$OFF" >&2; exit 1; }

RUN_TESTS=1
FORCE=0
for arg in "$@"; do
    case "$arg" in
        --no-tests) RUN_TESTS=0 ;;
        --force)    FORCE=1 ;;
        -h|--help)  sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)          die "unknown option: $arg" ;;
    esac
done

# Repo root is the parent of scripts/, so this works from any directory.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
printf 'Project: %s\n' "$ROOT"

# ------------------------------------------------------------------ Python
step "Looking for Python ${MIN_MAJOR}.${MIN_MINOR} or newer"

find_python() {
    local candidate version major minor
    for candidate in python3 python; do
        command -v "$candidate" >/dev/null 2>&1 || continue
        version="$("$candidate" -c 'import sys; print("%d %d" % sys.version_info[:2])' 2>/dev/null)" || continue
        major="${version% *}"; minor="${version#* }"
        if [ "$major" -lt "$MIN_MAJOR" ] ||
           { [ "$major" -eq "$MIN_MAJOR" ] && [ "$minor" -lt "$MIN_MINOR" ]; }; then
            note "$candidate is Python $major.$minor - too old, skipping"
            continue
        fi
        printf '%s %s.%s' "$candidate" "$major" "$minor"
        return 0
    done
    return 1
}

if ! PY_FOUND="$(find_python)"; then
    die "no Python ${MIN_MAJOR}.${MIN_MINOR}+ found. Install it (macOS: brew install python@3.12; Debian/Ubuntu: sudo apt install python3 python3-venv) and run this again."
fi
PY="${PY_FOUND% *}"
ok "Python ${PY_FOUND#* } via '$PY'"

# ------------------------------------------------------------------ virtualenv
step "Virtual environment (.venv)"

if [ "$FORCE" -eq 1 ] && [ -d .venv ]; then
    rm -rf .venv
    note "removed the existing .venv (--force)"
fi

VENV_PY="$ROOT/.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
    "$PY" -m venv .venv || die "could not create the virtual environment (Debian/Ubuntu may need: sudo apt install python3-venv)"
    ok "created .venv"
else
    ok ".venv already exists"
fi
[ -x "$VENV_PY" ] || die "expected $VENV_PY but it is not there"

# ------------------------------------------------------------------ dependencies
step "Installing dependencies"
"$VENV_PY" -m pip install --quiet --upgrade pip || note "pip could not upgrade itself - continuing"
"$VENV_PY" -m pip install --quiet -r requirements.txt -r requirements-dev.txt \
    || die "pip install failed"
ok "dependencies installed"

# ------------------------------------------------------------------ .env
step "Configuration (.env)"

if [ ! -f .env ]; then
    if [ -f .env.example ]; then
        cp .env.example .env
        ok "created .env from .env.example"
    else
        printf 'ANTHROPIC_API_KEY=\n' > .env
        ok "created an empty .env"
    fi
    chmod 600 .env 2>/dev/null || true
else
    ok ".env already exists - left untouched"
fi

# Check only whether a real-looking key is present. The value is never printed,
# logged, or sent anywhere - only its length and whether it is the placeholder.
key_line="$(grep -E '^[[:space:]]*ANTHROPIC_API_KEY[[:space:]]*=' .env 2>/dev/null | tail -1 || true)"
key_val="$(printf '%s' "${key_line#*=}" | tr -d '[:space:]\"'"'"'')"
key_state=ok
[ -z "$key_val" ] && key_state=empty
case "$key_val" in *...*) key_state=placeholder ;; esac
[ "$key_state" = ok ] && [ "${#key_val}" -lt 20 ] && key_state=placeholder

case "$key_state" in
    ok)
        ok "ANTHROPIC_API_KEY looks set" ;;
    empty)
        note "ANTHROPIC_API_KEY is empty - offline tests still run, generation does not" ;;
    placeholder)
        note "ANTHROPIC_API_KEY is still the placeholder from .env.example" ;;
esac
if [ "$key_state" != ok ]; then
    note "Get a key at https://platform.claude.com/settings/keys, then put it in .env"
fi

# ------------------------------------------------------------------ verify
if [ "$RUN_TESTS" -eq 1 ]; then
    step "Running the offline test suite (no API calls, no cost)"
    "$VENV_PY" -m pytest -q || die "tests failed - the setup is not usable yet"
    ok "all tests passed"
fi

# ------------------------------------------------------------------ done
printf '\n%sSetup complete.%s\n' "$GREEN" "$OFF"
cat <<'NEXT'

Activate the environment in this shell:
    source .venv/bin/activate

Then, with a key in .env, run the generator against a real Apache Jira story:
    python -m evals.run_evals --cases real_fineract_client_status_filter --framework v1 --no-judge
    python -m evals.run_evals --cases real_fineract_client_status_filter --framework v2 --no-judge

Validate one suite you already have, free and offline:
    python -m evals.validate path/to/suite.json --ac path/to/ac.txt
NEXT

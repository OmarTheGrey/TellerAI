#!/usr/bin/env bash
# scripts/lib.sh: sourced by accept.sh, heldout.sh and milestone.sh. Holds what the hand-off's
# scripts/build.sh had in its header and run(). See spec/04-runbook.md section 7 and SPEC.md A21.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
. build/config.sh                         # BUILD_USD_PER_RUN, SOLVER_MODEL
VAULT="${TELLER_VAULT:-$HOME/.teller}"    # held-out cases and checksums live outside the repo
mkdir -p build/logs "$VAULT"
MILESTONES="M0 M1 M2 M3 M4 M5 M6 M7 M8 M9 M10"

die()    { echo "$*" >&2; exit 1; }
tagged() { git rev-parse -q --verify "refs/tags/$1" > /dev/null; }

run() {                                   # run <name> <prompt file> [extra instruction] [model]: one separate session
  local log="$PWD/build/logs/$1.json"
  claude -p "$(cat "$2")"$'\n\n'"${3:-}" \
    --permission-mode auto --permission-prompts none \
    --max-budget-usd "$BUILD_USD_PER_RUN" ${4:+--model "$4"} \
    --output-format json > "$log" || return 1
  [ "$(jq -rs 'last | .is_error' "$log" | tr -d '\r')" = "false" ]
}

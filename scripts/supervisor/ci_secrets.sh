#!/usr/bin/env bash
# make ci-secrets: upload the keys and model IDs in .env to the repo's GitHub Actions secrets,
# and TELLER_CI_BUDGET_USD = what the ledger reserves for the CI row (blocked_pr).
# Values go to gh on stdin, never on a command line or to the screen. DRY_RUN=1 prints commands.
set -euo pipefail
. "$(dirname "$0")/env_lib.sh"
ledger="${BUDGET_DIR:-results/budget}/ledger.jsonl"
gh_set() {   # gh_set NAME (value on stdin)
  if [ "${DRY_RUN:-}" = 1 ]; then cat > /dev/null; echo "gh secret set $1"; else gh secret set "$1" > /dev/null; echo "set secret $1"; fi
}
n=0
for k in $PROVIDER_KEYS $MODEL_VARS; do
  env_has "$k" || continue
  env_get "$k" | gh_set "$k"; n=$((n+1))
done
ci_usd=0
if [ -f "$ledger" ]; then
  ci_usd="$(tr -d '\r' < "$ledger" | awk -F'"usd": ' '/"event": "reserve"/ && /"row": "blocked_pr"/ { split($2, a, /[,}]/); s += a[1] } END { printf "%.2f", s + 0 }')"
fi
printf '%s' "$ci_usd" | gh_set TELLER_CI_BUDGET_USD
echo "ci-secrets: $n names from $ENV_FILE, TELLER_CI_BUDGET_USD=$ci_usd"

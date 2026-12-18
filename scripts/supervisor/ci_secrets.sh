#!/usr/bin/env bash
# make ci-secrets: upload the keys and model IDs in .env to the repo's GitHub Actions secrets,
# and TELLER_CI_BUDGET_USD = the CI row's (blocked_pr) outstanding reservation in the ledger.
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
  # The blocked_pr row's outstanding reservation, with budget.py's arithmetic: a release resets the
  # reservation to what was spent; outstanding = reserved - spent, never below zero.
  ci_usd="$(tr -d '\r' < "$ledger" | jq -R 'fromjson? // empty' | jq -rs '
    [.[] | select(.row == "blocked_pr")] | reduce .[] as $e ({r: 0, s: 0};
      if $e.event == "reserve" then .r += ($e.usd // 0)
      elif $e.event == "record" then .s += ($e.usd // 0)
      elif $e.event == "release" then .r = .s
      else . end) | ([.r - .s, 0] | max) * 100 | round / 100' | tr -d '\r')"
fi
ci_usd="$(printf '%.2f' "$ci_usd")"
printf '%s' "$ci_usd" | gh_set TELLER_CI_BUDGET_USD
echo "ci-secrets: $n names from $ENV_FILE, TELLER_CI_BUDGET_USD=$ci_usd"

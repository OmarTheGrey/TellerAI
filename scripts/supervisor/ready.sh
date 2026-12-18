#!/usr/bin/env bash
# make ready: .env has a positive numeric ceiling and at least one provider key, and no line that
# readers could disagree about (decision 105). Host tools only; prints names, never values.
set -euo pipefail
. "$(dirname "$0")/env_lib.sh"
ok=1
issues="$(env_problems)"
if [ -n "$issues" ]; then sed 's/^/problem: /' <<< "$issues"; ok=0; fi
ceiling="$(env_get TELLER_BUDGET_USD)"
if [ -z "$ceiling" ]; then echo "missing: TELLER_BUDGET_USD"; ok=0
elif [[ "$ceiling" =~ ^[0-9]+([.][0-9]+)?$ ]] && awk -v c="$ceiling" 'BEGIN { exit !(c > 0) }'; then echo "set: TELLER_BUDGET_USD"
else echo "invalid: TELLER_BUDGET_USD must be a positive number of dollars"; ok=0; fi
found=()
for k in $PROVIDER_KEYS; do if env_has "$k"; then found+=("$k"); fi; done
if [ ${#found[@]} -gt 0 ]; then echo "set: ${found[*]}"; else echo "missing: a provider key (one of $PROVIDER_KEYS)"; ok=0; fi
# A22: every model is on OpenRouter, so make models-pick refuses without this key.
env_has OPENROUTER_API_KEY || echo "warning: OPENROUTER_API_KEY is not set; make models-pick needs it"
if [ "$ok" = 1 ]; then echo "ready"; exit 0; fi
echo "not ready: fix the names above in $ENV_FILE"
exit 1

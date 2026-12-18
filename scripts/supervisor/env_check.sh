#!/usr/bin/env bash
# make env-check: which configuration names .env sets. Model IDs are printed; keys never are.
# Fails on a missing model variable or ceiling, and on any line readers could disagree about.
set -euo pipefail
. "$(dirname "$0")/env_lib.sh"
missing=0
issues="$(env_problems)"
if [ -n "$issues" ]; then sed 's/^/problem: /' <<< "$issues"; missing=1; fi
for k in TELLER_BUDGET_USD $PROVIDER_KEYS; do
  if env_has "$k"; then echo "set: $k"; fi
done
for k in $MODEL_VARS; do
  if env_has "$k"; then echo "$k=$(env_get "$k")"; else echo "missing: $k"; missing=1; fi
done
env_has TELLER_BUDGET_USD || { echo "missing: TELLER_BUDGET_USD"; missing=1; }
exit "$missing"

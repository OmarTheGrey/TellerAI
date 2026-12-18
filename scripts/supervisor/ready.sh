#!/usr/bin/env bash
# make ready: .env has a ceiling and at least one provider key. Host tools only; names only.
set -euo pipefail
. "$(dirname "$0")/env_lib.sh"
found=()
for k in $PROVIDER_KEYS; do if env_has "$k"; then found+=("$k"); fi; done
ok=1
if env_has TELLER_BUDGET_USD; then echo "set: TELLER_BUDGET_USD"; else echo "missing: TELLER_BUDGET_USD"; ok=0; fi
if [ ${#found[@]} -gt 0 ]; then echo "set: ${found[*]}"; else echo "missing: a provider key (one of $PROVIDER_KEYS)"; ok=0; fi
if [ "$ok" = 1 ]; then echo "ready"; exit 0; fi
echo "not ready: add the missing names to $ENV_FILE"
exit 1

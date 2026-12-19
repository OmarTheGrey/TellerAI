#!/usr/bin/env bash
# make check-e2e / make a11y: the browser tests (web/e2e) from the dev image against the composed
# stack, replaying the `e2e` recording set with no key (plan 10 Tasks 1, 2, 4 and 5).
#
# The stack must already be up in replay mode, with a short approval expiry for the expiry test:
#   TELLER_APPROVAL_EXPIRY_S=20 MODEL_MODE=recorded docker compose up -d --wait
# The dev image needs Playwright's Chromium for the version pinned in web/package.json.
# SPEC=<file under web/e2e> runs one file. Faults are set with make break and always cleared.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

for s in web api mcp-bank; do
  id="$(docker compose ps -q "$s" 2> /dev/null || true)"
  if [ -z "$id" ] || [ "$(docker inspect -f '{{.State.Health.Status}}' "$id")" != healthy ]; then
    echo "check-e2e: service $s is not up and healthy. Start the stack in replay mode first:" >&2
    echo "  TELLER_APPROVAL_EXPIRY_S=20 MODEL_MODE=recorded docker compose up -d --wait" >&2
    exit 2
  fi
done

key="$(docker compose exec -T api cat /run/teller-secrets/operator_password 2> /dev/null || true)"
mkdir -p results/e2e results/a11y

pw() {
  docker compose run --rm -T -e E2E_BASE_URL=http://web:3000 -e E2E_OPERATOR_KEY="$key" dev \
    sh -c "cd web && pnpm install --frozen-lockfile --prefer-offline > /dev/null && pnpm exec playwright test $*"
}

if [ "${SPEC:-}" = "a11y" ]; then
  pw e2e/a11y.spec.ts
  exit 0
fi

# A document waiting for review, for the operator's review test (needs M4's kb-add).
if make -n kb-add > /dev/null 2>&1; then make kb-add FILE=web/e2e/fixtures/review-doc.md; fi

trap 'make unbreak > /dev/null 2>&1 || true' EXIT
pw --grep-invert "@fault" ${SPEC:+e2e/$SPEC}
if [ -z "${SPEC:-}" ] || [ "$SPEC" = failures.spec.ts ]; then
  make break TOOL=get_user_information_by_name MODE=error
  pw --grep "@fault$" e2e/failures.spec.ts
  make unbreak
  make break TOOL=freeze_debit_card_3892 MODE=timeout
  pw --grep "@fault-timeout" e2e/failures.spec.ts
  make unbreak
fi
echo "check-e2e: ok"

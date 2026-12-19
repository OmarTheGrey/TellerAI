#!/usr/bin/env bash
# make ci-reserve [N=conversations] / make ci-release: move the blocked_pr row, which funds CI, and
# set the GitHub secret TELLER_CI_BUDGET_USD to what is left of its reservation (0 after a release),
# so no CI run can spend without an open reservation (M2 review I4). A release first copies every
# finished CI run's spend into the ledger (make ci-ledger).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
verb="${1:-}"; row=blocked_pr
budget() { docker compose run --rm -T -e TELLER_CI_SECRET_SYNC=1 dev-env uv run python scripts/budget.py "$@"; }
case "$verb" in
  reserve)
    if [ -n "${N:-}" ]; then budget reserve --row "$row" --conversations "$N"; else budget reserve --row "$row"; fi ;;
  release)
    make -s ci-ledger
    budget release --row "$row" ;;
  *) echo "usage: ci_row.sh reserve|release" >&2; exit 2 ;;
esac
make -s ci-secrets

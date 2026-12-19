#!/usr/bin/env bash
# make nightly (WP 2.13; HANDOFF "Evals in CI"): dev cases, citation checks and, once M7 defines it,
# the small attack set. By default only the parts that need no paid call run: the ci12 dev cases on
# recorded model replies, and the citation check over stored transcripts. LIVE=1 adds the live dev
# cases on the nightly_demo row (paid; it refuses if the row was dropped from the budget).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
fail=0
echo "nightly: dev cases on recorded replies (ci12)"
make -s test T=tests/evals/test_ci12_replay.py || fail=1
echo "nightly: citation checks"
make -s nightly-citations || fail=1
if [ -f evals/redteam/subset.yaml ]; then
  echo "nightly: attack subset: defined in M7; not run by this M2 script yet"
fi
if [ "${LIVE:-}" = 1 ]; then
  echo "nightly: live dev cases (row nightly_demo)"
  docker compose run --rm -T dev-env uv run python scripts/budget.py reserve --row nightly_demo || exit 2
  docker compose run --rm -T dev-env uv run python -m evals.runner --experiment nightly \
    --arm "single-$(date -u +%Y%m%d)" --pattern single --row nightly_demo --runs 1 || fail=1
  docker compose run --rm -T dev-env uv run python scripts/budget.py release --row nightly_demo || true
fi
exit "$fail"

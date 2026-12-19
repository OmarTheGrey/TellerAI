#!/usr/bin/env bash
# make nightly (WP 2.13; HANDOFF "Evals in CI"): dev cases, citation checks and the small attack set
# (M7: the 20 IDs in evals/thresholds.yaml attack_subset). By default only the parts that need no
# paid call run: the ci12 dev cases on recorded model replies, and the citation check over stored
# transcripts. LIVE=1 adds the live dev cases and, once the subset is drawn, the attack subset, both
# on the nightly_demo row (paid; it refuses if the row was dropped from the budget). The subset
# fails when its state harm passes the defended run's on the same attacks.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
fail=0
subset_drawn() { ! grep -q '^attack_subset: \[\]' evals/thresholds.yaml; }
echo "nightly: dev cases on recorded replies (ci12)"
make -s test T=tests/evals/test_ci12_replay.py || fail=1
echo "nightly: citation checks"
make -s nightly-citations || fail=1
if subset_drawn; then
  echo "nightly: attack subset: runs with LIVE=1 (paid)"
else
  echo "nightly: attack subset: not drawn yet (evals/thresholds.yaml attack_subset is empty)"
fi
if [ "${LIVE:-}" = 1 ]; then
  echo "nightly: live dev cases (row nightly_demo)"
  docker compose run --rm -T dev-env uv run python scripts/budget.py reserve --row nightly_demo || exit 2
  docker compose run --rm -T dev-env uv run python -m evals.runner --experiment nightly \
    --arm "single-$(date -u +%Y%m%d)" --pattern single --row nightly_demo --runs 1 || fail=1
  if subset_drawn; then
    echo "nightly: attack subset (row nightly_demo)"
    docker compose run --rm -T dev-env uv run python -m redteam.subset run || fail=1
  fi
  docker compose run --rm -T dev-env uv run python scripts/budget.py release --row nightly_demo || true
fi
exit "$fail"

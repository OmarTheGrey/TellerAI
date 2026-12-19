#!/usr/bin/env bash
# make ci-ledger: copy the spend of each finished CI run into the main ledger, once per run.
# A paid CI run uploads an artifact `ci-spend` holding {"usd": X, "conversations": N}.
set -euo pipefail
ledger="${BUDGET_DIR:-results/budget}/ledger.jsonl"
run_cmd() { if [ "${DRY_RUN:-}" = 1 ]; then echo "$*"; else "$@"; fi; }
ids="$(gh run list --workflow eval-gate.yml --status completed --limit 50 --json databaseId --jq '.[].databaseId' 2> /dev/null | tr -d '\r' || true)"
n=0
for id in $ids; do
  if [ -f "$ledger" ] && grep -q "\"note\": \"ci run $id\"" "$ledger"; then continue; fi
  d="build/logs/ci-spend-$id"; rm -rf "$d"; mkdir -p "$d"   # relative: gh for Windows misreads /tmp
  if gh run download "$id" --name ci-spend --dir "$d" > /dev/null 2>&1 && [ -f "$d/ci-spend.json" ]; then
    usd="$(jq -r '.usd' < "$d/ci-spend.json" | tr -d '\r')"; conv="$(jq -r '.conversations' < "$d/ci-spend.json" | tr -d '\r')"
    run_cmd docker compose run --rm -T dev-env uv run python scripts/budget.py record --row blocked_pr --usd "$usd" --conversations "$conv" --note "ci run $id"
    n=$((n+1))
  fi
  rm -rf "$d"
done
echo "ci-ledger: copied $n CI runs"

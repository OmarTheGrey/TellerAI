#!/usr/bin/env bash
# Stack test (plan 11 task 2): every claim in evals/claims.yaml reproduces from the committed
# results, through the same make target the demo uses for one claim. Unpaid.
set -euo pipefail
cd "$(dirname "$0")/../.."
make -s reproduce-all

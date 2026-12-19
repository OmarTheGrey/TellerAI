#!/usr/bin/env bash
# `make case` stays under five minutes with the four roles (plan 06 task 5; WP 5.5). PAID: five
# live conversations on the `case` row, so it runs only with LIVE=1 (make check-compose skips it).
# The case: the dev case the single agent took longest on in the M2 baseline
# (results/baselines/single/runs.jsonl), run with PATTERN=multi.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }
if [ "${LIVE:-0}" != 1 ]; then echo "skip: case_time.sh is a paid run (LIVE=1 runs it)"; exit 0; fi

case_id="$(jq -rs 'group_by(.case_id) | map({id: .[0].case_id, s: (map(.duration_s) | add / length)})
  | max_by(.s) | .id' results/baselines/single/runs.jsonl)"
file="evals/cases/dev/$case_id.yaml"
[ -f "$file" ] || fail "no dev case file for $case_id"
make -s case FILE="$file" PATTERN=multi
summary="results/case/$case_id/summary.json"
[ "$(jq -r .pattern "$summary")" = multi ] || fail "the case did not run the multi-agent"
wall="$(jq -r .wall_seconds "$summary")"
awk -v w="$wall" 'BEGIN { exit !(w < 300) }' || fail "make case took ${wall} s with four roles (limit 300)"
echo "ok: make case on $case_id with four roles took ${wall} s (under 300)"

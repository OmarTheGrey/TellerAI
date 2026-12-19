#!/usr/bin/env bash
# The must-have checks CI runs from M3 on (spec/02-milestones.md WP 3.9), on a clean runner with no key:
#   1. clean start: the stack comes up healthy from a clean copy (tests/compose/up.sh)
#   2. eval set: make validate counts and checks the cases, held-out hashes included (amendment A9)
#   3. traffic simulator: make traffic N=20 replays 20 recorded sessions with no miss
# The fourth, the secret scan, is pr.yml's `secrets` job.
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "== 1. clean start"
bash tests/compose/up.sh
echo "== 2. eval set"
make validate
echo "== 3. traffic simulator (make traffic N=20)"
out="$(make traffic N=20 2>&1)" || { echo "$out" | tail -30; echo "FAIL: make traffic N=20"; exit 1; }
echo "$out" | tail -3
grep -qE 'simulator: 20 sessions run .*; 0 with a recording miss' <<< "$out" \
  || { echo "FAIL: make traffic N=20 did not replay 20 sessions without a miss"; exit 1; }
echo "ok: must-haves pass"

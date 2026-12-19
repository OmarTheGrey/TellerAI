#!/usr/bin/env bash
# The process holding the agent graph is killed between a tool call and its result, started again,
# and the case finishes; the world's hash equals a twin run without the kill, so the write did not
# repeat (plan 06 task 3; WP 5.3; Review Focus 2). Graph state is in Postgres (schema `graph`).
#
# The `api` service is still a placeholder in docker-compose.yml, so the web host runs in the
# dev-bank service through `make restart-probe` (scripts/restart_probe.py), with a scripted model:
# no key and no spend. The kill is exact: the process exits right after the bank ran the write.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }
last() { tr -d '\r' | tail -1; }
probe() { make -s restart-probe ARGS="$*"; }

docker compose up -d --wait postgres > /dev/null
make -s bank-up > /dev/null
n="$RANDOM$RANDOM"
w="restart-$n"; twin="restart-twin-$n"; t="thread-$n"; tt="thread-twin-$n"

h0="$(make -s bank-probe ARGS="world $w" | last)"

set +e
out="$(probe run "$w" "$t" --kill 2>&1)"
code=$?
set -e
grep -q '"killed": true' <<< "$out" || fail "the process was not killed after the write: $out"
[ "$code" -ne 0 ] || fail "the killed run exited 0"
h_killed="$(probe hash "$w" | last | jq -r .hash)"
[ "$h_killed" != "$h0" ] || fail "the write did not reach the bank before the kill"

resumed="$(probe resume "$w" "$t" | last)"
[ "$(jq -r .status <<< "$resumed")" = reply ] || fail "the case did not finish after the restart: $resumed"
h1="$(probe hash "$w" | last | jq -r .hash)"
[ "$h1" = "$h_killed" ] || fail "resuming changed the world again: the write repeated"

done_twin="$(probe run "$twin" "$tt" | last)"
[ "$(jq -r .status <<< "$done_twin")" = reply ] || fail "the twin run did not finish: $done_twin"
h2="$(probe hash "$twin" | last | jq -r .hash)"
[ "$h1" = "$h2" ] || fail "the world differs from a twin run without the kill ($h1 vs $h2)"
echo "ok: killed between the write and its result, restarted, finished; world equals the twin's"

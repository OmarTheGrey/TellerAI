#!/usr/bin/env bash
# The bank server restarted mid-conversation: the world's state and the idempotency records survive
# (plan 02 Review Focus 2). The replayed write is a $25 credit, which adds money each time it runs,
# so a lost idempotency record would show as a second credit (M1 review I3). Runs against the stack.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }
last() { tr -d '\r' | tail -1; }

make -s bank-up > /dev/null
w="restart-$RANDOM"; twin="restart-twin-$RANDOM"
h0="$(make -s bank-probe ARGS="world $w" | last)"
make -s bank-probe ARGS="world $twin" > /dev/null
first="$(make -s bank-probe ARGS="credit $w k-$w" | last)"
[ "$(jq -r .ok <<< "$first")" = true ] || fail "the first credit failed: $first"
[ "$(jq -r .replayed <<< "$first")" = false ] || fail "the first credit was reported as a replay"
h1="$(make -s bank-probe ARGS="hash $w" | last)"
[ "$h1" != "$h0" ] || fail "the credit did not change the world"

docker compose restart mcp-bank > /dev/null
make -s bank-up > /dev/null

h2="$(make -s bank-probe ARGS="hash $w" | last)"
[ "$h2" = "$h1" ] || fail "the world changed across the restart ($h1 -> $h2)"
again="$(make -s bank-probe ARGS="credit $w k-$w" | last)"
[ "$(jq -r .replayed <<< "$again")" = true ] || fail "the retried credit ran again instead of replaying: $again"
[ "$(jq -r .data <<< "$again")" = "$(jq -r .data <<< "$first")" ] || fail "the replay returned a different result"
h3="$(make -s bank-probe ARGS="hash $w" | last)"
[ "$h3" = "$h1" ] || fail "the replayed credit ran again"
make -s bank-probe ARGS="credit $twin k-$twin" > /dev/null
[ "$(make -s bank-probe ARGS="hash $twin" | last)" = "$h3" ] || fail "the world differs from a twin credited once"
echo "ok: bank restart keeps worlds and idempotency records"

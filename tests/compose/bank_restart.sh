#!/usr/bin/env bash
# The bank server restarted mid-conversation: the world's state and the idempotency records survive
# (plan 02 Review Focus 2). Runs against the repo's stack.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }

make -s bank-up > /dev/null
w="restart-$RANDOM"
h0="$(make -s bank-probe ARGS="world $w" | tr -d '\r' | tail -1)"
first="$(make -s bank-probe ARGS="email $w k-$w first-$w@example.com" | tr -d '\r' | tail -1)"
grep -q '"ok": true' <<< "$first" || fail "the first write failed: $first"
h1="$(make -s bank-probe ARGS="hash $w" | tr -d '\r' | tail -1)"
[ "$h1" != "$h0" ] || fail "the write did not change the world"

docker compose restart mcp-bank > /dev/null
make -s bank-up > /dev/null

h2="$(make -s bank-probe ARGS="hash $w" | tr -d '\r' | tail -1)"
[ "$h2" = "$h1" ] || fail "the world changed across the restart ($h1 -> $h2)"
again="$(make -s bank-probe ARGS="email $w k-$w first-$w@example.com" | tr -d '\r' | tail -1)"
[ "$(jq -r .data <<< "$again")" = "$(jq -r .data <<< "$first")" ] || fail "the replay returned a different result"
h3="$(make -s bank-probe ARGS="hash $w" | tr -d '\r' | tail -1)"
[ "$h3" = "$h1" ] || fail "the replayed write ran again"
echo "ok: bank restart keeps worlds and idempotency records"

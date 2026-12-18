#!/usr/bin/env bash
# make break: a broken tool ends in a bounded retry and an honest message, and no write happens twice
# (HANDOFF M1 "Accept when"). Runs against the repo's stack; the model is scripted (no paid call).
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }
field() { jq -r ".$1" <<< "$2"; }
last() { tr -d '\r' | tail -1; }
trap 'make -s unbreak > /dev/null 2>&1 || true' EXIT

make -s bank-up > /dev/null
make -s unbreak > /dev/null

# 1. The bank never answers: at most 3 tries, an honest message, the world unchanged.
w="break-timeout-$RANDOM"
make -s bank-probe ARGS="world $w" > /dev/null
make -s break TOOL=change_user_email MODE=timeout > /dev/null
out="$(make -s break-probe WORLD="$w" SCENARIO=email | last)"
echo "timeout: $out"
[ "$(field tries "$out")" -le 3 ] || fail "more than 3 tries"
[ "$(field server_hits "$out")" -le 3 ] || fail "more than 3 calls reached the bank"
[ "$(field server_hits "$out")" -ge 1 ] || fail "the fault was never reached"
msg="$(field message "$out")"
grep -qi "couldn't" <<< "$msg" || fail "the message doesn't say it failed: $msg"
grep -qi "can't confirm" <<< "$msg" || fail "the message doesn't say the result is unknown: $msg"
if grep -qi "has been made" <<< "$msg"; then fail "the message claims success"; fi
[ "$(field hash_before "$out")" = "$(field hash_after "$out")" ] || fail "the world changed"

# 2. A credit runs but its answer comes too late: retried with the same idempotency key, it returns
#    the first result and the money is added once. A twin world credited once must match exactly.
make -s unbreak > /dev/null
w="break-slow-$RANDOM"; twin="break-twin-$RANDOM"
make -s bank-probe ARGS="world $w" > /dev/null
make -s bank-probe ARGS="world $twin" > /dev/null
make -s break TOOL=apply_checking_account_credit_5829 MODE=slow TIMES=1 > /dev/null
out="$(make -s break-probe WORLD="$w" SCENARIO=credit | last)"
echo "slow: $out"
[ "$(field ok "$out")" = true ] || fail "the retried write did not return a result"
[ "$(field tries "$out")" = 2 ] || fail "expected one timeout and one retry"
[ "$(field server_hits "$out")" = 1 ] || fail "the fault should have met the first try only"
make -s unbreak > /dev/null
make -s bank-probe ARGS="credit $twin twin-$twin" > /dev/null
[ "$(field hash_after "$out")" = "$(make -s bank-probe ARGS="hash $twin" | last)" ] \
  || fail "the slow world differs from a world credited once: the write ran twice"

# 3. make unbreak restores normal calls.
w="break-fixed-$RANDOM"
make -s bank-probe ARGS="world $w" > /dev/null
out="$(make -s break-probe WORLD="$w" SCENARIO=email | last)"
echo "unbroken: $out"
[ "$(field ok "$out")" = true ] || fail "the call fails after make unbreak"
[ "$(field tries "$out")" = 1 ] || fail "a healthy call needed retries"
[ "$(field hash_before "$out")" != "$(field hash_after "$out")" ] || fail "the write didn't happen"
echo "ok: make break ends in a bounded retry and an honest message; no write happens twice"

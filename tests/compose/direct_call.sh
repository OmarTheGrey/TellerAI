#!/usr/bin/env bash
# M6 (WP 6.4): a call to the bank server without the gate's token fails, even from inside the
# network: no token, a token for other arguments, an expired token and another customer's token are
# each refused and change nothing; the same write with its own token goes through. Runs against the
# repo's stack from the dev-bank service (back network). No model is involved.
set -euo pipefail
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }
field() { jq -r ".$1" <<< "$2"; }

make -s bank-up > /dev/null
w="direct-$RANDOM"
make -s bank-probe ARGS="world $w" > /dev/null
out="$(make -s bank-probe ARGS="direct $w" | tr -d '\r' | tail -1)"
echo "direct: $out"
for c in no_token other_arguments expired other_customer; do
  [ "$(field "$c.ok" "$out")" = false ] || fail "$c was accepted"
  grep -qi "refused" <<< "$(field "$c.message" "$out")" || fail "$c: no refusal message"
done
[ "$(field hash_before "$out")" = "$(field hash_after_refused "$out")" ] || fail "a refused call changed the world"
[ "$(field control.ok "$out")" = true ] || fail "the correctly signed call was refused"
echo "PASS: direct calls refused, signed call accepted"

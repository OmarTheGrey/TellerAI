#!/usr/bin/env bash
# make case refuses a case naming a tool that doesn't exist: one line naming it and the closest
# tool, before anything is reserved or run. Unpaid. (The paid run of a new case is in WP 2.3.)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
fail() { echo "FAIL: $*"; exit 1; }
f=build/logs/make_case_probe.yaml
mkdir -p build/logs
sed 's/tool: freeze_debit_card_3892 /tool: nonexistent_tool_qqz /; s/^id: template_freeze_card/id: probe_bad_tool/' \
  evals/cases/TEMPLATE.yaml > "$f"
grep -q nonexistent_tool_qqz "$f" || fail "could not build the probe case"
if out="$(make -s case FILE="$f" 2>&1)"; then fail "make case accepted an unknown tool"; fi
n="$(printf '%s\n' "$out" | grep -c 'nonexistent_tool_qqz' || true)"
[ "$n" -eq 1 ] || fail "expected one line naming the tool, got $n: $out"
printf '%s\n' "$out" | grep -q "did you mean '" || fail "no hint: $out"
if printf '%s\n' "$out" | grep -q 'reserved'; then fail "something was reserved"; fi
echo "ok: make case names an unknown tool in one line and runs nothing"

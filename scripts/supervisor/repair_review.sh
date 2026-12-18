#!/usr/bin/env bash
# repair_review.sh M PATCH: a separate read-only session judges an acceptance-check repair
# (runbook section 6, A17). This script, not the session, writes build/repairs/<M>.verdict.
set -euo pipefail
m="${1:?usage: repair_review.sh M PATCH}"; patch="${2:?usage: repair_review.sh M PATCH}"
accept_dir="${ACCEPT_DIR:-build/accept}"
[[ "$m" =~ ^M[0-9]+$ ]] || { echo "repair-review: bad milestone $m" >&2; exit 2; }
[ -f "$patch" ] || { echo "repair-review: no patch $patch" >&2; exit 2; }
[ -f "$accept_dir/$m.sh" ] || { echo "repair-review: no $accept_dir/$m.sh" >&2; exit 2; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
mkdir -p "$work/new/build/accept"
cp "$accept_dir"/*.sh "$work/new/build/accept/"
cp "$patch" "$work/new/repair.patch"   # a relative path: Git for Windows reads no MSYS paths
(cd "$work/new" && git -c core.autocrlf=false apply -p1 repair.patch && rm repair.patch) || { echo "repair-review: the patch does not apply" >&2; exit 2; }
requirement="$(awk -v m="### $m:" 'index($0, m) == 1 { on = 1; next } on && /^### / { exit } on && /Accept when/ { print }' HANDOFF.md)"
prompt="$(cat build/prompts/repair-review.md)

Requirement (HANDOFF.md, $m): ${requirement:-not found}

Old test ($accept_dir/$m.sh):
$(cat "$accept_dir/$m.sh")

New test (after the patch):
$(cat "$work/new/build/accept/$m.sh")"
mkdir -p build/repairs
if [ "${DRY_RUN:-}" = 1 ]; then
  echo "claude -p <prompt: build/prompts/repair-review.md + requirement + old and new test> --allowedTools Read --output-format text"
  exit 0
fi
reply="$(printf '%s' "$prompt" | claude -p --allowedTools Read --output-format text)"
verdict="$(printf '%s' "$reply" | tr -d '\r' | awk 'NF { print tolower($1); exit }' | tr -cd 'a-z')"
case "$verdict" in yes|no) ;; *) verdict=no ;; esac
echo "$verdict" > "build/repairs/$m.verdict"
echo "repair-review: $m verdict $verdict"

#!/usr/bin/env bash
# repair_review.sh M PATCH: a separate session judges an acceptance-check repair (runbook section 6,
# A17). It runs in an empty folder (no project settings), with every tool but Read disallowed and a
# budget cap. This script, not that session, writes the verdict into the vault:
#   $VAULT/repairs/<M>.verdict = "yes|no <sha256 of PATCH> <sha256 of the old build/accept/<M>.sh>"
set -euo pipefail
. "$(dirname "$0")/repair_lib.sh"
m="${1:?usage: repair_review.sh M PATCH}"; patch="${2:?usage: repair_review.sh M PATCH}"
[[ "$m" =~ ^M[0-9]+$ ]] || { echo "repair-review: bad milestone $m" >&2; exit 2; }
[ -f "$patch" ] || { echo "repair-review: no patch $patch" >&2; exit 2; }
[ -f "$ACCEPT_DIR/$m.sh" ] || { echo "repair-review: no $ACCEPT_DIR/$m.sh" >&2; exit 2; }
patch_paths_ok "$patch" || { echo "repair-review: refused" >&2; exit 2; }
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
mkdir -p "$work/new/$ACCEPT_DIR" "$work/review"
cp "$ACCEPT_DIR"/*.sh "$work/new/$ACCEPT_DIR/"
cp "$patch" "$work/new/repair.patch"   # a relative path: Git for Windows reads no MSYS paths
(cd "$work/new" && git -c core.autocrlf=false apply -p1 repair.patch && rm repair.patch) \
  || { echo "repair-review: the patch does not apply" >&2; exit 2; }
requirement="$(awk -v m="### $m:" 'index($0, m) == 1 { on = 1; next } on && /^### / { exit } on && /Accept when/ { print }' HANDOFF.md)"
printf '%s\n\nRequirement (HANDOFF.md, %s): %s\n\nOld test (%s/%s.sh):\n%s\n\nNew test (after the patch):\n%s\n' \
  "$(cat build/prompts/repair-review.md)" "$m" "${requirement:-not found}" "$ACCEPT_DIR" "$m" \
  "$(cat "$ACCEPT_DIR/$m.sh")" "$(cat "$work/new/$ACCEPT_DIR/$m.sh")" > "$work/review/prompt.txt"
budget="$(sed -n 's/^BUILD_USD_PER_RUN=//p' build/config.sh 2> /dev/null | tail -n 1 | tr -d '\r')"
cmd=(claude -p --allowedTools Read --disallowedTools "Bash Edit Write NotebookEdit WebFetch WebSearch Task"
     --max-budget-usd "${budget:-1}" --output-format text)
if [ "${DRY_RUN:-}" = 1 ]; then
  echo "cd <empty temp folder> && ${cmd[*]} < <prompt: build/prompts/repair-review.md + requirement + old and new test>"
  exit 0
fi
if [ -n "${REPAIR_REVIEWER:-}" ]; then
  # Test stand-in for the reviewer session, honoured only with a scratch TELLER_VAULT (see repair_lib.sh).
  [ -n "${TELLER_VAULT:-}" ] || { echo "repair-review: REPAIR_REVIEWER needs a scratch TELLER_VAULT" >&2; exit 2; }
  cmd=(bash -c "$REPAIR_REVIEWER")
fi
reply="$(cd "$work/review" && "${cmd[@]}" < prompt.txt)"
verdict="$(printf '%s' "$reply" | tr -d '\r' | awk 'NF { print tolower($1); exit }' | tr -cd 'a-z')"
case "$verdict" in yes|no) ;; *) verdict=no ;; esac
mkdir -p "$VAULT/repairs"
printf '%s %s %s\n' "$verdict" "$(sha_of "$patch")" "$(sha_of "$ACCEPT_DIR/$m.sh")" > "$VAULT/repairs/$m.verdict"
echo "repair-review: $m verdict $verdict"

#!/usr/bin/env bash
# make fix NOTE="what went wrong" (HANDOFF.md "Trying it out"; spec/01-contracts.md section 18):
# start a Claude Code session on a reported problem, then rerun the checks. Decision 202.
#
# The smallest safe version of that:
#   - refuses an empty note, and a working tree with uncommitted changes, so the fix's diff is its own;
#   - works on a new branch fix/<UTC time>, never on the current one; it merges and pushes nothing;
#   - the session is headless and runs in this repo, so CLAUDE.md and .claude/settings.json bind it,
#     with the budget cap from build/config.sh (FIX_BUDGET_USD overrides it);
#   - then runs make check, and make submission-check for the record. The exit code is make check's.
# The note comes in FIX_NOTE (the make target sets it from NOTE) or as the first argument.
# DRY_RUN=1 prints what it would run and starts nothing.
set -euo pipefail
cd "$(dirname "$0")/.."
note="${FIX_NOTE:-${1:-}}"
[ -n "${note//[[:space:]]/}" ] || { echo 'usage: make fix NOTE="what went wrong"' >&2; exit 2; }
cfg() { sed -n "s/^$1=//p" build/config.sh 2> /dev/null | tail -n 1 | tr -d '\r'; }   # read, never run
budget="${FIX_BUDGET_USD:-$(cfg BUILD_USD_PER_RUN)}"
budget="${budget:-5}"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
branch="fix/$stamp"
prompt="$(cat build/prompts/fix.md)
$note"
cmd=(claude -p "$prompt" --permission-mode auto --permission-prompts none
     --max-budget-usd "$budget" --output-format json)

if [ "${DRY_RUN:-}" = 1 ]; then
  echo "fix: would create branch $branch from the current commit"
  echo "fix: would run: claude -p <prompt> --permission-mode auto --permission-prompts none --max-budget-usd $budget --output-format json"
  echo "fix: the prompt:"
  printf '%s\n' "$prompt" | sed 's/^/  | /'
  echo "fix: then: make check; make submission-check"
  exit 0
fi

command -v claude > /dev/null || { echo "fix: the claude CLI isn't on PATH; install Claude Code first" >&2; exit 2; }
[ -z "$(git status --porcelain)" ] || { echo "fix: commit or stash your changes first; the fix gets its own branch" >&2; exit 2; }
base="$(git rev-parse HEAD)"
git switch -q -c "$branch"
mkdir -p build/logs
log="build/logs/fix-$stamp.json"
echo "fix: on branch $branch; starting a Claude Code session (cap \$$budget, log $log)"
if ! "${cmd[@]}" > "$log"; then
  echo "fix: the session failed (see $log)" >&2
fi
rc=0
echo "fix: rerunning the checks"
make check || rc=$?
make submission-check || true
echo "fix: commits on $branch:"
git log --oneline "$base"..HEAD || true
if [ "$rc" -eq 0 ]; then
  echo "fix: make check passes. Review the branch, then merge it yourself: git switch - && git merge $branch"
else
  echo "fix: make check fails on $branch (exit $rc). Nothing was merged; see build/BLOCKED.md and $log"
fi
exit "$rc"

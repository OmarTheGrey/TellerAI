#!/usr/bin/env bash
# make seal DIR=<vault>: audit the blind solver's session, then seal (evals/vault.py; decision 131).
# The solver ran as a separate `claude -p` session in DIR/solve (scripts/heldout.sh, scripts/lib.sh);
# its log there names the session, and Claude Code keeps that session's transcript under
# CLAUDE_PROJECTS (default ~/.claude/projects). The transcripts of every session run in that folder
# are mounted read-only for the audit. Without them the seal refuses. Prints counts only.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
export MSYS_NO_PATHCONV=1
hostpath() { cygpath -m "$1" 2> /dev/null || printf '%s' "$1"; }
dir="${1:?usage: seal.sh <vault>}"
case "$dir" in /*|?:*) ;; *) dir="$PWD/$dir" ;; esac
dir="${dir%/}"
projects="${CLAUDE_PROJECTS:-$HOME/.claude/projects}"
log="$dir/solve/build/logs/case-solver.json"
# Only the sessions the current log names are audited (a log may hold several JSON objects).
sids=""
if [ -f "$log" ]; then
  sids="$(jq -rs '.[] | .session_id // empty' < "$log" 2> /dev/null | tr -d '\r' || true)"
fi
sessions="$PWD/build/logs/no-session"
mkdir -p "$sessions"
ids=()
for sid in $sids; do
  ids+=(--session-id "$sid")
  found="$(find "$projects" -maxdepth 2 -name "$sid.jsonl" 2> /dev/null | head -1)"
  [ -n "$found" ] && sessions="$(cd "$(dirname "$found")" && pwd)"
done
tmp="$(hostpath "${TMPDIR:-/tmp}")"
VAULT_MOUNT="$(hostpath "$dir")" SESSION_MOUNT="$(hostpath "$sessions")" \
  docker compose run --rm -T vault uv run python -m evals.vault seal --vault /vault \
    --sessions /session --solve-host "$(hostpath "$dir/solve")" --home "$(hostpath "$HOME")" \
    --temp "$tmp" --temp /tmp --repo "$(hostpath "$PWD")" "${ids[@]}"

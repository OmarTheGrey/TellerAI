#!/usr/bin/env bash
# make solve-dev: the dev cases' blind solve (WP 2.4; spec/01-contracts.md section 10, "The vault").
# Copies each dev case without its answers, the tool catalogue, the bank policy and its documents to
# a scratch folder outside the repo, starts one separate headless session on SOLVER_MODEL there, then
# copies its solutions back and lets the validator set `verified: true` where they agree (rule 4).
# The session never sees the expected calls, and is not a subagent of the building session.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
export MSYS_NO_PATHCONV=1
cfg() { sed -n "s/^$1=//p" build/config.sh | tail -n 1 | tr -d '\r'; }   # read, never run
SOLVER_MODEL="$(cfg SOLVER_MODEL)"
BUDGET="$(cfg BUILD_USD_PER_RUN)"
[ -n "$SOLVER_MODEL" ] || { echo "solve-dev: SOLVER_MODEL is not set in build/config.sh" >&2; exit 2; }
staging=build/logs/dev-solver-kit
rm -rf "$staging"
docker compose run --rm -T dev uv run python -m evals.vault dev-solver-kit --dir "$staging"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/teller-solve-dev.XXXXXX")"
cp -r "$staging"/. "$scratch"/
rm -rf "$staging"
log="$PWD/build/logs/dev-solver.json"
echo "solve-dev: solving $(ls "$scratch"/cases | wc -l) cases on $SOLVER_MODEL in a separate session"
( cd "$scratch" && claude -p "$(cat dev-solver.md)" \
    --permission-mode auto --permission-prompts none \
    --max-budget-usd "$BUDGET" --model "$SOLVER_MODEL" \
    --output-format json > "$log" ) || { echo "solve-dev: the solver session failed (see $log)" >&2; exit 1; }
[ "$(jq -rs 'last | .is_error' < "$log" | tr -d '\r')" = "false" ] || { echo "solve-dev: the solver session reported an error (see $log)" >&2; exit 1; }
# The session ran with the CLI's permissions, not in a sandbox: audit its tool calls before using
# its solutions. Any path outside the scratch folder (other than temp and Claude's plugins) refuses
# the solve (decision 131).
sid="$(jq -rs 'last | .session_id // empty' < "$log" | tr -d '\r')"
found="$(find "$HOME/.claude/projects" -maxdepth 2 -name "$sid.jsonl" 2> /dev/null | head -1)"
[ -n "$found" ] || { echo "solve-dev: the solver's session transcript wasn't found; not used" >&2; exit 1; }
hostpath() { cygpath -m "$1" 2> /dev/null || printf '%s' "$1"; }
mkdir -p results/solve_dev
VAULT_MOUNT="$(hostpath "$(dirname "$found")")" docker compose run --rm -T vault \
  uv run python -m evals.solver_audit \
  --sessions /vault --session-id "$sid" --solve "$(hostpath "$scratch")" \
  --home "$(hostpath "$HOME")" --repo "$(hostpath "$PWD")" \
  --temp "$(hostpath "${TMPDIR:-/tmp}")" --temp /tmp --out "results/solve_dev/audit-$sid.json" \
  || { echo "solve-dev: the solver named paths outside its scratch folder; not used" >&2; exit 1; }
mkdir -p evals/cases/dev_solutions
n=0
for f in "$scratch"/solutions/*.yaml "$scratch"/solutions/*.yml; do
  [ -f "$f" ] || continue
  cp "$f" "evals/cases/dev_solutions/$(basename "${f%.*}").yaml"; n=$((n+1))
done
echo "solve-dev: $n solutions copied back; scratch folder $scratch"
make validate ARGS=--verify

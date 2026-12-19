#!/usr/bin/env bash
# make submission-check (WP 10.7; spec/03-traceability.md section 7): one line per item of the
# hand-off's submission checklist, each "pass", "fail" or "not done: <honest wording>".
#
# This host part gathers what needs Docker, git or GitHub:
#   - the full-history secret scan (make secrets-history; SUBMIT_SKIP_SECRETS=1 skips it, reported
#     as "not done");
#   - the pr.yml run on HEAD, read with gh (the run make publish waits for);
#   - whether the blocked pull request's link resolves.
# evals/submission.py, in the dev image, reads the rest from the repo and prints the lines.
# Exits non-zero when any item fails; "not done" items don't fail it.
set -uo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
mkdir -p build/logs
head="$(git rev-parse HEAD)"

secrets=skipped
if [ "${SUBMIT_SKIP_SECRETS:-}" != 1 ]; then
  if bash scripts/secrets_scan.sh > build/logs/submission-secrets.log 2>&1; then secrets=pass; else secrets=fail; fi
fi

ci=null
blocked=not\ checked
if command -v gh > /dev/null 2>&1; then
  id="$(gh run list --workflow pr.yml --commit "$head" --limit 1 --json databaseId --jq '.[0].databaseId // empty' 2> /dev/null | tr -d '\r')"
  if [ -n "$id" ]; then
    ci="$(gh run view "$id" --json conclusion,url,jobs \
      --jq '{conclusion, url, jobs: [.jobs[] | {name, conclusion}]}' 2> /dev/null | tr -d '\r')" || ci=null
    [ -n "$ci" ] || ci=null
  fi
  url="$(sed -n 's/.*"url": *"\([^"]*\)".*/\1/p' docs/evidence/blocked-pr.json 2> /dev/null | head -1)"
  if [ -n "$url" ]; then
    if gh pr view "$url" --json url > /dev/null 2>&1; then blocked=resolves; else blocked="does not resolve"; fi
  fi
fi

inputs=build/logs/submission-inputs.json
jq -n --arg head "$head" --arg secrets "$secrets" --arg blocked "$blocked" --argjson ci "$ci" \
  '{head: $head, secrets: $secrets, blocked_pr: $blocked, ci: (if $ci then $ci + {commit: $head} else null end)}' \
  > "$inputs" || { echo "submission-check: jq is needed on the host" >&2; exit 2; }

docker compose run --rm -T dev uv run python -m evals.submission --inputs "$inputs" 2>&1 | grep -v '^ Container '
exit "${PIPESTATUS[0]}"

#!/usr/bin/env bash
# make publish: push main and the tags to the private repo (never a force push), then wait for
# pr.yml on that commit; the submission check reads that run.
set -euo pipefail
commit="$(git rev-parse HEAD)"
if [ "${DRY_RUN:-}" = 1 ]; then
  echo "git push origin main --tags"
  echo "gh run watch <pr.yml run on $commit> --exit-status"
  exit 0
fi
git push origin main --tags
id=""
for _ in $(seq 1 60); do
  id="$(gh run list --workflow pr.yml --commit "$commit" --limit 1 --json databaseId --jq '.[0].databaseId' 2> /dev/null | tr -d '\r')"
  [ -n "$id" ] && break; sleep 10
done
[ -n "$id" ] || { echo "publish: no pr.yml run appeared for $commit" >&2; exit 1; }
gh run watch "$id" --exit-status

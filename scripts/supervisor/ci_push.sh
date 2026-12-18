#!/usr/bin/env bash
# make ci-push: push this commit to a new branch build/ci-<milestone>-<short commit> (never a
# force push), wait for pr.yml, and save docs/evidence/ci/<milestone>.json.
set -euo pipefail
m="${M:-$(bash scripts/milestone.sh next)}"
commit="$(git rev-parse HEAD)"; short="$(git rev-parse --short HEAD)"
branch="build/ci-$m-$short"
if [ "${DRY_RUN:-}" = 1 ]; then
  echo "git push origin HEAD:refs/heads/$branch"
  echo "gh run watch <pr.yml run on $branch> --exit-status"
  echo "write docs/evidence/ci/$m.json"
  exit 0
fi
git push origin "HEAD:refs/heads/$branch"
id=""
for _ in $(seq 1 60); do
  id="$(gh run list --workflow pr.yml --branch "$branch" --limit 1 --json databaseId --jq '.[0].databaseId' 2> /dev/null | tr -d '\r')"
  [ -n "$id" ] && break; sleep 10
done
[ -n "$id" ] || { echo "ci-push: no pr.yml run appeared for $branch" >&2; exit 1; }
gh run watch "$id" --exit-status > /dev/null || true
mkdir -p docs/evidence/ci
tmp="$(mktemp "docs/evidence/ci/.$m.XXXXXX.tmp")"
trap 'rm -f "$tmp"' EXIT
gh run view "$id" --json conclusion,url,jobs \
  | jq --arg c "$commit" '{commit: $c, run_url: .url, conclusion: .conclusion, jobs: ([.jobs[] | {(.name): .conclusion}] | add)}' \
  | tr -d '\r' > "$tmp"
jq -e '.conclusion and .run_url' < "$tmp" > /dev/null || { echo "ci-push: could not read the run; evidence unchanged" >&2; exit 1; }
mv -f "$tmp" "docs/evidence/ci/$m.json"
echo "ci-push: $(jq -r .conclusion < "docs/evidence/ci/$m.json" | tr -d '\r') -> docs/evidence/ci/$m.json"

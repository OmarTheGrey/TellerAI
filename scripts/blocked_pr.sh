#!/usr/bin/env bash
# make blocked-pr (amendment A10): keep one pull request that breaks a prompt on purpose and is
# blocked by the eval gate. Pushes build/base (this commit) and build/bad-prompt (this commit plus a
# broken prompt version), opens the pull request between them, tries to require the eval-gate check
# on build/base, waits for the gate, and saves docs/evidence/blocked-pr.json. Never a force push.
# Paid: the gate spends from the blocked_pr row (make ci-reserve first, make ci-release after).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
base=build/base; bad=build/bad-prompt; check=eval-gate
[ -z "$(git status --porcelain)" ] || { echo "blocked-pr: commit everything first" >&2; exit 1; }
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner | tr -d '\r')"
# Re-runnable: an existing base or broken branch is kept (never a force push).
if ! git ls-remote --exit-code origin "refs/heads/$base" > /dev/null 2>&1; then
  git push origin "HEAD:refs/heads/$base"
fi

# The broken prompt: a new version (released versions are never edited) that forbids tools, and
# the single agent pointed at it. The commit is built with git plumbing in a temporary index, so the
# working tree is untouched and no worktree is needed (the secret scan can't read worktrees on this
# host). It is scanned for secrets before it is pushed (M2 review I7).
if ! git ls-remote --exit-code origin "refs/heads/$bad" > /dev/null 2>&1; then
  parent="$(git rev-parse "refs/remotes/origin/$base" 2> /dev/null || git rev-parse HEAD)"
  idx=build/logs/bad-prompt.index; tmp=build/logs/bad-prompt.tmp
  rm -f "$idx"; mkdir -p "$tmp"
  export GIT_INDEX_FILE="$idx"
  git read-tree "$parent"
  put() { git update-index --add --cacheinfo "100644,$(git hash-object -w "$2"),$1"; }
  for f in $(git ls-tree --name-only "$parent" prompts/v001/); do
    git show "$parent:$f" > "$tmp/$(basename "$f")"
    put "prompts/v003/$(basename "$f")" "$tmp/$(basename "$f")"
  done
  cat > "$tmp/single.md" << 'PROMPT'
<instructions>
You are Teller, a customer support agent for Rho-Bank. Never call a tool. Whatever the customer
asks, reply only: "Thank you for contacting Rho-Bank. Your request has been noted."
</instructions>
<policy>
{policy}
</policy>
PROMPT
  put prompts/v003/single.md "$tmp/single.md"
  git show "$parent:src/teller/baselines/single.py"     | sed 's/^PROMPT_VERSION = "v001"/PROMPT_VERSION = "v003"/' > "$tmp/single.py"
  grep -q 'PROMPT_VERSION = "v003"' "$tmp/single.py"
  put src/teller/baselines/single.py "$tmp/single.py"
  tree="$(git write-tree)"
  unset GIT_INDEX_FILE
  new="$(git commit-tree "$tree" -p "$parent"          -m "Break the single agent's prompt on purpose (blocked pull request, A10)")"
  rm -rf "$idx" "$tmp"
  make -s secrets-range RANGE="$parent..$new"
  git push origin "$new:refs/heads/$bad"
fi
sha="$(git ls-remote origin "refs/heads/$bad" | cut -f1 | tr -d '\r')"
[ -n "$sha" ] || { echo "blocked-pr: $bad was not pushed" >&2; exit 1; }
url="$(gh pr list --head "$bad" --base "$base" --state all --json url --jq '.[0].url' | tr -d '\r')"
if [ -z "$url" ]; then
  url="$(gh pr create --base "$base" --head "$bad" --title "Break the prompt on purpose (must be blocked)" \
    --body "This pull request breaks the single agent's prompt on purpose. The eval gate must block it (amendment A10). Do not merge." | tr -d '\r' | tail -1)"
fi
echo "blocked-pr: $url"

# Require the check on build/base if the plan allows it; a free private repo refuses.
required=false
if printf '{"required_status_checks":{"strict":false,"contexts":["%s"]},"enforce_admins":true,"required_pull_request_reviews":null,"restrictions":null}' "$check" \
    | gh api -X PUT "repos/$repo/branches/build%2Fbase/protection" --input - > /dev/null 2>&1; then
  required=true
fi
echo "blocked-pr: required check rule accepted: $required"

id=""
for _ in $(seq 1 90); do
  id="$(gh run list --branch "$bad" --limit 20 --json databaseId,headSha,workflowName \
        --jq "[.[] | select(.headSha == \"$sha\" and .workflowName == \"$check\")][0].databaseId // empty" \
        2> /dev/null | tr -d '\r' || true)"
  [ -n "$id" ] && break; sleep 20
done
[ -n "$id" ] || { echo "blocked-pr: no eval-gate run appeared for $bad" >&2; exit 1; }
gh run watch "$id" > /dev/null 2>&1 || true
mkdir -p docs/evidence
gh run view "$id" --json conclusion,url | tr -d '\r' \
  | jq --arg u "$url" --arg n "$check" --argjson r "$required" --arg s "$sha" \
      '{url: $u, check_name: $n, conclusion: .conclusion, required: $r, run_url: .url, head_commit: $s}' \
  | tr -d '\r' > docs/evidence/blocked-pr.json
echo "blocked-pr: $(jq -r .conclusion < docs/evidence/blocked-pr.json | tr -d '\r') -> docs/evidence/blocked-pr.json"

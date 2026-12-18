#!/usr/bin/env bash
# Supervisor targets in a scratch copy: names never values, .env parsing, allow-rule refusals,
# agent-guard and ci-secrets (the repair procedure is tests/compose/repair.sh). Uses fake values only; never the real .env.
set -euo pipefail
root="$(pwd)"
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
bash scripts/clean_copy.sh "$d"; cd "$d"
fail() { echo "FAIL: $*"; exit 1; }

printf 'OPENROUTER_API_KEY = "sk-or-test-NOTREAL"\r\nTELLER_BUDGET_USD=50\r\n' > .env
out="$(make -s ready)"
if grep -q 'NOTREAL' <<< "$out"; then fail "make ready printed key material"; fi
grep -q 'OPENROUTER_API_KEY' <<< "$out"                                # quotes, spaces, CRLF; names only
out="$(make -s env-check || true)"
if grep -q 'NOTREAL' <<< "$out"; then fail "make env-check printed key material"; fi
printf 'TELLER_BUDGET_USD=\n' > .env
printf 'OPENROUTER_API_KEY=sk-or-test-NOTREAL\n' > .env
if make -s ready > /dev/null; then fail "make ready passed with a key and no ceiling"; fi
printf 'OPENROUTER_API_KEY=sk-or-test-NOTREAL\nTELLER_BUDGET_USD=lots\n' > .env
if make -s ready > /dev/null; then fail "make ready passed with a non-numeric ceiling"; fi
printf 'ANTHROPIC_API_KEY=sk-test-NOTREAL\nTELLER_BUDGET_USD=50\n' > .env
out="$(make -s ready)"                                                # any provider key passes (plan, M0.sh)
grep -q 'warning: OPENROUTER_API_KEY' <<< "$out"                      # but models-pick needs OpenRouter's
for bad in 'export TELLER_MODEL_JUDGE=other' ' TELLER_MODEL_STRONG=other' 'TELLER_MODEL_STRONG = other' 'TELLER_BUDGET_USD=1000'; do
  printf 'OPENROUTER_API_KEY=sk-or-test-NOTREAL\nTELLER_BUDGET_USD=50\nTELLER_MODEL_STRONG=a\n%s\n' "$bad" > .env
  if make -s ready > /dev/null; then fail "make ready passed with: $bad"; fi
  if make -s env-check > /dev/null; then fail "make env-check passed with: $bad"; fi
done
printf 'export TELLER_MODEL_CHEAP="old"\r\nOPENROUTER_API_KEY = "sk-or-test-NOTREAL" # key\r\nTELLER_MODEL_CHEAP=dup\r\n' > .env
bash scripts/supervisor/env_set.sh TELLER_MODEL_CHEAP 'a\nb'          # CRLF, quotes, export; a backslash
[ "$(grep -c 'TELLER_MODEL_CHEAP' .env)" = 1 ]
grep -qxF 'TELLER_MODEL_CHEAP=a\nb' .env
grep -qxF 'OPENROUTER_API_KEY = "sk-or-test-NOTREAL" # key' .env      # other lines untouched
if ls -a | grep -q '^\.env\..*tmp'; then fail "env_set.sh left a temp file"; fi
if make -s ready > /dev/null; then fail "make ready passed with no key and no ceiling"; fi

bash scripts/supervisor/env_set.sh TELLER_MODEL_STRONG some-id; grep -qx 'TELLER_MODEL_STRONG=some-id' .env
bash scripts/supervisor/env_set.sh TELLER_MODEL_STRONG other-id; [ "$(grep -c '^TELLER_MODEL_STRONG=' .env)" = 1 ]
grep -qx 'TELLER_MODEL_STRONG=other-id' .env
[ -z "$(bash scripts/supervisor/env_set.sh TELLER_X y)" ]                # prints nothing

make -s allow-rule RULE='Bash(gh run watch *)' > /dev/null
jq -e '.permissions.allow | index("Bash(gh run watch *)")' < .claude/settings.json > /dev/null
make -s allow-rule RULE='Bash(gh run watch *)' > /dev/null
[ "$(jq '[.permissions.allow[] | select(. == "Bash(gh run watch *)")] | length' < .claude/settings.json | tr -d '\r')" = 1 ]
grep -q 'gh run watch' build/SUPERVISOR_LOG.md
before="$(sha256sum < .claude/settings.json)"
for bad in 'Bash(*)' 'Read(*)' 'Read(./.env)' 'Edit(./build/accept/**)' 'Read(~/.teller/**)' 'Edit(./evals/splits/**)' \
           'Bash(cat *)' 'Bash(cp *)' 'Bash(python *)' 'Bash(python3 -c *)' 'Bash(sh -c *)' 'Bash(bash -c *)' \
           'Bash(node *)' 'Bash(sed *)' 'Bash(tee *)' 'Bash(dd *)' 'Bash(mv *)' 'Bash(docker run *)' \
           'Bash(docker exec *)' 'Bash(/usr/bin/cat *)' 'Bash(git show *:./.ENV)' 'Read(./.ENV)' \
           'Read(//**)' 'Bash(*.*)' 'Edit(**/accept.sh)' 'Bash(c?t *)'; do
  if make -s allow-rule RULE="$bad" 2> /dev/null; then fail "allow-rule accepted $bad"; fi
done
[ "$before" = "$(sha256sum < .claude/settings.json)" ]

git init -q; git add -A; git -c user.name=t -c user.email=t@example.invalid commit -qm base --no-verify
mkdir -p results/personas; echo ok > results/personas/a.json
make -s agent-guard DIR=results/personas > /dev/null                      # changes inside DIR pass
echo stray > outside.txt
if make -s agent-guard DIR=results/personas > /dev/null; then fail "agent-guard missed a stray file"; fi
rm outside.txt

printf 'OPENROUTER_API_KEY="sk-or-test-NOTREAL"\nTELLER_BUDGET_USD=50\n' > .env
out="$(DRY_RUN=1 make -s ci-secrets)"
grep -q 'gh secret set OPENROUTER_API_KEY' <<< "$out"
if grep -q 'NOTREAL' <<< "$out"; then fail "ci-secrets printed key material"; fi
DRY_RUN=1 M=M0 make -s ci-push | grep -q 'git push origin HEAD:refs/heads/build/ci-'
DRY_RUN=1 make -s publish | grep -q 'git push origin main'
mkdir -p results/budget
printf '%s\n' '{"event": "reserve", "row": "blocked_pr", "usd": 10.0}' '{"event": "record", "row": "blocked_pr", "usd": 3.0}' > results/budget/ledger.jsonl
DRY_RUN=1 make -s ci-secrets | grep -q 'TELLER_CI_BUDGET_USD=7.00'    # outstanding: reserved minus spent
echo '{"event": "release", "row": "blocked_pr", "usd": 0.0}' >> results/budget/ledger.jsonl
DRY_RUN=1 make -s ci-secrets | grep -q 'TELLER_CI_BUDGET_USD=0.00'    # nothing left after a release
rm -rf results/budget

# ci-push never leaves an empty or half-written evidence file (fake gh; a scratch bare origin).
origin="$(mktemp -d)"; git init -q --bare "$origin"; git remote add origin "$origin"
fakebin="$(mktemp -d)"
printf '%s\n' '#!/usr/bin/env bash' 'case "$1 $2" in' '  "run list") echo 42 ;;' '  "run watch") exit 0 ;;' \
  '  "run view") echo "not json"; exit 1 ;;' 'esac' > "$fakebin/gh"
chmod +x "$fakebin/gh"
mkdir -p docs/evidence/ci; echo '{"old": true}' > docs/evidence/ci/M0.json
if PATH="$fakebin:$PATH" M=M0 make -s ci-push > /dev/null 2>&1; then fail "ci-push passed with a broken run view"; fi
[ "$(cat docs/evidence/ci/M0.json)" = '{"old": true}' ]
rm -rf "$origin" "$fakebin" docs/evidence
cd "$root"
echo "ok: supervisor targets"

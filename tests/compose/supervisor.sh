#!/usr/bin/env bash
# Supervisor targets in a scratch copy: names never values, .env parsing, allow-rule refusals,
# the repair procedure, agent-guard and ci-secrets. Uses fake values only; never the real .env.
set -euo pipefail
root="$(pwd)"
d="$(mktemp -d)"; vault="$(mktemp -d)"
trap 'rm -rf "$d" "$vault"' EXIT
bash scripts/clean_copy.sh "$d"; cd "$d"
export VAULT="$vault"
fail() { echo "FAIL: $*"; exit 1; }

printf 'OPENROUTER_API_KEY = "sk-or-test-NOTREAL"\r\nTELLER_BUDGET_USD=50\r\n' > .env
out="$(make -s ready)"
if grep -q 'NOTREAL' <<< "$out"; then fail "make ready printed key material"; fi
grep -q 'OPENROUTER_API_KEY' <<< "$out"                                # quotes, spaces, CRLF; names only
out="$(make -s env-check || true)"
if grep -q 'NOTREAL' <<< "$out"; then fail "make env-check printed key material"; fi
printf 'TELLER_BUDGET_USD=\n' > .env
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
for bad in 'Bash(*)' 'Read(*)' 'Read(./.env)' 'Edit(./build/accept/**)' 'Read(~/.teller/**)' 'Edit(./evals/splits/**)'; do
  if make -s allow-rule RULE="$bad" 2> /dev/null; then fail "allow-rule accepted $bad"; fi
done
[ "$before" = "$(sha256sum < .claude/settings.json)" ]

printf '%s\n' '--- a/build/accept/M0.sh' '+++ b/build/accept/M0.sh' '@@ -1,2 +1,3 @@' \
  ' #!/usr/bin/env bash' '+# repaired in a scratch copy by tests/compose/supervisor.sh' ' # M0 Foundation.' > p.diff
DRY_RUN=1 make -s repair-review M=M0 PATCH=p.diff | grep -q "claude -p"
if make -s repair-accept M=M0 PATCH=p.diff 2> /dev/null; then fail "repair-accept ran with no decision record and no verdict"; fi
mkdir -p docs/decisions build/repairs; echo x > docs/decisions/150-accept-M0.md; echo no > build/repairs/M0.verdict
if make -s repair-accept M=M0 PATCH=p.diff 2> /dev/null; then fail "repair-accept ran on a no verdict"; fi
echo yes > build/repairs/M0.verdict; make -s repair-accept M=M0 PATCH=p.diff > /dev/null   # applies, re-locks, logs
grep -q 'repaired in a scratch copy' build/accept/M0.sh
[ "$(tr -cd '\r' < build/accept/M0.sh | wc -c)" = 0 ]                # the repair keeps LF endings
sha256sum --quiet -c "$VAULT/accept.sha256"; grep -q M0 build/repairs/LOG.md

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
cd "$root"
echo "ok: supervisor targets"

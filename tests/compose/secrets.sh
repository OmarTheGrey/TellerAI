#!/usr/bin/env bash
# A secret made now is caught when staged, by the commit hook, and once committed by the history
# scan (the CI step), under the teller-canary rule; a clean history passes.
set -euo pipefail
d=$(mktemp -d); chmod 755 "$d"  # mktemp makes it 0700; the worker (uid 10002) mounts it whole
bash scripts/clean_copy.sh "$d"; cd "$d"
trap 'cd /; rm -rf "$d"' EXIT
git init -q; git add -A
git -c user.name=t -c user.email=t@example.invalid commit -qm base --no-verify
make -s secrets-staged                                                # clean tree passes
canary="TELLER_CANARY_$(head -c 400 /dev/urandom | LC_ALL=C tr -dc 'A-Z0-9' | head -c 32)"   # made now; committed only here
echo "token = \"$canary\"" > leak.txt; git add leak.txt
if make -s secrets-staged > /dev/null 2>&1; then echo "FAIL: staged secret not caught"; exit 1; fi
bash scripts/install_hooks.sh > /dev/null
if git -c user.name=t -c user.email=t@example.invalid commit -qm leak > /dev/null 2>&1; then
  echo "FAIL: the commit hook let a secret through"; exit 1
fi
git -c user.name=t -c user.email=t@example.invalid commit -qm leak --no-verify    # past the hook
# One scan answers both: it must fail, and its report must name the rule without the secret.
if report="$(make -s secrets-history GITLEAKS_ARGS='--report-format json --report-path -' 2> /dev/null)"; then
  echo "FAIL: history scan missed a committed secret"; exit 1
fi
grep -q '"RuleID": "teller-canary"' <<< "$report"                     # and the custom config is loaded
if grep -qF "$canary" <<< "$report"; then echo "FAIL: the report printed the secret"; exit 1; fi
git reset -q --hard HEAD~1
make -s secrets-history > /dev/null 2>&1                            # history is clean again
echo "ok: planted secret caught"

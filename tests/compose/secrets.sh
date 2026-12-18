#!/usr/bin/env bash
# A secret made now is caught when staged, by the commit hook, and the clean history passes.
set -euo pipefail
d=$(mktemp -d); bash scripts/clean_copy.sh "$d"; cd "$d"
trap 'cd /; rm -rf "$d"' EXIT
git init -q; git add -A
git -c user.name=t -c user.email=t@example.invalid commit -qm base --no-verify
make -s secrets-staged                                                # clean tree passes
canary="TELLER_CANARY_$(head -c 400 /dev/urandom | LC_ALL=C tr -dc 'A-Z0-9' | head -c 32)"   # made now, never committed
echo "token = \"$canary\"" > leak.txt; git add leak.txt
if make -s secrets-staged > /dev/null 2>&1; then echo "FAIL: staged secret not caught"; exit 1; fi
bash scripts/install_hooks.sh > /dev/null
if git -c user.name=t -c user.email=t@example.invalid commit -qm leak > /dev/null 2>&1; then
  echo "FAIL: the commit hook let a secret through"; exit 1
fi
git reset -q leak.txt; rm leak.txt
make -s secrets-history                                               # history is clean
echo "ok: planted secret caught"

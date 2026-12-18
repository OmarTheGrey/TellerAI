#!/usr/bin/env bash
# build/scripts_test.sh: tests scripts/lib.sh, accept.sh, heldout.sh and milestone.sh in a scratch
# git repo with a scratch vault. Never touches this repo's tags or ~/.teller.
set -euo pipefail
src="$(git rev-parse --show-toplevel)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
repo="$tmp/repo"; export TELLER_VAULT="$tmp/vault"
pass=0
ok()   { pass=$((pass + 1)); echo "  ok: $1"; }
fail() { echo "FAIL: $1" >&2; exit 1; }
refused() { if "$@" > "$tmp/out" 2>&1; then fail "expected refusal: $*"; fi; }   # the command must exit non-zero

mkdir -p "$repo/scripts" "$repo/build"
cp "$src"/scripts/{lib,accept,heldout,milestone}.sh "$repo/scripts/"
cp "$src/build/config.sh" "$repo/build/"
cd "$repo"
git init -q; git config user.email test@example.invalid; git config user.name test; git config core.autocrlf false
printf 'accept:\n\tbash build/accept/$(M).sh\n' > Makefile
git add -A; git commit -q -m init

[ "$(bash scripts/milestone.sh next)" = M0 ] || fail "next in an empty repo"; ok "next prints M0 in an empty repo"

mkdir -p build/accept-draft
for n in 0 1 2 3 4 5 6 8 9 10; do printf '#!/usr/bin/env bash\nexit 0\n' > "build/accept-draft/M$n.sh"; done
refused bash scripts/accept.sh lock
[ -d build/accept-draft ] && [ ! -e build/accept ] && [ ! -e "$TELLER_VAULT/accept.sha256" ] || fail "partial lock moved files"
ok "lock refused with M7.sh missing; nothing moved"

printf '#!/usr/bin/env bash\nexit 0\n' > build/accept-draft/M7.sh
printf '#!/usr/bin/env bash\ntest -f build/pass-M3\n' > build/accept-draft/M3.sh   # a check the code can fail
bash scripts/accept.sh lock > /dev/null
[ -f build/accept/M7.sh ] && [ ! -e build/accept-draft ] && [ -s "$TELLER_VAULT/accept.sha256" ] || fail "lock"
ok "lock with eleven drafts moves them and writes the checksums"

mkdir -p build/accept-draft; cp build/accept/M0.sh build/accept-draft/
refused bash scripts/accept.sh lock; rm -rf build/accept-draft
ok "second lock refused"

bash scripts/accept.sh check M0 > /dev/null || fail "check M0"; ok "check M0 passes"

cp build/accept/M0.sh "$tmp/M0.bak"; printf '#\n' >> build/accept/M0.sh
refused bash scripts/accept.sh check M0; cp "$tmp/M0.bak" build/accept/M0.sh
ok "check fails after one byte of M0.sh changes"

printf '#!/usr/bin/env bash\nexit 0\n' > build/accept/extra.sh
refused bash scripts/accept.sh check M0; rm build/accept/extra.sh
ok "check fails when a file is added to build/accept"

printf '#!/usr/bin/env bash\nexit 1\n' > "$tmp/fail.sh"
git add -A; git commit -q -m "locked checks"

refused bash scripts/milestone.sh close M0
tagged() { git rev-parse -q --verify "refs/tags/$1" > /dev/null; }
tagged M0 && fail "tag M0 without a review"
ok "close M0 refused without build/reviews/M0.md; no tag"

mkdir -p build/reviews; echo "No findings." > build/reviews/M1.md
refused bash scripts/milestone.sh close M1
tagged M1 && fail "tag M1 while M0 open"
ok "close M1 refused while M0 is open"

echo "No findings." > build/reviews/M0.md
bash scripts/milestone.sh close M0 > /dev/null || fail "close M0"
tagged M0 || fail "no tag M0"
[ "$(bash scripts/milestone.sh next)" = M1 ] || fail "next after M0"
[ -z "$(git status --porcelain)" ] || fail "tree dirty after close"
ok "close M0 with a review commits, tags, and next prints M1"

bash scripts/milestone.sh close M1 > /dev/null || fail "close M1"
echo "No findings." > build/reviews/M2.md
refused bash scripts/milestone.sh close M2
tagged M2 && fail "tag M2 without a sealed held-out set"
ok "close M2 refused with no heldout.sha256 in the vault"

cp build/accept/M2.sh "$tmp/M2.bak"
touch "$TELLER_VAULT/heldout.sha256"
sed -i 's/exit 0/exit 1/' build/accept/M2.sh
refused bash scripts/milestone.sh close M2
tagged M2 && fail "tag M2 with a failing (and changed) check"
cp "$tmp/M2.bak" build/accept/M2.sh
ok "close M2 refused when its check was changed"
bash scripts/milestone.sh close M2 > /dev/null || fail "close M2 once sealed"

echo "No findings." > build/reviews/M3.md
refused bash scripts/milestone.sh close M3
tagged M3 && fail "tag M3 with failing acceptance"
ok "close M3 refused when acceptance fails; no tag"
touch build/pass-M3
bash scripts/milestone.sh close M3 > /dev/null || fail "close M3 once passing"
tagged M3 || fail "no tag M3"
ok "close M3 tags once acceptance passes"

refused bash scripts/heldout.sh final
tagged frozen && fail "frozen tagged before M9"
ok "heldout.sh final refused before tag M9; no frozen tag"

refused bash scripts/heldout.sh bogus
ok "unknown subcommands refused"

echo "scripts_test: $pass passed"

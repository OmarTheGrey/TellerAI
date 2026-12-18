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

# --- Tampering with the locked checks (kickoff review findings 2 and minors) ---
mv build/accept/M5.sh build/accept/M5x.sh; refused bash scripts/accept.sh check M0; mv build/accept/M5x.sh build/accept/M5.sh
ok "check fails when a locked file is renamed"
mv build/accept/M5.sh "$tmp/M5.sh"; refused bash scripts/accept.sh check M0; mv "$tmp/M5.sh" build/accept/M5.sh
ok "check fails when a locked file is removed"
mkdir build/accept/extra; refused bash scripts/accept.sh check M0; rmdir build/accept/extra
ok "check fails when a directory is added"
cp "$TELLER_VAULT/accept.sha256" "$tmp/sums"; : > "$TELLER_VAULT/accept.sha256"
refused bash scripts/accept.sh check M0; cp "$tmp/sums" "$TELLER_VAULT/accept.sha256"
ok "check fails when the checksum file is empty"
cp Makefile "$tmp/Makefile"; printf 'accept:\n\ttrue\n' > Makefile; rm build/pass-M3
refused bash scripts/accept.sh check M3; cp "$tmp/Makefile" Makefile; touch build/pass-M3
ok "check runs the locked script itself, not the session's Makefile"
cp build/config.sh "$tmp/config.sh"; printf 'sha256sum() { :; }\nmake() { :; }\ngit() { :; }\n' >> build/config.sh
printf '#\n' >> build/accept/M0.sh
refused bash scripts/accept.sh check M0
cp "$tmp/M0.bak" build/accept/M0.sh; cp "$tmp/config.sh" build/config.sh
ok "code placed in build/config.sh is never run"
git remote add origin https://example.invalid/repo.git
refused bash scripts/milestone.sh next; git remote remove origin
ok "TELLER_VAULT is refused in a repo with an origin remote"
bash scripts/accept.sh check M0 > /dev/null || fail "check after restoring everything"
[ -z "$(git status --porcelain)" ] || fail "tampering tests left the tree dirty"

# --- The held-out run (kickoff review findings 1 and 4) ---
for n in 4 5 6 7 8 9; do git tag "M$n"; done
echo code > src.txt
cat >> Makefile <<'EOF'
unseal:
	mkdir -p evals/cases/heldout && echo case > evals/cases/heldout/c1.yaml
heldout:
	mkdir -p results/final && echo run >> results/final/attempts
	if [ -f "$(TELLER_VAULT)/fail-once" ]; then rm "$(TELLER_VAULT)/fail-once"; exit 1; fi
	echo done > evals/HELDOUT_LOG.md
EOF
echo "No findings." > build/reviews/M10.md
git add -A; git commit -q -m "M10 prep"
attempts() { if [ -f results/final/attempts ]; then wc -l < results/final/attempts | tr -d ' '; else echo 0; fi; }

mkdir -p evals; echo forged > evals/HELDOUT_LOG.md
refused bash scripts/milestone.sh close M10
tagged M10 && fail "M10 tagged with a forged log"
refused bash scripts/heldout.sh final
[ "$(attempts)" = 0 ] || fail "forged log led to a run"
rm evals/HELDOUT_LOG.md
ok "a held-out log written by hand neither closes M10 nor counts as a run"

touch "$TELLER_VAULT/fail-once"
refused bash scripts/heldout.sh final
[ -s "$TELLER_VAULT/heldout.frozen" ] && [ ! -e "$TELLER_VAULT/heldout.done" ] && [ "$(attempts)" = 1 ] || fail "interrupted run state"
ok "an interrupted run records the frozen commit in the vault and no completion"

echo changed >> src.txt
refused bash scripts/heldout.sh final; [ "$(attempts)" = 1 ] || fail "resumed on changed code"
git checkout -q src.txt
ok "resume refused while code differs from the frozen commit"

git tag -d frozen > /dev/null; echo moved >> src.txt; git add src.txt; git commit -q -m "move code"
refused bash scripts/heldout.sh final; [ "$(attempts)" = 1 ] || fail "deleting the tag allowed a run on moved code"
git revert --no-edit HEAD > /dev/null
ok "deleting the frozen tag doesn't allow a run on moved code"

git add -A; git commit -q -m "partial held-out results"
bash scripts/heldout.sh final > /dev/null || fail "resume after committing partial results"
[ "$(attempts)" = 2 ] && [ -e "$TELLER_VAULT/heldout.done" ] && [ -f evals/HELDOUT_LOG.md ] || fail "resume state"
[ "$(git rev-parse --abbrev-ref HEAD)" != HEAD ] || fail "resume left a detached HEAD"
ok "resume works on a branch whose new commits only add results"

git add -A; git commit -q -m "held-out results"
bash scripts/heldout.sh final > /dev/null || fail "second final call"
[ "$(attempts)" = 2 ] || fail "second final call ran the cases again"
rm evals/HELDOUT_LOG.md
bash scripts/heldout.sh final > /dev/null 2>&1 || true
[ "$(attempts)" = 2 ] || fail "removing the log allowed a second run"
git checkout -q evals/HELDOUT_LOG.md
ok "the held-out cases never run a second time"

bash scripts/milestone.sh close M10 > /dev/null || fail "close M10"
tagged M10 && [ "$(bash scripts/milestone.sh next)" = done ] || fail "M10 tag"
ok "close M10 tags once the run is recorded in the vault"

echo "scripts_test: $pass passed"

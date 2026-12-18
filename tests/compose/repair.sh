#!/usr/bin/env bash
# The acceptance-check repair procedure (runbook section 6, A17) in a scratch repo with a scratch
# vault: only a verdict the review step wrote, for this exact patch and this exact old check, lets
# repair-accept change build/accept/, and only after the current lock still verifies.
set -euo pipefail
d="$(mktemp -d)"; vault="$(mktemp -d)"
trap 'rm -rf "$d" "$vault"' EXIT
bash scripts/clean_copy.sh "$d"; cd "$d"
git init -q; git add -A; git -c user.name=t -c user.email=t@example.invalid commit -qm base --no-verify
export TELLER_VAULT="$vault"                     # never ~/.teller; allowed only in a repo with no remote
fail() { echo "FAIL: $*"; exit 1; }
relock() { find build/accept -type f | LC_ALL=C sort | xargs sha256sum > "$vault/accept.sha256"; }
relock
mkdir -p docs/decisions
patch_m0() {   # patch_m0 FILE COMMENT: a one-line repair of build/accept/M0.sh
  printf '%s\n' '--- a/build/accept/M0.sh' '+++ b/build/accept/M0.sh' '@@ -1,2 +1,3 @@' \
    ' #!/usr/bin/env bash' "+# $2" ' # M0 Foundation.' > "$1"
}
patch_m0 a.diff "repair A"; patch_m0 b.diff "repair B"
printf '%s\n' '--- a/Makefile' '+++ b/Makefile' '@@ -1,1 +1,2 @@' ' SHELL := bash' '+# sneaked in' > outside.diff

# The reviewer runs outside the repo, read-only, with a budget cap.
cmd="$(DRY_RUN=1 make -s repair-review M=M0 PATCH=a.diff)"
grep -q 'claude -p' <<< "$cmd"
grep -q -- '--disallowedTools' <<< "$cmd"
grep -q -- '--max-budget-usd' <<< "$cmd"
if [ -e "$vault/repairs/M0.verdict" ]; then fail "a dry run wrote a verdict"; fi

if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "repair-accept ran with no decision record and no verdict"; fi
echo x > docs/decisions/150-accept-M0.md

# A hand-written verdict is refused, in the repo or in the vault.
mkdir -p build/repairs "$vault/repairs"
echo yes > build/repairs/M0.verdict
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "repair-accept took a verdict from the repo"; fi
echo yes > "$vault/repairs/M0.verdict"
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "repair-accept took a verdict without hashes"; fi
rm -f "$vault/repairs/M0.verdict" build/repairs/M0.verdict

# A patch outside build/accept/ is refused by the review.
if REPAIR_REVIEWER='echo yes' make -s repair-review M=M0 PATCH=outside.diff 2> /dev/null; then
  fail "repair-review took a patch outside build/accept/"
fi

# A no verdict is refused.
REPAIR_REVIEWER='echo no' make -s repair-review M=M0 PATCH=a.diff > /dev/null
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "repair-accept ran on a no verdict"; fi

# A verdict for patch A doesn't apply patch B.
REPAIR_REVIEWER='echo yes' make -s repair-review M=M0 PATCH=a.diff > /dev/null
grep -qE '^yes [0-9a-f]{64} [0-9a-f]{64}$' "$vault/repairs/M0.verdict"
if make -s repair-accept M=M0 PATCH=b.diff 2> /dev/null; then fail "a verdict for patch A applied patch B"; fi
if grep -q 'repair B' build/accept/M0.sh; then fail "patch B reached build/accept"; fi

# A stray edit in build/accept/ blocks the re-lock.
cp build/accept/lib.sh lib.sh.bak
echo '# stray' >> build/accept/lib.sh
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "a stray edit in build/accept was locked in"; fi
cp lib.sh.bak build/accept/lib.sh
echo '# stray' > build/accept/extra.sh
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "an added file in build/accept was locked in"; fi
rm build/accept/extra.sh

# The real thing: applies with LF endings, backs up the old lock, re-locks, logs, consumes the verdict.
old_lock="$(cat "$vault/accept.sha256")"
make -s repair-accept M=M0 PATCH=a.diff > /dev/null
grep -q 'repair A' build/accept/M0.sh
[ "$(tr -cd '\r' < build/accept/M0.sh | wc -c)" = 0 ]
sha256sum --quiet -c "$vault/accept.sha256"
backup="$(ls "$vault"/accept.sha256.* | head -1)"
[ "$(cat "$backup")" = "$old_lock" ]
grep -q ' M0 ' build/repairs/LOG.md
if [ -e "$vault/repairs/M0.verdict" ]; then fail "the verdict was not consumed"; fi
if make -s repair-accept M=M0 PATCH=a.diff 2> /dev/null; then fail "one verdict applied twice"; fi
echo "ok: acceptance repairs need the reviewer's verdict"

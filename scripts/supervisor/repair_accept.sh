#!/usr/bin/env bash
# repair_accept.sh M PATCH: apply an acceptance-check repair, re-lock the checksums, log it.
# Refuses unless docs/decisions/1NN-accept-<M>.md exists, the vault holds a yes verdict from
# repair_review.sh for this exact patch and this exact old check, the current lock still verifies,
# and the patch only modifies files under build/accept/. The old lock is kept as accept.sha256.<ts>.
set -euo pipefail
. "$(dirname "$0")/repair_lib.sh"
m="${1:?usage: repair_accept.sh M PATCH}"; patch="${2:?usage: repair_accept.sh M PATCH}"
refuse() { echo "repair-accept: refused: $1" >&2; exit 2; }
[[ "$m" =~ ^M[0-9]+$ ]] || refuse "bad milestone $m"
[ -f "$patch" ] || refuse "no patch $patch"
compgen -G "docs/decisions/1[0-9][0-9]-accept-$m.md" > /dev/null || refuse "no decision record docs/decisions/1NN-accept-$m.md"
v="$VAULT/repairs/$m.verdict"
[ -f "$v" ] || refuse "no verdict in the vault; run make repair-review M=$m PATCH=$patch"
read -r word psha osha extra < <(tr -d '\r' < "$v") || true
[ "${word:-}" = yes ] || refuse "the verdict is not yes"
[[ "${psha:-}" =~ ^[0-9a-f]{64}$ && "${osha:-}" =~ ^[0-9a-f]{64}$ && -z "${extra:-}" ]] || refuse "the verdict was not written by repair-review"
[ "$psha" = "$(sha_of "$patch")" ] || refuse "the verdict is for a different patch"
[ "$osha" = "$(sha_of "$ACCEPT_DIR/$m.sh")" ] || refuse "the verdict is for a different version of $ACCEPT_DIR/$m.sh"
lock_ok || refuse "the current lock does not verify"
patch_paths_ok "$patch" || refuse "the patch reaches outside $ACCEPT_DIR/"
done_before=0
[ -f build/repairs/LOG.md ] && done_before="$(grep -c "^- .* $m " build/repairs/LOG.md || true)"
[ "$done_before" -lt 2 ] || refuse "$m already has two repairs; write build/NEEDS_INPUT.md"
git -c core.autocrlf=false apply --check "$patch" 2> /dev/null || refuse "the patch does not apply"
git -c core.autocrlf=false apply "$patch"
ts="$(date -u +%Y%m%dT%H%M%SZ)"
cp "$VAULT/accept.sha256" "$VAULT/accept.sha256.$ts"
find "$ACCEPT_DIR" -type f | LC_ALL=C sort | xargs sha256sum > "$VAULT/accept.sha256.tmp"
mv "$VAULT/accept.sha256.tmp" "$VAULT/accept.sha256"
rm -f "$v"
mkdir -p build/repairs
printf -- '- %s %s %s sha256 %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$m" "$patch" "$psha" >> build/repairs/LOG.md
echo "repair-accept: applied $patch to $m; old lock kept as accept.sha256.$ts"

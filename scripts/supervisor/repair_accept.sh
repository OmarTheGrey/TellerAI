#!/usr/bin/env bash
# repair_accept.sh M PATCH: apply an acceptance-check repair, re-lock the checksums, log it.
# Refuses without a decision record docs/decisions/1NN-accept-<M>.md and a yes verdict.
set -euo pipefail
m="${1:?usage: repair_accept.sh M PATCH}"; patch="${2:?usage: repair_accept.sh M PATCH}"
vault="${VAULT:-${TELLER_VAULT:-$HOME/.teller}}"
accept_dir="${ACCEPT_DIR:-build/accept}"
refuse() { echo "repair-accept: refused: $1" >&2; exit 2; }
[[ "$m" =~ ^M[0-9]+$ ]] || refuse "bad milestone $m"
[ -f "$patch" ] || refuse "no patch $patch"
compgen -G "docs/decisions/1[0-9][0-9]-accept-$m.md" > /dev/null || refuse "no decision record docs/decisions/1NN-accept-$m.md"
[ -f "build/repairs/$m.verdict" ] || refuse "no verdict; run make repair-review M=$m PATCH=$patch"
[ "$(tr -d '\r[:space:]' < "build/repairs/$m.verdict" | tr 'A-Z' 'a-z')" = yes ] || refuse "the verdict is not yes"
done_before=0
[ -f build/repairs/LOG.md ] && done_before="$(grep -c "^- .* $m " build/repairs/LOG.md || true)"
[ "$done_before" -lt 2 ] || refuse "$m already has two repairs; write build/NEEDS_INPUT.md"
git -c core.autocrlf=false apply --check "$patch" 2> /dev/null || refuse "the patch does not apply"
git -c core.autocrlf=false apply "$patch"
mkdir -p "$vault"
find "$accept_dir" -type f | LC_ALL=C sort | xargs sha256sum > "$vault/accept.sha256.tmp"
mv "$vault/accept.sha256.tmp" "$vault/accept.sha256"
mkdir -p build/repairs
printf -- '- %s %s %s sha256 %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$m" "$patch" "$(sha256sum < "$patch" | cut -c1-16)" >> build/repairs/LOG.md
rm -f "build/repairs/$m.verdict"
echo "repair-accept: applied $patch to $m and re-locked $(wc -l < "$vault/accept.sha256") files"

#!/usr/bin/env bash
# scripts/accept.sh lock | check M
#   lock:    once only. Moves build/accept-draft/ (written by a fresh agent before any code) to
#            build/accept/ and records its checksums in the vault, where no session can edit them.
#   check M: verifies build/accept/ is exactly what was locked, then runs make accept M=M.
. "$(dirname "$0")/lib.sh"
sums="$VAULT/accept.sha256"
listed() { find build/accept -type f | LC_ALL=C sort; }

case "${1:-}" in
  lock)
    [ -e "$sums" ] && die "accept.sh: the checks are already locked ($sums exists)"
    [ -e build/accept ] && die "accept.sh: build/accept already exists"
    for m in $MILESTONES; do
      [ -s "build/accept-draft/$m.sh" ] || die "accept.sh: build/accept-draft/$m.sh is missing; nothing was moved"
    done
    mv build/accept-draft build/accept
    listed | xargs sha256sum > "$sums"
    echo "accept.sh: locked $(wc -l < "$sums") files" ;;
  check)
    m="${2:?usage: accept.sh check M}"
    [ -s "$sums" ] || die "accept.sh: nothing is locked yet"
    sha256sum --quiet -c "$sums" || die "accept.sh: build/accept changed since it was locked"
    diff <(listed) <(sed 's/^[0-9a-f]* [ *]//' "$sums" | LC_ALL=C sort) > /dev/null \
      || die "accept.sh: files were added to or removed from build/accept since it was locked"
    make accept M="$m" ;;
  *) die "usage: accept.sh lock | check M" ;;
esac

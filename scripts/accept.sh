#!/usr/bin/env bash
# scripts/accept.sh lock | check M
#   lock:    once only. Moves build/accept-draft/ (written by a fresh agent before any code) to
#            build/accept/ and records its checksums in the vault, where no session can edit them.
#   check M: verifies build/accept/ is exactly what was locked, then runs build/accept/M.sh itself.
. "$(dirname "$0")/lib.sh"
sums="$VAULT/accept.sha256"
locked_files() { sed 's/^[0-9a-f]* [ *]//' "$sums" | LC_ALL=C sort; }

case "${1:-}" in
  lock)
    [ -e "$sums" ] && die "accept.sh: the checks are already locked ($sums exists)"
    [ -e build/accept ] && die "accept.sh: build/accept already exists"
    for m in $MILESTONES; do
      [ -s "build/accept-draft/$m.sh" ] || die "accept.sh: build/accept-draft/$m.sh is missing; nothing was moved"
    done
    if find build/accept-draft -mindepth 1 | grep -q '[^A-Za-z0-9._/-]'; then die "accept.sh: a draft file name has unusual characters; nothing was moved"; fi
    if [ -n "$(find build/accept-draft -mindepth 1 ! -type f ! -type d)" ]; then die "accept.sh: drafts must be plain files; nothing was moved"; fi
    tmp="$(mktemp)"
    find build/accept-draft -type f | LC_ALL=C sort | xargs sha256sum | sed 's|build/accept-draft/|build/accept/|' > "$tmp"
    mv build/accept-draft build/accept
    mv "$tmp" "$sums"
    echo "accept.sh: locked $(wc -l < "$sums") files" ;;
  check)
    m="${2:?usage: accept.sh check M}"
    case " $MILESTONES " in *" $m "*) ;; *) die "accept.sh: unknown milestone $m" ;; esac
    [ -s "$sums" ] || die "accept.sh: nothing is locked yet, or $sums is empty"
    sha256sum --quiet -c "$sums" || die "accept.sh: build/accept changed since it was locked"
    [ "$(find build/accept -mindepth 1 ! -type d | LC_ALL=C sort)" = "$(locked_files)" ] \
      || die "accept.sh: files were added to, removed from or renamed in build/accept since it was locked"
    [ -z "$(find build/accept -mindepth 1 ! -type f ! -type d)" ] || die "accept.sh: build/accept holds something that isn't a plain file"
    while IFS= read -r d; do
      locked_files | grep -q "^$d/" || die "accept.sh: directory $d was added to build/accept since it was locked"
    done < <(find build/accept -mindepth 1 -type d)
    bash "build/accept/$m.sh" ;;
  *) die "usage: accept.sh lock | check M" ;;
esac

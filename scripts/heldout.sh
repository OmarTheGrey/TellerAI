#!/usr/bin/env bash
# scripts/heldout.sh write | final
#   write: separate sessions that get no agent code or prompts write and blind-solve the held-out
#          cases in the vault, then make seal keeps the agreed ones. The building session never
#          sees them. Does nothing once the set is sealed.
#   final: the script, not a session, opens the held-out cases, once. Does nothing once
#          evals/HELDOUT_LOG.md exists; resumes an interrupted run at the frozen commit.
. "$(dirname "$0")/lib.sh"

write_heldout() {
  [ -f "$VAULT/heldout.sha256" ] && return 0
  make author-kit DIR="$VAULT/kit" || return 1
  ( cd "$VAULT/kit" && mkdir -p build/logs && run case-author case-author.md ) || return 1
  make solver-kit FROM="$VAULT/kit" DIR="$VAULT/solve" || return 1     # no expected calls
  ( cd "$VAULT/solve" && mkdir -p build/logs && run case-solver case-solver.md "" "$SOLVER_MODEL" ) || return 1
  make seal DIR="$VAULT"          # validates, keeps agreed cases, writes heldout.sha256
}

final_run() {
  [ -f evals/HELDOUT_LOG.md ] && return 0
  tagged M9 || die "heldout.sh final: tag M9 must exist first"
  if tagged frozen; then          # an interrupted run: resume it on the same code
    [ "$(git rev-parse HEAD)" = "$(git rev-parse 'frozen^{commit}')" ] \
      || die "heldout.sh final: HEAD moved since the run was frozen; check out the frozen commit to resume"
  else
    [ -z "$(git status --porcelain)" ] || die "heldout.sh final: commit everything first; the tree must be clean"
    git tag frozen
  fi
  [ -z "$(git status --porcelain -- . ':(exclude)results' ':(exclude)evals/cases/heldout')" ] \
    || die "heldout.sh final: code changed since the freeze"
  make unseal DIR="$VAULT" && TELLER_ALLOW_HELDOUT=1 make heldout
}

case "${1:-}" in
  write) write_heldout ;;
  final) final_run ;;
  *) die "usage: heldout.sh write | final" ;;
esac

#!/usr/bin/env bash
# scripts/heldout.sh write | final
#   write: separate sessions that get no agent code or prompts write and blind-solve the held-out
#          cases in the vault, then make seal keeps the agreed ones. The building session never
#          sees them. Does nothing once the set is sealed.
#   final: the script, not a session, opens the held-out cases, once. The proof of the run lives
#          in the vault, which no session can edit: heldout.frozen (commit and model settings at
#          the freeze) and heldout.done (written only after make heldout succeeds).
. "$(dirname "$0")/lib.sh"

write_heldout() {
  [ -f "$VAULT/heldout.sha256" ] && return 0
  make author-kit DIR="$VAULT/kit" || return 1
  ( cd "$VAULT/kit" && mkdir -p build/logs && run case-author case-author.md ) || return 1
  make solver-kit FROM="$VAULT/kit" DIR="$VAULT/solve" || return 1     # no expected calls
  ( cd "$VAULT/solve" && mkdir -p build/logs && run case-solver case-solver.md "" "$SOLVER_MODEL" ) || return 1
  make seal DIR="$VAULT"          # validates, keeps agreed cases, writes heldout.sha256
}

models_hash() {                   # the model settings in .env, hashed; nothing is printed
  { grep -E '^TELLER_MODEL' .env 2> /dev/null || true; } | tr -d '\r' | LC_ALL=C sort | sha256sum | cut -d' ' -f1
}
RESULTS=(':(exclude)results' ':(exclude)evals/cases/heldout' ':(exclude)evals/HELDOUT_LOG.md')

final_run() {
  if [ -f "$VAULT/heldout.done" ]; then echo "heldout.sh: the held-out run already happened; it never runs twice"; return 0; fi
  tagged M9 || die "heldout.sh final: tag M9 must exist first"
  if [ -f "$VAULT/heldout.frozen" ]; then      # an interrupted run: resume only on the same code and models
    local frozen mh
    read -r frozen mh < "$VAULT/heldout.frozen"
    git diff --quiet "$frozen" -- . "${RESULTS[@]}" || die "heldout.sh final: code changed since the freeze at $frozen; restore it to resume"
    [ -z "$(git ls-files -o --exclude-standard -- . "${RESULTS[@]}")" ] || die "heldout.sh final: untracked files outside results since the freeze"
    [ "$(models_hash)" = "$mh" ] || die "heldout.sh final: model settings in .env changed since the freeze"
    echo "heldout.sh: resuming the interrupted run frozen at $frozen"
  else
    [ ! -e evals/HELDOUT_LOG.md ] || die "heldout.sh final: evals/HELDOUT_LOG.md exists but the vault records no run"
    [ -z "$(git status --porcelain)" ] || die "heldout.sh final: commit everything first; the tree must be clean"
    echo "$(git rev-parse HEAD) $(models_hash)" > "$VAULT/heldout.frozen"
    git tag -f frozen > /dev/null   # a label for people; the vault holds the commit that counts
  fi
  make unseal DIR="$VAULT"
  TELLER_ALLOW_HELDOUT=1 make heldout
  [ -f evals/HELDOUT_LOG.md ] || die "heldout.sh final: make heldout finished without writing evals/HELDOUT_LOG.md"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$VAULT/heldout.done"
}

case "${1:-}" in
  write) write_heldout ;;
  final) final_run ;;
  *) die "usage: heldout.sh write | final" ;;
esac

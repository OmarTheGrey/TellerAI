#!/usr/bin/env bash
# scripts/milestone.sh next | close M
#   next:    prints the first milestone without a tag, or "done".
#   close M: the only way a milestone is tagged. Refuses unless M is the open milestone, a fresh
#            reviewer's findings are in build/reviews/M.md, the held-out set is sealed (M2) or run
#            (M10), and the locked acceptance check passes. Then commits and tags.
. "$(dirname "$0")/lib.sh"

next_milestone() {
  for m in $MILESTONES; do tagged "$m" || { echo "$m"; return 0; }; done
  echo done
}

close_milestone() {
  local m="${1:?usage: milestone.sh close M}" open
  open="$(next_milestone)"
  [ "$m" = "$open" ] || die "milestone.sh: $m is not the open milestone (open: $open)"
  [ -s "build/reviews/$m.md" ] || die "milestone.sh: build/reviews/$m.md is missing; a fresh reviewer agent must review $m first"
  if [ "$m" = M2 ] && [ ! -f "$VAULT/heldout.sha256" ]; then die "milestone.sh: run bash scripts/heldout.sh write first"; fi
  if [ "$m" = M10 ] && { [ ! -f "$VAULT/heldout.done" ] || [ ! -f evals/HELDOUT_LOG.md ]; }; then die "milestone.sh: run bash scripts/heldout.sh final first"; fi
  bash scripts/accept.sh check "$m" || die "milestone.sh: acceptance failed for $m; nothing was tagged"
  git add -A
  git commit -q --allow-empty -m "$m complete"
  git tag "$m"
  echo "$m done"
}

case "${1:-}" in
  next)  next_milestone ;;
  close) close_milestone "${2:-}" ;;
  *) die "usage: milestone.sh next | close M" ;;
esac

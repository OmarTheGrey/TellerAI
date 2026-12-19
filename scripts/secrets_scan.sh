#!/usr/bin/env bash
# Run gitleaks (the pinned image) and fail closed: a finding, a non-zero exit, or any scanner error
# (gitleaks can log an error, such as "not a git repository", and still exit 0) fails the scan
# (M2 review I7). Arguments go to `gitleaks git`.
#
# In a git worktree, `.git` is a file naming the main repo's git directory by a host path the
# container can't resolve. There the main git directory is mounted too, and git inside the
# container is pointed at this worktree's own git directory (decision 136).
set -uo pipefail
extra=()
if [ -f .git ]; then
  common="$(git rev-parse --path-format=absolute --git-common-dir)"
  own="$(git rev-parse --path-format=absolute --git-dir)"
  rel="${own#"$common"}"
  host="$(cygpath -m "$common" 2> /dev/null || printf '%s' "$common")"
  extra=(-v "$host:/gitcommon:ro" -e "GIT_DIR=/gitcommon$rel" -e GIT_WORK_TREE=/repo)
fi
out="$(MSYS_NO_PATHCONV=1 docker compose run --rm -T "${extra[@]}" gitleaks git --redact --no-banner "$@" 2>&1)"; rc=$?
printf '%s\n' "$out" | grep -v '^ Container '
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
plain="$(printf '%s\n' "$out" | tr -d '\033' | sed 's/\[[0-9;]*m/ /g')"
if printf '%s\n' "$plain" | grep -qE '(^|[[:space:]])(ERR|FTL)([[:space:]]|$)|fatal:'; then
  echo "secret scan: the scanner reported an error; failing closed" >&2
  exit 1
fi
exit 0

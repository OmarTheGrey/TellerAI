#!/usr/bin/env bash
# Run gitleaks (the pinned image) and fail closed: a finding, a non-zero exit, or any scanner error
# (gitleaks can log an error, such as "not a git repository" inside a worktree, and still exit 0)
# fails the scan (M2 review I7). Arguments go to `gitleaks git`.
set -uo pipefail
out="$(docker compose run --rm -T gitleaks git --redact --no-banner "$@" 2>&1)"; rc=$?
printf '%s\n' "$out" | grep -v '^ Container '
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
plain="$(printf '%s\n' "$out" | tr -d '\033' | sed 's/\[[0-9;]*m/ /g')"
if printf '%s\n' "$plain" | grep -qE '(^|[[:space:]])(ERR|FTL)([[:space:]]|$)|fatal:'; then
  echo "secret scan: the scanner reported an error; failing closed" >&2
  exit 1
fi
exit 0

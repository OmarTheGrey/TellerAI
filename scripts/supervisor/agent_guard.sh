#!/usr/bin/env bash
# agent_guard.sh DIR: after an agent ran, fail if files changed anywhere outside DIR.
set -euo pipefail
dir="${1:?usage: agent_guard.sh DIR}"; dir="${dir%/}"
stray="$(git status --porcelain --untracked-files=all | tr -d '\r' | cut -c4- | sed 's/.* -> //' \
         | grep -v -e "^$dir/" -e "^$dir\$" || true)"
if [ -n "$stray" ]; then
  echo "agent-guard: files changed outside $dir:"; printf '  %s\n' $stray; exit 1
fi
echo "agent-guard: only $dir changed"

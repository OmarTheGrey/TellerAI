#!/usr/bin/env bash
# build/kickoff_check.sh <step>: exits 0 when that kickoff step's state holds.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
ok() { echo "ok: $1"; }
case "${1:?step}" in
  K1) [ "$(git config core.autocrlf)" = false ]
      [ -s build/SUPERVISOR_LOG.md ]
      git cat-file -e HEAD:HANDOFF.md && git cat-file -e HEAD:SPEC.md && git cat-file -e HEAD:plans/README.md
      ! grep -lr $'\r' HANDOFF.md SPEC.md spec plans                 # LF only, so .gitattributes changes nothing later
      ok K1 ;;
  K2) docker info > /dev/null 2>&1
      docker run --rm hello-world > /dev/null
      ok K2 ;;
  K3) [ "$(gh repo view OmarTheGrey/TellerAI --json visibility --jq .visibility)" = PRIVATE ]
      ok K3 ;;
  *) echo "unknown step $1"; exit 2 ;;
esac

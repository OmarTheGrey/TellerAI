#!/usr/bin/env bash
# The secret scan fails closed (M2 review I7): inside a git worktree the scanner can't read the
# repository on this host and logs an error; make secrets-staged, and so the commit hook, must then
# fail rather than let the commit through.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
wt=build/logs/scan-worktree-probe
git worktree remove --force "$wt" > /dev/null 2>&1 || true
git worktree add --detach "$wt" HEAD > /dev/null 2>&1
trap 'git worktree remove --force "$wt" > /dev/null 2>&1 || true' EXIT
if (cd "$wt" && echo probe > scan-probe.txt && git add scan-probe.txt && make -s secrets-staged > /dev/null 2>&1); then
  echo "FAIL: the scan passed where the scanner could not read the repository"; exit 1
fi
make -s secrets-staged > /dev/null 2>&1          # the main checkout still scans cleanly
echo "ok: the secret scan fails closed on a scanner error"

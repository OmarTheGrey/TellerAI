#!/usr/bin/env bash
# pr.yml passes actionlint (pinned image), names its three jobs and four triggers, and no step
# refers to a secret.
set -euo pipefail
f=.github/workflows/pr.yml
[ -f "$f" ]
make -s ci-lint
grep -qE '^  check:' "$f"
grep -qE '^  secrets:' "$f"
grep -qE '^  stack:' "$f"
grep -qE '^  pull_request:' "$f"
grep -qE '^  push:' "$f"
grep -qE 'branches: \[main, "build/\*\*"\]' "$f"
grep -qE 'branches: \[main, "build/ci-\*\*"\]' "$f"
if grep -qE '\$\{\{[[:space:]]*secrets\.' "$f"; then echo "FAIL: a step refers to a secret"; exit 1; fi
grep -q 'make check' "$f"
grep -q 'make secrets-history' "$f"
grep -q 'bash tests/compose/secrets.sh' "$f"
grep -q 'bash tests/compose/up.sh' "$f"
echo "ok: ci workflow"

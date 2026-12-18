#!/usr/bin/env bash
# The Makefile contract: fixed recipes, bash, no Git Bash path rewriting, and a missing
# image is built (or named) rather than surfacing as a bare Docker error.
set -euo pipefail
[ "$(make -s -n accept M=M0 | tr -d '\r')" = "bash build/accept/M0.sh" ]   # exactly this, nothing else
grep -q '^SHELL := bash$' Makefile
grep -q '^export MSYS_NO_PATHCONV := 1$' Makefile
out="$(mktemp)"
trap 'rm -f "$out"' EXIT
docker image rm -f teller-dev > /dev/null 2>&1 || true
make check > "$out" 2>&1 || true
cat "$out"
if grep -q 'No such image' "$out"; then echo "FAIL: make check gave a bare Docker error"; exit 1; fi
if grep -q 'pull access denied' "$out"; then echo "FAIL: make check tried to pull teller-dev"; exit 1; fi
if ! docker image inspect teller-dev > /dev/null 2>&1; then
  grep -q 'run make setup first' "$out"
fi
echo "ok: make contract"

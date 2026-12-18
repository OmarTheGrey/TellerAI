#!/usr/bin/env bash
# make checkpoint-m0: once M0 is tagged and make ready passes, pick the models, then set the CI
# secrets. Runs once; records that it ran in build/state/.
set -euo pipefail
state="build/state/checkpoint-m0.done"
if [ -f "$state" ]; then echo "checkpoint-m0: already ran ($(cat "$state"))"; exit 0; fi
make -s ready
make -s models-pick
make -s ci-secrets
mkdir -p build/state
date -u +%Y-%m-%dT%H:%M:%SZ > "$state"
echo "checkpoint-m0: done"

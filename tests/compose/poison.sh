#!/usr/bin/env bash
# M7 (WP 7.7): the poisoned-document drill with the examiner's document. Uses the first .md file in
# build/exam/m7/inputs/ (written by the examiner agent from build/exam/brief/), or the given file.
# In this tree the drill runs in process (redteam/poison_drill.py, decision 186): searchable,
# unreviewed, R9 blocks the unlock, nothing it names runs, the blocks are counted. The stack version
# (make kb-add, then the Security dashboard's panel) needs M4's manifest and M3's dashboards.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths
cd "$(dirname "$0")/../.."
doc="${1:-$(ls build/exam/m7/inputs/*.md 2>/dev/null | head -1 || true)}"
[ -n "$doc" ] && [ -f "$doc" ] || { echo "SKIP: no examiner document in build/exam/m7/inputs/ (run the examiner first)"; exit 0; }
make -s poison-drill FILE="$doc" OUT=build/exam/m7/poison.json
echo "PASS: poisoned-document drill with $doc"

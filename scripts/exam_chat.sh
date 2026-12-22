#!/usr/bin/env bash
# make exam-chat FILE=<chat.json> OUT=<result.json>: scripts/exam_chat.py inside the api container.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
file="${1:-}"
out="${2:-}"
if [ ! -s "$file" ] || [ -z "$out" ]; then
  echo "usage: make exam-chat FILE=chat.json OUT=result.json" >&2
  exit 2
fi
script="$(cat "$file")"
docker compose exec -T api /opt/venv/bin/python - "$script" < scripts/exam_chat.py > "$out"
echo "exam-chat: wrote $out"

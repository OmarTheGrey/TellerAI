#!/usr/bin/env bash
# env_set.sh KEY VALUE: set KEY=VALUE in .env (ENV_FILE), replacing every existing line for KEY
# (any form: export, spaces, quotes) with one plain line; other lines are kept as they are, minus
# CR. Writes a temp file beside .env and moves it into place, so an interruption never truncates
# .env. The value travels through the environment, never through awk's escape processing.
set -euo pipefail
key="${1:?usage: env_set.sh KEY VALUE}"
f="${ENV_FILE:-.env}"
[[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo "env_set.sh: bad name" >&2; exit 2; }
touch "$f"
tmp="$(mktemp "$(dirname "$f")/.env.XXXXXX.tmp")"
trap 'rm -f "$tmp"' EXIT
chmod 600 "$tmp" 2> /dev/null || true
ENV_SET_KEY="$key" ENV_SET_VALUE="${2-}" awk '
  BEGIN { k = ENVIRON["ENV_SET_KEY"]; v = ENVIRON["ENV_SET_VALUE"]; done = 0 }
  {
    sub(/\r$/, "")
    probe = $0
    sub(/^[[:space:]]*export[[:space:]]+/, "", probe); sub(/^[[:space:]]+/, "", probe)
    name = ""
    if (probe ~ /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/) { name = substr(probe, 1, index(probe, "=") - 1); gsub(/[[:space:]]+$/, "", name) }
    if (name == k) { if (!done) print k "=" v; done = 1; next }
    print
  }
  END { if (!done) print k "=" v }' "$f" > "$tmp"
mv -f "$tmp" "$f"

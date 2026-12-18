#!/usr/bin/env bash
# env_set.sh KEY VALUE: set or add one line KEY=VALUE in .env (ENV_FILE). Prints nothing.
set -euo pipefail
key="${1:?usage: env_set.sh KEY VALUE}"; value="${2-}"
f="${ENV_FILE:-.env}"
[[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || { echo "env_set.sh: bad name" >&2; exit 2; }
touch "$f"
tmp="$(mktemp)"
tr -d '\r' < "$f" | awk -v k="$key" -v v="$value" '
  BEGIN { done = 0 }
  {
    line = $0; probe = line
    sub(/^[[:space:]]*export[[:space:]]+/, "", probe)
    i = index(probe, "=")
    name = i ? substr(probe, 1, i - 1) : ""
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", name)
    if (name == k) { if (!done) print k "=" v; done = 1; next }
    print line
  }
  END { if (!done) print k "=" v }' > "$tmp"
cat "$tmp" > "$f"
rm -f "$tmp"

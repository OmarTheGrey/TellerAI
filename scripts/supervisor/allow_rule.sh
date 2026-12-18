#!/usr/bin/env bash
# allow_rule.sh RULE: add one allow rule to .claude/settings.json (SETTINGS_FILE) and log it.
# Refuses (M0 review I9):
#   - a rule with no argument, or whose argument's first path segment is a wildcard or `//`;
#   - for Bash, a first word that isn't a literal command, or that is a shell, an interpreter, or a
#     command that reads or writes arbitrary files (cat, cp, sed, tee, dd, docker run/exec, ...);
#   - any rule naming a protected path, matched case-insensitively (NTFS ignores case);
#   - a rule the settings file denies.
set -euo pipefail
rule="${1:-}"
settings="${SETTINGS_FILE:-.claude/settings.json}"
log="${SUPERVISOR_LOG:-build/SUPERVISOR_LOG.md}"
refuse() { echo "allow-rule: refused: $1" >&2; exit 2; }
[ -n "$rule" ] || refuse "no RULE given"
[[ "$rule" =~ ^([A-Za-z][A-Za-z0-9_]*)\((.*)\)$ ]] || refuse "not Tool(argument): a rule without an argument allows the whole tool"
tool="${BASH_REMATCH[1]}"; arg="${BASH_REMATCH[2]}"
trimmed="$(printf '%s' "$arg" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
[ -n "$trimmed" ] || refuse "empty argument"

lower="$(printf '%s' "$rule" | tr 'A-Z' 'a-z')"
for p in .env .teller build/accept evals/splits evals/cases/heldout settings.json heldout_log \
         scripts/lib.sh scripts/accept.sh scripts/heldout.sh scripts/milestone.sh build/config.sh \
         accept.sh lib.sh heldout.sh milestone.sh config.sh; do
  case "$lower" in *"$p"*) refuse "it touches $p" ;; esac
done

if [ "$tool" = Bash ]; then
  read -r first second _ <<< "$trimmed" || true
  case "$first" in *[\*\?\[\]\{\}]*|"") refuse "the command must be a literal word, not a wildcard" ;; esac
  base="${first##*/}"
  case "$base" in
    sh|bash|zsh|dash|ksh|fish|env|exec|eval|source|.|xargs|nohup|sudo|su|time|timeout|nice|\
    python|python3|python3.*|py|uv|uvx|pip|node|npx|deno|bun|perl|ruby|php|lua|powershell|pwsh|cmd|cmd.exe|\
    cat|tac|head|tail|less|more|nl|od|xxd|hexdump|strings|base64|cp|mv|ln|rm|dd|tee|sed|awk|gawk|ed|vi|vim|nano|\
    tar|zip|unzip|rsync|scp|curl|wget|find|install|truncate|chmod|chown|jq|yq)
      refuse "$base can read or write any file or run anything" ;;
  esac
  if [ "$base" = docker ] || [ "$base" = podman ]; then
    case "${second:-}" in ""|*[\*\?]*|run|exec|cp|create|compose|container|build|buildx) refuse "docker ${second:-} can reach any file" ;; esac
  fi
else
  path="$trimmed"; path="${path#./}"; path="${path#~/}"
  case "$path" in
    //*|/|\**|\?*) refuse "the argument's first path segment is a wildcard or //" ;;
  esac
fi

[ -f "$settings" ] || refuse "$settings does not exist"
if jq -e --arg r "$rule" '(.permissions.deny // []) | index($r) != null' < "$settings" > /dev/null; then
  refuse "the rule is denied in $settings"
fi
if jq -e --arg r "$rule" '(.permissions.allow // []) | index($r) != null' < "$settings" > /dev/null; then
  echo "allow-rule: already allowed: $rule"; exit 0
fi
tmp="$(mktemp "$(dirname "$settings")/.settings.XXXXXX.tmp")"
trap 'rm -f "$tmp"' EXIT
jq --indent 2 --arg r "$rule" '.permissions.allow = ((.permissions.allow // []) + [$r])' < "$settings" | tr -d '\r' > "$tmp"
[ -s "$tmp" ] || refuse "could not rewrite $settings"
mv -f "$tmp" "$settings"
mkdir -p "$(dirname "$log")"
printf -- '- %s allow-rule: added `%s` to %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$rule" "$settings" >> "$log"
echo "allow-rule: added $rule"

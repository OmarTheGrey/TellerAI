#!/usr/bin/env bash
# allow_rule.sh RULE: add one allow rule to .claude/settings.json (SETTINGS_FILE) and log it.
# Refuses a rule whose argument is only a wildcard, and any rule touching a protected path.
set -euo pipefail
rule="${1:-}"
settings="${SETTINGS_FILE:-.claude/settings.json}"
log="${SUPERVISOR_LOG:-build/SUPERVISOR_LOG.md}"
refuse() { echo "allow-rule: refused: $1" >&2; exit 2; }
[ -n "$rule" ] || refuse "no RULE given"
[[ "$rule" =~ ^[A-Za-z][A-Za-z0-9_]*(\(.*\))?$ ]] || refuse "not a permission rule: Tool or Tool(argument)"
arg=""
if [[ "$rule" == *"("* ]]; then arg="${rule#*(}"; arg="${arg%)}"; fi
[[ "$rule" == *"("* ]] || refuse "a rule without an argument allows the whole tool"
trimmed="$(printf '%s' "$arg" | tr -d '[:space:]')"
case "$trimmed" in
  ""|"*"|"**"|":*"|"/**"|"./**"|"~/**") refuse "the argument is only a wildcard" ;;
esac
for p in .env .teller build/accept evals/splits evals/cases/heldout settings.json HELDOUT_LOG \
         scripts/lib.sh scripts/accept.sh scripts/heldout.sh scripts/milestone.sh build/config.sh; do
  case "$rule" in *"$p"*) refuse "it touches $p" ;; esac
done
[ -f "$settings" ] || refuse "$settings does not exist"
if jq -e --arg r "$rule" '(.permissions.deny // []) | index($r) != null' < "$settings" > /dev/null; then
  refuse "the rule is denied in $settings"
fi
if jq -e --arg r "$rule" '(.permissions.allow // []) | index($r) != null' < "$settings" > /dev/null; then
  echo "allow-rule: already allowed: $rule"; exit 0
fi
tmp="$(mktemp)"
jq --indent 2 --arg r "$rule" '.permissions.allow = ((.permissions.allow // []) + [$r])' < "$settings" | tr -d '\r' > "$tmp"
[ -s "$tmp" ] || { rm -f "$tmp"; refuse "could not rewrite $settings"; }
cat "$tmp" > "$settings"; rm -f "$tmp"
mkdir -p "$(dirname "$log")"
printf -- '- %s allow-rule: added `%s` to %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$rule" "$settings" >> "$log"
echo "allow-rule: added $rule"

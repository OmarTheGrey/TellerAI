# Sourced by the supervisor scripts. Reads .env with host tools only and never prints a value.
# The rule (decision 105, same as src/teller/envfile.py; tests/test_envfile.py checks both agree):
# `export ` and spaces around `=` allowed; the first occurrence of a name wins; quoted values are
# the text inside the quotes; an unquoted value ends at whitespace + `#`; CR is ignored.
ENV_FILE="${ENV_FILE:-.env}"

# env_get NAME: print NAME's value from $ENV_FILE (for use in a pipe or variable, never echoed).
env_get() {
  [ -f "$ENV_FILE" ] || return 0
  tr -d '\r' < "$ENV_FILE" | awk -v want="$1" '
    /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
    {
      line = $0
      sub(/^[[:space:]]*export[[:space:]]+/, "", line)
      sub(/^[[:space:]]+/, "", line)
      if (line !~ /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/) next
      i = index(line, "=")
      k = substr(line, 1, i - 1); v = substr(line, i + 1)
      gsub(/[[:space:]]+$/, "", k)
      if (k != want || found) next
      found = 1
      raw = v
      sub(/^[[:space:]]+/, "", v)
      if (v ~ /^"/) { v = substr(v, 2); j = index(v, "\""); if (j) v = substr(v, 1, j - 1) }
      else if (v ~ /^\047/) { v = substr(v, 2); j = index(v, "\047"); if (j) v = substr(v, 1, j - 1) }
      else {
        # The comment rule applies before leading spaces are trimmed: `NAME=   # note` is empty.
        v = raw; sub(/[[:space:]]+#.*$/, "", v); sub(/^[[:space:]]+/, "", v); gsub(/[[:space:]]+$/, "", v)
      }
      val = v
    }
    END { printf "%s", val }'
}

# env_has NAME: true when NAME has a non-empty value.
env_has() { [ -n "$(env_get "$1")" ]; }

# env_problems: print (names only) duplicate names and TELLER_MODEL* lines not written exactly
# `TELLER_MODEL...=` at the start of the line. Prints nothing when the file is clean.
env_problems() {
  [ -f "$ENV_FILE" ] || return 0
  tr -d '\r' < "$ENV_FILE" | awk '
    /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
    {
      line = $0
      if (line ~ /^[[:space:]]*(export[[:space:]]+)?TELLER_MODEL/ && line !~ /^TELLER_MODEL[A-Z_]*=/)
        printf "line %d: a TELLER_MODEL* line must start with the name and =\n", NR
      sub(/^[[:space:]]*export[[:space:]]+/, "", line); sub(/^[[:space:]]+/, "", line)
      if (line !~ /^[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=/) next
      k = substr(line, 1, index(line, "=") - 1); gsub(/[[:space:]]+$/, "", k)
      if (k in seen) printf "line %d: %s is set more than once\n", NR, k
      seen[k] = 1
    }'
}

PROVIDER_KEYS="ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY MISTRAL_API_KEY OPENROUTER_API_KEY GROQ_API_KEY XAI_API_KEY"
MODEL_VARS="TELLER_MODEL_STRONG TELLER_MODEL_CHEAP TELLER_MODEL_REFLECTION TELLER_MODEL_FALLBACK TELLER_MODEL_USER_SIM TELLER_MODEL_JUDGE TELLER_MODELS_COMPARE TELLER_MODEL_LABELERS"

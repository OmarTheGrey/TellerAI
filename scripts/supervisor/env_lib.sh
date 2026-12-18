# Sourced by the supervisor scripts. Reads .env with host tools only and never prints a value.
# Handles `export`, spaces around `=`, single or double quotes, comments and CRLF line endings.
ENV_FILE="${ENV_FILE:-.env}"

# env_get NAME: print NAME's value from $ENV_FILE (for use in a pipe or variable, never echoed).
env_get() {
  [ -f "$ENV_FILE" ] || return 0
  tr -d '\r' < "$ENV_FILE" | awk -v want="$1" '
    /^[[:space:]]*#/ { next }
    {
      line = $0
      sub(/^[[:space:]]*export[[:space:]]+/, "", line)
      i = index(line, "="); if (i == 0) next
      k = substr(line, 1, i - 1); v = substr(line, i + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", k)
      if (k != want) next
      gsub(/^[[:space:]]+/, "", v)
      if (v ~ /^"/) { v = substr(v, 2); j = index(v, "\""); if (j) v = substr(v, 1, j - 1) }
      else if (v ~ /^\047/) { v = substr(v, 2); j = index(v, "\047"); if (j) v = substr(v, 1, j - 1) }
      else { sub(/[[:space:]]+#.*$/, "", v); gsub(/[[:space:]]+$/, "", v) }
      val = v
    }
    END { if (val != "") printf "%s", val }'
}

# env_has NAME: true when NAME has a non-empty value.
env_has() { [ -n "$(env_get "$1")" ]; }

PROVIDER_KEYS="ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY MISTRAL_API_KEY OPENROUTER_API_KEY GROQ_API_KEY XAI_API_KEY"
MODEL_VARS="TELLER_MODEL_STRONG TELLER_MODEL_CHEAP TELLER_MODEL_REFLECTION TELLER_MODEL_FALLBACK TELLER_MODEL_USER_SIM TELLER_MODEL_JUDGE TELLER_MODELS_COMPARE TELLER_MODEL_LABELERS"

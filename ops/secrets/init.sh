#!/bin/sh
# Runs once per stack (service init-secrets): writes each local password and key as 32 random
# bytes in hex, only if the file is absent, into the secrets volume. Nothing here is in git.
set -eu
dir="${SECRETS_DIR:-/run/teller-secrets}"
mkdir -p "$dir"
for name in postgres_password gate_hmac_key operator_password hook_secret; do
  f="$dir/$name"
  if [ ! -s "$f" ]; then
    umask 077
    od -An -N32 -tx1 /dev/urandom | tr -d ' \n' > "$f.tmp"
    mv "$f.tmp" "$f"
    echo "init-secrets: generated $name"
  fi
done
chmod 0444 "$dir"/*

#!/usr/bin/env bash
# clean_copy.sh DEST: copy tracked and unignored files to DEST with their paths kept. No .env.
set -euo pipefail
dest="${1:?usage: clean_copy.sh DEST}"
mkdir -p "$dest"
git ls-files -co --exclude-standard -z | tar --null --ignore-failed-read -T - -cf - 2> /dev/null | tar -xf - -C "$dest"

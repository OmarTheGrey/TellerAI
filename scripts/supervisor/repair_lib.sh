# Sourced by repair_review.sh and repair_accept.sh (runbook section 6, A17).
# The vault is ~/.teller. TELLER_VAULT points elsewhere only in a scratch repo with no remote,
# the same guard scripts/lib.sh applies; the review's test stand-in REPAIR_REVIEWER rides on it.
if [ -n "${TELLER_VAULT:-}" ] && git remote get-url origin > /dev/null 2>&1; then
  echo "repair: TELLER_VAULT is for scratch test repos only (this repo has an origin remote)" >&2; exit 1
fi
VAULT="${TELLER_VAULT:-$HOME/.teller}"
ACCEPT_DIR=build/accept

sha_of() { sha256sum < "$1" | cut -d' ' -f1; }

# patch_paths_ok PATCH: the patch only modifies existing files under build/accept/.
patch_paths_ok() {
  local p summary paths
  summary="$(git -c core.autocrlf=false apply --summary "$1" 2> /dev/null)" || return 1
  if grep -qE '^ (create|delete|rename|copy|mode change)' <<< "$summary"; then
    echo "repair: the patch creates, deletes, renames or re-modes a file" >&2; return 1
  fi
  paths="$(git -c core.autocrlf=false apply --numstat "$1" 2> /dev/null | tr -d '\r' | cut -f3-)" || return 1
  [ -n "$paths" ] || return 1
  while IFS= read -r p; do
    case "$p" in
      "$ACCEPT_DIR"/*) case "$p" in *..*|*"=>"*) echo "repair: bad path $p" >&2; return 1 ;; esac ;;
      *) echo "repair: the patch touches $p, outside $ACCEPT_DIR/" >&2; return 1 ;;
    esac
  done <<< "$paths"
}

# lock_ok: build/accept/ is exactly what $VAULT/accept.sha256 locked, file for file.
lock_ok() {
  local sums="$VAULT/accept.sha256"
  [ -s "$sums" ] || { echo "repair: $sums is missing or empty" >&2; return 1; }
  sha256sum --quiet -c "$sums" > /dev/null 2>&1 || { echo "repair: $ACCEPT_DIR changed since it was locked" >&2; return 1; }
  [ "$(find "$ACCEPT_DIR" -mindepth 1 ! -type d | LC_ALL=C sort)" = "$(sed 's/^[0-9a-f]* [ *]//' "$sums" | LC_ALL=C sort)" ] \
    || { echo "repair: files were added to or removed from $ACCEPT_DIR since it was locked" >&2; return 1; }
}

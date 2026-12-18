#!/usr/bin/env bash
# build/kickoff_check.sh <step>: exits 0 when that kickoff step's state holds.
# One assertion per line: set -e ignores "!" commands and all but the last command of an && list.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
ok() { echo "ok: $1"; }
no() { if "$@" > /dev/null 2>&1; then echo "fail: expected false: $*" >&2; exit 1; fi; }   # no CMD...: CMD must fail
crfree() {  # crfree PATH...: no carriage return in any file under PATH (Git Bash grep hides CR, so count bytes)
  [ "$(find "$@" -type f -exec cat {} + | tr -cd '\r' | wc -c)" = 0 ] || { echo "fail: CR found under $*" >&2; exit 1; }
}
case "${1:?step}" in
  K1) [ "$(git config core.autocrlf)" = false ]
      [ -s build/SUPERVISOR_LOG.md ]
      git cat-file -e HEAD:HANDOFF.md
      git cat-file -e HEAD:SPEC.md
      git cat-file -e HEAD:plans/README.md
      crfree HANDOFF.md SPEC.md spec plans                 # LF only, so .gitattributes changes nothing later
      ok K1 ;;
  K2) docker info > /dev/null 2>&1
      docker run --rm hello-world > /dev/null
      ok K2 ;;
  K3) [ "$(gh repo view OmarTheGrey/TellerAI --json visibility --jq .visibility)" = PRIVATE ]
      ok K3 ;;
  K4a) . build/bootstrap.sh --lib
      for n in 0 1 2 3 4 5 6 7 8 9 10; do
        [ -s "build/prompts/M$n.md" ]
        diff <(block HANDOFF.md "### M$n:" text) "build/prompts/M$n.md"
      done
      for f in accept review case-author case-solver; do
        [ -s "build/prompts/$f.md" ]
        no grep -qx "$f.md" "build/prompts/$f.md"                    # the name line is not part of the prompt
      done
      grep -q '^Read HANDOFF.md. No code exists yet.' build/prompts/accept.md
      grep -q '^You write exam cases' build/prompts/case-author.md
      for f in build/prompts/repair-review.md .gitattributes .claude/agents/reviewer.md; do [ -s "$f" ]; done
      diff <(block HANDOFF.md "### .claude/agents/reviewer.md" markdown) .claude/agents/reviewer.md
      diff <(block spec/04-runbook.md '### Repairing an acceptance check (A17)' text) build/prompts/repair-review.md
      diff <(block spec/04-runbook.md '### A5: `.gitattributes`' text) .gitattributes
      crfree build/prompts .claude .gitattributes
      ok K4a ;;
  *) echo "unknown step $1"; exit 2 ;;
esac

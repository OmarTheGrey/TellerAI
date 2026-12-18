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
  K4b) . build/bootstrap.sh --lib
      n=$(block HANDOFF.md "### CLAUDE.md" markdown | wc -l)
      [ "$n" -gt 30 ]
      diff <(block HANDOFF.md "### CLAUDE.md" markdown | sed 's|^- One test file: .*|- One test file: make test T=tests/path/test_x.py|') <(head -n "$n" CLAUDE.md)
      grep -qx -- '- One test file: make test T=tests/path/test_x.py' CLAUDE.md
      [ "$(sed -n "$((n + 1))p" CLAUDE.md)" = "" ]
      diff <(block spec/04-runbook.md '### A3 and A16: `CLAUDE.md`' markdown) <(tail -n +"$((n + 2))" CLAUDE.md)
      grep -qx '# Execution spec' CLAUDE.md
      jq -e 'has("hooks") | not' .claude/settings.json > /dev/null
      for r in 'Edit(./scripts/lib.sh)' 'Edit(./scripts/accept.sh)' 'Edit(./scripts/heldout.sh)' 'Edit(./scripts/milestone.sh)' \
               'Read(./.env)' 'Read(~/.teller/**)' 'Edit(~/.teller/**)' 'Edit(./build/accept/**)' 'Edit(./evals/splits/**)' 'Bash(git push --force *)' \
               'Bash(git tag *)' 'Edit(./build/config.sh)' 'Edit(./.claude/settings.json)' 'Edit(./evals/HELDOUT_LOG.md)' 'Read(./evals/cases/heldout/**)'; do
        jq -e --arg r "$r" '.permissions.deny | index($r) != null' .claude/settings.json > /dev/null
      done
      jq -e '.permissions.deny | index("Edit(./scripts/build.sh)") == null' .claude/settings.json > /dev/null
      [ "$(jq '.permissions.deny | length' .claude/settings.json | tr -d '\r')" = 15 ]    # the hand-off's 7, less build.sh, plus 4 scripts, plus 5 (A21)
      jq -e '.permissions.allow | index("Bash(git tag *)") == null' .claude/settings.json > /dev/null
      for r in 'Bash(make *)' 'Bash(bash scripts/*)' 'Bash(git push origin build/*)'; do
        jq -e --arg r "$r" '.permissions.allow | index($r) != null' .claude/settings.json > /dev/null
      done
      [ "$(jq '.permissions.allow | length' .claude/settings.json | tr -d '\r')" = 10 ]   # the hand-off's 9 plus 1
      grep -q '^TELLER_BUDGET_USD= *# hard stop for all paid experiments together' .env.example
      [ "$(grep -cE '^TELLER_(RUN_BUDGET_USD|MODELS_COMPARE|MODEL_LABELERS)=' .env.example)" = 3 ]
      [ "$(grep -c '^TELLER_BUDGET_USD=' .env.example)" = 1 ]
      no grep -q 'hard stop per run' .env.example
      for a in reviewer red-teamer examiner persona query-checker; do
        [ "$(head -1 ".claude/agents/$a.md")" = '---' ]
        grep -q "^name: $a$" ".claude/agents/$a.md"
        grep -q '^tools: ' ".claude/agents/$a.md"
      done
      for p in '^\.env$' '^build/logs/' '^\.venv/' '^node_modules/' '^\.cache/'; do grep -q "$p" .gitignore; done
      no grep -qE '^(build/exam|build/repairs|build/reviews|results)' .gitignore
      crfree CLAUDE.md .claude .env.example .gitignore build/config.sh
      ok K4b ;;
  K5) . build/config.sh
      [ -n "$BUILD_USD_PER_RUN" ]
      [ -n "$SOLVER_MODEL" ]
      no test -e scripts/build.sh
      for f in lib accept heldout milestone; do
        bash -n "scripts/$f.sh"
        [ "$(tr -d '\000-\177' < "scripts/$f.sh" | wc -c)" = 0 ]          # ASCII only
      done
      crfree scripts
      bash build/scripts_test.sh
      ok K5 ;;
  K6) [ -f .env ]
      git check-ignore -q .env
      no git ls-files --error-unmatch .env
      out=$(grep -oE '^[A-Z0-9_]+=[^ #]' .env | cut -d= -f1 | tr '\n' ' ')   # names of variables that have a value; never values
      echo "set: $out"
      grep -q 'Hand-overs' build/SUPERVISOR_LOG.md
      ok K6 ;;
  K7) grep -q 'Smoke tests' build/SUPERVISOR_LOG.md
      grep -q 'separate session: passed' build/SUPERVISOR_LOG.md
      grep -q 'container mount: passed' build/SUPERVISOR_LOG.md
      ok K7 ;;
  K8) for n in 0 1 2 3 4 5 6 7 8 9 10; do
        [ -s "build/accept/M$n.sh" ]
        bash -n "build/accept/M$n.sh"
      done
      no test -e build/accept-draft
      [ -s "$HOME/.teller/accept.sha256" ]
      [ "$(bash scripts/milestone.sh next)" = M0 ]
      for n in 0 1 2 3 4 5 6 7 8 9 10; do                               # each fails, promptly, on a repo with no code
        rc=0; timeout 300 bash "build/accept/M$n.sh" > /dev/null 2>&1 || rc=$?
        [ "$rc" != 0 ] || { echo "fail: M$n.sh passes on a repo with no code" >&2; exit 1; }
        [ "$rc" != 124 ] || { echo "fail: M$n.sh hung for 300 s" >&2; exit 1; }
      done
      ok K8 ;;
  *) echo "unknown step $1"; exit 2 ;;
esac

#!/usr/bin/env bash
# build/bootstrap.sh: writes every setup file that comes word for word from HANDOFF.md or the
# runbook, applying only the amendments in spec/04-runbook.md section 3. Safe to run again.
# With --lib it only defines functions.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

block() {   # block FILE HEADING LANG [N]: the Nth fenced block of LANG under the first heading starting with HEADING
  tr -d '\r' < "$1" | awk -v h="$2" -v l="$3" -v want="${4:-1}" '
    !s && index($0, h) == 1 { s = 1; next }
    s && !b && /^#{2,3} / { exit }
    s && !b && $0 == "```" l { n++; if (n == want) { b = 1 }; next }
    b && /^```/ { exit }
    b { print }'
}

nonempty() {  # nonempty FILE: fail loudly if an extraction produced nothing
  [ -s "$1" ] || { echo "bootstrap: $1 came out empty" >&2; exit 1; }
}

[ "${1:-}" = --lib ] && return 0 2>/dev/null

mkdir -p build/prompts .claude/agents

for n in 0 1 2 3 4 5 6 7 8 9 10; do
  block HANDOFF.md "### M$n:" text > "build/prompts/M$n.md"; nonempty "build/prompts/M$n.md"
done

# The four session prompts share one block: paragraphs whose first line is the file name.
block HANDOFF.md "### Prompts for the other sessions" text |
  awk -v RS= '{ i = index($0, "\n"); print substr($0, i + 1) > ("build/prompts/" substr($0, 1, i - 1)) }'
for f in accept review case-author case-solver; do nonempty "build/prompts/$f.md"; done

block spec/04-runbook.md '### Repairing an acceptance check (A17)' text > build/prompts/repair-review.md
nonempty build/prompts/repair-review.md
block HANDOFF.md "### .claude/agents/reviewer.md" markdown > .claude/agents/reviewer.md
nonempty .claude/agents/reviewer.md
block spec/04-runbook.md '### A5: `.gitattributes`' text > .gitattributes
nonempty .gitattributes

echo "bootstrap: done"

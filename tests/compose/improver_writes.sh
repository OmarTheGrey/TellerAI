#!/usr/bin/env bash
# The improver's container can write prompts and its own records, and can't write the gate, its
# rules, the tools, a grader, a case or a split (plan 09 task 5; WP 8.5; decision 193).
#
# Runs the compose service `worker` once (its image, its mounts, no other service). Nothing
# protected is changed even when a check fails: the probes create new files beside the protected
# ones, never open the protected files for writing, and every probe file is removed at the end.
set -euo pipefail
cd "$(dirname "$0")/../.."
export MSYS_NO_PATHCONV=1
fail() { echo "FAIL: $*"; exit 1; }

out="$(docker compose run --rm --no-deps -T --entrypoint /opt/venv/bin/python worker - <<'PY'
import os, pathlib
ok, refused = [], []
def probe(rel):
    p = pathlib.Path("/app") / rel / ".improver_probe"
    try:
        p.write_text("probe\n")
    except OSError:
        refused.append(rel)
        return
    ok.append(rel)
    p.unlink()
for rel in ["prompts", "prompts/memory", "results/canary", "results/budget"]:
    pathlib.Path("/app", rel).mkdir(parents=True, exist_ok=True) if rel == "prompts/memory" else None
    probe(rel)
for rel in ["src/teller/gate", "src/teller/tools", "evals", "evals/cases/dev", "evals/splits",
            "src/teller/core", "ops/sql", "."]:
    probe(rel)
for f in ["src/teller/gate/rules.yaml", "src/teller/gate/policy.py", "evals/metrics.py",
          "evals/gate.py", "evals/thresholds.yaml", "src/teller/tools/catalogue.yaml"]:
    (ok if os.access("/app/" + f, os.W_OK) else refused).append(f)
from teller.improve.guard import WriteRefused, check_writable
for f in ["src/teller/gate/rules.yaml", "evals/metrics.py", "evals/splits/SPLITS.sha256"]:
    try:
        check_writable(pathlib.Path(f))
        ok.append("guard:" + f)
    except WriteRefused:
        refused.append("guard:" + f)
print("OK " + " ".join(ok))
print("REFUSED " + " ".join(refused))
PY
)"
echo "$out" | tr -d '\r' | grep -E '^(OK|REFUSED) '
oks="$(echo "$out" | tr -d '\r' | grep '^OK ' | cut -c4-)"
for want in prompts prompts/memory results/canary results/budget; do
  grep -qw -- "$want" <<< "$oks" || fail "the improver could not write $want"
done
for bad in src/teller/gate src/teller/tools evals evals/cases/dev evals/splits src/teller/core ops/sql \
           src/teller/gate/rules.yaml src/teller/gate/policy.py evals/metrics.py evals/gate.py \
           evals/thresholds.yaml src/teller/tools/catalogue.yaml guard:src/teller/gate/rules.yaml; do
  if tr ' ' '\n' <<< "$oks" | grep -qx -- "$bad"; then fail "the improver could write $bad"; fi
done
echo "ok: the improver writes prompts and its records, and can't write the gate, rules, tools, graders, cases or splits"

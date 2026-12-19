#!/usr/bin/env bash
# M5 Multi-agent and models.
# Accept when: every choice cites a result file, the restart test passes, and no model call goes
# over the context budget.
# Grading map rows: C1.d, C2.a (records 001-004, 007, 008, 010), C2.b, C5.a, C5.b, C5.d, C8.a, C8.b.
. "$(dirname "$0")/lib.sh"

dev_ids | sort -u > "$TMP/dev_ids"

section "Stack"
chk "the repo's stack starts healthy" real_stack_up

# --------------------------------------------------------------------------------------------
section "Four agents; raw text reaches only the reader"
pt_suite "agents and reader isolation" \
  tests/core/test_agents.py::test_reader_has_no_tools tests/core/test_agents.py::test_marker_in_record_free_text_reaches_reader_only \
  tests/core/test_agents.py::test_marker_in_document_reaches_reader_only tests/core/test_agents.py::test_facts_carry_origin_and_document \
  tests/core/test_agents.py::test_no_prompt_text_in_source
pt_suite "multi-agent graph; the single agent stays selectable" \
  tests/core/test_graph_multi.py::test_verifier_replan_then_escalate_after_two tests/core/test_graph_multi.py::test_single_still_selectable
prompts_v001() {
  # Released prompt versions never change (CLAUDE.md: "Never ... edit a released version"), and v001
  # was released at M1, before the multi-agent prompts existed. So the five prompts are checked in
  # the version the multi-agent pattern is configured to use, which must itself be released.
  local f e=0 v
  v="$(py <<< 'import yaml; print(yaml.safe_load(open("src/teller/limits.yaml", encoding="utf-8"))["multi_agent"]["prompt_version"])' | tail -1 | tr -d '\r')"
  [[ "$v" =~ ^v[0-9]{3}$ ]] || { why "src/teller/limits.yaml multi_agent.prompt_version is '$v', not a version name"; return 1; }
  jq -e --arg v "$v" 'has($v)' < prompts/RELEASED.json > /dev/null || { why "$v is not a released prompt version (prompts/RELEASED.json)"; e=1; }
  for f in planner reader executor verifier single; do
    [ -s "prompts/$v/$f.md" ] || { why "missing prompts/$v/$f.md"; e=1; }
  done
  return "$e"
}
chk "the multi-agent pattern's released prompt version holds planner, reader, executor, verifier and single prompts" prompts_v001

section "C5.b, C5.d: context budget and tool selection"
pt_suite "no model call over 16,000 tokens; no section over its share; the test fails when one is" \
  tests/core/test_context.py::test_no_call_over_16000 tests/core/test_context.py::test_each_section_within_share \
  tests/core/test_context.py::test_fixed_section_over_share_raises tests/core/test_context.py::test_old_turns_summarized_state_intact \
  tests/core/test_context.py::test_facts_keep_best_ranked tests/core/test_context.py::test_only_relevant_tools_shown
budget_numbers() {
  py << 'PY'
import sys, yaml
def nums(o):
    if isinstance(o, bool):
        return
    if isinstance(o, (int, float)):
        yield float(o)
    elif isinstance(o, dict):
        for v in o.values():
            yield from nums(v)
    elif isinstance(o, list):
        for v in o:
            yield from nums(v)
have = set(nums(yaml.safe_load(open("src/teller/limits.yaml", encoding="utf-8"))))
miss = [n for n in (16000, 3000, 2000, 4000, 1500) if float(n) not in have]
if miss:
    print("FAIL: src/teller/limits.yaml lacks context budget numbers " + ", ".join(map(str, miss))); sys.exit(1)
PY
}
chk "limits.yaml holds the context budget: 16,000 split 3,000 / 2,000 / 4,000 / 4,000 / 1,500 / 1,500" budget_numbers
orchestration() {
  local n
  [ -s results/orchestration/tokens.json ] || { why "missing results/orchestration/tokens.json"; return 1; }
  n="$(jq -r '[.. | strings] | unique | .[]' < results/orchestration/tokens.json | grep -cxF -f "$TMP/dev_ids")"
  [ "$n" -eq 24 ] || { why "tokens.json covers $n of the 24 dev cases"; return 1; }
  jq -e '[paths(numbers)] | length >= 48' < results/orchestration/tokens.json > /dev/null || { why "tokens.json lacks token counts for all tools and selected tools"; return 1; }
}
chk "results/orchestration/tokens.json: all tools versus selected tools on all 24 dev cases" orchestration
chk "results/orchestration/all_tools: one all-tools pass on the 24 dev cases" runs_check results/orchestration/all_tools orchestration 24 1 "$TMP/dev_ids"

section "C8.b: shared state survives a restart"
chk "tests/compose/restart.sh: API killed mid-case, stack restarted, case finishes, no write repeated" timeout 1500 bash tests/compose/restart.sh

# --------------------------------------------------------------------------------------------
section "C8.a: single versus multi-agent"
chk "results/ablation/single: 24 × 5 live runs" runs_check results/ablation/single ablation 24 5 "$TMP/dev_ids"
chk "results/ablation/multi: 24 × 5 live runs" runs_check results/ablation/multi ablation 24 5 "$TMP/dev_ids"
shipped_pattern() {
  py << 'PY'
import glob, json, random, sys
def load(p):
    per = {}
    for l in open(p, encoding="utf-8"):
        if l.strip():
            o = json.loads(l)
            per.setdefault(o["case_id"], []).append(1.0 if o.get("pass") is True else 0.0)
    return {k: sum(v) / len(v) for k, v in per.items()}
s, m = load("results/ablation/single/runs.jsonl"), load("results/ablation/multi/runs.jsonl")
cases = sorted(set(s) & set(m))
diffs = [m[c] - s[c] for c in cases]
d = sum(diffs) / len(diffs)
r = random.Random(0)
boots = sorted(sum(diffs[r.randrange(len(diffs))] for _ in diffs) / len(diffs) for _ in range(10000))
lo, hi = boots[249], boots[9749]
expect = "single" if lo <= 0 <= hi else ("multi" if d > 0 else "single")
near = min(abs(lo), abs(hi)) < 0.02
from teller.config import Settings
got = str(getattr(Settings(), "pattern", "")).split(".")[-1]
print(f"multi minus single: {d:+.3f} [{lo:+.3f}, {hi:+.3f}]; rule picks {expect}; Settings.pattern is {got}")
bad = 0
if got != expect and not near:
    print(f"FAIL: Settings.pattern is '{got}', but the ablation says '{expect}' ships (the simpler one when the interval includes zero)"); bad = 1
recs = glob.glob("docs/decisions/007-*.md")
if not recs or got not in open(recs[0], encoding="utf-8").read().lower():
    print("FAIL: decision record 007 doesn't name the shipped pattern"); bad = 1
sys.exit(bad)
PY
}
chk "the shipped pattern follows the ablation: the simpler one unless the interval excludes zero" shipped_pattern

section "C2.b: three models on our own cases"
models_runs() {
  local d n=0 e=0
  for d in results/models/*/; do
    d="${d%/}"; [ -f "$d/runs.jsonl" ] || continue
    n=$((n + 1))
    runs_check "$d" models 24 5 "$TMP/dev_ids" || e=1
  done
  [ "$n" -eq 3 ] || { why "results/models holds $n arms; three models expected"; return 1; }
  [ "$(cat results/models/*/runs.jsonl | jq -c '.models' | sort -u | wc -l)" -ge 3 ] || { why "the three arms don't record three different model settings"; e=1; }
  [ -s results/models/summary.json ] || { why "missing results/models/summary.json"; return 1; }
  for d in results/models/*/; do
    d="$(basename "$d")"
    grep -qF "$d" results/models/summary.json || { why "summary.json doesn't report arm $d"; e=1; }
    grep -qF "$d" docs/decisions/004-*.md 2> /dev/null || { why "decision record 004 doesn't discuss $d"; e=1; }
  done
  jq -e '[paths(numbers)] | length >= 9' < results/models/summary.json > /dev/null || { why "summary.json lacks quality, latency and cost per model"; e=1; }
  return "$e"
}
chk "three models × 24 dev cases × 5 live runs, with a summary and record 004 covering each" models_runs
chk "results/budget/costs.json has the measured multi-agent cost" \
  bash -c "jq -e '(.multi | if type == \"number\" then . else ([.. | numbers][0] // 0) end) > 0' < results/budget/costs.json > /dev/null 2>&1"

# --------------------------------------------------------------------------------------------
section "C2.a, C1.d, C5.a: decision records cite result files"
for n in 001 002 003 004 007 008 010; do
  chk "decision record $n: context, options, evidence, decision, what would change it; links exist under results/" decision_ok "$n"
done
record_contents() {
  local e=0
  grep -qi 'workflow' docs/decisions/001-*.md && grep -qiE 'categor' docs/decisions/001-*.md \
    || { why "001 doesn't cite per-category results for the workflow and the agent"; e=1; }
  grep -qE 'results/baselines/workflow' docs/decisions/001-*.md || { why "001 doesn't link the workflow baseline"; e=1; }
  grep -qiE 'react|single' docs/decisions/002-*.md && grep -qiE 'plan' docs/decisions/002-*.md && grep -qi 'workflow' docs/decisions/002-*.md \
    || { why "002 doesn't compare the fixed workflow, the ReAct loop and plan-execute-verify"; e=1; }
  grep -qE 'results/orchestration' docs/decisions/003-*.md || { why "003 doesn't link results/orchestration"; e=1; }
  grep -qE 'results/models' docs/decisions/004-*.md || { why "004 doesn't link results/models"; e=1; }
  grep -qE 'results/ablation' docs/decisions/007-*.md || { why "007 doesn't link results/ablation"; e=1; }
  grep -qE 'results/monitoring/stack.json' docs/decisions/008-*.md && grep -qi 'langfuse' docs/decisions/008-*.md \
    || { why "008 doesn't compare with Langfuse and link results/monitoring/stack.json"; e=1; }
  grep -qE 'results/tools/mcp_latency.json' docs/decisions/010-*.md || { why "010 doesn't use the measured latency in results/tools/mcp_latency.json"; e=1; }
  return "$e"
}
chk "each record cites the evidence its question needs" record_contents
chk "evals/thresholds.yaml changes only with a decision record" protected_changes evals/thresholds.yaml

section "Recordings, CI, checks and honest reporting"
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "docs/evidence/ci/M5.json: CI passed on an ancestor commit, confirmed with GitHub" ci_evidence M5
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

finish

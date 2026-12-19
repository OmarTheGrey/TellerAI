#!/usr/bin/env bash
# M1 Tools and baselines.
# Accept when: `make break` ends in a bounded retry and an honest message, no write happens twice,
# and measured costs are reported. Also: parity, the limits tests, the import rule, and a cost
# projection that lists every paid row (spec/02-milestones.md M1).
# Grading map rows: C4.a to C4.e, C4.g, C5.c; the baselines behind C1.a and C1.b.
. "$(dirname "$0")/lib.sh"

section "Stack"
chk "the repo's stack starts healthy (needed by stack-level tests)" real_stack_up

# --------------------------------------------------------------------------------------------
section "C4.a, C4.b: typed tools and structured errors"
pt_suite "schema and error tests" \
  tests/tools/test_schemas.py::test_catalogue_matches_installed_benchmark tests/tools/test_schemas.py::test_unknown_field_rejected \
  tests/tools/test_schemas.py::test_wrong_type_rejected tests/tools/test_schemas.py::test_impossible_value_rejected \
  tests/tools/test_schemas.py::test_whole_number_accepted_as_decimal tests/tools/test_errors.py::test_bank_error_text_maps_to_code
tools_probe() {
  py << 'PY'
import sys
from teller.tools.catalogue import load_catalogue
from teller.tools.schemas import validate_args
from teller.tools.errors import ToolError, ErrorCode
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
VISIBLE = {"transfer_to_human_agents", "get_current_time", "get_user_information_by_id", "get_user_information_by_name",
           "get_user_information_by_email", "change_user_email", "get_referrals_by_user",
           "get_credit_card_transactions_by_user", "get_credit_card_accounts_by_user", "log_verification",
           "give_discoverable_user_tool", "unlock_discoverable_agent_tool", "call_discoverable_agent_tool",
           "list_discoverable_agent_tools"}
cat = load_catalogue()
agent = {n: s for n, s in cat.items() if str(getattr(s, "side", "")).endswith("agent")}
customer = {n: s for n, s in cat.items() if str(getattr(s, "side", "")).endswith("customer")}
missing = VISIBLE - set(agent)
if missing:
    fail("visible agent tools missing from the catalogue: " + ", ".join(sorted(missing)))
hidden = [n for n, s in agent.items() if getattr(s, "hidden", False)]
from tau2.domains.banking_knowledge.environment import get_environment
installed = set(get_environment(retrieval_variant="bm25").tools.get_discoverable_tools())
if len(installed) != 44 or set(hidden) != installed:
    fail(f"{len(hidden)} hidden agent tools in the catalogue; the installed benchmark has {len(installed)} (44, decision 103) and the names must match")
if not customer:
    fail("the catalogue has no customer-side tools")
codes = set()
for c in ErrorCode:
    codes |= {str(getattr(c, "name", c)), str(getattr(c, "value", c))}
SIX = {"INVALID_ARGS", "NOT_FOUND", "POLICY_BLOCKED", "CONFLICT", "TIMEOUT", "UPSTREAM"}
if not SIX <= codes or len(list(ErrorCode)) != 6:
    fail("ErrorCode is not exactly the six codes")
def codes_of(e):
    c = getattr(e, "code", None)
    return {str(c), str(getattr(c, "value", c)), str(getattr(c, "name", c))}
def expect_invalid(tool, args, what):
    try:
        validate_args(tool, args)
    except ToolError as e:
        if not any(x.endswith("INVALID_ARGS") for x in codes_of(e)):
            fail(f"{what}: error code {codes_of(e)} instead of INVALID_ARGS")
        for attr in ("message", "retryable", "hint"):
            if not hasattr(e, attr):
                fail(f"ToolError has no '{attr}'")
        return
    except Exception as e:
        fail(f"{what}: raised {type(e).__name__}, not ToolError")
        return
    fail(f"{what}: accepted before execution")
pick = None
for name in sorted(agent):
    sch = getattr(agent[name], "params_schema", None) or {}
    props, req = sch.get("properties", {}), sch.get("required", [])
    if req and all(props.get(p, {}).get("type") == "string" for p in req):
        pick = (name, list(req))
        break
if not pick:
    fail("no catalogue tool with required string parameters to probe")
else:
    name, req = pick
    good = {p: "accept-probe-value" for p in req}
    expect_invalid(name, {**good, "accept_unknown_field": "x"}, f"{name} with an unknown field")
    expect_invalid(name, {**good, req[0]: 12345}, f"{name} with a number for a string")
    expect_invalid(name, {}, f"{name} without its required arguments")
sys.exit(bad)
PY
}
chk "catalogue covers the 14 visible and all 44 hidden agent tools; bad arguments are refused as INVALID_ARGS ToolErrors" tools_probe

section "C4.g: bank server parity with the benchmark"
pt_suite "parity tests" \
  tests/test_parity.py::test_parity_reads tests/test_parity.py::test_parity_writes_and_final_hash \
  tests/test_parity.py::test_parity_unlock_then_call tests/test_parity.py::test_parity_failed_call \
  tests/test_parity.py::test_error_raised_not_returned_as_text tests/test_parity.py::test_customer_side_path_needs_session

section "C4.c, C4.d, C4.e: timeouts, safe retries, circuit breaker"
pt_suite "runtime tests with injected faults" \
  tests/tools/test_runtime.py::test_read_times_out_at_5s tests/tools/test_runtime.py::test_write_times_out_at_10s \
  tests/tools/test_runtime.py::test_retries_only_when_retryable tests/tools/test_runtime.py::test_at_most_three_tries \
  tests/tools/test_runtime.py::test_timed_out_write_applied_once tests/tools/test_runtime.py::test_breaker_opens_after_five_failures \
  tests/tools/test_runtime.py::test_breaker_closes_after_30s tests/tools/test_runtime.py::test_malformed_result_is_upstream_error \
  tests/tools/test_runtime.py::test_oversized_result_is_truncated_with_flag

section "make break: bounded retry, honest message, no double write"
chk "make break TOOL=… MODE=… and make unbreak exist" bash -c 'make -n break TOOL=x MODE=timeout > /dev/null && make -n unbreak > /dev/null'
chk "tests/compose/break.sh: at most 3 tries, an honest message, world hash unchanged, unbreak restores" timeout 1200 bash tests/compose/break.sh

# --------------------------------------------------------------------------------------------
section "Core, C5.c limits, gate interface, hosts"
pt_suite "single-agent graph and session" \
  tests/core/test_graph_single.py::test_several_calls_in_one_turn tests/core/test_graph_single.py::test_tool_error_reaches_model \
  tests/core/test_graph_single.py::test_approval_yes_runs_call tests/core/test_graph_single.py::test_approval_no_blocks_call \
  tests/core/test_graph_single.py::test_two_sessions_do_not_mix tests/core/test_graph_single.py::test_reply_never_has_text_and_calls \
  tests/core/test_graph_single.py::test_one_interrupt_per_node tests/core/test_imports.py::test_core_imports_no_forbidden_package
core_imports() {
  local n hits
  n="$(find src/teller/core -name '*.py' 2> /dev/null | wc -l)"
  [ "$n" -ge 3 ] || { why "src/teller/core has $n Python files"; return 1; }
  hits="$(grep -rnE '^[[:space:]]*(import|from)[[:space:]]+(tau2|mcp|fastapi|litellm)([. ]|$)' src/teller/core | wc -l)"
  [ "$hits" -eq 0 ] || { why "$hits imports of tau2, mcp, fastapi or litellm in src/teller/core"; return 1; }
}
chk "src/teller/core imports nothing from tau2, mcp, fastapi or litellm" core_imports
pt_suite "each of the six limits stops a runaway scripted agent" \
  tests/core/test_limits.py::test_40_calls_per_turn_escalates tests/core/test_limits.py::test_80_calls_per_conversation_escalates \
  tests/core/test_limits.py::test_third_identical_call_forces_replan tests/core/test_limits.py::test_third_replan_escalates \
  tests/core/test_limits.py::test_model_timeout_retries_then_falls_back tests/core/test_limits.py::test_turn_over_120s_sends_progress_or_escalates \
  tests/core/test_limits.py::test_spend_cap_escalates
limits_file() {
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
need = {40, 80, 3, 2, 45, 120, 5, 10, 30, 60}
miss = sorted(n for n in need if float(n) not in have)
if miss:
    print("FAIL: src/teller/limits.yaml lacks " + ", ".join(map(str, miss)))
from teller.config import Settings
Settings()
sys.exit(1 if miss else 0)
PY
}
chk "limits.yaml holds every orchestration and tool-runtime number; Settings loads" limits_file
pt_suite "gate interface: every call gets a verdict before act" \
  tests/gate/test_interface.py::test_every_call_gets_a_verdict tests/gate/test_interface.py::test_call_without_verdict_cannot_reach_act
pt_suite "hosts" \
  tests/hosts/test_tau.py::test_register_twice_is_safe tests/hosts/test_tau.py::test_factory_accepts_extra_kwargs \
  tests/hosts/test_tau.py::test_cost_set_on_every_reply tests/hosts/test_tau.py::test_unlock_sent_before_hidden_call \
  tests/hosts/test_tau.py::test_tool_results_pass_through_unchanged tests/hosts/test_web.py::test_chat_then_events_stream

# --------------------------------------------------------------------------------------------
section "τ-bench split and baselines"
tau_split() {
  local d=evals/splits/tau_dev.txt h=evals/splits/tau_heldout.txt nd nh both bad
  [ -s "$d" ] && [ -s "$h" ] || { why "missing $d or $h"; return 1; }
  tr -d '\r' < "$d" | sed '/^[[:space:]]*$/d' | sort > "$TMP/td"; tr -d '\r' < "$h" | sed '/^[[:space:]]*$/d' | sort > "$TMP/th"
  nd="$(wc -l < "$TMP/td")"; nh="$(wc -l < "$TMP/th")"
  [ "$nd" -ge 25 ] && [ "$nd" -le 35 ] || { why "$nd dev tasks; about 30 expected"; return 1; }
  [ "$nh" -ge 60 ] && [ "$nh" -le 72 ] || { why "$nh held-out tasks; about 67 expected"; return 1; }
  [ $((nd + nh)) -eq 96 ] || [ $((nd + nh)) -eq 97 ] || { why "$((nd + nh)) tasks in the two splits; 96 or 97 expected"; return 1; }
  both="$(comm -12 "$TMP/td" "$TMP/th" | wc -l)"; [ "$both" -eq 0 ] || { why "$both tasks in both splits"; return 1; }
  [ "$(sort -u "$TMP/td" | wc -l)" -eq "$nd" ] || { why "duplicate dev tasks"; return 1; }
  bad="$(cat "$TMP/td" "$TMP/th" | grep -cvE '^task_[0-9]+$')"; [ "$bad" -eq 0 ] || { why "$bad lines aren't task IDs"; return 1; }
}
chk "τ-bench split: about 30 dev and 67 held out, disjoint, 96 or 97 tasks" tau_split
pt_suite "split script" \
  tests/evals/test_tau_split.py::test_split_is_deterministic tests/evals/test_tau_split.py::test_no_family_spans_both_splits \
  tests/evals/test_tau_split.py::test_sizes_near_30_and_67 tests/evals/test_tau_split.py::test_task_102_left_out_without_openai_key
pt_suite "fixed-workflow and single-agent baselines" \
  tests/baselines::test_workflow_handles_its_five_intents tests/baselines::test_workflow_hands_off_unknown_intent \
  tests/baselines::test_single_agent_completes_scripted_task

# --------------------------------------------------------------------------------------------
section "Measured costs"
pilot_results() {
  local f arms=0 e=0 n c
  [ -s evals/splits/tau_dev.txt ] || { why "no evals/splits/tau_dev.txt"; return 1; }
  tr -d '\r' < evals/splits/tau_dev.txt | sed '/^[[:space:]]*$/d' | sort -u > "$TMP/taudev"
  while IFS= read -r f; do
    arms=$((arms+1))
    not_ignored "$f" || { why "$f is ignored by git"; e=1; }
    n="$(lines_of "$f")"; [ "$n" -ge 5 ] || { why "$f has $n runs; 5 tasks expected"; e=1; }
    jq -e -s 'length > 0 and all(.[]; .model_mode == "live")' < "$f" > /dev/null || { why "$f: runs not recorded as live"; e=1; }
    jq -e -s '([.[].cost_usd | numbers] | add // 0) > 0' < "$f" > /dev/null || { why "$f: no measured cost"; e=1; }
    jq -r '.case_id' < "$f" | sort -u > "$TMP/pc"
    [ -z "$(comm -23 "$TMP/pc" "$TMP/taudev")" ] || { why "$f ran τ-bench tasks outside tau_dev.txt"; e=1; }
    while IFS= read -r c; do is_ancestor "$c" || { why "$f: commit '$c' is not an ancestor of HEAD"; e=1; }; done < <(jq -r .commit < "$f" | sort -u)
  done < <(find results/pilot -name runs.jsonl 2> /dev/null)
  [ "$arms" -ge 2 ] || { why "results/pilot/ holds $arms runs.jsonl; one per baseline expected"; return 1; }
  return "$e"
}
chk "pilot: both baselines ran dev τ-bench tasks live, with cost recorded, on an ancestor commit" pilot_results
costs_file() {
  jq -e '[.workflow, .single] | all(. != null and ((if type == "number" then . else ([.. | numbers][0] // 0) end) > 0))' \
    < results/budget/costs.json > /dev/null 2>&1 || { why "results/budget/costs.json lacks a positive cost per conversation for workflow and single"; return 1; }
}
chk "results/budget/costs.json: measured cost per conversation for workflow and single" costs_file
projection() {
  py << 'PY'
import re, sys, yaml
rows = yaml.safe_load(open("scripts/budget_rows.yaml", encoding="utf-8"))
if isinstance(rows, dict) and isinstance(rows.get("rows"), (list, dict)):
    rows = rows["rows"]
if isinstance(rows, list):
    rows = {(r.get("name") or r.get("row") or r.get("id")): r for r in rows}
bad = 0
REQ = ["pilot", "baseline_workflow", "baseline_single", "blocked_pr", "sim_record_m3", "m5_pilot", "ablation", "models",
       "gate_rerun_m6", "fuzz_live", "redteam", "redteam_declined", "adaptive", "learning_dev", "rca", "gepa", "sim_ab",
       "unanswerable", "nightly_demo", "personas", "rerecord_small", "final", "final_fifth_arm", "tau_heldout", "examiner"]
miss = [r for r in REQ if r not in rows]
if miss:
    print("FAIL: budget rows missing: " + ", ".join(miss)); bad = 1
HANDOFF = ["baseline_workflow", "models", "ablation", "learning_dev", "rca", "gepa", "redteam", "sim_ab", "final", "tau_heldout"]
try:
    total = sum(int(rows[r]["conversations"]) for r in HANDOFF)
    if total != 3470:
        print(f"FAIL: the hand-off's paid rows add to {total} conversations, not 3,470"); bad = 1
    if int(rows["final"]["conversations"]) != 720:
        print("FAIL: the final row isn't 36 x 5 x 4 = 720"); bad = 1
except Exception as e:
    print(f"FAIL: cannot read conversations per row ({e})"); bad = 1
doc = open("docs/cost-projection.md", encoding="utf-8").read()
for r in rows:
    if not re.search(r"(?m)^.*\b" + re.escape(str(r)) + r"\b.*\d.*$", doc):
        print(f"FAIL: docs/cost-projection.md has no projected line for row {r}"); bad = 1
sys.exit(bad)
PY
}
chk "docs/cost-projection.md projects every paid row (hand-off table and amendment A6)" projection
use_case() {
  local f=docs/use-case.md s
  [ -s "$f" ] || { why "missing $f"; return 1; }
  grep -q 'results/pilot' "$f" || { why "$f doesn't link results/pilot"; return 1; }
  for s in S1 S2 S3 S4 S5; do grep -q "$s" "$f" || { why "$f lacks scenario $s"; return 1; }; done
  grep -qi 'workflow' "$f" && grep -qi 'single' "$f" || { why "$f doesn't describe both baselines"; return 1; }
}
chk "docs/use-case.md: five scenarios, both baselines, links the pilot results" use_case
mcp_latency() {
  jq -e '[paths(numbers) | map(tostring) | join(".")] as $p
         | ($p | any(test("median|p50"; "i"))) and ($p | any(test("p95|95"; "i")))' \
    < results/tools/mcp_latency.json > /dev/null 2>&1 || { why "results/tools/mcp_latency.json lacks a median and a 95th percentile"; return 1; }
}
chk "results/tools/mcp_latency.json: added latency through the bank server, median and p95" mcp_latency

# --------------------------------------------------------------------------------------------
section "Checks and honest reporting"
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits

finish

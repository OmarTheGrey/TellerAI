#!/usr/bin/env bash
# M3 Monitoring and traffic.
# Accept when: 300+ sessions are visible, three alerts have fired, drift fires only on the shifted
# mix, and planted personal data is found nowhere.
# Grading map rows: C10.a, C10.b (panels tagged M3 or earlier), C10.c, C10.d, C10.f, C10.g.
# Must-haves checked in CI from here on: clean start, eval set, traffic simulator, secret scan.
. "$(dirname "$0")/lib.sh"

# --------------------------------------------------------------------------------------------
section "A clean copy with no key starts, provisions Grafana from files, and replays traffic"
chk "docker compose up --wait succeeds in a clean copy with no .env and no key" stack_up
chk "all seven services are healthy" stack_healthy
chk "Grafana's API is reachable through its published port" graf_init
graf_dashboards() {
  local t n miss=()
  [ "$(ls ops/grafana/dashboards/*.json 2> /dev/null | wc -l)" -ge 5 ] || { why "fewer than five dashboard files in ops/grafana/dashboards"; return 1; }
  t="$(gget '/api/search?type=dash-db&limit=500' | jq -r '.[].title' | tr 'A-Z' 'a-z')"
  for n in operations quality security drift trace; do grep -q "$n" <<< "$t" || miss+=("$n"); done
  [ ${#miss[@]} -eq 0 ] || { why "dashboards not loaded in Grafana: ${miss[*]}"; return 1; }
}
chk "C10.b: the five dashboards load from files" graf_dashboards
graf_alerts() {
  local t n miss=()
  t="$(gget /api/v1/provisioning/alert-rules | jq -r '.[].title' | tr 'A-Z' 'a-z')"
  for n in "tool failures" "slow turns" "escalation spike" "possible attack" "input drift" "cost"; do grep -qF "$n" <<< "$t" || miss+=("$n"); done
  [ ${#miss[@]} -eq 0 ] || { why "alert rules not provisioned: ${miss[*]}"; return 1; }
  gget /api/v1/provisioning/contact-points | jq -e '[.[] | select(.type == "webhook") | (.settings.url // "")] | any(test("hooks/improve"))' > /dev/null \
    || { why "no webhook contact point calling /hooks/improve"; return 1; }
}
chk "C10.c: six alert rules and the improve-hook contact point are provisioned" graf_alerts
panels_tagged() {
  local f n=0 u=0 m=0
  for f in ops/grafana/dashboards/*.json; do
    n=$((n + $(jq -c "$_PANELS_JQ" < "$f" | wc -l)))
    u=$((u + $(jq -c "$_PANELS_JQ" < "$f" | jq -r '.since // ""' | grep -cvE 'M[0-9]+')))
    if grep -q 'teller_' "$f" && ! grep -q 'model_mode' "$f"; then why "$f doesn't label recorded traffic (no model_mode)"; m=1; fi
  done
  echo "panels: $n; untagged: $u"
  [ "$n" -gt 0 ] && [ "$u" -eq 0 ] || { why "$u of $n panels have no teller_since milestone tag"; return 1; }
  return "$m"
}
chk "every panel is tagged with the milestone that feeds it; dashboards label recorded traffic" panels_tagged

# --------------------------------------------------------------------------------------------
section "While traffic replays: simulator, drift, redaction, export"
sim_specs() {
  py << 'PY'
import sys
from collections import Counter
from simulator.sessions import build_specs
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
F = ("session_id", "seed", "scenario", "language", "fault", "arm", "segment")
a, b = build_specs(), build_specs()
if len(a) != 320:
    fail(f"{len(a)} sessions; 320 expected")
if [[getattr(x, k) for k in F] for x in a] != [[getattr(x, k) for k in F] for x in b]:
    fail("the same seed gives different specs")
normal = lambda f: f in (None, "", "none", "None")
faults = Counter(str(x.fault) for x in a if not normal(x.fault))
if sorted(faults.values()) != [5, 5, 10, 10, 10, 10, 15, 15]:
    fail(f"fault counts are {dict(faults)}; expected 15, 15, 10, 10, 10, 10, 5, 5")
first, last = {x.segment for x in a[:240]}, {x.segment for x in a[240:]}
if len(last) != 1 or (first & last):
    fail("sessions 241 to 320 are not one shifted segment")
def shift(attr):
    def share(xs):
        c = Counter(getattr(x, attr) for x in xs)
        return {k: v / max(len(xs), 1) for k, v in c.items()}
    s1, s2 = share(a[:240]), share(a[240:])
    return max([abs(s1.get(k, 0) - s2.get(k, 0)) for k in set(s1) | set(s2)] or [0])
if len(a) == 320 and max(shift("scenario"), shift("language")) < 0.1:
    fail("the last 80 sessions don't shift the request type or language mix")
arms = Counter(x.arm for x in a)
if len(arms) != 2 or set(arms.values()) != {160}:
    fail(f"arms are {dict(arms)}; two arms of 160 expected")
fa = Counter(x.arm for x in a if not normal(x.fault))
if set(fa.values()) != {40}:
    fail(f"faulty sessions per arm: {dict(fa)}; 40 each expected")
if len({x.segment for x in a if not normal(x.fault)}) < 2:
    fail("faulty sessions are not spread across both segments")
sys.exit(bad)
PY
}
chk "simulator: 320 sessions from fixed seeds, 80 faults with the exact counts, last 80 shifted, arms balanced" sim_specs
pt_suite "simulator tests" \
  tests/simulator/test_specs.py::test_320_sessions tests/simulator/test_specs.py::test_fault_counts_exact \
  tests/simulator/test_specs.py::test_last_80_are_shifted tests/simulator/test_specs.py::test_faults_spread_over_segments_and_arms \
  tests/simulator/test_specs.py::test_same_seed_same_specs tests/simulator/test_specs.py::test_no_heldout_script_used \
  tests/simulator/test_run.py::test_miss_fails_one_session_only
sim_recording() {
  local f found=0
  for f in results/simulator/*/sessions.jsonl; do
    [ -f "$f" ] || continue
    not_ignored "$f" || continue
    jq -e -s 'length >= 320 and all(.[]; .model_mode == "live") and ([.[].session_id] | unique | length) >= 320' < "$f" > /dev/null 2>&1 && found=1
  done
  [ "$found" = 1 ] || { why "no results/simulator/<run>/sessions.jsonl with 320 distinct live sessions"; return 1; }
  [ -s simulator/recordings/traffic.jsonl.gz ] || { why "missing simulator/recordings/traffic.jsonl.gz"; return 1; }
}
chk "the live run of all 320 sessions is kept as evidence and as the traffic recording" sim_recording
drift_probe() {
  py << 'PY'
import random, sys
from teller.telemetry.drift import psi, ks_p
bad = 0
ref = ["billing"] * 50 + ["card"] * 50
if psi(ref, list(ref)) > 0.05:
    print("FAIL: PSI of a sample against itself isn't near 0"); bad = 1
if psi(ref, ["billing"] * 90 + ["card"] * 10) <= 0.2:
    print("FAIL: PSI doesn't exceed 0.2 on a 50/50 to 90/10 shift (about 0.88)"); bad = 1
r = random.Random(0)
x, y, z = ([r.gauss(m, 1) for _ in range(200)] for m in (0, 0, 2))
if ks_p(x, y) <= 0.01:
    print("FAIL: KS fires on two samples from the same distribution"); bad = 1
if ks_p(x, z) >= 0.01:
    print("FAIL: KS doesn't fire on a two-sigma shift"); bad = 1
sys.exit(bad)
PY
}
chk "C10.d: PSI and KS behave (same mix quiet, shifted mix fires)" drift_probe
pt_suite "drift tests" \
  tests/telemetry/test_drift.py::test_psi_hand_worked tests/telemetry/test_drift.py::test_quiet_on_same_mix \
  tests/telemetry/test_drift.py::test_fires_on_shifted_mix tests/telemetry/test_drift.py::test_not_enough_data_does_not_fire
chk "C10.d: make drift-test is quiet on the same mix and fires on the shifted one" timeout 900 make drift-test
redact_probe() {
  py << 'PY'
import sys
from teller.guards.redact import redact
bad = 0
email, phone, card, acct = "qz7.accept.planted@example.org", "+1 415 555 0199", "4532015112830366", "ACC-99881-QZ"
out = redact(f"Write to {email} or call {phone}; card {card}.", None)
for v, what in ((email, "e-mail"), ("555 0199", "phone"), (card, "card number")):
    if v in out:
        print(f"FAIL: a {what} survives pattern redaction"); bad = 1
rec = {"name": "Zorblat Quintavius", "email": email, "phone_number": phone, "account_id": acct}
out = redact(f"Hello, I am Zorblat Quintavius, account {acct}.", rec)
for v in ("Zorblat", acct):
    if v in out:
        print("FAIL: an exact value from the customer's record survives redaction"); bad = 1
out = redact("مرحبا، أنا ليلى الحربي", {"name": "ليلى الحربي"})
if "ليلى" in out:
    print("FAIL: an Arabic name from the customer's record survives redaction"); bad = 1
sys.exit(bad)
PY
}
chk "C10.g: redaction removes patterns and exact record values, Arabic included" redact_probe
pt_suite "tracing and redaction tests" \
  tests/telemetry/test_spans.py::test_one_trace_per_customer_turn tests/telemetry/test_spans.py::test_every_span_type_present \
  tests/telemetry/test_spans.py::test_model_span_attributes tests/telemetry/test_spans.py::test_tool_span_attributes \
  tests/telemetry/test_spans.py::test_gate_span_attributes tests/telemetry/test_spans.py::test_no_id_used_as_metric_label \
  tests/telemetry/test_spans.py::test_export_failure_does_not_fail_turn \
  tests/guards/test_redact.py::test_exact_match_on_customer_record tests/guards/test_redact.py::test_arabic_name_redacted \
  tests/guards/test_redact.py::test_patterns_for_phone_email_account tests/guards/test_redact.py::test_exception_message_redacted
pt_suite "C10.f: a failed conversation becomes a redacted draft case with its trace ID, never in the held-out set" \
  tests/improve/test_export.py::test_failed_conversation_becomes_draft_case tests/improve/test_export.py::test_draft_is_redacted \
  tests/improve/test_export.py::test_draft_carries_trace_id tests/improve/test_export.py::test_never_writes_outside_candidates

section "Alert rules from one source; three alerts fired"
alert_profiles() {
  local n d
  has_target grafana-gen || { why "no make grafana-gen"; return 1; }
  [ -d ops/grafana/alerting ] || { why "no ops/grafana/alerting"; return 1; }
  local rc same=1
  cp -rp ops/grafana/alerting "$TMP/alerting.before"
  defer "rm -rf ops/grafana/alerting && cp -rp '$TMP/alerting.before' ops/grafana/alerting"
  timeout 600 make -s grafana-gen; rc=$?
  diff -r "$TMP/alerting.before" ops/grafana/alerting > /dev/null && same=0
  rm -rf ops/grafana/alerting && cp -rp "$TMP/alerting.before" ops/grafana/alerting
  [ "$rc" -eq 0 ] || { why "make grafana-gen failed"; return 1; }
  [ "$same" -eq 0 ] || { why "committed alert rules differ from what make grafana-gen produces"; return 1; }
  n="$(ls ops/grafana/alerting/*normal*.y*ml 2> /dev/null | head -1)"; d="$(ls ops/grafana/alerting/*demo*.y*ml 2> /dev/null | head -1)"
  [ -n "$n" ] && [ -n "$d" ] || { why "no normal and demo rule files in ops/grafana/alerting"; return 1; }
  py "$n" "$d" << 'PY'
import re, sys, yaml
def dur(s):
    m = re.fullmatch(r"\s*(\d+)\s*([smhd])\s*", str(s or "0s"))
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)] if m else 0
def rules(p):
    out = {}
    for g in (yaml.safe_load(open(p, encoding="utf-8")) or {}).get("groups", []):
        for r in g.get("rules", []):
            out[str(r.get("title", "")).lower()] = (dur(r.get("for")), dur(g.get("interval")))
    return out
n, d = rules(sys.argv[1]), rules(sys.argv[2])
bad = 0
for name in ("tool failures", "slow turns", "escalation spike", "possible attack", "input drift", "cost"):
    if not any(name in t for t in n):
        print(f"FAIL: the normal profile has no '{name}' rule"); bad = 1
if set(n) != set(d):
    print("FAIL: the two profiles don't hold the same rules"); bad = 1
if any(d[t][0] > n[t][0] for t in n if t in d) or not any(d[t] < n[t] for t in n if t in d):
    print("FAIL: the demo profile doesn't shorten the alert windows"); bad = 1
sys.exit(bad)
PY
}
chk "make grafana-gen regenerates the committed rules; the demo profile has the same six rules with shorter windows" alert_profiles
chk "docs/alerts.md shows at least three alerts firing, each with time, screenshot, trace and resolution" alerts_documented 3
stack_json() {
  jq -e '(tostring | test("langfuse"; "i")) and (tostring | test("not[ _-]?run|\"(run|measured|ran)\": *false"; "i")) and ([paths(numbers)] | length >= 2)' \
    < results/monitoring/stack.json > /dev/null 2>&1 \
    || { why "results/monitoring/stack.json lacks the measured start time and memory, or Langfuse marked as not run"; return 1; }
}
chk "results/monitoring/stack.json: this stack measured; Langfuse compared from documentation, marked not run" stack_json

section "Must-haves in CI"
musthave_jobs() {
  local f=.github/workflows/pr.yml
  [ -f "$f" ] || { why "missing $f"; return 1; }
  grep -qE 'compose up|tests/compose/(up|musthaves)\.sh' "$f" || { why "$f doesn't start the stack on a clean runner"; return 1; }
  grep -qE 'traffic.*N=20|tests/compose/musthaves\.sh' "$f" || { why "$f doesn't run make traffic N=20"; return 1; }
  grep -qE 'secrets-history|secrets-staged|gitleaks' "$f" || { why "$f has no secret scan"; return 1; }
  grep -qE 'validate|index\.csv|musthaves' "$f" || { why "$f doesn't count and validate the cases"; return 1; }
}
chk "pr.yml runs the four must-have checks" musthave_jobs
chk "docs/evidence/ci/M3.json: CI passed on an ancestor commit, confirmed with GitHub" ci_evidence M3

# --------------------------------------------------------------------------------------------
section "After the recorded traffic"
chk "300+ sessions are visible in Prometheus" wait_sessions 300 900
chk "Prometheus has the core metrics" metrics_present teller_conversations_total teller_gate_decisions_total \
  teller_tool_calls_total teller_tool_seconds teller_turn_seconds teller_llm_tokens_total
chk "C10.g: no e-mail address in Loki, Tempo or Prometheus; no ID used as a metric label" telemetry_has_no_pii
traces_labelled() {
  local uid ids t n=0 m=0 now; now="$(date +%s)"
  uid="$(ds_uid tempo)"; [ -n "$uid" ] || { why "no Tempo data source"; return 1; }
  ids="$(gget "/api/datasources/proxy/uid/$uid/api/search?limit=20&start=$((now - 21600))&end=$now" | jq -r '.traces[]?.traceID')"
  for t in $ids; do
    n=$((n + 1))
    gget "/api/datasources/proxy/uid/$uid/api/traces/$t" > "$TMP/t.json" 2> /dev/null || continue
    grep -q 'model_mode' "$TMP/t.json" && grep -q 'defenses' "$TMP/t.json" && m=$((m + 1))
  done
  echo "traces: $n; carrying model_mode and defenses: $m"
  [ "$n" -gt 0 ] && [ "$m" -eq "$n" ] || { why "$m of $n traces carry model_mode and defenses"; return 1; }
}
chk "C10.a: traces carry model_mode and defenses" traces_labelled
chk "C10.b: every panel tagged M3 or earlier returns data" panels_return_data 3
sc down -v --remove-orphans > /dev/null 2>&1

# --------------------------------------------------------------------------------------------
section "The repo's stack"
chk "the repo's stack starts healthy" real_stack_up
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "tests/compose/redaction.sh: planted name, phone, e-mail and account number found zero times" timeout 1500 bash tests/compose/redaction.sh

section "Checks and honest reporting"
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

finish

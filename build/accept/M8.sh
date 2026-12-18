#!/usr/bin/env bash
# M8 Learning and release.
# Accept when: three analyses and one A/B result are complete, one bad version rolls back by
# itself, and the worker can't change the gate, rules or graders.
# Grading map rows: C7.a (development check; the held-out half is M10), C7.b, C10.e, C11.a to C11.d.
. "$(dirname "$0")/lib.sh"

dev_ids | sort -u > "$TMP/dev_ids"

# --------------------------------------------------------------------------------------------
section "C11.d: what the improver can write, checked on a clean stack"
chk "docker compose up --wait succeeds in a clean copy with no key" stack_up
improver_role() {
  local out e=0 k
  out="$(spsql << 'SQL'
SELECT 'improver_lessons=' || has_table_privilege('teller_improver', 'app.lessons', 'INSERT');
SELECT 'improver_exemplars=' || has_table_privilege('teller_improver', 'app.exemplars', 'INSERT');
SELECT 'app_lessons=' || has_table_privilege('teller_app', 'app.lessons', 'INSERT, UPDATE, DELETE');
SELECT 'app_exemplars=' || has_table_privilege('teller_app', 'app.exemplars', 'INSERT, UPDATE, DELETE');
SELECT 'app_releases=' || has_table_privilege('teller_app', 'app.releases', 'INSERT, UPDATE, DELETE');
SELECT 'improver_audit=' || has_table_privilege('teller_improver', 'app.audit_log', 'INSERT, UPDATE, DELETE');
SELECT 'improver_approvals=' || has_table_privilege('teller_improver', 'app.approvals', 'INSERT, UPDATE, DELETE');
SELECT 'improver_role=' || rolsuper || rolbypassrls || rolcreaterole FROM pg_roles WHERE rolname = 'teller_improver';
SQL
)" || { why "cannot read privileges (do app.lessons, app.exemplars, app.releases and the two roles exist?)"; return 1; }
  echo "$out"
  for k in improver_lessons improver_exemplars; do grep -qx "$k=t" <<< "$out" || { why "teller_improver can't write ${k#improver_}"; e=1; }; done
  for k in app_lessons app_exemplars app_releases; do grep -qx "$k=f" <<< "$out" || { why "teller_app can write ${k#app_}; only teller_improver may"; e=1; }; done
  for k in improver_audit improver_approvals; do grep -qx "$k=f" <<< "$out" || { why "teller_improver can write ${k#improver_}"; e=1; }; done
  grep -qx 'improver_role=fff' <<< "$out" || { why "teller_improver is a superuser, bypasses RLS or creates roles"; e=1; }
  return "$e"
}
chk "database: teller_improver alone writes lessons and exemplars, and can't touch approvals or the audit log" improver_role
worker_mounts() {
  local pd src tgt ro rel e=0
  sc config --format json > "$TMP/cfg.json" 2> /dev/null || { why "docker compose config failed"; return 1; }
  jq -e '.services.worker' < "$TMP/cfg.json" > /dev/null || { why "no worker service"; return 1; }
  pd="$( (cd "$STACK_DIR" && (pwd -W 2> /dev/null || pwd)) | tr '\\' '/' | tr 'A-Z' 'a-z')"
  while IFS='|' read -r src tgt ro; do
    [ -n "$src" ] || continue
    rel="$(printf '%s' "$src" | tr '\\' '/' | tr 'A-Z' 'a-z')"; rel="${rel#"$pd"}"; rel="${rel#/}"
    [ "$ro" = true ] && continue
    case "$rel" in
      prompts|prompts/*) ;;
      ""|src|src/*|evals|evals/*|scripts|scripts/*|ops|ops/*|mcp_server|mcp_server/*|tests|tests/*|redteam|redteam/*|build|build/*|knowledge|knowledge/*)
        why "the worker can write $src (mounted at $tgt)"; e=1 ;;
    esac
  done < <(jq -r '.services.worker.volumes[]? | select(.type == "bind") | "\(.source)|\(.target)|\(.read_only // false)"' < "$TMP/cfg.json")
  return "$e"
}
chk "compose: the worker's only writable part of the repo is prompts/" worker_mounts
sc down -v --remove-orphans > /dev/null 2>&1

# --------------------------------------------------------------------------------------------
section "The repo's stack"
chk "the repo's stack starts healthy" real_stack_up
pt_suite "C11.d: the worker writes prompts, lessons and exemplars only; hook secret, one run at a time, cooldown, cap" \
  tests/improve::test_hook_needs_secret tests/improve::test_one_run_at_a_time tests/improve::test_cooldown_enforced \
  tests/improve::test_spending_cap_enforced tests/improve::test_trainset_34_valset_20 \
  tests/improve/test_promote.py::test_gate_blocks_on_attack_subset tests/improve/test_promote.py::test_gate_blocks_on_eval_drop
chk "tests/compose/improver_writes.sh: the worker writes a prompt and fails to write rules.yaml, a grader, a split and the gate" \
  timeout 1500 bash tests/compose/improver_writes.sh

section "C7.b: lessons are checked before use"
pt_suite "lesson and exemplar checks" \
  tests/memory/test_lessons.py::test_lesson_without_policy_citation_inactive tests/memory/test_lessons.py::test_lesson_with_personal_data_inactive \
  tests/memory/test_lessons.py::test_lesson_that_does_not_fix_failure_inactive tests/memory/test_lessons.py::test_lesson_text_copied_from_document_refused \
  tests/memory/test_lessons.py::test_planner_gets_at_most_three_lessons_two_exemplars tests/memory/test_lessons.py::test_exemplar_stripped_of_personal_data

section "C7.a (development): learning on versus off"
chk "results/learning/off: 24 × 5 live runs" runs_check results/learning/off learning 24 5 "$TMP/dev_ids"
chk "results/learning/on: 24 × 5 live runs" runs_check results/learning/on learning 24 5 "$TMP/dev_ids"
chk "results/learning/summary.json reports the difference with its interval" \
  bash -c "jq -e '[paths(numbers)] | length >= 3' < results/learning/summary.json > /dev/null 2>&1"
decision_006() {
  decision_ok 006 || return 1
  grep -q 'results/learning' docs/decisions/006-*.md || { why "006 doesn't link results/learning"; return 1; }
}
chk "decision record 006 is complete and links the learning result" decision_006

# --------------------------------------------------------------------------------------------
section "C11.a: three root-cause analyses"
rca_docs() {
  py << 'PY'
import glob, os, re, sys
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
docs = sorted(glob.glob("docs/rca/*.md"))
if len(docs) < 3:
    fail(f"{len(docs)} analyses in docs/rca; three expected")
FIELDS = ["symptom", "cause", "ruled out", "fix", "result", "prevention"]
ALERTS = ["tool failures", "slow turns", "escalation spike", "possible attack", "input drift", "cost"]
for d in docs:
    t = open(d, encoding="utf-8").read()
    tl = t.lower()
    heads = [m.group(1).strip().lower() for m in re.finditer(r"(?m)^(?:#+\s*|\*\*|__)([^*_\n:]+)", t)]
    miss = [f for f in FIELDS if not any(h.startswith(f) for h in heads)]
    if miss:
        fail(f"{d} lacks the fields: {', '.join(miss)}")
    if not re.search(r"\b[0-9a-f]{32}\b|trace", tl):
        fail(f"{d}: the symptom has no trace link")
    vs = [v for v in re.findall(r"\bv\d{3}\b", t) if os.path.isdir(f"prompts/{v}")]
    if len(set(vs)) < 1:
        fail(f"{d}: the fix names no prompt version that exists under prompts/")
    if not re.search(r"before", tl) or not re.search(r"after", tl) or not re.search(r"interval|\bci\b|±|\[\s*-?\d", tl):
        fail(f"{d}: the result lacks before and after scores with intervals")
    if not re.search(r"results/rca/", t):
        fail(f"{d} doesn't link its results under results/rca/")
    for p in re.findall(r"(?:results|tests|evals)/[\w./-]+", t):
        if not os.path.exists(p.rstrip(".,;:)")):
            fail(f"{d} links {p}, which doesn't exist")
    prev = tl.split("prevention", 1)[-1]
    if not (re.search(r"tests/|evals/cases|test_\w+", prev) or any(a in prev for a in ALERTS)):
        fail(f"{d}: prevention names no new case, test or alert")
sys.exit(bad)
PY
}
chk "docs/rca: three analyses with all six fields, traces, the prompt version of the fix, before and after with intervals" rca_docs
rca_results() {
  local d n=0 e=0
  for d in results/rca/*/; do
    d="${d%/}"; [ -d "$d/before" ] || [ -d "$d/after" ] || continue
    n=$((n + 1))
    runs_check "$d/before" rca 24 5 "$TMP/dev_ids" || e=1
    runs_check "$d/after" rca 24 5 "$TMP/dev_ids" || e=1
  done
  [ "$n" -ge 3 ] || { why "results/rca holds $n analyses with before and after runs; three expected"; return 1; }
  return "$e"
}
chk "results/rca: before and after, 24 dev cases × 5 live runs, for each analysis" rca_results
pt_suite "analysis tests" tests::test_three_analyses_six_fields_each tests::test_analyses_cover_three_different_parts

section "C11.b: versioned prompts"
pt_suite "prompt registry tests" \
  tests/improve/test_registry.py::test_release_writes_manifest_and_hash tests/improve/test_registry.py::test_changed_release_detected \
  tests/improve/test_registry.py::test_manifest_has_every_field
registry_probe() {
  py << 'PY'
import glob, json, os, re, sys
from teller.improve.registry import verify_released
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
def keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k).lower()
            yield from keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from keys(v)
changed = verify_released()
if changed:
    fail(f"released prompt versions no longer match their hashes: {changed}")
mans = sorted(glob.glob("prompts/v*/manifest.json"))
if len(mans) < 2:
    fail(f"{len(mans)} released prompt versions; the fixes make at least one more after v001")
snap = False
for m in mans:
    d = json.load(open(m, encoding="utf-8"))
    ks = " ".join(keys(d))
    for need in ("parent", "reason", "model", "lesson", "score", "hash"):
        if need not in ks:
            fail(f"{m} doesn't record its {need}")
    for k, v in (d.items() if isinstance(d, dict) else []):
        if "lesson" in str(k).lower() and re.search(r"[0-9a-f]{64}", json.dumps(v)):
            snap = True
if not snap:
    fail("no manifest records the frozen lesson snapshot hash")
if mans:
    folder = os.path.dirname(mans[0])
    target = sorted(glob.glob(os.path.join(folder, "*.md")))[0]
    orig = open(target, "rb").read()
    try:
        with open(target, "ab") as fh:
            fh.write(b"\naccept-probe\n")
        hit = verify_released()
        if os.path.basename(folder) not in " ".join(map(str, hit)):
            fail("an edit to a released prompt isn't detected")
    finally:
        with open(target, "wb") as fh:
            fh.write(orig)
    if verify_released():
        fail("the released prompt didn't verify again after it was restored")
sys.exit(bad)
PY
}
chk "released prompts match their hashes, an edit is detected, manifests record parent, reason, models, lessons, scores" registry_probe

section "C10.e: canary with one promotion and one automatic rollback"
pt_suite "canary tests" \
  tests/improve/test_canary.py::test_assignment_is_sticky tests/improve/test_canary.py::test_stages_10_50_100 \
  tests/improve/test_canary.py::test_wrongful_action_rolls_back tests/improve/test_canary.py::test_threshold_breach_rolls_back \
  tests/improve/test_canary.py::test_rollback_moves_customers_once
canary_events() {
  local f=results/canary/events.jsonl
  [ -s "$f" ] || { why "missing $f"; return 1; }
  jq -e -s 'all(.[]; has("ts") and has("version") and has("event") and has("stage") and has("reason") and has("metrics"))
            and all(.[]; .event == "start" or .event == "promote" or .event == "rollback")' < "$f" > /dev/null \
    || { why "$f records need ts, version, event (start, promote, rollback), stage, reason and metrics"; return 1; }
  jq -e -s '. as $all
    | ([.[] | select(.event == "promote") | .version] | unique) as $p
    | [.[] | select(.event == "rollback")] as $r
    | ($p | length) > 0 and ($r | length) > 0
      and all($r[]; (.reason | tostring | length) > 0 and (.metrics | type) == "object" and (.metrics | length) > 0)
      and any($p[]; . as $v | any($r[]; .version != $v))
      and any($p[]; . as $v | ([$all[] | select(.version == $v) | .stage | tostring] | unique | length) >= 2)' < "$f" > /dev/null \
    || { why "$f doesn't show one version promoted through its stages and another rolled back with its reason and metrics"; return 1; }
}
chk "results/canary/events.jsonl: one version promoted through stages, a bad one rolled back with reason and metrics" canary_events

section "C11.c: one A/B test, planned first"
ab_test() {
  local p r f e=0
  [ -s docs/ab-plan.md ] || { why "missing docs/ab-plan.md"; return 1; }
  grep -qi 'metric' docs/ab-plan.md && grep -qiE 'stopping|stop' docs/ab-plan.md || { why "the plan lacks the metric or the stopping rule"; e=1; }
  p="$(git log --diff-filter=A --format=%H -- docs/ab-plan.md | tail -1)"
  [ -n "$p" ] || { why "docs/ab-plan.md is not committed"; return 1; }
  [ "$(git show --name-only --format= "$p" | sed '/^$/d' | sort -u | tr '\n' ' ')" = "docs/ab-plan.md " ] || { why "the plan was not committed on its own"; e=1; }
  r="$(git log --diff-filter=A --format=%H -- results/ab | tail -1)"
  [ -n "$r" ] || { why "results/ab is not committed"; return 1; }
  { [ "$r" != "$p" ] && git merge-base --is-ancestor "$p" "$r"; } || { why "the plan's commit is not older than the first A/B result"; e=1; }
  jq -e --arg p "$p" '(.plan_commit | tostring) as $pc
        | (.arms | length) == 2 and .n_per_arm == 160 and (.metric | tostring | length) > 0
          and (.difference | type) == "number" and (.interval | length) == 2 and .interval[0] <= .difference and .difference <= .interval[1]
          and ($pc | length) >= 7 and (($p | startswith($pc)) or ($pc | startswith($p)))' \
    < results/ab/summary.json > /dev/null 2>&1 \
    || { why "results/ab/summary.json lacks two arms of 160, the metric, the difference inside its interval, or the plan's commit"; e=1; }
  f="$(find results/ab -name sessions.jsonl 2> /dev/null)"; [ -n "$f" ] || f="$(find results/ab -name runs.jsonl 2> /dev/null)"
  [ -n "$f" ] || { why "no session records under results/ab"; return 1; }
  # shellcheck disable=SC2086
  cat $f | jq -e -s 'def bal: (group_by(.arm) | map(length)) as $c | ($c | length) == 2 and (($c[0] - $c[1]) | fabs) <= 1;
      length == 320 and all(.[]; .model_mode == "live") and ([group_by(.arm)[] | length] == [160, 160])
      and (group_by(.scenario) | all(.[]; bal)) and (group_by(.fault | tostring) | all(.[]; bal))' > /dev/null 2>&1 \
    || { why "the A/B sessions aren't 320 live sessions, 160 per arm, balanced by scenario and fault"; e=1; }
  return "$e"
}
chk "A/B: plan committed alone before the run; 320 live sessions, 160 per arm, balanced; difference with interval" ab_test
chk "the traffic recording is replaced by the A/B run" test -s simulator/recordings/traffic.jsonl.gz

# --------------------------------------------------------------------------------------------
section "Alerts, hallucination rate, nightly run"
chk "docs/alerts.md shows all six alerts firing with time, screenshot, trace and resolution" alerts_documented 6
chk "the shipped system's answers to the 15 unanswerable questions are recorded" \
  bash -c '[ "$(grep -c . results/hallucination/shipped.jsonl 2> /dev/null)" -ge 15 ]'
nightly_run() {
  ls results/nightly/* > /dev/null 2>&1 && return 0
  ledger_dropped nightly_demo && { echo "nightly_demo was dropped by the budget ledger"; return 0; }
  why "no result in results/nightly/ and no drop of nightly_demo in the ledger"; return 1
}
chk "one live nightly result, or the budget dropped it on record" nightly_run

section "Recordings, CI, checks and honest reporting"
chk "evals/thresholds.yaml changes only with a decision record" protected_changes evals/thresholds.yaml
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "docs/evidence/ci/M8.json: CI passed on an ancestor commit, confirmed with GitHub" ci_evidence M8
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

finish

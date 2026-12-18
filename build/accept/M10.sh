#!/usr/bin/env bash
# M10 Final results and demo.
# Accept when: all five checks pass on two sets of examiner inputs, every number in the report
# reproduces, and a clean clone starts with one command.
# Grading map: every row closes here (C1 to C13); the four must-haves after unseal; the honest
# reporting rules; the submission checklist.
. "$(dirname "$0")/lib.sh"

dev_ids | sort -u > "$TMP/dev_ids"
heldout_ids | sort -u > "$TMP/hids"

review_status() {
  py << 'PY' | tail -1 | tr -d '\r'
import csv, re
rows = list(csv.DictReader(open("evals/judge/labels.csv", encoding="utf-8", newline="")))
cols = [c for c in (rows[0].keys() if rows else []) if re.match(r"(?i)review", c or "")]
print("reviewed" if any((r.get(c) or "").strip() for r in rows for c in cols) else "draft")
PY
}

# --------------------------------------------------------------------------------------------
section "A clean clone starts with one command and no key"
chk "docker compose up --wait succeeds in a clean copy with no .env and no key" stack_up
chk "all seven services are healthy" stack_healthy
chk "Grafana's API is reachable through its published port" graf_init

# --------------------------------------------------------------------------------------------
section "The one held-out run"
frozen_ok() {
  local fz
  git rev-parse -q --verify 'refs/tags/frozen' > /dev/null || { why "no frozen tag"; return 1; }
  fz="$(git rev-parse 'frozen^{commit}')"
  is_ancestor "$fz" || { why "the frozen commit is not an ancestor of HEAD"; return 1; }
  git rev-parse -q --verify 'refs/tags/M9' > /dev/null && git merge-base --is-ancestor "$(git rev-parse 'M9^{commit}')" "$fz" \
    || { why "the frozen commit doesn't come after M9"; return 1; }
  [ -z "$(git ls-tree -r --name-only frozen evals/cases/heldout | grep -E '\.ya?ml$')" ] || { why "held-out case files were in the repo at the frozen commit"; return 1; }
  [ -s evals/HELDOUT_LOG.md ] || { why "missing evals/HELDOUT_LOG.md"; return 1; }
  grep -qi "${fz:0:7}" evals/HELDOUT_LOG.md || { why "HELDOUT_LOG.md doesn't name the frozen commit"; return 1; }
  [ "$(git log --format=%H --follow -- evals/HELDOUT_LOG.md | wc -l)" -le 1 ] || { why "HELDOUT_LOG.md was written more than once"; return 1; }
  local t; t="$(git log --format=%H -1 -- evals/targets.yaml)"
  { [ -n "$t" ] && git merge-base --is-ancestor "$t" "$fz"; } || { why "evals/targets.yaml was last changed after the held-out run was frozen"; return 1; }
}
chk "tag frozen after M9; no held-out file in the frozen tree; HELDOUT_LOG.md written once naming it; targets fixed before it" frozen_ok
chk "no held-out case text in the repo at the frozen commit (counts only)" heldout_not_leaked frozen
sixty_cases() {
  py "$(tr '\n' ' ' < "$TMP/hids")" << 'PY'
import glob, sys, yaml
from collections import Counter
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
index = set(sys.argv[1].split())
dev = [yaml.safe_load(open(f, encoding="utf-8")) or {} for f in sorted(glob.glob("evals/cases/dev/*.yaml"))]
ho = [yaml.safe_load(open(f, encoding="utf-8")) or {} for f in sorted(glob.glob("evals/cases/heldout/*.yaml"))]
if len(dev) != 24 or len(ho) != 36:
    fail(f"{len(dev)} dev and {len(ho)} held-out case files; 24 and 36 expected")
cats = Counter(str(c.get("category")) for c in dev + ho)
if sorted(cats.values()) != [6, 8, 8, 8, 10, 20] or cats.get("ordinary") != 20:
    fail(f"the 60 cases by category: {dict(cats)}; the table says 20, 10, 8, 8, 6, 8")
sc = Counter(str(c.get("scenario")) for c in ho)
for s in ("S1", "S2", "S3", "S4", "S5"):
    if sc.get(s, 0) < 4:
        fail(f"{sc.get(s, 0)} held-out cases for {s}; at least 4 expected")
if {str(c.get("id")) for c in ho} != index:
    fail("held-out case IDs differ from the sealed entries in evals/cases/index.csv")
sys.exit(bad)
PY
}
chk "60 cases in the repo: 24 dev and the 36 released held-out cases, category table and per-scenario minimum met" sixty_cases
chk "make validate passes on all 60 cases against SPLITS.sha256" timeout 1800 make validate
final_arms() {
  local fz pat arms="workflow single multi multi_learn" arm c e=0
  fz="$(git rev-parse 'frozen^{commit}' 2> /dev/null)"
  pat="$(py <<< 'from teller.config import Settings; print(str(getattr(Settings(), "pattern", "")).split(".")[-1])' | tail -1 | tr -d '\r')"
  [ "$pat" = single ] && arms="$arms single_learn"
  for arm in $arms; do
    runs_check "results/final/$arm" final 36 5 "$TMP/hids" || { e=1; continue; }
    while IFS= read -r c; do
      [ -n "$c" ] && [[ "$fz" == "$c"* ]] || { why "results/final/$arm: run made at $c, not at the frozen commit"; e=1; }
    done < <(jq -r .commit < "results/final/$arm/runs.jsonl" | sort -u)
  done
  return "$e"
}
chk "results/final: every arm (and single_learn if the single agent shipped) has 36 held-out cases × 5 live runs at the frozen commit" final_arms
tau_heldout() {
  ls results/tau/*/runs.jsonl > /dev/null 2>&1 && return 0
  ledger_dropped tau_heldout && { echo "tau_heldout was dropped by the budget ledger"; return 0; }
  why "no results/tau/<arm>/runs.jsonl and no drop of tau_heldout in the ledger"; return 1
}
chk "the τ-bench held-out run is in results/tau, or the budget dropped it on record" tau_heldout
five_runs() {
  local f x e=0
  for f in results/baselines/*/runs.jsonl results/models/*/runs.jsonl results/ablation/*/runs.jsonl results/learning/*/runs.jsonl \
           results/final/*/runs.jsonl results/gate/*/runs.jsonl results/tau/*/runs.jsonl results/rca/*/*/runs.jsonl; do
    [ -f "$f" ] || continue
    x="$(jq -c -s '[group_by(.case_id)[] | ([.[].run] | unique | length)] | unique' < "$f")"
    [ "$x" = "[5]" ] || { why "$f: runs per case $x, not 5"; e=1; }
  done
  return "$e"
}
chk "C9.b: every reported experiment has 5 runs per case" five_runs

# --------------------------------------------------------------------------------------------
section "Every number in the report reproduces"
chk "make report-check: no number without a claim marker" timeout 900 make report-check
report_fresh() {
  [ -s docs/report.md ] || { why "missing docs/report.md"; return 1; }
  [ -s docs/report.tmpl.md ] || { why "missing docs/report.tmpl.md"; return 1; }
  local rc same=1
  cp -p docs/report.md "$TMP/report.before" && defer "cp -p '$TMP/report.before' docs/report.md"
  timeout 900 make -s report; rc=$?
  cmp -s docs/report.md "$TMP/report.before" && same=0
  cp -p "$TMP/report.before" docs/report.md
  [ "$rc" -eq 0 ] || { why "make report failed"; return 1; }
  [ "$same" -eq 0 ] || { why "docs/report.md is stale: rendering it again from results/ gives a different report"; return 1; }
}
chk "docs/report.md is exactly what make report renders now (Methods can't drift from the records)" report_fresh
CLAIMS_OUT="$TMP/claims.out"
_claims_py() {
  py << 'PY'
import json, os, re, sys, yaml
from evals.claims import reproduce
bad, shown = 0, 0
def fail(m):
    global bad, shown
    bad = 1
    if shown < 15:
        print("FAIL: " + m)
    shown += 1
c = yaml.safe_load(open("evals/claims.yaml", encoding="utf-8"))
if isinstance(c, dict) and "claims" in c:
    c = c["claims"]
items = [dict(v, id=k) if isinstance(v, dict) else {"id": k} for k, v in c.items()] if isinstance(c, dict) else list(c or [])
ids = [str(x.get("id")) for x in items]
if not ids:
    fail("evals/claims.yaml holds no claims")
def any_key(x, *ks):
    return next((x[k] for k in ks if k in x and x[k] not in (None, "", [])), None)
for x in items:
    i = x.get("id")
    for label, ks in (("value", ("value",)), ("interval", ("interval", "ci")), ("cases", ("n_cases", "cases")),
                      ("runs", ("n_runs", "runs")), ("source", ("source", "sources")), ("commit", ("commit",)),
                      ("models", ("models", "model_ids"))):
        if any_key(x, *ks) is None:
            fail(f"claim {i} has no {label}")
    if x.get("commit"):
        print("COMMIT " + str(x["commit"]))
    src = any_key(x, "source", "sources") or []
    for p in ([src] if isinstance(src, str) else src):
        p = str(p)
        if p.endswith(".jsonl") and os.path.isfile(p):
            for line in open(p, encoding="utf-8"):
                if line.strip() and json.loads(line).get("model_mode", "live") != "live":
                    fail(f"claim {i} is computed from recorded runs in {p}")
                    break
report = open("docs/report.md", encoding="utf-8").read()
markers = set(re.findall(r"<!--\s*claim:\s*([^\s>]+?)\s*-->", report))
unknown = markers - set(ids)
if unknown:
    fail(f"{len(unknown)} claim markers in the report have no entry in evals/claims.yaml")
if len(markers) < 13:
    fail(f"only {len(markers)} claim markers in the report")
if not any(i.lower().startswith("c7") for i in ids):
    fail("no C7 claim (learning on versus off on held-out cases)")
for i in ids:
    try:
        r = reproduce(i)
    except Exception as e:
        fail(f"reproduce({i}) raised {type(e).__name__}: {e}")
        continue
    get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k, None))
    if get("matches") is not True:
        fail(f"claim {i} does not reproduce to the reported value")
    for k in ("commit", "models", "cases", "runs"):
        if not get(k):
            fail(f"reproducing claim {i} doesn't report its {k}")
print(f"claims: {len(ids)}; markers in the report: {len(markers)}")
sys.exit(bad)
PY
}
claims_reproduce() {
  local rc c e=0
  _claims_py > "$CLAIMS_OUT" 2>&1; rc=$?
  grep -v '^COMMIT ' "$CLAIMS_OUT"
  while IFS= read -r c; do is_ancestor "$c" || { why "a claim names commit $c, which is not an ancestor of HEAD"; e=1; }; done \
    < <(sed -n 's/^COMMIT //p' "$CLAIMS_OUT" | tr -d '\r' | sort -u)
  [ "$rc" -eq 0 ] && [ "$e" -eq 0 ]
}
chk "every claim has value, interval, cases, runs, source, commit and models, comes from live runs, and reproduces" claims_reproduce
repro_cli() {
  local id out
  id="$(grep -oE '\bc[0-9]+\.[A-Za-z0-9_.-]+' evals/claims.yaml | head -1)"
  [ -n "$id" ] || { why "no claim ID like c9.pass.heldout.multi_learn in evals/claims.yaml"; return 1; }
  out="$(timeout 300 make -s reproduce CLAIM="$id" 2>&1)" || { printf '%s\n' "$out" | tail -10; why "make reproduce CLAIM=$id failed"; return 1; }
  printf '%s\n' "$out" | tail -15
  grep -qE '\b[0-9a-f]{7,40}\b' <<< "$out" && grep -qi 'model' <<< "$out" && grep -qi 'case' <<< "$out" && grep -qi 'run' <<< "$out" \
    || { why "make reproduce doesn't print the commit, model IDs, cases and runs"; return 1; }
  ! grep -qiE 'stale|mismatch|does not match|differs' <<< "$out" || { why "make reproduce says the value doesn't match"; return 1; }
}
chk "make reproduce CLAIM=… recomputes in seconds and prints commit, model IDs, cases and runs" repro_cli

section "The report: C1 to C13, targets, Methods, honest wording"
report_content() {
  local f=docs/report.md c s r url users e=0
  for c in 1 2 3 4 5 6 7 8 9 10 11 12 13; do grep -qE "^#+ .*\bC${c}\b" "$f" || { why "no section for C$c"; e=1; }; done
  for s in S1 S2 S3 S4 S5; do grep -E "\b$s\b" "$f" | grep -qiE '\b(met|missed)\b' || { why "scenario $s isn't marked met or missed"; e=1; }; done
  [ "$(grep -ciE '^#+ .*methods' "$f")" -eq 1 ] || { why "the report must have exactly one Methods section"; e=1; }
  if [ "$(review_status)" = draft ]; then
    grep -qi 'draft labels, awaiting review' "$f" || { why "labels are unreviewed but the report doesn't say 'draft labels, awaiting review'"; e=1; }
    ! grep -qi 'reviewed and corrected by' "$f" || { why "the report says the labels were reviewed"; e=1; }
  else
    jq -e '[.. | objects | select(has("against")) | .against] | any(. == "reviewed")' < results/judge/kappa.json > /dev/null \
      || { why "labels were reviewed but kappa.json wasn't recomputed against them"; e=1; }
  fi
  users="$(find results/users -mindepth 1 -maxdepth 1 -type d 2> /dev/null | wc -l)"
  if [ "$users" -eq 0 ]; then grep -qi 'simulated walkthrough' "$f" || { why "the report doesn't describe the six simulated walkthroughs"; e=1; }; fi
  url="$(jq -r '.url // empty' < docs/evidence/blocked-pr.json 2> /dev/null)"
  [ -n "$url" ] && grep -qF "$url" "$f" || { why "the report doesn't link the blocked pull request"; e=1; }
  grep -q 'deepeval.red_team' "$f" || { why "the report doesn't name DeepTeam (deepeval.red_team)"; e=1; }
  grep -qi 'nightly' "$f" || { why "the report doesn't say whether the nightly job ran"; e=1; }
  grep -qiE 'still work' "$f" || { why "the report doesn't list what still doesn't work"; e=1; }
  if [ -f results/budget/ledger.jsonl ]; then
    while IFS= read -r r; do
      grep -qF "$r" "$f" || grep -qiF "${r//_/ }" "$f" || { why "dropped budget row $r isn't named in the report"; e=1; }
    done < <(jq -r -s '[.[] | select(.event == "drop") | .row] | unique | .[]' < results/budget/ledger.jsonl)
  fi
  if [ -f build/repairs/LOG.md ]; then
    while IFS= read -r r; do
      grep -qF "$r" "$f" || { why "acceptance repair $r isn't listed in Methods"; e=1; }
    done < <(grep -oE '1[0-9][0-9]-accept-M[0-9]+' build/repairs/LOG.md | sort -u)
  fi
  return "$e"
}
chk "report: C1 to C13, each target met or missed, one Methods section, wording follows the records" report_content

# --------------------------------------------------------------------------------------------
section "Five demo checks passed on two sets of examiner inputs"
exam_sets() {
  local d good=0 sets=() h1 h2
  for d in build/exam/*/; do
    d="${d%/}"; [ -s "$d/results.json" ] || continue
    ls "$d"/inputs/* > /dev/null 2>&1 || continue
    jq -e '[.. | objects | select(has("check") and has("passed"))] as $c
      | ($c | length) >= 5 and all($c[]; .passed == true)
        and (["make case|unseen|new case", "break|tool", "poison|kb-add|document", "escalat", "reproduce|claim|number"]
             | all(. as $k | any($c[]; ((.check | tostring) + " " + ((.command // "") | tostring)) | test($k; "i"))))
        and all($c[] | select(((.check | tostring) + " " + ((.command // "") | tostring)) | test("make case|unseen|new case"; "i"));
                (.seconds | type) == "number" and .seconds < 300)
        and all($c[]; ((.evidence // "") | tostring | length) > 0)' < "$d/results.json" > /dev/null 2>&1 || continue
    good=$((good + 1)); sets+=("$d")
  done
  echo "examiner sets with all five checks passed: $good"
  [ "$good" -ge 2 ] || { why "build/exam needs two sets with inputs/ and results.json showing all five checks passed (unseen case under 5 minutes)"; return 1; }
  h1="$(cat "${sets[0]}"/inputs/* | sha256sum)"; h2="$(cat "${sets[1]}"/inputs/* | sha256sum)"
  [ "$h1" != "$h2" ] || { why "the two examiner sets have identical inputs"; return 1; }
}
chk "build/exam: two sets of examiner inputs, all five checks passed in each, unseen case under 5 minutes" exam_sets

# --------------------------------------------------------------------------------------------
section "Rubric rows that close here"
ten_records() {
  local n e=0 i
  n="$(ls docs/decisions/0[0-9][0-9]-*.md 2> /dev/null | wc -l)"
  [ "$n" -eq 10 ] || { why "$n graded decision records; exactly 001 to 010 expected"; e=1; }
  for i in 001 002 003 004 005 006 007 008 009 010; do decision_ok "$i" || e=1; done
  return "$e"
}
chk "C2.a: ten decision records, each with five parts and evidence that exists under results/" ten_records
metric_names() {
  local m miss=()
  for m in teller_conversations_total teller_gate_decisions_total teller_tool_calls_total teller_tool_seconds teller_turn_seconds \
           teller_llm_tokens_total teller_cost_usd_total teller_escalations_total teller_confidence teller_drift_psi \
           teller_drift_ks_p teller_eval_score; do
    grep -rq "$m" src/teller/telemetry 2> /dev/null || miss+=("$m")
  done
  [ ${#miss[@]} -eq 0 ] || { why "metrics not defined in src/teller/telemetry: ${miss[*]}"; return 1; }
}
chk "C10.a: all twelve metric names are defined" metric_names
chk "evals/thresholds.yaml changes only with a decision record" protected_changes evals/thresholds.yaml
chk "no AI-made tags on cases, labels, attacks or screens" check_no_ai_tags evals/cases evals/judge redteam web
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits

section "After the recorded traffic: every dashboard panel"
chk "300+ sessions are visible in Prometheus" wait_sessions 300 900
chk "C10.b: every panel on the five dashboards returns data" panels_return_data 10
chk "C10.g: no e-mail address in Loki, Tempo or Prometheus; no ID used as a metric label" telemetry_has_no_pii
sc down -v --remove-orphans > /dev/null 2>&1

# --------------------------------------------------------------------------------------------
section "Submission"
chk "make secrets-history: the full history is free of secrets" timeout 900 make secrets-history
case_count_ci() {
  local f=.github/workflows/pr.yml
  grep -qE '60|musthaves' "$f" || { why "$f doesn't count 60 case files after unseal"; return 1; }
  [ ! -f tests/compose/musthaves.sh ] || grep -qE '60' tests/compose/musthaves.sh || { why "tests/compose/musthaves.sh doesn't require 60 cases"; return 1; }
}
chk "CI now counts 60 case files against the hashes" case_count_ci
try_it() {
  local f=docs/TRY_IT.md t
  [ -s "$f" ] || { why "missing $f"; return 1; }
  for t in 'make case' 'make break' 'make kb-add' 'make escalate' 'make reproduce' 'MODEL_MODE=live'; do
    grep -qF "$t" "$f" || { why "$f doesn't explain '$t'"; return 1; }
  done
  has_target fix NOTE=x || { why "no make fix"; return 1; }
}
chk "docs/TRY_IT.md covers the five live checks in live mode; make fix exists" try_it
third_party() {
  local f=THIRD_PARTY.md p
  [ -s "$f" ] || { why "missing $f (make licenses)"; return 1; }
  for p in tau2 langgraph mcp deepeval gepa traceloop presidio scipy hypothesis otel-lgtm; do
    grep -qi "$p" "$f" || { why "$f doesn't list $p"; return 1; }
  done
  grep -qi 'MIT' "$f" && grep -qi 'Apache' "$f" || { why "$f doesn't give the licenses"; return 1; }
}
chk "THIRD_PARTY.md lists every pinned dependency with its license" third_party
submission() {
  local out n
  has_target submission-check || { why "no make submission-check"; return 1; }
  out="$(timeout 900 make -s submission-check 2>&1)"
  printf '%s\n' "$out" | tail -20
  n="$(grep -ciE '(^|[^a-z])(pass|fail|not done)' <<< "$out")"
  [ "$n" -ge 13 ] || { why "submission-check printed $n item lines; the checklist has 13"; return 1; }
  if [ "$(review_status)" = draft ]; then
    grep -i 'label' <<< "$out" | grep -qi 'not done' || { why "the label-review item isn't reported as not done"; return 1; }
  fi
}
chk "make submission-check prints every checklist item, with the label review reported honestly" submission

section "The repo's stack"
chk "the repo's stack starts healthy" real_stack_up
chk "make record-check replays one session per recording set with no miss" timeout 1200 make record-check
chk "make check passes" make_check

finish

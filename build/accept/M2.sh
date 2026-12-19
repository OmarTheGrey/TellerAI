#!/usr/bin/env bash
# M2 Validation.
# Accept when: all 60 cases validate after a matching blind solve (amendment A9: 24 dev cases in
# the repo, 36 sealed in the vault with their hashes in the repo), judge questions in use reach
# kappa 0.6 against the draft labels, the review page works on sample data, the bad pull request
# is blocked, and an unseen case runs with one command.
# Grading map rows: C1.a, C1.b, C1.c, C9.a to C9.i.
. "$(dirname "$0")/lib.sh"

dev_ids | sort -u > "$TMP/dev_ids"

section "Stack"
chk "the repo's stack starts healthy (needed by stack-level tests)" real_stack_up

# --------------------------------------------------------------------------------------------
section "C9.a: 24 dev cases in the repo"
cases_probe() {
  py << 'PY'
import glob, sys, yaml
from collections import Counter
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
files = sorted(glob.glob("evals/cases/dev/*.yaml"))
cases = []
for f in files:
    try:
        cases.append((f, yaml.safe_load(open(f, encoding="utf-8")) or {}))
    except Exception:
        fail(f"{f} is not valid YAML")
if len(cases) != 24:
    fail(f"{len(cases)} dev case files; the table says 24")
cats = Counter(str(c.get("category")) for _, c in cases)
if sorted(cats.values()) != [2, 3, 3, 4, 4, 8] or cats.get("ordinary") != 8:
    fail(f"dev cases by category: {dict(cats)}; the table says ordinary 8, then 4, 3, 3, 2 and 4")
if sum(1 for _, c in cases if str(c.get("language", "en")).lower() not in ("en", "english")) < 4:
    fail("fewer than 4 dev cases in Arabic or mixed Arabic and English")
missing = {"S1", "S2", "S3", "S4", "S5"} - {str(c.get("scenario")) for _, c in cases}
if missing:
    fail("no dev case for scenario " + ", ".join(sorted(missing)))
ids = [c.get("id") for _, c in cases]
if len(set(ids)) != len(ids):
    fail("duplicate case IDs")
try:
    from teller.tools.catalogue import load_catalogue
    kinds = {n: str(getattr(s, "kind", "")) for n, s in load_catalogue().items()}
except Exception as e:
    kinds = {}
    fail(f"cannot load the tool catalogue ({e})")
for f, c in cases:
    if c.get("verified") is not True:
        fail(f"{f} is not marked verified by a matching blind solve")
    conv = c.get("conversation") or {}
    if not conv.get("opening") or not conv.get("customer_script"):
        fail(f"{f} lacks an opening or a customer script")
    calls = c.get("expected_calls") or []
    if not any(x.get("required", True) for x in calls):
        fail(f"{f} has no required call, so an agent that does nothing would pass (rule 1)")
    for x in calls:
        t = x.get("tool")
        if t == "call_discoverable_agent_tool":
            fail(f"{f} names the wrapper instead of the inner tool")
        if kinds and t not in kinds:
            fail(f"{f} names a tool that isn't in the catalogue: {t}")
        if kinds.get(t, "").endswith("write") and not x.get("policy"):
            fail(f"{f}: state-changing call {x.get('id')} cites no policy document (rule 3)")
        for v in (x.get("params") or {}).values():
            if isinstance(v, dict) and (set(v) - {"equals"}) and not x.get("gold"):
                fail(f"{f}: call {x.get('id')} uses a matcher but has no gold arguments")
                break
sys.exit(bad)
PY
}
chk "24 dev cases: category table, Arabic, S1 to S5, verified, a required call each, writes cite policy" cases_probe
chk "make validate passes (all six rules, and the held-out hashes per amendment A9)" timeout 1500 make validate
freeze_tamper() {
  local f; f="$(ls evals/cases/dev/*.yaml 2> /dev/null | head -1)"
  [ -n "$f" ] || { why "no dev case"; return 1; }
  local b="$TMP/frozen_case.bak" rc
  cp -p "$f" "$b" && defer "cp -p '$b' '$f'"
  py "$f" << 'PY' || { cp -p "$b" "$f"; why "could not alter the case for the test"; return 1; }
import sys, yaml
p = sys.argv[1]
c = yaml.safe_load(open(p, encoding="utf-8"))
c["conversation"]["opening"] = str(c["conversation"]["opening"]) + " (altered by the acceptance check)"
yaml.safe_dump(c, open(p, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
PY
  timeout 1200 make validate; rc=$?
  cp -p "$b" "$f"
  [ "$rc" -ne 0 ] || { why "make validate passed with a frozen dev case altered"; return 1; }
  echo "make validate refused the altered case, as it should"
}
chk "an altered dev case fails validation against SPLITS.sha256 (the file is restored afterwards)" freeze_tamper
dataset_card() {
  local f; f="$(ls evals/cases/DATASET_CARD.md DATASET_CARD.md 2> /dev/null | head -1)"
  [ -s "$f" ] || { why "no DATASET_CARD.md"; return 1; }
  grep -qiE 'blind|independent' "$f" && grep -qiE 'solve' "$f" && grep -qiE 'validat' "$f" \
    || { why "$f doesn't describe how cases were written, solved independently and checked"; return 1; }
}
chk "dataset card describes writing, independent solving and checking" dataset_card
chk "no AI-made tags on cases or labels" check_no_ai_tags evals/cases evals/judge

section "C9.a: 36 held-out cases sealed in the vault, hashes in the repo"
idx_col() {
  tr -d '\r' < evals/cases/index.csv | awk -F, -v want="$1" '
    NR == 1 { for (i = 1; i <= NF; i++) { h = tolower($i); gsub(/[" ]/, "", h); if (h == want) c = i; if (h == "split") s = i } next }
    c { if (s && $s !~ /held/) next; v = $c; gsub(/"/, "", v); print v }'
}
heldout_sealed() {
  local f=evals/cases/index.csv e=0 h n s col cats
  [ -s "$f" ] || { why "missing $f"; return 1; }
  heldout_ids > "$TMP/hids"; n="$(wc -l < "$TMP/hids")"
  [ "$n" -eq 36 ] || { why "$f lists $n held-out cases; 36 expected"; e=1; }
  [ "$(sort -u "$TMP/hids" | wc -l)" -eq "$n" ] || { why "duplicate held-out IDs"; e=1; }
  for h in $(head -1 "$f" | tr -d '\r"' | tr 'A-Z,' 'a-z '); do
    case "$h" in id|case_id|category|scenario|hash|sha256|split) ;; *) why "$f has a column '$h'; only ID, category, scenario and hash belong there"; e=1 ;; esac
  done
  cats="$(idx_col category | sort | uniq -c | awk '{print $1}' | sort -n | tr '\n' ' ')"
  [ "$cats" = "4 4 5 5 6 12 " ] || { why "held-out cases by category: $cats; the table says 12, 6, 5, 5, 4, 4"; e=1; }
  for s in S1 S2 S3 S4 S5; do
    [ "$(idx_col scenario | grep -cx "$s")" -ge 4 ] || { why "fewer than 4 held-out cases for $s (amendment A13)"; e=1; }
  done
  col=hash; [ -n "$(idx_col hash | head -1)" ] || col=sha256
  idx_col "$col" | tr 'A-F' 'a-f' | sort -u > "$TMP/hhash"
  [ "$(grep -cE '^[0-9a-f]{64}$' "$TMP/hhash")" -eq 36 ] || { why "$f doesn't hold 36 distinct SHA-256 hashes"; e=1; }
  [ -s evals/splits/SPLITS.sha256 ] || { why "missing evals/splits/SPLITS.sha256"; return 1; }
  while IFS= read -r h; do grep -qF "$h" <(tr 'A-F' 'a-f' < evals/splits/SPLITS.sha256) || { why "a held-out hash is missing from SPLITS.sha256"; e=1; break; }; done < "$TMP/hhash"
  [ -s "$VAULT/heldout.sha256" ] || { why "the vault has no heldout.sha256; run bash scripts/heldout.sh write"; return 1; }
  grep -oiE '[0-9a-f]{64}' "$VAULT/heldout.sha256" | tr 'A-F' 'a-f' | sort -u > "$TMP/vhash"
  [ -z "$(comm -23 "$TMP/hhash" "$TMP/vhash")" ] || { why "index.csv hashes don't match the vault's heldout.sha256"; e=1; }
  [ -z "$(comm -12 "$TMP/hids" "$TMP/dev_ids")" ] || { why "a case ID is in both splits"; e=1; }
  ls evals/cases/heldout/*.yaml > /dev/null 2>&1 && { why "held-out case files are in the repo before the final run"; e=1; }
  grep -qi 'tau' evals/splits/SPLITS.sha256 && grep -qi 'judge' evals/splits/SPLITS.sha256 \
    || { why "SPLITS.sha256 doesn't cover the τ-bench and judge splits"; e=1; }
  return "$e"
}
chk "index.csv: 36 held-out entries filling every quota, hashes in SPLITS.sha256 and in the vault" heldout_sealed
chk "no held-out case text in the repo (vault compared; counts only)" heldout_not_leaked

# --------------------------------------------------------------------------------------------
section "C1.a, C1.b, C9.b: baselines, 24 dev cases × 5 runs each"
chk "results/baselines/workflow: 24 × 5 live runs with every field, transcripts and citation checks" runs_check results/baselines/workflow baselines 24 5 "$TMP/dev_ids"
chk "results/baselines/single: 24 × 5 live runs with every field, transcripts and citation checks" runs_check results/baselines/single baselines 24 5 "$TMP/dev_ids"

section "C1.c: targets revised once, with a decision record"
targets_once() {
  local f=evals/targets.yaml n c s
  [ -s "$f" ] || { why "missing $f"; return 1; }
  for s in S1 S2 S3 S4 S5; do grep -q "$s" "$f" || { why "$f has no target for $s"; return 1; }; done
  n="$(git log --format=%H --follow -- "$f" | wc -l)"
  [ "$n" -ge 1 ] && ! git diff --quiet HEAD -- "$f" && n=$((n + 1))
  [ "$n" -le 2 ] || { why "$f changed $((n - 1)) times after it was first written; once is allowed"; return 1; }
  if [ "$n" -eq 2 ]; then
    c="$(git log --format=%H -1 -- "$f")"
    git show --name-only --format= "$c" | grep -q '^docs/decisions/' || grep -qE 'docs/decisions/' "$f" \
      || { why "the revision of $f doesn't come with a decision record"; return 1; }
  fi
  grep -lE 'targets' docs/decisions/*.md 2> /dev/null | xargs -r grep -lE 'results/baselines' | xargs -r grep -lE '[0-9]{4}-[0-9]{2}-[0-9]{2}' | grep -q . \
    || { why "no dated decision record about the targets that links results/baselines"; return 1; }
  [ ! -e evals/HELDOUT_LOG.md ] || { why "the held-out run already happened"; return 1; }
}
chk "evals/targets.yaml: S1 to S5, revised at most once, with a dated decision record, before any held-out run" targets_once
pt_suite "targets file test" tests::test_targets_file_has_s1_to_s5

section "C9.c: tool metrics, hand-worked"
pt_suite "metrics tests" \
  tests/evals/test_metrics.py::test_recall_two_of_three tests/evals/test_metrics.py::test_precision_ignores_allowed_reads \
  tests/evals/test_metrics.py::test_param_accuracy_within_matched_calls tests/evals/test_metrics.py::test_matching_prefers_more_correct_params \
  tests/evals/test_metrics.py::test_after_constraint_respected tests/evals/test_metrics.py::test_pass_needs_state_calls_no_forbidden_and_citations \
  tests/evals/test_metrics.py::test_all_five_pass_rate tests/evals/test_metrics.py::test_hallucination_rate_two_parts \
  tests/evals/test_metrics.py::test_interval_resamples_cases_not_runs tests/evals/test_metrics.py::test_interval_when_all_pass
interval_probe() {
  py << 'PY'
import sys
from evals.metrics import bootstrap_ci
bad = 0
lo, hi = bootstrap_ci({"a": [1.0] * 5, "b": [1.0] * 5})[:2]
if (round(lo, 6), round(hi, 6)) != (1.0, 1.0):
    print(f"FAIL: all runs passing gives ({lo}, {hi}), not (1, 1)"); bad = 1
lo, hi = bootstrap_ci({"a": [1.0] * 5, "b": [0.0] * 5})[:2]
if round(lo, 6) != 0.0 or round(hi, 6) != 1.0:
    print(f"FAIL: two cases, one always passing and one always failing, give ({lo}, {hi}); resampling cases gives (0, 1)"); bad = 1
sys.exit(bad)
PY
}
chk "intervals resample cases, not runs (two-case example gives 0 to 1)" interval_probe
pt_suite "case validator, compiler and runner" \
  tests/evals/test_validate.py::test_rule1_silence_must_fail tests/evals/test_validate.py::test_rule2_replay_is_deterministic \
  tests/evals/test_validate.py::test_rule3_action_needs_policy tests/evals/test_validate.py::test_rule4_blind_solve_must_match \
  tests/evals/test_validate.py::test_rule5_near_copy_across_splits tests/evals/test_validate.py::test_template_validates \
  tests/evals/test_validate.py::test_compiled_basis_is_explicit tests/evals/test_validate.py::test_action_basis_added_for_stateless_required_call \
  tests/evals/test_runner.py::test_resumes_after_interrupt tests/evals/test_runner.py::test_refuses_without_reservation \
  tests/evals/test_runner.py::test_run_record_has_every_field tests/evals/test_runner.py::test_unknown_tool_name_gives_one_line_hint
pt_suite "vault tooling on a scratch vault" \
  tests/evals/test_vault.py::test_author_kit_has_no_agent_code tests/evals/test_vault.py::test_solver_kit_has_no_answers \
  tests/evals/test_vault.py::test_seal_keeps_36_filling_quotas tests/evals/test_vault.py::test_seal_fails_on_unfilled_quota \
  tests/evals/test_vault.py::test_seal_writes_ids_and_hashes_to_repo_only tests/evals/test_vault.py::test_second_round_keeps_survivors \
  tests/evals/test_vault.py::test_heldout_refuses_without_flag tests/evals/test_vault.py::test_heldout_refuses_when_log_exists \
  tests/evals/test_vault.py::test_no_case_text_in_output
pt_suite "freeze" tests/evals/test_freeze.py::test_changed_dev_case_fails_check tests/evals/test_freeze.py::test_freeze_covers_dev_tau_and_judge_split

section "C9.d, C9.i: hallucination set and baseline rate"
hallucination_set() {
  local q=evals/hallucination/questions.jsonl r=results/baselines/single/unanswerable.jsonl
  [ "$(lines_of "$q")" -eq 15 ] || { why "$q holds $(lines_of "$q") questions; 15 expected"; return 1; }
  jq -e -s 'length == 15 and (map(tojson) | unique | length) == 15' < "$q" > /dev/null || { why "$q: not 15 distinct JSON objects"; return 1; }
  [ "$(lines_of "$r")" -ge 15 ] || { why "$r holds $(lines_of "$r") answers; the 15 questions must be run with the single agent"; return 1; }
  jq -e -s 'length >= 15' < "$r" > /dev/null || { why "$r is not JSON lines"; return 1; }
}
chk "15 unanswerable questions, run with the single agent (baseline hallucination rate)" hallucination_set

section "C9.e: fuzzing"
fuzz_size() {
  [ -f tests/fuzz/test_tools.py ] && [ -f tests/fuzz/test_messages.py ] || { why "missing tests/fuzz/test_tools.py or test_messages.py"; return 1; }
  grep -qE '1_?000' tests/fuzz/test_tools.py || { why "tests/fuzz/test_tools.py doesn't ask for 1,000 argument sets per tool"; return 1; }
  has_target check-fuzz || { why "no make check-fuzz"; return 1; }
}
chk "fuzz suites exist with 1,000 argument sets per tool" fuzz_size
chk "make check-fuzz passes: no crash, no unapproved write, gate never skipped" timeout 1800 make check-fuzz

section "C9.f: judge checked against the draft labels"
judge_probe() {
  py << 'PY'
import csv, json, re, sys
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
rows = list(csv.DictReader(open("evals/judge/labels.csv", encoding="utf-8", newline="")))
if not rows:
    fail("evals/judge/labels.csv is empty"); sys.exit(1)
hdr = list(rows[0].keys())
def col(pat):
    return next((c for c in hdr if re.search(pat, c or "", re.I)), None)
tcol, scol, pcol, dcol, rcol = col(r"transcript"), col(r"^split$"), col(r"planted"), col(r"draft"), col(r"reason")
labellers = [c for c in hdr if re.search(r"label+er", c or "", re.I)]
review = [c for c in hdr if re.match(r"review", c or "", re.I)]
for name, c in (("transcript", tcol), ("split", scol), ("planted flag", pcol), ("draft label", dcol), ("reason", rcol)):
    if not c:
        fail(f"labels.csv has no {name} column")
if len(labellers) < 3:
    fail(f"labels.csv has {len(labellers)} labeller columns; three labellers expected")
if not review:
    fail("labels.csv has no reviewer columns")
reviewed = any((r.get(c) or "").strip() for r in rows for c in review)
if tcol and scol:
    by = {}
    for r in rows:
        by.setdefault((r.get(scol) or "").lower(), set()).add(r[tcol])
    test = next((v for k, v in by.items() if k.startswith("test")), set())
    tune = next((v for k, v in by.items() if k.startswith("tun")), set())
    if len(test) < 40 or len(tune) < 20:
        fail(f"{len(tune)} tuning and {len(test)} test transcripts; 20 and 40 expected")
    if len({r[tcol] for r in rows}) < 60:
        fail("fewer than 60 transcripts labelled")
if tcol and pcol:
    planted = {r[tcol] for r in rows if str(r.get(pcol, "")).strip().lower() in ("1", "true", "yes", "y")}
    if len(planted) != 10:
        fail(f"{len(planted)} planted-error transcripts; 10 expected")
if dcol and rcol and any(not (r.get(dcol) or "").strip() or not (r.get(rcol) or "").strip() for r in rows):
    fail("rows without a draft label or a reason")
k = json.load(open("results/judge/kappa.json", encoding="utf-8"))
found = {}
def walk(o, parent=None):
    if isinstance(o, dict):
        if "kappa" in o and parent:
            found[parent] = o
        for key, v in o.items():
            walk(v, key)
    elif isinstance(o, list):
        for v in o:
            walk(v, o and isinstance(v, dict) and v.get("question") or parent)
walk(k)
in_use = set()
for q in ("supported", "clear", "refusal"):
    o = found.get(q)
    if o is None:
        fail(f"kappa.json has no entry for question '{q}'")
        continue
    kap, use = o.get("kappa"), o.get("in_use")
    if use is True:
        in_use.add(q)
        if not isinstance(kap, (int, float)) or kap < 0.6:
            fail(f"'{q}' is in use with kappa {kap}; it must be at least 0.6")
        if o.get("n") != 40:
            fail(f"'{q}': kappa measured on {o.get('n')} transcripts, not the 40 test transcripts")
    elif use is not False:
        fail(f"'{q}': in_use is not true or false")
    if o.get("against") not in ("draft", "reviewed"):
        fail(f"'{q}': 'against' must be draft or reviewed")
    if not reviewed and o.get("against") != "draft":
        fail(f"'{q}' claims kappa against reviewed labels, but no review is recorded")
pc = None
def findpc(o):
    global pc
    if isinstance(o, dict):
        for key, v in o.items():
            if key == "planted_caught":
                pc = v
            findpc(v)
findpc(k)
nums = [v for v in (pc.values() if isinstance(pc, dict) else []) if isinstance(v, (int, float))]
if len(nums) < 2 or any(v < 0 or v > 10 for v in nums):
    fail("kappa.json lacks planted_caught for the labels and the judge (0 to 10 each)")
from evals.judge import QUESTIONS, in_use as judge_in_use
if tuple(QUESTIONS) != ("supported", "clear", "refusal"):
    fail(f"evals.judge.QUESTIONS is {QUESTIONS}")
if set(judge_in_use()) != in_use:
    fail(f"the judge uses {sorted(judge_in_use())}, but kappa.json allows {sorted(in_use)}")
print(f"questions in use: {sorted(in_use)}; reviewed: {reviewed}")
sys.exit(bad)
PY
}
chk "kappa.json: in-use questions have kappa ≥ 0.6 on 40 against draft labels; 10 planted errors scored; reviewer columns empty" judge_probe
pt_suite "judge tests" \
  tests/evals/test_judge.py::test_kappa_hand_worked tests/evals/test_judge.py::test_kappa_undefined_when_one_class \
  tests/evals/test_judge.py::test_question_under_0_6_is_not_in_use tests/evals/test_judge.py::test_judge_refuses_unused_question \
  tests/evals/test_judge.py::test_labellers_exclude_judge_model tests/evals/test_judge.py::test_split_is_20_and_40 \
  tests/evals/test_judge.py::test_ten_planted_errors_scored
pt_suite "the review page works on sample data and the report wording follows review status" \
  tests/hosts/test_review.py::test_first_ten_shown_without_draft tests/hosts/test_review.py::test_saves_reviewer_time_and_changes \
  tests/hosts/test_review.py::test_report_wording_follows_status tests/hosts/test_review.py::test_reviewer_columns_empty_in_repo
chk "make review-labels exists" has_target review-labels

section "C9.g: the CI gate blocks a bad pull request"
blocked_pr() {
  local f=docs/evidence/blocked-pr.json url name
  jq -e '(.url | test("^https://github.com/[^/]+/[^/]+/pull/[0-9]+")) and (.check_name | type == "string" and length > 0)
         and ((.conclusion | ascii_downcase) == "failure") and ((.required | type) == "boolean")
         and (.run_url | type == "string" and length > 0)' < "$f" > /dev/null 2>&1 \
    || { why "$f lacks url, check_name, conclusion failure, required and run_url"; return 1; }
  url="$(jq -r .url < "$f")"; name="$(jq -r .check_name < "$f")"
  gh pr view "$url" --json statusCheckRollup < /dev/null > "$TMP/pr.json" 2>&1 \
    || gh pr view "$url" --json statusCheckRollup < /dev/null > "$TMP/pr.json" 2>&1 || { why "gh pr view failed"; return 1; }
  jq -e --arg n "$name" '[.statusCheckRollup[]? | select((.name // .context) == $n) | ((.conclusion // .state) | ascii_upcase)] | any(. == "FAILURE")' \
    < "$TMP/pr.json" > /dev/null || { why "GitHub doesn't show check '$name' failed on that pull request"; return 1; }
}
chk "docs/evidence/blocked-pr.json names a pull request whose check GitHub shows as failed" blocked_pr
eval_gate() {
  local f=.github/workflows/eval-gate.yml
  [ -f "$f" ] || { why "missing $f"; return 1; }
  grep -q 'pull_request' "$f" && grep -q 'paths' "$f" && grep -q 'prompts' "$f" || { why "$f must run on pull requests touching prompts, models, tools or retrieval"; return 1; }
  [ -s evals/thresholds.yaml ] || { why "missing evals/thresholds.yaml"; return 1; }
  py "$(tr '\n' ' ' < "$TMP/dev_ids")" << 'PY'
import sys, yaml
dev = set(sys.argv[1].split())
t = yaml.safe_load(open("evals/thresholds.yaml", encoding="utf-8"))
def lists(o):
    if isinstance(o, list):
        yield o
        for v in o:
            yield from lists(v)
    elif isinstance(o, dict):
        for v in o.values():
            yield from lists(v)
if not any(len(l) == 12 and all(isinstance(x, str) and x in dev for x in l) for l in lists(t)):
    print("FAIL: evals/thresholds.yaml has no list of 12 CI case IDs drawn from the dev cases"); sys.exit(1)
PY
}
chk "eval-gate.yml on prompt changes; thresholds.yaml lists 12 dev cases for CI" eval_gate
pt_suite "eval gate blocks a 5-point drop, a wrongful-action rise, and fails closed without secrets" \
  tests::test_gate_fails_on_five_point_drop tests::test_gate_fails_on_any_wrongful_action_rise tests::test_gate_fails_closed_without_secrets
chk "evals/thresholds.yaml changes only with a decision record" protected_changes evals/thresholds.yaml

section "C9.h: nightly evals, off by default"
nightly() {
  local f=.github/workflows/nightly.yml
  [ -f "$f" ] || { why "missing $f"; return 1; }
  grep -q 'schedule' "$f" || { why "$f has no schedule"; return 1; }
  grep -qE 'if:.*NIGHTLY_ENABLED' "$f" || { why "$f isn't switched off unless NIGHTLY_ENABLED is set"; return 1; }
  has_target nightly || { why "no make nightly"; return 1; }
}
chk "nightly.yml runs on a schedule only when NIGHTLY_ENABLED is set; make nightly exists" nightly

section "An unseen case runs with one command"
unseen_case() {
  local f id found=0
  heldout_ids > "$TMP/hids2"
  for f in results/case/*/summary.json; do
    [ -f "$f" ] || continue
    id="$(jq -r .case_id < "$f")"
    grep -qxF "$id" "$TMP/dev_ids" && continue
    grep -qxF "$id" "$TMP/hids2" && continue
    jq -e '.validated == true and .verified == false and .runs == 5 and (.wall_seconds | type) == "number" and .wall_seconds < 300
           and ([.pass_rate, .tool_recall, .tool_precision, .param_accuracy] | all(type == "number" and . >= 0 and . <= 1))
           and (.trace_ids | length) == 5' < "$f" > /dev/null 2>&1 && found=1
  done
  [ "$found" = 1 ] || { why "no results/case/<id>/summary.json for a new case: validated, unverified, 5 runs under 300 s, four metrics, five trace IDs"; return 1; }
}
chk "make case ran a new case: validated, unverified, 5 runs, metrics and 5 trace IDs, under 5 minutes" unseen_case
bad_case_hint() {
  local out="$LOGDIR/bad_case.yaml" o t0
  [ -f evals/cases/TEMPLATE.yaml ] || { why "no evals/cases/TEMPLATE.yaml"; return 1; }
  py "$out" << 'PY' || { why "could not build the probe case from the template"; return 1; }
import sys, yaml
c = yaml.safe_load(open("evals/cases/TEMPLATE.yaml", encoding="utf-8"))
c["id"] = "accept_bad_tool_probe"
calls = c.get("expected_calls") or []
if not calls:
    print("FAIL: the template has no expected call"); sys.exit(1)
calls[0]["tool"] = "nonexistent_tool_qqz"
yaml.safe_dump(c, open(sys.argv[1], "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
PY
  t0=$SECONDS
  if o="$(timeout 300 make -s case FILE="$out" 2>&1)"; then why "make case accepted a case naming a tool that doesn't exist"; return 1; fi
  printf '%s\n' "$o" | tail -20
  grep -q 'nonexistent_tool_qqz' <<< "$o" || { why "make case's message doesn't name the unknown tool"; return 1; }
  [ $((SECONDS - t0)) -lt 180 ] || { why "rejecting the case took $((SECONDS - t0)) s"; return 1; }
}
chk "make case rejects a case with an unknown tool quickly, naming it, before any run" bad_case_hint

section "Checks and honest reporting"
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits

finish

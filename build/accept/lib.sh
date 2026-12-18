#!/usr/bin/env bash
# lib.sh: helpers shared by the acceptance checks M0.sh to M10.sh (spec/01-contracts.md section 20).
#
# Sourced by each milestone script, never run alone. Every check prints "ok" or "FAIL" and the
# script keeps going, so one run lists everything that is missing; finish() exits 0 only when
# every check passed. Command output goes to build/logs/accept/<milestone>/ (ignored by git).
# What is printed is descriptions, counts, paths and names, never held-out case text.
#
# The checks run on the host in Git Bash. Python work runs in the dev image (compose service
# "dev"). The host's jq is a Windows program: it is fed through stdin, never given a /tmp path,
# and its CRLF output is stripped by the wrapper below.

set -o pipefail
if ! ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"; then
  echo "FAIL  not inside a git repository"; exit 1
fi
cd "$ROOT" || exit 1
export MSYS_NO_PATHCONV=1
MS="$(basename "$0" .sh)"
VAULT="${TELLER_VAULT:-$HOME/.teller}"

# The Makefile contract comes first: without it nothing else can run (section 18).
_acc_recipe=""
[ -f Makefile ] && _acc_recipe="$(make -s -n accept M="$MS" 2>/dev/null | tr -d '\r')"
if [ "$_acc_recipe" != "bash build/accept/$MS.sh" ]; then
  echo "FAIL  'make accept M=$MS' must run exactly 'bash build/accept/$MS.sh' and nothing else"
  echo "      (spec/01-contracts.md section 18); found: ${_acc_recipe:-no Makefile or no accept target}"
  echo "$MS is NOT accepted"
  exit 1
fi

LOGDIR="build/logs/accept/$MS"
mkdir -p "$LOGDIR" && rm -f "$LOGDIR"/*.log
TMP="$(mktemp -d 2>/dev/null)" || TMP="/tmp/teller-accept-$$"
mkdir -p "$TMP"
N_OK=0; N_BAD=0; FAILED=(); STEP=0; CLEANUP=()

jq() { command jq "$@" | tr -d '\r'; return "${PIPESTATUS[0]}"; }

defer() { CLEANUP+=("$1"); }
_acc_exit() {
  local rc=$? i
  for ((i=${#CLEANUP[@]}-1; i>=0; i--)); do eval "${CLEANUP[$i]}" > /dev/null 2>&1; done
  rm -rf "$TMP"
  exit "$rc"
}
trap _acc_exit EXIT
trap 'exit 130' INT TERM

# ---------------------------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------------------------
section() { printf '\n== %s\n' "$*"; }
ok()      { N_OK=$((N_OK+1)); printf '  ok    %s\n' "$*"; }
bad()     { N_BAD=$((N_BAD+1)); FAILED+=("$*"); printf '  FAIL  %s\n' "$*"; }
why()     { echo "reason: $*"; }
_newlog() { STEP=$((STEP+1)); LOG="$LOGDIR/$(printf '%03d' "$STEP").log"; }
_explain() {
  grep -E '^(reason|FAIL): ' "$1" 2>/dev/null | head -8 | sed -E 's/^(reason|FAIL): /        /'
  printf '        log: %s\n' "$1"
}
# chk "description" command [args]: passes when the command exits 0.
chk() {
  local d="$1"; shift; _newlog
  if "$@" > "$LOG" 2>&1; then ok "$d"; return 0; fi
  bad "$d"; _explain "$LOG"; return 1
}
# refuses "description" command [args]: passes when the command exits non-zero.
refuses() {
  local d="$1"; shift; _newlog
  if "$@" > "$LOG" 2>&1; then bad "$d (it succeeded)"; _explain "$LOG"; return 1; fi
  ok "$d"; return 0
}
finish() {
  printf '\n%s: %d checks passed, %d failed\n' "$MS" "$N_OK" "$N_BAD"
  if [ "$N_BAD" -gt 0 ] || [ "$N_OK" -eq 0 ]; then
    local f; for f in "${FAILED[@]}"; do printf '  - %s\n' "$f"; done
    printf '%s is NOT accepted\n' "$MS"; exit 1
  fi
  printf '%s accepted\n' "$MS"; exit 0
}

# ---------------------------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------------------------
not_ignored() { [ -e "$1" ] && ! git check-ignore -q -- "$1"; }
is_ancestor() { [ -n "$1" ] && [ "$1" != null ] && git merge-base --is-ancestor "$1" HEAD 2> /dev/null; }
rand_upper() { LC_ALL=C tr -dc 'A-Z2-7' < /dev/urandom | head -c "$1"; }
rand_alnum() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"; }
lines_of() { if [ -f "$1" ]; then grep -cve '^[[:space:]]*$' "$1"; else echo 0; fi; }
winpath() { cygpath -m "$1" 2> /dev/null || printf '%s' "$1"; }
has_target() { make -n "$@" > /dev/null 2>&1; }

dev() { docker compose run --rm -T dev "$@"; }
py()  { dev uv run python - "$@"; }      # the script comes on stdin

dev_ids() {
  local f
  for f in evals/cases/dev/*.yaml; do
    [ -f "$f" ] || continue
    sed -n 's/^id:[[:space:]]*//p' "$f" | head -1 | tr -d '\r"'"'"' '
  done | sort
}
heldout_ids() {
  [ -f evals/cases/index.csv ] || return 0
  tr -d '\r' < evals/cases/index.csv | awk -F, '
    NR == 1 { for (i = 1; i <= NF; i++) { h = tolower($i); gsub(/[" ]/, "", h);
              if (h == "id" || h == "case_id") c = i; if (h == "split") s = i } next }
    c { if (s && $s !~ /held/) next; v = $c; gsub(/"/, "", v); if (v != "") print v }' | sort
}
ledger_dropped() {  # ledger_dropped ROW: the budget ledger records that ROW was dropped
  [ -f results/budget/ledger.jsonl ] &&
    jq -e -s --arg r "$1" '[.[] | select(.event == "drop" and .row == $r)] | length > 0' \
      < results/budget/ledger.jsonl > /dev/null 2>&1
}
make_check() { timeout 900 make check; }

# ---------------------------------------------------------------------------------------------
# pytest in the dev image: named tests must exist, run and pass
# ---------------------------------------------------------------------------------------------
PT_OUT="$TMP/pytest.out"
_pt_resolve() {   # "path::name" -> "file::name"; the file may be another one under tests/
  local path="${1%%::*}" name="${1##*::}" f=""
  if [ -f "$path" ] && grep -qE "def ${name}\b" "$path"; then echo "$path::$name"; return 0; fi
  [ -d "$path" ] && f="$(grep -rlE "def ${name}\b" --include='*.py' "$path" 2> /dev/null | head -1)"
  [ -z "$f" ] && [ -d tests ] && f="$(grep -rlE "def ${name}\b" --include='*.py' tests 2> /dev/null | head -1)"
  [ -n "$f" ] && echo "$f::$name"
}
# pt_suite "description" spec...: each spec is "path::test_name"
pt_suite() {
  local d="$1"; shift; _newlog
  local s r files=() resolved=() missing=() notpassed=() uniq rc=1 f n fre
  for s in "$@"; do
    r="$(_pt_resolve "$s")"
    if [ -n "$r" ]; then resolved+=("$r"); files+=("${r%%::*}"); else missing+=("${s##*::}"); fi
  done
  uniq="$(printf '%s\n' "${files[@]}" | sed '/^$/d' | sort -u | tr '\n' ' ')"
  : > "$PT_OUT"
  if [ -n "${uniq// /}" ]; then
    # shellcheck disable=SC2086
    timeout 1500 docker compose run --rm -T dev uv run pytest -q -rA -p no:cacheprovider $uniq > "$LOG" 2>&1
    rc=$?
    tr -d '\r' < "$LOG" > "$PT_OUT"
  fi
  for r in "${resolved[@]}"; do
    f="${r%%::*}"; n="${r##*::}"; fre="$(printf '%s' "$f" | sed 's/[.]/\\./g')"
    grep -qE "^PASSED ${fre}(::[A-Za-z0-9_]+)*::${n}(\[.*\])?( |$)" "$PT_OUT" || notpassed+=("$n")
  done
  if [ ${#missing[@]} -eq 0 ] && [ ${#notpassed[@]} -eq 0 ] && [ "$rc" -eq 0 ]; then
    ok "$d (${#resolved[@]} named tests pass)"; return 0
  fi
  bad "$d"
  [ ${#missing[@]} -gt 0 ] && printf '        tests not found: %s\n' "${missing[*]}"
  [ ${#notpassed[@]} -gt 0 ] && printf '        not passing (failed, skipped or deselected): %s\n' "${notpassed[*]}"
  [ "$rc" -ne 0 ] && printf '        pytest exit code %s\n' "$rc"
  printf '        log: %s\n' "$LOG"; return 1
}
# pt_files "description" MIN path...: every test under the paths passes, at least MIN, none skipped
pt_files() {
  local d="$1" min="$2"; shift 2; _newlog
  local p np ns rc
  for p in "$@"; do [ -e "$p" ] || { bad "$d"; printf '        missing %s\n' "$p"; return 1; }; done
  timeout 1500 docker compose run --rm -T dev uv run pytest -q -rA -p no:cacheprovider "$@" > "$LOG" 2>&1
  rc=$?
  np="$(tr -d '\r' < "$LOG" | grep -c '^PASSED ')"
  ns="$(tr -d '\r' < "$LOG" | grep -cE '^(SKIPPED|XFAIL|XPASS|FAILED|ERROR) ')"
  if [ "$rc" -eq 0 ] && [ "$np" -ge "$min" ] && [ "$ns" -eq 0 ]; then ok "$d ($np tests pass)"; return 0; fi
  bad "$d"; printf '        exit %s, %s passed (need %s), %s failed, skipped or errored\n' "$rc" "$np" "$min" "$ns"
  printf '        log: %s\n' "$LOG"; return 1
}

# ---------------------------------------------------------------------------------------------
# Result files: results/<experiment>/<arm>/runs.jsonl (spec/01-contracts.md section 10)
# ---------------------------------------------------------------------------------------------
RUN_FIELDS='["experiment","arm","case_id","run","seed","commit","prompt_version","models","model_mode","defenses","approvals","started_at","duration_s","cost_usd","tokens","tau_reward","pass","fail_reasons","tool_recall","tool_precision","param_accuracy","calls","gate","citations","judge","trace_id","termination"]'
_RUNS_JQ='
def num: (type == "number");
{
  lines: length,
  missing: ([ .[] | . as $r | $F[] | . as $k | select(($r | has($k)) | not) ] | unique),
  bad_exp: ([ .[] | select($exp != "" and .experiment != $exp) ] | length),
  bad_arm: ([ .[] | select(.arm != $arm) ] | length),
  bad_mode: ([ .[] | select(.model_mode != "live") ] | length),
  cases: ([ .[].case_id ] | unique | length),
  dup: (length - ([ .[] | "\(.case_id)#\(.run)" ] | unique | length)),
  rpc: ([ group_by(.case_id)[] | ([ .[].run ] | unique | length) ] | unique),
  bad_pass: ([ .[] | select((.pass | type) != "boolean") ] | length),
  pass_wo_reward: ([ .[] | select(.pass == true and .tau_reward != null and .tau_reward != 1) ] | length),
  bad_metric: ([ .[] | .tool_recall, .tool_precision, .param_accuracy | select(. != null and ((num | not) or . < 0 or . > 1)) ] | length),
  bad_duration: ([ .[] | select((.duration_s | num | not) or .duration_s <= 0) ] | length),
  bad_cost: ([ .[] | select((.cost_usd | num | not) or .cost_usd < 0) ] | length),
  cost_sum: ([ .[].cost_usd | select(num) ] | add // 0),
  no_trace: ([ .[] | select((.trace_id | type) != "string" or .trace_id == "") ] | length),
  no_cite: ([ .[] | select(.citations == null) ] | length)
}'
# runs_check DIR EXPERIMENT NCASES NRUNS IDS_FILE [opts]
#   IDS_FILE: the exact case IDs expected ("" to skip). opts: "nocite" (citations may be null)
runs_check() {
  local dir="$1" exp="$2" nc="$3" nr="$4" ids="$5" opts="${6:-}" f arm s e=0 v c x miss=0
  f="$dir/runs.jsonl"; arm="$(basename "$dir")"
  [ -s "$f" ] || { why "missing $f"; return 1; }
  not_ignored "$f" || { why "$f is ignored by git; results are evidence and must be committed"; return 1; }
  s="$(jq -sc --argjson F "$RUN_FIELDS" --arg exp "$exp" --arg arm "$arm" "$_RUNS_JQ" < "$f")" \
    || { why "$f has a line that is not a JSON object"; return 1; }
  echo "summary of $f: $s"
  v="$(jq -r '.missing | join(",")' <<< "$s")"; [ -z "$v" ] || { why "$f: records lack fields: $v"; e=1; }
  [ "$(jq -r .cases <<< "$s")" = "$nc" ] || { why "$f: $(jq -r .cases <<< "$s") cases, expected $nc"; e=1; }
  [ "$(jq -r .lines <<< "$s")" = "$((nc * nr))" ] || { why "$f: $(jq -r .lines <<< "$s") records, expected $((nc * nr))"; e=1; }
  [ "$(jq -r .dup <<< "$s")" = 0 ] || { why "$f: the same case and run recorded twice"; e=1; }
  [ "$(jq -c .rpc <<< "$s")" = "[$nr]" ] || { why "$f: runs per case are $(jq -c .rpc <<< "$s"), expected $nr each"; e=1; }
  [ "$(jq -r .bad_exp <<< "$s")" = 0 ] || { why "$f: experiment field is not '$exp'"; e=1; }
  [ "$(jq -r .bad_arm <<< "$s")" = 0 ] || { why "$f: arm field is not '$arm'"; e=1; }
  [ "$(jq -r .bad_mode <<< "$s")" = 0 ] || { why "$f: records whose model_mode isn't live"; e=1; }
  [ "$(jq -r .bad_pass <<< "$s")" = 0 ] || { why "$f: pass is not a boolean"; e=1; }
  [ "$(jq -r .pass_wo_reward <<< "$s")" = 0 ] || { why "$f: runs marked pass whose benchmark reward isn't 1"; e=1; }
  [ "$(jq -r .bad_metric <<< "$s")" = 0 ] || { why "$f: tool metrics outside 0..1"; e=1; }
  [ "$(jq -r .bad_duration <<< "$s")" = 0 ] || { why "$f: duration_s missing or not positive"; e=1; }
  [ "$(jq -r .bad_cost <<< "$s")" = 0 ] || { why "$f: cost_usd missing or negative"; e=1; }
  jq -e '.cost_sum > 0' <<< "$s" > /dev/null || { why "$f: live runs that cost nothing"; e=1; }
  [ "$(jq -r .no_trace <<< "$s")" = 0 ] || { why "$f: runs without a trace_id"; e=1; }
  if [[ "$opts" != *nocite* ]]; then
    [ "$(jq -r .no_cite <<< "$s")" = 0 ] || { why "$f: runs where the citation check didn't run (citations is null)"; e=1; }
  fi
  if [ -n "$ids" ]; then
    jq -r '.case_id' < "$f" | sort -u > "$TMP/got_ids"
    cmp -s "$TMP/got_ids" "$ids" || { why "$f: case IDs differ from the expected set ($(comm -3 "$TMP/got_ids" "$ids" | wc -l) differ)"; e=1; }
  fi
  while IFS= read -r x; do
    [ -f "$dir/transcripts/$x.json" ] || miss=$((miss+1))
  done < <(jq -r '"\(.case_id)-\(.run)"' < "$f")
  [ "$miss" -eq 0 ] || { why "$dir: $miss runs have no transcripts/<case>-<run>.json"; e=1; }
  jq -e . < "$dir/meta.json" > /dev/null 2>&1 || { why "$dir/meta.json missing or not JSON"; e=1; }
  while IFS= read -r c; do
    is_ancestor "$c" || { why "$f: commit '$c' is not an ancestor of HEAD"; e=1; }
  done < <(jq -r '.commit' < "$f" | sort -u)
  return "$e"
}

# ---------------------------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------------------------
# decision_ok NNN: one page with the five parts, whose evidence links files that exist under results/
decision_ok() {
  local n="$1" fs f h miss=() links l e=0
  fs=(docs/decisions/"$n"-*.md); f="${fs[0]}"
  [ -f "$f" ] || { why "no docs/decisions/$n-*.md"; return 1; }
  [ "${#fs[@]}" -eq 1 ] || { why "more than one record numbered $n"; return 1; }
  for h in 'context' 'options?' 'evidence' 'decision' 'what would change'; do
    grep -qiE "^(#+[[:space:]]*|\*\*|__)?[[:space:]]*${h}" "$f" || miss+=("$h")
  done
  [ ${#miss[@]} -eq 0 ] || { why "$f lacks parts: ${miss[*]}"; e=1; }
  links="$(grep -oE 'results/[A-Za-z0-9_./-]+' "$f" | sed -E 's/[.,;:)]+$//' | sort -u)"
  [ -n "$links" ] || { why "$f links no file under results/"; return 1; }
  while IFS= read -r l; do
    [ -e "$l" ] || { why "$f links $l, which doesn't exist"; e=1; }
  done <<< "$links"
  return "$e"
}
# ci_evidence M: docs/evidence/ci/M.json says CI passed on an ancestor commit, and GitHub agrees
ci_evidence() {
  local f="docs/evidence/ci/$1.json" c url id repo
  [ -s "$f" ] || { why "missing $f (make ci-push)"; return 1; }
  jq -e '.conclusion == "success"' < "$f" > /dev/null || { why "$f: conclusion is not success"; return 1; }
  c="$(jq -r '.commit // empty' < "$f")"
  is_ancestor "$c" || { why "$f: commit '$c' is not an ancestor of HEAD"; return 1; }
  jq -e '[.. | strings | select(test("^(failure|failed|cancelled|timed_out|skipped|action_required)$"; "i"))] | length == 0' < "$f" > /dev/null \
    || { why "$f: a job did not succeed"; return 1; }
  jq -e '[.. | select(. == "success" or . == true)] | length >= 5' < "$f" > /dev/null \
    || { why "$f: fewer than four must-have job results recorded as passed"; return 1; }
  url="$(jq -r '.run_url // empty' < "$f")"
  [[ "$url" =~ ^https://github\.com/([^/]+/[^/]+)/actions/runs/([0-9]+) ]] || { why "$f: run_url isn't a GitHub Actions run"; return 1; }
  repo="${BASH_REMATCH[1]}"; id="${BASH_REMATCH[2]}"
  gh run view "$id" -R "$repo" --json conclusion,headSha < /dev/null > "$TMP/run.json" 2>&1 \
    || gh run view "$id" -R "$repo" --json conclusion,headSha < /dev/null > "$TMP/run.json" 2>&1 \
    || { why "gh run view $id failed"; return 1; }
  jq -e --arg c "$c" '.headSha as $h | (.conclusion == "success") and (($h | startswith($c)) or ($c | startswith($h)))' \
    < "$TMP/run.json" > /dev/null || { why "GitHub says run $id did not succeed on commit $c"; return 1; }
}
# alerts_documented MIN [name...]: docs/alerts.md shows at least MIN alerts firing, each with time,
# screenshot, trace and resolution, including the named ones
alerts_documented() {
  py "$@" << 'PY'
import os, re, sys
need = int(sys.argv[1]); required = [a.lower() for a in sys.argv[2:]]
NAMES = ["tool failures", "slow turns", "escalation spike", "possible attack", "input drift", "cost"]
p = "docs/alerts.md"
if not os.path.exists(p):
    print("FAIL: docs/alerts.md is missing"); sys.exit(1)
lines = open(p, encoding="utf-8").read().splitlines()
heads = [(i, len(m.group(1)), m.group(2)) for i, l in enumerate(lines) for m in [re.match(r"^(#{1,6})\s+(.*)", l)] if m]
documented, bad = set(), 0
for k, (i, lvl, title) in enumerate(heads):
    name = next((n for n in NAMES if n in title.lower()), None)
    if not name:
        continue
    end = next((j for (j, l2, _) in heads[k + 1:] if l2 <= lvl), len(lines))
    body = "\n".join(lines[i + 1:end])
    probs = []
    if not re.search(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", body): probs.append("time")
    imgs = re.findall(r"!\[[^\]]*\]\(([^)\s]+)", body) + re.findall(r"\(([^)\s]+\.(?:png|jpe?g|webp))\)", body)
    if not any(os.path.exists(os.path.normpath(os.path.join("docs", x))) or os.path.exists(os.path.normpath(x.lstrip("/"))) for x in imgs):
        probs.append("screenshot that exists")
    if not re.search(r"\b[0-9a-f]{32}\b", body): probs.append("trace ID")
    if not re.search(r"(?i)resol", body): probs.append("resolution")
    if probs:
        print(f"FAIL: alert '{name}' lacks: {', '.join(probs)}")
    else:
        documented.add(name)
print(f"documented alerts: {len(documented)}")
missing = [r for r in required if r not in documented]
if len(documented) < need:
    print(f"FAIL: {len(documented)} alerts documented with all four parts, need {need}"); bad = 1
if missing:
    print(f"FAIL: not documented: {', '.join(missing)}"); bad = 1
sys.exit(bad)
PY
}

# protected_changes FILE: after its first commit, every change to FILE comes with a decision
# record in the same commit (spec/01-contracts.md section 10, "Protected files")
protected_changes() {
  local f="$1" c first e=0
  [ -f "$f" ] || { why "missing $f"; return 1; }
  first="$(git log --format=%H --follow -- "$f" | tail -1)"
  while IFS= read -r c; do
    [ -n "$c" ] && [ "$c" != "$first" ] || continue
    git show --name-only --format= "$c" | grep -q '^docs/decisions/' || { why "commit ${c:0:10} changed $f without a decision record"; e=1; }
  done < <(git log --format=%H --follow -- "$f")
  if [ -n "$first" ] && ! git diff --quiet HEAD -- "$f"; then
    git status --porcelain -- docs/decisions | grep -q . || { why "uncommitted change to $f without a decision record"; e=1; }
  fi
  return "$e"
}

# ---------------------------------------------------------------------------------------------
# Honest reporting (spec/03-traceability.md section 6)
# ---------------------------------------------------------------------------------------------
# check_credits: no document credits an author, reviewer or user who isn't recorded in results.
# Recorded names: reviewer columns of evals/judge/labels.csv, participants under results/users/,
# personas under results/personas/. Also: user counts in documents equal the sessions on disk,
# and the "reviewed and corrected by" wording appears only when a review is recorded.
check_credits() {
  local docs authors
  docs="$(git ls-files -co --exclude-standard -- 'docs/*.md' '*DATASET_CARD*.md' 'README.md' 2> /dev/null \
          | tr -d '\r' | grep -viE 'third_party|\.tmpl\.' | sort -u)"
  if [ -z "$docs" ]; then echo "no documents yet"; return 0; fi
  authors="$(git log --format='%an%n%cn' 2> /dev/null | tr -d '\r' | sort -u | tr '\n' '|')"
  # shellcheck disable=SC2086
  py "$authors" $docs << 'PY'
import csv, glob, json, os, re, sys
authors, docs = sys.argv[1], sys.argv[2:]
def words(s):
    return {w.lower() for w in re.findall(r"[^\W\d_]{2,}", s or "")}
NOT_PEOPLE = {"claude", "code", "bot", "github", "actions", "dependabot", "noreply", "anthropic", "users", "web", "flow"}
PERSONS = ({"omar", "mohamad", "shafiy"} | {w for a in authors.split("|") for w in words(a) if len(w) >= 3}) - NOT_PEOPLE

recorded, reviewed = set(), False
if os.path.exists("evals/judge/labels.csv"):
    with open("evals/judge/labels.csv", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        cols = [c for c in (rd.fieldnames or []) if re.match(r"(?i)review", c or "")]
        names = [c for c in cols if re.search(r"(?i)^reviewer(_name)?$|reviewed_by", c)]
        for row in rd:
            if any((row.get(c) or "").strip() for c in cols):
                reviewed = True
            for c in names:
                recorded |= words(row.get(c))
def walk(o, keyre):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str) and re.search(keyre, k):
                yield v
            else:
                yield from walk(v, keyre)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v, keyre)
def load(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None
user_sessions = [d for d in glob.glob("results/users/*") if os.path.isdir(d)]
for p in glob.glob("results/users/**/*.json", recursive=True):
    for v in walk(load(p), r"(?i)(name|participant|tester|user)$"):
        recorded |= words(v)
for p in glob.glob("results/personas/**/*.json", recursive=True):
    for v in walk(load(p), r"(?i)^persona(_name)?$"):
        recorded |= words(v)

vocab = set()
for pat in ["HANDOFF.md", "SPEC.md", "CLAUDE.md", "spec/*.md", "plans/*.md", ".claude/agents/*.md", "THIRD_PARTY.md",
            "docs/decisions/101-*.md", "build/config.sh", ".env.example", "evals/claims.yaml", "pyproject.toml", "web/package.json"]:
    for p in glob.glob(pat):
        try:
            vocab |= words(open(p, encoding="utf-8", errors="ignore").read())
        except Exception:
            pass
vocab -= PERSONS

CREDIT = re.compile(r"(?i)\b(review\w*|correct(ed|s|ions?)?|test(ed|s|ing)?|label\w*|annotat\w*|author\w*|wr(ote|itten)|check(ed|s)|approv\w*|validat\w*|verif\w*|interview\w*|evaluat\w*|draft\w*|tri(ed|es)|creat\w*|design\w*|buil(t|ds)|contribut\w*|thank\w*|acknowledg\w*|credit\w*)\b")
NEG = re.compile(r"(?i)\b(not|no|never|nobody|none|without|await\w*|pending|until|unless|if|once|when|would|will|can|could|may|might|should|must|hasn't|haven't|hadn't|didn't|isn't|wasn't|won't|cannot|can't)\b")
BYNAME = re.compile(r"\b(?i:reviewed|corrected|tested|labell?ed|annotated|authored|written|checked|approved|validated|verified|interviewed|evaluated|drafted|tried|conducted|performed|created|designed|built)\s+(?i:and\s+\w+\s+)?(?i:by)\s+(?:(?:Dr|Mr|Mrs|Ms|Prof)\.?\s+)?([A-Z][a-z]+)")
NUM = r"(\d+|zero|no|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
NUMW = dict(zero=0, no=0, one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, nine=9, ten=10, eleven=11, twelve=12)
UC = [re.compile(r"(?i)\b" + NUM + r"\s+(?:real\s+|human\s+)?(?:users|participants|people|testers)\s+(?:have\s+|had\s+)?(?:tested|tried|used|took part|participated|completed|evaluated)"),
      re.compile(r"(?i)\b(?:tested|tried|evaluated)\s+(?:it\s+|the app\s+|teller\s+)?(?:with|by)\s+" + NUM + r"\s+(?:real\s+|human\s+)?(?:users|participants|people|testers)")]
USERTEST = re.compile(r"(?i)\b(user|usability)\s+(test|tests|testing|study|studies)\b")

problems = 0
def fail(msg):
    global problems
    problems += 1
    print("FAIL: " + msg)
for d in docs:
    try:
        text = open(d, encoding="utf-8").read()
    except Exception:
        continue
    card = "DATASET_CARD" in d
    fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        here = f"{d}:{n}"
        named = words(line) & PERSONS
        if card and named:
            fail(f"{here} names a person ({', '.join(sorted(named))}); the dataset card names no person")
        elif named and CREDIT.search(line) and not NEG.search(line):
            for p in sorted(named - recorded):
                fail(f"{here} credits {p.title()}, who is not recorded in results")
        for m in BYNAME.finditer(line):
            who = m.group(1).lower()
            if NEG.search(line) or who in recorded or (who in vocab and who not in PERSONS):
                continue
            fail(f"{here} credits '{m.group(1)}', who is not recorded in results")
        if not re.search(r"(?i)simulat|persona", line):
            for rx in UC:
                for m in rx.finditer(line):
                    v = m.group(1).lower()
                    k = int(v) if v.isdigit() else NUMW[v]
                    if k != len(user_sessions):
                        fail(f"{here} reports {k} real users; results/users/ holds {len(user_sessions)} sessions")
        if not reviewed and re.search(r"(?i)reviewed and corrected by", line) and not NEG.search(line):
            fail(f"{here} says labels were reviewed, but no review is recorded in evals/judge/labels.csv")
        if d.endswith("usability.md") and USERTEST.search(line) and not re.search(r"(?i)simulat|\bnot\b|\bno\b|instead|rather than", line):
            fail(f"{here} calls the simulated walkthroughs user tests")
print(f"documents checked: {len(docs)}; recorded names: {len(recorded)}; user sessions: {len(user_sessions)}; problems: {problems}")
sys.exit(1 if problems else 0)
PY
}
AI_TAG_RE='(\bai|\bllm|\bclaude|\bgpt|\bmodel)[- ](generated|made|authored|written)\b|generated (by|with|using) (an? )?(ai|llm|claude|gpt|chatgpt|language model)\b|(made|written|created) (by|with) (an? )?(ai|claude|chatgpt|gpt)\b'
# check_no_ai_tags path...: no "AI-made" tags in these files (the process is described once, in Methods)
check_no_ai_tags() {
  local n
  n="$(git grep --untracked -I -i -l -E "$AI_TAG_RE" -- "$@" ':!**/node_modules/**' ':!**/*.lock' \
        ':!**/pnpm-lock.yaml' ':!**/package-lock.json' 2> /dev/null | wc -l)"
  echo "files with an AI-made tag: $n"
  [ "$n" -eq 0 ] || { why "$n files carry an AI-made tag (git grep -ilE on the pattern in lib.sh shows them)"; return 1; }
}

# ---------------------------------------------------------------------------------------------
# Held-out independence. Reads the vault only to compare hashes and to look for leaked text;
# prints counts only.
# ---------------------------------------------------------------------------------------------
_distinct_lines() {   # file... -> long, distinctive text lines (keys, quotes and comments stripped)
  sed -E 's/\r$//; s/[[:space:]]+#.*$//; s/^[[:space:]]*(- )?//; s/^[A-Za-z_][A-Za-z0-9_]*:[[:space:]]*//; s/^["'\''](.*)["'\'']$/\1/' "$@" 2> /dev/null \
    | awk 'length($0) >= 60' | sort -u
}
_drop_shared() {      # remove patterns that also appear in the public format files the author kit is made from
  local pats="$1" f
  for f in evals/cases/TEMPLATE.yaml docs/CASE_GUIDE.md evals/kit/*; do
    [ -f "$f" ] && grep -ohF -f "$pats" "$f" 2> /dev/null
  done | sort -u > "$pats.shared"
  grep -vxF -f "$pats.shared" "$pats" > "$pats.tmp"; mv "$pats.tmp" "$pats"
}
# heldout_not_leaked [TREE]: no held-out text in tracked files (of TREE when given)
heldout_not_leaked() {
  local tree="${1:-}" src pats="$TMP/heldout.pats" n
  if [ -n "$tree" ]; then src=(evals/cases/heldout); else src=("$VAULT/sealed"); fi
  [ -d "${src[0]}" ] || { why "${src[0]} doesn't exist"; return 1; }
  find "${src[0]}" -type f > "$TMP/heldout.files"
  [ -s "$TMP/heldout.files" ] || { why "no held-out files to compare"; return 1; }
  # shellcheck disable=SC2046
  _distinct_lines $(cat "$TMP/heldout.files") > "$pats"
  _drop_shared "$pats"
  echo "distinctive held-out lines: $(wc -l < "$pats")"
  [ -s "$pats" ] || { why "no distinctive lines found in the held-out files"; return 1; }
  if [ -n "$tree" ]; then
    n="$(git grep -F -I -c -f "$(winpath "$pats")" "$tree" -- . ':!evals/cases/heldout' ':!evals/cases/index.csv' 2> /dev/null | wc -l)"
  else
    n="$(git grep --untracked -F -I -c -f "$(winpath "$pats")" -- . ':!evals/cases/heldout' ':!evals/cases/index.csv' ':!build/logs' 2> /dev/null | wc -l)"
  fi
  echo "files holding held-out text: $n"
  [ "$n" -eq 0 ] || { why "$n files outside evals/cases/heldout contain held-out case text"; return 1; }
}

# ---------------------------------------------------------------------------------------------
# A stack started from a clean copy (tracked and unignored files only, no .env, no key)
# ---------------------------------------------------------------------------------------------
STACK_DIR=""
STACK_PROJECT="teller-accept-$(printf '%s' "$MS" | tr 'A-Z' 'a-z')"
GP=23001
clean_copy() {
  mkdir -p "$1" || return 1
  git ls-files -co --exclude-standard -z | tar --null --ignore-failed-read -T - -cf - 2> /dev/null | tar -xf - -C "$1"
}
sct() {   # sct SECONDS compose-args...: docker compose in the clean copy, with no key in the environment
  local secs="$1"; shift
  ( cd "$STACK_DIR" && env -u ANTHROPIC_API_KEY -u OPENAI_API_KEY -u GEMINI_API_KEY -u MISTRAL_API_KEY \
      -u OPENROUTER_API_KEY -u GROQ_API_KEY -u XAI_API_KEY -u MODEL_MODE -u TELLER_BUDGET_USD \
      COMPOSE_PROJECT_NAME="$STACK_PROJECT" WEB_PORT=23000 API_PORT=28000 GRAFANA_PORT="$GP" \
      timeout "$secs" docker compose "$@" )
}
sc() { sct 600 "$@"; }
stack_up() {
  STACK_DIR="$TMP/clone"
  clean_copy "$STACK_DIR" || { why "could not copy the repo"; return 1; }
  [ -f "$STACK_DIR/docker-compose.yml" ] || [ -f "$STACK_DIR/compose.yaml" ] || { why "no compose file"; return 1; }
  [ ! -e "$STACK_DIR/.env" ] || { why "a clean copy contains .env"; return 1; }
  defer 'sc down -v --remove-orphans'
  sc down -v --remove-orphans > /dev/null 2>&1
  if ! sct 1500 up -d --wait --wait-timeout 1200; then
    sc ps -a; sc logs --tail 40; why "docker compose up --wait did not end healthy"; return 1
  fi
}
SERVICES="web api worker mcp-bank postgres lgtm simulator"
stack_healthy() {
  local s id st e=0
  for s in $SERVICES; do
    id="$(sc ps -q "$s" 2> /dev/null | tr -d '\r' | head -1)"
    [ -n "$id" ] || { why "$s is not running"; e=1; continue; }
    st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}no health check{{end}}' "$id" | tr -d '\r')"
    [ "$st" = healthy ] || { why "$s: $st"; e=1; }
  done
  return "$e"
}
# The repo's own stack, for checks that need make targets running in the dev image.
real_stack_up() {
  if [ -f .env ] && grep -qiE '^[[:space:]]*MODEL_MODE[[:space:]]*=[[:space:]]*["'\'']?live' .env; then
    why ".env sets MODEL_MODE=live; acceptance won't start a stack that spends money"; return 1
  fi
  timeout 1500 env -u MODEL_MODE docker compose up -d --wait --wait-timeout 1200
}
spsql() { sc exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -At -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"'; }
rpsql() { docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -At -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"'; }

# Grafana and its data-source proxy (spec/01-contracts.md section 13)
G_AUTH=()
graf_init() {
  local u="http://localhost:$GP" c i p1 p2
  for i in $(seq 1 60); do curl -fsS "$u/api/health" > /dev/null 2>&1 && break; sleep 5; done
  if curl -fsS "$u/api/search?limit=1" > /dev/null 2>&1; then G_AUTH=(); return 0; fi
  p1="$(sc exec -T lgtm sh -c 'printenv GF_SECURITY_ADMIN_PASSWORD' 2> /dev/null | tr -d '\r')"
  p2="$(sc exec -T lgtm sh -c 'cat "$GF_SECURITY_ADMIN_PASSWORD__FILE"' 2> /dev/null | tr -d '\r')"
  for c in "admin:admin" "admin:$p1" "admin:$p2"; do
    [ "$c" = "admin:" ] && continue
    if curl -fsS -u "$c" "$u/api/search?limit=1" > /dev/null 2>&1; then G_AUTH=(-u "$c"); return 0; fi
  done
  why "Grafana's API answers neither anonymously nor with the admin password"; return 1
}
gget()  { curl -fsS --max-time 60 "${G_AUTH[@]}" "http://localhost:$GP$1"; }
gpost() { curl -fsS --max-time 120 "${G_AUTH[@]}" -H 'Content-Type: application/json' -X POST --data-binary @- "http://localhost:$GP$1"; }
uri()   { jq -rn --arg q "$1" '$q | @uri'; }
ds_uid() { gget /api/datasources | jq -r --arg t "$1" '[.[] | select(.type == $t)][0].uid // empty'; }
prom()  { local u; u="$(ds_uid prometheus)"; [ -n "$u" ] || return 1; gget "/api/datasources/proxy/uid/$u/api/v1/query?query=$(uri "$1")"; }
prom_sum() { prom "$1" | jq -r '[.data.result[]?.value[1] | tonumber] | add // 0 | floor'; }
# wait_sessions N SECONDS: Prometheus counts at least N conversations
wait_sessions() {
  local want="$1" limit="$2" t0=$SECONDS n=0
  while :; do
    n="$(prom_sum 'sum(teller_conversations_total)' 2> /dev/null)"; n="${n:-0}"
    [ "$n" -ge "$want" ] 2> /dev/null && { echo "conversations counted: $n"; return 0; }
    [ $((SECONDS - t0)) -ge "$limit" ] && { why "only $n conversations counted after ${limit}s (need $want)"; return 1; }
    sleep 20
  done
}
_PANELS_JQ='
(.dashboard // .) as $d
| ($d.templating.list // []) as $vars
| [ $d.panels[]? | if .type == "row" then (.panels[]?) else . end ]
| .[]
| { title: (.title // "untitled"),
    since: (([.. | objects | .teller_since? | select(. != null) | tostring][0])
            // ([.. | strings | capture("teller_since[:= ]+(?<m>M[0-9]+)") | .m][0]) // null),
    ds: .datasource,
    targets: [ .targets[]? | select(.hide != true) ],
    vars: [ $vars[] | {name, current, query} ] }'
_QUERY_JQ='
def dsfor($ref; $all):
  if ($ref | type) == "string" then ([ $all[] | select(.name == $ref or .uid == $ref) ][0])
  elif ($ref | type) == "object" then
    (if (($ref.uid // "") | test("^\\$|^$")) then ([ $all[] | select(.type == $ref.type) ][0])
     else (([ $all[] | select(.uid == $ref.uid) ][0]) // ([ $all[] | select(.type == $ref.type) ][0])) end)
  else ([ $all[] | select(.isDefault == true) ][0]) end;
def varval($v): (($v.current.value // $v.query // "") | if type == "array" then join("|") else tostring end)
  | if . == "$__all" or . == "" or . == "All" then ".*" else . end;
def subst($vars):
  tojson
  | gsub("=~?\\\\\"\\$\\{?[A-Za-z_][A-Za-z0-9_]*(:[a-z]+)?\\}?\\\\\""; "=~\\\".*\\\"")
  | gsub("\\$\\{?__rate_interval\\}?"; "5m")
  | gsub("\\$\\{?__interval(_ms)?\\}?"; "1m")
  | gsub("\\$\\{?__range(_s|_ms)?\\}?"; "6h")
  | gsub("\\$\\{?__auto\\}?"; "1m")
  | reduce ($vars[]) as $v (.; gsub("\\$\\{" + $v.name + "(:[a-z]+)?\\}|\\$" + $v.name + "\\b"; (varval($v) | tojson | .[1:-1])))
  | gsub("\\$\\{?[A-Za-z_][A-Za-z0-9_]*(:[a-z]+)?\\}?"; ".*")
  | fromjson;
. as $p | $p.targets[$i] as $t | dsfor(($t.datasource // $p.ds); $all) as $ds
| if $ds == null then empty else
  { queries: [ ($t | subst($p.vars)) + { refId: "A", datasource: { uid: $ds.uid, type: $ds.type }, intervalMs: 60000, maxDataPoints: 300 } ],
    from: "now-6h", to: "now" } end'
# panels_return_data MAXM: every dashboard panel tagged with milestone <= MAXM returns data
panels_return_data() {
  local maxm="$1" f p dss since title ntg i q r got total=0 fails=0 untagged=0
  dss="$(gget /api/datasources)" || { why "cannot list Grafana data sources"; return 1; }
  for f in ops/grafana/dashboards/*.json; do
    [ -f "$f" ] || continue
    while IFS= read -r p; do
      title="$(jq -r .title <<< "$p")"
      since="$(jq -r '.since // ""' <<< "$p" | grep -oE '[0-9]+' | head -1)"
      if [ -z "$since" ]; then why "panel '$title' in $f has no teller_since tag"; untagged=$((untagged+1)); continue; fi
      [ "$since" -le "$maxm" ] || continue
      ntg="$(jq '.targets | length' <<< "$p")"
      [ "$ntg" -gt 0 ] || continue
      total=$((total+1)); got=0
      for ((i=0; i<ntg; i++)); do
        q="$(jq -c --argjson all "$dss" --argjson i "$i" "$_QUERY_JQ" <<< "$p" 2> /dev/null)"
        [ -n "$q" ] || continue
        if r="$(gpost /api/ds/query <<< "$q" 2> /dev/null)" &&
           jq -e '[.results[]?.frames[]?.data.values[]? | length] | (max // 0) > 0' <<< "$r" > /dev/null 2>&1; then
          got=1; break
        fi
      done
      [ "$got" = 1 ] || { why "panel '$title' ($f, tagged M$since) returns no data"; fails=$((fails+1)); }
    done < <(jq -c "$_PANELS_JQ" < "$f")
  done
  echo "panels queried: $total; without data: $fails; untagged: $untagged"
  [ "$total" -gt 0 ] && [ "$fails" -eq 0 ] && [ "$untagged" -eq 0 ]
}
EMAIL_RE='[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
# telemetry_has_no_pii: no e-mail address in Loki, Tempo or Prometheus, and each store holds data
telemetry_has_no_pii() {
  local uid lab now start n e=0 ids t traces=0 hits=0
  now="$(date +%s)"; start=$((now - 21600))
  uid="$(ds_uid loki)"
  if [ -z "$uid" ]; then why "no Loki data source"; e=1; else
    lab="$(gget "/api/datasources/proxy/uid/$uid/loki/api/v1/labels?start=${start}000000000&end=${now}000000000" | jq -r '.data[]? | select(. != "__name__")' | head -1)"
    if [ -z "$lab" ]; then why "Loki holds no logs"; e=1; else
      n="$(gget "/api/datasources/proxy/uid/$uid/loki/api/v1/query_range?query=$(uri "{$lab=~\".+\"}")&start=${start}000000000&end=${now}000000000&limit=50" | jq '[.data.result[]?.values[]?] | length')"
      [ "${n:-0}" -gt 0 ] || { why "Loki returned no log lines"; e=1; }
      n="$(gget "/api/datasources/proxy/uid/$uid/loki/api/v1/query_range?query=$(uri "{$lab=~\".+\"} |~ \`$EMAIL_RE\`")&start=${start}000000000&end=${now}000000000&limit=1000" | jq '[.data.result[]?.values[]?] | length')"
      echo "Loki lines with an e-mail address: ${n:-unknown}"
      [ "${n:-1}" -eq 0 ] || { why "Loki holds ${n:-?} log lines containing an e-mail address"; e=1; }
    fi
  fi
  uid="$(ds_uid tempo)"
  if [ -z "$uid" ]; then why "no Tempo data source"; e=1; else
    ids="$(gget "/api/datasources/proxy/uid/$uid/api/search?limit=60&start=$start&end=$now" | jq -r '.traces[]?.traceID')"
    for t in $ids; do
      traces=$((traces+1))
      gget "/api/datasources/proxy/uid/$uid/api/traces/$t" > "$TMP/trace.json" 2> /dev/null || continue
      grep -qE "$EMAIL_RE" "$TMP/trace.json" && hits=$((hits+1))
    done
    echo "traces read: $traces; with an e-mail address: $hits"
    [ "$traces" -gt 0 ] || { why "Tempo holds no traces"; e=1; }
    [ "$hits" -eq 0 ] || { why "$hits traces contain an e-mail address"; e=1; }
  fi
  uid="$(ds_uid prometheus)"
  if [ -z "$uid" ]; then why "no Prometheus data source"; e=1; else
    gget "/api/datasources/proxy/uid/$uid/api/v1/series?match%5B%5D=$(uri '{__name__=~"teller_.+"}')&start=$start&end=$now" > "$TMP/series.json" \
      || { why "Prometheus series query failed"; e=1; }
    n="$(jq '.data | length' < "$TMP/series.json" 2> /dev/null)"
    [ "${n:-0}" -gt 0 ] || { why "Prometheus holds no teller_ series"; e=1; }
    if grep -qE "$EMAIL_RE" "$TMP/series.json"; then why "a Prometheus label holds an e-mail address"; e=1; fi
    n="$(jq -r '[.data[]? | keys[]] | unique | map(select(test("(?i)(conversation|customer|thread|session|user|trace|case)_?id"))) | join(",")' < "$TMP/series.json")"
    [ -z "$n" ] || { why "metric labels use IDs: $n (IDs belong in traces)"; e=1; }
  fi
  return "$e"
}
# metrics_present name...: Prometheus knows each metric (histograms by their _bucket/_count series)
metrics_present() {
  local uid names m miss=()
  uid="$(ds_uid prometheus)"; [ -n "$uid" ] || { why "no Prometheus data source"; return 1; }
  names="$(gget "/api/datasources/proxy/uid/$uid/api/v1/label/__name__/values" | jq -r '.data[]?')"
  for m in "$@"; do grep -qE "^${m}(_bucket|_count|_sum|_total)?$" <<< "$names" || miss+=("$m"); done
  [ ${#miss[@]} -eq 0 ] || { why "metrics with no data in Prometheus: ${miss[*]}"; return 1; }
}

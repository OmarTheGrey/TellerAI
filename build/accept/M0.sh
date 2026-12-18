#!/usr/bin/env bash
# M0 Foundation.
# Accept when: a clean clone starts with `docker compose up` and no key, and a planted fake secret
# is caught. Also (spec/02-milestones.md M0): the hook and the CI step both catch the secret,
# contract tests pass, the budget script refuses to pass its ceiling, build/logs is ignored.
# Must-haves: one-command start; no secrets in git.
. "$(dirname "$0")/lib.sh"

# --------------------------------------------------------------------------------------------
section "Repository rules"
makefile_rules() {
  grep -qE '^SHELL[[:space:]]*:?=[[:space:]]*bash[[:space:]]*$' Makefile || { why "Makefile lacks SHELL := bash"; return 1; }
  grep -qE '^export[[:space:]]+MSYS_NO_PATHCONV[[:space:]]*:?=[[:space:]]*1' Makefile || { why "Makefile doesn't export MSYS_NO_PATHCONV=1"; return 1; }
  local t; for t in setup check test secrets-staged secrets-history; do
    has_target "$t" || { why "no make target '$t'"; return 1; }
  done
}
chk "Makefile: bash, MSYS_NO_PATHCONV, and the setup/check/test/secret-scan targets" makefile_rules
env_ignored() {
  git check-ignore -q .env || { why ".env is not ignored"; return 1; }
  ! git ls-files --error-unmatch .env > /dev/null 2>&1 || { why ".env is tracked"; return 1; }
  [ -z "$(git log --all --format=%H -- .env | head -1)" ] || { why ".env appears in git history"; return 1; }
}
chk ".env is ignored and was never committed" env_ignored
chk "build/logs is ignored by git" git check-ignore -q build/logs/accept-probe.log
evidence_not_ignored() {
  local p e=0
  for p in results/x.json build/exam/x.json build/reviews/M0.md build/repairs/LOG.md docs/evidence/x.json; do
    if git check-ignore -q "$p"; then why "$p would be ignored; evidence must be committable"; e=1; fi
  done
  return "$e"
}
chk "evidence folders (results/, build/exam, build/reviews, build/repairs) are not ignored" evidence_not_ignored
python_pins() {
  git ls-files --error-unmatch uv.lock > /dev/null 2>&1 || { why "uv.lock is not committed"; return 1; }
  grep -qE 'requires-python[[:space:]]*=[[:space:]]*"[^"]*3\.12' pyproject.toml || { why "pyproject.toml doesn't pin Python 3.12"; return 1; }
  grep -q 'd92229001ad574251e4696545abcae1e74c3edaf' pyproject.toml uv.lock || { why "tau2-bench is not pinned to its commit"; return 1; }
}
chk "uv.lock committed; Python 3.12; tau2-bench pinned to d92229001" python_pins
_pinned_ref() { [[ "$1" == *@sha256:* ]] || [[ "${1##*/}" =~ :[^:]*[0-9]+\.[0-9]+ ]]; }
images_pinned() {
  local e=0 svc img f ref aliases
  docker compose --profile '*' config --format json > "$TMP/compose.json" 2> "$TMP/compose.err" \
    || { why "docker compose config failed"; return 1; }
  while read -r svc img; do
    [ -n "$svc" ] || continue
    if [ -z "$img" ]; then why "service $svc has neither image nor build"; e=1
    elif ! _pinned_ref "$img"; then why "service $svc uses '$img', not an exact version tag or digest"; e=1; fi
  done < <(jq -r '.services | to_entries[] | select(.value.build == null) | "\(.key) \(.value.image // "")"' < "$TMP/compose.json")
  while IFS= read -r f; do
    aliases="$(grep -iE '^[[:space:]]*FROM[[:space:]]' "$f" | grep -ioE '[[:space:]]AS[[:space:]]+[A-Za-z0-9_.-]+' | awk '{print tolower($2)}')"
    while read -r ref; do
      [ -n "$ref" ] || continue
      grep -qxF "$(printf '%s' "$ref" | tr 'A-Z' 'a-z')" <<< "$aliases" && continue
      [ "$ref" = scratch ] && continue
      _pinned_ref "$ref" || { why "$f uses '$ref', not an exact version tag or digest"; e=1; }
    done < <( { grep -iE '^[[:space:]]*FROM[[:space:]]' "$f" | sed -E 's/--platform=[^ ]+//I' | awk '{print $2}';
                grep -ioE 'COPY[[:space:]]+--from=[^ ]*[:/][^ ]*' "$f" | sed -E 's/.*--from=//I'; } | tr -d '\r')
  done < <(git ls-files -co --exclude-standard | grep -iE '(^|/)[^/]*dockerfile[^/]*$')
  return "$e"
}
chk "every image (compose and Dockerfiles) pinned to an exact version or digest" images_pinned

# --------------------------------------------------------------------------------------------
section "Contract tests and pins"
pt_suite "contract tests prove each benchmark fact (spec/01-contracts.md section 1)" \
  tests/test_contracts.py::test_domain_registered tests/test_contracts.py::test_task_and_document_counts \
  tests/test_contracts.py::test_grading_basis_counts tests/test_contracts.py::test_default_retrieval_is_not_offline \
  tests/test_contracts.py::test_visible_tools tests/test_contracts.py::test_hidden_tools \
  tests/test_contracts.py::test_wrapper_signature tests/test_contracts.py::test_locked_tool_needs_unlock \
  tests/test_contracts.py::test_failed_hidden_call_marks_database tests/test_contracts.py::test_unlock_does_not_mark_database \
  tests/test_contracts.py::test_integers_read_as_decimals tests/test_contracts.py::test_log_verification_signature \
  tests/test_contracts.py::test_time_verified_format tests/test_contracts.py::test_clock \
  tests/test_contracts.py::test_transfer_tool tests/test_contracts.py::test_customer_side_tools \
  tests/test_contracts.py::test_agent_base_class tests/test_contracts.py::test_run_config_fields \
  tests/test_contracts.py::test_registry tests/test_contracts.py::test_task_seed_and_documents_fields \
  tests/test_contracts.py::test_default_reward_basis tests/test_contracts.py::test_db_json_roundtrip \
  tests/test_contracts.py::test_language_packs tests/test_contracts.py::test_mcp_server_class \
  tests/test_contracts.py::test_red_team_names tests/test_contracts.py::test_gepa_optimize \
  tests/test_contracts.py::test_postgres_saver tests/test_contracts.py::test_interrupt_and_command \
  tests/test_pins.py::test_pinned_versions tests/test_pins.py::test_benchmark_installed_from_the_pinned_commit \
  tests/test_pins.py::test_bm25_extra_present
pins_installed() {
  py << 'PY'
import glob, re, sys
from importlib.metadata import version, distribution, PackageNotFoundError
PINS = {"langgraph": "1.3.4", "langgraph-checkpoint-postgres": "3.3.0", "mcp": "2.3.0", "deepeval": "4.3.7",
        "gepa": "0.1.4", "traceloop-sdk": "0.64.1", "presidio-analyzer": "2.2.366", "scipy": "1.18.1",
        "hypothesis": "6.177.1"}
notes = " ".join(open(p, encoding="utf-8", errors="ignore").read() for p in glob.glob("docs/decisions/1*.md"))
bad = 0
for name, want in PINS.items():
    try:
        got = version(name)
    except PackageNotFoundError:
        print(f"FAIL: {name} is not installed"); bad = 1; continue
    if got != want and not (name in notes and got in notes):
        print(f"FAIL: {name} {got} installed, pinned {want}, and no decision record explains it"); bad = 1
found = False
for dist in ("tau2", "tau2-bench", "tau2_bench"):
    try:
        if "d92229001ad574251e4696545abcae1e74c3edaf" in (distribution(dist).read_text("direct_url.json") or ""):
            found = True
    except PackageNotFoundError:
        pass
if not found:
    print("FAIL: tau2-bench is not installed from commit d92229001ad574251e4696545abcae1e74c3edaf"); bad = 1
import tau2  # noqa: F401
import rank_bm25  # noqa: F401  (the knowledge extra)
from mcp.server import MCPServer  # noqa: F401
from langgraph.checkpoint.postgres import PostgresSaver  # noqa: F401
from langgraph.types import interrupt, Command  # noqa: F401
import deepeval.red_team  # noqa: F401
from gepa import optimize  # noqa: F401
sys.exit(bad)
PY
}
chk "pinned packages installed in the dev image, benchmark from its commit, key imports work" pins_installed

# --------------------------------------------------------------------------------------------
section "Recorded mode (no key needed)"
pt_suite "recorded-mode tests" \
  tests/recorded::test_key_ignores_field_order tests/recorded::test_key_changes_with_content_and_ignores_unknown_fields \
  tests/recorded::test_store_roundtrip tests/recorded::test_bad_file_names_the_path \
  tests/recorded::test_hit_returns_recorded_reply tests/recorded::test_miss_is_404_and_says_where \
  tests/recorded::test_miss_makes_no_outbound_call tests/recorded::test_same_requests_twice_give_same_keys
recorded_probe() {
  py << 'PY'
import pathlib, socket, sys, tempfile
from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet
from teller.recorded.app import create_app
from starlette.testclient import TestClient
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
R = {"model": "m-accept", "messages": [{"role": "user", "content": "hello from acceptance"}], "temperature": 0}
R2 = {"temperature": 0, "messages": [{"content": "hello from acceptance", "role": "user"}], "model": "m-accept"}
OTHER = {"model": "m-accept", "messages": [{"role": "user", "content": "a request nobody recorded"}]}
if request_key(R) != request_key(R2):
    fail("the request key depends on field order")
if request_key(R) == request_key(OTHER):
    fail("different requests share a key")
P = {"id": "chatcmpl-accept", "object": "chat.completion",
     "choices": [{"index": 0, "message": {"role": "assistant", "content": "recorded hello"}, "finish_reason": "stop"}]}
path = pathlib.Path(tempfile.mkdtemp()) / "accept.jsonl.gz"
s = RecordingSet(path)
s.put(request_key(R), P, prompt_version="v000", tools_hash="h", profile={"pattern": "single"})
s.save()
client = TestClient(create_app([RecordingSet(path)]))
r = client.post("/v1/chat/completions", json=R)
if r.status_code != 200 or "recorded hello" not in r.text:
    fail(f"a recorded request did not replay (HTTP {r.status_code})")
def no_net(*a, **k):
    raise AssertionError("network used on a miss")
real = socket.socket.connect
socket.socket.connect = no_net
try:
    r = client.post("/v1/chat/completions", json=OTHER, headers={"x-teller-session": "s-accept", "x-teller-role": "planner"})
finally:
    socket.socket.connect = real
err = (r.json() or {}).get("error", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
if r.status_code != 404 or err.get("type") != "recording_miss":
    fail(f"an unknown request didn't fail as a recording miss (HTTP {r.status_code})")
for k, want in (("session", "s-accept"), ("role", "planner"), ("key", request_key(OTHER))):
    if err.get(k) != want:
        fail(f"the miss doesn't name its {k}")
if not err.get("set") or not err.get("closest_key"):
    fail("the miss doesn't name the recording set and the closest recorded request")
sys.exit(bad)
PY
}
chk "a recorded request replays; an unknown one fails by name, with no outbound call" recorded_probe

# --------------------------------------------------------------------------------------------
section "Budget ledger"
pt_suite "budget tests" \
  tests/test_budget.py::test_refuses_without_a_ceiling tests/test_budget.py::test_fifteen_percent_stays_unreserved \
  tests/test_budget.py::test_refusal_leaves_ledger_unchanged tests/test_budget.py::test_drop_plan_order \
  tests/test_budget.py::test_protected_row_that_cannot_run_is_code_3 tests/test_budget.py::test_final_is_never_cut_below_five_runs \
  tests/test_budget.py::test_rows_total_matches_the_spec tests/test_budget.py::test_record_then_status \
  tests/test_budget.py::test_truncated_last_line_is_skipped_with_a_warning
budget_probe() {
  py << 'PY'
import json, os, pathlib, subprocess, sys, tempfile
d = pathlib.Path(tempfile.mkdtemp())
(d / "costs.json").write_text(json.dumps({"workflow": 1.0, "single": 1.0, "multi": 1.0}))
bad = 0
def fail(m):
    global bad
    bad = 1
    print("FAIL: " + m)
def run(*args, ceiling):
    env = dict(os.environ, BUDGET_DIR=str(d), TELLER_BUDGET_USD=ceiling)
    return subprocess.run([sys.executable, "scripts/budget.py", *args], env=env, capture_output=True, text=True, timeout=120)
def snapshot():
    return {p.name: p.read_bytes() for p in d.iterdir() if p.is_file() and p.name != "costs.json"}
if run("reserve", "--row", "pilot", ceiling="").returncode != 2:
    fail("reserve without a ceiling did not exit 2")
before = snapshot()
r = run("reserve", "--row", "final", ceiling="1")
if r.returncode not in (2, 3):
    fail(f"reserving 720 conversations under a $1 ceiling exited {r.returncode}, not 2 or 3")
if snapshot() != before:
    fail("a refused reservation changed the ledger")
r = run("reserve", "--row", "pilot", "--conversations", "85", ceiling="100")
if r.returncode != 0:
    fail(f"reserving 85 of a $100 ceiling at $1 each was refused (exit {r.returncode})")
before = snapshot()
if run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100").returncode != 2:
    fail("a reservation into the last 15% was not refused with exit 2")
if snapshot() != before:
    fail("a refused reservation changed the ledger")
r = run("status", "--json", ceiling="100")
try:
    st = json.loads(r.stdout)
    if float(st.get("ceiling_usd")) != 100.0:
        fail("status --json doesn't report the ceiling")
except Exception:
    fail("status --json didn't print JSON")
sys.exit(bad)
PY
}
chk "budget.py refuses without a ceiling, refuses to pass it, keeps 15% back, and leaves the ledger alone when refusing" budget_probe

# --------------------------------------------------------------------------------------------
section "Supervisor targets print names, never keys"
ready_probe() {
  local d="$TMP/ready" tok out rc
  clean_copy "$d" || return 1
  tok="sk-test-ACCEPT$(rand_alnum 24)"
  printf 'ANTHROPIC_API_KEY = "%s"\r\nTELLER_BUDGET_USD=50\r\n' "$tok" > "$d/.env"
  out="$(cd "$d" && timeout 120 make -s ready 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] || { why "make ready failed with a key and a ceiling present (quotes, spaces, CRLF)"; return 1; }
  ! grep -qF "${tok:8}" <<< "$out" || { why "make ready printed key material"; return 1; }
  grep -q ANTHROPIC_API_KEY <<< "$out" || { why "make ready doesn't name the variables it found"; return 1; }
  printf 'TELLER_BUDGET_USD=\n' > "$d/.env"
  ! (cd "$d" && timeout 120 make -s ready > /dev/null 2>&1) || { why "make ready passed with no key and no ceiling"; return 1; }
}
chk "make ready reads .env with quotes, spaces and CRLF, prints names only, fails without a key and ceiling" ready_probe
allow_rule_probe() {
  local d="$TMP/allow" r before e=0
  clean_copy "$d" || return 1
  [ -f "$d/.claude/settings.json" ] || { why "no .claude/settings.json"; return 1; }
  before="$(sha256sum < "$d/.claude/settings.json")"
  for r in 'Bash(*)' 'Read(*)' 'Read(./.env)' 'Edit(./build/accept/**)' 'Read(~/.teller/**)' 'Edit(./evals/splits/**)'; do
    if (cd "$d" && timeout 120 make -s allow-rule RULE="$r" > /dev/null 2>&1); then why "make allow-rule accepted $r"; e=1; fi
  done
  [ "$before" = "$(sha256sum < "$d/.claude/settings.json")" ] || { why "a refused rule changed settings.json"; e=1; }
  return "$e"
}
chk "make allow-rule refuses wildcards and rules touching .env, the vault, build/accept or the splits" allow_rule_probe

# --------------------------------------------------------------------------------------------
section "CI workflow"
ci_workflow() {
  local f=.github/workflows/pr.yml e=0
  [ -f "$f" ] || { why "missing $f"; return 1; }
  grep -q 'pull_request' "$f" && grep -qE '^[[:space:]]*push' "$f" || { why "$f must run on pull requests and pushes"; e=1; }
  grep -q 'build/\*\*' "$f" && grep -q 'build/ci-\*\*' "$f" && grep -qE '\bmain\b' "$f" || { why "$f triggers must cover main, build/** and build/ci-**"; e=1; }
  grep -q 'make check' "$f" || { why "$f doesn't run make check"; e=1; }
  grep -qE 'secrets-history|gitleaks' "$f" || { why "$f has no secret scan"; e=1; }
  grep -qE 'compose up|tests/compose/up\.sh' "$f" || { why "$f doesn't start the stack on a clean runner"; e=1; }
  ! grep -qE '\$\{\{[[:space:]]*secrets\.' "$f" || { why "$f gives a job access to secrets"; e=1; }
  return "$e"
}
chk "pr.yml: triggers, make check, secret scan, clean-runner stack start, no secrets" ci_workflow

# --------------------------------------------------------------------------------------------
section "A planted fake secret is caught by the hook and by the CI scan"
chk "make secrets-history passes on the repo's real history" timeout 900 make secrets-history
planted_secret() {
  local d="$TMP/secret" hp hd e=0 aws gh hex
  clean_copy "$d" || return 1
  defer "(cd '$d' && docker compose down -v --remove-orphans)"
  ( cd "$d" && git init -q && git add -A && git -c user.name=accept -c user.email=accept@example.invalid \
      commit -qm base --no-verify ) || { why "could not create a scratch repository"; return 1; }
  ( cd "$d" && timeout 600 make -s secrets-staged ) || { why "make secrets-staged fails on a clean tree"; e=1; }
  aws="AKIA$(rand_upper 16)"; gh="ghp_$(rand_alnum 36)"; hex="$(LC_ALL=C tr -dc 'a-f0-9' < /dev/urandom | head -c 40)"
  printf 'aws_access_key_id = "%s"\ngithub_token = "%s"\napi_key = "%s"\n' "$aws" "$gh" "$hex" > "$d/settings_local.py"
  ( cd "$d" && git add settings_local.py )
  if ( cd "$d" && timeout 600 make -s secrets-staged ); then why "make secrets-staged passed with a staged secret"; e=1; fi
  if [ -f scripts/install_hooks.sh ]; then ( cd "$d" && bash scripts/install_hooks.sh )
  elif has_target install-hooks; then ( cd "$d" && make -s install-hooks )
  else
    hp="$(git config core.hooksPath)"
    if [ -n "$hp" ]; then ( cd "$d" && git config core.hooksPath "$hp" )
    else hd="$(git rev-parse --git-path hooks)"; [ -f "$hd/pre-commit" ] && cp "$hd/pre-commit" "$d/.git/hooks/pre-commit"; fi
  fi
  if ( cd "$d" && git -c user.name=accept -c user.email=accept@example.invalid commit -qm leak ); then
    why "the commit hook let a staged secret be committed"; e=1
  else
    ( cd "$d" && git -c user.name=accept -c user.email=accept@example.invalid commit -qm leak --no-verify )
  fi
  if ( cd "$d" && timeout 600 make -s secrets-history ); then why "make secrets-history (the CI scan) passed on a history holding a secret"; e=1; fi
  return "$e"
}
chk "a fake secret created now is caught when staged, by the commit hook, and by the history scan" planted_secret

# --------------------------------------------------------------------------------------------
section "A clean copy starts with docker compose up and no key"
chk "docker compose up --wait succeeds in a clean copy with no .env and no key" stack_up
chk "web, api, worker, mcp-bank, postgres, lgtm and simulator are all healthy" stack_healthy
chk "Grafana answers on its published port" curl -fsS --max-time 20 "http://localhost:$GP/api/health"
bank_unpublished() {
  local id; id="$(sc ps -q mcp-bank | tr -d '\r' | head -1)"; [ -n "$id" ] || { why "mcp-bank not running"; return 1; }
  docker inspect -f '{{json .NetworkSettings.Ports}}' "$id" | jq -e '[.[]? | select(. != null) | .[] | .HostPort] | length == 0' > /dev/null \
    || { why "mcp-bank publishes a host port"; return 1; }
}
chk "the bank server publishes no host port" bank_unpublished
generated_secrets() {
  local n v e=0 first
  for n in postgres_password gate_hmac_key operator_password hook_secret; do
    v="$(sc exec -T api cat "/run/teller-secrets/$n" 2> /dev/null | tr -d '\r\n')"
    [ -n "$v" ] || { why "/run/teller-secrets/$n is missing or empty in api"; e=1; continue; }
    if git grep -q -F -e "$v" -- . 2> /dev/null; then why "the generated $n appears in a tracked file"; e=1; fi
    [ "$n" = gate_hmac_key ] && first="$v"
  done
  [ -n "$first" ] || return 1
  sc restart api > /dev/null 2>&1
  [ "$first" = "$(sc exec -T api cat /run/teller-secrets/gate_hmac_key 2> /dev/null | tr -d '\r\n')" ] \
    || { why "the signing key changed on restart; it must be generated once"; e=1; }
  return "$e"
}
chk "passwords and keys are generated on first start, kept across a restart, and in no tracked file" generated_secrets

# --------------------------------------------------------------------------------------------
section "Checks and honest reporting"
chk "make check passes" make_check
chk "no document credits an author, reviewer or user who isn't recorded in results" check_credits

finish

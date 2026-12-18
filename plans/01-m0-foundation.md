# M0 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A repo where one command starts a healthy stack with no key, secrets can't be committed, every benchmark fact the design rests on is proven by a test, and the supervisor's checkpoint commands exist.

**Architecture:** All Python and Node work runs in one pinned `dev` image, reached through `make`. The stack is seven placeholder services with real health checks, to be replaced milestone by milestone. Recorded mode is a small OpenAI-compatible endpoint that replays replies by request hash.

**Tech Stack:** Docker Compose, GNU Make, Python 3.12, uv, ruff, mypy, pytest, Starlette (installed with `mcp`), gitleaks (from a pinned image), GitHub Actions.

**Spec:** `spec/02-milestones.md` (M0), `spec/01-contracts.md` sections 1, 3, 11, 17, 18 and 19, `HANDOFF.md` "M0: Foundation". Executor: the session, following the milestone loop in `spec/04-runbook.md` section 7.

## Global Constraints

Those in `plans/README.md`, plus:

- Create only the folders M0 and M1 need.
- No test in this plan needs a model key or the network, except building images.
- Container paths live in compose files, never on a command line, so Git Bash can't rewrite them.
- Every image is pinned to an exact tag. Record each digest in a comment beside it.
- If a pinned Python package can't be installed with the others, take the nearest version that can and write `docs/decisions/1NN-pins.md`.

## Review Focus

1. **A port already in use on the host (3000, 8000, 3001):** expected: ports are overridable by environment, and a clash fails with compose's own message, not a hang. Pinned in Task 4.
2. **A recording file that is empty or corrupt:** expected: an error naming the file, not a traceback from gzip. Pinned in Task 5.
3. **A ledger whose last line was cut off by a crash:** expected: `status` skips it with a warning and reports the rest. Pinned in Task 7.
4. **`.env` with quotes, spaces around `=`, or Windows line endings:** expected: `make ready` and the env writer read and write it correctly. Pinned in Task 8.
5. **`make` run before the image exists:** expected: `make check` builds what it needs or says to run `make setup`, not a bare Docker error. Pinned in Task 1.

## File structure

| Path | Responsibility |
| --- | --- |
| `Makefile` | Every operation; nothing else is run directly |
| `docker/dev.Dockerfile` | Python 3.12, uv, Node 22, pnpm |
| `docker-compose.yml` | Seven services, `dev`, `init-secrets`, two networks |
| `ops/placeholder/server.py` | A health endpoint for services not built yet |
| `ops/secrets/init.sh` | Generates passwords and keys once |
| `pyproject.toml`, `uv.lock` | Pins |
| `src/teller/recorded/keys.py`, `store.py`, `app.py` | Request key, recording file, replay endpoint |
| `scripts/check.sh` | What `make check` runs inside the image |
| `scripts/budget.py`, `scripts/budget_rows.yaml` | Ledger and rows |
| `scripts/supervisor/*.sh`, `models_pick.py`, `model_tiers.yaml` | Checkpoint targets |
| `scripts/clean_copy.sh` | Copy tracked and unignored files to a folder |
| `.gitleaks.toml`, `scripts/install_hooks.sh` | Secret scanning |
| `.github/workflows/pr.yml` | CI |
| `tests/` | pytest suites |
| `tests/compose/*.sh` | Stack tests run on the host by `make check-compose` |

---

### Task 1: The `dev` image and the Makefile

**Files:**
- Create: `docker/dev.Dockerfile`, `docker-compose.yml`, `Makefile`, `scripts/check.sh`, `pyproject.toml`, `tests/test_smoke.py`, `tests/compose/make_contract.sh`, `build/PROGRESS.md`

**Interfaces:**
- Produces: `make setup`, `make check`, `make test T=<path>`, `make accept M=<milestone>`, `make check-compose`. Make variable `DEV = docker compose run --rm -T dev`. Every later task adds targets to this Makefile.

- [ ] **Step 1: Write the failing tests**

`tests/test_smoke.py`:

```python
import sys

def test_runs_on_python_312():
    assert sys.version_info[:2] == (3, 12)
```

`tests/compose/make_contract.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
[ "$(make -n accept M=M0)" = "bash build/accept/M0.sh" ]            # exactly this, nothing else
grep -q '^SHELL := bash$' Makefile
grep -q '^export MSYS_NO_PATHCONV := 1$' Makefile
docker image rm -f teller-dev > /dev/null 2>&1 || true
make check 2>&1 | tee /tmp/check.out || true
! grep -q 'No such image' /tmp/check.out                             # builds, or tells you to run make setup
echo "ok: make contract"
```

- [ ] **Step 2: Run them and see them fail**

Run: `bash tests/compose/make_contract.sh`
Expected: fails, no Makefile.

- [ ] **Step 3: Write the image, the compose service and the Makefile**

- `docker/dev.Dockerfile`: Python 3.12 slim, uv and Node 22 copied from their own pinned images, pnpm through corepack. Work directory `/work`.
- `docker-compose.yml`: service `dev` built from that file, image name `teller-dev`, profile `tools`, mounts `.:/work`, named volumes for `/work/.venv`, the uv cache and `/work/web/node_modules`.
- `Makefile`, the fixed part:

```make
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
export MSYS_NO_PATHCONV := 1
DEV := docker compose run --rm -T dev

setup:  ; docker compose build dev && $(DEV) uv sync --frozen && bash scripts/install_hooks.sh
check:  ; $(DEV) bash scripts/check.sh
test:   ; $(DEV) uv run pytest $(T) -q
accept: ; bash build/accept/$(M).sh
check-compose: ; for t in tests/compose/*.sh; do bash $$t; done
```

- `scripts/check.sh`: `ruff check`, `ruff format --check`, `mypy src`, then `pytest -q -m "not slow and not paid"`. It skips a suite whose folder doesn't exist yet.

- [ ] **Step 4: Run the tests**

Run: `make setup && make test T=tests/test_smoke.py && bash tests/compose/make_contract.sh`
Expected: 1 passed; `ok: make contract`.

- [ ] **Step 5: Commit, and start `build/PROGRESS.md` with Task 1 ticked**

### Task 2: Pinned dependencies

**Files:**
- Modify: `pyproject.toml`
- Create: `uv.lock`, `tests/test_pins.py`, `src/teller/__init__.py`

- [ ] **Step 1: Write the failing test**

```python
from importlib.metadata import distribution, version

PINS = {
    "langgraph": "1.3.4", "langgraph-checkpoint-postgres": "3.3.0", "mcp": "2.3.0",
    "deepeval": "4.3.7", "gepa": "0.1.4", "traceloop-sdk": "0.64.1",
    "presidio-analyzer": "2.2.366", "scipy": "1.18.1", "hypothesis": "6.177.1",
}
COMMIT = "d92229001ad574251e4696545abcae1e74c3edaf"
BENCHMARK_DIST = "tau2"   # the name in the pinned repo's pyproject.toml; correct it here if it differs

def test_pinned_versions():
    for name, want in PINS.items():
        assert version(name) == want, name

def test_benchmark_installed_from_the_pinned_commit():
    assert COMMIT in distribution(BENCHMARK_DIST).read_text("direct_url.json")

def test_bm25_extra_present():
    import rank_bm25  # noqa: F401
```

- [ ] **Step 2: Run it and see it fail**

Run: `make test T=tests/test_pins.py`

- [ ] **Step 3: Add the dependencies**

In `pyproject.toml`: each pin with `==`; the benchmark as a git dependency at `COMMIT` with its `knowledge` extra; `requires-python = ">=3.12,<3.13"`. Dev group: ruff, mypy, pytest, pytest-xdist. Run `uv lock` inside the image.

- [ ] **Step 4: Run the test, then `make check`**

Expected: 3 passed. If a pin won't resolve, apply the constraint above and change `PINS` to the version installed, with the decision note.

- [ ] **Step 5: Commit `pyproject.toml`, `uv.lock`, the test**

### Task 3: Contract tests

**Files:**
- Create: `tests/test_contracts.py`

**Interfaces:**
- Produces: nothing other code imports. These tests are the proof for `spec/01-contracts.md` section 1. When one fails, the message says which row of that section to correct.

- [ ] **Step 1: Write the tests**

One test per row. Build the environment once per module with `retrieval_variant="bm25"`.

| Test | Asserts |
| --- | --- |
| `test_domain_registered` | `"banking_knowledge"` is a registered domain and task set |
| `test_task_and_document_counts` | 97 tasks; 698 documents, each with `id`, `title`, `content` |
| `test_grading_basis_counts` | 87 tasks on database only, 1 on database plus language judge, 9 on action |
| `test_default_retrieval_is_not_offline` | The default retrieval setting is `alltools`; `bm25` builds with no key set |
| `test_visible_tools` | `env.get_tools()` names equal the fourteen in section 1 plus `KB_search` |
| `test_hidden_tools` | 45 agent-side hidden tools; `apply_checking_account_credit_5829`, `close_bank_account_7392` and `get_bank_account_transactions_9173` among them; none in `get_tools()` |
| `test_wrapper_signature` | `call_discoverable_agent_tool` takes `agent_tool_name: str` and `arguments: str` |
| `test_locked_tool_needs_unlock` | Calling a hidden tool before `unlock_discoverable_agent_tool` returns an error; after it, the call runs |
| `test_failed_hidden_call_marks_database` | A hidden write called with bad arguments changes `env.get_db_hash()` |
| `test_unlock_does_not_mark_database` | Unlocking alone leaves the hash unchanged |
| `test_integers_read_as_decimals` | A whole number in `arguments` reaches the tool as a float |
| `test_log_verification_signature` | Parameters are `name, user_id, address, email, phone_number, date_of_birth, time_verified` |
| `test_time_verified_format` | Every `log_verification` in the tasks' reference actions has a `time_verified` matching one format; the test records that format as a constant |
| `test_clock` | `get_current_time` returns a string containing `2025-11-14 03:40:00 EST` |
| `test_transfer_tool` | `transfer_to_human_agents(summary, reason)` exists and leaves the hash unchanged |
| `test_customer_side_tools` | The customer toolkit has `submit_transaction` and `request_human_agent_transfer`, and four hidden tools |
| `test_agent_base_class` | `HalfDuplexAgent` has abstract `get_init_state` and `generate_next_message` |
| `test_run_config_fields` | `TextRunConfig` has `domain`, `task_set_name`, `retrieval_config`, `llm_user`, `num_trials`, `max_steps`, `max_concurrency`, `seed` |
| `test_registry` | `register_agent_factory` and `register_tasks` exist; registering the same agent name twice raises |
| `test_task_seed_and_documents_fields` | `Task` has `initial_state`, `evaluation_criteria`, `required_documents`, `user_tools` |
| `test_default_reward_basis` | A task built with no basis gets database plus communication |
| `test_db_json_roundtrip` | Dump the database to JSON, load it, same hash |
| `test_language_packs` | Packs exist for `en`; none for `ar` |
| `test_mcp_server_class` | `from mcp.server import MCPServer` works |
| `test_red_team_names` | `deepeval.red_team` exposes `RedTeamer` and the ten vulnerability and six attack class names listed in "Red teaming, before and after" |
| `test_gepa_optimize` | `gepa.optimize` accepts `seed_candidate`, `trainset`, `valset`, `adapter`, `reflection_lm`, `max_metric_calls` |
| `test_postgres_saver` | `PostgresSaver` imports from `langgraph.checkpoint.postgres` |
| `test_interrupt_and_command` | `interrupt` and `Command` import from `langgraph.types` |

- [ ] **Step 2: Run them**

Run: `make test T=tests/test_contracts.py`
Expected: all pass. A failure is a finding, not a bug in the test: correct the constant in the test to what the installed code does, write `docs/decisions/1NN-<fact>.md` naming the row of section 1 that was wrong and what depends on it, and go on.

- [ ] **Step 3: Commit**

### Task 4: The stack skeleton

**Files:**
- Modify: `docker-compose.yml`, `Makefile`
- Create: `ops/placeholder/server.py`, `ops/secrets/init.sh`, `scripts/clean_copy.sh`, `tests/compose/up.sh`

**Interfaces:**
- Produces: services `web`, `api`, `worker`, `mcp-bank`, `postgres`, `lgtm`, `simulator`; networks `front` and `back` (`back` is `internal: true`); volume `secrets` mounted read-only at `/run/teller-secrets` holding `postgres_password`, `gate_hmac_key`, `operator_password`, `hook_secret`. Host ports from `WEB_PORT` (3000), `API_PORT` (8000), `GRAFANA_PORT` (3001). `scripts/clean_copy.sh <dest>`.

- [ ] **Step 1: Write the failing test**

`tests/compose/up.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
d=$(mktemp -d); bash scripts/clean_copy.sh "$d"; cd "$d"
[ ! -f .env ]                                                        # a clean copy has no key
export COMPOSE_PROJECT_NAME=teller-uptest WEB_PORT=13000 API_PORT=18000 GRAFANA_PORT=13001
trap 'docker compose down -v > /dev/null 2>&1' EXIT
docker compose up -d --wait
for s in web api worker mcp-bank postgres lgtm simulator; do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q $s)")" = healthy ]
done
curl -fsS "http://localhost:13001/api/health" > /dev/null             # Grafana on the overridden port
a=$(docker compose exec -T api cat /run/teller-secrets/gate_hmac_key)
docker compose restart api > /dev/null
[ "$a" = "$(docker compose exec -T api cat /run/teller-secrets/gate_hmac_key)" ]   # generated once
[ -z "$(docker compose port mcp-bank 8080 2> /dev/null)" ]            # the bank server has no host port
echo "ok: stack starts healthy with no key"
```

- [ ] **Step 2: Run it and see it fail**

- [ ] **Step 3: Build the skeleton**

- `ops/placeholder/server.py`: answers 200 on `/healthz`. Used by `web`, `api`, `worker`, `mcp-bank` and `simulator` until their milestones replace it.
- `postgres` and `lgtm` on exact image tags, with health checks (`pg_isready`; Grafana's `/api/health`).
- `init-secrets` runs `ops/secrets/init.sh` once: for each of the four names, write 32 random bytes as hex only if the file is absent. Other services wait for it to finish.
- `mcp-bank` joins only `back`.
- `scripts/clean_copy.sh`: `git ls-files -co --exclude-standard` copied with paths kept.

- [ ] **Step 4: Run the test**

Run: `bash tests/compose/up.sh`
Expected: `ok: stack starts healthy with no key`

- [ ] **Step 5: Commit**

### Task 5: Recorded mode

**Files:**
- Create: `src/teller/recorded/__init__.py`, `keys.py`, `store.py`, `app.py`, `tests/recorded/test_keys.py`, `test_store.py`, `test_app.py`

**Interfaces:**
- Produces:
  - `request_key(request: dict) -> str`: SHA-256 hex of the canonical JSON (sorted keys, no whitespace, UTF-8) of the fields `model`, `messages`, `tools`, `tool_choice`, `response_format`, `temperature`, `top_p`, `max_tokens`, `seed` that are present.
  - `RecordingSet(path: Path)` with `get(key) -> dict | None`, `put(key, reply, *, prompt_version, tools_hash, profile)`, `save()`, `closest(request) -> tuple[str, str]` (key and a short diff), and attribute `profile`. File: gzip, one JSON object per line, at `simulator/recordings/<set>.jsonl.gz`.
  - `RecordingError(path, reason)`.
  - `create_app(sets: list[RecordingSet]) -> ASGI app` serving `POST /v1/chat/completions`. Headers `x-teller-session` and `x-teller-role` identify the caller. A miss is HTTP 404 with body `{"error": {"type": "recording_miss", "set", "key", "session", "role", "closest_key", "diff"}}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_key_ignores_field_order():
    a = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "temperature": 0}
    b = {"temperature": 0, "messages": [{"content": "hi", "role": "user"}], "model": "m"}
    assert request_key(a) == request_key(b)

def test_key_changes_with_content_and_ignores_unknown_fields():
    base = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    assert request_key(base) != request_key({**base, "messages": [{"role": "user", "content": "hi!"}]})
    assert request_key(base) == request_key({**base, "user": "abc", "stream": False})

def test_store_roundtrip(tmp_path):
    s = RecordingSet(tmp_path / "t.jsonl.gz"); s.put("k1", {"id": "r"}, prompt_version="v001", tools_hash="h", profile={"pattern": "single"})
    s.save(); assert RecordingSet(tmp_path / "t.jsonl.gz").get("k1") == {"id": "r"}

@pytest.mark.parametrize("content", [b"", b"not gzip", gzip.compress(b"{broken")])
def test_bad_file_names_the_path(tmp_path, content):
    p = tmp_path / "bad.jsonl.gz"; p.write_bytes(content)
    with pytest.raises(RecordingError) as e: RecordingSet(p)
    assert "bad.jsonl.gz" in str(e.value)

def test_hit_returns_recorded_reply(client_with_one_recording):      # fixture records request R -> reply P
    assert client.post("/v1/chat/completions", json=R).json() == P

def test_miss_is_404_and_says_where(client_with_one_recording):
    r = client.post("/v1/chat/completions", json=OTHER, headers={"x-teller-session": "s7", "x-teller-role": "planner"})
    err = r.json()["error"]
    assert r.status_code == 404 and err["type"] == "recording_miss"
    assert err["session"] == "s7" and err["role"] == "planner" and err["key"] == request_key(OTHER) and err["closest_key"]

def test_miss_makes_no_outbound_call(client_with_one_recording, monkeypatch):
    monkeypatch.setattr("socket.socket.connect", lambda *a, **k: pytest.fail("network used"))
    client.post("/v1/chat/completions", json=OTHER)

def test_same_requests_twice_give_same_keys():
    reqs = [scripted_request(i, seed=42) for i in range(3)]          # helper builds requests from a seed only
    assert [request_key(r) for r in reqs] == [request_key(scripted_request(i, seed=42)) for i in range(3)]
```

- [ ] **Step 2: Run them and see them fail**

Run: `make test T=tests/recorded`

- [ ] **Step 3: Implement the three modules**

Use Starlette for the app; it is already installed with `mcp`. `closest` compares the model and the last message first.

- [ ] **Step 4: Run the tests, then `make check`**

- [ ] **Step 5: Commit**

### Task 6: Secret scanning

**Files:**
- Create: `.gitleaks.toml`, `scripts/install_hooks.sh`, `tests/compose/secrets.sh`
- Modify: `Makefile` (`secrets-staged`, `secrets-history`; `setup` already calls the installer)

**Interfaces:**
- Produces: `make secrets-staged` (non-zero when a staged change holds a secret), `make secrets-history` (non-zero when any commit does). A custom rule `teller-canary` matching `TELLER_CANARY_[A-Z0-9]{32}`, used only by tests.

- [ ] **Step 1: Write the failing test**

```bash
#!/usr/bin/env bash
set -euo pipefail
d=$(mktemp -d); bash scripts/clean_copy.sh "$d"; cd "$d"; git init -q; git add -A; git commit -qm base
make secrets-staged                                                   # clean tree passes
canary="TELLER_CANARY_$(head -c 400 /dev/urandom | tr -dc 'A-Z0-9' | head -c 32)"   # made now, never committed
echo "token = \"$canary\"" > leak.txt; git add leak.txt
! make secrets-staged                                                 # staged secret is caught
bash scripts/install_hooks.sh
! git commit -qm leak                                                 # and the commit hook refuses it
git reset -q leak.txt; rm leak.txt
make secrets-history                                                  # history is clean
echo "ok: planted secret caught"
```

- [ ] **Step 2: Run it and see it fail**

- [ ] **Step 3: Implement**

`.gitleaks.toml` extends the default rules, adds `teller-canary`, and allowlists `uv.lock` and `simulator/recordings/`. The two targets run gitleaks from a pinned image with the repo mounted through a compose service `gitleaks` (profile `tools`), so no path appears on a command line. Check the pinned version's own command names for "staged changes" and "full history". The hook is one line calling `make secrets-staged`.

- [ ] **Step 4: Run the test**

Expected: `ok: planted secret caught`

- [ ] **Step 5: Commit**

### Task 7: The budget ledger

**Files:**
- Create: `scripts/budget.py`, `scripts/budget_rows.yaml`, `tests/test_budget.py`
- Modify: `Makefile` (`budget`, `budget-check`)

**Interfaces:**
- Produces:
  - Commands: `budget.py project`, `reserve --row R [--conversations N]`, `record --row R --usd X --conversations N`, `release --row R`, `status [--json]`, `drop-plan`.
  - Exit codes: 0 done; 2 refused (over the ceiling, or no ceiling set); 3 a protected row can't run.
  - Ledger `results/budget/ledger.jsonl`, one object per line: `ts`, `event` (reserve, record, release, drop), `row`, `system`, `conversations`, `usd`, `note`.
  - Costs `results/budget/costs.json`: dollars per conversation for `workflow`, `single`, `multi`. Written by Plan 02. Until then `project` prints "not measured".
  - `reserve` leaves 15% of the ceiling unreserved.
  - Rows, in `scripts/budget_rows.yaml`, each with `conversations`, `system`, `protected`, `drop_rank`:

| Row | Conversations | Drop rank |
| --- | --- | --- |
| `pilot` | 10 | protected |
| `baseline_workflow`, `baseline_single` | 120 each | protected |
| `blocked_pr` | 120 | protected |
| `sim_record_m3` | 320 | protected |
| `m5_pilot` | 30 | protected |
| `ablation` | 240 | protected |
| `models` | 360 | 5: drops the third model, leaving 240 |
| `gate_rerun_m6` | 120 | protected |
| `fuzz_live` | 50 | 2 |
| `redteam` | 240 | protected |
| `redteam_declined` | 120 | 3 |
| `adaptive` | 60 | protected |
| `learning_dev` | 240 | protected |
| `rca` | 360 | protected |
| `gepa` | 200 | 6 |
| `sim_ab` | 320 | protected |
| `unanswerable` | 30 | protected |
| `nightly_demo` | 140 | 1 |
| `personas` | 42 | protected |
| `rerecord_small` | 110 | protected |
| `final` | 720 | protected |
| `final_fifth_arm` | 180 | protected; reserved only if the single agent ships |
| `tau_heldout` | 670 | 4 |
| `examiner` | 16 | protected |

- [ ] **Step 1: Write the failing tests**

Each test runs the command with `TELLER_BUDGET_USD` and a temporary ledger and costs file (`BUDGET_DIR` override) in which every system costs 1.00 per conversation.

```python
def test_refuses_without_a_ceiling(run):
    assert run("reserve", "--row", "pilot", ceiling="").code == 2

def test_fifteen_percent_stays_unreserved(run):
    assert run("reserve", "--row", "pilot", "--conversations", "85", ceiling="100").code == 0
    assert run("reserve", "--row", "examiner", "--conversations", "1", ceiling="100").code == 2

def test_refusal_leaves_ledger_unchanged(run, ledger):
    run("reserve", "--row", "pilot", ceiling="100"); before = ledger.read_text()
    run("reserve", "--row", "final", ceiling="100"); assert ledger.read_text() == before

def test_drop_plan_order(run):
    out = run("drop-plan", ceiling="3000").stdout.split()
    assert out[:6] == ["nightly_demo", "fuzz_live", "redteam_declined", "tau_heldout", "models", "gepa"][:len(out)]
    assert "final" not in out and "sim_record_m3" not in out

def test_protected_row_that_cannot_run_is_code_3(run):
    assert run("reserve", "--row", "final", ceiling="500").code == 3

def test_final_is_never_cut_below_five_runs(rows):
    assert rows["final"]["conversations"] == 36 * 5 * 4 and rows["final"]["protected"] is True

def test_rows_total_matches_the_spec(rows):
    handoff = ["baseline_workflow", "models", "ablation", "learning_dev", "rca", "gepa", "redteam", "sim_ab", "final", "tau_heldout"]
    assert sum(rows[r]["conversations"] for r in handoff) == 3470

def test_record_then_status(run):
    run("reserve", "--row", "pilot", ceiling="100"); run("record", "--row", "pilot", "--usd", "4.5", "--conversations", "10", ceiling="100")
    s = json.loads(run("status", "--json", ceiling="100").stdout); assert s["spent_usd"] == 4.5 and s["ceiling_usd"] == 100

def test_truncated_last_line_is_skipped_with_a_warning(run, ledger):
    run("reserve", "--row", "pilot", ceiling="100"); ledger.write_text(ledger.read_text() + '{"ts": "2026', encoding="utf-8")
    r = run("status", "--json", ceiling="100"); assert r.code == 0 and "skipped" in r.stderr
```

- [ ] **Step 2: Run them and see them fail**

Run: `make test T=tests/test_budget.py`

- [ ] **Step 3: Implement `scripts/budget.py` and the rows file**

Standard library plus PyYAML. Appends are single `write` calls of one line.

- [ ] **Step 4: Run the tests, then `make check`**

- [ ] **Step 5: Commit**

### Task 8: Supervisor targets

**Files:**
- Create: `scripts/supervisor/ready.sh`, `env_check.sh`, `env_set.sh`, `models_pick.py`, `model_tiers.yaml`, `ci_secrets.sh`, `checkpoint_m0.sh`, `ci_ledger.sh`, `allow_rule.sh`, `repair_review.sh`, `repair_accept.sh`, `ci_push.sh`, `publish.sh`, `agent_guard.sh`, `tests/supervisor/test_models_pick.py`, `tests/compose/supervisor.sh`
- Modify: `Makefile` (one target per script, named as in `spec/01-contracts.md` section 18)

**Interfaces:**
- Produces:
  - `make ready`: host tools only. Exit 0 when `.env` has a value for `TELLER_BUDGET_USD` and for at least one of `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `XAI_API_KEY`. Prints names only.
  - `scripts/supervisor/env_set.sh KEY VALUE`: sets or adds one line in `.env`; prints nothing.
  - `group_by_vendor(models: list[dict]) -> dict[str, list[ModelInfo]]` in `models_pick.py`: OpenRouter's model list to providers, IDs prefixed `openrouter/`.
  - `pick(available: dict[str, list[ModelInfo]], tiers: dict) -> dict[str, str]` in `models_pick.py`, where `ModelInfo` has `id`, `created`. Returns the eight variables of `spec/04-runbook.md` section 4. Raises `CannotClassify(model_id)` when no tier pattern fits.
  - `make models-pick`: lists OpenRouter's models (`GET https://openrouter.ai/api/v1/models`), groups them into providers by the vendor part of each ID (`anthropic/claude-…` → `anthropic`), calls `pick`, probes each picked model with one tiny request, writes LiteLLM IDs `openrouter/<id>` with `env_set.sh`, and writes `docs/decisions/101-model-ids.md` with each model's `canonical_slug` and the date (`SPEC.md` A22).
  - `make allow-rule RULE=…`, `make repair-review M=… PATCH=…`, `make repair-accept M=… PATCH=…`, `make ci-push`, `make publish`, `make agent-guard DIR=…`, `make ci-secrets`, `make checkpoint-m0`, `make ci-ledger`.
  - Overrides for tests: `ENV_FILE`, `SETTINGS_FILE`, `ACCEPT_DIR`, `VAULT`, `DRY_RUN=1` (print the outward command instead of running it).

- [ ] **Step 1: Write the failing tests**

`tests/supervisor/test_models_pick.py`:

```python
TWO = {"anthropic": [M("openrouter/anthropic/claude-haiku-5.5"), M("openrouter/anthropic/claude-sonnet-5.5"), M("openrouter/anthropic/claude-opus-5.5")],
       "openai":    [M("openrouter/openai/gpt-x-mini"), M("openrouter/openai/gpt-x"), M("openrouter/openai/gpt-x-pro")]}   # made-up IDs for the test

def test_group_openrouter_ids_by_vendor():
    assert group_by_vendor([{"id": "anthropic/claude-sonnet-5.5", "created": 1}, {"id": "openai/gpt-x", "created": 1}]).keys() == {"anthropic", "openai"}

def test_two_providers():
    p = pick(TWO, TIERS)
    assert p["TELLER_MODEL_STRONG"] == "openrouter/anthropic/claude-sonnet-5.5" and p["TELLER_MODEL_CHEAP"] == "openrouter/anthropic/claude-haiku-5.5"
    assert p["TELLER_MODEL_USER_SIM"] == "openrouter/openai/gpt-x-mini" and p["TELLER_MODEL_JUDGE"] == "openrouter/openai/gpt-x-pro"
    assert p["TELLER_MODEL_FALLBACK"] == "openrouter/openai/gpt-x" and p["TELLER_MODEL_REFLECTION"] == p["TELLER_MODEL_STRONG"]
    assert p["TELLER_MODELS_COMPARE"].split(",") == ["openrouter/anthropic/claude-sonnet-5.5", "openrouter/anthropic/claude-haiku-5.5", "openrouter/openai/gpt-x"]

def test_judge_is_never_a_labeller():
    p = pick(TWO, TIERS); assert p["TELLER_MODEL_JUDGE"] not in p["TELLER_MODEL_LABELERS"].split(",")
    assert len(set(p["TELLER_MODEL_LABELERS"].split(","))) == 3

def test_one_provider():
    p = pick({"anthropic": TWO["anthropic"]}, TIERS)
    assert p["TELLER_MODEL_JUDGE"] != p["TELLER_MODEL_STRONG"] and p["TELLER_MODEL_USER_SIM"] != p["TELLER_MODEL_STRONG"]
    assert p["TELLER_MODELS_COMPARE"].split(",")[2] == "openrouter/anthropic/claude-opus-5.5"

def test_newest_in_tier_wins():
    more = {**TWO, "anthropic": TWO["anthropic"] + [M("openrouter/anthropic/claude-sonnet-5.6", created=2)]}
    assert pick(more, TIERS)["TELLER_MODEL_STRONG"] == "openrouter/anthropic/claude-sonnet-5.6"

def test_unknown_family_is_an_error_not_a_guess():
    with pytest.raises(CannotClassify): pick({"anthropic": [M("openrouter/anthropic/claude-mystery-9")]}, TIERS)
```

`tests/compose/supervisor.sh`, in a scratch copy:

```bash
printf 'OPENROUTER_API_KEY = "sk-or-test-NOTREAL"\r\nTELLER_BUDGET_USD=50\r\n' > .env
out=$(make -s ready); ! grep -q 'NOTREAL' <<< "$out"; grep -q 'OPENROUTER_API_KEY' <<< "$out"   # quotes, spaces, CRLF; names only
printf 'TELLER_BUDGET_USD=\n' > .env; ! make -s ready
bash scripts/supervisor/env_set.sh TELLER_MODEL_STRONG some-id; grep -qx 'TELLER_MODEL_STRONG=some-id' .env
bash scripts/supervisor/env_set.sh TELLER_MODEL_STRONG other-id; [ "$(grep -c '^TELLER_MODEL_STRONG=' .env)" = 1 ]
make -s allow-rule RULE='Bash(gh run watch *)'; jq -e '.permissions.allow | index("Bash(gh run watch *)")' .claude/settings.json
make -s allow-rule RULE='Bash(gh run watch *)'; [ "$(jq '[.permissions.allow[] | select(. == "Bash(gh run watch *)")] | length' .claude/settings.json)" = 1 ]
for bad in 'Bash(*)' 'Read(*)' 'Read(./.env)' 'Edit(./build/accept/**)' 'Read(~/.teller/**)' 'Edit(./evals/splits/**)'; do ! make -s allow-rule RULE="$bad"; done
! make -s repair-accept M=M0 PATCH=p.diff                              # no decision record, no verdict
mkdir -p docs/decisions build/repairs; echo x > docs/decisions/150-accept-M0.md; echo no > build/repairs/M0.verdict
! make -s repair-accept M=M0 PATCH=p.diff                              # verdict is no
echo yes > build/repairs/M0.verdict; make -s repair-accept M=M0 PATCH=p.diff   # applies, re-locks, logs
sha256sum --quiet -c "$VAULT/accept.sha256"; grep -q M0 build/repairs/LOG.md
echo stray > outside.txt; ! make -s agent-guard DIR=results/personas; rm outside.txt
DRY_RUN=1 make -s ci-secrets | grep -q 'gh secret set'; ! DRY_RUN=1 make -s ci-secrets | grep -q 'NOTREAL'
echo "ok: supervisor targets"
```

- [ ] **Step 2: Run them and see them fail**

- [ ] **Step 3: Implement**

- `model_tiers.yaml` maps name patterns to small, mid and top for each vendor on OpenRouter. Anthropic: `haiku` small, `sonnet` mid, `opus` and `fable` top. For OpenAI, write the patterns from OpenRouter's model list at the time, and note them in the decision record. Models whose ID marks them as not general chat models (embedding, image, audio, `:free` variants) are skipped before classifying.
- `allow_rule.sh` refuses a rule whose argument is only `*`, and any rule naming `.env`, `.teller`, `build/accept` or `evals/splits`. It appends a line to `build/SUPERVISOR_LOG.md`.
- `repair_review.sh` starts `claude -p` with `build/prompts/repair-review.md` and the three texts, allowing only the Read tool, and writes the first word of the reply to `build/repairs/<M>.verdict`.
- `ci_push.sh` pushes to `build/ci-<milestone>-<short commit>`, waits for the run, writes `docs/evidence/ci/<milestone>.json` in the shape in `spec/01-contracts.md` section 10.

- [ ] **Step 4: Run both test files, then `make check`**

- [ ] **Step 5: Commit**

### Task 9: CI

**Files:**
- Create: `.github/workflows/pr.yml`, `tests/compose/ci_lint.sh`
- Modify: `Makefile` (`ci-lint`)

**Interfaces:**
- Produces: workflow `pr` with jobs `check`, `secrets`, `stack`. Triggers: pull requests to `main` and `build/**`; pushes to `main` and `build/ci-**`. Plan 04 adds the other must-have jobs to it.

- [ ] **Step 1: Write the failing test**

`tests/compose/ci_lint.sh` runs a pinned `actionlint` image over the workflow through a compose service, then asserts with `grep` that the file names all three jobs and all four triggers, and that no step refers to a secret.

- [ ] **Step 2: Run it and see it fail**

- [ ] **Step 3: Write the workflow**

`check` builds the `dev` image with layer caching and runs `make check`. `secrets` runs `make secrets-history`. `stack` runs `bash tests/compose/up.sh`. No job has access to secrets.

- [ ] **Step 4: Run the test and each job's command locally**

Run: `make ci-lint && make check && make secrets-history && bash tests/compose/up.sh`

- [ ] **Step 5: Commit**

### Task 10: Close the milestone

- [ ] **Step 1:** Run `make check` three times and note the warm time in `build/PROGRESS.md`. It must be under two minutes. If not, move the slowest suite behind a `slow` marker.
- [ ] **Step 2:** Run `make check-compose`. Every script prints its `ok:` line.
- [ ] **Step 3:** Confirm `git check-ignore build/logs/x` succeeds and `git status --porcelain` is empty.
- [ ] **Step 4:** List every `docs/decisions/1*.md` written in this milestone at the end of `build/PROGRESS.md`, so the supervisor reads them at the checkpoint.

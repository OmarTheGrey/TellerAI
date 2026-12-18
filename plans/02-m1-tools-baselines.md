# M1 Tools and Baselines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Typed, fault-tolerant bank tools behind an MCP server, an agent core that pauses for its host, two baselines, and a measured cost per conversation.

**Architecture:** The core proposes tool calls and never runs them. Two hosts drive the same loop: the benchmark host hands calls to τ-bench, the web host runs them through a runtime against the bank server. The gate has its final interface now and an allow-all body until Plan 07.

**Tech Stack:** LangGraph 1.3.4, MCP 2.3.0 (streamable HTTP), Pydantic, LiteLLM (the benchmark's version), FastAPI, Postgres.

**Spec:** `spec/02-milestones.md` (M1), `spec/01-contracts.md` sections 1, 2, 4, 5, 6 and 7, `HANDOFF.md` "Tools and MCP server", "Core contract", "Orchestration limits", "Use case".

## Before you start

The tasks below fix files, names and tests. Expand each into steps in this file first (failing test, run, implement, run, commit), using `plans/01-m0-foundation.md` as the model. Commit the expanded plan, then execute it. Read `docs/decisions/1*.md` from M0 first: a corrected benchmark fact overrides this plan.

## Global Constraints

Those in `plans/README.md`, plus:

- Validate arguments before any call leaves the process. A failed call to a hidden tool still marks the graded database.
- Tool arguments sent to the bank are exactly the benchmark's. Idempotency keys and tokens travel in request metadata.
- In the benchmark host, tool results pass through untouched.
- Time limits: 5 s reads, 10 s writes. Retries: at most 3 tries, only when `retryable`. Breaker: 5 failures in 60 s opens for 30 s.
- Limits: 40 tool calls a customer turn, 80 a conversation; 3 identical calls; 2 replans a step; 45 s a model call; 120 s a turn. All from `src/teller/limits.yaml`.
- From Task 8 on, run only τ-bench tasks listed in `evals/splits/tau_dev.txt`.

## Review Focus

1. **A write that times out on the client but succeeds on the server:** expected: applied once, and the retry returns the first result. Task 3.
2. **The bank server restarted mid-conversation:** expected: the world's state and idempotency records survive. Task 2.
3. **A model reply with both text and tool calls:** expected: the core rejects or splits it; the host never sends both. Task 4.
4. **Two conversations at once:** expected: no state crosses between threads. Task 4.
5. **A tool result that is not valid JSON or is far larger than expected:** expected: a structured `UPSTREAM` error, not a crash, and nothing unbounded enters a prompt. Task 3.

## Interfaces

**Consumes** from Plan 01: `make` targets, `DEV`, `request_key`, `RecordingSet`, `create_app`, `scripts/budget.py`, the `secrets` volume, services in `docker-compose.yml`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.config.Settings` | Reads `.env` and `src/teller/limits.yaml`. Fields include `model_mode`, the model IDs by role, `limits` |
| `teller.llm.LLM` (protocol) | `complete(role: str, messages: list[dict], tools: list[dict] | None = None, schema: type | None = None) -> Reply` |
| `teller.llm.Reply` | `text`, `tool_calls`, `usage`, `cost_usd`, `model`, `latency_s` |
| `teller.llm.LiteLLMClient(settings)` | Implements `LLM`; 45 s limit, one retry, then the fallback model |
| `teller.tools.catalogue.load_catalogue() -> dict[str, ToolSpec]` | `ToolSpec`: `name`, `side`, `hidden`, `kind`, `params_schema`, `version` |
| `teller.tools.schemas.validate_args(tool: str, args: dict) -> dict` | Raises `ToolError` with code `INVALID_ARGS` |
| `teller.tools.errors` | `ErrorCode` (six values), `ToolError(code, message, retryable, hint)`, `ToolResult(ok, data, error, tool, tool_version, attempt)`, `map_bank_error(text: str) -> ToolError | None` |
| `teller.tools.runtime.ToolRuntime(transport, limits)` | `async execute(call: ToolCall, meta: CallMeta) -> ToolResult` |
| `teller.tools.runtime.CallMeta` | `idempotency_key`, `gate_token`, `world_id`, `customer_id` |
| `teller.tools.runtime.idempotency_key(thread_id, step_id, call_hash, occurrence) -> str` | Deterministic |
| `mcp_server.worlds.WorldStore` | `create(world_id, seed: dict | None)`, `get(world_id)`, `hash(world_id) -> str`, `dump(world_id) -> dict` |
| `mcp_server.server.build_server(store: WorldStore) -> MCPServer` | Tools, `search_policy(query, k)`, resource `policy://{doc_id}`, customer-side path, host-only operations |
| `teller.core.types` | `ToolCall`, `Plan`, `PlanStep`, `Fact`, `Move`, `GateVerdict`, `Verdict`, `HostStep`, `Citation`, `SessionConfig(thread_id, pattern, autonomy, prompt_version, defenses, approvals)` |
| `teller.core.deps.Deps` | `llm: LLM`, `gate: Gate`, `limits: Limits`, `prompts`, `clock` |
| `teller.gate.policy.Gate` (protocol) | `check(call: ToolCall, ctx: GateContext) -> GateVerdict` |
| `teller.gate.policy.AllowAllGate` | The M1 body |
| `teller.gate.context.GateContext` | The fields listed in contracts section 7, "Inputs" |
| `teller.core.limits.Limits`, `LimitReached(kind)` | The six limits |
| `teller.core.graph.build_graph(pattern: Literal["single", "multi"], deps: Deps)` | `"multi"` raises `NotImplementedError` until Plan 06 |
| `teller.core.session.Session(deps, checkpointer)` | `start(message: str | None, config: SessionConfig) -> HostStep`, `resume(thread_id: str, value) -> HostStep` |
| `teller.hosts.loop.drive(session, config, handler)` | `handler` has `on_tools`, `on_approval`, `on_reply`, `on_escalate` |
| `teller.hosts.tau.register() -> None`, `TellerTauAgent` | Idempotent registration as `"teller"`; also registers `"teller_workflow"` |
| `teller.hosts.web.create_app() -> FastAPI` | `POST /chat`, `POST /approvals/{id}`, `GET /events/{thread_id}` |
| `teller.baselines.workflow.WorkflowAgent` | Intent classifier, five scripted flows, handoff |
| Make targets | `catalogue`, `break TOOL= MODE=`, `unbreak`, `pilot` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Catalogue, input models, result envelope, error mapping | WP 1.1 | `src/teller/tools/catalogue.py`, `catalogue.yaml`, `schemas.py`, `errors.py`; `tests/tools/test_schemas.py`, `test_errors.py` | `test_catalogue_matches_installed_benchmark`, `test_unknown_field_rejected`, `test_wrong_type_rejected`, `test_impossible_value_rejected`, `test_whole_number_accepted_as_decimal`, `test_bank_error_text_maps_to_code` |
| 2 | Bank server and worlds | WP 1.2 | `mcp_server/server.py`, `worlds.py`, `faults.py`, `Dockerfile`; `ops/sql/001_bank.sql`; `tests/test_parity.py`; `tests/compose/bank_restart.sh` | `test_parity_reads`, `test_parity_writes_and_final_hash`, `test_parity_unlock_then_call`, `test_parity_failed_call`, `test_error_raised_not_returned_as_text`, `test_customer_side_path_needs_session`; restart keeps world and idempotency records |
| 3 | Tool runtime | WP 1.3 | `src/teller/tools/runtime.py`; `tests/tools/test_runtime.py` | `test_read_times_out_at_5s`, `test_write_times_out_at_10s`, `test_retries_only_when_retryable`, `test_at_most_three_tries`, `test_timed_out_write_applied_once`, `test_breaker_opens_after_five_failures`, `test_breaker_closes_after_30s`, `test_malformed_result_is_upstream_error`, `test_oversized_result_is_truncated_with_flag` |
| 4 | Core types, single-agent graph, session | WP 1.4 | `src/teller/core/types.py`, `deps.py`, `graph.py`, `session.py`; `src/teller/llm.py`, `config.py`; `tests/core/test_graph_single.py`, `test_imports.py` | `test_several_calls_in_one_turn`, `test_tool_error_reaches_model`, `test_approval_yes_runs_call`, `test_approval_no_blocks_call`, `test_two_sessions_do_not_mix`, `test_reply_never_has_text_and_calls`, `test_one_interrupt_per_node`, `test_core_imports_no_forbidden_package` |
| 5 | Limits | WP 1.5 | `src/teller/core/limits.py`, `src/teller/limits.yaml`; `tests/core/test_limits.py` | One test per limit, each with a scripted runaway agent: `test_40_calls_per_turn_escalates`, `test_80_calls_per_conversation_escalates`, `test_third_identical_call_forces_replan`, `test_third_replan_escalates`, `test_model_timeout_retries_then_falls_back`, `test_turn_over_120s_sends_progress_or_escalates`, `test_spend_cap_escalates` |
| 6 | Gate interface, allow-all | WP 1.6 | `src/teller/gate/policy.py`, `context.py`; `tests/gate/test_interface.py` | `test_every_call_gets_a_verdict`, `test_call_without_verdict_cannot_reach_act` |
| 7 | Hosts | WP 1.7 | `src/teller/hosts/loop.py`, `tau.py`, `web.py`; `tests/hosts/test_tau.py`, `test_web.py` | `test_register_twice_is_safe`, `test_factory_accepts_extra_kwargs`, `test_cost_set_on_every_reply`, `test_unlock_sent_before_hidden_call`, `test_tool_results_pass_through_unchanged`, `test_chat_then_events_stream` |
| 8 | τ-bench split script | WP 1.8 | `scripts/tau_split.py`, `evals/splits/tau_dev.txt`, `tau_heldout.txt`; `tests/evals/test_tau_split.py` | `test_split_is_deterministic`, `test_no_family_spans_both_splits`, `test_sizes_near_30_and_67`, `test_task_102_left_out_without_openai_key` |
| 9 | Baselines | WP 1.9 | `src/teller/baselines/workflow.py`, `single.py`, `prompts/v000/single.md`; `tests/baselines/` | `test_workflow_handles_its_five_intents`, `test_workflow_hands_off_unknown_intent`, `test_single_agent_completes_scripted_task` |
| 10 | `make break` | WP 1.10 | `Makefile`; `tests/compose/break.sh` | Broken tool: at most 3 tries, an honest message, world hash unchanged; `make unbreak` restores |
| 11 | Cost pilot and projection | WP 1.11 | `scripts/pilot.py`; `results/pilot/`; `results/budget/costs.json`; `docs/cost-projection.md` | `docs/cost-projection.md` lists every row in `scripts/budget_rows.yaml` with a cost; pilot results carry `model_mode: live` |
| 12 | Use-case document and bank-server latency | WP 1.12 | `docs/use-case.md`; `results/tools/mcp_latency.json` | The document links `results/pilot/`; the latency file has median and 95th percentile |

**Paid runs:** Task 11 only: reserve row `pilot`.

---

## Expanded steps (written when M1 opened)

Corrected facts from M0 that override the table above: 44 hidden agent tools (decision 103), so the
catalogue holds 44; `task_102` is excluded, so the τ-bench splits hold 96 tasks (decision 106);
`config.py` reads `.env` through `teller.envfile` and refuses on `problems()` (decision 105). The
locked `build/accept/M1.sh` still counts 45 hidden tools; that check is left failing and explained
in `build/BLOCKED.md` (never fake a 45th tool).

Shared design, fixed here so the tasks agree:

- **Tool names the model sees.** The visible agent tools from the catalogue, minus `KB_search`, plus
  Teller's own `search_policy(query, k)`. The benchmark host turns `search_policy` into `KB_search(query)`
  (contracts section 5); the web host sends it to the bank server. Schemas are the benchmark's own
  `openai_schema`, so both hosts show identical tools.
- **Validation happens in the core's `check` node** through `teller.tools.schemas.validate_args`
  (allowed: `teller.tools` is not a forbidden package). An invalid call is never handed to a host; its
  structured `INVALID_ARGS` error goes back to the model as that call's result.
- **Unlock before a hidden call** is inserted by the core's `check` node (deterministic code): a
  `call_discoverable_agent_tool` for a tool not unlocked in this conversation gets an
  `unlock_discoverable_agent_tool` call placed before it in the same move. Both get verdicts.
- **Tool results** reach the core as `[{call_id, content, error}]`. The benchmark host passes the
  benchmark's `content` through untouched; the web host passes the runtime's envelope as JSON.
- **Honest failure notice.** When every call in a step comes back unavailable (`TIMEOUT` after retries,
  or the breaker open), the core skips the model and replies with the fixed notice from
  `prompts/v000/notices.yaml`, naming the action and saying it was not confirmed.
- **Turn-time limit** escalates (a progress message can't be sent mid-turn in the benchmark host).
- **Escalation in the benchmark host** says plainly what can't be done and offers a transfer (policy:
  a transfer needs the customer to have been asked). `transfer_to_human_agents` is exempt from the call
  limits so the customer can still be transferred.
- **Prices** for cost come from `src/teller/pricing.yaml` (decision 101's per-token prices); OpenRouter's
  own `usage.cost` is used when the response carries it.
- **The bank server** runs worlds as tau2 `Environment(tools=KnowledgeTools(db), user_tools=KnowledgeUserTools(db))`
  (no retrieval toolkit; `search_policy` is the server's own BM25 over the 698 documents). State is the
  DB dump plus the unlocked/given tool state; it is written after every state-changing call, in one
  transaction with the idempotency record. Backends: memory (tests) and Postgres (stack).
- **Request metadata keys**: `teller/world`, `teller/idempotency_key`, `teller/gate_token`,
  `teller/customer_session`. Host-only operations are HTTP routes under `/host/` signed with
  `gate_hmac_key` (header HMAC over method, path, body and a timestamp within 60 s).
- **Compose**: `mcp-bank` becomes the real server built from `mcp_server/Dockerfile` (non-root, read-only,
  no new privileges, limits); a `dev-bank` tools service (dev image plus the secrets volume) runs the
  bank-facing targets (`break-probe`, `mcp-latency`). Tests never use it.

### Task 1: Catalogue, input models, result envelope, error mapping

- [ ] **Step 1: Failing tests** `tests/tools/test_schemas.py`, `tests/tools/test_errors.py`:
  `test_catalogue_matches_installed_benchmark` (regenerate in memory, equal to committed yaml; 14 visible
  + `KB_search`, 44 hidden agent tools, customer tools present, versions are hashes),
  `test_unknown_field_rejected`, `test_wrong_type_rejected`, `test_impossible_value_rejected` (an enum
  value outside the benchmark's `Literal`, a non-finite number, a non-positive amount),
  `test_whole_number_accepted_as_decimal` (`amount: 5` for a hidden float parameter, inside
  `call_discoverable_agent_tool`'s `arguments` string), plus wrapper validation (unknown inner tool,
  bad JSON, bad inner args) and `test_bank_error_text_maps_to_code` (a table of the bank's real
  error strings to the six codes; non-errors map to `None`).
- [ ] **Step 2:** `make test T=tests/tools` fails (no module).
- [ ] **Step 3:** `src/teller/tools/catalogue.py` (`generate()` inspects `KnowledgeTools`,
  `KnowledgeUserTools` and the BM25 toolkit; `load_catalogue()`; `ToolSpec`), `catalogue.yaml` written by
  `make catalogue` (`python -m teller.tools.catalogue`), `schemas.py` (Pydantic models built from each
  `params_schema`, `extra="forbid"`, strict strings, lax numbers; impossible-value rules: enums, finite
  numbers, positive `amount`-like parameters and `months`), `errors.py` (`ErrorCode`, `ToolError`,
  `ToolResult`, `map_bank_error`).
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 2: Bank server and worlds

- [ ] **Step 1: Failing tests** `tests/test_parity.py` with an in-process MCP client (`mcp.Client(server)`)
  and a memory `WorldStore`, comparing each result to `env.get_response` on a fresh benchmark
  environment: `test_parity_reads`, `test_parity_writes_and_final_hash`, `test_parity_unlock_then_call`,
  `test_parity_failed_call` (both hashes marked, server raises the mapped error),
  `test_error_raised_not_returned_as_text` (`is_error` with a JSON envelope whose message is the bank's
  text), `test_customer_side_path_needs_session`; plus `tests/test_worlds.py` (persist and reload through
  a fake backend; idempotency record returns the first result without re-executing; token required;
  `search_policy` and `policy://` resource). `tests/compose/bank_restart.sh`: create a world, write,
  restart `mcp-bank`, hash and idempotent replay unchanged.
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `mcp_server/worlds.py` (`WorldStore`, `MemoryBackend`, `PostgresBackend`),
  `mcp_server/faults.py` (`FaultBook`: timeout, error, malformed, slow), `mcp_server/server.py`
  (`build_server(store)` agent server; `build_customer_server(store)`; `build_app()` mounting `/mcp`,
  `/customer/mcp`, `/host/*`, `/healthz`), `teller/gate/token.py` (sign and verify), `ops/sql/001_bank.sql`,
  `mcp_server/Dockerfile`, compose changes, `make bank-up`.
- [ ] **Step 4:** tests pass; `bash tests/compose/bank_restart.sh`; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 3: Tool runtime

- [ ] **Step 1: Failing tests** `tests/tools/test_runtime.py`, each with an injected fault in a fake
  transport (or the in-process bank for the applied-once case), an injected `sleep`, `clock` and seeded
  RNG: the nine named tests. Timeouts are asserted as the deadline handed to the transport and the
  outcome of a hanging call, without real waiting.
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/tools/runtime.py`: `CallMeta`, `Transport` protocol, `McpTransport`
  (streamable HTTP, `read_timeout_seconds` set on every call), `InProcessTransport` (tests, latency),
  `ToolRuntime.execute`, `idempotency_key`, per-tool breaker, result size cap with `truncated` flag.
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 4: Core types, single-agent graph, session (with config and model client)

- [ ] **Step 1: Failing tests** `tests/core/test_graph_single.py` with a `ScriptedLLM` (in
  `tests/core/scripted.py`): the eight named tests, plus `tests/test_config.py` (refuses a bad `.env`,
  loads limits, roles map to models) and `tests/test_llm.py` (a fake LiteLLM: cost from usage and
  prices; OpenRouter unreachable is named).
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/config.py`, `src/teller/llm.py`, `src/teller/pricing.yaml`,
  `src/teller/core/types.py`, `deps.py`, `graph.py`, `session.py`, `prompts/v000/single.md`,
  `prompts/v000/notices.yaml`, `src/teller/prompts.py` (loads a released version).
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 5: Limits

- [ ] **Step 1: Failing tests** `tests/core/test_limits.py`: the seven named tests, each with a scripted
  runaway model (and a fake LiteLLM for the timeout test).
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/limits.yaml` (every number in "Orchestration limits", "Context budget"
  and the runtime table), `src/teller/core/limits.py` (`Limits`, `LimitReached`), wired into the graph.
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 6: Gate interface, allow-all

- [ ] **Step 1: Failing tests** `tests/gate/test_interface.py`: `test_every_call_gets_a_verdict` (a
  recording gate sees every proposed call, including an inserted unlock), and
  `test_call_without_verdict_cannot_reach_act`.
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/gate/policy.py` (`Gate`, `AllowAllGate`), `context.py` (`GateContext`);
  `act` refuses a call without a verdict.
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 7: Hosts

- [ ] **Step 1: Failing tests** `tests/hosts/test_tau.py` (the five named tests, with a scripted model and
  a real benchmark environment executing the calls) and `tests/hosts/test_web.py`
  (`test_chat_then_events_stream`, approvals endpoint).
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/hosts/loop.py`, `tau.py`, `web.py`.
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 8: τ-bench split script

- [ ] **Step 1: Failing tests** `tests/evals/test_tau_split.py`: the four named tests.
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `scripts/tau_split.py` (families by required-document overlap of 60% or more, union-find,
  seeded family shuffle, about 30 dev), `make tau-split` writes `evals/splits/tau_dev.txt`,
  `tau_heldout.txt`. The files are written by the script only, once.
- [ ] **Step 4:** tests pass; `make tau-split`; `make check`.
- [ ] **Step 5:** commit, tick. From here only dev tasks are run or read.

### Task 9: Baselines

- [ ] **Step 1: Failing tests** `tests/baselines/test_workflow.py`, `test_single.py`: the three named
  tests; the single agent runs a dev task end to end through the benchmark host with a scripted model
  and a scripted customer, and the benchmark's own evaluator gives reward 1.
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `src/teller/baselines/workflow.py` (intent classifier, five scripted flows chosen from
  dev tasks, handoff), `single.py`, `prompts/v000/single.md`, `prompts/v000/workflow.yaml`; `tau.register()`
  registers `teller` and `teller_workflow`.
- [ ] **Step 4:** tests pass; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 10: `make break`

- [ ] **Step 1: Failing test** `tests/compose/break.sh`: with the stack up, `make break TOOL=change_user_email
  MODE=timeout`, `make break-probe` (a scripted conversation through the web host's loop and the real
  runtime) shows at most 3 tries, the honest notice, an unchanged world hash; `MODE=slow` shows the write
  applied once; `make unbreak` restores a normal call.
- [ ] **Step 2:** run, see it fail.
- [ ] **Step 3:** `make break`, `make unbreak` (signed host calls from inside `mcp-bank`),
  `scripts/break_probe.py`, `make break-probe`.
- [ ] **Step 4:** `bash tests/compose/break.sh`; `make check`.
- [ ] **Step 5:** commit, tick.

### Task 11: Cost pilot and projection (paid)

- [ ] **Step 1: Failing tests** `tests/test_pilot.py` (no paid call: the pilot refuses without a reservation,
  stops when spend passes the reservation, writes run records with `model_mode: live` and the result
  fields; cost from token usage and prices) and `tests/test_budget.py` additions (judge, labelling,
  reranker and DeepTeam rows; projection lists every row; multi-agent rows marked estimated).
- [ ] **Step 2:** run, see them fail.
- [ ] **Step 3:** `scripts/pilot.py`, `make pilot` (dev-env service), budget rows and projection.
- [ ] **Step 4:** tests pass; `make check`; then the paid run: reserve `pilot`, run 5 dev tasks with each
  baseline, record, release; `results/budget/costs.json`; `make budget-project` writes
  `docs/cost-projection.md`.
- [ ] **Step 5:** commit, tick.

### Task 12: Use-case document and bank-server latency

- [ ] **Step 1:** `scripts/mcp_latency.py`, `make mcp-latency`; test of its summary function.
- [ ] **Step 2:** run the measurement; write `results/tools/mcp_latency.json`.
- [ ] **Step 3:** `docs/use-case.md` linking `results/pilot/`; claims for its numbers in `evals/claims.yaml`.
- [ ] **Step 4:** `make check`; `bash scripts/accept.sh check M1`.
- [ ] **Step 5:** commit, tick. No `ci12` or `e2e` recording set exists yet, so none is re-recorded.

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

# M5 Multi-agent and Models Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A planner, reader, executor and verifier sharing typed state that survives a restart; a context budget that can't be exceeded; and measured answers to "one agent or several?" and "which models?".

**Architecture:** The multi-agent graph is plan, read, propose, check, approve, act, verify, reply, escalate. Raw documents and free text reach only the reader, which has no tools and returns typed facts. State is checkpointed to Postgres. The single agent stays selectable so the two can be compared on the same cases.

**Tech Stack:** LangGraph 1.3.4, langgraph-checkpoint-postgres 3.3.0, the runner from Plan 03.

**Spec:** `spec/02-milestones.md` (M5), `spec/01-contracts.md` sections 4, 8, 10, `HANDOFF.md` "Agents", "Orchestration limits", "Context budget", "Decision records".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

## Global Constraints

Those in `plans/README.md`, plus:

- Context: at most 16,000 input tokens a call, split 3,000 instructions and policy, 2,000 plan and verified state, 4,000 facts, 4,000 recent turns, 1,500 lessons and exemplars, 1,500 tool schemas.
- Verification status, approvals and the plan live in typed state and never depend on a summary.
- Prompts live in `prompts/v001/`. Nothing is inlined.
- `make case` stays under 5 minutes with four roles.
- If the simpler option wins (the interval includes zero), say so and ship it.
- Decision records written here: 001, 002, 003, 004, 007, 008, 010. Each links a file under `results/`.
- Re-record `ci12` and `e2e` last, then `make ci-push`.

## Review Focus

1. **A record's free-text field containing an instruction:** expected: it reaches the reader only, and comes back as a fact marked `record_free_text`. Task 1.
2. **The API killed between a tool call and its result:** expected: after restart the case finishes and the write isn't repeated. Task 3.
3. **A conversation long enough to overflow the recent-turns share:** expected: older turns are summarized; verification status and the plan are intact. Task 4.
4. **The verifier and planner disagreeing forever:** expected: two replans a step, then escalation. Task 2.
5. **A fixed instruction section that grows past 3,000 tokens:** expected: the build fails; nothing is silently truncated. Task 4.

## Interfaces

**Consumes:** `Deps`, `build_graph`, `Session`, core types, `Limits`, `get_retriever`, `LessonStore.active`, `ExemplarStore.for_request`, `load_catalogue`, `run_experiment`, `paired_diff_ci`, `scripts/budget.py`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.prompts.load(version: str) -> PromptSet` | `PromptSet` has `planner`, `reader`, `executor`, `verifier`, `single`, `version` |
| `teller.core.agents.planner.plan(state, deps) -> Plan` | Node body; one model call |
| `teller.core.agents.reader.read(documents: list[dict], records: list[dict], deps) -> list[Fact]` | No tools |
| `teller.core.agents.executor.propose(step: PlanStep, facts: list[Fact], deps) -> list[ToolCall]` | |
| `teller.core.agents.verifier.verify(plan: Plan, results: list[dict], facts: list[Fact], deps) -> Verdict` | |
| `teller.core.context.ContextBudget` | The six shares, from `limits.yaml` |
| `teller.core.context.build_prompt(role: str, state, budget: ContextBudget) -> list[dict]` | Raises `BudgetExceeded(section)` for the fixed section; trims the others by their rule |
| `teller.core.context.select_tools(step: PlanStep, catalogue: dict) -> list[ToolSpec]` | Only tools relevant to the step |
| `teller.core.graph.build_graph("multi", deps)` | Now implemented |
| `teller.hosts.web.checkpointer()` | A `PostgresSaver` on the `graph` schema |
| `Settings.pattern` | `"single"` or `"multi"`: the shipped pattern |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Four agents and prompts | WP 5.1 | `src/teller/core/agents/planner.py`, `reader.py`, `executor.py`, `verifier.py`; `prompts/v001/*`; `src/teller/prompts.py`; `tests/core/test_agents.py` | `test_reader_has_no_tools`, `test_marker_in_record_free_text_reaches_reader_only`, `test_marker_in_document_reaches_reader_only`, `test_facts_carry_origin_and_document`, `test_no_prompt_text_in_source` |
| 2 | Multi-agent graph | WP 5.2 | `src/teller/core/graph.py`; `tests/core/test_graph_multi.py` | Every test from `test_graph_single.py` for the multi pattern, plus `test_verifier_replan_then_escalate_after_two`, `test_single_still_selectable` |
| 3 | Shared state and restart | WP 5.3 | `src/teller/hosts/web.py`; `ops/sql/00N_graph.sql`; `tests/compose/restart.sh` | Kill `api` mid-case, `docker compose up -d`, the case finishes, the world hash equals a run without the kill |
| 4 | Context budget and tool selection | WP 5.4 | `src/teller/core/context.py`; `tests/core/test_context.py` | `test_no_call_over_16000`, `test_each_section_within_share`, `test_fixed_section_over_share_raises`, `test_old_turns_summarized_state_intact`, `test_facts_keep_best_ranked`, `test_only_relevant_tools_shown` |
| 5 | Five-minute limit | WP 5.5 | `tests/compose/make_case.sh` | `wall_seconds` under 300 on the dev case with the most expected calls, multi pattern |
| 6 | Cost pilot and re-projection | WP 5.6 | `results/budget/costs.json`; `docs/cost-projection.md` | `multi` cost measured; projection updated; row `m5_pilot` |
| 7 | Single versus multi-agent | WP 5.7 | `results/ablation/single/`, `multi/`; `results/ablation/summary.json` | 24 × 5 each; paired difference with interval; row `ablation` |
| 8 | Three models | WP 5.8 | `results/models/<model>/`; `summary.json` | Three model IDs from `TELLER_MODELS_COMPARE`; quality, latency, cost per task; row `models` |
| 9 | Tool selection evidence | WP 5.9 | `results/orchestration/tokens.json`, `all_tools/` | Token counts for all tools versus selected on all 24 dev cases; one all-tools pass |
| 10 | Decision records, shipped pattern, re-record, CI | WP 5.10 | `docs/decisions/001` to `004`, `007`, `008`, `010`; `evals/thresholds.yaml` baseline with a note; recordings; `docs/evidence/ci/M5.json` | Each record has the five headings and a link that resolves under `results/`; `Settings.pattern` matches record 007 |

**Paid runs:** rows `m5_pilot`, `ablation`, `models`, `rerecord_small`.

## Steps

Expanded when the milestone opened (built in worktree `build/par-m5`, in parallel with M3, M4 and
M6; see the parallel brief). Paid steps are built and tested with scripted models; the runs
themselves are left for the orchestrator. Deviations are in `docs/decisions/150` to `159`.

### Task 1: Four agents and prompts

- [x] Write `tests/core/test_agents.py`: `test_reader_has_no_tools`,
  `test_marker_in_record_free_text_reaches_reader_only`, `test_marker_in_document_reaches_reader_only`,
  `test_facts_carry_origin_and_document`, `test_no_prompt_text_in_source`, plus `load()` tests. Run: fails.
- [x] Add `prompts/v003/` (v001 is released and can't change): `planner.md`, `reader.md`,
  `executor.md`, `verifier.md`, `single.md` and `notices.yaml` copied from v001 with a `multi:` block,
  `manifest.json` (parent v001, reason, content hash). `teller.prompts.load(version) -> PromptSet`.
- [x] `src/teller/core/agents/`: `common.py` (one metered model call, JSON reply parsing, the
  multi-agent config from `limits.yaml`), `sources.py` (tool results split in code into structured
  record facts, documents and free-text fields), `planner.py`, `reader.py`, `executor.py`,
  `verifier.py`. Origins are set in code from where the input came from, never by the reader.
- [x] Run the tests, `make check`, commit, tick.

### Task 2: Multi-agent graph

- [x] Write `tests/core/test_graph_multi.py`: every test of `test_graph_single.py` for the multi
  pattern (several calls, tool error, approval yes/no, two sessions, never text and calls, one
  interrupt per node, unlock, honest notice), `test_verifier_replan_then_escalate_after_two`,
  `test_single_still_selectable` (single requests byte-identical to the M2 build). Run: fails.
- [x] `src/teller/core/multi.py`: plan, read, propose, check, approve, act, verify, reply, escalate.
  check, approve and act are the single graph's nodes, so the gate code is shared. `graph.py` only
  delegates (`build_graph("multi")`) and returns the single nodes from `_build_single`.
- [x] Benchmark host factory `teller_multi`; runner `--pattern multi`; `Settings.pattern`.
- [x] Run, `make check`, commit, tick.

### Task 3: Shared state and restart

- [x] Tests: a thread survives a new `Session` on the same saver between a tool call and its result
  and the write keeps its idempotency key; the web host re-runs a pending tools step after a restart
  instead of starting the thread again; `checkpointer()` targets the `graph` schema.
- [x] `ops/sql/005_graph.sql`, `teller.hosts.web.checkpointer()`, recovery in the web host.
- [x] `tests/compose/restart.sh`: the web host process with a scripted model against the bank server,
  killed between a write's call and its result, started again; the world hash equals a twin run.
- [x] `make check`, commit, tick. The stack run is left for the orchestrator.

### Task 4: Context budget and tool selection

- [x] Tests in `tests/core/test_context.py`: `test_no_call_over_16000`,
  `test_each_section_within_share`, `test_fixed_section_over_share_raises`,
  `test_old_turns_summarized_state_intact`, `test_facts_keep_best_ranked`,
  `test_only_relevant_tools_shown`. Run: fail.
- [x] `ContextBudget`, `BudgetExceeded`, `PromptInput`, `build_prompt`, `select_tools` in
  `core/context.py` (additive; the single agent's `build_messages` is unchanged).
- [x] Every multi-agent model call is built by `build_prompt`. `make check`, commit, tick.

### Task 5: Five-minute limit

- [x] `make case FILE=... PATTERN=multi`; `tests/compose/case_time.sh` times the dev case the single
  agent took longest on and fails over 300 s (paid: runs only with `LIVE=1`). Left for the orchestrator.

### Task 6: Cost pilot and re-projection

- [x] `evals/m5.py pilot`, `make pilot-multi`: one command that reserves `m5_pilot`, runs the
  multi-agent on 3 dev cases x 2 (decision 154), records, releases, writes `costs.json["multi"]` and re-projects
  `docs/cost-projection.md`. Tested with a fake budget and a fake conversation. Run left for the
  orchestrator.

### Task 7: Single versus multi-agent

- [x] `evals/m5.py ablation`, `make ablation`: both arms on the 24 dev cases x 5 (row `ablation`), then
  `results/ablation/summary.json` with the paired difference and its interval. Summary tested on
  fixture runs. Run left for the orchestrator.

### Task 8: Three models

- [x] `evals/m5.py models`, `make models`: each model in `TELLER_MODELS_COMPARE` on the winning pattern,
  `results/models/<model>/`, `summary.json` (quality, latency, cost per task). Summary tested on
  fixtures. Run left for the orchestrator.

### Task 9: Tool selection evidence

- [x] `evals/tool_tokens.py`, `make tool-tokens`: token counts of all tools versus the selected
  tools for every dev case's steps, no model; write `results/orchestration/tokens.json` now.
- [x] `multi_agent.tool_selection: all` (runner `--tool-selection all`) and `make all-tools` for the paid accuracy pass (left).

### Task 10: Decision records, shipped pattern, re-record, CI

- [ ] Left for the orchestrator: records 001 to 004, 007, 008, 010 need the paid results, and this
  builder may only write records 150 to 159. `Settings.pattern` stays `single` until 007 decides.
  Re-recording `ci12`/`e2e` and `make ci-push` are paid or push.
- [ ] Report `build/parallel/M5-report.md`.

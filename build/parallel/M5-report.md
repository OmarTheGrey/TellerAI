# M5 report: multi-agent and models (branch `build/par-m5`)

Built in parallel with M3, M4 and M6, from tag M2, under the parallel brief. No paid call was made. Every model in this branch's tests and probes is scripted. The previous builder had committed nothing, so this work starts from `1d64013`.

## Tasks done

| Task | Commit | What |
| --- | --- | --- |
| Plan | `cdc5dd6` | Plan 06 tasks expanded into steps |
| 1-2 | `dc9a845` | See below |
| 4 | `fd09a7c` | See below |
| 3 | `1be67ac` | See below |
| 5-9 (unpaid parts) | `b33911f` | See below |

**Tasks 1-2: four agents, prompts and the multi-agent graph.**
- `src/teller/core/agents/`: planner, reader, executor, verifier, `sources.py` and `common.py`.
- `prompts/v003/` with `manifest.json` and a content hash; `teller.prompts.load() -> PromptSet`.
- `src/teller/core/multi.py`, so `build_graph("multi")` now works. It reuses the single agent's `check`, `approve` and `act` nodes, so the gate code is shared.
- `teller.sessions`, the benchmark factory `teller_multi`, runner `--pattern multi`, and `Settings.pattern` (left at `single`).
- Spend per role (`usage.by_role`) goes onto reply `raw_data` and into run records as `usage_by_role`.

**Task 4: context budget and tool selection.** `ContextBudget`, `BudgetExceeded`, `PromptInput`, `build_prompt` and `select_tools`. The single agent's `build_messages` is unchanged.

**Task 3: shared state and restart.**
- `hosts.web.checkpointer()`: a `PostgresSaver` on schema `graph`, with `ops/sql/005_graph.sql`.
- `Session.has_thread()` and `pending()`.
- The web host re-runs a pending tools step after a restart, with the same idempotency keys. It does this on `POST /threads/{id}/resume` or on the next message.
- `tests/compose/restart.sh` with `make restart-probe`.

**Tasks 5-9, unpaid parts.**
- `evals/m5.py`, with targets `pilot-multi`, `ablation`, `models`, `all-tools` and `m5-summary`. Each command reserves its row, runs, and releases the row.
- `make case PATTERN=multi` and `tests/compose/case_time.sh`. The timing script is paid and runs only with `LIVE=1`.
- `make tool-tokens` wrote `results/orchestration/tokens.json` without a model.

## Tests

`make check` passed on the head commit: 468 tests in about 106 s.

New tests:
- `tests/core/test_agents.py`: reader isolation for a record's free text and for a document, origins set in code, no prompt text in the source, manifest hash.
- `tests/core/test_graph_multi.py`: every single-agent scripted test, run on the multi pattern; replan then escalate after two; and `test_single_still_selectable`. That test pins the single agent's request hash, computed on the M2 source and unchanged on this branch.
- `tests/core/test_context.py`: the six plan tests, plus the planner prompt with the real policy within 3,000 tokens, and the all-tools arm.
- `tests/hosts/test_restart.py`, `tests/hosts/test_tau.py::test_multi_agent_runs_in_the_benchmark`.
- `tests/evals/test_m5.py`, `tests/evals/test_tool_tokens.py`, and additions to `test_runner.py`.

`tests/compose/restart.sh` ran once in this branch against real Postgres and bank-server containers, with a scripted model, and printed `ok`.

## Decision records

- 150: multi-agent design. Prompts in v003, the reader runs after `act`, the planner writes the replies, the gate nodes are shared, and the spend cap is separate.
- 151: what only the reader sees.
- 152: the context budget for the multi-agent, and tool selection.
- 153: graph state in Postgres, and the restart test.
- 154: the paid harnesses and how each is sized.

## Left for the orchestrator

Paid runs, in this order:
1. `make pilot-multi` (row `m5_pilot`, 6 conversations). It writes `costs.json["multi"]` and re-projects `docs/cost-projection.md`. This is the one-command multi-agent cost measurement.
2. `make ablation` (240 conversations).
3. `make models PATTERN=<winner>` (360 conversations).
4. `make all-tools` (row `m5_pilot`, 24 conversations).
5. `LIVE=1 bash tests/compose/case_time.sh`.

Then:
- Decision records 001-004, 007, 008 and 010. Record 008 also needs M3's `results/monitoring/stack.json`.
- `Settings.pattern` (`TELLER_PATTERN`) set to match record 007.
- Re-record `ci12` (the single agent is byte-identical, so this is needed only if the shipped pattern changes), then `make ci-push`.

## Concerns

1. **The acceptance check `prompts_v001` will fail.** It wants `planner/reader/executor/verifier.md` in `prompts/v001/`, but the brief forbids changing that released folder, so they are in `prompts/v003/`.
   - Adding the four files wouldn't change any existing file or any single-agent request.
   - The orchestrator can copy them there or repair the check.
2. **Possible merge clashes:**
   - `v003` and migration `005` may collide with other branches.
   - M6's gate should read `state["plan"]` in the shared `check` node for R5.
   - Any branch that changes what the single agent sends will fail `test_single_still_selectable`. That failure is deliberate, because traffic replay depends on those requests.
3. **The restart test isn't literal yet.** It kills the web host process inside `dev-bank`, because `api` is still a placeholder service.
4. **Some design choices are untested on real models.** The multi-agent's quality, the 0.15 USD spend cap and the reader's handling of instructions haven't met a real model. The ablation measures them.

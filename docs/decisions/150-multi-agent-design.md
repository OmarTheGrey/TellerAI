# 150: The multi-agent graph as built

**Date:** 2026-12-19. Milestone M5, plan 06 tasks 1 and 2.

**Prompt version v003, not v001.** Plan 06 says the four prompts go in `prompts/v001/`. That folder is released (the single agent's M1 prompt and the M3 traffic recording's profile), and a released folder never changes. So the four agents' prompts are a new version, `prompts/v003/`, whose `single.md` and notices are v001's plus one escalation reason (`verifier`) and a `multi:` block. `manifest.json` records parent, reason and a content hash; a test fails if the folder changes. `limits.yaml` `multi_agent.prompt_version` names it. The single agent still loads v001, and its requests are byte-identical to the M2 build (`test_single_still_selectable` pins the request hash computed on the M2 source). If another milestone built in parallel also took `v003`, the orchestrator renumbers one of them when merging.

**Node order.** HANDOFF draws `plan -> read -> propose -> check -> [approve] -> act -> verify -> plan or reply`. Built: `plan -> propose -> check -> [approve] -> act -> read -> verify -> plan`, and `plan -> reply`. Same nodes, but the reader runs right after the tools return. Otherwise the verifier would judge a search step without the facts from its results, and the planner would plan one step behind.

**Who writes to the customer.** The planner. Its JSON answer either lists the steps still to do or sets `respond` with the message (`PlanDraft` = `Plan` plus `respond` and `reply`). The executor's interface returns tool calls only, so any text it writes is dropped. A planner answer that isn't the JSON asked for is taken as prose meant for the customer.

**Shared gate code.** `check`, `approve` and `act` are the single agent's own node functions (`graph._build_single` returns them). Validation, unlock insertion, idempotency keys, the identical-call and call-count limits, and the gate are therefore one code path in both patterns. M6's gate work lands in both at once. `graph.py` changes are small: `build_graph("multi")` delegates to `core/multi.py`, and `_traced` takes the agent name.

**What each agent sees.**
- Planner: instructions and policy, typed state (plan, verified customer), ranked facts, the customer's and Teller's messages, lessons, a one-line list of the visible tools.
- Executor: its instructions (no policy, as in the hand-off's table), the step, ranked facts (the customer's own messages first), and only the step's tool schemas.
- Verifier: its instructions, the plan, the step's results as typed data made in code (tool, arguments, ok, error message), and facts.
- Reader: see decision 151.

**Replans.** A verifier `replan`, or an executor that proposes nothing, counts against the step. The third request for the same step escalates (`replans_per_step: 2`). On escalation the active step is marked `failed`.

**Spend cap.** Four roles cost more than one, so the multi-agent has its own cap, `multi_agent.spend_per_conversation_usd: 0.15`. That is the single agent's cap times the budget's multi factor (3). It is re-set from the M5 pilot's measured cost (`make pilot-multi`). Spend is counted per role in `usage.by_role`. The benchmark host puts it on each reply's `raw_data`, which no model sees, and the runner writes it to `usage_by_role` in run records.

**What would change it:** if the ablation (record 007) shows the single agent wins, it ships and this graph stays selectable for the final run's arms. If the reader-after-act order hurts, moving `read` is a change of edges only.

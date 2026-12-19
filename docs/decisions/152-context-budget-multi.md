# 152: The context budget and tool selection in the multi-agent pattern

**Date:** 2026-12-19. Milestone M5, plan 06 task 4 (Review Focus 3 and 5).

**Scope.** The single agent keeps `build_messages` (decision 114) unchanged, so its requests stay byte-identical. Every multi-agent model call is built by the new `context.build_prompt(role, PromptInput, ContextBudget)`, laid out in the hand-off's six sections, with shares from `limits.yaml` `context_budget`:

| Section | Share | Rule when too long |
| --- | --- | --- |
| Instructions and policy | 3,000 | `BudgetExceeded("instructions_and_policy")`. Never truncated |
| Plan and verified state | 2,000 | Finished steps collapse to one line ("N finished steps: ids"). Still over: `BudgetExceeded("plan_and_state")`. The plan and the verification status are never cut |
| Facts | 4,000 | The caller ranks them; the best-ranked prefix is kept, with a count of the rest |
| Recent turns | 4,000 | The newest turns in full; older ones shortened to `summary_chars`; the oldest left out, with a count |
| Lessons and exemplars | 1,500 | Top matches kept |
| Tool schemas | 1,500 | Only the step's tools (`select_tools`); most relevant kept; `BudgetExceeded` if even one won't fit |

The whole call is also checked against `total_input` (16,000). If the sections' wrapping pushes it over, facts are shortened further, and `BudgetExceeded("total_input")` is raised if that isn't enough. Any `BudgetExceeded` in a node escalates with reason `context_budget`, the same as the single agent's `ContextOverflow`, of which it is a subclass.

**"Summarize older turns" is done in code, not by a model.** Each node has at most one model call (CLAUDE.md), and a summarizer call would add cost and a source of variation to every long conversation. Older turns are therefore shortened deterministically: first `summary_chars` (120) characters, whitespace collapsed. Nothing the agents need for correctness lives only in turns. The plan, verification status and approvals are typed state, and customer messages also reach the executor as `customer` facts.

**Fact ranking.** The node orders facts as follows, newest first within each origin:
1. the customer's own messages
2. structured record fields
3. reviewed policy
4. record free text
5. unreviewed policy

The reader keeps search order within a document set, and drops lower-ranked sources first when its own input is over the facts share.

**Tool selection.** `select_tools(step, catalogue)` returns the agent-side catalogue entries the step names, in the step's order. `search_policy` maps to `KB_search`; unknown names are dropped. A hidden tool is shown to the executor under its own name. Its call is wrapped in code into `call_discoverable_agent_tool`, so transcripts match the benchmark's, the check node inserts the unlock, and the gate judges the inner tool. `multi_agent.tool_selection: all` shows every visible tool instead; it is used for the all-tools pass behind decision record 003.

**Measured without a model:** the planner prompt plus the real banking policy fits the 3,000 share (`test_multi_agent_instructions_and_policy_fit_their_section`). No multi-agent call goes over 16,000 tokens in a long scripted conversation with large search results (`test_no_call_over_16000`).

**What would change it:** a lessons store (M8) with its own ranking, which only changes the order passed in. If deterministic shortening proves too lossy, add a summarizer as its own node with a cached summary in state.

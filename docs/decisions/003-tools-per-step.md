# 003: Which tools does a step see?

**Context:** the multi-agent executor can be shown every visible tool, or only the tools its plan step needs (`multi_agent.tool_selection: step`).

**Options:** show the executor every visible tool (`tool_selection: all`); or show only the tools its plan step names (`tool_selection: step`).

**Evidence:**
- **Accuracy:** `results/orchestration/summary.json` (claim `m5.tools_per_step`), multi-agent pattern, 24 dev cases × 1 live run per arm:
  - selected tools: pass 0.33, precision 0.58, recall 0.52, $0.0118 and 95 s a conversation
  - all tools: pass 0.33, precision 0.47, recall 0.46, $0.0115 and 103 s a conversation
  - selected minus all: 0.00 [-0.17, 0.17]
- **Tokens:** `results/orchestration/tokens.json` (no model call). The full tool list is 2,895 tokens a call; the step's selected tools average a few hundred, about 380 on the first case. The context budget allows 1,500 for tools, so the full list doesn't fit.
- One run a case (decision 196), so the intervals are wide.

**Decision:** a step sees only its selected tools. Accuracy is the same within the interval, precision is higher, latency is lower, and only the selected list fits the context budget.

**Scope:** the single agent, which ships (decision 007), shows its visible tools plus search. Hidden tools are reached through unlock and the wrapper.

**What would change it:** a rerun at 5 runs a case where the all-tools arm passes above the selected arm's interval.

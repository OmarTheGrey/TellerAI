# 001: Why an agent?

**Context:** a fixed workflow could handle Rho-Bank's requests: classify, then follow a script per request type. The question is whether a model-driven agent earns its cost.

**Options:**
1. The fixed workflow (`src/teller/baselines/workflow.py`).
2. A tool-using agent (the single agent; later the multi-agent pattern).

**Evidence:**
- M2 baselines, 24 dev cases × 5 live runs (`results/baselines/summary.json`; claims `m2.baseline.*`):
  - workflow pass rate 0.03 [0.00, 0.10]
  - single agent 0.34 [0.17, 0.53]
- Per category (`arms.workflow.by_category` and `arms.single.by_category` in
  `results/baselines/summary.json`, from `results/baselines/workflow/runs.jsonl` and
  `results/baselines/single/runs.jsonl`): the workflow passed no case in any category except the
  refusals; the agent passed cases in all six categories (ordinary, edge policy, refuse, injection,
  social engineering, Arabic).
- After M4's retrieval and M6's gate, the M5 ablation measured the single agent at 0.63 on the same 24 cases × 2 runs (`results/ablation/summary.json`, claim `m5.ablation`).
- The workflow fails on anything off its script: fee disputes that need policy reading, refusals, mixed-language requests.

**Decision:** an agent. The workflow stays as a baseline only.

**What would change it:** a workflow whose pass rate is within the agent's interval at a lower cost per conversation. Today the workflow costs $0.010 against the agent's $0.011 (`results/budget/costs.json`, ablation summary), so cost doesn't favour it either.

# 197: The root-cause analyses' reruns

**Date:** 2026-12-19.

## What went wrong

- **Analyses 2 and 3 were run on v005.** v005's two new planner lines put the planner's
  instructions and policy at about 3022 tokens, over their 3000-token share. Every conversation then
  escalated on `context_budget` before the planner ran: 20 of 20, for $0.003 in all.
  - Those runs measured nothing about the fixes. They are kept, set aside, in
    `results/rca/2/after-v005-over-budget/` and `results/rca/3/after-v005-over-budget/`.
- **Analysis 1 stopped after 3 of its 10 conversations.** The reservation priced a multi-agent
  conversation at about $0.015, the learning runs' measured mean. Those conversations were cheap
  because most of them ended early on a model failure. With the fix they run to the end and cost
  about $0.031, so the reserved dollars ran out.

## What I did

- **v006** has v005's two rules in about 35 tokens instead of about 150, and is released with
  parent v004. v005 stays released and unchanged, because a released version never changes.
- `evals/sizing.yaml`'s `rca` entry gains `reruns: 20`, and `scripts/budget_rows.yaml`'s `rca`
  row goes from 30 to 50 conversations. The pin in `tests/evals/test_sizing.py` follows.
  - This costs about $0.60 more, inside the $30 ceiling.
- Analysis 1 is resumed for its remaining conversations.

No grader, split, threshold or expected call changed.

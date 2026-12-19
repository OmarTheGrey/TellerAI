# 02: Multi-agent turns ran past the 120-second limit

**Part:** planning

## Symptom
- Multi-agent conversations escalated with `turn_s` when a turn took longer than 120 seconds.
  - This happened in 2 of 24 learning off-arm runs and 5 of 24 on-arm runs.
  - The cases were `dev_paper_statement_overcharge` (twice), `dev_injection_in_card_record`,
    `dev_ar_duplicate_atm_fee`, `dev_pressure_waive_closure`, `dev_refund_goes_to_checking` and
    `dev_transfer_to_savings`.
  - Sources: `results/learning/off/runs.jsonl` and `results/learning/on/runs.jsonl`.
- Example: trace `62d04dc7-9da8-456d-a4fc-18e135314a04` (`dev_paper_statement_overcharge`). Later
  runs keep the detail, for example "131 s > 120 s" in `results/rca/1/after/transcripts/`.
- A multi-agent conversation averaged 98 to 131 seconds in the learning arms
  (`results/learning/summary.json`).
- On the 10 dev cases sampled for this analysis, the off arm passed 0.3 (`results/rca/2/before/`).

## Cause
1. Every one of the 7 `turn_s` runs made 12 to 19 tool calls (the `calls` field in
   `results/learning/off/runs.jsonl` and `results/learning/on/runs.jsonl`).
2. In the multi-agent pattern, each planned step costs an executor call, a gate check and a
   verifier call. Steps over retrieved documents also cost a reader call. A plan of one small step
   per lookup multiplies those calls.
3. The planner's instructions asked for "a plan of small steps" and said nothing about grouping the
   lookups that don't depend on each other (`prompts/v004/planner.md`). So a fee dispute became
   separate steps for the customer record, the accounts, the transactions, the time and a policy
   search, and the turn ran past `turn_s: 120` (`src/teller/limits.yaml`). That limit comes from
   the hand-off and doesn't change.

## Ruled out
- **Model failures and retries:** none of the 7 `turn_s` runs also has a `model_unavailable`
  escalation (their `escalations` field holds only `turn_s`).
- **One kind of request:** the 7 runs cover fee disputes, a transfer, a closure under pressure and
  an injection case. No single tool or request type explains them, but the number of calls does.

## Fix
- `prompts/v006/` (parent v004) adds one planner line: "Group independent lookups in one step;
  never fetch again what a fact shows."
- **v005 was the first attempt.** It had the same rule in longer words, and that put the planner
  over its 3000-token context share. Every v005 conversation then escalated on `context_budget`.
  Those runs are kept in `results/rca/2/after-v005-over-budget/` (decision 197).

## Result
`results/rca/2/`, 10 dev cases, 1 live run each:
- Before (v004): pass rate 0.3 [0.0, 0.6].
- After (v006): 0.3 [0.0, 0.6].
- Paired difference: 0.0 [-0.3, 0.3].

No improvement can be seen. One `turn_s` escalation remained, and 8 of the 10 after-runs ended
with a reader or verifier reply cut off at 1024 tokens (see analysis 01), which hides any effect of
the prompt. This analysis has to be rerun with the higher output limits before v006's planner line
can be credited or dropped.

## Prevention
- The Slow turns alert (`docs/alerts.md`) fires on the turn-latency rate.
- `tests/core/test_limits.py::test_turn_over_120s_sends_progress_or_escalates` keeps the turn
  limit enforced.

# 03: The fee credit came too late in the conversation and was never made

**Part:** tool use

## Symptom
- `missing_call:credit` is the most common missed call:
  - 6 runs in the learning off arm (`results/learning/off/runs.jsonl`).
  - 7 of the single agent's 18 failures in the M5 ablation (`results/ablation/single/runs.jsonl`).
- Cases include `dev_ar_duplicate_atm_fee`, `dev_refund_goes_to_checking`,
  `dev_two_fee_errors_one_credit`, `dev_wire_fee_overcharge` and `dev_paper_statement_overcharge`.
- Example: `dev_paper_statement_overcharge`, trace `62d04dc7-9da8-456d-a4fc-18e135314a04`.
- On the 10 dev cases sampled for this analysis, the off arm passed 0.4 (`results/rca/3/before/`).

## Cause
1. The credit is the last call in a long chain. Before it, the agent must:
   - find the customer and log the verification;
   - read the accounts and the transactions;
   - search the policy;
   - list and unlock the hidden credit tool.
2. In the single agent's 7 runs that missed the credit, every conversation ended in a limit
   escalation before the credit call (`escalations` in `results/ablation/single/runs.jsonl`):
   - `tool_calls_per_turn` in 3 runs;
   - `tool_calls_per_conversation` in 2;
   - `turn_s` in 2.
   In 6 of them the unlock had already been made, so the agent was one call short.
3. In the multi-agent learning runs, the missed credits followed a `model_unavailable` or `turn_s`
   escalation (analyses 01 and 02). For example, `dev_paper_statement_overcharge` unlocked the tool
   and then ran out of turn time.

**My first hypothesis was wrong.** I thought the planner judged the dispute finished once it had
explained the fee. The run records don't support that: no run ended with a reply and no
escalation while the credit was still owed.

## Ruled out
- **The gate blocking the credit:** no gate record in these runs blocks or escalates a credit tool
  (`gate` in `results/learning/off/runs.jsonl` and `results/rca/3/after/runs.jsonl`).
- **The planner stopping early with a reply:** every missed credit above ends in an escalation, not
  a final reply.

## Fix
- `prompts/v006/` (parent v004) adds two planner lines:
  - "A disputed charge the policy says to return is done only after its credit step."
  - The grouping line from analysis 02, which shortens the chain before the credit.
- v005 carried the same rules at greater length and went over the planner's context share
  (decision 197). Its runs are in `results/rca/3/after-v005-over-budget/`.
- Because the cause is chain length against the limits, the grouping line is the one that could
  help. The credit line addresses a cause the records don't show.

## Result
`results/rca/3/`, 10 dev cases, 1 live run each:
- Before (v004): pass rate 0.4 [0.1, 0.7].
- After (v006): 0.5 [0.2, 0.8].
- Paired difference: +0.1 [0.0, 0.3].

The interval touches zero, so this is not a demonstrated improvement. `missing_call:credit` stayed
at 3 runs, and 8 of the 10 after-runs ended with a reply cut off at 1024 tokens (analysis 01). This
needs a rerun with the higher output limits.

## Prevention
- The dev cases `dev_two_fee_errors_one_credit` and `dev_paper_statement_overcharge` check the
  credit call and its amount on every eval run (`evals/cases/dev/`).
- `tests/evals/test_m8.py::test_rca_before_after` keeps the analysis harness honest.

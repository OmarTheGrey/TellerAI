# 123: The CI eval gate's baseline, its early stop, and the 12 CI cases

**Context.** HANDOFF "Evals in CI" blocks a pull request that touches prompts, models, tools or
retrieval when pass rate, recall, precision or parameter accuracy falls more than 5 points below the
baseline, or the wrongful-action rate rises; contracts section 19 adds "stopping at the first breach"
and failing closed without secrets. `evals/thresholds.yaml` is protected and created here.

**Options.** For the baseline: the workflow or the single agent. For stopping early: stop as soon as
the running average dips below the limit (fast, but early noise would block good changes), or only
when the breach is already certain.

**Evidence.** `results/baselines/summary.json` (single agent on the 24 dev cases × 5: pass rate
0.34, recall 0.68, precision 0.52, parameter accuracy 1.00, wrongful-action rate 0.00; claims
`m2.baseline.single.*`). `tests/evals/test_gate.py`: a drop of more than 5 points fails, a smaller
one passes; one wrongful action above the baseline count fails; a certain breach is decided early;
no secrets fails closed.

**Decision.**

- The baseline is the single agent's dev result, the shipped system until M5 (spec/02-milestones.md
  "Watch out"). It moves only with a decision record, when the shipped system changes.
- The gate stops early only when the breach is certain: for each rate it assumes every remaining run
  scores 1 (or, for wrongful actions, that none has one); if even that breaches, it stops and fails.
  Otherwise it runs all 120 conversations and compares the final values.
- Without `OPENROUTER_API_KEY`, the two model names or `TELLER_CI_BUDGET_USD`, it fails closed and
  names what is missing. It spends from the `blocked_pr` row's reservation, uploaded as `ci-spend`.
- The 12 CI cases cover all five scenarios and all six categories; among the cases that do, the ones
  whose recorded conversations replay fastest were picked, so `make check` stays near two minutes.

**What would change it.** M5 shipping the multi-agent system (a new baseline, with a record); a
replay of the 12 cases too slow for `make check`.

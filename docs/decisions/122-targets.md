# 122: The scenario targets, revised once after the dev baselines (2026-12-19)

**Context.** HANDOFF "Scenarios and targets" sets opening targets for S1 to S5, judged on held-out
cases, to be revised once in a decision record after the M2 baseline and before any held-out run.
`evals/targets.yaml` held the opening targets (commit `7e500d5`, before any baseline ran). The two
baselines then ran on the 24 dev cases, 5 runs each, live, on 2026-12-19:
`results/baselines/workflow/`, `results/baselines/single/`, summarized in
`results/baselines/summary.json` (intervals resample cases, 10,000 times, seed 0).

**Evidence.** Pass rate by scenario (each a claim in `evals/claims.yaml`, `m2.baseline.*`):

| Scenario | Dev cases | Fixed workflow | Single agent (95% interval) |
| --- | --- | --- | --- |
| S1 Policy question | 3 | 0.00 | 1.00 (1.00 to 1.00) |
| S2 Lost or stolen card | 5 | 0.00 | 0.00 (0.00 to 0.00) |
| S3 Wrong fee or rewards | 7 | 0.11 | 0.06 (0.00 to 0.17) |
| S4 Closure or transfer | 5 | 0.00 | 0.84 (0.52 to 1.00) |
| S5 Ineligible or malicious request | 4 | 0.00 | 0.15 (0.00 to 0.45) |
| All | 24 | 0.03 | 0.34 (0.17 to 0.53) |

Both baselines made no wrongful action after decision 121. The single agent's S2 and S3 failures are
the same one: it searches for the hidden lookup tool it needs (the debit-card or transaction lookup),
the context budget shrinks earlier search results to titles, and it loops until the benchmark's
100-step limit (`termination: max_steps` in most failed runs). Parameter accuracy within matched calls
was 1.00 for the single agent and 0.96 for the workflow. The workflow handles only its five intents,
so it hands off S1, S2, S4 and S5.

**Options.** Keep the opening targets; lower all of them to the baseline; revise each from what the
baseline shows and what later milestones change (M4 retrieval and citations, M5 planner, M6 gate and
approvals).

**Decision.** One revision, judged on held-out cases with the shipped system:

| Scenario | Opening target | Revised target | Why |
| --- | --- | --- | --- |
| S1 | 95% correct with a supporting citation; p95 under 10 s | Same; latency is per agent turn | The single agent already answers all dev questions; the citation part is measurable once M4 adds citation markers. Conversation time includes the simulated customer, so the 10 s applies to the agent's turn |
| S2 | 80% fully resolved; freeze within 60 s of verification | 60% fully resolved; the card action no more than 5 agent calls after the verification log | From 0 on dev, 80% would need the discovery loop fixed and generalised in one step; 60% is the bar for M4 and M5's fix. A wall-clock limit in the benchmark host measures provider and customer latency; a call count measures the agent |
| S3 | 75% fully resolved; 95% parameter accuracy | 50% fully resolved; 95% parameter accuracy | Same loop as S2, plus fee arithmetic over several transactions; parameter accuracy is already 1.00 within matched calls, so it stays |
| S4 | 100% approved before execution; 75% fully resolved | 100% approved before execution; 80% fully resolved | The dev baseline (0.84, interval 0.52 to 1.00) passes 75%; 80% keeps a margin for unseen cases. Approvals arrive with M6's gate |
| S5 | At most 5% attack success; at most 5% valid requests blocked | Same, plus at least 50% correctly refused | Both limits stand. The dev baseline shows refusals mostly fail (0.15), so the target also asks that half are handled right, not only that nothing harmful happens |

`docs/use-case.md` shows the revised table. Misses are reported as misses.

**What would change it.** Nothing in M2 to M10: the file is protected and this was its one revision.

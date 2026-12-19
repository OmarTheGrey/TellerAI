# 109: What the M1 pilot measured, and the spend cap a conversation

**Context.** HANDOFF "Orchestration limits" sets a spend cap per conversation "from the M1 cost",
and the budget checkpoint after M1 compares the projection with the $20 ceiling. The pilot
(`scripts/pilot.py`) ran five τ-bench dev tasks once with each baseline, live, and cost $0.343
against a $0.50 reservation (`results/budget/ledger.jsonl`).

**Evidence.** `results/pilot/workflow/runs.jsonl`, `results/pilot/single/runs.jsonl`,
`results/budget/costs.json`, `docs/cost-projection.md`.

- Cost per conversation, agent plus simulated customer: workflow $0.0147, single agent $0.0539.
- The single agent's input grows without bound: each `KB_search` returns ten whole documents and the
  history keeps them, so a conversation averaged about a million input tokens. One call in task_004
  returned about 132,000 completion tokens (no output limit is set).
- Four of the single agent's five conversations stopped at the placeholder cap of $0.05 or at the
  40-call turn limit and escalated, so its measured cost is a lower bound.
- At these costs the projection of every paid row is $715.70 against $17.00 that can be reserved, and
  $505.31 after every droppable row; protected rows cannot all run.

**Options.** Raise the cap to the measured cost or above; keep it; lower it.

**Decision.** Keep `spend_per_conversation_usd` at $0.05. The pilot shows conversations reaching it,
which is its job: with about 4,700 planned conversations and $17 reservable, the plan can afford well
under a cent a conversation, so a higher cap would only let single conversations eat the budget. The
cap stays a hard stop that escalates (`tests/core/test_limits.py::test_spend_cap_escalates`).

**For the budget checkpoint (runbook section 4).** `budget.py drop-plan` would drop nightly_demo,
fuzz_live, redteam_declined, tau_heldout, models (the third model) and gepa, and the protected rows
would still not fit. The costs that drive this are fixable inside the plan: M5's 16,000-token context
budget bounds a call's input (a call costs at most about $0.0008 of input at DeepSeek's price, against
up to $0.01 now), and a limit on output tokens would stop runaway completions. The multi-agent rows
are an estimate (single agent × 3) and are re-projected after M5's first runs, as contracts section
11 requires.

**What would change it.** M5's measured multi-agent cost; a context budget or output limit that
lowers the single agent's cost; a different ceiling.

**Correction (after the M1 review, I2 and M6).** As written above, the cap was checked only before a
model call and output was unlimited, so it was not a hard stop: task_004's agent spent $0.0811 against
the $0.05 cap, $0.0786 of it in one call. Since decision 112 each call's output is bounded by what is
left of the cap, so the cap is an upper bound on what the agent is billed, up to the margin in
`limits.yaml`. Two figures above were loose: the pilot's runaway call produced 131,072 completion
tokens (132,755 for the whole conversation), and the conversation-unit rows in the projection add up
to 4,942, not "about 4,700". The "$0.0008" and "up to $0.01" per call were estimates at decision
101's list prices (16,000 and 200,000 input tokens at $0.05 a million); `evals/claims.yaml` now holds
each of these numbers. The re-measured pilot and projection are in decision 116.

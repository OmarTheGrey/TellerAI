# 116: The pilot re-measured after the M1 review, and the projection

**Context.** The M1 review's cost section asked for the fixes to the cost drivers (decisions 112 to
114) and then a small re-measured pilot before the budget checkpoint, without lowering any run count,
split, check or grader.

**Evidence.** `results/pilot/workflow/runs.jsonl`, `results/pilot/single/runs.jsonl` (commit
`443757d`), `results/budget/costs.json`, `results/budget/ledger.jsonl`, `docs/cost-projection.md`;
the first pilot stays in `results/pilot/first/`.

- The same five dev tasks, once with each baseline, live, one conversation at a time with spend
  checked after each. Row `pilot` reserved $0.343016 (10 conversations at the mean of the two measured
  costs), spent $0.138514, released.
- Cost per conversation, agent plus simulated customer, as OpenRouter billed it: **workflow $0.0100**
  (from $0.0147), **single agent $0.0177** (from $0.0539).
- The largest billed prompt was 10,979 tokens (it was 205,491); the 16,000-token budget held on every
  call. A single-agent conversation's input fell from about 1.0 million tokens to about 256,000.
- The single agent passed one task (task_004), the workflow none. Three single-agent conversations
  escalated at a tool-call limit and two conversations (one per baseline) hit the benchmark's 100-step
  limit, so those costs are lower bounds.

**Projection.** With spent rows at their ledger figures and multi-agent rows still estimated at three
times the single agent ($0.0532), every paid row projects to **$238.11** against **$17.00** that can be
reserved. `budget.py drop-plan` would drop nightly_demo, fuzz_live, redteam_declined, tau_heldout,
the third model and gepa, leaving **$168.92**. **It does not fit, before or after drops.** The largest
protected rows are multi-agent (final $38.32, rca $19.16, sim_ab $17.03); multi-agent rows make up
$222.89 of the total.

**Decision.** Report the projection as it is and change no run count, split, check or grader. The
budget checkpoint (runbook section 4) logs the drop plan. The multi-agent figure is an estimate; M5's
first runs replace it, as contracts section 11 requires.

**What would change it.** M5's measured multi-agent cost (if it is near the single agent's rather
than three times it, the total falls to about $90); a different ceiling.

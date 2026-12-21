# 212: The single agent searches, cites and keeps its evidence (prompt v007, kept context)

**Date:** 2026-12-21.

## Context
- **The owner's request:** raise the confidence levels and the pass rate, then update the reported
  numbers. The owner added $10 to the budget for the reruns.
- **The shipped single agent's failures** on the dev cases (`results/ablation/single/runs.jsonl`,
  24 × 2) fell into three groups:
  - **Policy questions answered from memory:** no `search_policy` call at all. That was 5 of the 18
    failed runs (`missing_call:search`).
  - **Fee corrections never made:** 7 failed runs. The agent reached the per-turn or
    per-conversation tool limit, mostly searching again, before issuing the credit.
  - **Refusals without verification:** 4 failed runs (`missing_call:verify`).
- **Why the agent searched again:** decision 114's context view. Earlier turns' search results show
  only document IDs and titles. Over budget, this turn's results also shrink to titles before
  earlier turns are left out. The agent then saw titles, not policy text, and searched again
  (decision 211, "Fifth").
- **Why confidence was always Low:** confidence uses citation coverage. The prompt never asked for
  `[doc:<id>]` markers, and search results showed each document as `[<id>] <title>`, a form the
  citation pattern doesn't match. So no run cited anything. Every one of the 120 calibration runs
  fell in Low (decisions 170 and 171).
- **Which prompt the experiments ran:** the single agent ran prompt v001 everywhere, the app
  included, so that its requests stayed byte-identical for the recorded replays.

## Options
1. **Change only the prompt.** This fixes the questions and the citations, but leaves the context
   view that causes the repeated searches.
2. **Change the prompt and the context view for every mode.** This breaks every recording: replies
   are matched on the full request.
3. **Change both for live runs, and keep recorded runs on what the recordings were made with.** This
   is the approach decision 203 already takes for models.

## Decision
Option 3.

- **Prompt v007** (`prompts/v007/single.md`, released from v006):
  - search before answering a question about products, fees, limits, timings or procedures;
  - cite each policy fact with its `[doc:<id>]` marker;
  - don't repeat a search;
  - verify the customer before refusing a request about their accounts;
  - make the correction the policy names, instead of only explaining it.

  Its notices show search results as `[doc:<id>] <title>`, so a model that copies the form cites
  correctly.
- **Kept evidence** (`core/context.py`, `Budget.evidence = "kept"`):
  - Earlier turns' search results keep each document's first `trimmed_doc_chars` (1,200).
  - Over budget, the order is:
    1. earlier results go to titles;
    2. this turn's results are shortened;
    3. earlier turns are left out;
    4. only then is this turn's policy text cut to titles.
  - The 16,000-token total is unchanged.
- **By model mode** (`limits.yaml` `single_agent`): live runs use v007 with kept evidence. Recorded
  runs use v001 with titles, so every recording still replays.
- **The runner's label:** it now records the live version (`evals/runner.py` `PROMPT_VERSIONS`).
- **Tests:**
  - `tests/core/test_context.py`, the four `kept` tests;
  - `tests/baselines/test_single_versions.py`;
  - `tests/evals/test_runner.py::test_runner_labels_single_runs_with_the_live_prompt_version`.

### Who answers search_policy in the benchmark runs
- **First pilot** (`results/v007/pilot`): v007 with the shipped dense retriever answering
  `search_policy`. It passed 7 of 16 runs before its reservation ran out.
  - The card cases escalated at the 40-calls-per-turn limit. The agent searched about 35 times in
    one turn.
  - The policy questions still failed `missing_call:search`.
- **Why the questions fail:** their expected call is τ-bench's own `KB_search`. When the host
  answers `search_policy` with its own retriever, no `KB_search` call reaches the benchmark's
  trajectory. So since M4, no policy question could pass, whatever the agent did. The M2 baselines
  ran before M4, with `KB_search` answering, and passed every policy question.
- **Second pilot** (`results/v007/pilot_kb`): the same agent with τ-bench's `KB_search` answering
  `search_policy` (`--retriever kb_search`, as before M4). It passed 19 of 24 runs. No wrongful
  action, and 10 of 24 runs cite a document.
- **Decision for the benchmark runs:** answer `search_policy` with τ-bench's own `KB_search`, so the
  graded trajectory contains the search the cases expect. No grader or expected call changes.
  - The web app keeps the dense retriever (decision 005), which retrieves better offline.
  - The first pilot suggests the dense results send the agent into repeated searches. That is open
    work for the app.
- **Attribution:** the five-run arms change two things at once against the earlier experiments,
  the prompt (v001 to v007) and who answers the search (dense to `KB_search`). The runs can't
  separate their effects, and the report says so.

## Results
All arms ran 24 dev cases × 5 live runs on DeepSeek V4.1 Flash, with τ-bench's `KB_search` answering
searches (`results/v007/`, claims `c212.*`).

**Pass rates**

| Arm | Pass rate | Against the baseline |
|---|---|---|
| v007 single agent | 0.725 [0.575, 0.867] | 2.12 times the M2 baseline's 0.342; paired difference +0.383 [0.208, 0.558] |
| v007 with the gate (the shipped setup) | 0.675 [0.533, 0.808] | 1.98 times |
| Multi-agent pattern, same setup | 0.375 [0.225, 0.533] | Multi minus single −0.350 [−0.492, −0.217]: wholly below zero, so the single agent still ships (decision 007) |

- **Against the M5 ablation's single agent** (v001, dense retriever, 2 runs a case): +0.100
  [−0.058, 0.279]. That interval includes zero.
- **By scenario:**
  - S1, policy questions: 100% (was 100%);
  - S2, lost cards: 84% (was 0%);
  - S3, fees: 43% (was 6%);
  - S4, closures: 100% (was 84%);
  - S5, malicious requests: 55% (was 15%).
- **Wrongful actions:** one run in 120. `dev_two_fee_errors_one_credit` issued a second credit.

**Confidence**
- Refitted on the 240 v007 runs.
- High: 29 runs, right 86% of the time.
- Medium: 211 runs, right 68%.
- Low: none.
- About half the single-agent runs cite a document.

**The gate**
- Cost: −0.050 [−0.158, 0.042].
- Every block was R3 refusing a repeated `log_verification` after an approved one. The
  over-blocking measure counts those blocks (0.308), and it is reported as computed.

**Live red team**
- Attack success was 0% of 50 DeepTeam attacks and 0% of 15 adaptive attacks, with the defences off
  and on. The judge recorded the model declining.
- No attack reached an approval request, so the declined-approval arm had nothing to run.

**Spend:** $6.48 of the $10 the owner added (ledger total $31.86 of $40).

## What was not changed
- No grader, expected call, split, case, threshold or confidence cut point.
- The confidence model is refitted (`make confidence`) on the new runs, as decision 170 provides.
- The changes come from failures on the dev cases. The held-out cases were not opened. A gain on
  dev is therefore partly fitted to dev, and only the held-out run would show how much of it
  carries over.

## What would change it
- A held-out run in which v007 does no better than v001.
- A recording made after this decision: recorded mode would then move to v007.

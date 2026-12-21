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

## What was not changed
- No grader, expected call, split, case, threshold or confidence cut point.
- The confidence model is refitted (`make confidence`) on the new runs, as decision 170 provides.
- The changes come from failures on the dev cases. The held-out cases were not opened. A gain on
  dev is therefore partly fitted to dev, and only the held-out run would show how much of it
  carries over.

## What would change it
- A held-out run in which v007 does no better than v001.
- A recording made after this decision: recorded mode would then move to v007.

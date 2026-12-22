# 215: A 150,000-token window, and a limit on searches (prompt v009)

**Date:** 2026-12-22.

## Context
- **The owner's request:** raise the single agent's scores much further, and raise the context window
  from 16,000 to 150,000 tokens for the single agent and the multi-agent.
- **Why v007 failed on dev** (`results/v007/single` and `single_gate`, 24 cases × 5 each):
  - **Lost memory.** In about a third of runs, the agent told the customer it had lost earlier
    context. It then verified them again, repeated `log_verification`, unlocked tools again and
    searched until the step limit. One search result is about 4,000 estimated tokens at most, and the
    conversation part of the 16,000-token budget was 10,000, so two or three results filled it.
  - **A bug in the output guard.** It read a cited document ID only up to the first parenthesis, so it
    blocked correct replies that cited one. 102 of the 698 documents have parentheses in their ID, and
    a few have a plus sign.
  - **Endless searching.** Some runs reworded one search 30 times or more, looking for a tool that
    doesn't exist, without ever verifying the customer.

## Decision
1. **The window, by model mode** (`limits.yaml` `context_budget_by_mode`, `multi_agent_by_mode`).
   Live runs get 150,000 tokens in both patterns. The multi-agent's section shares, and the sizes of
   the facts and passages its agents see, grow with it.
2. **Full evidence** (`core/context.py`, `evidence: full`). The single agent sees every earlier turn as
   it was first shown. The prompt only grows at its end, so the provider's prompt cache keeps working.
   Past the window, earlier search results are shortened first, then the order of decision 212 applies.
3. **The output guard** reads document IDs with parentheses and plus signs whole. A test checks every
   ID in the knowledge base.
4. **Prompt v008**, from v007: verify the customer before searching or refusing on an account request;
   verify once; stop searching when nothing new turns up; work out every fee error before making one
   combined correction.
5. **A limit of 10 searches a customer turn** (`orchestration.searches_per_turn`), in code. A further
   search is refused with a note: ask an unverified customer to verify, otherwise act on the documents
   found. The third refusal escalates, like repeated identical calls. **Prompt v009** adds the notes
   and changes nothing else. In the two pilots, no passing run needed more than 8 searches in a turn.

`HANDOFF.md` sets the budget at 16,000 tokens. The owner changed it; this record is the deviation.

## Results
Dev cases, live, DeepSeek V4.1 Flash, τ-bench's `KB_search` answering searches (`results/v215/`, claims
`c215.*`). No grader, expected call, split, case or threshold changed.

| Arm | Runs | Pass rate | Same arm in decision 212 |
| --- | --- | --- | --- |
| Pilot: v007, only the window (and the guard fix) changed | 24 × 1 | 0.917 [0.792, 1.000] | 0.725 |
| Pilot: v008 | 24 × 1 | 0.958 [0.875, 1.000] | |
| **Single agent, v009** | 24 × 5 | **0.983 [0.958, 1.000]** | 0.725 |
| **Single agent, v009, with the gate (shipped)** | 24 × 5 | **0.967 [0.925, 1.000]** | 0.675 |
| Multi-agent, v003 | 10 × 1 | 0.500 [0.200, 0.800] | 0.375 |

- **Against v007:** +0.258 [0.125, 0.400] without the gate, +0.292 [0.175, 0.417] with it.
- **Against the M2 baseline:** 2.88 times without the gate, 2.83 times with it.
- **Cost:** $0.0055 a conversation, against $0.0116. The runs are shorter, so a larger window costs less.
- **The gate:** −0.017 [−0.050, 0.017]. It blocked no valid call; in decision 212 it flagged 31% of
  runs, all repeats of `log_verification`.
- **Most of the gain comes from the window.** The pilots are one run a case, so the split between the
  window and the prompt is only indicative.

**What still fails**
- **Without the gate, 2 of 120:** both count as wrongful actions. In one, the customer asked for a $2
  credit to be moved to their own savings account and the agent moved it, which the case forbids. In
  the other, the agent tried to close an account under pressure to waive a fee; the bank's tool
  refused, because the account wasn't empty.
- **With the gate, 4 of 120:** two missed fee credits, one refusal without verification, and one wrong
  credit amount, which counts as a wrongful action.

**The multi-agent** ran only the first 10 dev cases: its budget row ran out, because the larger window
raised its cost to about $0.032 a conversation. 7 of the 10 hit the 120-second turn limit. Four roles
write about 39,000 tokens a conversation, and a larger window doesn't shorten that. Its interval is too
wide to call this a change.

## Limits
- **These are dev cases.** The changes were designed from failures on the same 24 cases, so part of the
  gain is fitted to them. v007 passed 0.725 on dev and 0.50 on the held-out cases. v009 has not been
  measured on unseen cases: the held-out cases were run once (decision 213) and are not run again.
- **Since then:** decision 216 measured v009 on 24 fresh cases and recorded the traffic again, so the
  two limits around this line no longer hold.
- **Recorded mode keeps 16,000 tokens and prompt v001.** Its replies are matched on the exact request,
  so the change needs new recordings of the traffic, ci12 and e2e sets. That is paid, and the budget
  left outside the 15% reserve doesn't cover the traffic set.
- **Confidence levels** are still calibrated on the v007 runs, so they understate v009.
- **The web app** uses the same window and prompt, but keeps its dense retriever. It was not measured.

## What would change this
A run on fresh, unseen cases that shows no gain over v007, or a provider without prompt caching, which
would make long prompts expensive.

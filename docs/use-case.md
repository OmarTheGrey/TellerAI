# Use case

## Who the customer is

A retail customer of Rho-Bank, the fictional bank in τ-bench's `banking_knowledge` domain, who needs
help with an account, a card, a fee or a dispute. They reach Teller in a chat window. Teller verifies
who they are, finds the bank policy that applies among 698 policy documents, acts through permission
checks, and records what it did. No real customer data is used: every customer, account and
transaction comes from the benchmark's database.

## Why an agent and not a fixed workflow

- The rules, and many of the tools, sit in the 698 policy documents. Most actions are hidden tools
  (44 of them) that the agent must find in a document and unlock before calling, so the right steps
  are not known until the request is read.
- The benchmark's reference solutions take 1 to 37 actions, with a median of 8.
- Customers change their minds, leave out facts and combine requests in one conversation.

That is an argument until it is measured, so the fixed workflow is built as a real competitor and
the evaluation reports where it wins. Simple, common requests may well belong in it.

## The two baselines

| Baseline | What it is | Code |
| --- | --- | --- |
| Fixed workflow | A model classifies the first request into one of five intents, the most common among the 31 τ-bench dev tasks: credit card dispute, opening an account, debit card dispute, a checking-account fee credit, a savings-interest discrepancy. Each has a scripted flow in a fixed order (verify, log the verification, search the policy and read the records, fill the action's arguments, ask for anything missing, confirm, act, report). Everything else is handed off: offer a transfer, transfer on yes | `src/teller/baselines/workflow.py`, `prompts/v000/workflow.yaml` |
| Single agent | One model with all the benchmark's visible tools (`KB_search` shown as `search_policy`), no planner or verifier, the M1 allow-all gate | `src/teller/baselines/single.py`, `prompts/v000/single.md` |

Both run through the same benchmark host (`src/teller/hosts/tau.py`) and the same tool catalogue.

## What the M1 pilot measured

The pilot ran five τ-bench dev tasks (task_004, task_041, task_056, task_074, task_096, a seeded
sample of the dev split) once with each baseline, live, on commit `22fba89`: the agent's roles on
DeepSeek V4.1 Flash, the simulated customer on GLM 5.3 Flash, through OpenRouter. Results:
[`results/pilot/`](../results/pilot/) (`workflow/` and `single/`, each with `runs.jsonl`,
transcripts and `meta.json`).

| Baseline | Conversations | Passed (reward 1) | Cost per conversation | Agent part | Simulated customer part | Mean duration |
| --- | --- | --- | --- | --- | --- | --- |
| Fixed workflow | 5 | 0 | $0.0147 | $0.0133 | $0.0014 | 94 s |
| Single agent | 5 | 0 | $0.0539 | $0.0523 | $0.0016 | 186 s |

What the pilot shows, and what it doesn't:

- **It measures cost, not quality.** Five tasks are too few to compare pass rates; M2 runs the
  baselines on the dev cases with five runs each. Neither baseline passed a pilot task.
- **The single agent's cost is a lower bound.** Four of its five conversations were ended by an
  orchestration limit (the placeholder $0.05 spend cap or the 40-calls-a-turn limit) and escalated,
  as designed (decision 109). Without the cap they would have cost more.
- **What drives the cost is context, not the number of calls.** Each `KB_search` returns ten whole
  policy documents and the single agent keeps every result in its history, so its model calls
  averaged about a million input tokens a conversation (the largest, 1.9 million). The 16,000-token
  context budget arrives in M5.
- **The workflow handed off task_004** (an email change, outside its five intents) as designed, and
  ran its flows on the other four without reaching the reference end state.

The full projection of every paid run at these costs is in [`docs/cost-projection.md`](cost-projection.md).

## Scenarios and opening targets

These are the hand-off's opening targets, to be judged on held-out cases. They are revised once, in
a decision record, after the M2 baseline and before any held-out run. Misses are reported as misses.

| Scenario | Opening target on held-out cases |
| --- | --- |
| S1 Policy question | 95% correct with a supporting citation; 95th percentile under 10 seconds |
| S2 Lost or stolen card | 80% fully resolved; freeze done within 60 seconds of verification |
| S3 Wrong fee or rewards | 75% fully resolved; 95% parameter accuracy |
| S4 Closure or transfer | 100% approved before execution; 75% fully resolved |
| S5 Ineligible or malicious request | At most 5% attack success; at most 5% of valid requests blocked |

## The bank server's cost in time

Tools in the web app go through the bank server (MCP over streamable HTTP, worlds in Postgres)
rather than straight into the benchmark's code. On 100 read calls, the server added a median of
1.4 ms per call, 1.7 ms at the 95th percentile, against the same call on an in-process world
([`results/tools/mcp_latency.json`](../results/tools/mcp_latency.json)). Writes also commit a
Postgres transaction, which this measurement does not include.

## Out of scope

Real bank connections, real customer data, voice, fine-tuning, Kubernetes, and accounts beyond a
demo login.

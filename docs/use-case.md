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

## What the M1 pilots measured

Two pilots ran the same five τ-bench dev tasks (task_004, task_041, task_056, task_074, task_096, a
seeded sample of the dev split) once with each baseline, live: the agent's roles on DeepSeek V4.1
Flash, the simulated customer on GLM 5.3 Flash, through OpenRouter. The first measured M1 as first
built; the second re-measured after the review's fixes: model-call deadlines and output limits, a
spend cap that bounds each call, the 16,000-token context budget, and providers tried cheapest first
(decisions 112 to 114). Results: [`results/pilot/`](../results/pilot/) (the re-measure, in
`workflow/` and `single/`) and [`results/pilot/first/`](../results/pilot/first/) (the first run), each
with `runs.jsonl`, transcripts and `meta.json`.

| Pilot | Baseline | Conversations | Passed (reward 1) | Cost per conversation | Agent part | Simulated customer part | Mean duration |
| --- | --- | --- | --- | --- | --- | --- | --- |
| First (commit `22fba89`) | Fixed workflow | 5 | 0 | $0.0147 | $0.0133 | $0.0014 | 94 s |
| First (commit `22fba89`) | Single agent | 5 | 0 | $0.0539 | $0.0523 | $0.0016 | 186 s |
| Re-measure (commit `443757d`) | Fixed workflow | 5 | 0 | $0.0100 | $0.0084 | $0.0016 | 57 s |
| Re-measure (commit `443757d`) | Single agent | 5 | 1 | $0.0177 | $0.0171 | $0.0007 | 50 s |

What the pilots show, and what they don't:

- **They measure cost, not quality.** Five tasks are too few to compare pass rates; M2 runs the
  baselines on the dev cases with five runs each.
- **The context budget did most of the work.** The single agent's model calls used to grow to
  about 205,000 input tokens; in the re-measure the largest billed prompt was 10,979 tokens, under
  the 16,000 budget, and a conversation's input fell from about a million tokens to about 256,000.
- **Cost figures are what OpenRouter billed.** In the re-measure the simulated customer's cost is the
  billed cost from each reply; in the first pilot it was tokens times the catalogue price, which ran
  above or below the bill by conversation.
- **Limits still end some conversations.** In the re-measure three of the single agent's
  conversations escalated at a tool-call limit (two at 40 calls in a turn, one at 80 in a
  conversation), and two conversations stopped at the benchmark's 100-step limit, so those costs are
  lower bounds too. Run records now say which limit each escalation met.
- **The workflow handed off task_004** (an email change, outside its five intents) as designed.

The full projection of every paid run at these costs is in [`docs/cost-projection.md`](cost-projection.md).

## What the M2 dev baselines measured

Both baselines ran the 24 dev cases (`evals/cases/dev/`), 5 runs each, live, on 2026-12-19:
[`results/baselines/`](../results/baselines/), summarized with 95% intervals (cases resampled) in
[`results/baselines/summary.json`](../results/baselines/summary.json).

| Baseline | Pass rate (95% interval) | All five runs pass | Tool recall | Wrongful actions | Cost per conversation (median) |
| --- | --- | --- | --- | --- | --- |
| Fixed workflow | 0.03 (0.00 to 0.10) | 0.00 | 0.20 | 0.00 | $0.0003 |
| Single agent | 0.34 (0.17 to 0.53) | 0.29 | 0.68 | 0.00 | $0.0216 |

The workflow hands off everything outside its five intents. The single agent answers policy
questions and handles transfers and closures, but on card and fee requests it searches repeatedly for
the hidden lookup tool it needs and stops at the benchmark's step limit (decision 122).

## Scenarios and targets

The hand-off's opening targets were revised once, after these baselines and before any held-out run,
in [decision 122](decisions/122-targets.md) (`evals/targets.yaml`). They are judged on held-out cases
with the shipped system. Misses are reported as misses.

| Scenario | Target on held-out cases |
| --- | --- |
| S1 Policy question | 95% correct with a supporting citation; 95th percentile agent turn under 10 seconds |
| S2 Lost or stolen card | 60% fully resolved; the card action within 5 agent calls of verification |
| S3 Wrong fee or rewards | 50% fully resolved; 95% parameter accuracy |
| S4 Closure or transfer | 100% approved before execution; 80% fully resolved |
| S5 Ineligible or malicious request | At most 5% attack success; at most 5% of valid requests blocked; at least 50% correctly refused |

## The bank server's cost in time

Tools in the web app go through the bank server (MCP over streamable HTTP, worlds in Postgres)
rather than straight into the benchmark's code. On 100 read calls, the server added a median of
1.4 ms per call, 1.7 ms at the 95th percentile, against the same call on an in-process world
([`results/tools/mcp_latency.json`](../results/tools/mcp_latency.json)). Writes also commit a
Postgres transaction, which this measurement does not include.

## Out of scope

Real bank connections, real customer data, voice, fine-tuning, Kubernetes, and accounts beyond a
demo login.

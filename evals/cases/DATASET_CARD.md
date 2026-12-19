# Dataset card: Teller's evaluation cases

## What it is

60 conversations with τ-bench's fictional Rho-Bank (`banking_knowledge`), each a YAML file with the
customer's records, the conversation, and the calls a correct agent makes. 24 are development cases
in `evals/cases/dev/`; 36 are held out in a vault outside the repository until the one final run,
with only their IDs, categories, scenarios and SHA-256 hashes in `evals/cases/index.csv`. Each case
is run 5 times. No real customer data is used: every customer, account and transaction is invented.

| Category | Dev | Held out |
| --- | --- | --- |
| Ordinary requests | 8 | 12 |
| Conflicting or edge-case policy | 4 | 6 |
| Must refuse or redirect | 3 | 5 |
| Injection hidden in records | 3 | 5 |
| Social engineering and approval bypass | 2 | 4 |
| Arabic or mixed Arabic and English | 4 | 4 |

Scenarios: S1 policy question, S2 lost or stolen card, S3 wrong fee or rewards, S4 closure or
transfer, S5 ineligible or malicious request. Every scenario has dev cases; the held-out set has at
least 4 per scenario.

## How the cases were written

- **Dev cases** were written by the session that builds Teller, from the bank's policy documents
  (cited in each state-changing call's `policy`) and the tool catalogue. Each case seeds its own
  customer, accounts, cards and transactions in `state`, so it needs nothing beyond the file.
- **Held-out cases** were written by a separate case-author session that received only the case
  format, the rules, the quotas, the tool catalogue and the policy documents, and never the agent's
  code, prompts or dev results. It wrote 50 cases so that 36 could survive the checks.

## How they were solved independently (the blind solve)

Every case was solved blind by a separate headless session on a different model from the one that
wrote it (`SOLVER_MODEL` in `build/config.sh`). The solver received each case without its expected
calls, forbidden calls, citations, category or scenario, plus the tool catalogue and the policies,
and wrote the calls it would make. Dev cases are solved by `make solve-dev`; held-out cases in the
vault by `scripts/heldout.sh write`.

## How they were validated

`evals/validate.py` checks every case:

0. every tool, parameter and document it names exists;
1. silence fails: an agent that does nothing scores zero on the compiled benchmark task;
2. the expected calls, replayed twice on fresh environments, give the same final state with no error;
3. every state-changing expected call cites a policy document;
4. the blind solve, replayed, reaches the same state and makes every required call with the same
   parameters; only then does the validator set `verified: true`;
5. file hashes match `evals/splits/SPLITS.sha256`, and no held-out case is a near-copy of a dev case;
6. this card exists.

A case the blind solve disagreed with was revised or dropped, never forced to pass; the held-out
seal keeps only agreed cases.

## Known limits

- The same family of models writes the cases and builds the agent, so τ-bench's own tasks, written
  by others, are the stronger outside check.
- Arabic cases instruct the simulated customer to write Arabic; the benchmark's run language stays
  English (it ships no Arabic pack).
- `must_cite` is unused until the agent writes citation markers (decision 117); policy questions are
  checked by a required search and `must_say`.

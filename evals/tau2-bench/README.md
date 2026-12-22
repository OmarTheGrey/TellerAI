# τ²-bench data (banking_knowledge)

This folder holds the τ²-bench data that Teller is evaluated on, copied unchanged from
[sierra-research/tau2-bench](https://github.com/sierra-research/tau2-bench) at commit
`d92229001ad574251e4696545abcae1e74c3edaf` (package `tau2` 2.0.0). It is MIT-licensed; the licence is
in [`LICENSE`](LICENSE).

## What is here

| Path | What it is |
|---|---|
| `data/tau2/domains/banking_knowledge/tasks.json`, `tasks/` | the banking tasks: user scenario, expected actions and outcome checks |
| `data/tau2/domains/banking_knowledge/db.json` | the bank's starting database (customers, accounts, cards, transactions) |
| `data/tau2/domains/banking_knowledge/documents/` | the knowledge base the agent searches |
| `data/tau2/domains/banking_knowledge/prompts/` | the domain policy given to the agent |
| `data/tau2/domains/mock`, `benchmarks`, `judge_catalog`, `task_subsets`, `multilingual/en` | the other folders the pinned package reads at run time |

These are the same folders the Docker images check out (`docker/dev.Dockerfile`,
`simulator/Dockerfile`, decision 102). `tests/evals/test_tau2_vendored.py` checks that every file
here is byte for byte the same as the pinned checkout the runs read through `TAU2_DATA_DIR`.
`make tau2-vendor` copies them again.

## How the project uses it

- **The τ-bench split.** [`evals/splits/tau_dev.txt`](../splits/tau_dev.txt) and
  [`tau_heldout.txt`](../splits/tau_heldout.txt) split the banking tasks by scenario family
  (decision 107). The dev tasks were used for building and tuning. The held-out tasks are in this
  folder too, because the benchmark ships them in one file; they are not to be read or tuned on.
- **Teller's own cases.** The 60 hand-written cases in [`evals/cases/`](../cases/) (24 dev, 36
  held out) run on this domain's database, tools and documents.
- **The agent never reads this copy.** The agent and its hosts load the benchmark through
  `TAU2_DATA_DIR`; no code under `src/` points here.

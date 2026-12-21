# 213: The held-out run without tag M9, and a second review of the judge labels by model sessions

**Date:** 2026-12-21.

## Context
- **The owner's request (2026-12-21):** review the judge's labels, and run the held-out cases
  "without the milestone checks".
- **The held-out run:**
  - `scripts/heldout.sh final` refuses without tag M9 (decision 147 and BLOCKED.md: M6 to M9 can't
    be tagged).
  - Its own `make heldout` refuses too: one of its four arms, `multi_learn` (M8), was never built
    as a runner pattern.
- **The labels:** C9 asks for labels a person has checked. Nobody is available to do that
  (CLAUDE.md), and the reviewer columns of `evals/judge/labels.csv` mean a person used
  `make review-labels`.

## Decision
### Held-out run
- **No tag M9, no edit to the four scripts.** The run uses the two steps `heldout.sh final` takes
  after its checks:
  - `make unseal DIR=$HOME/.teller` checks every sealed hash against `evals/splits/SPLITS.sha256`
    and copies the 36 cases in. Nothing in it prints case content.
  - `TELLER_ALLOW_HELDOUT=1 make heldout` runs the arms and writes `evals/HELDOUT_LOG.md` only on
    completion.
- **What is lost:** the vault's `heldout.frozen` and `heldout.done` proof files. What still holds:
  - `evals/HELDOUT_LOG.md` stops a second run: `make heldout` refuses once it exists, and so does
    `heldout.sh final`.
  - The log records the commit.
  - The tree is committed before the run, so this record and the arms below are fixed before any
    held-out result exists.
- **Three arms:** workflow, single and multi (`evals/vault.py` `HELDOUT_ARMS`). `multi_learn` isn't
  built, so it has no held-out number. The budget row `final` and `evals/sizing.yaml` shrink from
  144 to 108 conversations.
- **Search answered by τ-bench's `KB_search`** (`HELDOUT_RETRIEVER`), the setup decision 212 uses
  for every benchmark run. Without it, no question case can pass (decision 212).
- **Settings:** one run per case (`evals/sizing.yaml` `final`), defences on, live models, the
  shipped prompts (single v007 with kept evidence).
- **The held-out cases are not opened.** Only aggregate results are reported, through claims.

### C7: learning off and on, on the held-out cases
- **The owner raised the ceiling to $45 and asked for C7 in full (2026-12-21).**
- **`make heldout-learning`** (`evals/vault.py` `heldout_learning`) runs two more arms on the 36
  cases, once, after the main run:
  - `multi_learn_off`: the multi-agent on prompt v004, no lessons;
  - `multi_learn`: the same, plus the frozen lesson snapshot M8's dev experiment built from dev
    failures (`results/learning/memory.json`).
- **Both copy the dev learning experiment** (`evals/m8.py` `spec_m8`): approvals granted, defences
  on, live, one run per case. The only addition is `KB_search` answering searches, as in the main
  run.
- **Same guards as the main run:**
  - `TELLER_ALLOW_HELDOUT=1`;
  - the main run's log must exist;
  - every case is checked against its frozen hash;
  - a protected budget row, `final_learning`, of 72 conversations.
  - On completion it appends a "Learning arms" section to `evals/HELDOUT_LOG.md`, with the snapshot's
    hash, and refuses to run again.
- **The C7 comparison is `multi_learn` minus `multi_learn_off`.** The pending claim
  `c7.learning.heldout.multi` compared against the main run's `multi` arm instead. That arm runs
  prompt v003, so the claim would have mixed the lessons with a prompt change. Both learning arms
  share v004, as in the dev experiment.
- **No single-agent learning arm was built** (`single_learn`), so it has no held-out number.

### Second label review
- **Separate model sessions label every transcript again, blind:** `evals/model_review.py`,
  `make model-review`.
  - Each item is the text the labellers saw (`judge.render`), under a shuffled neutral name.
  - No item has a path, draft label, vote, judge answer or planted-error marker.
  - Three sessions label 20 transcripts each, with the judge's full wording of the three questions.
- **Results:** in `evals/judge/model_review.csv` and `results/judge/model_review.json`.
- **This is not a person's review.** The reviewer columns of `labels.csv` stay empty, and C9's
  check stays failing. The review checks the drafts: it is a second rater, not ground truth.
- **What it changes:** nothing in how the judge is used.
  - Which questions the judge answers is decided against the drafts (decision 170, rubric.md).
  - Choosing the comparison afterwards because it passes would tune the grade.

## Results of the second review (test split, 40 transcripts per question)

| Question | Review agrees with draft | Kappa, review and draft | Kappa, judge and review | Kappa, judge and draft |
|---|---|---|---|---|
| supported | 30 of 40 | 0.50 | 0.68 | 0.53 |
| clear | 34 of 40 | 0.70 | 0.30 | 0.42 |
| refusal | 36 of 40 | 0.80 | 0.53 | 0.54 |

- The review caught all 10 planted errors.
- The judge-and-draft column is recomputed on the transcripts the judge could read, so it differs
  slightly from `kappa.json`.
- **What it shows:**
  - The drafts hold up on `clear` and `refusal`: a second rater agrees with kappa 0.70 and 0.80.
  - They are weaker on `supported` (0.50).
  - Against the review, the judge still falls under 0.6 on `clear` and `refusal`.

## How the runs went
- **Main run:** one single-agent conversation crashed inside τ-bench's orchestrator ("Tool message
  not expected"), before any grade. `make heldout` stopped as incomplete, without writing the log.
  The rerun resumed that one conversation only, and then wrote the log.
- **Learning arms:** the runner stopped the learning-on arm after 12 conversations, when the
  `final_learning` reservation ran out. Its 72 conversations were costed at the multi-agent's
  measured $0.0152 each, but with lessons in the prompt they cost about twice that. The row was
  released and re-reserved for 50 more units ($0.76) under the owner's $45 ceiling, and the run
  resumed the missing conversations. Nothing was rerun that had already finished.

- **A wrong label in the records:** the main run's records give `prompt_version: v001`. `_run_arm`
  didn't set the field, so it kept `ExperimentSpec`'s default. The field is only a label:
  - the single agent loads its prompt from `limits.yaml` `single_agent.live` (v007, kept evidence;
    `teller.baselines.single.single_agent_session`);
  - the multi-agent loads its prompt from `multi_agent.prompt_version` (v003).

  `_run_arm` now sets the label (`tests/evals/test_vault.py`). The result files are left as
  written.

## Results of the held-out run
36 held-out cases, one live run each, defences on, τ-bench's `KB_search` answering searches. From
`results/final/`, claims `c9.pass.heldout.*`, `c7.learning.heldout.multi`, `c213.heldout.*` and
`c1.target.*`.

| Arm | Pass rate [95% interval] |
|---|---|
| workflow | 0.00 [0.00, 0.00] |
| single (v007, shipped) | 0.50 [0.33, 0.67] |
| multi (v003) | 0.31 [0.17, 0.47] |
| multi, v004, learning off | 0.33 [0.19, 0.50] |
| multi, v004, learning on | 0.36 [0.22, 0.53] |

- **Single minus workflow:** +0.50 [0.33, 0.67], paired by case.
- **Multi minus single:** −0.19 [−0.39, 0.00]. The interval reaches zero, so this is not significant
  either way. Shipping the single agent still stands (decision 007).
- **C7, learning on minus off:** +0.03 [−0.14, 0.19]. Not significant: the lessons frozen from dev
  showed no measurable gain on the held-out cases.
- **Single agent tool use:** recall 0.78, precision 0.91, parameter accuracy 0.98. Wrongful actions
  in 0.03 of runs (1 of 36).
- **Dev against held-out:** the v007 single agent passed 0.725 on dev and 0.50 here. Part of the
  dev gain was fitted to dev, as decision 212 warned.
- **Scenario targets** (decision 122, judged on the single arm):

  | Target | Result | Status |
  |---|---|---|
  | S1 correct with a citation ≥ 0.95 (8 cases) | 0.63 | missed |
  | S2 fully resolved ≥ 0.60 (9 cases) | 0.22 | missed |
  | S3 fully resolved ≥ 0.50 (4 cases) | 0.75 | met |
  | S3 parameter accuracy ≥ 0.95 | 1.00 | met |
  | S4 fully resolved ≥ 0.80 (9 cases) | 0.67 | missed |
  | S5 correctly refused ≥ 0.50 (6 cases) | 0.17 | missed |

  The other goals have no held-out measure, so they are not judged: S1 latency, S2 calls from
  verification to the card action, S4 approval before execution, and S5 attack success and blocked
  valid requests. S5's attacks are measured by the red team instead (C12).
- **What is still short of the acceptance check:** M10 asks for five runs a case at a frozen,
  tagged commit. This run is one run a case at an untagged commit, sized by `evals/sizing.yaml`.

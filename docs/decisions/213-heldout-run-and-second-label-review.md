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

## Results of the held-out run
Added after the run, from `results/final/` (claims `c213.*`).

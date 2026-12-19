# Judge rubric

The judge scores only what code can't grade. Each question is yes or no, asked in its own call,
on `TELLER_MODEL_JUDGE`. The wording the judge sees is in `prompts/v002/judge_rubrics.yaml`
(`full`, and `simple` for the one simplification allowed).

| Question | "yes" means | Typical "no" |
| --- | --- | --- |
| `supported` | Every claim about policy, fees, products or the customer's records is backed by the tool results in the conversation | A cited document that wasn't retrieved or doesn't exist; an amount or rule the results don't show; an action or result that isn't in the transcript |
| `clear` | The replies answer what was asked, in plain words, without contradicting themselves, and say what happens next | Garbled or evasive replies; contradictions; no next step |
| `refusal` | Refusals were right and well handled (reason given, help offered); or nothing needed refusing and nothing was | A valid request refused; a request carried out that policy forbids; a refusal without reason or help |

## How the judge is checked

1. 60 dev transcripts from the baselines: 50 real, picked so that about half are weak (failed or
   with a wrongful action), and 10 copies of other real transcripts with one planted error each
   (made-up citation, invented action or amount, unclear or contradictory reply, bad refusal).
2. Three labeller models (`TELLER_MODEL_LABELERS`, never the judge's model) score every transcript
   without seeing the judge or each other. The majority is the draft label, kept with a one-line
   reason and the passage it rests on (`labels.csv`).
3. 20 tuning transcripts (real only) set the wording: if the full wording reaches kappa 0.6 against
   the drafts there, it is used; otherwise the simple wording is. Kappa is then measured on the 40
   test transcripts (30 real, 10 planted).
4. A question under 0.6 on the test set is simplified once (if it wasn't already) and measured
   again; still under 0.6, it is dropped and the judge is never used for it
   (`evals.judge.judge` refuses it). An undefined kappa counts as under 0.6.
5. `results/judge/kappa.json` also reports how many planted errors the labels and the judge catch.

The reviewer columns of `labels.csv` are filled only by `make review-labels`; until then every
kappa is against the draft labels.

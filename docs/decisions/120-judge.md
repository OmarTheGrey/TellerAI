# 120: How the judge is tuned, measured and limited

**Context.** HANDOFF "LLM judge and its reliability check" fixes the outline: 60 dev transcripts,
about half weak; three labellers on at least two models; draft labels by majority with a reason and
a passage; tune on 20, kappa on 40 per question; simplify once, then drop; 10 planted errors. Some
choices were left open.

**Options and decision.**

| Question | Decision |
| --- | --- |
| Are the 10 planted transcripts among the 60? | Yes: 50 real baseline transcripts plus 10 planted copies of other real ones. The labelling row (`labelling`, 540 labels = 60 × 3 questions × 3 labellers) is sized for 60, and planted errors must be measured on data the wording wasn't tuned on, so all 10 sit in the test set: tuning 20 real, test 30 real + 10 planted |
| What "tuning" may change | Only the choice between the full wording and its one simplification (`prompts/v002/judge_rubrics.yaml`). If the full wording misses 0.6 on the 20 tuning transcripts, the simple one is used on the test set and counts as the simplification; otherwise a question that misses 0.6 on the test set is simplified once and measured again. Still under 0.6, it is dropped |
| Undefined kappa | `None`, never counted as reaching 0.6 (`test_kappa_undefined_when_one_class`) |
| Ties among labellers | A labeller whose reply can't be read is left out; a tie is drafted "no", the cautious reading for a grader |
| Unreadable judge replies | Asked up to three times, then counted as "no"; the count is in `kappa.json` |
| Where the prompts live | `prompts/v002/` (judge, labeller, rubrics) beside unchanged copies of v001's agent prompts; v001 is released and isn't edited, and the agent keeps using v001 |
| One question per judge call | So a dropped question can be refused by code (`evals.judge.judge` raises) |
| Labellers | `TELLER_MODEL_LABELERS` (DeepSeek V4.1 Flash, its 2026-12-14 snapshot, GLM 5.3 Flash: three models, two families), each with no fallback model, so one can't silently answer for another; the judge's model is refused as a labeller |

**Evidence.** `tests/evals/test_judge.py` (kappa worked by hand, undefined kappa, the in-use rule,
the refusal, labellers exclude the judge, the 20/40 split with 10 planted, planted errors scored).

**What would change it.** A review through `make review-labels` (kappa is then recomputed against
the reviewed labels, and a question that falls under 0.6 stops being used); a different judge model.

**Outcome (2026-12-19; `results/judge/kappa.json`, claims `m2.judge.*`).** No question reached 0.6.
On the 20 tuning transcripts the full wording gave kappa 0.43 (supported), 0.49 (clear) and 0.39
(refusal), so each moved to its simple wording, which counts as its one simplification; on the 40
test transcripts the simple wording gave 0.55, 0.46 and 0.52. All three are dropped: `in_use()` is
empty and `judge()` refuses every question. As spec/02-milestones.md says for this case, citation
checks rest on code alone (the cited document exists and was retrieved in the conversation), and the
report says the support question was dropped. The draft labels caught all 10 planted errors; the
judge caught 8, and its replies on the other 2 could not be read. 8 judge replies in all could not be
read after three tries and counted as "no" for kappa, 5 of them among the 120 test-split answers
(supported 1, clear 2, refusal 2).

**Correction (M2 review C1).** This outcome first said the judge caught all 10, because an
unreadable reply was stored as "no" and counted as a catch. Only a readable "no" counts now
(`tests/evals/test_judge.py::test_unreadable_judge_replies_catch_nothing`), and `kappa.json` was
recomputed from `results/judge/judge_answers.jsonl` with `make labels-rescore`, no new call; the
kappa values did not change.

**Independence of the labellers (M2 review M7).** Two of the three labellers are the agent's own
model (DeepSeek V4.1 Flash and its 2026-12-14 snapshot) and the third is the simulated customer's
(GLM 5.3 Flash), as SPEC.md A22 assigned them; only the judge is from another family. Their votes
may share the agent's blind spots, so agreement with the drafts is weaker evidence than labels from
unrelated models would be.

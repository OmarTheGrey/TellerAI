# 107: The τ-bench split: Jaccard overlap, 31 dev and 65 held out

**Context.** HANDOFF "Splitting τ-bench" groups tasks whose required documents "overlap by 60% or
more" into families (62 of them) and splits about 30 dev and 67 held out. "Overlap" is not defined,
and decision 106 removes `task_102`, leaving 96 tasks.

**Options.** Three readings of overlap were computed on the installed tasks (connected groups,
threshold 0.6): shared documents over the smaller set gives 16 families; over the larger set, 51;
over the union (Jaccard), 62.

**Evidence.** Only the Jaccard reading reproduces the hand-off's 62 families, with or without
`task_102` (`tests/evals/test_tau_split.py::test_no_family_spans_both_splits`).

**Decision.** `scripts/tau_split.py` uses Jaccard overlap of 0.6 or more, shuffles the 62 families
with seed 300 and takes whole families into the dev split while it holds fewer than 30 tasks, never
passing 33. Result: 31 dev, 65 held out, 96 in all. Families never cross the split. `make tau-split`
wrote `evals/splits/tau_dev.txt` and `tau_heldout.txt` once; the session never edits those files by
hand (the Edit tool is denied there), and M2 freezes and hashes them. From this commit on only dev
tasks are run or read; the workflow baseline's five intents were counted on the 31 dev tasks only.

**What would change it.** An OpenAI key would bring `task_102` back (the script includes it when
`OPENAI_API_KEY` is set), giving 97 tasks; the split would then be recomputed before M2 freezes it.

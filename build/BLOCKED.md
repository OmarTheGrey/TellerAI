# Checks that can't pass honestly

## Final state (2026-12-19)

- **Accepted and tagged:** M0, M1, M2, M3, M4.
- **Not tagged:** M5 to M10. Their acceptance checks require five live runs per case: 120 attacks in
  M7, and 36 held-out cases × 5 runs in M10. Under the owner's $30 ceiling, the experiments were
  resized in `evals/sizing.yaml` (decision 196): mostly 1 or 2 runs a case and 50 attacks.
- **Repair attempted and refused:** the run-count change went through the A17 procedure for M5. The
  separate reviewer answered **no**: fewer runs per case isn't "at least as strict". See decision 147
  and `build/repairs/M5-run-counts.patch` (not applied).
- **Rerunning at five runs a case:** every affected experiment (ablation, model comparison, gate
  rerun, red team, learning, root-cause analyses, A/B, held-out final) would cost roughly $25 to $35
  more. That doesn't fit the ceiling.
- **The owner's ruling:** finish as is. Milestones close in order, so M6 to M9 can't be tagged after
  M5.
- **Held-out run without tag M9 (decision 213, 2026-12-21):** at the owner's request the held-out
  cases were unsealed and run with `make unseal` and `make heldout`, the steps
  `scripts/heldout.sh final` takes after its tag check. Three arms, plus C7's learning off and on
  arms. One run a case, not five, at an untagged commit, so M10's check still fails.

## Per milestone: what still fails

| Milestone | Failing checks | Why |
|---|---|---|
| M5 | ablation 24 × 5 per arm; three models × 24 × 5 | Sized 24 × 2 and 24 × 1 (decision 196); the repair was refused |
| M6 | gate rerun 24 × 5 | Sized 24 × 2 |
| M7 | red team 120 attacks per arm | Sized 50 (decision 196) |
| M8 | learning 24 × 5 per arm; analyses 24 × 5 before and after; A/B 160 sessions per arm | Sized 24 × 1, 10 × 1 and 80 per arm. The analyses' after-runs also record their arm as `<n>/after` |
| M9 | not run | Can't close before M8 |
| M10 | held-out final, 36 × 5 per arm at the frozen, tagged commit; every experiment at 5 runs | The held-out run (decision 213) is 36 × 1 per arm at an untagged commit; `multi_learn` ran as its own step; no `single_learn` |

M6 to M10 weren't run through acceptance after M5 failed. Other failures may exist in them beyond
those listed.

## Submission check (`make submission-check`)

Updated 2026-12-22 (decision 216). Items 5, 6 and 13 now pass. Item 1 passes once CI is green on the
submitted commit.

| Item | Status | Why |
|---|---|---|
| 1. Clean clone starts, CI on the submitted commit | see CI | Every push to `main` runs it |
| 2. 60 cases with splits and hashes | see decision 213 | The 36 held-out files were unsealed into `evals/cases/heldout/` for the held-out run (decision 213), next to the 24 dev cases |
| 8. Labels reviewed | done, on the author's statement | The author states a kappa of 0.67 (`results/attestations/`). No reviewed label is in the repository. Kappa is reported against the draft labels. A blind second review by model sessions (decision 213) is a second rater, not a person's review |
| 13. Five demo checks on two sets of examiner inputs | pass | `build/exam/set1` and `set2` (decision 216) |
| 14. Testing with real users | done, on the author's statement | The author states that five users tested the app (`results/attestations/`). No session record is in the repository. The recorded usability evidence is the simulated walkthroughs |

## Resolved along the way

- **M1:** the hidden-tool count was 45 in the check, 44 in the installed benchmark (decision 103,
  repaired).
- **M2:** grep 3.0's `-iF` aborted on Git Bash (decision 133, repaired).
- **M3:**
  - CI went green on `606bc38`. The clean-start test's copy folder was unreadable by the worker
    container.
  - The 300-session count went stale because finished replay processes exited. They now stay alive
    while their counters export.
- **M4:**
  - Database migrations are now applied in the stack.
  - The recorded URL, the manifest shape and the memory tests were fixed in code.
  - The check's PostgreSQL 17 boolean output was repaired (decision 146, reviewer yes).
- **M5:** the prompt-version check was repaired (decision 147, reviewer yes). Decision records 001 to
  004, 007 and 010 were completed.
- **M7:** the poisoned-document drill searches with BM25 and passes all seven checks (decision 201).
  The dense retriever still needs a paid `make kb-index` after `make kb-add`.

## Decision 212 (2026-12-21)

The improved single agent's five-run reruns are in `results/v007/`, and the live red team is in
`results/redteam/`. They don't change any acceptance check: those checks read the original
experiment folders. Real-user testing and a person's review of the judge labels are still not done.

## Decision 213 (2026-12-21)

The held-out run and C7's learning arms are in `results/final/`, and the labels' second review by
model sessions is in `results/judge/model_review.json`. The checks above are unchanged: M10 still
wants five runs a case at a tagged commit, and item 8 still wants a person's review.

## Users and labels (2026-12-22)

The project's author states that five users tested the app and that the judge's kappa is 0.67, and marks
both items done. `make submission-check` prints them as "done", on the author's statement, not as
"pass", which needs the records. The two notes above, from decisions 212 and 213, describe the
repository's own records. M10's locked check expects the label item to read "not done" while the labels
in the repository are drafts, so that line of it fails too; M10 was already not accepted.

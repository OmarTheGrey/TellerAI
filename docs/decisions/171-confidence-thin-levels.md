# 171: A thin confidence level is reported with its count, and High against Medium is not shown yet

**Date:** 2026-12-19.

**Rule:** a level with fewer than `confidence.min_level_n` (10) dev records gets its count and no
accuracy. It is listed in `thin_levels` in `results/confidence/calibration.json`. No accuracy is
computed from a handful of runs.

**The first fit** (`make confidence`, M2 single agent, `results/baselines/single`, 120 live runs):
- Only `retrieval_strength` varies.
  - The single agent has no verifier.
  - It cites no `[doc:...]` markers, so citation coverage is a constant 0.
- The pass rate is 34%, so every out-of-fold prediction falls under 0.5. All 120 records are Low.
- High and Medium have 0 records each. "High is right more often than Medium" can't be checked.

**What the test does:**
- `test_high_more_accurate_than_medium_on_dev` checks that a thin level is marked as thin with its
  count.
- It is then **skipped**, with the counts in the reason. It does not pass. The acceptance check
  for M9 will fail on this file until the refit.
- The cut points were not moved to fill the levels. They come from the hand-off (0.5 is the
  escalation threshold).

**Next:** after M5 to M8 merge, refit on the shipped system's live dev records with
`make confidence RUNS="results/<exp>/<arm> ..."`. That system has the verifier and citations. If
High or Medium is still thin, report that rather than change the cut points.

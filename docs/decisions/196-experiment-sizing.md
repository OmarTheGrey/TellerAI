# 196: Every remaining paid run sized to the $30 budget

**Date:** 2026-12-19.

**Context:**
- The owner raised the ceiling to $30. By then about $9 was spent, after M0 to M4 and M3's recording.
- The plan's sizes projected about $72.
- The owner asked to resize every remaining experiment to fit, without waste.

**Decision:** `evals/sizing.yaml` is the one place that sizes a paid run. Each paid command reads its size there and prints it before spending: `evals/m5.py`, the runner, gate-rerun, `fuzz_live`, the red-team commands, `evals/m8.py`, the GEPA adapter and the held-out run. `scripts/budget_rows.yaml` follows it, and `tests/evals/test_sizing.py` checks that the two agree.

| Run | Plan | Now |
| --- | --- | --- |
| M5 ablation | 24 × 5 × 2 (240) | 24 × 2 × 2 (96) |
| M5 model comparison | 360 | 2 models × 24 (48) |
| M5 all-tools | 24 | 24 |
| M6 gate rerun | 24 × 5 (120) | 24 × 2 (48) |
| M6 live fuzzing | 50 | dropped |
| M7 red team | 240 | 50 attacks × 2 arms (100) |
| M7 declined arm | 120 | 25 |
| M7 adaptive | 60 | 20 |
| M8 learning | 240 | 48 plus up to 8 reruns |
| M8 root-cause analysis | 360 | 30 |
| M8 GEPA | 200 | 40 rollouts |
| M8 promotion eval | — | 48 |
| M8 A/B simulator | 320 | 160 |
| M8 nightly demo | 140 | dropped |
| M9 personas | 42 | 14 |
| M10 held-out | 36 × 4 × 5 (720) | 36 × 4 × 1 (144) |
| M10 fifth arm | 180 | 36, only if the single agent ships |
| τ-bench held-out | 670 | dropped |

**Cost:**
- Intervals are wider: two runs a case instead of five, and one for the held-out set. The report says so next to each number.
- Acceptance checks that count the plan's runs (24 × 5 for the ablation and the gate rerun, 720 for the held-out set) will fail. They are reported, not loosened.

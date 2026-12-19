# 147: Repairs of two M5 acceptance checks

**Date:** 2026-12-19. **Procedure:** A17 (`spec/04-runbook.md` section 6).

## Repair 1: where the multi-agent prompts live (`build/repairs/M5-prompt-version.patch`)
- **The check:** `prompts/v001` holds the planner, reader, executor, verifier and single prompts.
- **Why it is wrong:**
  - `CLAUDE.md` says prompts live in `prompts/vNNN` and a released version is never edited.
  - v001 was released at M1 with only the single agent's prompt.
  - M5 released the multi-agent prompts as a new version, v003. The multi-agent pattern reads it
    from `src/teller/limits.yaml` (`multi_agent.prompt_version: v003`).
  - Putting them in v001 would mean editing a released version. `make prompts-verify` refuses that
    because the version's hash would change.
- **The corrected check:**
  - It reads the version the multi-agent pattern is configured to use.
  - It requires that version to be released (listed in `prompts/RELEASED.json`).
  - It requires the same five prompts in it.

## Repair 2: run counts under the owner's budget ruling (`build/repairs/M5-run-counts.patch`)
- **The check:** the ablation is 24 dev cases × 5 live runs per arm. The model comparison is three
  model folders under `results/models/`, each 24 × 5.
- **Why it can't pass:**
  - On 2026-12-19 the owner ruled that the experiment ceiling stays at $20 and later $30, with the
    runs resized to fit (decision 196). `evals/sizing.yaml` records the sizes: `ablation` 24 cases
    × 2 runs × 2 arms; `models` 24 cases × 1 run for the two models that aren't shipped.
  - The shipped model's arm is the ablation's single-agent arm (`results/ablation/single`, 24 × 2),
    which already measured DeepSeek V4.1 Flash as the agent. Running it again would have spent
    money on a number already measured.
  - At 5 runs, these two experiments alone would have cost more than the remaining budget.
- **The corrected check:**
  - The same `runs_check` on every arm: fields, live mode, the 24 dev case IDs, no duplicates,
    consistent pass and reward, and positive cost and duration.
  - The run counts are those `evals/sizing.yaml` states. The check also requires `evals/sizing.yaml`
    to say so, and to have changed only with a decision record.
  - Three different model settings across the three arms; a summary and record 004 covering each.
- **What this costs:** wider intervals. The report states each experiment's runs per case.

## Outcome
- Repair 1 was reviewed (verdict yes) and applied; see `build/repairs/LOG.md`.
- Repair 2 was reviewed on 2026-12-19, verdict **no**: fewer runs per case is not at least as strict
  as five. The patch is kept in `build/repairs/M5-run-counts.patch` and was not applied.
- So M5's run-count checks still fail. The owner chose to finish the project as it is rather than
  rerun every experiment at five runs a case, which would cost more than the $30 ceiling. M5 to M10
  stay untagged. See `build/BLOCKED.md`.

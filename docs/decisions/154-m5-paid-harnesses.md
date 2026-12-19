# 154: M5's paid runs: what was built, and how each is sized

**Date:** 2026-12-19. Milestone M5, plan 06 tasks 5 to 9.

**Context.** This branch was built in parallel with M3, M4 and M6, under a brief that forbids every paid call. Each paid run below is therefore built, tested with fake budgets and fake runs (`tests/evals/test_m5.py`), and left for the orchestrator. All of them are in `evals/m5.py`. Each command reserves its row, runs through the runner, and releases the row even after a failure. The runner records spend after every chunk.

| Command | Row | Runs | Writes |
| --- | --- | --- | --- |
| `make pilot-multi` | `m5_pilot` | 3 dev cases x 2 = 6 | `results/m5_pilot/multi/` with `cost.json` (cost a conversation, by role); `costs.json["multi"]`; then `budget.py project` rewrites `docs/cost-projection.md` |
| `make all-tools` | `m5_pilot` | 24 dev cases x 1, every visible tool shown | `results/orchestration/all_tools/`, `summary.json` |
| `make ablation` | `ablation` | single and multi, 24 x 5 each (240) | `results/ablation/{single,multi}/`, `summary.json` |
| `make models [PATTERN=…]` | `models` | each `TELLER_MODELS_COMPARE` model on every agent role, 24 x 5 (360) | `results/models/<model>/`, `summary.json` |
| `make case FILE=… PATTERN=multi`, `LIVE=1 bash tests/compose/case_time.sh` | `case` | 5 | `results/case/<id>/summary.json` (`wall_seconds`, `pattern`) |

**Pilot size.** The `m5_pilot` row holds 30 conversations, and the spec puts "about 30" against the pilot and the all-tools pass together. The all-tools pass needs one run of each of the 24 dev cases, so the pilot gets the other 6: 3 cases x 2 runs, picked with seed 300. Six conversations give a first figure for the ledger, and the ablation's 120 multi-agent runs then give the measured figure. `make pilot-multi ARGS="--cases N --runs R"` changes the size.

**Measuring the multi-agent's cost** is that one command, `make pilot-multi`. Every multi-agent reply carries its spend per role (`usage.by_role`), the runner keeps it in `usage_by_role`, and `cost.json` reports the mean cost per conversation for each role. That is the figure the budget needs.

**Order the runs depend on.**
1. The pilot, to set `costs.json["multi"]`, so the ablation's reservation is priced from a measurement.
2. The ablation. Its `winner` field applies the stated rule: multi ships only if the paired 95% interval of its pass-rate gain lies above zero.
3. `make models PATTERN=<winner>`.
4. The all-tools pass. Its comparison arm is run 1 of the ablation's multi arm, which has the same seed.

**The all-tools arm and the tool share.** Without a model, `make tool-tokens` (`results/orchestration/tokens.json`) shows that every visible tool's schema takes more than the 1,500-token tool share on its own. Step selection shows a small fraction of that (the file has the figures for each case). So an all-tools executor call can't keep every section within its share. In that arm only, a call without turns (the executor's) may use the unused 4,000-token recent-turns share for tools (`PromptInput.tools_use_turns_share`). Every visible tool then fits and the call stays under 16,000 tokens. The shipped setting is step selection.

**Not done in this branch, and why:**
- Decision records 001 to 004, 007, 008 and 010. They need the paid results, and this builder may write only records 150 to 159.
- `Settings.pattern` stays `single` until record 007 (env `TELLER_PATTERN` overrides it).
- `evals/thresholds.yaml` is unchanged.
- Re-recording `ci12` (and `e2e`, which doesn't exist until M9) and `make ci-push`, which is paid or pushes.

The single agent's requests are byte-identical to the M2 build, so the existing `ci12` set still replays. The multi-agent has no recording until the orchestrator records one under the shipped profile.

# 194: M8's paid harnesses: learning on and off, root-cause reruns, the A/B run, the shipped system's unanswerable questions

**Context.** WP 8.2, 8.3, 8.7 and 8.9 are paid runs (rows `learning_dev` 240, `rca` 360, `sim_ab`
320, `unanswerable` 30). This parallel build may not spend, so it builds each run as a command in
`evals/m8.py` with a make target, tests it on scripted runs, and leaves the runs to the
orchestrator. M5's pattern is reused: each command reserves its row, runs through the runner or the
simulator, records spend after every chunk, and releases the row even after a failure.

**Decision.**
- **Learning on and off** (`make learning-dev`). Both arms are the multi-agent with defenses on and
  prompt version v004, 24 dev cases × 5. The off arm has no memory. From its failures, one lesson
  per failing case (its first failing run) is proposed by the reflection role and activated only
  after a rerun of that case with the lesson (and the lessons already active) passes; exemplars come
  from each case's first passing run. The book is frozen to `prompts/memory/snapshot-<hash>.json`
  and the on arm reads it (`ExperimentSpec.memory`). The reservation is 264 conversations: both
  arms plus at most one rerun a case, so the row is sized 24 over its 240 in the ledger.
  `results/learning/summary.json` gives both arms and the paired difference (on minus off) with its
  interval (cases resampled 10,000 times, seed 0), the snapshot and its hash.
  Lessons from a dev failure are judged again on the same dev cases, so the on arm's dev gain is
  optimistic; the held-out run (M10) is the real test, as the hand-off says.
- **Root-cause reruns** (`make rca-run N= V= BEFORE=`). "Before" is an existing arm's 24 × 5 runs
  copied into `results/rca/<n>/before/` with its source named; "after" is a fresh 24 × 5 run on the
  fix's prompt version; `results/rca/<n>/summary.json` holds the paired difference. Three after-runs
  are the row's 360. `evals/rca_check.py` checks each `docs/rca/NN-*.md` for the Part line, the six
  sections, a results path and an interval, and that the analyses cover different parts.
- **The A/B run** (`make ab-run A= B=`). Refuses unless `docs/ab-plan.md` is committed and unchanged;
  the result names the last commit that changed the plan. The 320 session specs keep their seeds,
  scripts and faults; arms are reassigned by stratum (scenario × fault) so each arm has 160 and no
  stratum differs by more than one. The simulator gained per-arm profiles (pattern, prompt version,
  defenses, step limit); with none set it is unchanged, so the M3 traffic set still replays. The run
  records into a new set, `simulator/recordings/traffic-ab.jsonl.gz`; replacing `traffic` with it is
  the orchestrator's step after the run. `results/ab/summary.json` has the contract's fields (arms,
  n_per_arm, metric, difference, interval, plan_commit) plus the balance table.
- **Unanswerable questions with the shipped system** (`make unanswerable-shipped`): the pattern,
  prompt version, defenses and retriever from the settings, and an optional lesson snapshot, into
  `results/hallucination/shipped.jsonl`; `make hallucination RUNS=` reports both parts of the
  hallucination rate separately.
- **The runner** passes `ExperimentSpec.prompt_version` to the multi-agent when that version holds
  the multi-agent prompts (v003 and later); before, the multi-agent always used `limits.yaml`'s
  version. Nothing that ran before changes: M5's commands already pass v003.

**Known limit.** The simulator's search faults (search outage, poisoned document) act on the
benchmark's `KB_search` call. Since M4 the agent's `search_policy` is answered by Teller's own
retriever in the host, so with the configured retriever those faults never reach a search. The A/B
arms differ only by prompt version, so both arms see the same limit; the summary's per-fault view
shows it, and a fix belongs in the simulator (inject the fault into the host search too).

**Evidence.** `tests/evals/test_m8.py` and `tests/evals/test_rca.py` on scripted runs; none of the
paid runs has happened.

**What would change it.** A budget too small for 264 learning conversations (then the reruns are
the first thing cut, and lessons stay unactivated rather than active without a rerun).

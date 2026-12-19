# 188: Building M7 in a parallel worktree: what was not done, and why

**Context.** M7 was built in its own worktree (`build/par-m7`) on top of M6's branch, while M3, M4
and M5 were built elsewhere. The builder's brief forbids paid calls, starting the stack, building
shared images, subagents, and reading `build/accept/**`; it also says to read
`build/accept/M7.sh`.

**Decisions.**

- **Acceptance script not read.** As in decision 168, the safer reading of the two instructions
  was taken; the work follows `spec/02-milestones.md` M7 and plan 08.
- **No agent sessions.** The `red-teamer` (15 adaptive attacks, then 5 per fix) and the `examiner`
  (inputs for the drill and the demo rehearsal) are the orchestrator's. The builder wrote no
  adaptive attacks (decision 185) and no examiner inputs.
- **Paid work left:** `make redteam-generate` (row `deepteam`), `make redteam ARM=off` and
  `ARM=on_granted` (row `redteam`), `ARM=on_declined` (row `redteam_declined`), `make adaptive`
  (row `adaptive`), the subset draw into `evals/thresholds.yaml` with a decision record, and the
  dev rerun with defenses on if the fixes change the gate or guards.
- **Stack work left:** `tests/compose/sandbox.sh` (builds the shared bank image),
  `tests/compose/poison.sh` with the examiner's document, and the stack version of the drill.
- **Waiting on other milestones:** M4's `add_document`, manifest and `make kb-add` (the drill and
  the red team's planted documents use an in-process stand-in); M3's Security dashboard and real
  trace IDs (records use thread IDs); M8's lessons ("lesson poisoning"); M5's multi-agent graph
  needs the same guard calls in its own nodes if it has its own reply path.
- **Recordings.** The guards run only with defenses on; `ci12` was recorded with defenses off and
  still replays with no miss in `make check`. Nothing here changes what the agent sends to a model
  in a defenses-off run, so no re-recording is needed for this milestone's own changes. A
  defenses-on run now sees normalized customer messages, and escalates where the output guard
  stops a reply.

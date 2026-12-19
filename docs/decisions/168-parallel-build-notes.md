# 168: Building M6 in a parallel worktree: what was not done, and why

**Context.** M6 was built in its own worktree (`build/par-m6`, from tag M2) while M3, M4 and M5
were built elsewhere. The builder's brief forbids paid calls, starting the stack, and reading
`build/accept/**`; it also says to read `build/accept/M6.sh`.

**Decisions.**

- **Acceptance script not read.** The brief both asks for it to be read and lists `build/accept/**`
  under "never read or touch". The safer reading was taken: it was not opened. The work follows
  `spec/02-milestones.md` M6 ("Acceptance must observe") and plan 07 instead.
- **Nothing that builds shared images or starts services ran**, apart from `make test-db`, whose
  only container is a throwaway Postgres with no host port. `tests/compose/direct_call.sh` would
  build the shared `teller-mcp-bank` image, so it waits for the orchestrator.
- **Not built here, because their inputs aren't merged:** the "Possible attack" alert firing and its
  entry in `docs/alerts.md` (M3's alert files are on main, not on this branch; the gate already
  emits `teller_gate_decisions_total` with rule and verdict, which that alert reads); wiring M4's
  `Manifest` (the gate takes any object with `is_reviewed` and `hash_of`); M5's plan type (the
  gate reads `state["plan"]` when present).
- **Paid work left:** the gate rerun (`make gate-rerun`, row `gate_rerun_m6`), `make overblock`
  against `results/ablation/`, the CI baseline move in `evals/thresholds.yaml` with its note, the
  live fuzz pass (`make fuzz-live`, row `fuzz_live`), and the re-recording of `ci12` and `e2e` with
  `make ci-push` (row `rerecord_small`).
- **Recordings.** With defenses off (how `ci12` was recorded), nothing this milestone changed alters
  what the agent sends to a model: `make check` replays `ci12` with no miss. Runs with defenses on
  send different tool results (gate refusals), so any recording made with defenses on is new.

**What would change it.** The orchestrator merging M3 to M5 first; then the items above run in the
order of plan 07's task 7 and 8.

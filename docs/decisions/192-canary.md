# 192: The canary: stages, sticky assignment, rollback rules, and where its limits live

**Context.** HANDOFF "Canary release": a new version gets 10% of sessions, then 50%, then all; each
customer stays on one version; roll back automatically on wrongful actions, or when failures,
escalations or cost exceed the current version's by the limits in `thresholds.yaml`; show one
promotion and one rollback. Contracts section 8 puts `releases` among the improver-only tables and
`assignments` among the app's. `evals/thresholds.yaml` has an empty `canary: {}` block; the file is
protected, and this parallel build's brief forbids changing thresholds.

**Options.** For the limits: fill `thresholds.yaml` `canary` now with a decision record (what the
contract describes, but outside what this build may do); hard-code them (against "limits come from
config"); or put them in `limits.yaml` and let `thresholds.yaml` take precedence once filled
(chosen). For assignment: per session (a customer could flip between versions), or per customer for
the life of a release (chosen).

**Decision.**
- **Limits.** `CanaryLimits.load()` reads `evals/thresholds.yaml` `canary` when it is non-empty,
  else `src/teller/limits.yaml` `canary`; every event records which (`limits_source`). Values:
  stages 10, 50, 100; 20 candidate sessions a stage before it can promote; any wrongful action rolls
  back (more than 0); failure or escalation rate more than 10 points above the current version's,
  or mean cost per session over 1.25 times it, rolls back. These are starting values, not tuned on
  any run: the 10-point margin is about one standard error of a rate near 30% over 20 sessions, and
  1.25 sits below the hand-off's Cost alert (1.5 times the M1 cost). The orchestrator may move them into
  `thresholds.yaml` with a decision record; the code then uses those.
- **Assignment.** A customer's row records the version and the release it was made under. A stage
  change moves nobody; only customers not yet seen in this release are bucketed, by a SHA-256 of
  release and customer ID against the stage's share. When the release ends each customer moves at
  most once: back to the current version after a rollback, on to the new version after it reaches
  all. At most one release is live and one version current (two partial unique indexes).
- **Judging.** Rates are compared over the current stage only, both versions in the same window.
  A wrongful action counts over the whole release and rolls back at once, before the minimum
  sample. `check_and_act()` applies the verdict and logs it.
- **Storage.** `ops/sql/190_releases.sql`: `app.releases` (improver writes, app reads),
  `app.assignments` (app writes), `app.release_outcomes` (app writes, improver reads). The same
  logic runs on an in-memory store for benchmark runs and tests.
- **Demonstration.** `make canary-demo` writes `results/canary/events.jsonl` with scripted session
  outcomes, and every event says so (`metrics.outcomes: scripted`): a candidate as good as the
  current version goes 10%, 50%, all; a deliberately bad one makes a wrongful action in its third
  session and is rolled back at 10%. No model is called. A canary over live or simulator sessions
  uses the same class with `Outcome.from_session` on each finished session.

**Not wired yet.** The web host still serves the configured prompt version to everyone. Serving
`Canary.assign(customer)`'s version per conversation needs the web host to build a session per
prompt version; that is a small change in `hosts/web.py` left for the merge, because M9 owns that
file in this round.

**Evidence.** `tests/improve/test_canary.py`: 10 tests on the in-memory store, and the 8 store tests
again on Postgres 17 under `make test-db` (18 passed).

**What would change it.** Real traffic volumes, which would allow a sequential test instead of
fixed margins; a canary on model changes as well as prompts.

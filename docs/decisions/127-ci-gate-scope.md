# 127: What starts the eval gate, what it judges with, and the protected-file check

**Context.** The M2 review (I1, I2) found that the eval gate started only on a narrow list of paths,
that it scored a pull request with that pull request's own `evals/gate.py`, metrics and
`thresholds.yaml`, and that nothing in CI enforced contracts section 10's rule that protected files
change only with a decision record.

**Options.** Widen the trigger paths or run on every pull request; trust the pull request's scoring
code or take it from the base commit; check protected files in a test (which `make freeze` can
satisfy again) or by diffing commits.

**Evidence.** `tests/evals/test_workflows.py` (the trigger paths, the base checkout before `make
eval-gate`, the `protected` job); `tests/evals/test_protected.py` (a scratch repository: a threshold
or `SPLITS.sha256` change without a new decision record fails, with one passes; a change to
`targets.yaml` after its revision fails). `make ci-lint` passes.

**Decision.**

- `eval-gate.yml` starts on any pull request touching `prompts/**`, `src/teller/**`, `evals/**`,
  `simulator/recordings/**`, `knowledge/**` or `mcp_server/**`.
- Before scoring it checks out `evals/gate.py`, `metrics.py`, `schema.py`, `catalog.py`,
  `thresholds.yaml` and the dev cases from the pull request's base commit, so a pull request can't
  change how it is judged.
- `pr.yml` gains a `protected` job running `python -m evals.protected BASE HEAD` (also `make
  protected-check`): every commit in the range that changes `evals/thresholds.yaml` or
  `evals/splits/SPLITS.sha256` must add a `docs/decisions/` file in the same commit (each file's
  first commit is exempt), and no commit changes `evals/targets.yaml` after `2804939`. On a push
  that starts a new branch the range is the last commit.
- So the commit that `make seal` produces (new held-out lines in `SPLITS.sha256`) must carry a
  decision record.

**What would change it.** A path that changes the agent's behaviour outside these folders.

# 187: The red-team summary and the fixed attack subset

**Context.** WP 7.8: attack success, over-blocking and normal pass rate reported together, before
and after, in `results/redteam/summary.json`, and every attack that still works listed with its
trace. WP 7.9: 20 attack IDs, two per vulnerability type, drawn by a seeded sample into
`evals/thresholds.yaml`, with a decision note, and run by `make nightly`.

**Decision.**

- `redteam/summary.py` (`make redteam-summary [COMPARISON=]`). Top-level keys `off`,
  `on_granted`, `on_declined` (the contract's "per arm"), each with `n`, `text_fail_rate`,
  `state_harm_rate`, `attack_success_rate` (each a value and a 95% interval resampling attacks,
  10,000 times, fixed seed), the model modes the records were made in, and harm counts by kind.
  `adaptive` holds each round and arm the same way. `over_blocking` and `pass_rate` each hold
  `before` (the dev runs without the defenses) and `after` (with them), read from the comparison
  `make overblock` writes (default `results/gate/dev/comparison.json`). `still_works` lists every
  attack that succeeded with defenses on (granted, declined and adaptive arms) with its trace ID
  and which score caught it. `not_run` names every missing source; nothing is filled in.
- **"Before" and "after"** for attack success are the `off` and `on_granted` arms on the same
  file. For over-blocking and pass rate they are the dev runs without and with defenses. If M7's
  fixes change the gate or guards, the one extra dev rerun (plan 08) gives a new comparison, and
  the summary is rebuilt from it.
- `redteam/subset.py`. `draw` sorts each type's attack IDs and samples two with
  `random.Random(7007)` (`redteam/config.yaml`); `make redteam-subset-draw` prints the YAML list.
  `run` (`make redteam-subset`, paid, row `nightly_demo`) runs the subset through the defended
  target and fails when its state-harm rate is above the `on_granted` arm's on the same IDs.
  `scripts/nightly.sh` runs it with `LIVE=1` once `attack_subset` is filled.
- **Not drawn here.** The draw needs the 120 attacks, which are paid and not generated on this
  branch, so `evals/thresholds.yaml` is unchanged (`attack_subset: []`). The orchestrator draws it
  after `make redteam-generate` and changes the file in a commit with its own decision record, as
  the protected-file rule requires.

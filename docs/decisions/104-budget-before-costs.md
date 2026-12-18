# 104: The budget ledger before costs are measured, and what it enforces

`spec/01-contracts.md` section 11 has `scripts/budget.py` cost a reservation from measured dollars per
conversation in `results/budget/costs.json`, which M1 writes. Two needs come before that file
exists: the M0 checkpoint's model probe (row `models_probe`, controller ruling) and M1's own pilot.

**Estimate.** Until `costs.json` exists, `reserve` and `drop-plan` cost a conversation at
`unmeasured_usd_per_conversation` from `scripts/budget_rows.yaml`, set to $0.05. SPEC.md section 6
estimates well under a cent per conversation at the A22 prices, so the estimate is deliberately
high: it makes reservations refuse early rather than late. Reservations costed this way carry the
note `estimated`. `project` prints "not measured" until `costs.json` exists.

**What the ledger enforces (after the M0 review, I1 to I3).**

- **Reserving.** `reserve` refuses when spent plus outstanding reservations plus the new one would
  pass 85% of the ceiling. It also refuses when a ledger line other than the last is broken.
- **Recording spend.** `record` refuses unknown rows, negative or non-finite amounts, and any row
  without an open reservation, meaning reserved and not yet released. A record past the
  outstanding reservation is still written, because the money was spent, but it carries the note
  `over_reservation` and prints a warning. `--usd reserved` records the outstanding reservation,
  for runs whose provider reported no cost.
- **The ceiling.** It is `TELLER_BUDGET_USD` in the repo's `.env`. The environment can only lower
  it, and a non-finite, zero, negative or non-numeric value is refused.
- **Overrides.** `BUDGET_DIR` and `ENV_FILE` are honoured only for paths outside the repo, and each
  use is printed on stderr. `BUDGET_DIR` on its own is refused while the repo's `.env` sets a
  ceiling, so the real ledger can't be swapped for an empty one. The locked M0 acceptance probe sets
  only `BUDGET_DIR`. It runs in the `dev` container, where `.env` is masked (I10), so it passes.
- **After a crash.** An append after a cut-off last line starts on a new line in the same write, so
  the new event is kept.

**What it does not guarantee.** The ledger records what callers tell it. A paid caller that never
calls `reserve` or `record` isn't stopped by this script. Each paid entry point (M1 onward) must hold
a reservation, and its tests must show that it does. Reservations aren't serialised by a file lock,
so two reservations made at exactly the same moment could both pass (M1 in the review, deferred).

# 104: Budget reservations before costs are measured

`spec/01-contracts.md` section 11 has `scripts/budget.py` cost reservations from measured dollars per
conversation in `results/budget/costs.json`, which M1 writes. Two M0 needs come before that file
exists: the M0 checkpoint's model probe (row `models_probe`, controller ruling) and M1's own pilot.

**Choice.** Until `costs.json` exists, `reserve` and `drop-plan` cost a conversation at
`unmeasured_usd_per_conversation` from `scripts/budget_rows.yaml`, set to $0.05. SPEC.md section 6
estimates well under a cent per conversation at the A22 prices, so this is deliberately high: it can
only make a reservation refuse early, never let spend pass the ceiling. Such reservations carry the
note `estimated` in the ledger. `project` still prints "not measured" until `costs.json` exists.

**Also.** `drop-plan --apply` appends a `drop` event per dropped row, which is how the ledger records
dropped rows for `status` and the report. Without `--apply` it only prints the plan.

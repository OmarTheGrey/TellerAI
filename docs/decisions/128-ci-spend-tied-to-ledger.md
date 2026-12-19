# 128: CI's spending cap follows the blocked_pr reservation

**Context.** The eval gate in CI spends up to the GitHub secret `TELLER_CI_BUDGET_USD`. It was set
once, to the `blocked_pr` reservation ($6.39), and releasing the row didn't change it, so any later
pull request touching the trigger paths could spend up to that cap with no open reservation (M2
review I4), against contracts section 11.

**Options.** Clear the secret by hand after each run; make the row move only together with the
secret.

**Evidence.** `tests/test_budget.py::test_ci_row_moves_only_with_the_ci_secret`: `budget.py reserve`
or `release` of `blocked_pr` is refused unless it comes through the wrapper. On 2026-12-19 `make
ci-secrets` set `TELLER_CI_BUDGET_USD` to 0.00 (the row is released).

**Decision.** `blocked_pr` is marked `ci: true` in `scripts/budget_rows.yaml`. `budget.py` refuses to
reserve or release such a row unless `TELLER_CI_SECRET_SYNC=1`, which only `make ci-reserve` and
`make ci-release` (`scripts/supervisor/ci_row.sh`) set. Each of them ends with `make ci-secrets`, so
the secret equals what is left of the reservation: the reservation after `ci-reserve`, 0 after
`ci-release`. `ci-release` first runs `make ci-ledger`, so finished CI runs are recorded before the
row closes. The gate already refuses a cap of 0 and fails closed.

**What would change it.** A second row that funds CI (mark it `ci: true` too).

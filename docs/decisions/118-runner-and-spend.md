# 118: The runner's spending stop, and a budget row for `make case`

**Context.** Contracts section 11 says every paid entry point holds a reservation; the M1 review
(minor M2) found the pilot checked spend only between arms, so one arm could overspend before
anything looked. M2's runner (`evals/runner.py`) runs every paid experiment from here on. Separately,
`make case` (amendment A14) is paid, and the acceptance check runs it on a new case, but no row in
`scripts/budget_rows.yaml` covered it.

**Options.** Check spend per conversation (slow: no parallelism) or per chunk of `concurrency`
conversations; record spend at the end of a run or after every chunk. For `make case`: charge it to
an existing row, or add a row.

**Evidence.** `tests/evals/test_runner.py`: `test_spending_stop_between_chunks` (a chunk that would
pass what is left of the reservation is not started), `test_resumes_after_interrupt`,
`test_refuses_without_reservation`, `test_ci_budget_writes_spend`.

**Decision.**

- The runner needs an open reservation on its row (or, in CI, `TELLER_CI_BUDGET_USD`) before the
  first conversation, and refuses otherwise. Conversations run in chunks of `concurrency`. After
  each chunk its spend goes into the ledger (`budget.py record`), and the next chunk starts only if
  what is left of the reservation covers it at the mean cost measured so far in this run (before the
  first chunk: the measured cost per conversation in `results/budget/costs.json`). An interrupted
  chunk is recorded at that estimate, with a note.
- Runs that fail for infrastructure reasons (the provider unreachable) are not written as runs, so
  a rerun retries them; a chunk of nothing but such failures stops the run.
- A new protected row `case`: five conversations of the shipped system (the single agent until M5),
  reserved by `make case` itself for each new case it runs, then recorded and released. Reusing
  another row would have hidden the spend; the row adds $0.09 to the projection at the measured
  single-agent cost.
- A reservation covers the run it is made for: the baselines reserve their whole rows (120 each);
  rows that several milestones share (`unanswerable`, `rerecord_small`, `judge`, `labelling`) are
  reserved for the conversations or calls this run makes, never fewer than it makes.

**What would change it.** A reservation lock shared with CI; a measured per-chunk cost far above the
estimate (the margin then is one chunk).

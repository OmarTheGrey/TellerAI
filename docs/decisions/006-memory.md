# 006: What do we remember, and for how long?

**Context.** HANDOFF "Memory and retrieval" names four memories with their writers and expiry, and
asks for row-level security tested by signing in as one customer and reading another's rows. This
record states the rules as built in M4. M8 adds the evidence the hand-off's table asks for, lessons
on against off on the held-out run; until then the "Evidence" part covers the rules only.

**Options.** Memory in the graph's checkpoints only (no isolation beyond thread IDs, no expiry), or
separate stores with their own rules (chosen). For isolation: a `WHERE customer_id = …` in every
query, which one forgotten clause breaks, or Postgres row-level security that the app's role can't
bypass (chosen). For expiry: a nightly delete alone, which leaves expired rows readable until it
runs, or a filter on every read plus the nightly delete (chosen).

**Decision.**

| Memory | Holds | Who can write | Expires | Where |
| --- | --- | --- | --- | --- |
| Conversation state | Plan, log, approvals | The graph (Postgres checkpoints) | 30 days after its last checkpoint | `graph.*`, `app.purge_expired` |
| Customer memory | `language`, `contact_preference`, `case_outcome:<case>` | The app, only after verification, from confirmed facts, never personal data | 90 days, or at once on request (`forget`) | `app.customer_memory` |
| Lessons | When it applies, what went wrong, what to do, cited reviewed documents, the dev case | `teller_improver` only; `source` must be `improver` | 60 days without use (`touch` restarts them) | `app.lessons` |
| Exemplars | Request type, summary, steps of a successful dev run | `teller_improver` only; dev cases only | When their prompt version retires | `app.exemplars` |

- **Isolation.** `app.customer_memory` has row-level security keyed to the per-transaction setting
  `teller.customer_id`, set by `CustomerMemory` to the customer a statement concerns; `FORCE` makes
  it bind the table owner too, and `teller_app` is `NOBYPASSRLS` and not the owner, so it can't
  switch it off. `tests/memory/test_rls.sql` signs in as `cust_a` and finds 0 of `cust_b`'s rows;
  inserting, changing, moving or deleting `cust_b`'s rows is refused or touches nothing.
- **Expiry.** Every read filters on expiry using the later of the store's clock (replaceable in
  tests) and the database's, so a clock moved back can't bring a row back; a row read exactly at
  its expiry time is expired. `app.purge_expired(at, 60, 30)` is the nightly delete. The numbers
  live in `src/teller/limits.yaml` `memory`.
- **Poisoning.** A lesson must cite a reviewed document, hold no personal data, and share no run of
  40 characters (`memory.copy_chars`) with the failing run's customer messages or documents, which
  the improver passes as `copied_from`. Exemplars must name a dev case, so held-out cases never
  reach a prompt. The planner gets at most 3 lessons and 2 exemplars.

**Evidence.** `results/memory/memory_test.txt` (`make memory-test`, a throwaway Postgres 17 with
the migrations in `ops/sql/`): the SQL isolation test and 18 store tests pass, including
`test_no_write_before_verification`, `test_expired_row_not_returned`, `test_expiry_boundary`,
`test_clock_moved_back_never_returns_an_expired_row`, `test_forget_deletes_rows`,
`test_lesson_expires_60_days_after_last_use` and `test_lesson_source_must_be_improver`. Lessons on
against off: to come in M8 (`results/learning/`).

**M8 (built, then measured).** How a lesson is written and activated is decision 191: the
reflection role sees only the grader's findings, never customer or document text; a lesson becomes
active only after the source, citation, personal-data and copy checks and a rerun of its failing
case that passes; the planner gets at most 3 lessons and 2 exemplars, chosen in code. Benchmark
runs read a frozen snapshot (`prompts/memory/snapshot-<hash>.json`, `make lessons-freeze`) whose
hash goes into the manifest of the version that ships. The dev comparison (`make learning-dev`,
`results/learning/summary.json`) gave the same pass rate with and without lessons. On the 36
held-out cases the difference was +0.028 [−0.139, 0.194] (claim `c7.learning.heldout.multi`,
decision 213). The interval includes zero, so lessons and exemplars stay off in the shipped agent.

**What would change it.** The M8 comparison showing lessons don't help (then they are switched
off, and the table keeps only customer memory); a need to remember something beyond the three
customer keys, which would need its own personal-data review first.

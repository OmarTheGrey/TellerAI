# 145: Where the memory tests run

**Context.** WP 4.5 wants customer memory, lessons and exemplars tested, and isolation tested in SQL
(`tests/memory/test_rls.sql`). `make check` runs inside the dev container with no database and
must stay near two minutes; the stack may not be started from a parallel worktree.

**Options.** Start Postgres inside `make check`; fake the database in Python (row-level security
and expiry would then be untested); or a separate target with a throwaway Postgres (chosen).

**Decision.**

- `make memory-test` (`scripts/memory_test.sh`) starts the compose service `pg-test`: the same
  pinned Postgres 17 image as the stack, no host port, no volume, data in memory, trust auth on the
  internal network. It applies `ops/sql/*.sql` with `psql`, runs `test_rls.sql` (which stops at the
  first breach), runs `pytest tests/memory` against it, removes the container, and keeps the output
  in `results/memory/memory_test.txt`.
- The rules that need no database (no write before verification, keys, personal data, the
  improver-only source, citing reviewed policy, no copied text, dev cases only) run in `make check`
  with a connection that fails if touched, which also proves a refused write never reaches SQL.
  The tests that need Postgres are skipped there, with the reason "run make memory-test".
- The SQL tests connect as the superuser to seed and switch to `teller_app` or `teller_improver`
  with `SET ROLE`, because the superuser bypasses row-level security. Login roles with passwords
  for the app and the improver belong to the service wiring in M6 and M9.
- Expiry reads use the later of the store's clock and the database's `now()`; tests start their
  clock at the real time so both agree, then move it forward to cross a boundary.

**What would change it.** CI gaining a Postgres service (then `make memory-test` joins `pr.yml`;
not done here because `.github/workflows` changes and `make ci-push` belong to the orchestrator).

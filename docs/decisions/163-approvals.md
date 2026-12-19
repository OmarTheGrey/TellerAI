# 163: Approvals: where they are consumed, how they are stored and tested

**Context.** Contracts section 7: an approval matches one call hash, is consumed by the act node,
and expires after 5 minutes. The plan fixes `ApprovalStore(conn)` with `request`, `decide`,
`consume` and `expire`. The core never does I/O, and LangGraph re-runs a node from the top when it
resumes.

**Decisions.**

- **Consumed in the approve node, not act.** `act` pauses for its tool results and re-runs from the
  top when they return, so a consume there would run twice and refuse the call the second time. The
  approve node runs its code after the operator's answer exactly once, and nothing changes between
  approve and act. It calls `Deps.consume_approval(thread, call_hash)`; a host with a store supplies
  it, and a granted answer with no matching granted, unexpired, unused row is refused like a decline.
  The benchmark host has no store: its approvals are answered from the run's setting (contracts
  section 5), as before.
- **The hash.** `ToolCall.call_hash` already covers the inner tool, every argument and the customer,
  so an approval for call A can't be used for call B that differs in one argument or customer.
- **Storage.** `ops/sql/060_approvals.sql`, table `app.approvals`. Numbered 060 so it can't collide
  with migrations other milestones add in parallel (M4, M5). Times are epoch seconds from the store's
  clock, so tests can move time; `teller_app` may select, insert and update but not delete.
  Without a connection the store keeps rows in memory with the same rules.
- **Tests.** Every approval case runs against the memory store in `make check` and against Postgres
  under `make test-db`: one `postgres` container (the stack's own pinned image) on its own internal
  network, no host port, trust auth so no password exists, removed after the run.
- **Web host.** Approval events carry the store's row ID; `POST /approvals/{id}` decides the row,
  then resumes the core, which consumes it. `app.state.expire_approvals(now)` expires rows left
  waiting, publishes an escalation and tells the core the call was not approved. The default wiring
  now uses the rule gate, so the M1 guard that refused to start without `TELLER_DEV_ALLOW_ALL`
  (it existed only because the gate allowed everything) is gone.

**Evidence.** `tests/gate/test_approvals.py` (13 cases with Postgres, 8 without),
`tests/hosts/test_web.py`, `tests/core/test_autonomy.py`.

**What would change it.** A checkpointer setup where approve can re-run after its answer (then the
consume needs its own idempotency key), or M9's console needing approvals edited before granting.

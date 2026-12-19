# 176: The product web host merged with M5's restart recovery and M6's approvals

**Date:** 2026-12-19. This merges `build/int` (main, M5 and M6) into M9. Only
`src/teller/hosts/web.py` conflicted.

**What each side brought and keeps:**
- **M9 (decision 172):**
  - Message IDs.
  - Chat refused while an approval waits.
  - The customer-then-operator stages.
  - Operator endpoints.
  - Reply, tool and hand-over events.
  - `Last-Event-ID`.
- **M5 (decision 153):**
  - `checkpointer()` and `graph_dsn()`.
  - A thread the checkpointer holds is never started again.
  - A `tools` step left by a restart runs first, with the same idempotency keys, and publishes
    `recovered`.
  - `POST /threads/{id}/resume`: 404 for an unknown thread, 409 when nothing is pending.
- **M6:**
  - The default wiring: `teller.sessions.agent_session(Settings().pattern, ...)` behind
    `RuleGate`, with no dev guard.
  - `create_app(approvals=ApprovalStore)`, `app.state.hub` (with `.store`) and
    `app.state.expire_approvals(now)`.
  - The core consumes approvals through `deps.consume_approval`.

**How the approval stages sit on M6's store:**
- Each core approval item becomes one `ApprovalStore` row. That row's ID is the approval ID
  clients see. The core's item ID (`thread:call`) stays internal and keys the resume value.
- The customer's yes on an irreversible call only moves the web's view to `awaiting_operator`. The
  store row stays `pending`.
- The store records the decision that settles the row:
  - a decline, from either side
  - the customer's yes on a reversible call
  - the operator's yes on an irreversible one, with `decided_by` set to that actor
- The core then consumes the granted row once, for exactly that call hash.
- Expiry comes from the store: its clock and `gate.approval_expiry_s`. The web's separate
  `web.approval_expiry_s` was removed, so there is one source. `TELLER_APPROVAL_EXPIRY_S` still
  shortens it for the browser test.
- An expired approval does all of the following:
  - publishes `approval_expired`
  - publishes `escalate` with `{reason: approval_waiting, approval_id}`, which is M6's event
  - puts the thread in the operator queue as an escalation
  - resumes the core with "declined", so the call never runs
- Expiry is found three ways: a decision after the deadline (410), `expire_approvals(now)`, or the
  operator queue's sweep.

**Tests that contradicted each other, and which one stays:**
- M6's `test_approval_endpoint_continues_the_conversation` let one `POST /approvals/{id}`
  (actor implied operator) run an irreversible `change_user_email`. M9's version needs the
  customer's yes and then the operator's approval. **M9's is kept**, because it is stricter and it
  is the hand-off's table: irreversible means customer confirms, operator approves.
- M6's version answered a second decision with 404, because it dropped the row from memory. M9's
  answers 409 ("already decided"). **409 is kept.** Both refuse, and the row still exists in the
  store and the audit log. The test sits in `tests/hosts/test_web.py`.
- M9's host tests no longer post the core's item ID (`t:c1`). They read the store's approval ID
  from the approval event.

**Default wiring split:** `_default_wiring(session, runtime)` keeps M6's signature and returns
`(session, runtime)`. `_default_extras(world)` adds the product's providers: the customer path,
policy passages, the demo customer list and the operator key.

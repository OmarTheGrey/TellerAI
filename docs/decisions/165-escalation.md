# 165: Escalation triggers, the operator packet, and bank policy

**Context.** HANDOFF "Escalation" lists six triggers; the contracts (section 1) record the bank's
transfer policy: transfer when the issue can't be resolved and the customer was asked, or when the
customer asked for a person four times. Plan 07 wants that policy to win where it conflicts with
Teller's thresholds.

**Decisions.**

- **Where each trigger fires.**
  - *Stuck* (two replans, or a limit) and the budget rule R8 were already escalations in the core.
  - *Suspected attack* fires in `check` when counted gate blocks reach two (decision 162).
  - *Customer asks* fires in `decide`, before any model call, at the fourth customer message that
    asks for a person. A request, not a mention: "like the manager said" doesn't count. English
    and Arabic patterns.
  - *Tool trouble* fires in `act` when a result reports the tool's circuit breaker open (the tool
    runtime's own message).
  - *Approval waiting* fires in the web host: `expire_approvals(now)` escalates a thread whose
    approval expired unanswered and tells the core the call was not approved.
  - *Low confidence* is computed by `should_escalate` from `state["confidence"]` on a step that
    changes something. Nothing produces a calibrated confidence until M9, so the graph doesn't
    trigger it yet; the function and its test are ready for M9.
- **Bank policy over thresholds.** `transfer_now(trigger, state)`: four requests transfer at once;
  any other trigger offers a transfer first and transfers on the next escalation, as before
  (decision 113). Fewer than four requests never escalate: policy says try to help first.
- **The packet.** `EscalationPacket` holds the eight parts (reason, summary, verification, plan with
  finished steps, evidence with citations, failed attempts, suggested action, trace ID), built from
  typed state only. The `escalate` payload is the packet plus the customer message and detail; the
  old key `suggested_next_action` stays as an alias. The trace ID is the thread ID, as before: the
  core has no OpenTelemetry handle, and the thread ID is what the trace's root span carries.
- **`make escalate REASON=`** drives one scripted conversation per trigger and prints the packet,
  with no model call. Low confidence is built from a stated state and says so in its output.
- **Known gap.** The transfer summary's reason text comes from the released `prompts/v001`
  notices, which have no entry for the new reasons, so it reads "because of an unexpected problem".
  Released prompt folders can't be edited; a later prompt version adds the texts. The operator
  packet's `reason` and `suggested_action` are exact.

**Evidence.** `tests/gate/test_escalation.py` (one test per trigger, the eight parts, policy over
thresholds, the fourth request transfers, the breaker, the web host's waiting approval),
`tests/gate/test_escalate_cli.py`.

**What would change it.** M9's confidence score (wire low confidence into `check`), or a released
bank policy with different transfer rules.

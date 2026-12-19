# 113: Every call through the gate, tokens minted after the verdict, stable idempotency keys

**Context.** The M1 review found calls that skipped gate/ (I5: the benchmark host's escalation
transfer, the workflow baseline's calls), gate tokens any host could sign for anything (I5), a
transfer loop with a repeating call ID and a summary that was the customer's last line (I6), keys
that changed on every model call so a re-proposed write after a timeout could run twice (I4), and an
identical-call count that never reset (I8).

**Options.** Sign tokens in the host after the fact, or in the core only for allowed calls; key the
idempotency record by model step, customer turn, or a per-call counter of known outcomes.

**Evidence.** `tests/core/test_review_fixes.py` (transfer through the gate, end state, token and
customer in the payload, same key after a timeout, per-turn identical count), `tests/baselines/
test_workflow.py` (workflow calls gated, keyed and tokened; blocked calls not sent),
`tests/test_parity.py::test_token_is_bound_to_its_customer`, `tests/hosts/test_web.py`.

**Decision.**

- **Escalation transfer.** The first escalation says plainly what can't be done and offers a
  transfer (policy: ask first). A later escalation makes the core's `escalate` node propose
  `transfer_to_human_agents` as a `ToolCall` that goes through `check`, the gate and `act`, with an ID
  from the escalation counter (always rising). Its summary is built from typed state: the first
  request, identity status, the escalation reason and the tools that failed. After a successful
  transfer the conversation is over: `decide` answers with a fixed notice, never calls the model and
  never transfers again. The benchmark host only speaks the escalation message.
- **Workflow baseline.** Every workflow call, including the unlock, the model-filled write and its
  transfer, gets a gate verdict; a call the gate doesn't allow is never sent and the flow sees the
  refusal as its result.
- **Tokens.** The gate stays a pure function. The core's `act` calls `Deps.signer(call, customer)`
  only for calls with an allow verdict and puts the token and the customer in the `tools` payload;
  the workflow does the same. Hosts forward them and sign nothing. The request names the customer
  (`teller/customer`), and `verify_token` refuses a token minted for another customer.
- **Idempotency keys** are `idempotency_key(thread, "conversation", call_hash, n)`, where `n` counts
  this call's known outcomes. A call whose last outcome was unknown (timeout, breaker) is re-sent with
  the same key, so the bank replays the first result; once an outcome is known, a deliberate repeat
  gets a new key.
- **Identical calls** are counted per customer turn (reset at each customer message), so a record can
  be read again after a write in a later turn.

**What would change it.** M6's gate rules (the transfer rule now has a call to judge); a verified
customer ID signed into the session by the operator console in M9.

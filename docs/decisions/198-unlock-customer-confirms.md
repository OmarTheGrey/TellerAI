# 198: An unlock needs only the customer's confirmation

**Date:** 2026-12-19.

**Finding:** persona round 2, `results/personas/round2/notes/screen_reader-tool_failure.json`. The
approval to unlock the account-lookup tool waited for a bank employee and expired, so the customer
never learned which accounts they hold.

**Decision:** add `unlock_discoverable_agent_tool` to `web.customer_confirms_only` in
`src/teller/limits.yaml`, beside `log_verification`.

**Why it is safe:**
- The gate still asks (R7). The customer's confirmation is the approval, recorded once and consumed
  once, and it expires.
- R9 still blocks an unlock that no reviewed document justifies.
- The unlocked tool's own call is gated again. If it changes an account, it needs the operator.
- Its rule has no owner or sensitive arguments, which `test_only_conversation_records_skip_the_operator`
  checks for every tool on the list.

`rules.yaml` is unchanged.

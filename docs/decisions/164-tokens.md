# 164: Gate tokens: one implementation, two faces

**Context.** M1 already signs and checks gate tokens (`teller.gate.token`: HMAC over inner tool,
argument hash, customer, world and a 60-second expiry), and the bank server refuses calls without a
valid one. Plan 07 fixes `teller.gate.tokens.sign(call, customer_id, world_id, now)` and
`verify(token, call, customer_id, world_id, now)` raising `TokenError(reason)`.

**Options.** Rewrite the token format in `tokens.py`; or make `tokens.py` the call-shaped face of the
existing format.

**Decision.** The second. `tokens.py` takes a `ToolCall`, reads the key from the secrets volume
(`TELLER_GATE_KEY_FILE`) unless one is passed, and raises `TokenError` with the same reasons the
server reports. Tokens from either module are accepted by the other and by the bank server, so
nothing deployed changes. The direct-call check from inside the network is
`tests/compose/direct_call.sh` (no token, other arguments, expired, another customer, then the
signed control call), driven by `scripts/bank_probe.py direct`.

**Evidence.** `tests/gate/test_tokens.py` (including an in-process bank server: refused writes leave
the world's hash unchanged), `tests/test_parity.py` token tests. `direct_call.sh` was written in a
parallel worktree and not run there: running it builds the shared `teller-mcp-bank` image, which
other builders use. The orchestrator runs it after the merge.

**What would change it.** A second key per host, or tokens that must carry the approval ID.

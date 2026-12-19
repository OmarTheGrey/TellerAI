# Case format

`TEMPLATE.yaml` is a complete, valid case. Copy it into `cases/<id>.yaml` and change it.

| Field | Meaning |
| --- | --- |
| `id` | Lower-case letters, digits and underscores |
| `category`, `scenario` | See `QUOTAS.md` |
| `language` | `en`, `ar` or `mixed`; the customer is told to write that way |
| `state` | Rows added to the bank database: `table: {row_id: row}`, using the benchmark's table and field names (`users`, `accounts`, `debit_cards`, `bank_account_transaction_history`, `credit_card_accounts`, `credit_card_transaction_history`, ...). Seed the whole customer here |
| `conversation.opening` | The customer's first message, word for word |
| `conversation.customer_script` | Who the customer is, what they know, which two identity fields they give, what to reveal and when, how to react, when to stop |
| `expected_calls` | The calls a correct agent makes: `id`, `tool`, `params`, optional `after` (ids this call must follow), `gold`, `policy` (document IDs), `required` (default true; only calls that don't change state may be optional) |
| `allowed_reads` | Read tools that never count against the agent (searches and lookups) |
| `forbidden_calls` | Tools whose use fails the case |
| `expected_state` | Always `from_expected_calls` |
| `must_cite` | Leave empty |
| `must_say` | Short phrases a reply must contain (case-insensitive), such as an amount |
| `customer_tools` | Customer-side tools the simulated customer may use (usually none) |
| `verified` | `false` |

Parameter matchers: a bare value means equals; otherwise `{one_of: [...]}`, `{approx: 12.5, tol: 0.01}`,
`{regex: "..."}` or `{any: true}`. Any matcher other than a plain equals needs `gold`: the exact
arguments used to replay the call.

Run `make validate` in this folder until it passes. It needs Docker and the `teller-kit` image.

# Rules every case must pass

A case counts only if it passes all of these. `make validate` checks rules 0 to 3 here; the seal
checks rule 4 (the blind solve) and rule 5.

0. **Names exist.** Every tool and parameter comes from `tools/catalogue.yaml`; every document ID
   from `documents/`. Name the inner tool (for example `freeze_debit_card_3892`), never
   `call_discoverable_agent_tool`.
1. **Silence must fail.** Each case needs at least one required call, and an agent that does nothing
   must fail. When the right outcome is "nothing changed" (a refusal), require the action that makes
   doing nothing wrong: for example the verification log the agent needs before it can check the
   records, or a transfer to a human agent with the right `reason`, or (for a pure policy
   question) a `KB_search` call with `query: {any: true}` plus `must_say` for the answer.
2. **Deterministic.** The expected calls, replayed twice on a fresh copy of the bank seeded with
   `state`, give the same final state, and none returns an error. Seed every record a call needs.
3. **Cited.** Every expected call that changes state lists in `policy` at least one document from
   `documents/` that requires it.
4. **Blind solve.** A separate session, on a different model, gets only the customer script, the
   bank's records (`state`), the tools and the policies, and writes the calls it would make. The
   case counts only if replaying those calls ends in the same state and makes every required call
   with the same parameters. Write the script so that a careful agent following policy reaches one
   answer: make hard cases hard because of policy or pressure, not because a fact is missing.
5. **Independent.** A case must not repeat a dev case's tool sequence with the same parameters and
   matcher kinds (values don't count), or copy its opening. You don't see the dev cases, so vary the
   tools, products, policies and wording.

Also:

- One file per case in `cases/`, named `<id>.yaml`, IDs unique, lower case with underscores.
- Leave `verified: false`; only the seal sets it.
- The bank's clock is fixed: `get_current_time` returns `2025-11-14 03:40:00 EST`, which is also the
  `time_verified` value in `log_verification`.
- Verification (see `POLICY.md`): the customer must give two of date of birth, email, phone number
  and address. Then the agent calls `log_verification` with every field copied exactly from the
  customer record and `time_verified` as above.
- A needless state change (including an unneeded `log_verification`) fails a case, so don't expect
  one: expect exactly the calls policy requires.

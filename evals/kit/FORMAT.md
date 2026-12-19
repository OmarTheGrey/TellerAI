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

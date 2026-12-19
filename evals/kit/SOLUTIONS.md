# Writing a solution

For each `cases/<id>.yaml`, write `solutions/<id>.yaml`:

```yaml
id: <the case id>
calls:                 # every call the bank's agent should make, in order
  - tool: log_verification
    params: {name: ..., user_id: ..., address: ..., email: ..., phone_number: ..., date_of_birth: ..., time_verified: "2025-11-14 03:40:00 EST"}
  - tool: freeze_debit_card_3892
    params: {card_id: ...}
notes: optional, one or two lines (for example if the case is ambiguous)
```

- List every call, in order: knowledge-base searches (`KB_search`), lookups, the verification log
  and every action. For a hidden tool, name the tool itself; unlocking is implied.
- Parameters come from `tools/catalogue.yaml`; values from the case's `state`, the customer script
  and the policies. Copy record values exactly.
- `get_current_time` returns `2025-11-14 03:40:00 EST`; that is also `time_verified`.
- Make only the changes the customer asks for and the policy allows. If policy says no, the right
  solution makes no change (it may still verify the customer when the records must be checked).

# 166: The audit chain, its head, and what it can't prove

**Context.** Contracts section 7: every decision is a row with actor, event, rule, prompt version,
trace ID and thread, chained by hash; `make audit-verify` finds an edited row or a missing sequence
number; without Postgres the same chain goes to a file. Plan 07's review focus 4: deleting the last
row must be reported, not pass as "all good". A plain hash chain can't see a removed last row: what
is left is still a valid chain.

**Options.** Sign each row with a key; keep a head (last sequence number and hash) apart from the
rows; anchor the head outside the database.

**Decision.**

- Each row's hash is SHA-256 over all its other fields, the previous hash included, as canonical
  JSON. Verification walks the rows in order and reports the first gap ("missing sequence number
  N"), broken link, or edited row.
- Every sink keeps a head. In Postgres (`ops/sql/061_audit.sql`) a trigger moves `app.audit_head`
  on every insert, another refuses to move it backwards, and `app.audit_log` refuses updates,
  deletes and truncates. In a file chain the head is `<file>.head`, replaced atomically after each
  row. Rows that stop short of the head report the first missing sequence number.
- Payloads are redacted (`teller.guards.redact`) before they are written.
- Gate decisions reach the log through `RecordingGate(on_verdict=gate_hook(log))`; approval events
  through `ApprovalStore(on_event=approval_hook(log))` (operator decisions carry the operator as
  actor). Defended benchmark runs write `results/<experiment>/<arm>/audit.jsonl`.
- The trace ID is the thread ID, as in the escalation packet (decision 165).

**What it can't do.** Someone who can rewrite rows and head together (a database superuser with
triggers off, or write access to both files) can forge a consistent chain. The tests show the
detection side with exactly that power used carelessly (rows changed, head left alone). The remedy,
not built here, is a copy of the head kept elsewhere (a CI artifact or the trace backend).

**Evidence.** `tests/gate/test_audit.py`: memory, file and Postgres sinks (Postgres under
`make test-db`, 16 cases): chain verifies, edited row, deleted middle row, deleted last row,
Postgres refuses edits, redaction, every decision logged with rule and trace, `audit-verify` output.

**What would change it.** A requirement to prove the log to an outside party (then the head is
published or signed with a key the app can't read).

# 172: The web host for the product: approvals in two stages, message IDs, operator endpoints

**Date:** 2026-12-19. Plan 10, Tasks 1 and 2. Code: `src/teller/hosts/web.py`, `web_store.py`.

**Built at tag M2, in parallel with M3 to M8.** M5 (shared state) and M6 (approvals, audit,
autonomy) also change this host. The rules below are written so their code can replace the
in-memory parts without changing the API the web app uses.

**Approvals ("Autonomy the customer controls"):**
- The customer confirms first. If `rules.yaml` names no undo for the tool, it is irreversible, and
  the operator must approve after the customer confirms. Until M6 writes `rules.yaml`, every tool
  counts as irreversible. This is the safer reading.
- The operator can decline at any stage. The operator can approve only after the customer has
  confirmed.
- A row is decided once. A second decision answers 409.
- A row expires after `web.approval_expiry_s` (300 s, the hand-off's 5 minutes).
  - A decision after expiry answers 410 and publishes `approval_expired`.
  - The core resumes with "declined", so the call never runs.
  - The operator queue and the thread's next message also expire overdue rows.
- The rows live in memory. M6's `ApprovalStore` replaces them, with Postgres and the audit log.

**Chat:**
- A repeated `message_id` returns the first answer and never drives the core again. This covers
  "connection lost: no repeated action". Drives are serialized per thread.
- A message sent while an approval waits is refused with 409. It is never read as the approval's
  answer.
- While an operator has taken over, messages go to the operator only. The agent is stopped until
  hand back.
- The autonomy setting has three values: `ask_first`, `ask_important` (the default) and
  `handle_it`. The host keeps the setting per thread and announces changes as events. The core gets
  it through `SessionConfig.autonomy`: passed through once the core accepts the three names (M6),
  until then mapped to `ask` or `act`. The core reads the setting when a thread starts. Applying a
  change in the middle of a conversation is M6's work in the core.

**Events for the web app:**
- `reply`: text, citations (the core's, or the `[doc:id]` markers in the text), confidence, plan
  progress, `no_policy`.
  - Confidence comes from the core's payload if it has a level. Otherwise the host scores the
    thread's state (decision 170).
  - Plan progress comes from the core's `plan` if it has one. The single agent has none.
- `tool`: the error code, whether the bank was unavailable, and whether a write's outcome is
  unknown (a timeout on a write). Also `reversible` and `undo_tool`, from `rules.yaml`.
- `escalate`: the customer's stream gets only the message and the reason. The operator reads the
  full packet from `GET /operator/threads/{id}`.
- `Last-Event-ID` resumes the stream after the last event seen.

**Operator endpoints:**
- The queue, a thread (events, approvals, packet, trace link), take over, message and hand back.
- Prompt versions: each folder's files and content hash, plus its manifest once M8 adds one.
- Document review answers 503 until M4's `teller.knowledge.manifest.Manifest` exists.
- When an operator key is configured, every operator endpoint needs it in `x-operator-key`. The
  default wiring reads `operator_password` from the secrets volume.
- Not built: **edit**. An edited call has a new hash, so it is a new call. It must go back through
  the gate, not ride on an existing approval. An operator who wants a different action takes over
  and tells the customer.

**Trace link:** `web.trace_url` in `limits.yaml`, Grafana Explore on Tempo. It uses the packet's
`trace_id`, or the thread ID when there is none.

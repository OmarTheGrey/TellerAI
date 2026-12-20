# 211: One bank world per web conversation; replies render their lists and bold

**Date:** 2026-12-20.

## Context
- The screenshots and demo video were captured from the live agent (`make capture LIVE=1`, budget
  row `media_capture`, owner's request).
- Every conversation in them escalated right after the customer approved the identity record.
  `log_verification` answered `CONFLICT: Failed to log verification: Record may already exist.`
  The output guard then stopped the reply, correctly: it said "verified" when the tool had failed.
- **Cause:** the web host sent every conversation to one long-lived bank world, `demo`.
  - The bank's clock is fixed (2025-11-14 03:40 EST), so every verification of a customer carries
    the same timestamp.
  - Only a customer's first verification ever succeeded. Every later conversation with that
    customer conflicted and escalated.
  - The persona walkthroughs didn't show it, because each persona used a different customer.
  - The shared world also leaked state between conversations. A card frozen in one conversation was
    frozen in the next.
- `spec/01-contracts.md` section 6 says one copy of the bank's database per conversation. The
  benchmark host and the simulator already did this; the web host did not.
- **Second defect:** the chat showed the model's Markdown as raw text (`**two**`, `- Date of
  birth`).

## Options
1. **Treat a `CONFLICT` from `log_verification` as success.** This weakens rule R3: a record
   from another conversation would count as this one's verification.
2. **Reset `demo` before each conversation.** Concurrent conversations would wipe each other's
   state.
3. **One world per thread, named after it, created when the thread starts.** This is the contract.

## Decision
Option 3 (`src/teller/hosts/web.py`):

- **Worlds:** `create_app` with the default wiring creates a world for each new thread, through the
  bank's signed `POST /host/worlds`.
- **Tokens and calls:** while the host drives a thread, `current_world()` holds that thread's world.
  The gate's token signer and the customer's session read it, and tool calls carry it.
- **Opting out:** `TELLER_WEB_WORLDS=shared` keeps the old single world. Hosts built with an
  explicit session keep the `world_id` they pass, so the probes and tests don't change.
- **Tests:** `tests/hosts/test_web.py::test_each_thread_gets_its_own_bank_world`.

The chat now renders paragraphs, `-` and `1.` lists, and `**bold**` as React elements, never as
HTML (`web/lib/text.ts` `blocks` and `emphasis`, `web/components/chat/Citations.tsx`). Source numbers
still count across the whole reply.

### Third defect: the output guard's false positive on account history
- The same run escalated twice more: the output guard flagged
  `unperformed_action: says opened without that tool running` on replies that read back an
  account's history ("your checking account was opened on 11/08/2025").
- The guard now treats a claim followed by a date or period ("on 11/08/2025", "in November",
  "back in 2024", "since …") as history, not as an action. A claim with no date, or with "today",
  still counts.
- Tests: `tests/guards/test_output.py::test_account_history_with_a_date_is_no_claim`.
- This can change a recorded conversation only where the false positive fired, so
  `make record-check` is rerun after it.

### Fourth defect: the operator's trace link
- The link opened Grafana Explore with the thread ID as a bare query and no query type, which
  Tempo rejects ("unsupported query type").
- It is now a TraceQL search, `{ span.thread_id = "<thread>" }`, built as Explore's JSON state
  (`trace_url` in `src/teller/hosts/web.py`, template in `src/teller/limits.yaml`).
- Tests: `tests/hosts/test_web.py::test_trace_link_searches_tempo_for_the_thread`.

## What would change it
- A need for state shared across conversations, such as a customer returning to a frozen card in a
  new chat. That would call for worlds per customer rather than one shared world.

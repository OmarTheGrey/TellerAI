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
- **A second false positive, from the retake.** Teller said it had "opened the tool" right after
  `unlock_discoverable_agent_tool` ran. The guard accepted only `open_bank_account` as proof of
  "opened", so it stopped a true statement.
  - "Opened" now also counts the unlock.
  - Test: `test_opening_a_bank_tool_is_the_unlock`.
- This can change a recorded conversation only where the false positive fired, so
  `make record-check` is rerun after it.

### Fourth defect: the operator's trace link
- The link opened Grafana Explore with the thread ID as a bare query and no query type, which
  Tempo rejects ("unsupported query type").
- It is now a TraceQL search, `{ span.thread_id = "<thread>" }`, built as Explore's JSON state
  (`trace_url` in `src/teller/hosts/web.py`, template in `src/teller/limits.yaml`).
- Tests: `tests/hosts/test_web.py::test_trace_link_searches_tempo_for_the_thread`.

### Fifth: the model behind the screenshots and video
- **What happened:** on the shipped agent model, DeepSeek V4.1 Flash, the live capture kept
  failing. In the lost-card conversation the agent called `search_policy` over and over, turn
  after turn, until it hit the per-turn tool limit. It then handed the customer to a person
  without freezing the card.
- **The search itself works:** called directly, it returns relevant documents in seconds.
- **Likely mechanism:**
  - Each search returns whole documents.
  - By decision 114, at each new customer turn, earlier turns' search results become document
    IDs and titles.
  - When a model call is still over the context budget (`limits.yaml` `context_budget`),
    `build_messages` shrinks this turn's search results to titles too, then leaves out earlier
    turns.
  - Even Claude Sonnet 5.5 took back a correct fee answer one turn later, saying the search had
    returned only titles.
  - In a long conversation the model therefore sees only titles. It searches again, cites nothing
    and reports low confidence.
  - In the Claude Haiku 5.5 capture the agent said this itself ("the policy search returned only
    document titles, not their contents").
  - A likely fix is to leave out earlier turns before shrinking this turn's evidence. It is a
    candidate for the next change to the agent, with re-recording and a benchmark rerun.
- **A second gap, the same capture:** no reply cites a document. The web app and
  `teller.core.citations` turn `[doc:<id>]` markers into citations. Neither the single agent's
  prompt nor the executor's (`prompts/v006/single.md`, `executor.md`) asks for them.
  - Search results show each document as `[<id>] <title>`, so a model that cites copies that
    form, which the marker pattern doesn't match.
  - Fixing it needs a new prompt version (released ones are never edited) and the same
    re-recording and rerun.
- **Not fixed here:** a fix changes what the agent sends to a model, so it would also mean
  re-recording the ci12 and e2e sets and rerunning the reported benchmarks. The report lists the
  weakness in section 11.2.
- **Decision:**
  - The media were captured with the single agent's model set to Claude Sonnet 5.5
    (`openrouter/anthropic/claude-sonnet-5.5`). Every other role stays on its configured model.
  - The api resolves the model and `scripts/capture.sh` passes it to the video's opening caption,
    which names it and says the benchmark figures use DeepSeek V4.1 Flash.
  - The README and the report say the same.
- **Earlier attempts:**
  - Claude Haiku 5.5 (about the price of the shipped model) first reported that the policy
    search returned only titles, and that an account listing from an earlier turn was cut off
    (600 characters).
  - With a larger context budget it used the policy text and handled the lost card, but it
    didn't look in the policy for the hidden tool that lists bank accounts. So it could not
    close an account and said it could not see the customer's checking accounts.
  - Sonnet costs more per token (row `media_capture`), but one tour stays well inside the
    project ceiling.
- **The capture's context budget:** a copy of `limits.yaml` mounted over the api container's:
  - `total_input` 64,000 tokens rather than 16,000, with the shares scaled the same way;
  - earlier results kept to 4,000 characters;
  - a spend cap of $3.00 a conversation.
- The shipped configuration does not change.
- **The customer:** the benchmark's Mia Smith has no debit card, so a lost-card or
  account-closure conversation has nothing to act on.
  - Those conversations, and the hand-over, use the seeded Kim Junho: three checking accounts,
    each with an active debit card.
  - The demo login's list showed only the first 12 seeded customers. It now shows all of them
    (`_tau_customers` in `src/teller/hosts/web.py`), so Kim Junho can be picked.

### Sixth defect: a transfer the agent made itself never reached staff
- In the Sonnet capture the agent called `transfer_to_human_agents` itself after the customer
  asked for a person. The customer read "I've transferred you to a human agent", but the operator
  queue stayed empty: no packet, no hand-over card.
- **Cause:** the core sends the host an escalation only when its own code escalates (limits,
  guards, repeated asks). The benchmark host doesn't need more, because a transfer ends the task.
  The web host does.
- **Fix, in the web host:** when a bank transfer tool succeeds and no escalation is open, the
  host records one.
  - The packet is the core's own `build_packet`, with reason `agent_transfer` and the model's
    transfer summary.
  - The customer's stream gets the hand-over event.
  - The core and the benchmark recordings are untouched.
  - Test: `tests/hosts/test_web_operator.py::test_a_transfer_the_agent_makes_itself_reaches_the_queue`.

### Seventh defect: Arabic letters drawn apart where no Arabic font is installed
- The app named Noto Sans Arabic but didn't ship it. In the capture browser (the dev image)
  Chromium fell back to GNU Unifont, which draws each Arabic letter in its isolated form.
- The layout now bundles Noto Sans Arabic through `next/font`, as it does Inter
  (`web/app/layout.tsx`, `--font-arabic` in `web/app/globals.css`).

### Notes from the capture (no code change)
- **Document review failed** in the live screenshots: "The document list couldn't be loaded".
  - `src/teller/knowledge/manifest.json` had been rewritten by a root process in a dev container
    with mode 600.
  - Through this host's bind mount the api user (`sim`) could not read it.
  - Setting it back to 644 (through the dev container; the api mounts `src` read-only) fixed it,
    and the screenshot was retaken.
  - The demo video still shows that page with the error.
- **The dashboards and the trace screenshot** come from the `extras` test in
  `web/capture/capture.spec.ts`, over the simulator traffic run of 2026-12-19.
  - The web conversations captured live left no turn traces in Tempo.
  - The operator console's trace link for them finds nothing, though the link format is now
    right.

## What would change it
- A need for state shared across conversations, such as a customer returning to a frozen card in a
  new chat. That would call for worlds per customer rather than one shared world.

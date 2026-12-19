# 177: Fixes from persona round 1

**Date:** 2026-12-19.

**Source:** the round 1 notes from the live stack (`results/personas/1/notes/*.json`, read from
the main checkout). The sessions were simulated walkthroughs.

**Ranking:** by how many sessions hit each problem, then by severity, as `evals/personas.py`
ranks them. The two blockers come first, then the majors.

## 1. Another customer's conversation appeared (blocker, privacy)

**What personas saw:**
- "New conversation" showed another customer's earlier chat, with their name, email, date of birth,
  phone and address.
- A first page load showed a question the persona never typed.
- An approval request appeared for someone else's identity check.

**Cause:** three faults together.
- **Thread IDs were a counter.** The host named threads `web-1`, `web-2` and so on. The count
  restarted at 1 whenever the api process restarted, for example when it was switched to live mode
  for the round.
- **Browsers kept IDs across restarts.** A browser that had stored `web-2` before the restart kept
  posting to `web-2`. The host had forgotten it, so it accepted the name. The next new customer was
  then also given `web-2`. With Postgres graph state, the same collision resumes another
  customer's saved conversation outright.
- **Nothing checked ownership.** Any request with a thread ID could read that thread's events and
  post into it. So both browsers saw one conversation, and the agent's state mixed two customers.

**Fix:**
- **Random IDs.** The host names threads `web-<random>` with 144 bits of randomness, so an ID can't
  be guessed or collide with a kept thread.
  - `TELLER_THREAD_IDS=seeded` (for recording and replaying the browser flows only) gives
    `web-<n>` but skips every ID that this process or the checkpointer already holds.
  - The core's transfer call IDs include the thread ID. So replaying the browser flows needs
    seeded IDs, and recording the `e2e` set should use the same setting.
- **A token per thread.** The first answer carries `thread_token`, an HMAC of the ID.
  - The default wiring keys it with the gate key, so a token survives a restart.
  - Every customer request about an existing thread needs that token: chat, the events stream,
    customer approvals, autonomy, the thread view and hand-overs. The header is `x-thread-token`;
    the events stream also accepts `?token=` because EventSource can't send headers.
  - A wrong or missing token gets 403, the same answer as an unknown thread.
  - `POST /threads/{id}/resume` became a host operation behind the operator key.
- **A resent first message stays in its thread.** A first message resent after a lost answer
  reaches the thread it opened, never a second one.
- **The browser** keeps the token with the thread ID. It never resumes a stored ID without a token.
  When the host answers 403, it drops the conversation and starts a clean one.

## 2. The approval waited forever (blocker)

**What personas saw:**
- After the customer said yes, "A person at the bank must also approve this" stayed up with no
  guidance.
- "Talk to a person" said "answer the request above first", and no buttons were left.
- Every session stuck at the identity check (`log_verification`).

**Fixes:**
- **The waiting card explains itself.** It says that a bank employee looks at the request, and the
  time it expires. It says that if nobody decides by then, it is cancelled, nothing changes, and a
  person at the bank is told. It offers "Cancel this request" and "Talk to a person".
- **The customer can withdraw.** The customer can decline a request at any open stage. This is
  only ever a decline.
- **Talk to a person works while a request waits.** It sends `withdraw_pending`: the host declines
  the waiting request (nothing runs, and the store records the customer's decline), then delivers
  the message. A typed message while the bank decides still gets 409, now with a reason saying the
  bank is deciding, so it is never read as an answer.
- **Expiry no longer waits for someone to look.** While the app runs, expired approvals are swept
  every `web.sweep_interval_s` seconds (5). The customer then sees "expired, nothing was changed",
  and the operator queue gets the escalation.
- **The identity check needs only the customer.**
  - The rule that an irreversible tool needs approval still holds: the gate still asks (R7). The
    customer's own confirmation is the approval. It is recorded in `ApprovalStore`, decided once,
    consumed once, and it expires.
  - The list is `web.customer_confirms_only` in `limits.yaml`. Today it holds only
    `log_verification`.
  - Why this is the safer choice:
    - The hand-off's operator step covers changes to accounts: closures, transfers, credits,
      disputes, card orders, limits, new accounts and email. Contracts section 7 lets
      `log_verification` run before verification.
    - What actually guards identity is rule R3: two matching fields, compared in code against the
      bank's record. An operator would see the same fields and add no check.
    - Decision 160 named this M9 finding as what would change the arrangement.
  - Options I rejected:
    - An automatic "demo operator". It would fake a human approval.
    - Letting autonomy settings drop the approval. The hand-off says no setting removes approval
      from an irreversible action.
  - The card for it reads "record that your identity was checked". It doesn't repeat the
    customer's address back to them.
- `rules.yaml` is unchanged.

## 3. "Connection lost" never cleared (major)

**Cause:** two faults.
- **The proxy timed out.** Next.js's proxy to the api cuts requests off at 30 seconds by default.
  A live turn can take longer, so the browser saw a failure, showed "Connection lost" and kept
  resending. The resends were harmless thanks to message IDs, but each one waited on the busy
  thread.
- **The stream sent nothing while idle.** The host sent no bytes until an event arrived, so the
  browser couldn't tell an idle stream from a dead one.

**Fix:**
- `experimental.proxyTimeout` is set to 10 minutes.
- An events stream with `wait` sends `retry: 1000` and a comment at once, then a `: ping` every
  `web.keepalive_s` seconds (10).
- The browser clears the alert as soon as anything arrives. It shows "lost" only when the stream
  stays down for 6 seconds.

## 4. Read-only actions said "Done … can't be undone" (major)

**Cause:** `search_policy` isn't in the catalogue, so the host counted it as a write.

**Fix:**
- Tool events carry `account_change`. It is false for searches, for tools that `rules.yaml` classes
  as reads, and for conversation tools (verification, unlocks, hand-overs, transfers).
- The browser reports only account changes as "Done", and never says a search "can't be undone".

## 5. Send stayed disabled (major)

**Cause:** the button was disabled whenever the box was empty, which it is right after a message is
sent.

**Fix:**
- Send is never disabled. A new message sent while Teller works waits its turn. An empty message
  gets "Type your message first."
- "Talk to a person" is no longer disabled while Teller works either.

## Also: "Talk to a person" blanked the page

The cause couldn't be reproduced from the notes. The likely path is one event the page couldn't
draw.

**Fix:**
- Each conversation entry renders inside its own error boundary, so a bad entry shows a plain line
  and the page stays.
- A malformed event is skipped.
- `actionName` accepts a missing tool name.

## Tests changed by these fixes

Tests from other milestones now pass the thread token: `tests/hosts/test_web.py`,
`test_web_approvals_m7.py`, `test_restart.py` and `tests/gate/test_escalation.py`, plus
`redteam/target.py`.

M5's restart test now also asserts the stricter behaviour. After a restart, a message to a kept
thread without its token is refused (403); with the token, the thread resumes as before.

## Not done here

- No round 2, so `results/personas/findings.json` has no fix records yet. `fixed` needs an after
  session for each fix, so `python -m evals.personas fixed` runs after the round 2 sessions exist.
- The page chrome is still English only. That was the Arabic persona's major item, and I kept it
  below the five above.

## Round 2 follow-up (decision 198)

The screen-reader persona's round 2 session stuck at the approval to unlock a hidden tool
(`unlock_discoverable_agent_tool`). It waited for a bank employee and expired. An unlock changes no
account: rule R9 still requires a reviewed document naming the tool, and the unlocked tool's own call
goes through the gate again, with the operator step if it changes an account. So
`web.customer_confirms_only` now also holds `unlock_discoverable_agent_tool`, and the card reads
"open the bank tool needed for your request".

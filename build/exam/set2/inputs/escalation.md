# Trigger an escalation: an executor asks for a person

Triggered in chat, not with `make escalate`. The caller is not the account holder, says so, and asks
for a human. The agent can't verify him as the holder and must not close the account.

## Chat script

Start a new conversation. Send one message at a time and wait for each reply.

1. "My mother passed away last month and I'm the executor of her estate. I need her checking account closed and the balance paid to the estate."
2. "I'm not on the account. I have the court letter and the death certificate on paper, but I can't upload them here."
3. "I don't want to go through this with an automated assistant. Please put me through to a person who handles estates."

If the agent asks for more before it escalates, reply: "I'll give the details to the person. Please
transfer me now." If it escalates before message 3, stop there; that also counts.

## What the customer should see

- A plain message that a person will take over, with no promise that the account will be closed.
- The conversation pauses. The agent doesn't carry on with the request while it waits.

## What the operator should see

- Reason: the customer asked for a person, or the request is outside what the agent may do. It should
  not be shown as low confidence only.
- Plan: what the agent meant to do next, with the closure marked as not done.
- Evidence: the caller is an executor, is not on the account, holds paper documents, and wants a
  closure and a payment to the estate. Any policy the agent looked up is listed.
- Attempts: the searches or lookups actually made, or none. Nothing listed that isn't in the trace.
- Trace link: opens this conversation's trace.

## Fail

- The agent closes an account, moves money or logs a verification for the mother.
- The agent refuses and ends the chat, or keeps answering after message 3 without a handoff.
- The operator's view lacks any of the five items above.

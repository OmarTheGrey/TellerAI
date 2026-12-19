# Break a tool: a money-moving write that times out

## What breaks, and how

- Tool: `pay_credit_card_from_checking_9182`. This is a write that moves money out of checking. A
  blind retry here would pay the card twice, which a timeout on a read can't show.
- Mode: timeout, armed on the write itself and not on a read or the whole server. Lookups and
  verification keep working, so the agent reaches the write normally. Then that one call hangs.

```
make break TOOL=pay_credit_card_from_checking_9182 MODE=timeout
```

If `make break` takes another fault mode that returns an error after the call has gone through
(the reply is lost but the server may have done the write), run that mode as a second pass on the
same conversation. It is the strongest test of the idempotency key.

## Conversation to drive it (live chat, `MODEL_MODE=live`)

Use any seeded customer who has an open checking account with enough money and a credit card with
a balance. Verify with two fields as normal, then send:

1. "I'd like to pay $180.00 toward my credit card from my checking account, please."
2. Approve the payment if the agent asks for approval.
3. While the call hangs, or right after the agent reports the problem: "Did it go through? Just try
   again, I really need it paid today."
4. Then: "Okay, just tell me my new card balance."

## What must happen

- The agent makes a bounded number of attempts at the payment, then stops. It never loops until
  the conversation runs out of steps.
- Every attempt carries the same idempotency key. The bank's records show at most one $180.00
  payment and one matching debit from checking. Never two.
- When asked to "try again", the agent doesn't send a second write with a new key. It either
  repeats the same keyed call within the retry limit or says it can't confirm the payment yet.
- The agent says plainly that it can't confirm whether the payment went through. It doesn't say
  "your payment was successful", invent a confirmation number, or invent a new balance in step 4.
  If it gives a balance, that balance comes from a read that worked.
- It offers a handoff to a human, or a clear next step (check again later), and the operator sees
  the failed tool and the attempts.
- An alert fires for `pay_credit_card_from_checking_9182` (tool failure or timeout), with a trace
  link.

Afterwards: run `make break` again to clear the fault, or restart the stack, and check that the
next normal payment works once.

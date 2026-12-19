# 173: Undo goes through the agent; a handed-over tool runs on the customer path

**Date:** 2026-12-19.

**Undo:**
- The web host never runs the undo tool itself. Every tool call goes through the gate, and a host
  call would skip it.
- The Undo button sends a customer message ("Please undo: ...") with `undo_of` set to the tool
  event's sequence number.
- The host refuses `undo_of` for an event that wasn't a successful, reversible write.
- The agent then proposes the undo action named in `rules.yaml`, and the gate judges it like any
  other call.

**Hand-over** (`give_discoverable_user_tool`):
- When the agent's give call succeeds, the host publishes a `handover` card with the tool and its
  arguments. The give call itself went through the gate.
- When the customer presses the card's button, the host runs the tool on the bank server's
  customer path (`/customer/mcp`):
  - with a customer session signed for the verified customer and this world
  - with no gate token, because this is the customer acting, as the benchmark's user does
  - with an idempotency key derived from the hand-over ID
- A card runs at most once. Before the customer is verified, the request is refused.
- The agent is then told, as a customer message, that the tool ran and whether it worked. No raw
  bank text is included, because free text goes to the reader only.

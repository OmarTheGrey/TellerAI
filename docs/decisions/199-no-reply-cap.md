# 199: No fixed reply cap for Teller's own model calls

**Date:** 2026-12-19. **Asked by:** the owner ("remove the reply token limit").

## What changed
- `src/teller/limits.yaml` `model_output`: Teller's own roles have no `max_tokens` any more. That
  covers `default`, `single`, `planner`, `executor`, `reader` and `verifier`.
  - Their reasoning limits stay.
  - The roles that aren't Teller's replies keep their caps: the reranker (`cheap`), the user
    simulator, the labeler and the judge.
- `src/teller/llm.py`: a role with no cap gets `max_tokens` only from the spend clamp, which is what
  is left of the conversation's spend cap at the output price times the margin.
  - With no spend cap, the request carries no `max_tokens`.
  - A reply still cut off (`finish_reason: length`) is still a failed call.
- `src/teller/recorded/keys.py`: `max_tokens` is no longer a replay-key field. It now holds only the
  spend clamp's room, so it shouldn't pick a recorded reply.
- `src/teller/recorded/store.py`: entries are re-keyed from their stored request on load. Every
  recording made under the old key still replays: `make check`'s recorded evals and
  `make record-check` pass with no misses, and nothing was re-recorded.

## Why
Analysis 01 (`docs/rca/01-provider-404-escalations.md`) found that after the 404 fix, the remaining
escalations were replies cut off at the reader's and verifier's 1024-token cap. A fixed cap duplicates
what the spend cap already guarantees. The spend cap bounds each conversation's cost on its own.

## Cost if wrong
A long reply can use more of a conversation's spend cap. The cap and the clamp still hold, so cost
per conversation can't exceed `spend_per_conversation_usd`.

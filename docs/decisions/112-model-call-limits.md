# 112: Limits on every model call: deadline, output, spend, cut-off replies, prices and routing

**Context.** The M1 review (I1, I2, M3, M13, cost levers 1, 2 and 4) found that the 45-second limit
was only an HTTP argument (one pilot reply took over 75 s and produced 131,072 output tokens), that
output was unlimited so the spend cap could be passed by a whole reply, that a reply cut off at the
output limit was replaced by an empty-reply notice, and that `pricing.yaml` was below what OpenRouter
billed.

**Options.** For the deadline: stream and check a clock, or run the call in a worker and stop
waiting. For spend: check only before a call (as before), or bound each call by what is left.

**Evidence.** `tests/test_llm_limits.py`: a provider that blocks is abandoned at the deadline (two
0.2 s attempts return in well under 1.5 s, then the fallback answers); `max_tokens` and the reasoning
limit come from `limits.yaml`; `max_tokens` is clamped by the remaining cap and the call is refused
when not even `min_output_tokens` fit; a `length` finish goes to the fallback. `tests/core/
test_limits.py::test_spend_cap_escalates` and `tests/core/test_review_fixes.py::
test_spend_cap_is_a_real_upper_bound` now assert spend never passes the cap. OpenRouter's public
endpoint listing (2026-12-19) shows each model served by many providers at very different prices;
the pilot's raw responses carry the billed `usage.cost`.

**Decision.**

- `LiteLLMClient` runs each call in a daemon thread and stops waiting at `model_call_s`; the call is
  retried once, then sent to the fallback. An abandoned call may still finish (and be billed) in its
  thread; nothing waits for it.
- `limits.yaml` `model_output` sets `max_tokens` and OpenRouter's `reasoning` limit per role
  (agent roles 4,096 tokens with 1,024 for reasoning; reader, verifier and the simulated customer
  1,024 to 2,048 with low reasoning effort, the workflow's lever 4).
- Each call's `max_tokens` is lowered to (what is left of the conversation's cap − estimated input
  cost) ÷ output price, both priced at `spend_clamp_margin` × `pricing.yaml`. When that leaves fewer
  than `min_output_tokens`, the client raises `LimitReached("spend_per_conversation_usd")` and the
  core (and the workflow) escalate. A failed call's billed cost travels on `ModelFailure.cost_usd`.
- `finish_reason == "length"` is a failed call; the same model isn't retried with the same limit.
- Live calls ask OpenRouter for its billed cost (`usage.include`) and to try the cheapest provider
  first (`openrouter.provider: {sort: price}`); cost records use the billed figure. `pricing.yaml`
  holds conservative figures (DeepSeek V4.1 Flash $0.15/$0.60 per million, GLM 5.3 Flash
  $0.1875/$0.625, Nemotron $0.30/$0.90), used only when a reply carries no cost and for the clamp.
- `reasoning` joins the replay key (`src/teller/recorded/keys.py`).

**What would change it.** Provider routing that hurts quality (M5's model comparison would show it);
a provider whose billed price passes `spend_clamp_margin` × `pricing.yaml`, which would let a call
overshoot the cap by that difference.

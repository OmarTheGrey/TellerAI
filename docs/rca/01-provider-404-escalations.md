# 01: Multi-agent conversations escalated on provider 404s

**Part:** escalation

## Symptom
- In M8's learning experiment, 17 of 24 multi-agent conversations in the off arm ended in a
  `model_unavailable` escalation, and 14 of 24 in the on arm (`results/learning/off/runs.jsonl`,
  `results/learning/on/runs.jsonl`).
  - Example: `dev_close_lost_card`, trace `a0362b3f-01fa-4ace-850e-1bfc81a630de`. The customer was
    told Teller couldn't finish and was offered a transfer, right after a policy search returned.
- The same failure hit the M5 ablation: 28 of 48 multi-agent runs, and none of 48 single-agent runs
  (`results/ablation/multi/runs.jsonl`, `results/ablation/single/runs.jsonl`).
- On the 10 dev cases sampled for this analysis, the off arm passed 0.2
  (`results/rca/1/before/`).

## Cause
1. Tempo's LLM spans from the day's live runs (`llm.error`) show 51 failed attempts, all `NotFoundError`.
   That is OpenRouter answering 404, on the primary model (DeepSeek V4.1 Flash) and on the fallback
   (GLM 5.3 Flash).
2. The model client retried with the same request each time, including our provider preference,
   `provider: {sort: price}` (`src/teller/limits.yaml`). So the primary's retries and the fallback
   failed the same way, and the core escalated (`src/teller/core/multi.py`, `escalation()`).
3. The client kept only the exception's type name. The provider's message was lost, which is why
   the failure couldn't be told apart from others in the transcripts.

The 404s come and go. A probe rerun of `dev_close_lost_card` passed with no 404
(`results/rca_probe/multi2/`).

## Ruled out
- **A recorded-mode miss** (the recorded endpoint also answers 404): the runs were live:
  their `model_mode` is `["live"]`.
- **A request combining tools and a JSON schema:** no agent sends both. The executor sends tools;
  the planner and the verifier send a schema (`src/teller/core/agents/*.py`).
- **A missing model:** the same models answer most calls in the same conversations.

## Fix
- Commit 9543283: after a 404, the client's next attempts drop the provider preference, so
  OpenRouter routes the request itself (`src/teller/llm.py`, `plain_routing`).
- Commit 5b62b10: a failure keeps a one-line excerpt of the provider's message. It goes on the LLM
  span (`llm.error_detail`) and into the transcript's escalation detail.
- Prompts unchanged: the after-run uses v004, the learning experiment's version.

## Result
`results/rca/1/`, 10 dev cases, 1 live run each (`evals/sizing.yaml`, decision 196):
- Before (v004, learning off arm, same cases): pass rate 0.2 [0.0, 0.5].
- After (v004 with the fix): 0.6 [0.3, 0.9].
- Paired difference: +0.4 [0.1, 0.7].

With 1 run per case the intervals are wide.

No 404 escalation remained in the after-run. Because the 404s come and go, ten clean conversations
are consistent with the fix but don't prove it. The 6 `model_unavailable` escalations left all have a
different cause, which their kept detail shows: "stopped at max_tokens (1024)" on both models. The
reader and the verifier are capped at 1024 output tokens. Both are raised to 2048 in
`src/teller/limits.yaml` for the runs after this analysis.

## Prevention
- `tests/core/test_limits.py::test_not_found_retries_without_provider_preference` and
  `test_provider_error_text_kept_in_failure`.
- The Escalation spike alert (`docs/alerts.md`) fires when escalations rise, and the escalation
  detail now names the provider's reason.

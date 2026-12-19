# 170: Confidence from three signals, calibrated by logistic regression

**Date:** 2026-12-19.

**What:** `src/teller/confidence.py` (plan 10, Task 3; HANDOFF "Confidence").

**Signals**, each in [0, 1] or unknown:
- `verifier_score`: the verifier's `Verdict.score`. Only the multi-agent pattern has one.
- `retrieval_strength`: the latest policy search's top score through `top / (top + half)`.
  `retrieval_half_score` in `limits.yaml` is the score that reads 0.5. Hits come from the bank
  server's JSON list or the benchmark's `KB_search` text.
- `citation_coverage`: the share of `[doc:<id>]` citations whose document was retrieved in the
  conversation. Zero when documents were retrieved and none was cited. Unknown when no search ran.

**Calibration:**
- A logistic regression with an L2 penalty (`ridge`) fits signals to the run's `pass`.
- A signal missing or constant in the training records is dropped. A signal missing at prediction
  time takes its training mean.
- Out-of-fold predictions, with folds grouped by case, give the calibration error (equal-width
  bins) and each level's accuracy.
- Levels: High at or above `confidence.high` (0.75), Medium at or above `confidence.medium` (0.5,
  the hand-off's escalation threshold), else Low.

**Never the model's own percentage:**
- The signals take no text from the answering model. Only document IDs are read from its citations.
- The customer sees a level and a short plain reason, never a number.
- `test_never_uses_model_percentage` checks this.

**Where it runs:**
- The web host scores each reply from the thread's state (`score_state`) when the core's reply
  payload carries no level.
- The core's reply node is unchanged, so nothing sent to a model changed and no recording needs
  re-recording.

**Why logistic and not bins:** with 120 records and three signals, a fitted curve gives a
probability for every signal mix. A per-bin table would leave most bins empty.

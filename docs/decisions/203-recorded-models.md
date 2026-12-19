# 203: Recorded mode knows the models its recordings were made with

**Date:** 2026-12-19.

**Problem:** model names live in `.env` (`TELLER_MODEL_*`). A keyless checkout has no `.env`, so in
recorded mode a plain `Settings()` had no model for any role. The replay key includes the model name,
so the hybrid-rerank retriever failed with "no model configured for role 'cheap'" even though its
reply was recorded. M4's acceptance check found this.

**Decision:** `src/teller/limits.yaml` gains `recorded_models`, the models the committed recordings
were made with (DeepSeek V4.1 Flash for the strong and cheap roles; GLM 5.3 Flash for the user
simulator and the fallback). `Settings` uses it only in recorded mode, and only for a role `.env`
leaves empty. Live mode never reads it, so no live run can pick up a model nobody chose.

**Test:** `tests/test_config.py::test_recorded_mode_fills_missing_models_from_the_recordings`.

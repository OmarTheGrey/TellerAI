# 139: The turn clock stands still in recorded mode

**Date:** 2026-12-19.

**Problem:**
- The core escalates a customer turn that runs past `limits.yaml` `turn_s` (120 seconds), measured with `Deps.clock`.
- A replay serves recorded replies, so it must make the same decisions the live run made.
- On a slow machine, such as GitHub's 2-CPU runner with 12 replays at once, wall-clock time can trip a limit the live run never reached. One escalation changes every request after it, so the replay misses.
- The ci12 replay missed 34 requests on GitHub, though it passes locally.

**Decision:**
- In recorded mode, the single agent's `Deps.clock` returns a constant, so the turn-time limit never trips in a replay.
- Live mode, which includes a live recording through the recording proxy, keeps the real clock.
- No recorded turn came near the limit: the slowest, the slow-model fault's, took about 32 seconds. So no recording depends on the limit tripping.

**Diagnosis aid:** a miss whose last message matches its closest recorded request now reports where the whole requests first differ. Before, the diff was empty.

**Tests:** `tests/baselines/test_recorded_clock.py`.

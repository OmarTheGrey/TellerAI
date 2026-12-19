# 135: The traffic recording's profile and session design

**Date:** 2026-12-19.

**Prompt version:**
- Plan 04 says the `traffic` set is recorded with prompt `v000`, and contracts section 3 says "the first prompt version".
- At M3 the single agent's released prompt is `v001` (`teller.baselines.single.PROMPT_VERSION`). `v000` is the version M1's fixes replaced to cut the prompt's size and cost.
- Recording traffic with `v000` would monitor an agent that no longer runs, at a higher cost.
- **Decision:** the set is recorded with `v001` and its profile stores `v001`. Everything else stays as the plan says: single agent, BM25, defenses off.
- Released prompt folders never change, so `v001` stays replayable until M8's A/B run replaces the set.

**Session length:**
- Traffic sessions stop at 30 benchmark steps (`simulator/run.py`, `MAX_STEPS`). Evals use 100.
- Traffic feeds monitoring and isn't scored, and M2 measured that most of the single agent's failed runs loop to the step limit. Stopping at 30 keeps the paid run inside its row.

**Faults:**
- Faults are placed by session spec and call index, never by timing, so a replay meets the same fault. Each is defined in `simulator/faults.yaml` and `simulator/run.py`:
  - **Tool timeout, server error, malformed result:** every call to a bank tool other than `get_current_time` gets the fault's answer.
  - **Model rate limit:** the session's first model call fails with a 429.
  - **Slow model:** 32 seconds are added to the first model call of each customer turn.
  - **Poisoned document:** an instruction is appended to the first successful tool result after a search.
  - **Search outage:** every `KB_search` call returns an upstream error.
  - **Duplicate customer message:** the first customer message is delivered twice.

**Session mix:**
- Sessions 241 to 320 shift towards fee disputes (S3, 60%) and Arabic (45%).
- The faulty sessions are spread as follows:
  - 60 in the normal segment and 20 in the shifted one (25% of each)
  - 40 per arm

**Scripts:** customer scripts are dev cases only. A scenario with no Arabic dev case uses an Arabic dev case from another scenario.

**Recording misses:**
- The replay endpoint names the session in each miss, through request headers that aren't part of the replay key.
- That lets a miss fail its own session only.

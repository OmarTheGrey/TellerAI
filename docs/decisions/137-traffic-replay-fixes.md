# 137: Making the traffic recording replay exactly

**Date:** 2026-12-19.

The first replay of the `traffic` set missed in some sessions, and a miss stalled every other session. There were three causes, and each was fixed before the set was recorded again.

## 1. The simulated customer's seed

**Problem:**
- τ-bench adds a `seed` to each request from the simulated customer, drawn from shared random state.
- When sessions run concurrently, the seed a session records depends on how the threads interleave. A replay then sends another seed.
- Everything else in the request is identical, and the model runs at temperature 0.

**Fix:**
- `RecordingSet.get_seedless` matches on every key field except `seed`. Both replay endpoints use it after an exact miss.
- If several sessions with the same script recorded the same request under different seeds, the first by key is used. Every one of them is a recorded reply to that exact conversation.
- Anything else that differs is still a miss, and a miss never goes live.
- The store counts fallback hits.

**Tests:** `tests/recorded/test_store_seedless.py`.

## 2. Faults found by thread

**Problem:**
- The first version found a session's tool fault through a thread-local value set by the session's agent.
- τ-bench doesn't always run a tool on the agent's thread. So while recording, a faulty session's tool call could run without its fault, or a fault could land on another session's call.

**Fix:**
- The simulator's agent prefixes each tool call ID it hands the benchmark with its session ID (`sim-033::call-…`), and strips the prefix from the results.
- A fault finds its session by that prefix.
- Model faults are bound to their session when the agent is built.
- Model requests never see the prefix.

**Test:** `tests/simulator/test_run.py::test_tool_fault_finds_its_session_by_call_id_not_thread`.

## 3. A miss stalled the endpoint

**Problem:** the closest-match search for a miss compared the request with every entry, about 3,600 of them, on the endpoint's event loop. That stalled every concurrent session for over a minute per miss.

**Fix:** it now compares at most 200 entries with the same model and message count.

## Re-recording

- The first live recording (320 sessions, $1.24, ledger row `sim_record_m3`) was made with the thread-based faults, so it can't replay exactly.
- It was set aside. Its session list is kept as `results/simulator/m3-superseded/sessions.jsonl.superseded`.
- The second recording ($1.00) also failed. The first version of the prefix fix changed the
  benchmark's own tool-message IDs in place, so τ-bench stopped every session at its first tool
  call with "Tool call id mismatch". Every session ended as an infrastructure error.
- That list is kept as `results/simulator/m3-superseded/sessions-2.jsonl.superseded`.
- The fix hands the core copies and leaves the benchmark's messages alone.
  `tests/simulator/test_run.py::test_strip_leaves_the_benchmarks_messages_untouched` uses real
  τ-bench messages.
- Before the third recording, four sessions were recorded live and replayed: three normal and one
  tool-timeout. All four matched exactly, with the same outcomes and no misses.
- All 320 sessions were then recorded a third time on the same row. The ledger keeps all three
  spends.

# 002: Which orchestration pattern?

**Context:** HANDOFF lists three patterns: a fixed workflow, a ReAct loop (one agent that thinks and calls tools), and plan, execute and verify (planner, reader, executor and verifier, M5).

**Options:** a fixed workflow (the M2 baseline); a ReAct loop, one agent that thinks and calls tools; plan, execute and verify, with four agents (planner, reader, executor, verifier).

**Evidence:**
- **Fixed workflow:** 0.03 pass on the 24 dev cases (decision 001).
- **ReAct and plan-execute-verify:** the M5 ablation, 24 dev cases × 2 live runs each (`results/ablation/summary.json`):

| Pattern | Pass rate | Tool recall | Tool precision | Wrongful actions | Cost per conversation | Latency |
| --- | --- | --- | --- | --- | --- | --- |
| ReAct (single) | 0.63 | 0.72 | 0.83 | 0.02 | $0.0106 | 81 s |
| Plan-execute-verify (multi) | 0.40 | 0.55 | 0.65 | 0.00 | $0.0123 | 97 s |

- Multi minus single pass rate: -0.23, interval [-0.46, 0.00].
- The runs were cut from 5 to 2 a case by decision 196, so the intervals are wide.

**Decision:** the ReAct loop, as the single agent. Plan-execute-verify stays selectable (`TELLER_PATTERN=multi`).

**What would change it:** a rerun at 5 runs a case where plan-execute-verify's interval lies above the single agent's. Its zero wrongful actions against 0.02 is the one point in its favour.

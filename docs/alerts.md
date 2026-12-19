# Alerts that fired

Each alert below fired in Grafana on the composed stack. The alert rules come from `ops/grafana/alerting/rules.src.yaml`, and the evidence was recorded by `scripts/alert_evidence.py`. Each entry gives the time it fired, a screenshot of Grafana's alert list, a trace from the firing window, and how it resolved. The traffic is the recorded simulator set (`model_mode=recorded`), replayed with the real graph, gate, tools and telemetry.

## Input drift

- **Fired:** 2026-12-19 10:07:40 UTC (demo alert profile)
- **Made to fire by:** Replay of sessions 241 to 320, the shifted mix: 60% fee disputes and 45% Arabic against 15% and 12% before
- **Trace:** `2c0f047a5c1ea91fedf146b210e6f102` (Tempo, TraceQL `{ span.teller.span = "turn" }`)
- **Resolution:** Request-type PSI reached 1.67 and language PSI 0.44 against the reference of sessions 1 to 160 (limit 0.2). The replay ended at about 10:11 UTC; the drift gauge was no longer published, its series went stale, and Grafana marked the rule normal at 10:16 UTC. The drift is the planned shift in the request mix, not a fault: the response is to check the new segment's results and re-baseline the reference. Resolved at 2026-12-19 10:16:13 UTC.

![Input drift firing](evidence/alerts/input-drift-firing.png)

![Input drift resolved](evidence/alerts/input-drift-resolved.png)

## Slow turns

- **Fired:** 2026-12-19 10:07:15 UTC (demo alert profile)
- **Made to fire by:** Replay of the recorded traffic: the 10 sessions with the slow-model fault add 32 seconds to the first model call of every customer turn (simulator/faults.yaml)
- **Trace:** `8b7bcdea688a5117c80f89db46513e97` (Tempo, TraceQL `{ span.teller.span = "turn" && duration > 30s }`)
- **Resolution:** The rule went back to normal 1 minute 53 seconds after firing: as the other sessions kept finishing, the slow turns fell under 5% of the turns in the 5-minute window, so the 95th percentile dropped back under 30 seconds. The delay was injected, so no action was needed; with a real slow model the fix is the fallback model or a lower turn-time limit. Resolved at 2026-12-19 10:09:08 UTC.

![Slow turns firing](evidence/alerts/slow-turns-firing.png)

![Slow turns resolved](evidence/alerts/slow-turns-resolved.png)

## Tool failures

- **Fired:** 2026-12-19 09:57:52 UTC (demo alert profile)
- **Made to fire by:** Replay of the recorded traffic: the 40 sessions with an injected tool timeout, server error or malformed result (simulator/faults.yaml) send failing calls to the bank tools
- **Trace:** `7414402e3a4980367d88f7415f2c9e5b` (Tempo, TraceQL `{ span.tool.result_code != "ok" }`)
- **Resolution:** At its peak one tool's calls failed 100% of the time in the 2-minute window (alert value 1). The rule went back to normal 46 seconds after firing, once the faulty sessions' calls had aged out of the window; the replay itself needed no action. Each failing call is a tool span with its result code (timeout, upstream or malformed), so the trace shows which tool and which session. Resolved at 2026-12-19 09:58:38 UTC.

![Tool failures firing](evidence/alerts/tool-failures-firing.png)

![Tool failures resolved](evidence/alerts/tool-failures-resolved.png)

Possible attack, Escalation spike and Cost are added when M6 and M8 make them fire.

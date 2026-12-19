# M3 Monitoring and Traffic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every node, tool call, gate decision and model call traced with personal data removed; five dashboards and six alerts provisioned from files; a 320-session simulator feeding them; a drift test.

**Architecture:** OpenLLMetry exports to the Grafana stack already in compose. One redaction function sits in front of every span, log line and result file. The simulator builds session specs from fixed seeds, runs them once live to make a recording, and replays that recording in the no-key stack.

**Tech Stack:** traceloop-sdk 0.64.1, OpenTelemetry, `grafana/otel-lgtm`, presidio-analyzer 2.2.366, scipy 1.18.1, Playwright (screenshots).

**Spec:** `spec/02-milestones.md` (M3), `spec/01-contracts.md` sections 3, 13, 14, 17, 19, `HANDOFF.md` "Monitoring".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

Carried over from M1 (M1 review M13, M12):

- **The benchmark's `KB_search` output varies run to run.** It ends with a wall-clock line
  (`[Timing: retrieval=…ms, total=…ms]`), and the benchmark host passes tool results to the core
  untouched (decision 110). Since decision 114 the core drops that line from search results when it
  builds a prompt, so requests built through `core/context.py` replay identically; check this when
  recording, and handle any other path that puts raw `KB_search` text in a request. A replay miss
  returns 404 and becomes `ModelUnavailable` (three local attempts, never a live call), so a missed
  case fails loudly.
- OpenRouter's `reasoning` option is in the replay key (decision 112); keep it there.
- **Redaction.** Re-write every result file written before the redactor (the M1 pilots in
  `results/pilot/`) through it, as decision 115 requires.

## Global Constraints

Those in `plans/README.md`, plus:

- Metric names and labels are exactly those in the hand-off's "Metrics" table. No conversation or customer ID is ever a label.
- Every span and metric carries `env`, `release`, `experiment_arm`, `model_mode`, `defenses`.
- Simulator counts: 320 sessions; 80 faulty as 15, 15, 10, 10, 10, 10, 5, 5; sessions 241 to 320 are the shifted mix.
- Drift fires at a population stability index over 0.2 or p under 0.01.
- Alert rules for the normal and demo profiles come from one source file.
- The `traffic` recording stores its profile: single agent, BM25, defenses off, prompt `v000`.
- Don't fake data for panels whose source doesn't exist yet. Tag each panel with the milestone that feeds it.
- Finish with `make ci-push`.

## Review Focus

1. **Personal data in an attribute nobody thought of** (an exception message, a tool argument, a URL): expected: zero hits for the planted values across Tempo, Loki and Prometheus. Task 2.
2. **Arabic names and mixed-script text:** expected: the exact-match part of redaction removes the current customer's values whatever the script. Task 2.
3. **The collector unreachable:** expected: the agent keeps answering; telemetry failure never fails a customer turn. Task 1.
4. **A recording miss in the middle of a replay:** expected: that session is marked failed, the rest continue, and the count of misses is visible. Task 4.
5. **Drift test on a tiny sample:** expected: with fewer sessions than the window, it reports "not enough data" and doesn't fire. Task 6.

## Interfaces

**Consumes:** `Session`, `drive`, `create_app` (web host), `ToolRuntime`, `build_server`, fault operations, `RecordingSet`, `run_experiment`, `scripts/budget.py`, `make ci-push`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.telemetry.setup.init_telemetry(settings: Settings) -> None` | Safe to call twice; never raises on export failure |
| `teller.telemetry.metrics` | One instrument per name in the hand-off's table |
| `teller.telemetry.spans.node_span`, `tool_span`, `gate_span`, `llm_span` | Context managers that set the listed attributes |
| `teller.guards.redact.redact(text: str, record: dict | None = None) -> str` | Presidio patterns plus exact matches on `record` |
| `teller.guards.redact.redact_span(span) -> None` | The export callback |
| `simulator.sessions.SessionSpec` | `session_id`, `seed`, `scenario`, `language`, `fault`, `arm`, `segment` |
| `simulator.sessions.build_specs(seed: int = 0) -> list[SessionSpec]` | Always the same 320 |
| `simulator.run.run_sessions(specs: list[SessionSpec], live: bool) -> Path` | Writes `results/simulator/<run>/sessions.jsonl` |
| `teller.telemetry.drift.psi(ref: list, cur: list) -> float`, `ks_p(ref, cur) -> float` | |
| `teller.telemetry.drift.drift_report(ref: list[dict], cur: list[dict]) -> DriftReport` | `fired`, `reasons`, `enough_data` |
| `teller.improve.export_failures.export(since: datetime) -> list[Path]` | Writes only under `evals/candidates/` |
| Make targets | `traffic [N=] [LIVE=1]`, `record SET=`, `record-check`, `drift-test`, `alert-evidence`, `grafana-gen` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Tracing and metrics | WP 3.1 | `src/teller/telemetry/setup.py`, `spans.py`, `metrics.py`; `tests/telemetry/test_spans.py` | `test_one_trace_per_customer_turn`, `test_every_span_type_present`, `test_model_span_attributes`, `test_tool_span_attributes`, `test_gate_span_attributes`, `test_no_id_used_as_metric_label`, `test_export_failure_does_not_fail_turn` |
| 2 | Redaction | WP 3.2 | `src/teller/guards/redact.py`; `tests/guards/test_redact.py`; `tests/compose/redaction.sh` | `test_exact_match_on_customer_record`, `test_arabic_name_redacted`, `test_patterns_for_phone_email_account`, `test_exception_message_redacted`; the stack test plants a name, phone, email and account number, runs a conversation, and finds zero in all three stores |
| 3 | Dashboards and alerts as files | WP 3.3 | `ops/grafana/dashboards/*.json` (five), `ops/grafana/alerting/rules.src.yaml`, generated `rules.normal.yaml`, `rules.demo.yaml`, `contact-points.yaml`; `scripts/grafana_gen.py`; `tests/compose/grafana.sh` | Five dashboards and six rules load on a fresh start; every panel has a `teller_since` tag; both profiles generate from one source |
| 4 | Simulator | WP 3.4 | `simulator/sessions.py`, `run.py`, `faults.yaml`, `Dockerfile`; `tests/simulator/test_specs.py`, `test_run.py` | `test_320_sessions`, `test_fault_counts_exact`, `test_last_80_are_shifted`, `test_faults_spread_over_segments_and_arms`, `test_same_seed_same_specs`, `test_no_heldout_script_used`, `test_miss_fails_one_session_only` |
| 5 | Live recording run | WP 3.5 | `results/simulator/m3/`; `simulator/recordings/traffic.jsonl.gz` | 320 sessions with `model_mode: live`; `make record-check` passes; row `sim_record_m3` |
| 6 | Drift | WP 3.6 | `src/teller/telemetry/drift.py`; `tests/telemetry/test_drift.py` | `test_psi_hand_worked`, `test_quiet_on_same_mix`, `test_fires_on_shifted_mix`, `test_not_enough_data_does_not_fire` |
| 7 | Failure export | WP 3.7 | `src/teller/improve/export_failures.py`; `tests/improve/test_export.py` | `test_failed_conversation_becomes_draft_case`, `test_draft_is_redacted`, `test_draft_carries_trace_id`, `test_never_writes_outside_candidates` |
| 8 | Replay, panels, three alerts | WP 3.8 | `docs/alerts.md`; `docs/evidence/alerts/`; `scripts/alert_evidence.py` | Every panel tagged M3 or earlier returns data; Tool failures, Slow turns and Input drift appear in Grafana's alert history, each with time, screenshot, trace and resolution |
| 9 | Monitoring-stack measurements | WP 3.10 | `results/monitoring/stack.json` | Start time, memory use and no-key start measured; the Langfuse part marked as not run |
| 10 | CI must-haves | WP 3.9 | `.github/workflows/pr.yml`; `tests/compose/musthaves.sh`; `docs/evidence/ci/M3.json` | Clean start, case count by amendment A9, `make traffic N=20`, secret scan: all pass on GitHub |

**Paid runs:** row `sim_record_m3` (320 sessions).

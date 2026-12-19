# 134: Telemetry wiring (M3)

**Date:** 2026-12-19.

**Traces and metrics:**
- `Traceloop.init` exports traces and metrics over OTLP/HTTP to the `lgtm` collector, as in the hand-off's snippet.
- It runs with `span_postprocess_callback=redact_span`, `trace_content=False` and `telemetry_enabled=False`.

**Automatic instrumentation is blocked:**
- `Traceloop.init` passes `block_instruments=set(Instruments)`.
- Our own spans carry exactly the attributes the hand-off lists.
- An instrumented HTTP or LLM library would add spans holding URLs or prompts, which we don't want to depend on redaction to clean.

**Logs:**
- The OpenTelemetry log exporter sends them to the same collector.
- They pass through `RedactFilter` on the `teller` logger first.

**Metric names:**
- Counters are created without `_total`, because the collector's Prometheus translation adds it.
- Histograms and gauges have no unit, so no suffix is added.
- Checked against the running stack: Prometheus shows exactly the hand-off's names (`teller_conversations_total`, `teller_tool_seconds_bucket`, `teller_drift_psi`, and so on).

**Labels:**
- Each metric has the hand-off table's labels plus the five every metric carries: `env`, `release`, `experiment_arm`, `model_mode`, `defenses`.
- `label_set` drops any other label and refuses an ID label.

**One trace per customer turn:**
- The benchmark host opens a `turn` root span when a customer message arrives.
- It ends the span when the agent answers or escalates.
- Tool results in between continue the same turn.
- Tools the benchmark runs between agent steps find the open turn through a thread-local, because the benchmark runs them on the same thread right after the agent's step.

**Spans:**
- **Graph node:** a wrapper around each node. A LangGraph interrupt is recorded as `teller.paused`, not as an error.
- **Gate:** one span per verdict, made in `check`. That node has no interrupt, so it never re-runs.
- **Model:** one span per attempt in `LiteLLMClient.complete`.

**Confidence:** `teller_confidence` has no source until the verifier (M5). Its panel is tagged M5.

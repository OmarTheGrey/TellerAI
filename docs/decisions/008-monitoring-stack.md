# 008: Which monitoring stack?

**Context:** traces, metrics, logs, dashboards and alerts are needed for the agent, with no key and no account needed to start.

**Options:**
1. `grafana/otel-lgtm`: collector, Prometheus, Tempo, Loki and Grafana in one image.
2. Langfuse, self-hosted.

**Evidence:** `results/monitoring/stack.json`. The Grafana stack was measured on this host:
- 29.6 s cold start to healthy
- dashboards provisioned 0.4 s later
- 485 MiB memory idle, 828 MiB under live traffic
- starts with no key

Langfuse was compared from its self-hosting documentation and **not run**. It needs:
- web and worker containers plus Postgres, ClickHouse, Redis and S3-compatible storage
- API keys created in its UI

It covers LLM traces and evaluations but has no Prometheus metrics, log store or alerting. The six alerts would need Grafana anyway.

M3 shipped five dashboards and six alerts from files. Three alerts fired with evidence (`docs/alerts.md`). Planted personal data was found in none of the three stores (`tests/compose/redaction.sh`).

**Decision:** `grafana/otel-lgtm`, with traces exported through OpenLLMetry (decision 134).

**Caveat:** the image is meant for development and demos. It is a single container with local storage. Production would split the collector, Prometheus, Tempo and Loki.

**What would change it:** a need for prompt-level evaluation tooling inside the trace viewer, which Langfuse does better. It would sit beside the Grafana stack, not replace it.

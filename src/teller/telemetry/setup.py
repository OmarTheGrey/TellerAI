"""Telemetry setup (contracts section 13; HANDOFF "Monitoring").

OpenLLMetry's `Traceloop.init` exports traces and metrics over OTLP/HTTP to the collector in the
`lgtm` service. `span_postprocess_callback=redact_span` runs on every span before export. Logs go
out through the same collector, after the redacting filter. Traceloop's automatic library
instrumentation is blocked. Our own spans carry exactly the attributes the hand-off lists, and an
instrumented HTTP or LLM library could put a URL or a prompt into a span.

`init_telemetry` is safe to call twice and never raises. An unreachable collector only loses
telemetry: the exporters run on background threads, and their errors never reach a customer turn.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from teller.guards.redact import redact

log = logging.getLogger("teller.telemetry")
_lock = threading.Lock()
_ready = False
DEFAULT_ENDPOINT = "http://lgtm:4318"

# The attributes every span and metric carries (contracts section 13). Process-wide defaults, then
# per conversation through `session_attrs`.
_BASE: dict[str, str] = {
    "env": os.environ.get("TELLER_ENV", "dev"),
    "release": os.environ.get("TELLER_RELEASE", "v001"),
    "experiment_arm": "none",
    "model_mode": os.environ.get("MODEL_MODE", "recorded"),
    "defenses": "off",
}
_SESSION: ContextVar[dict[str, str] | None] = ContextVar("teller_session_attrs", default=None)

# Tests swap in their own providers here; None means the global ones Traceloop installed.
tracer_provider: Any = None
meter_provider: Any = None


def common() -> dict[str, str]:
    return {**_BASE, **(_SESSION.get() or {})}


def set_defaults(**attrs: Any) -> None:
    for k, v in attrs.items():
        if v is not None:
            _BASE[k] = _text(v)


def _text(v: Any) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    return str(v)


@contextmanager
def session_attrs(**attrs: Any) -> Iterator[None]:
    """The arm, model mode, defenses and release of the conversation this context runs."""
    token = _SESSION.set({**(_SESSION.get() or {}), **{k: _text(v) for k, v in attrs.items()}})
    try:
        yield
    finally:
        _SESSION.reset(token)


class RedactFilter(logging.Filter):
    """The log formatter's redaction: the message and its arguments become one redacted string."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(record.getMessage())
            record.args = None
        except Exception:  # noqa: BLE001 - a log line must never break the caller
            record.msg, record.args = "[log line dropped: redaction failed]", None
        return True


def init_telemetry(settings: Any = None, endpoint: str | None = None) -> None:
    """Start exporting traces, metrics and logs. Safe to call twice; never raises."""
    global _ready
    with _lock:
        if _ready:
            return
        _ready = True
    endpoint = (
        endpoint or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or DEFAULT_ENDPOINT
    ).rstrip("/")
    if settings is not None:
        set_defaults(model_mode=getattr(settings, "model_mode", None))
    try:
        _init(endpoint)
    except Exception as e:  # noqa: BLE001 - telemetry must never stop the app
        log.warning("telemetry disabled: %s", type(e).__name__)


def _init(endpoint: str) -> None:
    from opentelemetry._logs import set_logger_provider
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.resources import Resource
    from traceloop.sdk import Traceloop
    from traceloop.sdk.instruments import Instruments

    from teller.guards.redact import redact_span

    os.environ.setdefault("TRACELOOP_TELEMETRY", "false")
    resource = {"service.name": "teller", **_BASE}
    Traceloop.init(
        app_name="teller",
        api_endpoint=endpoint,
        exporter=OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces", timeout=5),
        metrics_exporter=OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics", timeout=5),
        telemetry_enabled=False,
        trace_content=False,
        span_postprocess_callback=redact_span,
        resource_attributes=resource,
        block_instruments=set(Instruments),
    )
    provider = LoggerProvider(resource=Resource.create(resource))
    provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{endpoint}/v1/logs", timeout=5))
    )
    set_logger_provider(provider)
    handler = LoggingHandler(level=logging.INFO, logger_provider=provider)
    handler.addFilter(RedactFilter())
    teller_log = logging.getLogger("teller")
    teller_log.setLevel(logging.INFO)
    teller_log.addHandler(handler)

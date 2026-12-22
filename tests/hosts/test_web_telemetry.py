"""The web app's own telemetry (decision 216): a chat turn is a trace with its tool calls in it, and
a failing tool and an escalation are counted, so the operator's trace link and the alerts work for
real chats and not only for benchmark and simulator traffic."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from teller.core.session import Session
from teller.core.types import ToolCall
from teller.hosts.web import create_app
from teller.telemetry import setup, spans
from teller.tools.errors import ErrorCode, ToolError, ToolResult
from teller.tools.runtime import CallMeta

from ..core.scripted import ScriptedLLM, call, deps, say


class Runtime:
    """Answers every tool, except those named in `broken`, which time out."""

    def __init__(self, *broken: str) -> None:
        self.broken = broken

    async def execute(self, c: ToolCall, meta: CallMeta) -> ToolResult:
        if c.tool in self.broken:
            err = ToolError(ErrorCode.TIMEOUT, "no answer")
            return ToolResult.failure(err, c.tool, "1", attempt=3)
        return ToolResult(ok=True, data="fine", tool=c.tool, attempt=1)


@pytest.fixture
def otel() -> Iterator[tuple[Any, Any]]:
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exp, reader = InMemorySpanExporter(), InMemoryMetricReader()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exp))
    setup.tracer_provider, setup.meter_provider = tp, MeterProvider(metric_readers=[reader])
    yield exp, reader
    setup.tracer_provider = setup.meter_provider = None


def points(reader: Any, name: str) -> list[tuple[dict[str, Any], Any]]:
    data = reader.get_metrics_data()
    return [
        (dict(p.attributes), getattr(p, "value", None))
        for rm in (data.resource_metrics if data else [])
        for sm in rm.scope_metrics
        for m in sm.metrics
        if m.name == name
        for p in m.data.data_points
    ]


def chat(llm: ScriptedLLM, runtime: Runtime, text: str = "hello") -> dict[str, Any]:
    client = TestClient(create_app(session=Session(deps(llm)), runtime=runtime, world_id="w1"))
    out: dict[str, Any] = client.post("/chat", json={"message": text}).json()
    return out


def test_a_chat_turn_is_one_trace_with_its_tool_calls(otel: Any) -> None:
    exp, _ = otel
    r = chat(ScriptedLLM(call(("get_current_time", {})), say("It is late.")), Runtime())
    done = exp.get_finished_spans()
    turn = next(s for s in done if s.attributes.get("teller.span") == "turn")
    assert turn.attributes["thread_id"] == r["thread_id"], "the trace link searches this"
    tool = next(s for s in done if s.attributes.get("teller.span") == "tool")
    assert tool.attributes["tool"] == "get_current_time"
    assert tool.attributes["tool.result_code"] == "ok"
    assert {s.context.trace_id for s in done} == {turn.context.trace_id}, "one trace a turn"


def test_a_failing_tool_is_counted_by_its_code(otel: Any) -> None:
    _, reader = otel
    chat(
        ScriptedLLM(call(("search_policy", {"query": "atm fee"})), say("I can't look that up.")),
        Runtime("search_policy"),
    )
    got = {(a["tool"], a["code"]): v for a, v in points(reader, "teller_tool_calls")}
    assert got == {("search_policy", "timeout"): 1}


def test_an_escalation_is_counted_with_its_reason(otel: Any) -> None:
    _, reader = otel
    llm = ScriptedLLM(
        call(("transfer_to_human_agents", {"reason": "other", "summary": "wants a person"})),
        say("A person will join you."),
    )
    chat(llm, Runtime())
    assert [(a["reason"], v) for a, v in points(reader, "teller_escalations")] == [
        ("agent_transfer", 1)
    ]


def test_failure_counters_start_at_zero(otel: Any) -> None:
    # Prometheus' rate() can't see a counter that first appears already above zero, so the first
    # failures of a tool would never raise the alert.
    _, reader = otel
    spans.declare_tools(["search_policy"])
    got = {(a["tool"], a["code"]): v for a, v in points(reader, "teller_tool_calls")}
    assert got == {
        ("search_policy", "timeout"): 0,
        ("search_policy", "upstream"): 0,
        ("search_policy", "malformed"): 0,
    }


def test_the_app_labels_its_metrics_with_the_version_it_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from teller.config import Settings
    from teller.hosts import api_main

    monkeypatch.setattr(setup, "_BASE", dict(setup._BASE))
    monkeypatch.setattr(setup, "_init", lambda endpoint: None)
    monkeypatch.setattr("teller.hosts.web.create_app", lambda: FastAPI())
    monkeypatch.setattr("teller.recorded.app.create_app", lambda sets: FastAPI())
    api_main.build()
    assert setup.common()["release"] == Settings().single_agent()["prompt_version"]
    assert setup.common()["defenses"] == "on"

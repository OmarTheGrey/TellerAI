"""Tracing and metrics (WP 3.1): a scripted conversation through the benchmark host gives one
trace per customer turn, with node, model, gate and tool spans carrying the listed attributes."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from tau2.data_model.message import MultiToolMessage, UserMessage

from teller.config import Settings
from teller.core.session import Session
from teller.hosts import tau
from teller.hosts.tau import TellerTauAgent
from teller.llm import LiteLLMClient
from teller.telemetry import metrics, setup
from teller.telemetry.setup import session_attrs

from ..core.scripted import deps

os.environ.pop("OPENAI_API_KEY", None)
COMMON = ("env", "release", "experiment_arm", "model_mode", "defenses")


def _resp(text: str | None = None, call: tuple[str, str] | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"content": text}
    if call:
        msg["tool_calls"] = [
            {"id": f"c-{call[0]}", "function": {"name": call[0], "arguments": call[1]}}
        ]
    return {
        "choices": [{"message": msg, "finish_reason": "tool_calls" if call else "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "cost": 0.0004},
    }


class FakeCompletion:
    def __init__(self, *replies: dict[str, Any]) -> None:
        self.replies = list(replies)

    def __call__(self, **kwargs: Any) -> dict[str, Any]:
        return self.replies.pop(0)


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


def _converse(completion: FakeCompletion, turns: list[str]) -> list[Any]:
    from tau2.domains.banking_knowledge.environment import get_environment

    tau.install_tool_tracing()
    env = get_environment(retrieval_variant="bm25")
    llm = LiteLLMClient(Settings(models={"single": "test/model"}), completion=completion)
    agent = TellerTauAgent(tools=[], domain_policy="p", steps=Session(deps(llm)), defenses=False)
    state, out = agent.get_init_state(), []
    for text in turns:
        msg, state = agent.generate_next_message(UserMessage(role="user", content=text), state)
        out.append(msg)
        while msg.is_tool_call():
            res = [env.get_response(tc) for tc in msg.tool_calls]
            back: Any = (
                res[0] if len(res) == 1 else MultiToolMessage(role="tool", tool_messages=res)
            )
            msg, state = agent.generate_next_message(back, state)
            out.append(msg)
    return out


def _two_turns() -> FakeCompletion:
    return FakeCompletion(
        _resp(call=("get_current_time", "{}")),
        _resp("It is 2025."),
        _resp("Anything else?"),
    )


def _by_kind(spans: Any) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    for s in spans:
        out.setdefault(str((s.attributes or {}).get("teller.span")), []).append(s)
    return out


def test_one_trace_per_customer_turn(otel: Any) -> None:
    exp, _ = otel
    with session_attrs(experiment_arm="A", model_mode="recorded"):
        _converse(_two_turns(), ["What time is it?", "Thanks"])
    spans = exp.get_finished_spans()
    turns = _by_kind(spans)["turn"]
    assert len(turns) == 2
    trace_ids = {s.context.trace_id for s in turns}
    assert len(trace_ids) == 2
    assert {s.context.trace_id for s in spans} == trace_ids  # nothing outside a turn
    assert all(s.attributes["thread_id"] for s in turns)


def test_every_span_type_present(otel: Any) -> None:
    exp, _ = otel
    _converse(_two_turns(), ["What time is it?", "Thanks"])
    kinds = _by_kind(exp.get_finished_spans())
    first_turn = kinds["turn"][0].context.trace_id
    in_first = {k for k, ss in kinds.items() if any(s.context.trace_id == first_turn for s in ss)}
    assert {"turn", "node", "llm", "gate", "tool"} <= in_first
    for s in exp.get_finished_spans():
        for k in COMMON:
            assert k in (s.attributes or {}), (s.name, k)
    node = kinds["node"][0].attributes
    assert {"agent", "plan_revision", "step"} <= set(node)


def test_model_span_attributes(otel: Any) -> None:
    exp, _ = otel
    _converse(_two_turns(), ["What time is it?", "Thanks"])
    a = _by_kind(exp.get_finished_spans())["llm"][0].attributes
    assert a["llm.model"] == "test/model" and a["llm.input_tokens"] == 12
    assert a["llm.output_tokens"] == 3 and a["llm.cost_usd"] == pytest.approx(0.0004)
    assert "llm.latency_s" in a and a["prompt_version"] == "v001"


def test_tool_span_attributes(otel: Any) -> None:
    exp, _ = otel
    _converse(_two_turns(), ["What time is it?", "Thanks"])
    a = _by_kind(exp.get_finished_spans())["tool"][0].attributes
    assert a["tool"] == "get_current_time" and a["tool.result_code"] == "ok"
    assert {"tool.version", "tool.attempt", "tool.latency_s"} <= set(a)


def test_gate_span_attributes(otel: Any) -> None:
    exp, _ = otel
    _converse(_two_turns(), ["What time is it?", "Thanks"])
    a = _by_kind(exp.get_finished_spans())["gate"][0].attributes
    assert a["gate.rule"] and a["gate.verdict"] in ("allow", "block", "approve")


def test_no_id_used_as_metric_label(otel: Any) -> None:
    _, reader = otel
    _converse(_two_turns(), ["What time is it?", "Thanks"])
    metrics.add("teller_escalations_total", 1, reason="x", thread_id="t-1", customer_id="c-9")
    names, keys = set(), set()
    for rm in reader.get_metrics_data().resource_metrics:
        for sm in rm.scope_metrics:
            for m in sm.metrics:
                names.add(m.name)
                for dp in m.data.data_points:
                    keys.update(dp.attributes)
    assert {
        "teller_tool_calls",
        "teller_gate_decisions",
        "teller_llm_tokens",
        "teller_turn_seconds",
    } <= names
    assert not [k for k in keys if metrics.ID_LABEL.search(k)]
    assert set(COMMON) <= keys


def test_export_failure_does_not_fail_turn(otel: Any, monkeypatch: Any) -> None:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    tp = TracerProvider()
    tp.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter("http://127.0.0.1:9/v1/traces", timeout=1))
    )
    setup.tracer_provider = tp
    out = _converse(_two_turns(), ["What time is it?", "Thanks"])
    assert out[-1].content == "Anything else?"

    def broken(endpoint: str) -> None:
        raise RuntimeError("collector down")

    monkeypatch.setattr(setup, "_init", broken)
    monkeypatch.setattr(setup, "_ready", False)
    setup.init_telemetry(None, endpoint="http://127.0.0.1:9")  # never raises

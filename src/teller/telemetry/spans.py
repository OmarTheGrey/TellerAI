"""Spans for every graph node, tool call, gate decision and model call (HANDOFF "Monitoring").

One trace per customer turn: the host opens a `turn` root span when a customer message arrives
(`start_turn`) and ends it when the agent answers or escalates. Spans made while the turn is
attached become its children. A tool the benchmark runs between two agent steps finds the turn
through `current_turn_context()`.

| Span | Attributes |
| model call | model ID, input and output tokens, latency, cost, prompt version |
| tool call | tool, tool version, attempt, result code, latency |
| graph node | agent, plan revision, step |
| gate decision | rule, verdict |
| all | env, release, experiment_arm, model_mode, defenses |
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from teller.guards.redact import redact
from teller.telemetry import metrics, setup

_PAUSES = ("GraphInterrupt", "GraphBubbleUp", "ParentCommand")
_local = threading.local()


def tracer() -> Any:
    if setup.tracer_provider is not None:
        return setup.tracer_provider.get_tracer("teller")
    from opentelemetry import trace

    return trace.get_tracer("teller")


@contextmanager
def _span(name: str, attrs: dict[str, Any], context: Any = None) -> Iterator[Any]:
    from opentelemetry.trace import Status, StatusCode

    attributes = {**setup.common(), **{k: v for k, v in attrs.items() if v is not None}}
    with tracer().start_as_current_span(
        name,
        context=context,
        attributes=attributes,
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except BaseException as e:
            if type(e).__name__ in _PAUSES:
                span.set_attribute("teller.paused", True)
            else:
                span.record_exception(e)
                span.set_status(Status(StatusCode.ERROR, redact(str(e))[:300]))
            raise


@contextmanager
def node_span(
    name: str, *, agent: str = "single", plan_revision: int = 0, step: int = 0
) -> Iterator[Any]:
    with _span(
        f"node {name}",
        {
            "teller.span": "node",
            "node": name,
            "agent": agent,
            "plan_revision": plan_revision,
            "step": step,
        },
    ) as span:
        yield span


@contextmanager
def llm_span(model: str, *, agent: str, prompt_version: str) -> Iterator[Any]:
    with _span(
        "llm",
        {
            "teller.span": "llm",
            "llm.model": model,
            "agent": agent,
            "prompt_version": prompt_version,
        },
    ) as span:
        yield span


def record_llm(
    span: Any,
    *,
    model: str,
    agent: str,
    input_tokens: int,
    output_tokens: int,
    latency_s: float,
    cost_usd: float,
) -> None:
    span.set_attribute("llm.model", model)
    span.set_attribute("llm.input_tokens", int(input_tokens))
    span.set_attribute("llm.output_tokens", int(output_tokens))
    span.set_attribute("llm.latency_s", float(latency_s))
    span.set_attribute("llm.cost_usd", float(cost_usd))
    metrics.add(
        "teller_llm_tokens_total", int(input_tokens) + int(output_tokens), agent=agent, model=model
    )
    metrics.add("teller_cost_usd_total", float(cost_usd), agent=agent, model=model)


@contextmanager
def tool_span(
    tool: str, *, version: str = "1", attempt: int = 1, context: Any = None
) -> Iterator[Any]:
    with _span(
        f"tool {tool}",
        {"teller.span": "tool", "tool": tool, "tool.version": version, "tool.attempt": attempt},
        context=context,
    ) as span:
        yield span


def record_tool(span: Any, *, tool: str, code: str, latency_s: float) -> None:
    span.set_attribute("tool.result_code", code)
    span.set_attribute("tool.latency_s", float(latency_s))
    metrics.add("teller_tool_calls_total", 1, tool=tool, code=code)
    metrics.observe("teller_tool_seconds", float(latency_s), tool=tool, code=code)


FAILURE_CODES = ("timeout", "upstream", "malformed")


def declare_tools(tools: Iterable[str]) -> None:
    """Start each tool's failure counters at zero. Prometheus' rate() can't see a counter that
    first appears already above zero, so without this a tool's first failures raise no alert."""
    for tool in tools:
        for code in FAILURE_CODES:
            metrics.add("teller_tool_calls_total", 0, tool=tool, code=code)


def gate_span(rule_id: str, verdict: str, *, tool: str | None = None) -> None:
    """A finished span for one gate decision, and its count."""
    with _span(
        "gate", {"teller.span": "gate", "gate.rule": rule_id, "gate.verdict": verdict, "tool": tool}
    ):
        pass
    metrics.add("teller_gate_decisions_total", 1, rule_id=rule_id, verdict=verdict)


def escalation(reason: str) -> None:
    metrics.add("teller_escalations_total", 1, reason=reason)


def conversation_done(outcome: str, prompt_version: str, arm: str | None = None) -> None:
    metrics.add(
        "teller_conversations_total", 1, outcome=outcome, prompt_version=prompt_version, arm=arm
    )


class Turn:
    """One customer turn: the root span of its trace."""

    def __init__(self, thread_id: str, **attrs: Any) -> None:
        from opentelemetry import trace

        attributes = {**setup.common(), "teller.span": "turn", "thread_id": thread_id, **attrs}
        self.span = tracer().start_span("turn", attributes=attributes)
        self.context = trace.set_span_in_context(self.span)
        self.started = time.monotonic()
        self.ended = False

    @property
    def trace_id(self) -> str:
        return format(self.span.get_span_context().trace_id, "032x")

    @contextmanager
    def attached(self) -> Iterator[None]:
        from opentelemetry import context

        token = context.attach(self.context)
        _local.turn = self.context
        try:
            yield
        finally:
            context.detach(token)

    def end(self, outcome: str) -> None:
        if self.ended:
            return
        self.ended = True
        self.span.set_attribute("turn.outcome", outcome)
        self.span.end()
        metrics.observe("teller_turn_seconds", time.monotonic() - self.started)
        if getattr(_local, "turn", None) is self.context:
            _local.turn = None


def start_turn(thread_id: str, **attrs: Any) -> Turn:
    return Turn(thread_id, **attrs)


def current_turn_context() -> Any:
    """The open turn on this thread, for spans made outside the agent call (tool execution)."""
    return getattr(_local, "turn", None)

"""The gate's interface (contracts section 7). Every proposed call goes through `check`.

M1 ships the final interface with an allow-all body; the rules R1 to R9 arrive in M6. The gate is a
pure function of the call and its typed context: no model, no network, no clock.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from teller.core.types import GateVerdict, ToolCall
from teller.gate.context import GateContext


@runtime_checkable
class Gate(Protocol):
    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict: ...


class AllowAllGate:
    """The M1 body: every call allowed, each with its own verdict."""

    rule_id = "allow_all"

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        return GateVerdict(call_id=call.id, rule_id=self.rule_id, verdict="allow", reason="M1 gate")


class RecordingGate:
    """Wraps a gate and keeps every verdict it gives, in order, with the tool it judged (the inner
    tool for the wrapper). Hosts hand the log to the runner, which writes it to run records."""

    def __init__(self, inner: Gate) -> None:
        self.inner = inner
        self.log: list[dict[str, str]] = []

    @property
    def rule_id(self) -> str:
        return str(getattr(self.inner, "rule_id", type(self.inner).__name__))

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        verdict = self.inner.check(call, ctx)
        tool = call.inner.tool if call.inner is not None else call.tool
        self.log.append({**verdict.model_dump(), "tool": tool})
        return verdict

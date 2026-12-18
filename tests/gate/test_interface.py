"""The gate's final interface (contracts section 7): every proposed call gets a verdict, and no call
reaches `act` without one."""

from __future__ import annotations

import json

import pytest

from teller.core import graph as graph_mod
from teller.core.graph import MissingVerdict, initial_state
from teller.core.session import Session
from teller.core.types import GateVerdict, SessionConfig, ToolCall
from teller.gate.context import GateContext
from teller.gate.policy import AllowAllGate, Gate

from ..core.scripted import ScriptedLLM, call, deps, say


class Recording:
    def __init__(self) -> None:
        self.inner = AllowAllGate()
        self.seen: list[ToolCall] = []

    def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
        self.seen.append(c)
        return self.inner.check(c, ctx)


def test_every_call_gets_a_verdict() -> None:
    gate = Recording()
    assert isinstance(gate, Gate)
    wrapped = {
        "agent_tool_name": "freeze_debit_card_3892",
        "arguments": json.dumps({"card_id": "c1"}),
    }
    llm = ScriptedLLM(
        call(("get_current_time", {}), ("call_discoverable_agent_tool", wrapped)), say("done")
    )
    s = Session(deps(llm, gate=gate))
    step = s.start("freeze my card", SessionConfig(thread_id="g"))
    sent = [c["id"] for c in step.payload["calls"]]
    assert [c.tool for c in gate.seen] == [
        "get_current_time",
        "unlock_discoverable_agent_tool",
        "call_discoverable_agent_tool",
    ]
    assert [c.id for c in gate.seen] == sent, "exactly the judged calls go to the host"
    verdicts = s.state("g")["verdicts"]
    assert {v["call_id"] for v in verdicts} == set(sent)
    assert all(v["verdict"] == "allow" and v["rule_id"] == "allow_all" for v in verdicts)
    assert gate.seen[2].inner is not None and gate.seen[2].inner.tool == "freeze_debit_card_3892"


def test_call_without_verdict_cannot_reach_act() -> None:
    graph_mod.build_graph("single", deps(ScriptedLLM()))
    act = graph_mod.SINGLE_NODES["act"]
    state = initial_state(SessionConfig(thread_id="x"), "hi", 0.0)
    c = ToolCall.make("c1", "get_current_time", {}, None)
    state["move"] = {"calls": [c.model_dump()]}
    state["verdicts"] = []
    with pytest.raises(MissingVerdict):
        act(state)
    other = ToolCall.make("c2", "get_current_time", {}, None)
    state["verdicts"] = [
        GateVerdict(call_id=other.id, rule_id="allow_all", verdict="allow").model_dump()
    ]
    with pytest.raises(MissingVerdict):
        act(state)


def test_blocked_verdict_never_reaches_the_host() -> None:
    class BlockAll:
        def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
            return GateVerdict(call_id=c.id, rule_id="R2", verdict="block", reason="unknown tool")

    llm = ScriptedLLM(call(("get_current_time", {})), say("I can't do that."))
    s = Session(deps(llm, gate=BlockAll()))
    step = s.start("time?", SessionConfig(thread_id="b"))
    assert step.kind == "reply"
    tool_msgs = [m for m in llm.last_messages() if m["role"] == "tool"]
    assert "POLICY_BLOCKED" in tool_msgs[0]["content"]

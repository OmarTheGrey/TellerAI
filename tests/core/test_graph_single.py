"""The single-agent graph and session (contracts section 4), driven by a scripted model."""

from __future__ import annotations

import inspect
import json
import re
from typing import Any

import pytest

from teller.core import graph as graph_mod
from teller.core.session import Session
from teller.core.types import GateVerdict, Move, SessionConfig, ToolCall
from teller.gate.context import GateContext
from teller.tools.errors import ErrorCode, ToolError

from .scripted import ScriptedLLM, call, deps, results, say

USER = {"user_id": "123"}


def cfg(thread: str = "t1", **kw: Any) -> SessionConfig:
    return SessionConfig(thread_id=thread, **kw)


def tool_contents(messages: list[dict[str, Any]]) -> list[str]:
    return [m["content"] for m in messages if m["role"] == "tool"]


def test_several_calls_in_one_turn() -> None:
    llm = ScriptedLLM(
        call(("get_user_information_by_id", USER), ("get_current_time", {})),
        say("All set."),
    )
    s = Session(deps(llm))
    step = s.start("Hi, I'm user 123", cfg())
    assert step.kind == "tools"
    assert [c["tool"] for c in step.payload["calls"]] == [
        "get_user_information_by_id",
        "get_current_time",
    ]
    assert all(c["idempotency_key"] and c["call_hash"] for c in step.payload["calls"])
    step = s.resume("t1", results(step.payload, {"get_current_time": "The current time is X."}))
    assert step.kind == "reply" and step.payload["text"] == "All set."
    assert tool_contents(llm.last_messages()) == [
        "ok:get_user_information_by_id",
        "The current time is X.",
    ]
    assistant = [m for m in llm.last_messages() if m["role"] == "assistant"]
    assert len(assistant[0]["tool_calls"]) == 2, "both calls in one assistant message"


def test_tool_error_reaches_model() -> None:
    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "nobody", "new_email": "a@b.example"})),
        call(("change_user_email", {"user_id": "123"})),  # invalid: never handed to the host
        say("Sorry, that didn't work."),
    )
    s = Session(deps(llm))
    step = s.start("change my email", cfg())
    bank_error = "Error: User with ID 'nobody' not found."
    step = s.resume(
        "t1", [{"call_id": step.payload["calls"][0]["id"], "content": bank_error, "error": True}]
    )
    assert step.kind == "reply", "the invalid call was not sent to the host"
    contents = tool_contents(llm.last_messages())
    assert contents[0] == bank_error
    err = ToolError.from_json(contents[1])
    assert err.code is ErrorCode.INVALID_ARGS and "new_email" in err.message


class ApproveWrites:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        self.seen.append(call.tool)
        verdict = "approve" if call.tool == "change_user_email" else "allow"
        return GateVerdict(call_id=call.id, rule_id="R7", verdict=verdict, reason="irreversible")


def _approval_session(answer: Any) -> tuple[Session, ScriptedLLM, Any]:
    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"})),
        say("Done."),
        default=say("Done."),
    )
    s = Session(deps(llm, gate=ApproveWrites()))
    step = s.start("change my email", cfg())
    assert step.kind == "approval"
    item = step.payload["items"][0]
    assert (
        item["call"]["tool"] == "change_user_email" and item["rule"] == "R7" and item["approval_id"]
    )
    return s, llm, s.resume("t1", answer if not callable(answer) else answer(item))


def test_approval_yes_runs_call() -> None:
    _, _, step = _approval_session(lambda item: {item["approval_id"]: True})
    assert step.kind == "tools" and step.payload["calls"][0]["tool"] == "change_user_email"


def test_approval_no_blocks_call() -> None:
    _, llm, step = _approval_session(False)
    assert step.kind == "reply"
    err = ToolError.from_json(tool_contents(llm.last_messages())[0])
    assert err.code is ErrorCode.POLICY_BLOCKED and "declined" in err.message


def test_two_sessions_do_not_mix() -> None:
    def brain(messages: list[dict[str, Any]]) -> Any:
        last = messages[-1]
        if last["role"] == "user":
            uid = re.search(r"user (\w+)", last["content"]).group(1)  # type: ignore[union-attr]
            return call(("get_user_information_by_id", {"user_id": uid}))
        return say(f"Found: {last['content']}")

    llm = ScriptedLLM(default=brain)
    s = Session(deps(llm))
    a = s.start("I am user alice", cfg("A"))
    b = s.start("I am user bob", cfg("B"))
    assert a.payload["calls"][0]["args"] == {"user_id": "alice"}
    assert b.payload["calls"][0]["args"] == {"user_id": "bob"}
    b2 = s.resume("B", results(b.payload, {"get_user_information_by_id": "record-of-bob"}))
    a2 = s.resume("A", results(a.payload, {"get_user_information_by_id": "record-of-alice"}))
    assert a2.payload["text"] == "Found: record-of-alice"
    assert b2.payload["text"] == "Found: record-of-bob"
    assert a.payload["calls"][0]["idempotency_key"] != b.payload["calls"][0]["idempotency_key"]


def test_reply_never_has_text_and_calls() -> None:
    llm = ScriptedLLM(
        call(("get_current_time", {}), text="Let me check the time."), say("It is late.")
    )
    s = Session(deps(llm))
    step = s.start("what time is it?", cfg())
    assert step.kind == "tools" and "text" not in step.payload
    step = s.resume("t1", results(step.payload))
    assert step.kind == "reply" and step.payload["text"] == "It is late."
    with pytest.raises(ValueError):
        Move(calls=[ToolCall.make("x", "get_current_time", {}, None)], text="both")


def test_one_interrupt_per_node() -> None:
    graph_mod.build_graph("single", deps(ScriptedLLM()))
    nodes = graph_mod.SINGLE_NODES
    assert set(nodes) == {"decide", "check", "approve", "act", "reply", "escalate"}
    for name, fn in nodes.items():
        src = inspect.getsource(fn)
        n = len(re.findall(r"\binterrupt\(", src))
        calls_model = ".complete(" in src
        assert n <= 1, f"{name} has {n} interrupts"
        assert not (n and calls_model), f"{name} mixes a model call and an interrupt"
    assert ".complete(" in inspect.getsource(nodes["decide"])
    assert all(".complete(" not in inspect.getsource(f) for k, f in nodes.items() if k != "decide")


def test_unlock_inserted_before_hidden_call() -> None:
    wrapped = {
        "agent_tool_name": "get_bank_account_transactions_9173",
        "arguments": json.dumps({"account_id": "01"}),
    }
    llm = ScriptedLLM(
        call(("call_discoverable_agent_tool", wrapped)),
        call(("call_discoverable_agent_tool", wrapped)),
        say("ok"),
    )
    s = Session(deps(llm))
    step = s.start("show my transactions", cfg())
    tools = [c["tool"] for c in step.payload["calls"]]
    assert tools == ["unlock_discoverable_agent_tool", "call_discoverable_agent_tool"]
    assert step.payload["calls"][0]["args"] == {
        "agent_tool_name": "get_bank_account_transactions_9173"
    }
    step = s.resume("t1", results(step.payload))
    assert [c["tool"] for c in step.payload["calls"]] == ["call_discoverable_agent_tool"], (
        "unlocked once"
    )


def test_honest_notice_when_every_call_is_unavailable() -> None:
    llm = ScriptedLLM(call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"})))
    s = Session(deps(llm))
    step = s.start("change my email", cfg())
    err = ToolError(ErrorCode.TIMEOUT, "change_user_email did not answer within 10 s")
    step = s.resume(
        "t1",
        [
            {
                "call_id": step.payload["calls"][0]["id"],
                "content": err.to_json(),
                "error": True,
                "unavailable": True,
            }
        ],
    )
    assert step.kind == "reply" and len(llm.seen) == 1, "no second model call"
    text = step.payload["text"].lower()
    assert "change_user_email" not in text and "couldn't" in text and "not" in text

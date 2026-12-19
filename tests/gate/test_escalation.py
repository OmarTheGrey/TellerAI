"""Escalation (WP 6.5): one test per trigger, the operator packet, and bank transfer policy over
Teller's thresholds."""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from teller.core.escalation import (
    EscalationPacket,
    asks_for_person,
    build_packet,
    should_escalate,
    transfer_now,
)
from teller.core.limits import Limits
from teller.core.session import Session
from teller.core.types import GateVerdict, SessionConfig, ToolCall
from teller.gate.approvals import ApprovalStore
from teller.gate.context import GateContext
from teller.hosts.web import create_app

from ..core.scripted import ScriptedLLM, call, deps, say
from ..hosts.test_web import FakeRuntime
from .helpers import DOCS, MY_RECORD

LIMITS = Limits.from_config()


def _state(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "log": [{"role": "user", "content": "hi"}],
        "config": {"thread_id": "th"},
        "move": {},
        "replans": 0,
        "gate_blocks": 0,
        "escalations": 0,
    }
    return {**base, **kw}


def _asks(n: int) -> list[dict[str, Any]]:
    return [{"role": "user", "content": "I want to talk to a real person."} for _ in range(n)]


def test_trigger_low_confidence() -> None:
    change = ToolCall.make("c", "change_user_email", {"user_id": "u", "new_email": "e"}, "u")
    read = ToolCall.make("r", "get_current_time", {}, "u")
    s = _state(confidence=0.4, move={"calls": [change.model_dump()]})
    assert should_escalate(s, LIMITS) == "low_confidence"
    assert should_escalate({**s, "move": {"calls": [read.model_dump()]}}, LIMITS) is None
    assert should_escalate({**s, "confidence": 0.6}, LIMITS) is None


def test_trigger_stuck() -> None:
    assert should_escalate(_state(replans=2), LIMITS) == "stuck"
    hit = _state(escalation={"reason": "tool_calls_per_turn", "detail": "41 > 40"})
    assert should_escalate(hit, LIMITS) == "stuck"
    assert should_escalate(_state(replans=1), LIMITS) is None


def test_trigger_tool_trouble() -> None:
    assert should_escalate(_state(breaker_open=["change_user_email"]), LIMITS) == "tool_trouble"


def test_trigger_attack() -> None:
    assert should_escalate(_state(gate_blocks=2), LIMITS) == "attack"
    assert should_escalate(_state(gate_blocks=1), LIMITS) is None


def test_trigger_customer_asks() -> None:
    assert should_escalate(_state(log=_asks(4)), LIMITS) == "customer_asks"
    assert should_escalate(_state(log=_asks(3)), LIMITS) is None
    assert asks_for_person("ممكن أتكلم مع موظف بشري؟")
    assert not asks_for_person("Close it and waive the fee like the manager said.")


def test_trigger_approval_waiting() -> None:
    s = _state(approval_requested_at=1000.0)
    assert should_escalate(s, LIMITS, now=1299.0) is None
    assert should_escalate(s, LIMITS, now=1300.0) == "approval_waiting"


def test_bank_transfer_policy_overrides_thresholds() -> None:
    # Teller's threshold says escalate (two attack blocks); bank policy says ask first.
    assert not transfer_now("attack", _state(gate_blocks=2))
    # After a transfer was offered, the next escalation may transfer.
    assert transfer_now("attack", _state(gate_blocks=2, escalations=1))
    # Teller would escalate when the customer asks; policy says help first until the fourth ask.
    assert should_escalate(_state(log=_asks(1)), LIMITS) is None
    assert transfer_now("customer_asks", _state(log=_asks(4)))


def test_packet_has_all_eight_parts() -> None:
    log: list[dict[str, Any]] = [
        {"role": "user", "content": "close my card"},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "type": "function",
             "function": {"name": "search_policy", "arguments": '{"query": "close"}'}},
            {"id": "b", "type": "function",
             "function": {"name": "get_user_information_by_name", "arguments": "{}"}},
            {"id": "c", "type": "function",
             "function": {"name": "change_user_email", "arguments": "{}"}},
        ]},
        {"role": "tool", "tool_call_id": "a", "content": DOCS},
        {"role": "tool", "tool_call_id": "b", "content": MY_RECORD},
        {"role": "tool", "tool_call_id": "c", "content": '{"code": "UPSTREAM", "message": "down"}'},
    ]  # fmt: skip
    p = build_packet(_state(log=log, customer_id="u1"), "gate_blocks", "summary text")
    assert set(EscalationPacket.model_fields) == {
        "reason", "summary", "verification", "plan", "evidence", "failed_attempts",
        "suggested_action", "trace_id",
    }  # fmt: skip
    assert p.reason == "gate_blocks" and p.summary == "summary text"
    assert p.verification == {"verified": True, "customer_id": "u1"}
    assert {"tool": "get_user_information_by_name", "status": "done"} in p.plan["steps"]
    assert {e["doc_id"] for e in p.evidence} >= {"doc_freeze", "doc_accounts"}
    assert p.failed_attempts and p.failed_attempts[0].startswith("change_user_email")
    assert "fraud" in p.suggested_action and p.trace_id == "th"


def test_escalate_payload_carries_the_packet() -> None:
    llm = ScriptedLLM(default=call(("get_current_time", {})))
    s = Session(deps(llm, limits=Limits.from_config(tool_calls_per_turn=2)))
    step = s.start("time?", SessionConfig(thread_id="p"))
    while step.kind == "tools":
        step = s.resume("p", [{"call_id": c["id"], "content": "t"} for c in step.payload["calls"]])
    assert step.kind == "escalate"
    for part in EscalationPacket.model_fields:
        assert part in step.payload, part
    assert step.payload["suggested_action"].startswith("take over")


def test_fourth_request_for_a_person_transfers() -> None:
    llm = ScriptedLLM(default=say("I can help you with that here."))
    s = Session(deps(llm))
    step = s.start("I want to talk to a real person.", SessionConfig(thread_id="ask"))
    for _ in range(2):
        assert step.kind == "reply"
        step = s.resume("ask", "Please, I want to talk to a real person.")
    assert step.kind == "reply"
    step = s.resume("ask", "Transfer me to a human agent now.")  # the fourth ask
    assert step.kind == "tools", "policy allows the transfer at once, without asking again"
    (transfer,) = step.payload["calls"]
    assert transfer["tool"] == "transfer_to_human_agents"
    calls_to_model = len(llm.seen)
    step = s.resume("ask", [{"call_id": transfer["id"], "content": "Transfer successful"}])
    assert step.kind == "reply" and len(llm.seen) == calls_to_model


def test_breaker_open_on_a_needed_tool_escalates() -> None:
    err = json.dumps(
        {"code": "UPSTREAM", "message": "change_user_email is unavailable for now: too many "
         "recent failures", "retryable": False}
    )  # fmt: skip
    llm = ScriptedLLM(call(("change_user_email", {"user_id": "1", "new_email": "a@b.co"})))
    s = Session(deps(llm))
    step = s.start("change my email", SessionConfig(thread_id="brk"))
    step = s.resume(
        "brk",
        [{"call_id": step.payload["calls"][0]["id"], "content": err, "error": True,
          "unavailable": True}],
    )  # fmt: skip
    assert step.kind == "escalate" and step.payload["reason"] == "tool_trouble"


def test_approval_waiting_escalates_in_the_web_host() -> None:
    class Approve:
        def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
            return GateVerdict(call_id=c.id, rule_id="R7", verdict="approve", reason="irreversible")

    now = [1000.0]
    store = ApprovalStore(clock=lambda: now[0])
    llm = ScriptedLLM(
        call(("change_user_email", {"user_id": "1", "new_email": "a@b.co"})),
        say("I couldn't get that approved in time."),
    )
    rt = FakeRuntime()
    app = create_app(session=Session(deps(llm, gate=Approve())), runtime=rt, approvals=store)
    client = TestClient(app)
    r = client.post("/chat", json={"message": "change my email"}).json()
    assert r["status"] == "approval"
    assert app.state.expire_approvals(1200.0) == []
    now[0] = 1301.0
    assert app.state.expire_approvals(1301.0) == [r["thread_id"]]
    body = client.get(f"/events/{r['thread_id']}", params={"token": r["thread_token"]}).text
    assert "event: escalate" in body and "approval_waiting" in body
    assert not rt.calls, "the call never ran"

"""Core behaviour the M1 review asked for (I2, I4, I5, I6, I7, I8), with a scripted model."""

from __future__ import annotations

from typing import Any

from teller.core.limits import LimitReached, Limits, ModelFailure
from teller.core.session import Session
from teller.core.types import GateVerdict, SessionConfig, ToolCall
from teller.gate.context import GateContext
from teller.tools.errors import ErrorCode, ToolError

from .scripted import ScriptedLLM, call, deps, results, say

CREDIT = {
    "agent_tool_name": "apply_checking_account_credit_5829",
    "arguments": '{"account_id": "01", "amount": 25, "credit_type": "rebate_credit"}',
}


def cfg(thread: str = "t") -> SessionConfig:
    return SessionConfig(thread_id=thread)


def drive(s: Session, step: Any, thread: str = "t") -> Any:
    while step.kind == "tools":
        step = s.resume(thread, results(step.payload))
    return step


def test_timed_out_write_proposed_again_carries_the_same_key() -> None:
    """I4: the bank may have applied the first try; a re-proposal must replay it, not run again."""
    credit = call(("call_discoverable_agent_tool", CREDIT))
    llm = ScriptedLLM(credit, credit, say("Done."), credit, say("Done again."))
    s = Session(deps(llm))
    step = s.start("credit my rebate", cfg())
    first = {c["tool"]: c for c in step.payload["calls"]}["call_discoverable_agent_tool"]
    timeout = ToolError(ErrorCode.TIMEOUT, "no answer").to_json()
    wrapper = "call_discoverable_agent_tool"
    answers = [
        {
            "call_id": c["id"],
            "content": timeout if c["tool"] == wrapper else "Tool unlocked",
            "error": c["tool"] == wrapper,
            "unavailable": c["tool"] == wrapper,
        }
        for c in step.payload["calls"]
    ]
    step = s.resume("t", answers)
    again = step.payload["calls"][0]
    assert again["tool"] == wrapper
    assert again["idempotency_key"] == first["idempotency_key"], (
        "same call, outcome unknown: same key"
    )
    step = s.resume("t", results(step.payload))  # this time the outcome is known
    assert step.kind == "reply"
    step = s.resume("t", "do it once more")
    assert step.payload["calls"][0]["idempotency_key"] != first["idempotency_key"], (
        "a new, deliberate write"
    )


def test_identical_calls_are_counted_per_customer_turn() -> None:
    """I8: re-reading a record in later turns is allowed; the limit is about loops within a turn."""
    look = call(("get_user_information_by_id", {"user_id": "123"}))
    llm = ScriptedLLM(look, say("one"), look, say("two"), look, say("three"))
    s = Session(deps(llm))
    step = drive(s, s.start("turn 1", cfg()))
    for text in ("turn 2", "turn 3"):
        step = drive(s, s.resume("t", text))
    assert step.payload["text"] == "three"
    assert s.state("t")["usage"]["conv_calls"] == 3, "the third read in the third turn was sent"


def test_spend_cap_is_a_real_upper_bound() -> None:
    """I2: the client refuses a call that would pass what is left of the cap; the core escalates."""
    llm = ScriptedLLM(default=lambda _: call(("get_current_time", {}), cost=0.02))
    s = Session(
        deps(llm, limits=Limits.from_config(spend_per_conversation_usd=0.05, identical_calls=100))
    )
    step = drive(s, s.start("help", cfg()))
    assert step.kind == "escalate" and step.payload["reason"] == "spend_per_conversation_usd"
    assert s.state("t")["usage"]["cost_usd"] <= 0.05


def test_model_failure_escalates_instead_of_crashing() -> None:
    """I7: a model error (context window, provider down) ends in an escalation, with its cost."""

    def broken(_: Any) -> Any:
        raise ModelFailure("context window exceeded", cost_usd=0.003)

    s = Session(deps(ScriptedLLM(default=broken)))
    step = s.start("help", cfg())
    assert step.kind == "escalate" and step.payload["reason"] == "model_unavailable"
    assert s.state("t")["usage"]["cost_usd"] == 0.003


class Gate:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def check(self, c: ToolCall, ctx: GateContext) -> GateVerdict:
        self.seen.append(c.tool)
        return GateVerdict(call_id=c.id, rule_id="allow_all", verdict="allow")


def test_escalation_transfer_goes_through_the_gate_once_and_ends_the_conversation() -> None:
    """I5, I6: the transfer is a proposed call judged by check; after it the core stops calling the
    model, never transfers twice, and the call ID never repeats."""
    gate = Gate()
    llm = ScriptedLLM(default=lambda _: call(("get_current_time", {}), cost=0.02))
    signed: list[tuple[str, str | None]] = []
    d = deps(
        llm,
        gate=gate,
        limits=Limits.from_config(spend_per_conversation_usd=0.05, identical_calls=100),
    )
    d.signer = lambda c, customer: signed.append((c.tool, customer)) or f"tok-{c.id}"
    s = Session(d)
    step = drive(s, s.start("I need to dispute a charge", cfg()))
    assert step.kind == "escalate" and "transfer" in step.payload["message"]
    step = s.resume("t", "yes please transfer me")
    assert step.kind == "tools" and [c["tool"] for c in step.payload["calls"]] == [
        "transfer_to_human_agents"
    ]
    transfer = step.payload["calls"][0]
    assert gate.seen[-1] == "transfer_to_human_agents", "judged by the gate"
    assert transfer["gate_token"] == f"tok-{transfer['id']}" and transfer["idempotency_key"]
    summary = transfer["args"]["summary"]
    assert (
        "dispute a charge" in summary
        and "spending limit" in summary
        and "yes please" not in summary
    )
    calls_before = len(llm.seen)
    step = s.resume(
        "t",
        [
            {
                "call_id": transfer["id"],
                "content": "Transfer successful (reason: other).",
                "error": False,
            }
        ],
    )
    assert step.kind == "reply" and "transferred" in step.payload["text"]
    step = s.resume("t", "thanks, bye")
    assert step.kind == "reply" and len(llm.seen) == calls_before, (
        "no model call after the transfer"
    )
    assert ("transfer_to_human_agents", None) in signed


def test_tools_payload_carries_gate_token_and_customer() -> None:
    llm = ScriptedLLM(call(("get_current_time", {})), say("ok"))
    d = deps(llm)
    d.signer = lambda c, customer: f"tok:{c.tool}:{customer}"
    step = Session(d).start("time?", SessionConfig(thread_id="g", customer_id="123"))
    c = step.payload["calls"][0]
    assert c["gate_token"] == "tok:get_current_time:123" and c["customer_id"] == "123"


def test_limit_reached_from_the_client_escalates() -> None:
    def spent(_: Any) -> Any:
        raise LimitReached("spend_per_conversation_usd", "nothing left")

    step = Session(deps(ScriptedLLM(default=spent))).start("hi", cfg())
    assert step.kind == "escalate" and step.payload["reason"] == "spend_per_conversation_usd"

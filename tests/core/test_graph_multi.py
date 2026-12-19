"""The multi-agent graph (plan 06 task 2; WP 5.2): the single agent's scripted tests, run for the
multi pattern, plus the replan limit and the single agent staying selectable and unchanged."""

from __future__ import annotations

import hashlib
import inspect
import json
import re
from typing import Any

from teller.core import multi as multi_mod
from teller.core.session import Session
from teller.core.types import GateVerdict, SessionConfig, ToolCall
from teller.gate.context import GateContext
from teller.tools.errors import ErrorCode, ToolError

from .scripted import (
    RoleLLM,
    ScriptedLLM,
    accept,
    call,
    deps,
    multi_deps,
    planned,
    replan_verdict,
    respond,
    results,
    say,
)

USER = {"user_id": "123"}


def cfg(thread: str = "t1", **kw: Any) -> SessionConfig:
    return SessionConfig(thread_id=thread, pattern="multi", **kw)


def session(llm: Any, **kw: Any) -> Session:
    return Session(multi_deps(llm, **kw), pattern="multi")


def test_several_calls_in_one_turn() -> None:
    llm = RoleLLM(
        planner=[
            planned(("look up and check time", ["get_user_information_by_id", "get_current_time"])),
            respond("All set."),
        ],  # fmt: skip
        executor=[call(("get_user_information_by_id", USER), ("get_current_time", {}))],
        verifier=[accept()],
    )
    s = session(llm)
    step = s.start("Hi, I'm user 123", cfg())
    assert step.kind == "tools"
    assert [c["tool"] for c in step.payload["calls"]] == [
        "get_user_information_by_id",
        "get_current_time",
    ]
    assert all(c["idempotency_key"] and c["call_hash"] for c in step.payload["calls"])
    step = s.resume("t1", results(step.payload, {"get_current_time": "The current time is X."}))
    assert step.kind == "reply" and step.payload["text"] == "All set."
    assert step.payload["progress"]["done"] == 1 and step.payload["progress"]["total"] == 1
    assert "The current time is X." in llm.text_for("verifier"), "a short status line is a fact"
    assert llm.roles() == ["planner", "executor", "verifier", "planner"], "nothing to read"


def test_tool_error_reaches_planner_as_failed_result() -> None:
    llm = RoleLLM(
        planner=[planned(("change email", ["change_user_email"]))] * 2 + [respond("Sorry.")],
        executor=[
            call(("change_user_email", {"user_id": "nobody", "new_email": "a@b.example"})),
            call(("change_user_email", {"user_id": "123"})),  # invalid: never handed to the host
        ],
        verifier=[replan_verdict("the user was not found"), replan_verdict("invalid arguments")],
    )
    s = session(llm)
    step = s.start("change my email", cfg())
    bank_error = "Error: User with ID 'nobody' not found."
    step = s.resume(
        "t1", [{"call_id": step.payload["calls"][0]["id"], "content": bank_error, "error": True}]
    )
    assert step.kind == "reply", "the invalid call was not sent to the host"
    verifier_text = llm.text_for("verifier")
    assert "not found" in verifier_text and "new_email" in verifier_text
    assert "the user was not found" in llm.text_for("planner"), "feedback reaches the planner"


class ApproveWrites:
    def check(self, call: ToolCall, ctx: GateContext) -> GateVerdict:
        verdict = "approve" if call.subject == "change_user_email" else "allow"
        return GateVerdict(call_id=call.id, rule_id="R7", verdict=verdict, reason="irreversible")


def _approval_session(answer: Any) -> tuple[Session, RoleLLM, Any]:
    llm = RoleLLM(
        planner=[planned(("change email", ["change_user_email"]))],
        executor=[call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"}))],
        defaults={"planner": respond("Done."), "verifier": accept()},
    )
    s = session(llm, gate=ApproveWrites())
    step = s.start("change my email", cfg())
    assert step.kind == "approval"
    item = step.payload["items"][0]
    assert item["call"]["tool"] == "change_user_email" and item["rule"] == "R7"
    return s, llm, s.resume("t1", answer if not callable(answer) else answer(item))


def test_approval_yes_runs_call() -> None:
    _, _, step = _approval_session(lambda item: {item["approval_id"]: True})
    assert step.kind == "tools" and step.payload["calls"][0]["tool"] == "change_user_email"


def test_approval_no_blocks_call() -> None:
    _, llm, step = _approval_session(False)
    assert step.kind == "reply"
    assert "declined" in llm.text_for("verifier")


def test_two_sessions_do_not_mix() -> None:
    def planner_brain(messages: list[dict[str, Any]]) -> Any:
        text = messages[-1]["content"]
        if "user_id=" in text:
            uid = re.search(r"user_id=(\w+)", text).group(1)  # type: ignore[union-attr]
            return respond(f"Found: {uid}")
        return planned(("look up", ["get_user_information_by_id"]))

    def executor_brain(messages: list[dict[str, Any]]) -> Any:
        uid = re.search(r"I am user (\w+)", messages[-1]["content"]).group(1)  # type: ignore[union-attr]
        return call(("get_user_information_by_id", {"user_id": uid}))

    llm = RoleLLM(
        defaults={"planner": planner_brain, "executor": executor_brain, "verifier": accept()}
    )
    s = session(llm)
    a = s.start("I am user alice", cfg("A"))
    b = s.start("I am user bob", cfg("B"))
    assert a.payload["calls"][0]["args"] == {"user_id": "alice"}
    assert b.payload["calls"][0]["args"] == {"user_id": "bob"}

    def rec(uid: str) -> str:
        return f"Found 1 record(s) in 'users':\n\n1. Record ID: {uid}\n   user_id: {uid}\n"

    b2 = s.resume("B", results(b.payload, {"get_user_information_by_id": rec("bob")}))
    a2 = s.resume("A", results(a.payload, {"get_user_information_by_id": rec("alice")}))
    assert a2.payload["text"] == "Found: alice"
    assert b2.payload["text"] == "Found: bob"
    assert a.payload["calls"][0]["idempotency_key"] != b.payload["calls"][0]["idempotency_key"]


def test_reply_never_has_text_and_calls() -> None:
    llm = RoleLLM(
        planner=[planned(("time", ["get_current_time"])), respond("It is late.")],
        executor=[call(("get_current_time", {}), text="Let me check the time.")],
        verifier=[accept()],
    )
    s = session(llm)
    step = s.start("what time is it?", cfg())
    assert step.kind == "tools" and "text" not in step.payload
    step = s.resume("t1", results(step.payload))
    assert step.kind == "reply" and step.payload["text"] == "It is late."


def test_one_interrupt_per_node() -> None:
    multi_mod.build_multi(multi_deps(RoleLLM()))
    nodes = multi_mod.MULTI_NODES
    assert set(nodes) == {
        "plan", "propose", "check", "approve", "act", "read", "verify", "reply", "escalate",
    }  # fmt: skip
    model_nodes = {"plan": "planner", "propose": "executor", "read": "reader", "verify": "verifier"}
    for name, fn in nodes.items():
        src = inspect.getsource(fn)
        n = len(re.findall(r"\binterrupt\(", src))
        assert n <= 1, f"{name} has {n} interrupts"
        if name in model_nodes:
            assert n == 0, f"{name} mixes a model call and an interrupt"
            assert f"{model_nodes[name]}." in src
    for name in ("check", "approve", "act", "reply", "escalate"):
        src = inspect.getsource(nodes[name])
        assert not any(a in src for a in ("planner.", "executor.", "reader.", "verifier."))


def test_unlock_inserted_before_hidden_call() -> None:
    hidden = "get_bank_account_transactions_9173"
    llm = RoleLLM(
        planner=[planned(("show transactions", [hidden]))] * 2 + [respond("ok")],
        executor=[call((hidden, {"account_id": "01"})), call((hidden, {"account_id": "01"}))],
        verifier=[replan_verdict("show them again"), accept()],
        defaults={"reader": say('{"facts": []}')},
    )
    s = session(llm)
    step = s.start("show my transactions", cfg())
    tools = [c["tool"] for c in step.payload["calls"]]
    assert tools == ["unlock_discoverable_agent_tool", "call_discoverable_agent_tool"]
    wrapped = step.payload["calls"][1]["args"]
    assert wrapped["agent_tool_name"] == hidden and json.loads(wrapped["arguments"]) == {
        "account_id": "01"
    }
    executor_tools = [x["tools"] for x in llm.seen if x["role"] == "executor"][0]
    assert [t["function"]["name"] for t in executor_tools] == [hidden], "shown by its own name"
    step = s.resume("t1", results(step.payload))
    assert [c["tool"] for c in step.payload["calls"]] == ["call_discoverable_agent_tool"], (
        "unlocked once"
    )


def test_honest_notice_when_every_call_is_unavailable() -> None:
    llm = RoleLLM(
        planner=[planned(("change email", ["change_user_email"]))],
        executor=[call(("change_user_email", {"user_id": "123", "new_email": "n@example.com"}))],
    )
    s = session(llm)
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
    assert step.kind == "reply" and llm.roles() == ["planner", "executor"], "no more model calls"
    text = step.payload["text"].lower()
    assert "change_user_email" not in text and "couldn't" in text


def test_verifier_replan_then_escalate_after_two() -> None:
    n = [0]

    def searching(messages: list[dict[str, Any]]) -> Any:
        n[0] += 1  # a different query each time, so the identical-call limit doesn't apply
        return call(("search_policy", {"query": f"fees {n[0]}"}))

    llm = RoleLLM(
        defaults={
            "planner": planned(("find the fee rule", ["search_policy"])),
            "executor": searching,
            "reader": say('{"facts": []}'),
            "verifier": replan_verdict("not done"),
        }
    )
    s = session(llm)
    step = s.start("what are the fees?", cfg())
    for _ in range(3):
        assert step.kind == "tools"
        step = s.resume("t1", results(step.payload))
    assert step.kind == "escalate" and step.payload["reason"] == "replans_per_step"
    assert llm.roles().count("verifier") == 3, "two replans, the third asks to escalate"
    assert llm.roles().count("planner") == 3
    assert step.payload["plan"]["steps"], "the operator packet carries the plan"


def test_verifier_escalate_escalates() -> None:
    llm = RoleLLM(
        planner=[planned(("check time", ["get_current_time"]))],
        executor=[call(("get_current_time", {}))],
        verifier=[say(json.dumps({"outcome": "escalate", "score": 0.1, "reasons": ["odd"]}))],
    )
    s = session(llm)
    step = s.start("what time is it?", cfg())
    step = s.resume("t1", results(step.payload))
    assert step.kind == "escalate" and step.payload["reason"] == "verifier"


def test_executor_without_calls_replans() -> None:
    llm = RoleLLM(
        planner=[planned(("check time", ["get_current_time"])), respond("I can't tell.")],
        executor=[say("I won't call anything.")],
    )
    s = session(llm)
    step = s.start("what time is it?", cfg())
    assert step.kind == "reply" and step.payload["text"] == "I can't tell."
    assert "proposed no tool call" in llm.text_for("planner")


def test_planner_prose_becomes_the_reply() -> None:
    llm = RoleLLM(planner=[say("Hello! How can I help?")])
    step = session(llm).start("hi", cfg())
    assert step.kind == "reply" and step.payload["text"] == "Hello! How can I help?"


def test_model_failure_escalates() -> None:
    from teller.core.limits import ModelFailure

    def boom(messages: list[dict[str, Any]]) -> Any:
        raise ModelFailure("every model failed", cost_usd=0.002)

    step = session(RoleLLM(planner=[boom])).start("hi", cfg())
    assert step.kind == "escalate" and step.payload["reason"] == "model_unavailable"
    assert step.usage["cost_usd"] >= 0.002


def test_usage_is_counted_per_role() -> None:
    llm = RoleLLM(
        planner=[planned(("time", ["get_current_time"])), respond("Noon.")],
        executor=[call(("get_current_time", {}))],
        verifier=[accept()],
    )
    s = session(llm)
    step = s.start("time?", cfg())
    step = s.resume("t1", results(step.payload))
    by = step.usage["by_role"]
    assert by["planner"]["calls"] == 2 and by["executor"]["calls"] == 1
    assert step.usage["model_calls"] == 4
    assert abs(step.usage["cost_usd"] - 0.004) < 1e-9


# The request hashes of a fixed single-agent session as the M2 build sent them. The single agent
# must stay byte-identical: the M3 traffic recording replays it.
SINGLE_REQUESTS = "45abfbb4ea4c41b5f2458e0f23e3f5386da775a73ce04ecb180ff9712af8c3b2"


def single_request_hash() -> str:
    calls = [
        {"id": "c1", "name": "get_user_information_by_id", "arguments": USER},
        {"id": "c2", "name": "get_current_time", "arguments": {}},
    ]
    llm = ScriptedLLM(
        say("").model_copy(update={"text": None, "tool_calls": calls}), say("All set.")
    )
    s = Session(deps(llm))
    step = s.start("Hi, I'm user 123", SessionConfig(thread_id="t1"))
    step = s.resume("t1", results(step.payload, {"get_current_time": "The current time is X."}))
    body = json.dumps(
        [[x["role"], x["messages"], x["tools"]] for x in llm.seen], sort_keys=True
    ).encode()
    return hashlib.sha256(body).hexdigest()


def test_single_still_selectable() -> None:
    assert single_request_hash() == SINGLE_REQUESTS
    llm = RoleLLM(planner=[respond("Hello from the planner.")])
    assert session(llm).start("hi", cfg("m")).payload["text"] == "Hello from the planner."

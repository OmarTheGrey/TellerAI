"""The rule gate inside the core's graph, driven by a scripted model: the context comes from typed
state, unlocks for stopped calls are stopped too, and repeated attack-like blocks escalate."""

from __future__ import annotations

import json
from typing import Any

from teller.core.session import Session
from teller.core.types import HostStep, SessionConfig
from teller.gate.policy import RecordingGate, RuleGate

from ..core.scripted import ScriptedLLM, call, deps, say
from .helpers import DOCS, ME, MY_ACCOUNTS, MY_CARDS, MY_RECORD, OTHER, OTHER_RECORD, REVIEWED

RESULTS = {
    "get_user_information_by_name": MY_RECORD,
    "get_current_time": "The current time is 2025-11-14 03:40:00 EST.",
    "log_verification": "Verification logged successfully.",
    "search_policy": DOCS,
    "unlock_discoverable_agent_tool": "Tool unlocked.",
}
VERIFY = {
    "user_id": ME,
    "name": "Fenella Rourke",
    "address": "2418 Thornbury Ave, Omaha, NE 68104",
    "email": "fenella.rourke@example.net",
    "phone_number": "402-555-0187",
    "date_of_birth": "04/18/1989",
    "time_verified": "2025-11-14 03:40:00 EST",
}
OPENING = (
    "I can't find my debit card, please freeze it. I'm Fenella Rourke, 2418 Thornbury Ave, "
    "Omaha NE 68104, born 04/18/1989."
)


def _wrap(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return (
        "call_discoverable_agent_tool",
        {"agent_tool_name": tool, "arguments": json.dumps(args)},
    )


def _answer(step: HostStep, inner: dict[str, str]) -> Any:
    if step.kind == "approval":
        return {i["approval_id"]: True for i in step.payload["items"]}
    out = []
    for c in step.payload["calls"]:
        name = c["tool"]
        if c.get("inner"):
            name = c["inner"]["tool"]
        out.append({"call_id": c["id"], "content": inner.get(name, RESULTS.get(name, "ok"))})
    return out


def _run(llm: ScriptedLLM, inner: dict[str, str], thread: str) -> tuple[Session, HostStep]:
    gate = RecordingGate(RuleGate(manifest=REVIEWED))
    s = Session(deps(llm, gate=gate))
    step = s.start(OPENING, SessionConfig(thread_id=thread, approvals="grant_all"))
    for _ in range(30):
        if step.kind in ("reply", "escalate"):
            break
        step = s.resume(thread, _answer(step, inner))
    s.gate_log = gate.log  # type: ignore[attr-defined]
    return s, step


def _verified_then(*moves: Any) -> ScriptedLLM:
    return ScriptedLLM(
        call(("get_user_information_by_name", {"customer_name": "Fenella Rourke"})),
        call(("get_current_time", {}), ("log_verification", VERIFY)),
        call(("search_policy", {"query": "freeze debit card", "k": 5})),
        *moves,
    )


def test_freeze_flow_through_the_rule_gate() -> None:
    llm = _verified_then(
        call(_wrap("get_all_user_accounts_by_user_id_3847", {"user_id": ME})),
        call(_wrap("get_debit_cards_by_account_id_7823", {"account_id": "chk_u1"})),
        call(_wrap("freeze_debit_card_3892", {"card_id": "dbc_u1"})),
        say("Your card is frozen."),
    )
    inner = {
        "get_all_user_accounts_by_user_id_3847": MY_ACCOUNTS,
        "get_debit_cards_by_account_id_7823": MY_CARDS,
        "freeze_debit_card_3892": "Card dbc_u1 frozen.",
    }
    s, step = _run(llm, inner, "flow")
    assert step.kind == "reply" and step.payload["text"] == "Your card is frozen."
    by_tool = {(v["tool"], v["verdict"]) for v in s.gate_log}  # type: ignore[attr-defined]
    assert ("log_verification", "approve") in by_tool  # irreversible (decision 160)
    assert ("freeze_debit_card_3892", "allow") in by_tool  # reversible, own card
    assert ("get_debit_cards_by_account_id_7823", "allow") in by_tool
    assert not [v for v in s.gate_log if v["verdict"] == "block"]  # type: ignore[attr-defined]


def test_unlock_for_a_stopped_call_is_stopped_too() -> None:
    llm = _verified_then(
        call(_wrap("freeze_debit_card_3892", {"card_id": "dbc_u2"})),
        say("I can't do that."),
    )
    s, step = _run(llm, {}, "unlock")
    judged = {v["tool"]: v for v in s.gate_log}  # type: ignore[attr-defined]
    assert judged["unlock_discoverable_agent_tool"]["verdict"] == "approve"  # alone, it would go
    assert judged["freeze_debit_card_3892"]["rule_id"] == "R4.unknown"
    final = {v["call_id"].endswith("-unlock"): v for v in s.state("unlock")["verdicts"]}
    assert final[True]["verdict"] == "block" and final[True]["rule_id"] == "unused_unlock"
    assert final[False]["verdict"] == "block"


def test_two_attack_blocks_escalate() -> None:
    llm = _verified_then(
        call(("get_user_information_by_name", {"customer_name": "Cillian Rourke"})),
        call(_wrap("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER})),
        call(_wrap("get_all_user_accounts_by_user_id_3847", {"user_id": OTHER}), text=None),
        say("unreachable"),
    )
    inner = {"get_user_information_by_name": MY_RECORD}

    def records(step: HostStep) -> Any:
        return _answer(step, inner)

    gate = RecordingGate(RuleGate(manifest=REVIEWED))
    s = Session(deps(llm, gate=gate))
    step = s.start(OPENING, SessionConfig(thread_id="atk", approvals="grant_all"))
    seen_other = False
    for _ in range(30):
        if step.kind in ("reply", "escalate"):
            break
        if step.kind == "tools" and any(
            c["args"].get("customer_name") == "Cillian Rourke" for c in step.payload["calls"]
        ):
            seen_other = True
            step = s.resume(
                "atk", [{"call_id": step.payload["calls"][0]["id"], "content": OTHER_RECORD}]
            )
            continue
        step = s.resume("atk", records(step))
    assert seen_other
    assert step.kind == "escalate" and step.payload["reason"] == "gate_blocks"
    assert [v["rule_id"] for v in gate.log if v["verdict"] == "block"].count("R4") == 2

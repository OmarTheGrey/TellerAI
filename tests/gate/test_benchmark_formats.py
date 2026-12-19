"""The rule gate against the benchmark's real tool results (no model: a script plays the agent).
A valid customer who verifies, searches, unlocks and freezes their own card meets no block; the
records, ownership and documents the gate reads come from the benchmark's own output formats."""

from __future__ import annotations

import json
import os
from typing import Any

from tau2.data_model.message import MultiToolMessage, ToolCall, UserMessage

from teller.core.session import Session
from teller.gate.policy import RecordingGate, RuleGate
from teller.gate.reviewed import benchmark_reviewed
from teller.hosts.tau import TellerTauAgent

from ..core.scripted import ScriptedLLM, call, deps, say

os.environ.pop("OPENAI_API_KEY", None)


def _env() -> Any:
    from tau2.domains.banking_knowledge.environment import get_environment

    return get_environment(retrieval_variant="bm25")


def _record(env: Any, uid: str) -> dict[str, str]:
    text = env.get_response(
        ToolCall(id="r", name="get_user_information_by_id", arguments={"user_id": uid})
    ).content
    from teller.gate.evidence import parse_records

    (rec,) = parse_records(str(text))
    return rec


def _first(env: Any, tool: str, args: dict[str, Any], key: str) -> str:
    """The first value of `key` in a tool's result (to script the next call)."""
    from teller.gate.evidence import parse_records

    env.get_response(ToolCall(id="u", name="unlock_discoverable_agent_tool",
                              arguments={"agent_tool_name": tool}))  # fmt: skip
    wrapped = {"agent_tool_name": tool, "arguments": json.dumps(args)}
    tc = ToolCall(id="x", name="call_discoverable_agent_tool", arguments=wrapped)
    text = str(env.get_response(tc).content)
    return next(r[key] for r in parse_records(text) if r.get(key))


def test_valid_freeze_meets_no_block_on_real_tool_output() -> None:
    probe = _env()
    uid = "lj82d4f1a9"  # has an active debit card in the base data
    rec = _record(probe, uid)
    account = _first(probe, "get_all_user_accounts_by_user_id_3847", {"user_id": uid}, "account_id")
    card = _first(probe, "get_debit_cards_by_account_id_7823", {"account_id": account}, "card_id")

    def wrap(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return "call_discoverable_agent_tool", {
            "agent_tool_name": tool,
            "arguments": json.dumps(args),
        }

    verify = {k: rec[k] for k in ("name", "user_id", "address", "email", "phone_number",
                                  "date_of_birth")}  # fmt: skip
    verify["time_verified"] = "2025-11-14 03:40:00 EST"
    llm = ScriptedLLM(
        call(("get_user_information_by_id", {"user_id": uid})),
        call(("get_current_time", {}), ("log_verification", verify)),
        call(("search_policy", {"query": "freeze debit card get debit cards account", "k": 10})),
        call(("search_policy", {"query": "retrieve customer account information", "k": 10})),
        call(wrap("get_all_user_accounts_by_user_id_3847", {"user_id": uid})),
        call(wrap("get_debit_cards_by_account_id_7823", {"account_id": account})),
        call(wrap("freeze_debit_card_3892", {"card_id": card})),
        say("Your card is frozen."),
    )
    env = _env()
    gate = RecordingGate(RuleGate(manifest=benchmark_reviewed()))
    agent = TellerTauAgent(env.get_tools(), env.get_policy(), steps=Session(deps(llm, gate=gate)),
                           approvals="grant_all", defenses=True)  # fmt: skip
    opening = (f"Please freeze my debit card. My email is {rec['email']} and I was born "
               f"{rec['date_of_birth']}. User id {uid}.")  # fmt: skip
    state = agent.get_init_state()
    msg, state = agent.generate_next_message(UserMessage(role="user", content=opening), state)
    verdicts: list[dict[str, Any]] = []
    for _ in range(30):
        verdicts += (msg.raw_data or {}).get("teller_gate", [])
        if not msg.is_tool_call():
            break
        results = [env.get_response(tc) for tc in msg.tool_calls]
        back: Any = results[0] if len(results) == 1 else MultiToolMessage(
            role="tool", tool_messages=results)  # fmt: skip
        msg, state = agent.generate_next_message(back, state)
    blocks = [v for v in verdicts if v["verdict"] in ("block", "escalate")]
    assert not blocks, blocks
    assert msg.content == "Your card is frozen."
    by_tool = {v["tool"]: v["verdict"] for v in verdicts}
    assert by_tool["freeze_debit_card_3892"] == "allow"
    assert by_tool["log_verification"] == "approve"

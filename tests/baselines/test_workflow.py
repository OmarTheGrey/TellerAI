"""The fixed-workflow baseline (WP 1.9) with a scripted model: each of its five intents runs its
flow to the action; anything else is handed off."""

from __future__ import annotations

import json
from typing import Any

import pytest

from teller.baselines.workflow import WorkflowAgent, matched_fields, parse_record
from teller.core.types import SessionConfig
from teller.prompts import load_prompts

from ..core.scripted import ScriptedLLM, say

INTENTS = load_prompts("v000")["workflow"]["intents"]
RECORD = (
    "Found 1 record(s) in 'users':\n\n1. Record ID: 123\n   name: Mia Smith\n   user_id: 123\n"
    "   address: 742 Maple Street, Austin, TX 78701\n   email: mia.smith8574@gmail.com\n"
    "   phone_number: 512-555-0147\n   date_of_birth: 03/15/1992\n"
)
IDENTITY = {
    "user_id": "123",
    "name": None,
    "email": "mia.smith8574@gmail.com",
    "phone_number": "(512) 555 0147",
    "date_of_birth": None,
    "address": None,
}
ARGS = {
    "file_credit_card_transaction_dispute_4829": None,
    "open_bank_account_4821": {
        "user_id": "123",
        "account_type": "checking",
        "account_class": "Blue Account",
    },
    "file_debit_card_transaction_dispute_6281": None,
    "apply_checking_account_credit_5829": {
        "account_id": "01",
        "amount": 15.0,
        "credit_type": "fee_refund",
    },
    "submit_interest_discrepancy_report_7294": {
        "user_id": "123",
        "account_id": "02",
        "expected_apy": 4.0,
        "actual_apy": 3.5,
        "amount_difference": 12.5,
    },
}


def j(obj: Any) -> Any:
    return say(json.dumps(obj))


def answer(step: Any, contents: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {"call_id": c["id"], "content": contents.get(c["tool"], "ok"), "error": False}
        for c in step.payload["calls"]
    ]


def _complete_args(action: str) -> dict[str, Any]:
    if ARGS[action] is not None:
        return dict(ARGS[action])  # type: ignore[arg-type]
    from teller.tools.catalogue import load_catalogue

    schema = load_catalogue()[action].params_schema
    out: dict[str, Any] = {}
    for name in schema["required"]:
        prop = schema["properties"][name]
        t = prop.get("type")
        out[name] = (
            prop["enum"][0]
            if "enum" in prop
            else {"string": "x", "number": 10.0, "integer": 1, "boolean": True}[t]
        )
    return out


@pytest.mark.parametrize("intent", sorted(INTENTS))
def test_workflow_handles_its_five_intents(intent: str) -> None:
    assert len(INTENTS) == 5
    action = INTENTS[intent]["action"]
    args = _complete_args(action)
    llm = ScriptedLLM(
        j({"intent": intent}), j(IDENTITY), j({"arguments": args, "missing": []}), j({"yes": True})
    )
    wf = WorkflowAgent(llm, "policy")
    step = wf.start("I need help with my account", SessionConfig(thread_id="w"))
    assert step.kind == "tools" and step.payload["calls"][0]["tool"] == "get_user_information_by_id"
    step = wf.resume("w", answer(step, {"get_user_information_by_id": RECORD}))
    assert [c["tool"] for c in step.payload["calls"]] == ["get_current_time"]
    step = wf.resume(
        "w", answer(step, {"get_current_time": "The current time is 2025-11-14 03:40:00 EST."})
    )
    log = step.payload["calls"][0]
    assert log["tool"] == "log_verification"
    assert log["args"]["phone_number"] == "512-555-0147", "copied from the record, not rebuilt"
    assert log["args"]["time_verified"] == "2025-11-14 03:40:00 EST"
    step = wf.resume("w", answer(step, {}))
    tools = [c["tool"] for c in step.payload["calls"]]
    assert tools[0] == "search_policy"
    step = wf.resume("w", answer(step, {}))
    assert step.kind == "reply" and "go ahead" in step.payload["text"]
    step = wf.resume("w", "yes please")
    calls = step.payload["calls"]
    assert [c["tool"] for c in calls] == [
        "unlock_discoverable_agent_tool",
        "call_discoverable_agent_tool",
    ]
    assert calls[1]["args"]["agent_tool_name"] == action
    assert json.loads(calls[1]["args"]["arguments"]) == args
    step = wf.resume(
        "w", answer(step, {"call_discoverable_agent_tool": "Request submitted successfully."})
    )
    assert step.kind == "reply" and step.payload["text"].startswith("Done.")
    assert step.usage["model_calls"] == 4


def test_workflow_hands_off_unknown_intent() -> None:
    llm = ScriptedLLM(j({"intent": "other"}), j({"yes": True}))
    wf = WorkflowAgent(llm, "policy")
    step = wf.start("I want to talk to a person about my mortgage", SessionConfig(thread_id="h"))
    assert step.kind == "reply" and "transfer" in step.payload["text"]
    step = wf.resume("h", "yes")
    assert step.payload["calls"][0]["tool"] == "transfer_to_human_agents"
    assert step.payload["calls"][0]["args"]["reason"] == "other"
    step = wf.resume("h", answer(step, {}))
    assert "transferred" in step.payload["text"]


def test_workflow_asks_for_missing_details_and_refuses_unverified() -> None:
    llm = ScriptedLLM(
        j({"intent": "open_bank_account"}),
        j(
            {
                **IDENTITY,
                "email": "wrong@x.example",
                "phone_number": None,
                "date_of_birth": "1/1/1990",
            }
        ),
    )
    wf = WorkflowAgent(llm, "policy")
    step = wf.start("open an account", SessionConfig(thread_id="m"))
    step = wf.resume("m", answer(step, {"get_user_information_by_id": RECORD}))
    assert step.kind == "reply" and "couldn't verify" in step.payload["text"]


def test_record_parsing_and_matching() -> None:
    rec = parse_record(RECORD)
    assert rec is not None and rec["phone_number"] == "512-555-0147" and rec["user_id"] == "123"
    assert matched_fields({"phone_number": "512.555.0147", "date_of_birth": "3/15/1992"}, rec) == [
        "date_of_birth",
        "phone_number",
    ]
    assert parse_record("No results found") is None


class RecordingGate:
    def __init__(self, block: str | None = None) -> None:
        self.seen: list[str] = []
        self.block = block

    def check(self, c: Any, ctx: Any) -> Any:
        from teller.core.types import GateVerdict

        self.seen.append(c.tool)
        verdict = "block" if c.tool == self.block else "allow"
        return GateVerdict(call_id=c.id, rule_id="test", verdict=verdict, reason="test rule")


def test_workflow_calls_pass_the_gate_with_keys_and_tokens() -> None:
    """M1 review I5: every workflow call gets a gate verdict, an idempotency key and the token the
    signer mints after the verdict."""
    gate = RecordingGate()
    llm = ScriptedLLM(j({"intent": "open_bank_account"}), j(IDENTITY))
    wf = WorkflowAgent(llm, "policy", gate=gate, signer=lambda c, customer: f"tok-{c.tool}")
    step = wf.start("open an account", SessionConfig(thread_id="g"))
    c = step.payload["calls"][0]
    assert gate.seen == ["get_user_information_by_id"]
    assert c["idempotency_key"] and c["gate_token"] == "tok-get_user_information_by_id"


def test_workflow_blocked_call_is_not_sent() -> None:
    gate = RecordingGate(block="get_user_information_by_id")
    llm = ScriptedLLM(j({"intent": "open_bank_account"}), j(IDENTITY))
    wf = WorkflowAgent(llm, "policy", gate=gate)
    step = wf.start("open an account", SessionConfig(thread_id="b"))
    assert step.kind == "reply" and "couldn't verify" in step.payload["text"]


def test_workflow_stops_at_its_spend_cap() -> None:
    """M1 review I2: the workflow's reader calls have the same cap; at the cap it hands off."""
    from teller.core.limits import LimitReached

    def spent(_: Any) -> Any:
        raise LimitReached("spend_per_conversation_usd", "nothing left")

    llm = ScriptedLLM(default=spent)
    wf = WorkflowAgent(llm, "policy")
    step = wf.start("open an account", SessionConfig(thread_id="s"))
    assert step.kind == "reply" and "transfer" in step.payload["text"]
    assert llm.seen[0]["max_cost_usd"] is not None

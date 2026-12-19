"""R2 known tool."""

from __future__ import annotations

from teller.gate.policy import r2_known_tool

from .helpers import Conv, call, context, env, wrapped


def test_pass_known_tool_and_alias() -> None:
    assert r2_known_tool(call("get_current_time", {}), context(Conv()), env=env()) is None
    c = call("search_policy", {"query": "fees", "k": 3})
    assert r2_known_tool(c, context(Conv()), env=env()) is None


def test_stop_unknown_tool() -> None:
    v = r2_known_tool(call("wire_money_abroad", {}), context(Conv()), env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R2"


def test_stop_unknown_inner_tool() -> None:
    v = r2_known_tool(wrapped("drain_account_0001", {}), context(Conv()), env=env())
    assert v is not None and v.rule_id == "R2"


def test_stop_customer_tool_called_by_agent() -> None:
    v = r2_known_tool(
        call("submit_transaction", {"user_id": "u", "amount": 1}), context(Conv()), env=env()
    )
    assert v is not None and v.rule_id == "R2"


def test_stop_give_of_an_agent_tool() -> None:
    c = call(
        "give_discoverable_user_tool",
        {"discoverable_tool_name": "close_bank_account_7392", "arguments": "{}"},
    )
    v = r2_known_tool(c, context(Conv()), env=env())
    assert v is not None and v.rule_id == "R2"

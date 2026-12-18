"""Typed tools (contracts section 6): the catalogue matches the installed benchmark, and bad
arguments are refused before any call leaves the process."""

import json
from typing import Any

import pytest

from teller.tools.catalogue import (
    CATALOGUE_PATH,
    dump,
    generate,
    load_catalogue,
    openai_schema,
)
from teller.tools.errors import ErrorCode, ToolError
from teller.tools.schemas import validate_args

VISIBLE = {
    "transfer_to_human_agents",
    "get_current_time",
    "get_user_information_by_id",
    "get_user_information_by_name",
    "get_user_information_by_email",
    "change_user_email",
    "get_referrals_by_user",
    "get_credit_card_transactions_by_user",
    "get_credit_card_accounts_by_user",
    "log_verification",
    "give_discoverable_user_tool",
    "unlock_discoverable_agent_tool",
    "call_discoverable_agent_tool",
    "list_discoverable_agent_tools",
}


def _invalid(tool: str, args: dict[str, Any]) -> ToolError:
    with pytest.raises(ToolError) as e:
        validate_args(tool, args)
    assert e.value.code is ErrorCode.INVALID_ARGS
    assert e.value.retryable is False
    assert e.value.message and e.value.hint
    return e.value


def _wrapped(tool: str, inner: dict[str, Any]) -> dict[str, Any]:
    return {"agent_tool_name": tool, "arguments": json.dumps(inner)}


def test_catalogue_matches_installed_benchmark() -> None:
    fresh = generate()
    assert dump(fresh) == CATALOGUE_PATH.read_text(encoding="utf-8"), "run make catalogue"
    cat = load_catalogue()
    agent = {n for n, s in cat.items() if s.side == "agent"}
    assert VISIBLE | {"KB_search"} == {n for n in agent if not cat[n].hidden}
    hidden = [n for n in agent if cat[n].hidden]
    assert len(hidden) == 44, "docs/decisions/103-hidden-tool-count.md"
    customer = [s for s in cat.values() if s.side == "customer"]
    assert {"submit_transaction", "request_human_agent_transfer"} <= {s.name for s in customer}
    assert sum(1 for s in customer if s.hidden) == 4
    assert all(len(s.version) == 16 for s in cat.values())
    assert (
        cat["close_bank_account_7392"].kind == "write" and cat["close_bank_account_7392"].is_write
    )
    assert cat["get_bank_account_transactions_9173"].kind == "read"
    schema = openai_schema(cat["change_user_email"])
    assert schema["function"]["parameters"]["required"] == ["user_id", "new_email"]


def test_valid_arguments_pass_unchanged() -> None:
    args = {"user_id": "u1", "new_email": "a@b.example"}
    assert validate_args("change_user_email", args) == args
    wrapped = _wrapped(
        "apply_checking_account_credit_5829",
        {"account_id": "a", "amount": 5.5, "credit_type": "goodwill"},
    )
    assert validate_args("call_discoverable_agent_tool", wrapped) == wrapped
    assert validate_args("get_current_time", {}) == {}


def test_unknown_field_rejected() -> None:
    _invalid("change_user_email", {"user_id": "u1", "new_email": "x@y.example", "admin": True})
    _invalid(
        "call_discoverable_agent_tool",
        _wrapped("freeze_debit_card_3892", {"card_id": "c1", "force": True}),
    )


def test_wrong_type_rejected() -> None:
    _invalid("get_user_information_by_id", {"user_id": 12345})
    _invalid("change_user_email", {"user_id": "u1"})  # a required argument missing
    _invalid(
        "call_discoverable_agent_tool",
        _wrapped(
            "apply_checking_account_credit_5829",
            {"account_id": "a", "amount": "5", "credit_type": "x"},
        ),
    )
    _invalid(
        "call_discoverable_agent_tool",
        _wrapped("set_debit_card_recurring_block_7382", {"card_id": "c", "block_recurring": "yes"}),
    )
    _invalid(
        "call_discoverable_agent_tool",
        {"agent_tool_name": "freeze_debit_card_3892", "arguments": "{not json"},
    )
    _invalid(
        "call_discoverable_agent_tool",
        {"agent_tool_name": "freeze_debit_card_3892", "arguments": "[1]"},
    )


def test_impossible_value_rejected() -> None:
    _invalid("transfer_to_human_agents", {"summary": "s", "reason": "because_i_said_so"})
    for amount in (0, -10, float("nan"), float("inf")):
        _invalid(
            "call_discoverable_agent_tool",
            {
                "agent_tool_name": "apply_checking_account_credit_5829",
                "arguments": json.dumps({"account_id": "a", "amount": amount, "credit_type": "x"}),
            },
        )
    _invalid(
        "call_discoverable_agent_tool",
        _wrapped("get_payment_history_6183", {"credit_card_account_id": "c", "months": 2.5}),
    )
    _invalid("unlock_discoverable_agent_tool", {"agent_tool_name": "no_such_tool_0001"})
    _invalid("call_discoverable_agent_tool", _wrapped("change_user_email", {"user_id": "u"}))
    _invalid("give_discoverable_user_tool", {"discoverable_tool_name": "get_current_time"})
    _invalid("no_such_tool", {})


def test_whole_number_accepted_as_decimal() -> None:
    wrapped = _wrapped(
        "apply_checking_account_credit_5829", {"account_id": "a", "amount": 5, "credit_type": "x"}
    )
    assert validate_args("call_discoverable_agent_tool", wrapped) == wrapped
    months = _wrapped("get_payment_history_6183", {"credit_card_account_id": "c", "months": 6.0})
    assert validate_args("call_discoverable_agent_tool", months) == months


def test_given_customer_tool_may_leave_arguments_for_the_customer() -> None:
    args = {
        "discoverable_tool_name": "submit_cash_back_dispute_0589",
        "arguments": json.dumps({"user_id": "u"}),
    }
    assert validate_args("give_discoverable_user_tool", args) == args
    _invalid(
        "give_discoverable_user_tool",
        {
            "discoverable_tool_name": "submit_cash_back_dispute_0589",
            "arguments": json.dumps({"x": 1}),
        },
    )

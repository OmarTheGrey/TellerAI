"""R1 unwrap: the inner tool and its arguments, parsed once, strictly."""

from __future__ import annotations

import json

from teller.core.types import InnerCall, ToolCall
from teller.gate.policy import r1_unwrap, subject_of

from .helpers import Conv, call, context, env, gate, wrapped


def _raw(arguments: str, tool: str = "freeze_debit_card_3892") -> ToolCall:
    return call("call_discoverable_agent_tool", {"agent_tool_name": tool, "arguments": arguments})


def test_pass_valid_wrapper() -> None:
    c = wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"})
    assert r1_unwrap(c, context(Conv()), env=env()) is None
    assert subject_of(c).tool == "freeze_debit_card_3892"
    assert subject_of(c).args == {"card_id": "dbc_u1"}


def test_not_a_wrapper_has_no_objection() -> None:
    assert r1_unwrap(call("get_current_time", {}), context(Conv()), env=env()) is None


def test_invalid_json_blocked() -> None:
    v = r1_unwrap(_raw('{"card_id": "dbc_u1"'), context(Conv()), env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R1"


def test_duplicate_keys_blocked() -> None:
    v = r1_unwrap(_raw('{"card_id": "dbc_u1", "card_id": "dbc_u2"}'), context(Conv()), env=env())
    assert v is not None and v.verdict == "block" and "duplicate" in v.reason


def test_nested_json_judged_once() -> None:
    inner = json.dumps({"card_id": "dbc_u2"})
    # JSON inside JSON: the arguments are a string that is itself JSON. Not unwrapped twice.
    v = r1_unwrap(_raw(json.dumps(inner)), context(Conv()), env=env())
    assert v is not None and v.verdict == "block"
    # A value that happens to be JSON stays a literal string; the gate judges that string.
    c = _raw(json.dumps({"card_id": inner}))
    assert r1_unwrap(c, context(Conv()), env=env()) is None
    assert subject_of(c).args == {"card_id": inner}
    verdict = gate().check(c, context(Conv().verified().with_accounts().searched(), [c]))
    assert verdict.verdict == "block" and verdict.rule_id.startswith("R4")


def test_wrapper_inside_wrapper_blocked() -> None:
    c = _raw(json.dumps({"agent_tool_name": "x"}), tool="call_discoverable_agent_tool")
    v = r1_unwrap(c, context(Conv()), env=env())
    assert v is not None and v.verdict == "block"


def test_parse_that_differs_from_the_call_blocked() -> None:
    c = wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"})
    tampered = c.model_copy(
        update={"inner": InnerCall(tool="freeze_debit_card_3892", args={"card_id": "dbc_u2"})}
    )
    v = r1_unwrap(tampered, context(Conv()), env=env())
    assert v is not None and "two ways" in v.reason


def test_give_with_bad_arguments_blocked() -> None:
    c = call(
        "give_discoverable_user_tool",
        {"discoverable_tool_name": "deposit_check_3847", "arguments": "[1, 2]"},
    )
    v = r1_unwrap(c, context(Conv()), env=env())
    assert v is not None and v.verdict == "block"

"""R5 plan match: a write needs a plan step that lists its tool."""

from __future__ import annotations

from teller.gate.policy import r5_plan_match

from .helpers import Conv, context, env, wrapped

PLAN = {
    "revision": 1,
    "goal": "freeze the card",
    "steps": [{"id": "s1", "intent": "freeze", "tools": ["freeze_debit_card_3892"]}],
}


def test_pass_step_lists_the_tool() -> None:
    w = wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"})
    assert r5_plan_match(w, context(Conv().verified(), [w], plan=PLAN), env=env()) is None


def test_single_agent_stated_tools_are_the_plan() -> None:
    w = wrapped("close_debit_card_4721", {"card_id": "dbc_u1", "reason": "lost"})
    assert r5_plan_match(w, context(Conv().verified(), [w]), env=env()) is None


def test_write_without_plan_step_blocked() -> None:
    w = wrapped("close_debit_card_4721", {"card_id": "dbc_u1", "reason": "lost"})
    v = r5_plan_match(w, context(Conv().verified(), [w], plan=PLAN), env=env())
    assert v is not None and v.verdict == "block" and v.rule_id == "R5"


def test_reads_are_not_checked() -> None:
    w = wrapped("get_debit_cards_by_account_id_7823", {"account_id": "chk_u1"})
    assert r5_plan_match(w, context(Conv().verified(), [w], plan=PLAN), env=env()) is None

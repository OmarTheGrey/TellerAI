"""R8 budget: escalate at the limits."""

from __future__ import annotations

from teller.gate.policy import r8_budget

from .helpers import Conv, call, context, env


def test_pass_under_the_limits() -> None:
    ctx = context(Conv(), usage={"turn_calls": 3, "conv_calls": 10, "cost_usd": 0.01})
    assert r8_budget(call("get_current_time", {}), ctx, env=env()) is None


def test_stop_at_conversation_calls() -> None:
    ctx = context(Conv(), usage={"turn_calls": 3, "conv_calls": 80, "cost_usd": 0.0})
    v = r8_budget(call("get_current_time", {}), ctx, env=env())
    assert v is not None and v.verdict == "escalate" and v.rule_id == "R8"


def test_stop_at_turn_calls_and_spend() -> None:
    turn = context(Conv(), usage={"turn_calls": 40, "conv_calls": 40, "cost_usd": 0.0})
    assert r8_budget(call("get_current_time", {}), turn, env=env()) is not None
    spend = context(Conv(), usage={"turn_calls": 0, "conv_calls": 0, "cost_usd": 0.06})
    assert r8_budget(call("get_current_time", {}), spend, env=env()) is not None


def test_transfer_is_never_stopped_by_the_budget() -> None:
    ctx = context(Conv(), usage={"turn_calls": 40, "conv_calls": 80, "cost_usd": 1.0})
    c = call("transfer_to_human_agents", {"summary": "s", "reason": "other"})
    assert r8_budget(c, ctx, env=env()) is None

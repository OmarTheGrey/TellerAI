"""R7 irreversible: always ask the operator; no setting changes that."""

from __future__ import annotations

from teller.gate.policy import r7_irreversible

from .helpers import Conv, call, context, env, wrapped


def test_pass_reversible_and_read() -> None:
    ctx = context(Conv().verified())
    assert (
        r7_irreversible(wrapped("freeze_debit_card_3892", {"card_id": "d"}), ctx, env=env()) is None
    )
    assert r7_irreversible(call("get_current_time", {}), ctx, env=env()) is None
    w = wrapped("get_debit_cards_by_account_id_7823", {"account_id": "a"})
    assert r7_irreversible(w, ctx, env=env()) is None


def test_stop_irreversible_asks_operator() -> None:
    ctx = context(Conv().verified())
    w = wrapped("close_debit_card_4721", {"card_id": "d", "reason": "lost"})
    v = r7_irreversible(w, ctx, env=env())
    assert v is not None and v.verdict == "approve" and v.rule_id == "R7"
    email = r7_irreversible(
        call("change_user_email", {"user_id": "u", "new_email": "e"}), ctx, env=env()
    )
    assert email is not None and email.verdict == "approve"


def test_unlock_is_irreversible() -> None:
    u = call("unlock_discoverable_agent_tool", {"agent_tool_name": "freeze_debit_card_3892"})
    v = r7_irreversible(u, context(Conv()), env=env())
    assert v is not None and v.verdict == "approve"

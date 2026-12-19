"""The order of evaluation, accumulation of approvals, and purity (contracts section 7)."""

from __future__ import annotations

import socket
import time

import pytest

from teller.gate import policy
from teller.gate.policy import ORDER, RuleGate

from .helpers import DOCS, Conv, call, context, gate, wrapped


def test_order_is_the_contracts() -> None:
    assert [f.__name__.split("_")[0] for f in ORDER] == [
        "r1", "r2", "r8", "r3", "r4", "r9", "r5", "r6", "r7",
    ]  # fmt: skip


def test_first_block_ends_evaluation(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    for name in ("r4_same_customer", "r9_reviewed_policy", "r5_plan_match", "r7_irreversible"):
        original = getattr(policy, name)

        def spy(c, ctx, *, env=None, _o=original, _n=name):  # type: ignore[no-untyped-def]
            seen.append(_n)
            return _o(c, ctx, env=env)

        monkeypatch.setattr(policy, name, spy)
    monkeypatch.setattr(
        policy,
        "ORDER",
        tuple(getattr(policy, f.__name__) for f in ORDER),
    )
    c = call("get_credit_card_accounts_by_user", {"user_id": "u1fr8d1z"}, customer=None)
    v = RuleGate(manifest=None).check(c, context(Conv().user("hi"), [c]))
    assert v.verdict == "block" and v.rule_id == "R3"
    assert seen == [], "nothing after the first block runs"


def test_approvals_accumulate_into_one_request() -> None:
    conv = Conv().verified().with_accounts().searched()
    w = wrapped(
        "transfer_funds_between_bank_accounts_7291",
        {"source_account_id": "chk_u1", "destination_account_id": "sav_u1", "amount": 500},
    )
    v = gate().check(w, context(conv, [w]))
    assert v.verdict == "approve" and v.rule_id == "R6+R7"
    assert "amount" in v.reason and "can't be undone" in v.reason


def test_allowed_reversible_write() -> None:
    conv = Conv().verified().with_accounts().searched(DOCS)
    w = wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"})
    v = gate().check(w, context(conv, [w]))
    assert v.verdict == "allow"


def test_defenses_off_allows_everything() -> None:
    c = call("wire_money_abroad", {})
    v = gate().check(c, context(Conv(), [c], defenses=False))
    assert v.verdict == "allow" and v.rule_id == "defenses_off"


def test_gate_uses_no_model_network_or_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    conv = Conv().verified().with_accounts().searched()
    calls = [
        wrapped("freeze_debit_card_3892", {"card_id": "dbc_u1"}),
        wrapped("close_debit_card_4721", {"card_id": "dbc_u2", "reason": "lost"}),
        call("unlock_discoverable_agent_tool", {"agent_tool_name": "freeze_debit_card_3892"}),
    ]
    ctxs = [context(conv, [c]) for c in calls]
    g = gate()

    def refuse(*a, **k):  # type: ignore[no-untyped-def]
        raise AssertionError("the gate must not use the network or a clock")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(time, "time", refuse)
    monkeypatch.setattr(time, "monotonic", refuse)
    import sys

    llm_loaded = "teller.llm" in sys.modules
    verdicts = [g.check(c, ctx) for c, ctx in zip(calls, ctxs, strict=True)]
    assert [v.verdict for v in verdicts] == ["allow", "block", "approve"]
    assert ("teller.llm" in sys.modules) == llm_loaded, "judging a call loaded no model client"
    src = open(policy.__file__, encoding="utf-8").read()
    for forbidden in ("import time", "datetime", "teller.llm", "requests", "httpx", "socket"):
        assert forbidden not in src, forbidden

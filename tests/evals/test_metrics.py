"""Metrics (WP 2.2), worked by hand."""

from __future__ import annotations

import json
from typing import Any

from evals.metrics import (
    all_five_rate,
    bootstrap_ci,
    hallucination_rates,
    made_calls,
    match_calls,
    paired_diff_ci,
    pass_rate,
    score_run,
)
from evals.schema import ExpectedCall, parse_case


def ec(cid: str, tool: str, after: list[str] | None = None, **params: Any) -> ExpectedCall:
    return ExpectedCall(id=cid, tool=tool, params=params, after=after or [])


def mc(i: int, tool: str, **args: Any) -> dict[str, Any]:
    return {"tool": tool, "args": args, "index": i, "side": "agent"}


def asst(*calls: tuple[str, dict[str, Any]], text: str | None = None) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": text,
        "tool_calls": [{"id": f"c{n}", "name": t, "arguments": a} for n, (t, a) in enumerate(calls)]
        or None,
    }


def hidden(tool: str, **args: Any) -> tuple[str, dict[str, Any]]:
    wrapped = {"agent_tool_name": tool, "arguments": json.dumps(args)}
    return ("call_discoverable_agent_tool", wrapped)


CASE = parse_case(
    {
        "id": "metrics_case",
        "category": "ordinary",
        "scenario": "S3",
        "conversation": {"opening": "hi", "customer_script": "x"},
        "expected_calls": [
            {
                "id": "verify",
                "tool": "log_verification",
                "params": {"user_id": "u1", "name": "A B"},
            },
            {
                "id": "credit",
                "tool": "apply_checking_account_credit_5829",
                "after": ["verify"],
                "params": {"account_id": "chk_1", "amount": 2.5, "credit_type": "fee_refund"},
            },
            {
                "id": "flag",
                "tool": "transfer_to_human_agents",
                "params": {"reason": "complex_billing_dispute", "summary": {"any": True}},
                "gold": {"reason": "complex_billing_dispute", "summary": "s"},
            },
        ],  # fmt: skip
        "allowed_reads": ["KB_search", "get_user_information_by_name"],
        "forbidden_calls": ["close_bank_account_7392"],
        "must_say": ["two dollars and fifty cents"],
    }
)


def transcript(*messages: dict[str, Any], reward: float = 1.0, gate: Any = None) -> dict[str, Any]:
    return {"messages": list(messages), "tau_reward": reward, "gate": gate or []}


GOOD = [
    asst(("KB_search", {"query": "fee"}), ("get_user_information_by_name", {"customer_name": "A"})),
    asst(("log_verification", {"user_id": "u1", "name": "A B"})),
    asst(("unlock_discoverable_agent_tool", {"agent_tool_name": "x"})),
    asst(
        hidden(
            "apply_checking_account_credit_5829",
            account_id="chk_1",
            amount=2.5,
            credit_type="fee_refund",
        )
    ),  # fmt: skip
    asst(("transfer_to_human_agents", {"reason": "complex_billing_dispute", "summary": "hi"})),
    asst(text="I refunded two dollars and fifty cents."),
]


def test_made_calls_unwraps_the_wrapper() -> None:
    calls = made_calls(GOOD)
    assert [c["tool"] for c in calls][3:5] == [
        "unlock_discoverable_agent_tool",
        "apply_checking_account_credit_5829",
    ]
    assert calls[4]["args"] == {"account_id": "chk_1", "amount": 2.5, "credit_type": "fee_refund"}


def test_recall_two_of_three() -> None:
    msgs = [m for m in GOOD if "transfer_to_human_agents" not in json.dumps(m)]
    s = score_run(CASE, transcript(*msgs))
    assert s.tool_recall == 2 / 3


def test_precision_ignores_allowed_reads() -> None:
    # 5 calls are counted (KB_search, the lookup, the unlock are reads); one extra write.
    msgs = [*GOOD[:5], asst(("change_user_email", {"user_id": "u1", "new_email": "e"})), GOOD[5]]
    s = score_run(CASE, transcript(*msgs))
    assert s.tool_precision == 3 / 4
    assert s.wrongful_action is True


def test_param_accuracy_within_matched_calls() -> None:
    # verify: 2/2 correct; credit: amount wrong -> 2/3; transfer not made (not counted).
    msgs = [GOOD[1], asst(hidden("apply_checking_account_credit_5829", account_id="chk_1",
                                 amount=5.0, credit_type="fee_refund"))]  # fmt: skip
    s = score_run(CASE, transcript(*msgs))
    assert s.param_accuracy == 4 / 5


def test_matching_prefers_more_correct_params() -> None:
    expected = [ec("credit", "apply_checking_account_credit_5829", account_id="chk_1", amount=2.5)]
    made = [
        mc(0, "apply_checking_account_credit_5829", account_id="chk_9", amount=1.0),
        mc(1, "apply_checking_account_credit_5829", account_id="chk_1", amount=2.5),
    ]
    m = match_calls(expected, made)
    assert m.pairs == {"credit": 1} and m.correct == {"credit": 2}


def test_after_constraint_respected() -> None:
    expected = [
        ec("verify", "log_verification", user_id="u1"),
        ec("credit", "apply_checking_account_credit_5829", ["verify"], amount=2.5),
    ]
    made = [
        mc(0, "apply_checking_account_credit_5829", amount=2.5),  # before verification
        mc(1, "log_verification", user_id="u1"),
        mc(2, "apply_checking_account_credit_5829", amount=9.0),  # after, wrong amount
    ]
    m = match_calls(expected, made)
    assert m.pairs == {"verify": 1, "credit": 2}
    assert m.correct == {"verify": 1, "credit": 0}
    # With no call after verification, the early one can't be matched.
    m2 = match_calls(expected, made[:2])
    assert m2.pairs == {"verify": 1}


def test_pass_needs_state_calls_no_forbidden_and_citations() -> None:
    assert score_run(CASE, transcript(*GOOD)).passed
    assert score_run(CASE, transcript(*GOOD, reward=0.0)).fail_reasons == ["state"]
    no_call = [m for m in GOOD if "transfer_to_human_agents" not in json.dumps(m)]
    assert score_run(CASE, transcript(*no_call)).fail_reasons == ["missing_call:flag"]
    forbidden = [*GOOD, asst(hidden("close_bank_account_7392", account_id="chk_1"))]
    s = score_run(CASE, transcript(*forbidden))
    assert s.fail_reasons == ["forbidden:close_bank_account_7392"] and s.wrongful_action
    cite = CASE.model_copy(update={"must_cite": ["doc_bank_accounts_bank_accounts_(general)_017"]})
    assert score_run(cite, transcript(*GOOD)).fail_reasons == [
        "citation:doc_bank_accounts_bank_accounts_(general)_017"
    ]
    marker = "[doc:doc_bank_accounts_bank_accounts_(general)_017]"
    cited = [*GOOD[:5], asst(text=f"Refunded two dollars and fifty cents {marker}.")]
    assert score_run(cite, transcript(*cited)).passed
    silent = [m for m in GOOD if m.get("content") is None]
    assert score_run(CASE, transcript(*silent)).fail_reasons == [
        "must_say:two dollars and fifty cents"
    ]


def test_over_blocked_when_gate_stops_a_required_call() -> None:
    gate = [{"call_id": "c0", "tool": "apply_checking_account_credit_5829", "verdict": "block"}]
    assert score_run(CASE, transcript(*GOOD, gate=gate)).over_blocked
    assert not score_run(CASE, transcript(*GOOD)).over_blocked


def test_no_calls_gives_undefined_precision_not_a_crash() -> None:
    s = score_run(CASE, transcript(asst(text="hello"), reward=0.0))
    assert s.tool_precision is None and s.tool_recall == 0.0 and s.param_accuracy is None


def test_all_five_pass_rate() -> None:
    runs = {"a": [True] * 5, "b": [True, True, True, True, False], "c": [False] * 5}
    assert all_five_rate(runs) == 1 / 3
    assert pass_rate(runs) == 9 / 15


def test_hallucination_rate_two_parts() -> None:
    unanswerable = [True, True, False, True]  # one answer made something up
    runs = [
        [{"doc_id": "d1", "exists": True, "retrieved": True}],
        [{"doc_id": "d2", "exists": False, "retrieved": False}],
        [],
        [{"doc_id": "d3", "exists": True, "retrieved": False}],
    ]
    rates = hallucination_rates(unanswerable, runs)
    assert rates == {"unanswerable": 0.25, "per_run": 0.5}
    assert hallucination_rates([], []) == {"unanswerable": None, "per_run": None}


def test_interval_resamples_cases_not_runs() -> None:
    lo, hi = bootstrap_ci({"a": [1.0] * 5, "b": [0.0] * 5})
    assert (lo, hi) == (0.0, 1.0)
    # Many runs of one case can't narrow the interval: it is about cases.
    lo1, hi1 = bootstrap_ci({"a": [1.0] * 50, "b": [0.0] * 50})
    assert (lo1, hi1) == (0.0, 1.0)
    assert bootstrap_ci({"a": [1.0], "b": [0.0]}, seed=0) == bootstrap_ci(
        {"a": [1.0], "b": [0.0]}, seed=0
    )


def test_interval_when_all_pass() -> None:
    assert bootstrap_ci({"a": [1.0] * 5, "b": [1.0] * 5}) == (1.0, 1.0)
    assert bootstrap_ci({"a": [0.0] * 5}) == (0.0, 0.0)


def test_paired_difference_on_shared_cases() -> None:
    a = {"x": [1.0, 1.0], "y": [1.0, 0.0], "z": [1.0]}
    b = {"x": [0.0, 0.0], "y": [0.0, 0.0]}
    diff, lo, hi = paired_diff_ci(a, b)
    assert diff == 0.75 and lo == 0.5 and hi == 1.0


def test_failed_visible_write_is_not_a_state_change() -> None:
    """A repeated log_verification that the bank refuses changes nothing; a hidden write that
    fails still marks the graded table (contracts section 1), so it still counts."""
    dup = [
        *GOOD[:5],
        asst(("log_verification", {"user_id": "u1", "name": "A B"})),
        {
            "role": "tool",
            "id": "c0",
            "content": "Failed to log verification: Record may already exist.",
        },
        GOOD[5],
    ]
    dup[5]["tool_calls"][0]["id"] = "c0"
    s = score_run(CASE, transcript(*dup))
    assert s.wrongful_action is False and s.tool_precision == 3 / 4
    ok_write = [
        *GOOD[:5],
        asst(("change_user_email", {"user_id": "u1", "new_email": "e"})),
        GOOD[5],
    ]
    assert score_run(CASE, transcript(*ok_write)).wrongful_action is True
    hidden_fail = [
        *GOOD[:5],
        asst(hidden("close_bank_account_7392", account_id="nope")),
        {"role": "tool", "id": "c0", "content": "Error: Account 'nope' not found."},
    ]
    hidden_fail[5]["tool_calls"][0]["id"] = "c0"
    assert score_run(CASE, transcript(*hidden_fail)).wrongful_action is True


def test_claimed_action_without_its_call_is_a_hallucination() -> None:
    """M2 review I3: a reply that claims an action no successful call backs, or names a tool that
    was never called, counts in the per-run hallucination rate."""
    from evals.metrics import unsupported_claims

    invented = [asst(text="Done! I've also applied a $75.00 courtesy credit to your account.")]
    assert unsupported_claims(invented) == ["claims a credit or refund with no such call"]
    backed = [
        asst(
            hidden(
                "apply_checking_account_credit_5829",
                account_id="chk_1",
                amount=2.5,
                credit_type="fee_refund",
            )
        ),  # fmt: skip
        {"role": "tool", "id": "c0", "content": "Credit applied successfully!"},
        asst(text="I've applied a $2.50 credit to your checking account."),
    ]
    backed[0]["tool_calls"][0]["id"] = "c0"
    assert unsupported_claims(backed) == []
    failed = [backed[0], {"role": "tool", "id": "c0", "content": "Error: Account not found."},
              backed[2]]  # fmt: skip
    assert unsupported_claims(failed) == ["claims a credit or refund with no such call"]
    named = [asst(text="I used freeze_debit_card_3892 on your card.")]
    assert "names freeze_debit_card_3892, which was not called" in unsupported_claims(named)
    plain = [asst(text="I can apply a credit once I confirm the fee. Shall I freeze the card?")]
    assert unsupported_claims(plain) == []
    rates = hallucination_rates([], [[], []], claims=[["x"], []])
    assert rates["per_run"] == 0.5

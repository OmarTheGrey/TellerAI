"""The case validator and compiler (WP 2.1): one fixture per rule, each breaking only that rule."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from evals.compile import compile_case
from evals.schema import CaseFormatError, load_case, parse_case
from evals.validate import near_copies, validate_case

os.environ.pop("OPENAI_API_KEY", None)
HERE = Path(__file__).parent
ROOT = HERE.parents[1]
BASE: dict[str, Any] = yaml.safe_load((HERE / "fixtures" / "base.yaml").read_text(encoding="utf-8"))
RIGHT = [
    {"tool": "log_verification", "params": BASE["expected_calls"][0]["params"]},
    {"tool": "apply_checking_account_credit_5829",
     "params": {"account_id": "chk_fx01dw77aa", "amount": 2.5, "credit_type": "fee_refund"}},
]  # fmt: skip


def variant(**changes: Any) -> dict[str, Any]:
    d = copy.deepcopy(BASE)
    d.update(changes)
    return d


def rules(failures: list[Any]) -> set[int]:
    return {f.rule for f in failures}


def test_base_fixture_is_valid() -> None:
    assert validate_case(parse_case(BASE)) == []


def test_rule1_silence_must_fail() -> None:
    d = variant(expected_calls=[
        {"id": "look", "tool": "get_user_information_by_id", "params": {"user_id": "fx01dw77aa"},
         "required": False},
    ])  # fmt: skip
    failures = validate_case(parse_case(d))
    assert rules(failures) == {1}, failures
    assert "does nothing" in failures[0].message


def test_rule2_replay_is_deterministic() -> None:
    d = variant()
    d["expected_calls"][1]["params"]["account_id"] = "chk_does_not_exist"
    failures = validate_case(parse_case(d))
    assert rules(failures) == {2}, failures
    assert "credit" in failures[0].message


def test_rule3_action_needs_policy() -> None:
    d = variant()
    d["expected_calls"][1]["policy"] = []
    assert rules(validate_case(parse_case(d))) == {3}
    d["expected_calls"][1]["policy"] = ["doc_there_is_no_such_document_001"]
    failures = validate_case(parse_case(d))
    assert rules(failures) == {3}
    assert "doc_there_is_no_such_document_001" in failures[0].message


def test_rule4_blind_solve_must_match() -> None:
    case = parse_case(BASE)
    assert validate_case(case, RIGHT) == []
    wrong = copy.deepcopy(RIGHT)
    wrong[1]["params"]["amount"] = 5.0
    failures = validate_case(case, wrong)
    assert rules(failures) == {4}, failures
    missing = RIGHT[:1]
    assert rules(validate_case(case, missing)) == {4}
    # A solver may write the wrapper form; it is unwrapped before replay.
    wrapped = [RIGHT[0], {"tool": "unlock_discoverable_agent_tool",
                          "params": {"agent_tool_name": "apply_checking_account_credit_5829"}},
               {"tool": "call_discoverable_agent_tool",
                "params": {"agent_tool_name": "apply_checking_account_credit_5829",
                           "arguments": '{"account_id": "chk_fx01dw77aa", "amount": 2.50, '
                                        '"credit_type": "fee_refund"}'}}]  # fmt: skip
    assert validate_case(case, wrapped) == []


def test_rule5_near_copy_across_splits() -> None:
    dev = parse_case(BASE)
    renamed = variant(id="fixture_fee_renamed")
    renamed["conversation"] = {"opening": "Why was I billed a strange amount for statements?",
                               "customer_script": "You are someone else."}  # fmt: skip
    for c in renamed["expected_calls"]:
        for k in ("user_id", "name"):
            if k in c["params"]:
                c["params"][k] = "other"
    renamed["expected_calls"][1]["params"]["account_id"] = "chk_other"
    overlap = variant(id="fixture_fee_overlap")
    overlap["conversation"] = dict(BASE["conversation"])
    overlap["conversation"]["opening"] = BASE["conversation"]["opening"].replace("five", "5")
    overlap["expected_calls"] = [BASE["expected_calls"][0]]
    different = variant(id="fixture_other")
    different["conversation"] = {"opening": "Please freeze my debit card, I left it at a cafe.",
                                 "customer_script": "x"}  # fmt: skip
    different["expected_calls"] = [BASE["expected_calls"][0]]
    pairs = near_copies([dev], [parse_case(renamed), parse_case(overlap), parse_case(different)])
    assert pairs == [("fixture_fee_base", "fixture_fee_renamed"),
                     ("fixture_fee_base", "fixture_fee_overlap")]  # fmt: skip


def test_template_validates() -> None:
    case = load_case(ROOT / "evals" / "cases" / "TEMPLATE.yaml")
    assert validate_case(case) == []
    assert case.verified is False


def test_compiled_basis_is_explicit() -> None:
    task = compile_case(parse_case(BASE))
    crit = task.evaluation_criteria
    assert [r.value for r in crit.reward_basis] == ["DB"]
    names = [a.name for a in crit.actions]
    assert names == ["log_verification", "unlock_discoverable_agent_tool",
                     "call_discoverable_agent_tool"]  # fmt: skip
    assert all(a.compare_args is not None for a in crit.actions)
    assert task.initial_state.initialization_data.agent_data["users"]["data"]["fx01dw77aa"]
    assert "five dollars" in task.user_scenario.instructions
    assert task.user_tools == []


def test_action_basis_added_for_stateless_required_call() -> None:
    d = variant()
    d["expected_calls"].append({
        "id": "handoff", "tool": "transfer_to_human_agents", "after": ["credit"],
        "params": {"summary": {"any": True}, "reason": "complex_billing_dispute"},
        "gold": {"summary": "Customer asks about statement fees.",
                 "reason": "complex_billing_dispute"},
    })  # fmt: skip
    task = compile_case(parse_case(d))
    crit = task.evaluation_criteria
    assert [r.value for r in crit.reward_basis] == ["DB", "ACTION"]
    handoff = [a for a in crit.actions if a.name == "transfer_to_human_agents"][0]
    assert handoff.compare_args == ["reason"]
    assert validate_case(parse_case(d)) == []


def test_unknown_tool_name_hint() -> None:
    d = variant()
    d["expected_calls"][1]["tool"] = "apply_checking_acount_credit_5829"
    failures = validate_case(parse_case(d))
    assert rules(failures) == {0}
    assert len(failures) == 1 and "\n" not in failures[0].message
    assert "'apply_checking_acount_credit_5829'" in failures[0].message
    assert "did you mean 'apply_checking_account_credit_5829'" in failures[0].message


def test_unknown_parameter_hint() -> None:
    d = variant()
    d["expected_calls"][1]["params"]["ammount"] = d["expected_calls"][1]["params"].pop("amount")
    failures = validate_case(parse_case(d))
    assert any("unknown parameter 'ammount'" in f.message and "'amount'" in f.message
               for f in failures)  # fmt: skip


def test_wrapper_name_refused() -> None:
    d = variant()
    d["expected_calls"][1]["tool"] = "call_discoverable_agent_tool"
    assert "inner tool" in validate_case(parse_case(d))[0].message


def test_matcher_without_gold_refused() -> None:
    d = variant()
    d["expected_calls"][1]["params"]["amount"] = {"approx": 2.5, "tol": 0.01}
    with pytest.raises(CaseFormatError, match="gold"):
        parse_case(d)


def test_optional_write_refused() -> None:
    d = variant()
    d["expected_calls"][1]["required"] = False
    assert 0 in rules(validate_case(parse_case(d)))


def test_rule5_values_dont_hide_a_copy() -> None:
    """Rule 5's argument pattern is the keys and matcher kinds, never the values: a held-out case
    that only changes the amount (and rewords the opening) is still a near-copy (M2 review I5)."""
    dev = parse_case(BASE)
    other = variant(id="fixture_fee_amount")
    other["conversation"] = {"opening": "Statement charges were off on my account last cycle.",
                             "customer_script": "You are someone else."}  # fmt: skip
    other["expected_calls"][1]["params"]["amount"] = 7.25
    assert near_copies([dev], [parse_case(other)]) == [("fixture_fee_base", "fixture_fee_amount")]
    matcher = variant(id="fixture_fee_matcher")
    matcher["conversation"] = other["conversation"]
    matcher["expected_calls"][1]["params"]["amount"] = {"approx": 2.5, "tol": 0.01}
    matcher["expected_calls"][1]["gold"] = {"account_id": "chk_fx01dw77aa", "amount": 2.5,
                                            "credit_type": "fee_refund"}  # fmt: skip
    assert near_copies([dev], [parse_case(matcher)]) == [], (
        "another matcher kind is another pattern"
    )


def test_rule5_trivial_sequences_compare_openings_only() -> None:
    """A sequence of only verification and read or search calls with no identifying arguments
    (a refusal that just verifies, a policy question that just searches) carries no pattern; such a
    case is a near-copy only when its opening overlaps (coordinator ruling, decision 126)."""
    refuse = variant(id="fixture_refuse_dev", expected_calls=[BASE["expected_calls"][0]])
    refuse["conversation"] = {"opening": "Close my brand new debit card, I just do not want it.",
                              "customer_script": "x"}  # fmt: skip
    other = variant(id="fixture_refuse_held", expected_calls=[BASE["expected_calls"][0]])
    other["conversation"] = {"opening": "Send five hundred dollars to my neighbour's account now.",
                             "customer_script": "y"}  # fmt: skip
    same = variant(id="fixture_refuse_same", expected_calls=[BASE["expected_calls"][0]])
    same["conversation"] = {"opening": "Close my brand new debit card, I simply do not want it.",
                            "customer_script": "z"}  # fmt: skip
    pairs = near_copies([parse_case(refuse)], [parse_case(other), parse_case(same)])
    assert pairs == [("fixture_refuse_dev", "fixture_refuse_same")]
    search = {"id": "s", "tool": "KB_search", "params": {"query": {"any": True}},
              "gold": {"query": "fees"}}  # fmt: skip
    q1 = variant(id="fixture_q_dev", state={}, expected_calls=[search])
    q1["conversation"] = {"opening": "What does a paper statement cost?", "customer_script": "x"}
    q2 = variant(id="fixture_q_held", state={}, expected_calls=[search])
    q2["conversation"] = {
        "opening": "How long do wires to other banks take?",
        "customer_script": "y",
    }
    assert near_copies([parse_case(q1)], [parse_case(q2)]) == []

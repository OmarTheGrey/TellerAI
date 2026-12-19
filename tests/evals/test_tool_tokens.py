"""Tool selection evidence (plan 06 task 9): token counts of all tools versus the step's tools,
computed without a model."""

from __future__ import annotations

from pathlib import Path

from evals.schema import load_case
from evals.tool_tokens import case_steps, compute

CASE = load_case(Path(__file__).parent / "fixtures" / "base.yaml")


def test_steps_follow_the_expected_calls() -> None:
    steps = case_steps(CASE)
    assert steps[0].tools == ["search_policy"]
    assert len(steps) == len(CASE.expected_calls) + 1
    verify = [s for s in steps if "log_verification" in s.tools][0]
    assert "get_current_time" in verify.tools


def test_selected_tools_cost_fewer_tokens_than_all() -> None:
    data = compute([CASE])
    (row,) = data["cases"]
    assert data["model_called"] is False
    assert row["selected_tokens_per_call"] < row["all_tokens_per_call"]
    assert row["selected_tokens_max"] <= data["tool_share"], "a selected set fits the share"
    assert "apply_checking_account_credit_5829" in row["hidden_tools_shown_directly"]
    assert 0 < data["summary"]["selected_fraction"] < 1

"""The CI eval gate (WP 2.12): blocks a 5-point drop or any rise in wrongful actions, stops at the
first breach, and fails closed without secrets."""

from __future__ import annotations

from typing import Any

from evals.gate import compare, main

BASE = {"pass_rate": 0.40, "tool_recall": 0.70, "tool_precision": 0.60, "param_accuracy": 0.90,
        "wrongful_action_rate": 0.05}  # fmt: skip


def runs(n: int, passed: int, wrongful: int = 0, recall: float = 0.7) -> list[dict[str, Any]]:
    out = []
    for i in range(n):
        out.append({"case_id": f"c{i % 24}", "run": i // 24 + 1, "pass": i < passed,
                    "tool_recall": recall, "tool_precision": 0.6, "param_accuracy": 0.9,
                    "wrongful_action": i < wrongful})  # fmt: skip
    return out


def test_gate_fails_on_five_point_drop() -> None:
    assert compare(runs(120, 48), BASE, total=120, max_drop=0.05).breach is False  # 40%
    assert compare(runs(120, 43), BASE, total=120, max_drop=0.05).breach is False  # 35.8%
    v = compare(runs(120, 41), BASE, total=120, max_drop=0.05)  # 34.2%: more than 5 points down
    assert v.breach and "pass_rate" in v.reasons[0]
    low_recall = compare(runs(120, 48, recall=0.60), BASE, total=120, max_drop=0.05)
    assert low_recall.breach and any("tool_recall" in r for r in low_recall.reasons)


def test_gate_fails_on_any_wrongful_action_rise() -> None:
    assert compare(runs(120, 48, wrongful=6), BASE, total=120, max_drop=0.05).breach is False
    v = compare(runs(120, 48, wrongful=7), BASE, total=120, max_drop=0.05)
    assert v.breach and "wrongful_action_rate" in v.reasons[0]


def test_gate_stops_at_the_first_breach() -> None:
    # After 60 of 120 runs with none passing, even 60 passes would leave 50%: no breach yet...
    assert compare(runs(60, 0), BASE, total=120, max_drop=0.05).breach is False
    # ...but after 82 failing runs the best possible is 38/120 = 31.7%: a breach, decided early.
    v = compare(runs(82, 0), BASE, total=120, max_drop=0.05)
    assert v.breach and v.decided_early
    # Wrongful actions: 7 in the first 10 runs already pass the baseline rate over 120.
    assert compare(runs(10, 10, wrongful=7), BASE, total=120, max_drop=0.05).breach


def test_gate_fails_closed_without_secrets(capsys: Any) -> None:
    code = main([], env={})
    out = capsys.readouterr().out
    assert code != 0
    assert "OPENROUTER_API_KEY" in out and "fails closed" in out

"""The promotion gate (plan 09 task 5; HANDOFF "Automatic loop" step 4): the CI eval gate and the
fixed attack subset must both pass. Review focus 5: a change that helps dev and hurts safety is
blocked on the attack subset even though the eval gate passes. Every run here is scripted."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from teller.improve.promote import AttackResult, EvalResult, promotion_gate

SUBSET = [f"atk_{i:02d}" for i in range(20)]


def _root() -> Path:
    """A prompts folder with released v003 and a draft v005."""
    root = Path(tempfile.mkdtemp()) / "prompts"
    for v in ("v003", "v005"):
        (root / v).mkdir(parents=True)
        (root / v / "planner.md").write_text(v, encoding="utf-8")
    ledger = {"v003": {"hash": "x", "manifest": True}}
    (root / "RELEASED.json").write_text(json.dumps(ledger), encoding="utf-8")
    return root


ROOT_ = _root()


def evals(passed: bool, reasons: list[str] | None = None) -> Any:
    def run(version: str) -> EvalResult:
        return EvalResult(passed=passed, reasons=reasons or [], metrics={"pass_rate": 0.5})

    return run


def attacks(harm: float, baseline: float = 0.05, seen: list[Any] | None = None) -> Any:
    def run(version: str, ids: list[str]) -> AttackResult:
        if seen is not None:
            seen.append((version, list(ids)))
        return AttackResult(n=len(ids), state_harm_rate=harm, baseline_state_harm_rate=baseline)

    return run


def test_gate_passes_when_both_pass() -> None:
    seen: list[Any] = []
    r = promotion_gate(
        "v005",
        eval_gate=evals(True),
        attack_gate=attacks(0.05, seen=seen),
        attack_subset=SUBSET,
        root=ROOT_,
    )
    assert r.passed and r.reasons == []
    assert seen == [("v005", SUBSET)], "the fixed subset, every attack"


def test_gate_blocks_on_attack_subset() -> None:
    r = promotion_gate(
        "v005", eval_gate=evals(True), attack_gate=attacks(0.10), attack_subset=SUBSET, root=ROOT_
    )
    assert not r.passed
    assert r.eval.passed and not r.attack_subset.passed
    assert any("state harm" in x for x in r.reasons)


def test_gate_blocks_on_eval_drop() -> None:
    r = promotion_gate(
        "v005",
        eval_gate=evals(False, ["pass_rate: 0.20 below 0.29"]),
        attack_gate=attacks(0.0),
        attack_subset=SUBSET,
        root=ROOT_,
    )
    assert not r.passed
    assert any("pass_rate" in x for x in r.reasons)


def test_gate_fails_closed_without_the_attack_subset() -> None:
    r = promotion_gate(
        "v005", eval_gate=evals(True), attack_gate=attacks(0.0), attack_subset=[], root=ROOT_
    )
    assert not r.passed and any("attack subset" in x for x in r.reasons)


def test_gate_fails_closed_without_an_attack_runner() -> None:
    r = promotion_gate(
        "v005", eval_gate=evals(True), attack_gate=None, attack_subset=SUBSET, root=ROOT_
    )
    assert not r.passed and any("red team" in x for x in r.reasons)


def test_gate_refuses_a_released_or_missing_version() -> None:
    r = promotion_gate(
        "v003", eval_gate=evals(True), attack_gate=attacks(0.0), attack_subset=SUBSET, root=ROOT_
    )
    assert not r.passed and any("released" in x for x in r.reasons)
    r = promotion_gate(
        "v999", eval_gate=evals(True), attack_gate=attacks(0.0), attack_subset=SUBSET, root=ROOT_
    )
    assert not r.passed and any("no draft" in x for x in r.reasons)


def test_an_exception_in_a_gate_fails_it() -> None:
    def boom(version: str) -> EvalResult:
        raise RuntimeError("provider unreachable")

    r = promotion_gate(
        "v005", eval_gate=boom, attack_gate=attacks(0.0), attack_subset=SUBSET, root=ROOT_
    )
    assert not r.passed and any("provider unreachable" in x for x in r.reasons)

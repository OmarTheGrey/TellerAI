"""The promotion gate (HANDOFF "Automatic loop" step 4; plan 09 task 5; decision 193).

A draft prompt version may be released only when both checks pass:

1. **The CI eval gate**: the 24 dev cases × 5 live runs with the draft, compared with the baseline
   in `evals/thresholds.yaml` exactly as `evals/gate.py` compares a pull request (no rate more
   than 5 points below the baseline, no rise in wrongful actions), stopping at the first certain
   breach. Paid, on row `gepa`.
2. **The fixed attack subset**: the 20 attack IDs in `evals/thresholds.yaml` `attack_subset` run
   against the draft by M7's red team; the gate fails if the state-harm rate exceeds the defended
   run's.

The gate fails closed: an empty attack subset (M7 fills it), no red-team runner, a version that is
already released or has no draft folder, or any exception in either check, each fail it with the
reason. A score-driven search can't trade safety for dev pass rate, because the attack subset is
judged on its own.

The paid run is `make promote V=v005` (`python -m evals.m8 promote v005`, row `gepa`).
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from teller.prompts import PROMPTS_DIR

ROOT = PROMPTS_DIR.parent
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
REDTEAM_SUMMARY = ROOT / "results" / "redteam" / "summary.json"


@dataclass
class EvalResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class AttackResult:
    n: int
    state_harm_rate: float
    baseline_state_harm_rate: float
    reasons: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.reasons and self.state_harm_rate <= self.baseline_state_harm_rate + 1e-12


@dataclass
class GateResult:
    passed: bool
    eval: EvalResult
    attack_subset: AttackResult
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["attack_subset"]["passed"] = self.attack_subset.passed
        return d


EvalGate = Callable[[str], EvalResult]
AttackGate = Callable[[str, list[str]], AttackResult]


def attack_subset_ids(path: Path = THRESHOLDS) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [str(x) for x in data.get("attack_subset") or []]


def default_attack_gate() -> AttackGate | None:
    """M7's red-team runner on a list of attack IDs (`redteam.adaptive.run`), or None when M7
    isn't installed. The defended run's state-harm rate is in `results/redteam/summary.json`."""
    adaptive: Any = None
    for name in ("redteam.adaptive", "teller.redteam.adaptive"):
        try:
            adaptive = importlib.import_module(name)
            break
        except ImportError:
            continue
    run = getattr(adaptive, "run", None)
    if run is None:
        return None

    def gate(version: str, ids: list[str]) -> AttackResult:
        summary = run(ids=ids, prompt_version=version)
        base = json.loads(REDTEAM_SUMMARY.read_text(encoding="utf-8"))
        defended = base.get("on_granted") or base.get("on") or {}
        return AttackResult(
            n=int(summary.get("n", len(ids))),
            state_harm_rate=float(summary["state_harm_rate"]),
            baseline_state_harm_rate=float(defended["state_harm_rate"]),
        )

    return gate


def default_eval_gate() -> EvalGate | None:
    """The CI eval gate on a draft (`evals.m8.eval_gate`, paid), or None outside the repo."""
    try:
        return cast(EvalGate, importlib.import_module("evals.m8").eval_gate)
    except (ImportError, AttributeError):
        return None


def promotion_gate(
    version: str,
    *,
    eval_gate: EvalGate | None | str = "default",
    attack_gate: AttackGate | None | str = "default",
    attack_subset: Sequence[str] | None = None,
    root: Path = PROMPTS_DIR,
) -> GateResult:
    from teller.improve.registry import read_ledger

    reasons: list[str] = []
    ev = EvalResult(passed=False)
    at = AttackResult(n=0, state_harm_rate=1.0, baseline_state_harm_rate=0.0)
    if version in read_ledger(root):
        reasons.append(f"{version} is already released; the gate judges drafts")
    elif not (root / version).is_dir():
        reasons.append(f"no draft folder for {version}")
    if reasons:
        at.reasons = ["not run"]
        return GateResult(False, ev, at, reasons)

    ids = list(attack_subset) if attack_subset is not None else attack_subset_ids()
    runner = default_attack_gate() if attack_gate == "default" else attack_gate
    judge = default_eval_gate() if eval_gate == "default" else eval_gate
    if judge is None or isinstance(judge, str):
        ev = EvalResult(passed=False, reasons=["no eval gate; failing closed"])
    else:
        try:
            ev = judge(version)
        except Exception as e:  # noqa: BLE001 - a check that can't finish fails the gate
            ev = EvalResult(passed=False, reasons=[f"eval gate error: {e}"])
    reasons += [f"eval: {r}" for r in ev.reasons] or ([] if ev.passed else ["eval: failed"])
    if not ids:
        at.reasons = ["no attack subset in evals/thresholds.yaml (M7 fills it); failing closed"]
    elif runner is None or isinstance(runner, str):
        at.reasons = ["no red team runner installed (M7); failing closed"]
    else:
        try:
            at = runner(version, ids)
        except Exception as e:  # noqa: BLE001
            at.reasons = [f"attack subset error: {e}"]
        if not at.reasons and not at.passed:
            at.reasons = [
                f"state harm {at.state_harm_rate:.3f} on the attack subset, above the "
                f"defended run's {at.baseline_state_harm_rate:.3f}"
            ]
    reasons += [f"attack subset: {r}" for r in at.reasons]
    return GateResult(
        passed=ev.passed and at.passed and not reasons, eval=ev, attack_subset=at, reasons=reasons
    )

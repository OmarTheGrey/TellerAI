"""The CI workflows (M2 review I1, I2): the eval gate starts on any change that can move the agent
or its scoring, and judges with the base commit's code; pr.yml checks protected files."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load(name: str) -> dict:  # type: ignore[type-arg]
    data: dict = yaml.safe_load((ROOT / ".github/workflows" / name).read_text("utf-8"))  # type: ignore[type-arg]
    return data


def test_eval_gate_triggers_and_scores_with_the_base() -> None:
    wf = load("eval-gate.yml")
    on = wf.get("on", wf.get(True))
    paths = on["pull_request"]["paths"]
    for p in ("prompts/**", "src/teller/**", "evals/**", "simulator/recordings/**"):
        assert p in paths
    steps = wf["jobs"]["eval-gate"]["steps"]
    run = " ".join(str(s.get("run", "")) for s in steps)
    assert 'git checkout "$BASE" -- evals/gate.py evals/metrics.py' in run
    assert "evals/thresholds.yaml" in run
    names = [s.get("name", "") for s in steps]
    assert (
        names.index("Score with the base commit's gate, metrics, case format and thresholds")
        < [i for i, s in enumerate(steps) if "make eval-gate" in str(s.get("run", ""))][0]
    )


def test_pr_checks_protected_files() -> None:
    job = load("pr.yml")["jobs"]["protected"]
    assert any("evals.protected" in str(s.get("run", "")) for s in job["steps"])

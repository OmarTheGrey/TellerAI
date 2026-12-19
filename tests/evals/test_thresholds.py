"""evals/thresholds.yaml (contracts section 10, protected files): the CI gate's limits, the 12 CI
case IDs (dev cases), the baseline it compares with, and the minimum kappa."""

from __future__ import annotations

from pathlib import Path

import yaml

from evals.gate import thresholds

ROOT = Path(__file__).resolve().parents[2]


def test_thresholds_file() -> None:
    t = thresholds()
    dev = {yaml.safe_load(p.read_text("utf-8"))["id"]
           for p in (ROOT / "evals/cases/dev").glob("*.yaml")}  # fmt: skip
    assert len(t["ci_cases"]) == 12 and len(set(t["ci_cases"])) == 12
    assert set(t["ci_cases"]) <= dev
    assert t["gate"]["max_drop_points"] == 5 and t["gate"]["runs"] == 5
    assert t["min_kappa"] == 0.6
    m = t["baseline"]["metrics"]
    for k in ("pass_rate", "tool_recall", "tool_precision", "param_accuracy",
              "wrongful_action_rate"):  # fmt: skip
        assert 0 <= m[k] <= 1, k
    assert t["baseline"]["source"].startswith("results/baselines/")

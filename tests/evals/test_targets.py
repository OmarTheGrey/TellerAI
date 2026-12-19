"""Scenario targets (WP 2.8): one file, S1 to S5, each goal with a metric and a bound."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_targets_file_has_s1_to_s5() -> None:
    data = yaml.safe_load((ROOT / "evals" / "targets.yaml").read_text(encoding="utf-8"))
    assert set(data["targets"]) == {"S1", "S2", "S3", "S4", "S5"}
    for scenario in data["targets"].values():
        assert scenario["name"] and scenario["goals"]
        for g in scenario["goals"]:
            assert g["metric"] and (("at_least" in g) ^ ("at_most" in g))
            bound = g.get("at_least", g.get("at_most"))
            assert isinstance(bound, (int, float)) and bound >= 0

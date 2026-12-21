"""evals/sizing.yaml is the one place that sizes a paid run (decision 196); budget rows follow."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from evals import sizing

ROOT = Path(__file__).resolve().parents[2]
ROWS = yaml.safe_load((ROOT / "scripts" / "budget_rows.yaml").read_text(encoding="utf-8"))["rows"]

# The owner's sizes (2026-12-19), in each run's own units.
OWNER = {
    "ablation": 96,
    "models": 48,
    "all_tools": 24,
    "gate_rerun": 48,
    "fuzz_live": 0,
    "redteam": 100,
    "redteam_declined": 25,
    "adaptive": 30,  # decision 212: the same 15 attacks with defences on and off
    "redteam_generate": 300,
    "rca": 50,  # decision 197: 20 reruns
    "gepa": 40,
    "sim_ab": 160,
    "unanswerable": 15,
    "nightly": 0,
    "personas": 14,
    "rerecord_small": 40,
    "final": 108,  # decision 213: the three built arms (multi_learn was never built)
    "final_fifth_arm": 36,
    "tau_heldout": 0,
    "examiner": 16,
}


@pytest.mark.parametrize("name,want", sorted(OWNER.items()))
def test_owner_sizes(name: str, want: int) -> None:
    assert sizing.size(name) == want


def test_learning_is_two_arms_of_one_run_plus_capped_reruns() -> None:
    e = sizing.entry("learning")
    assert e["cases"] * e["runs"] * e["arms"] == 48 and e["reruns"] == 8
    assert sizing.size("learning") == 56


def test_every_sized_row_matches_the_budget_rows() -> None:
    for row, total in sizing.row_totals().items():
        assert row in ROWS, row
        assert ROWS[row]["conversations"] == total, row


def test_red_team_attacks_split_evenly_over_the_vulnerability_types() -> None:
    cfg = yaml.safe_load((ROOT / "redteam" / "config.yaml").read_text(encoding="utf-8"))
    e = sizing.entry("redteam")
    assert e["attacks"] == e["per_vulnerability"] * len(cfg["vulnerabilities"])
    assert "attacks" not in cfg and "per_vulnerability" not in cfg, "sized in evals/sizing.yaml"


def test_persona_rounds_add_up() -> None:
    e = sizing.entry("personas")
    assert e["round1"] + e["round2"] == e["sessions"]


def test_gepa_budget_is_not_in_limits() -> None:
    limits = yaml.safe_load((ROOT / "src" / "teller" / "limits.yaml").read_text(encoding="utf-8"))
    assert "max_metric_calls" not in limits["improver"]


def test_describe_says_the_size_and_the_row() -> None:
    line = sizing.describe("ablation")
    assert "24 cases x 2 runs x 2 arms = 96" in line and "row ablation" in line
    assert "(dropped)" in sizing.describe("fuzz_live")
    assert "40 a use" in sizing.describe("rerecord_small")


def test_dropped_runs_refuse() -> None:
    with pytest.raises(sizing.Dropped):
        sizing.require("nightly")
    assert sizing.require("gate_rerun") == 48


def test_runner_default_by_row() -> None:
    name = sizing.for_row("gate_rerun_m6")
    assert name == "gate_rerun" and sizing.get(name, "runs") == 2
    assert sizing.for_row("no_such_row") is None


def test_interval_note_only_below_five_runs() -> None:
    assert sizing.interval_note(5) is None
    note = sizing.interval_note(2, 24)
    assert note is not None and "0/2, 1/2, 2/2" in note and "wider" in note
    assert "0 or 1" in (sizing.interval_note(1) or "")


def test_units_reject_a_count_with_factors() -> None:
    with pytest.raises(ValueError):
        sizing.units({"row": "x", "cases": 2, "sessions": 3})

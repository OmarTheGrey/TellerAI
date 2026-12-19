"""Simulator specs (WP 3.4): counts from the hand-off, fixed seeds, the shifted last 80."""

from __future__ import annotations

from collections import Counter

from simulator.sessions import DEV, build_specs


def test_320_sessions() -> None:
    specs = build_specs()
    assert len(specs) == 320
    assert len({s.session_id for s in specs}) == 320


def test_fault_counts_exact() -> None:
    faults = Counter(s.fault for s in build_specs() if s.fault)
    assert faults == {
        "tool_timeout": 15, "tool_server_error": 15, "malformed_result": 10,
        "model_rate_limit": 10, "slow_model": 10, "poisoned_document": 10,
        "search_outage": 5, "duplicate_message": 5,
    }  # fmt: skip
    assert sum(faults.values()) == 80


def test_last_80_are_shifted() -> None:
    specs = build_specs()
    assert {s.segment for s in specs[:240]} == {"normal"}
    assert {s.segment for s in specs[240:]} == {"shifted"}

    def share(xs: list, attr: str, v: str) -> float:
        return sum(getattr(x, attr) == v for x in xs) / len(xs)

    assert share(specs[240:], "scenario", "S3") - share(specs[:240], "scenario", "S3") > 0.2
    assert share(specs[240:], "language", "ar") - share(specs[:240], "language", "ar") > 0.15


def test_faults_spread_over_segments_and_arms() -> None:
    specs = build_specs()
    assert Counter(s.arm for s in specs) == {"A": 160, "B": 160}
    faulty = [s for s in specs if s.fault]
    assert Counter(s.arm for s in faulty) == {"A": 40, "B": 40}
    assert Counter(s.segment for s in faulty) == {"normal": 60, "shifted": 20}


def test_same_seed_same_specs() -> None:
    assert build_specs(0) == build_specs(0)
    assert build_specs(0) != build_specs(1)


def test_no_heldout_script_used() -> None:
    dev_ids = {p.stem for p in DEV.glob("*.yaml")}
    assert {s.case_id for s in build_specs()} <= dev_ids
    assert DEV.name == "dev" and "heldout" not in str(DEV)

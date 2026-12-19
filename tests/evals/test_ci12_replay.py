"""The 12 CI cases on recorded model replies (contracts sections 3 and 19): `make check` replays
them with no miss and the same outcomes. No network beyond loopback, no key, no money."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from evals.record import replay_cases, set_path
from evals.schema import load_case

os.environ.pop("OPENAI_API_KEY", None)
ROOT = Path(__file__).resolve().parents[2]


def ci_cases() -> list[str]:
    t = yaml.safe_load((ROOT / "evals" / "thresholds.yaml").read_text(encoding="utf-8"))
    return list(t["ci_cases"])


@pytest.mark.skipif(not set_path("ci12").exists(), reason="the ci12 set is recorded in WP 2.14")
def test_ci12_replays_with_no_miss() -> None:
    from teller.recorded.store import RecordingSet

    ids = ci_cases()
    cases = [load_case(ROOT / "evals" / "cases" / "dev" / f"{i}.yaml") for i in ids]
    convs, misses = replay_cases("ci12", cases)
    assert misses == [], f"{len(misses)} recording misses; first: {misses[0] if misses else ''}"
    expected = RecordingSet(set_path("ci12")).profile["outcomes"]
    got = {c["case_id"]: {"tau_reward": c["tau_reward"], "termination": c["termination"]}
           for c in convs}  # fmt: skip
    assert got == {i: expected[i] for i in ids}

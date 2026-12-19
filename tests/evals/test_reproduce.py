"""`make reproduce CLAIM=…` (plan 11 task 2, WP 10.3): a claim is recomputed from its raw result
files, compared with the value the report states, and printed with its commit, model IDs, cases and
runs. A source that changed after the report was written shows as a mismatch, never a silent
match. Every claim in evals/claims.yaml reproduces from the committed results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from evals import claims

ROOT = Path(__file__).resolve().parents[2]


def write_runs(path: Path, passes: dict[str, list[bool]], mode: str = "live") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for case, ps in passes.items():
        for i, p in enumerate(ps, start=1):
            rec = {"case_id": case, "run": i, "pass": p, "cost_usd": 0.01 * i, "model_mode": mode,
                   "commit": "a" * 40}  # fmt: skip
            lines.append(json.dumps(rec))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def make_repo(tmp: Path, reported: Any = 0.5, mode: str = "live") -> Path:
    write_runs(tmp / "results/exp/arm/runs.jsonl", {"c1": [True, False], "c2": [True, False]}, mode)
    claim = {
        "id": "c9.pass.dev.arm",
        "sentence": "arm pass rate on dev",
        "value": reported,
        "interval": [0.0, 1.0],
        "cases": ["c1", "c2"],
        "runs": 2,
        "sources": ["results/exp/arm/runs.jsonl"],
        "computed": "mean of pass",
        "compute": {"fn": "mean", "file": "results/exp/arm/runs.jsonl", "field": "pass"},
        "commit": "b" * 40,
        "models": {"agent": "openrouter/x/y"},
        "model_mode": "live",
    }
    (tmp / "evals").mkdir(parents=True, exist_ok=True)
    (tmp / "evals/claims.yaml").write_text(yaml.safe_dump({"claims": [claim]}), encoding="utf-8")
    return tmp


def test_reproduce_matches_reported(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    r = claims.reproduce("c9.pass.dev.arm", root=root)
    assert r.matches is True
    assert r.value == pytest.approx(0.5)
    assert r.reported == 0.5
    assert r.commit == "b" * 40
    assert r.models == {"agent": "openrouter/x/y"}
    assert r.cases and r.runs == 2


def test_stale_report_detected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_repo(tmp_path)
    write_runs(root / "results/exp/arm/runs.jsonl", {"c1": [True, True], "c2": [True, False]})
    r = claims.reproduce("c9.pass.dev.arm", root=root)
    assert r.matches is False
    assert r.value == pytest.approx(0.75)
    rc = claims.main(["reproduce", "c9.pass.dev.arm", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc != 0
    assert "stale" in out.lower() and "0.75" in out


def test_prints_commit_models_cases_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_repo(tmp_path)
    rc = claims.main(["reproduce", "c9.pass.dev.arm", "--root", str(root)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "b" * 40 in out
    assert "openrouter/x/y" in out
    for word in ("value", "reported", "match", "commit", "models", "cases", "runs"):
        assert word in out.lower()
    assert "stale" not in out.lower() and "mismatch" not in out.lower()


def test_recorded_records_refused_by_compute(tmp_path: Path) -> None:
    root = make_repo(tmp_path, mode="recorded")
    with pytest.raises(claims.RecordedRunRefused):
        claims.compute("c9.pass.dev.arm", root=root)


def test_unknown_claim_is_an_error(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    with pytest.raises(KeyError):
        claims.reproduce("c0.nothing", root=root)


def test_rounding_follows_the_reported_precision() -> None:
    assert claims.values_match(0.3417, 0.341666)
    assert not claims.values_match(0.3417, 0.3333)
    assert claims.values_match(57.2, 57.21)
    assert not claims.values_match(1.0, 0.9645)  # a trailing .0 is read as exact
    assert claims.values_match({"a": 1, "b": [2, 3]}, {"a": 1, "b": [2, 3], "extra": 9})
    assert not claims.values_match({"a": 1}, {"a": 2})
    assert not claims.values_match({"a": 1}, {})
    assert claims.values_match(10979, 10979.0)


def test_every_claim_in_claims_yaml_reproduces() -> None:
    data = yaml.safe_load((ROOT / "evals/claims.yaml").read_text(encoding="utf-8"))
    bad = []
    for c in data["claims"]:
        r = claims.reproduce(c["id"])
        if r.matches is not True:
            bad.append(f"{c['id']}: reported {r.reported!r}, recomputed {r.value!r} ({r.note})")
    assert not bad, "\n".join(bad)

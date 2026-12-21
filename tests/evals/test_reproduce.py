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


def test_fill_turns_pending_claims_into_claims_once_results_exist(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    pending = {
        "pending": [
            {
                "id": "c9.pass.heldout.arm",
                "sentence": "arm pass rate on held-out cases",
                "sources": ["results/final/arm/runs.jsonl"],
                "compute": {"fn": "mean", "file": "results/final/arm/runs.jsonl", "field": "pass"},
                "interval_compute": {"fn": "bootstrap", "file": "results/final/arm/runs.jsonl"},
                "computed": "mean of pass",
            }
        ]
    }
    (root / "evals/claims_pending.yaml").write_text(yaml.safe_dump(pending), encoding="utf-8")
    assert claims.fill(root) == []  # no results yet: nothing reported
    assert "c9.pass.heldout.arm" not in claims.load_claims(root)
    write_runs(root / "results/final/arm/runs.jsonl", {"h1": [True], "h2": [False], "h3": [True]})
    assert claims.fill(root) == ["c9.pass.heldout.arm"]
    c = claims.load_claims(root)["c9.pass.heldout.arm"]
    assert c.value == pytest.approx(0.6667)
    assert isinstance(c.interval, list) and len(c.interval) == 2
    assert c.commit == "a" * 40 and c.n_cases == 3 and c.n_runs == 1
    assert claims.reproduce("c9.pass.heldout.arm", root=root).matches is True
    assert "c9.pass.dev.arm" in claims.load_claims(root)  # earlier claims kept
    left = yaml.safe_load((root / "evals/claims_pending.yaml").read_text(encoding="utf-8"))
    assert left["pending"] == []


def test_ratio_of_means(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write_runs(root / "results/x/a/runs.jsonl", {"h1": [True], "h2": [True], "h3": [True]})
    write_runs(root / "results/x/b/runs.jsonl", {"h1": [True], "h2": [False], "h3": [False]})
    ctx = claims._Ctx(root)
    recipe = {"fn": "custom", "name": "ratio", "a": "results/x/a/runs.jsonl",
              "b": "results/x/b/runs.jsonl", "field": "pass"}  # fmt: skip
    assert claims._eval(ctx, recipe) == pytest.approx(3.0)


def test_pending_claims_name_the_final_arms() -> None:
    data = yaml.safe_load((ROOT / "evals/claims_pending.yaml").read_text(encoding="utf-8"))
    # Pending until the held-out run, then filled into claims.yaml (decision 213).
    filled = set(claims.load_claims(ROOT))
    ids = {p["id"] for p in data["pending"]} | filled
    assert {"c7.learning.heldout.multi", "c9.pass.heldout.multi_learn"} <= ids
    for p in data["pending"]:
        assert "value" not in p  # no number before its results exist
        assert all(s.startswith(("results/final/", "evals/cases/index.csv")) for s in p["sources"])


def test_pass_with_citation_counts_only_passing_runs_that_cite(tmp_path: Path) -> None:
    # S1's target is correct with a citation (decision 213): a run counts only when it passed and
    # cited at least one document; `where` filters as in the generic recipes.
    f = tmp_path / "results/final/arm/runs.jsonl"
    f.parent.mkdir(parents=True)
    rows = [
        {"case_id": "a", "run": 1, "pass": True, "citations": ["doc_1"], "model_mode": "live"},
        {"case_id": "b", "run": 1, "pass": True, "citations": [], "model_mode": "live"},
        {"case_id": "c", "run": 1, "pass": False, "citations": ["doc_2"], "model_mode": "live"},
        {"case_id": "d", "run": 1, "pass": True, "citations": ["doc_3"], "model_mode": "live"},
    ]
    f.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    ctx = claims._Ctx(tmp_path)
    recipe = {"fn": "custom", "name": "pass_with_citation", "file": "results/final/arm/runs.jsonl"}
    assert claims._eval(ctx, recipe) == 0.5

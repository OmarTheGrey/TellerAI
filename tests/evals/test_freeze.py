"""`make freeze` (WP 2.11): frozen files are hashed, and a changed one fails the check (and CI)."""

from __future__ import annotations

import shutil
from pathlib import Path

from evals.freeze import check, freeze
from evals.validate import read_splits

ROOT = Path(__file__).resolve().parents[2]


def scratch_repo(tmp: Path, judge: bool = True) -> Path:
    r = tmp / "repo"
    shutil.copytree(ROOT / "evals" / "cases" / "dev", r / "evals" / "cases" / "dev")
    (r / "evals" / "splits").mkdir(parents=True)
    for name in ("tau_dev.txt", "tau_heldout.txt"):
        shutil.copyfile(ROOT / "evals" / "splits" / name, r / "evals" / "splits" / name)
    if judge:
        (r / "evals" / "judge").mkdir(parents=True)
        (r / "evals" / "judge" / "split.csv").write_text("transcript,split\nx-1,tune\n", "utf-8")
    return r


def test_freeze_covers_dev_tau_and_judge_split(tmp_path: Path) -> None:
    r = scratch_repo(tmp_path)
    freeze(r)
    frozen = read_splits(r / "evals" / "splits" / "SPLITS.sha256")
    assert sum(1 for k in frozen if k.startswith("cases/dev/")) == 24
    assert {"splits/tau_dev.txt", "splits/tau_heldout.txt", "judge/split.csv"} <= set(frozen)
    assert check(r) == []
    index = (r / "evals" / "cases" / "index.csv").read_text("utf-8").splitlines()
    assert index[0] == "id,category,scenario,hash,split" and len(index) == 25


def test_changed_dev_case_fails_check(tmp_path: Path) -> None:
    r = scratch_repo(tmp_path)
    freeze(r)
    victim = sorted((r / "evals" / "cases" / "dev").glob("*.yaml"))[0]
    victim.write_text(victim.read_text("utf-8").replace("opening:", "opening: X"), "utf-8")
    problems = check(r)
    assert len(problems) == 1 and victim.name in problems[0]
    (r / "evals" / "splits" / "tau_dev.txt").write_text("task_000\n", "utf-8")
    assert len(check(r)) == 2


def test_freeze_keeps_heldout_lines(tmp_path: Path) -> None:
    r = scratch_repo(tmp_path)
    (r / "evals" / "splits" / "SPLITS.sha256").write_text("ab  cases/heldout/h1.yaml\n", "utf-8")
    freeze(r)
    assert read_splits(r / "evals" / "splits" / "SPLITS.sha256")["cases/heldout/h1.yaml"] == "ab"


def test_repo_matches_splits() -> None:
    """In make check, so CI fails when a frozen file changes without make freeze."""
    assert check(ROOT) == []

"""The CI check on protected files (M2 review I2), on a scratch git repository."""

from __future__ import annotations

import subprocess
from pathlib import Path

from evals.protected import check


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          check=True).stdout.strip()  # fmt: skip


def commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        git(repo, "add", name)
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def scratch(tmp: Path) -> tuple[Path, str, str]:
    repo = tmp / "r"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    first = commit(repo, {"evals/thresholds.yaml": "a: 1\n", "evals/splits/SPLITS.sha256": "x\n",
                          "evals/targets.yaml": "t: 1\n"}, "first")  # fmt: skip
    revised = commit(repo, {"evals/targets.yaml": "t: 2\n", "docs/decisions/1-t.md": "x"}, "rev")
    return repo, first, revised


def test_threshold_change_needs_a_record_in_the_same_commit(tmp_path: Path) -> None:
    repo, _, revised = scratch(tmp_path)
    bad = commit(repo, {"evals/thresholds.yaml": "a: 0\n"}, "lower the bar")
    problems = check(revised, bad, repo, targets_revision=revised)
    assert len(problems) == 1 and "thresholds.yaml" in problems[0]
    good = commit(repo, {"evals/thresholds.yaml": "a: 2\n", "docs/decisions/2-x.md": "why"}, "ok")
    assert check(bad, good, repo, targets_revision=revised) == []
    splits = commit(repo, {"evals/splits/SPLITS.sha256": "y\n"}, "refreeze")
    assert "SPLITS.sha256" in check(good, splits, repo, targets_revision=revised)[0]


def test_targets_never_change_after_the_revision(tmp_path: Path) -> None:
    repo, first, revised = scratch(tmp_path)
    assert check(first, revised, repo, targets_revision=revised) == []
    again = commit(repo, {"evals/targets.yaml": "t: 3\n", "docs/decisions/3-t.md": "x"}, "again")
    assert "targets.yaml" in check(revised, again, repo, targets_revision=revised)[0]

"""The CI check on protected files (contracts section 10, "Protected files"; M2 review I2).

For every commit in BASE..HEAD:

- a commit that changes `evals/thresholds.yaml` or `evals/splits/SPLITS.sha256` must add a file
  under `docs/decisions/` in the same commit (the file's first commit is exempt);
- no commit may change `evals/targets.yaml` after its one revision, commit `2804939`.

    python -m evals.protected BASE HEAD        (make protected-check BASE=... HEAD=...)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WITH_RECORD = ("evals/thresholds.yaml", "evals/splits/SPLITS.sha256")
TARGETS = "evals/targets.yaml"
TARGETS_REVISION = "2804939"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(repo), *args],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip


def _first_commit(repo: Path, path: str) -> str:
    out = _git(repo, "log", "--format=%H", "--follow", "--", path).split()
    return out[-1] if out else ""


def check(
    base: str, head: str, repo: Path = ROOT, targets_revision: str = TARGETS_REVISION
) -> list[str]:
    problems: list[str] = []
    commits = _git(repo, "rev-list", "--reverse", f"{base}..{head}").split()
    first = {p: _first_commit(repo, p) for p in (*WITH_RECORD, TARGETS)}
    revised = _git(
        repo, "rev-parse", "--verify", "--quiet", f"{targets_revision}^{{commit}}"
    ).strip()
    for c in commits:
        changed = _git(repo, "show", "--name-status", "--format=", c).splitlines()
        names = {line.split("\t")[-1] for line in changed if line.strip()}
        added_records = [
            line.split("\t")[-1]
            for line in changed
            if line.startswith("A") and line.split("\t")[-1].startswith("docs/decisions/")
        ]
        for p in WITH_RECORD:
            if p in names and c != first[p] and not added_records:
                problems.append(f"{c[:10]} changes {p} without adding a docs/decisions/ record")
        if TARGETS in names and c not in (first[TARGETS], revised):
            problems.append(f"{c[:10]} changes {TARGETS}, which was revised once already")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: python -m evals.protected BASE HEAD")
        return 2
    problems = check(args[0], args[1])
    for p in problems:
        print(f"protected: {p}")
    print(f"protected: {len(problems)} problems in {args[0][:10]}..{args[1][:10]}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

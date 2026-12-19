"""`make freeze` (WP 2.11; contracts section 10, "Protected files").

Hashes the dev cases, the τ-bench splits, the judge split and (from M4) the retrieval split into
`evals/splits/SPLITS.sha256`, keeping the held-out lines `make seal` wrote, and writes the dev rows
of `evals/cases/index.csv`. `check()` compares every frozen file with its hash; a test in `make
check` runs it on the repo, so CI fails when a frozen file changes without a new freeze.
"""

from __future__ import annotations

import sys
from pathlib import Path

from evals.schema import CaseFormatError, load_case
from evals.validate import file_hash, read_splits

ROOT = Path(__file__).resolve().parents[1]
# Frozen paths under evals/ (besides the held-out lines make seal owns).
PREFIXES = ("cases/dev/", "splits/", "judge/", "retrieval/")
OPTIONAL = ("judge/split.csv", "retrieval/split.csv")


def frozen_files(repo: Path) -> dict[str, Path]:
    evals = repo / "evals"
    out = {f"cases/dev/{p.name}": p for p in sorted((evals / "cases" / "dev").glob("*.yaml"))}
    for name in ("tau_dev.txt", "tau_heldout.txt"):
        out[f"splits/{name}"] = evals / "splits" / name
    for rel in OPTIONAL:
        if (evals / rel).is_file():
            out[rel] = evals / rel
    return out


def freeze(repo: Path = ROOT) -> int:
    from evals.vault import read_index_rows, write_index_rows, write_splits_lines

    files = frozen_files(repo)
    current = read_splits(repo / "evals" / "splits" / "SPLITS.sha256")
    entries = {rel: file_hash(p) for rel, p in files.items()}
    stale = [k for k in current if k.startswith(PREFIXES) and k not in entries]
    path = repo / "evals" / "splits" / "SPLITS.sha256"
    if path.exists():
        path.unlink()  # rewritten whole: held-out lines kept below
    write_splits_lines(repo, "", {**{k: v for k, v in current.items()
                                     if k.startswith("cases/heldout/")}, **entries})  # fmt: skip
    rows = [r for r in read_index_rows(repo) if r["split"] != "dev"]
    for rel, p in files.items():
        if rel.startswith("cases/dev/"):
            try:
                case = load_case(p)
            except CaseFormatError:
                continue
            rows.append({"id": case.id, "category": case.category, "scenario": case.scenario,
                         "hash": entries[rel], "split": "dev"})  # fmt: skip
    write_index_rows(repo, rows)
    print(f"freeze: {len(entries)} files hashed; {len(stale)} stale lines dropped")
    return 0


def check(repo: Path = ROOT) -> list[str]:
    frozen = read_splits(repo / "evals" / "splits" / "SPLITS.sha256")
    problems = []
    for rel, h in sorted(frozen.items()):
        if not rel.startswith(PREFIXES):
            continue
        p = repo / "evals" / rel
        if not p.is_file():
            problems.append(f"{rel}: frozen but missing")
        elif file_hash(p) != h:
            problems.append(f"{rel}: changed since make freeze")
    for rel in frozen_files(repo):
        if rel not in frozen:
            problems.append(f"{rel}: not frozen (run make freeze)")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--check"]:
        problems = check()
        for p in problems:
            print(p)
        return 1 if problems else 0
    return freeze()


if __name__ == "__main__":
    sys.exit(main())

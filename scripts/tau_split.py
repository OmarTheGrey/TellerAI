"""The τ-bench split by scenario family (HANDOFF "Splitting τ-bench"; WP 1.8).

Two tasks are in the same family when their `required_documents` overlap by 60% or more, measured
as Jaccard overlap (shared documents over all documents of the two); families are the connected
groups. That reading gives the hand-off's 62 families. The families are shuffled with a fixed seed
and taken into the dev split until it holds about 30 tasks; the rest are held out. `task_102` needs
an OpenAI key for its language judge (decision 106), so without one it is left out of both.

    python scripts/tau_split.py          writes evals/splits/tau_dev.txt and tau_heldout.txt

M2 freezes and hashes the two files. From then on build sessions run only dev tasks.
"""

from __future__ import annotations

import os
import random
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evals" / "splits"
SEED = 300
DEV_TARGET = 30
DEV_SLACK = 3
OVERLAP = 0.6
JUDGED_TASK = "task_102"


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def families(docs: dict[str, set[str]], threshold: float = OVERLAP) -> list[list[str]]:
    """Connected groups of tasks whose required documents overlap by `threshold` or more."""
    ids = sorted(docs)
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            if jaccard(docs[a], docs[b]) >= threshold:
                parent[find(a)] = find(b)
    groups: dict[str, list[str]] = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    return sorted((sorted(g) for g in groups.values()), key=lambda g: g[0])


def split(
    tasks: Iterable[Any],
    *,
    seed: int = SEED,
    dev_target: int = DEV_TARGET,
    has_openai_key: bool = False,
) -> tuple[list[str], list[str]]:
    docs = {
        t.id: set(t.required_documents or [])
        for t in tasks
        if has_openai_key or t.id != JUDGED_TASK
    }
    fams = families(docs)
    random.Random(seed).shuffle(fams)
    dev: list[str] = []
    held: list[str] = []
    for fam in fams:
        if len(dev) < dev_target and len(dev) + len(fam) <= dev_target + DEV_SLACK:
            dev.extend(fam)
        else:
            held.extend(fam)
    return sorted(dev), sorted(held)


def main() -> int:
    from tau2.domains.banking_knowledge.environment import get_tasks

    has_key = bool(os.environ.get("OPENAI_API_KEY"))
    tasks = get_tasks()
    dev, held = split(tasks, has_openai_key=has_key)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tau_dev.txt").write_text("\n".join(dev) + "\n", encoding="utf-8", newline="\n")
    (OUT / "tau_heldout.txt").write_text("\n".join(held) + "\n", encoding="utf-8", newline="\n")
    n_fams = len(
        families(
            {t.id: set(t.required_documents or []) for t in tasks if has_key or t.id != JUDGED_TASK}
        )
    )
    print(f"{len(dev)} dev, {len(held)} held out, {n_fams} families, seed {SEED}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

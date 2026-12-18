"""The τ-bench split (WP 1.8): deterministic, by family, about 30 dev, task_102 left out."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from scripts.tau_split import families, split

ROOT = Path(__file__).resolve().parents[2]
os.environ.pop("OPENAI_API_KEY", None)


@pytest.fixture(scope="module")
def tasks() -> list[Any]:
    from tau2.domains.banking_knowledge.environment import get_tasks

    return list(get_tasks())


def test_split_is_deterministic(tasks: list[Any]) -> None:
    assert split(tasks) == split(list(reversed(tasks)))
    assert split(tasks, seed=1) != split(tasks)
    committed = (ROOT / "evals/splits/tau_dev.txt").read_text().split()
    assert committed == split(tasks)[0], "the committed dev split is the script's output"
    held = (ROOT / "evals/splits/tau_heldout.txt").read_text().split()
    assert held == split(tasks)[1]


def test_no_family_spans_both_splits(tasks: list[Any]) -> None:
    dev, held = split(tasks)
    docs = {t.id: set(t.required_documents or []) for t in tasks if t.id != "task_102"}
    fams = families(docs)
    assert len(fams) == 62, "the hand-off's 62 families"
    for fam in fams:
        assert set(fam) <= set(dev) or set(fam) <= set(held), fam
    assert not set(dev) & set(held)


def test_sizes_near_30_and_67(tasks: list[Any]) -> None:
    dev, held = split(tasks)
    assert 27 <= len(dev) <= 33
    assert len(dev) + len(held) == 96
    assert 63 <= len(held) <= 69


def test_task_102_left_out_without_openai_key(tasks: list[Any]) -> None:
    dev, held = split(tasks)
    assert "task_102" not in dev + held
    with_key = split(tasks, has_openai_key=True)
    assert "task_102" in with_key[0] + with_key[1]
    assert len(with_key[0]) + len(with_key[1]) == 97

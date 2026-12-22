"""τ²-bench's data is kept in the repo (decision 214): `evals/tau2-bench/` holds the benchmark's
`data/tau2/` folders exactly as the pinned commit ships them, with its licence. The runs read the
same files from the image's pinned checkout (`TAU2_DATA_DIR`); these tests prove the two copies are
byte for byte the same, so the copy in the repo is the eval set the runs used."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VENDORED = ROOT / "evals/tau2-bench"
PINNED = "d92229001ad574251e4696545abcae1e74c3edaf"
# The data folders the images check out (docker/dev.Dockerfile, decision 102).
KEPT = (
    "domains/banking_knowledge",
    "domains/mock",
    "benchmarks",
    "judge_catalog",
    "task_subsets",
    "multilingual/en",
)


def _files(base: Path) -> dict[str, str]:
    out = {}
    for folder in KEPT:
        for p in sorted((base / folder).rglob("*")):
            if p.is_file():
                out[p.relative_to(base).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _upstream() -> Path:
    d = os.environ.get("TAU2_DATA_DIR")
    if not d or not Path(d, "tau2").is_dir():
        pytest.skip("no pinned tau2-bench checkout (TAU2_DATA_DIR); runs in the dev image")
    return Path(d)


def test_banking_tasks_are_in_the_repo() -> None:
    tasks = json.loads(
        (VENDORED / "data/tau2/domains/banking_knowledge/tasks.json").read_text("utf-8")
    )
    assert len(tasks) >= 96
    assert (VENDORED / "data/tau2/domains/banking_knowledge/db.json").is_file()
    assert (VENDORED / "LICENSE").read_text("utf-8").startswith("MIT License")
    assert PINNED in (VENDORED / "README.md").read_text("utf-8")


def test_vendored_copy_matches_the_pinned_checkout_byte_for_byte() -> None:
    up = _upstream()
    ours, theirs = _files(VENDORED / "data/tau2"), _files(up / "tau2")
    assert set(ours) == set(theirs), {
        "missing": sorted(set(theirs) - set(ours))[:10],
        "extra": sorted(set(ours) - set(theirs))[:10],
    }
    changed = [k for k in ours if ours[k] != theirs[k]]
    assert not changed, changed[:10]
    assert (VENDORED / "LICENSE").read_bytes() == (up.parent / "LICENSE").read_bytes()


def test_every_split_task_is_in_the_vendored_tasks() -> None:
    tasks = json.loads(
        (VENDORED / "data/tau2/domains/banking_knowledge/tasks.json").read_text("utf-8")
    )
    ids = {t["id"] for t in tasks}
    for name in ("tau_dev.txt", "tau_heldout.txt"):
        listed = [x.strip() for x in (ROOT / "evals/splits" / name).read_text("utf-8").splitlines()]
        listed = [x for x in listed if x and not x.startswith("#")]
        assert listed and set(listed) <= ids, name


def test_agent_code_never_reads_the_vendored_copy() -> None:
    # The agent and hosts read the benchmark through TAU2_DATA_DIR only; the copy is for readers.
    hits = [
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "src").rglob("*.py")
        if "tau2-bench/data" in p.read_text("utf-8")
    ]
    assert not hits, hits

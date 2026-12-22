"""The fresh test set (decision 216): frozen before it runs, held to the held-out set's rules."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from evals import fresh

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "evals" / "cases" / "dev"


def _round(tmp: Path, name: str, solved: bool) -> Path:
    """A round whose one case is a dev case under another ID."""
    kit, solve = tmp / "r" / "kit" / "cases", tmp / "r" / "solve" / "solutions"
    kit.mkdir(parents=True)
    solve.mkdir(parents=True)
    text = (DEV / f"{name}.yaml").read_text(encoding="utf-8").replace(f"id: {name}", "id: fr_x", 1)
    (kit / "fr_x.yaml").write_text(text, encoding="utf-8")
    if solved:
        src = ROOT / "evals" / "cases" / "dev_solutions" / f"{name}.yaml"
        body = src.read_text(encoding="utf-8").replace(f"id: {name}", "id: fr_x", 1)
        (solve / "fr_x.yaml").write_text(body, encoding="utf-8")
    return tmp / "r"


def test_a_near_copy_of_a_dev_case_is_rejected(tmp_path: Path) -> None:
    m = fresh.check([_round(tmp_path, "dev_freeze_misplaced_card", True)], tmp_path / "out")
    assert m["kept"] == 0 and "near-copy" in " ".join(m["rejected"]["fr_x"])


def test_a_case_without_a_blind_solve_is_rejected(tmp_path: Path) -> None:
    m = fresh.check([_round(tmp_path, "dev_freeze_misplaced_card", False)], tmp_path / "out")
    assert "no blind solve" in " ".join(m["rejected"]["fr_x"])


def test_the_set_is_frozen_once(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="already frozen"):
        fresh.check([], tmp_path)


@pytest.mark.skipif(not (fresh.FRESH / "manifest.json").exists(), reason="no fresh set yet")
def test_a_changed_case_is_refused(tmp_path: Path) -> None:
    assert (
        len(fresh.fresh_cases())
        == json.loads((fresh.FRESH / "manifest.json").read_text(encoding="utf-8"))["kept"]
    )
    shutil.copytree(fresh.FRESH, tmp_path / "f")
    first = next((tmp_path / "f" / "cases").glob("*.yaml"))
    first.write_text(first.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed after it was frozen"):
        fresh.fresh_cases(tmp_path / "f")

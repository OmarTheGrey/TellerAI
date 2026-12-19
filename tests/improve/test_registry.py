"""The prompt registry (plan 09 task 4; contracts section 15): a release writes its manifest and the
hash of its folder; a released folder that changes, or loses its manifest, is reported; the real
`prompts/` folder passes (this is the check `make check` runs)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from teller.improve import registry
from teller.improve.registry import ReleaseRefused, release, verify_released

AGENT_FILES = ("planner.md", "reader.md", "executor.md", "verifier.md", "single.md")


def _folder(root: Path, version: str, text: str = "x") -> Path:
    d = root / version
    d.mkdir(parents=True)
    for name in AGENT_FILES:
        (d / name).write_text(f"{name} {text}\n", encoding="utf-8")
    (d / "notices.yaml").write_text("empty: nothing\n", encoding="utf-8")
    return d


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "prompts"
    _folder(r, "v001")
    release("v001", None, "first", None, root=r, models={"planner": "m"})
    return r


def test_release_writes_manifest_and_hash(root: Path) -> None:
    _folder(root, "v002", "changed")
    path = release(
        "v002",
        "v001",
        "a better planner",
        "docs/rca/01-x.md",
        root=root,
        models={"planner": "openrouter/a/b"},
    )
    assert path == root / "v002" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == "v002" and data["parent"] == "v001"
    assert data["content_hash"] == registry.folder_hash("v002", root=root)
    assert data["analysis"] == "docs/rca/01-x.md"
    ledger = json.loads((root / registry.LEDGER).read_text(encoding="utf-8"))
    assert ledger["v002"]["hash"] == data["content_hash"]
    assert verify_released(root) == []


def test_manifest_has_every_field(root: Path) -> None:
    snap = root / "memory" / "snapshot-abc.json"
    snap.parent.mkdir()
    snap.write_text('{"lessons": [], "exemplars": []}\n', encoding="utf-8")
    _folder(root, "v002", "y")
    path = release(
        "v002",
        "v001",
        "why",
        None,
        root=root,
        models={"planner": "m"},
        lessons_snapshot=snap,
        scores={"before": 0.3, "after": 0.4},
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    for field in registry.FIELDS:
        assert field in data, field
    assert data["scores"] == {"before": 0.3, "after": 0.4}
    assert data["lessons_snapshot"]["path"] == "memory/snapshot-abc.json"
    assert len(data["lessons_snapshot"]["sha256"]) == 64


def test_changed_release_detected(root: Path) -> None:
    (root / "v001" / "planner.md").write_text("an edit after release\n", encoding="utf-8")
    assert verify_released(root) == ["v001"]


def test_deleted_manifest_or_folder_detected(root: Path) -> None:
    (root / "v001" / "manifest.json").unlink()
    assert verify_released(root) == ["v001"]


def test_added_file_detected(root: Path) -> None:
    (root / "v001" / "extra.md").write_text("new\n", encoding="utf-8")
    assert verify_released(root) == ["v001"]


def test_released_version_cannot_be_released_again(root: Path) -> None:
    with pytest.raises(ReleaseRefused, match="already released"):
        release("v001", None, "again", None, root=root, models={})


def test_parent_must_be_released(root: Path) -> None:
    _folder(root, "v002")
    _folder(root, "v003")
    with pytest.raises(ReleaseRefused, match="parent"):
        release("v003", "v002", "parent is a draft", None, root=root, models={})


def test_incomplete_agent_prompts_refused(root: Path) -> None:
    d = _folder(root, "v002")
    (d / "reader.md").unlink()
    with pytest.raises(ReleaseRefused, match="reader.md"):
        release("v002", "v001", "missing one", None, root=root, models={})


def test_line_endings_do_not_change_the_hash(root: Path) -> None:
    p = root / "v001" / "planner.md"
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    assert verify_released(root) == []


def test_no_released_version_changed() -> None:
    """The real prompts folder: every released version still matches its recorded hash."""
    assert verify_released() == []
    ledger = json.loads((registry.PROMPTS_DIR / registry.LEDGER).read_text(encoding="utf-8"))
    for v in ("v000", "v001", "v002", "v003"):
        assert v in ledger, f"{v} is released and must be in {registry.LEDGER}"

"""The prompt registry (contracts section 15; HANDOFF "Versioned prompts"; plan 09 task 4).

A prompt version is a folder `prompts/vNNN/`. It is a draft until `release` writes its
`manifest.json`: parent, reason, linked analysis, model IDs, lesson snapshot (path and hash), scores
before and after, and `content_hash`, the hash of every other file in the folder
(`teller.prompts.folder_hash`, line endings normalized). Released versions never change.

`prompts/RELEASED.json` lists every released version with its hash. v000 to v002 were released
before the registry existed and have no manifest; adding one would change a released folder, so
they are pinned there by hash alone (decision 190). `verify_released()` reports every version whose
folder no longer matches: an edited, added or removed file, a lost manifest, a lost folder.
`make check` runs it (`tests/improve/test_registry.py::test_no_released_version_changed`).

    python -m teller.improve.registry verify
    python -m teller.improve.registry release VERSION --parent vNNN --reason "..." [--analysis P]
        [--lessons prompts/memory/snapshot-<hash>.json] [--before X --after Y]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from teller.prompts import MANIFEST, PROMPTS_DIR
from teller.prompts import folder_hash as _folder_hash

LEDGER = "RELEASED.json"
FIELDS = (
    "version",
    "parent",
    "reason",
    "analysis",
    "models",
    "lessons_snapshot",
    "scores",
    "content_hash",
)
AGENT_PROMPTS = ("planner.md", "reader.md", "executor.md", "verifier.md")
_VERSION = re.compile(r"^v\d{3}$")


class ReleaseRefused(ValueError):
    """The release would break a registry rule. Nothing was written."""


def folder_hash(version: str, root: Path = PROMPTS_DIR) -> str:
    return _folder_hash(version, root)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_ledger(root: Path = PROMPTS_DIR) -> dict[str, dict[str, Any]]:
    p = root / LEDGER
    if not p.is_file():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if _VERSION.match(k)}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def current_models() -> dict[str, str]:
    """Each agent role's model ID from the settings; a role with no model set is recorded by the
    name of the variable that would hold it."""
    from teller.config import ROLE_VARS, Settings

    try:
        s = Settings()
    except Exception:  # noqa: BLE001 - an unreadable .env still lets a release record names
        return {r: ROLE_VARS[r] for r in ("planner", "reader", "executor", "verifier", "single")}
    roles = ("planner", "reader", "executor", "verifier", "single", "reflection")
    return {r: s.model_for(r) or ROLE_VARS[r] for r in roles}


def _snapshot(path: Path | None, root: Path) -> dict[str, str] | None:
    if path is None:
        return None
    p = Path(path)
    if not p.is_absolute():
        p = (root / p) if (root / p).is_file() else p.resolve()
    if not p.is_file():
        raise ReleaseRefused(f"no lesson snapshot at {path}")
    try:
        rel = p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as e:
        raise ReleaseRefused(f"the lesson snapshot must live under {root}, not {p}") from e
    return {"path": rel, "sha256": file_sha256(p)}


def release(
    version: str,
    parent: str | None,
    reason: str,
    analysis: str | None = None,
    *,
    models: dict[str, str] | None = None,
    lessons_snapshot: Path | None = None,
    scores: dict[str, Any] | None = None,
    root: Path = PROMPTS_DIR,
) -> Path:
    """Release a draft folder: write its manifest and add it to the ledger. Returns the manifest's
    path. Refuses a bad name, a version already released, a parent that isn't released, and a
    multi-agent folder missing one of the four agents' prompts."""
    if not _VERSION.match(version):
        raise ReleaseRefused(f"{version!r} is not a version name like v004")
    folder = root / version
    if not folder.is_dir():
        raise ReleaseRefused(f"no folder {folder}")
    ledger = read_ledger(root)
    if version in ledger or (folder / MANIFEST).exists():
        raise ReleaseRefused(f"{version} is already released; released versions never change")
    if parent is not None and parent not in ledger:
        raise ReleaseRefused(f"parent {parent} is not a released version")
    if not reason.strip():
        raise ReleaseRefused("a release states its reason")
    if not (folder / "single.md").is_file():
        raise ReleaseRefused(f"{version} has no single.md")
    present = [n for n in AGENT_PROMPTS if (folder / n).is_file()]
    if present and len(present) != len(AGENT_PROMPTS):
        missing = [n for n in AGENT_PROMPTS if n not in present]
        raise ReleaseRefused(f"{version} is missing {', '.join(missing)}")
    sc = {"before": None, "after": None}
    sc.update(scores or {})
    manifest = {
        "version": version,
        "parent": parent,
        "reason": reason.strip(),
        "analysis": analysis,
        "models": models if models is not None else current_models(),
        "lessons_snapshot": _snapshot(lessons_snapshot, root),
        "scores": sc,
        "content_hash": folder_hash(version, root),
    }
    path = folder / MANIFEST
    _write_json(path, manifest)
    ledger[version] = {"hash": manifest["content_hash"], "manifest": True}
    _write_json(root / LEDGER, dict(sorted(ledger.items())))
    return path


def verify_released(root: Path = PROMPTS_DIR) -> list[str]:
    """Versions whose released content no longer matches. Empty when every release is intact."""
    bad: list[str] = []
    ledger = read_ledger(root)
    for version, entry in sorted(ledger.items()):
        folder = root / version
        if not folder.is_dir():
            bad.append(version)
            continue
        ok = folder_hash(version, root) == entry.get("hash")
        if entry.get("manifest"):
            m = folder / MANIFEST
            if not m.is_file():
                ok = False
            else:
                data = json.loads(m.read_text(encoding="utf-8"))
                ok = ok and data.get("content_hash") == entry.get("hash")
                ok = ok and data.get("version") == version
        if not ok:
            bad.append(version)
    # A folder with a manifest that the ledger doesn't list was released outside the registry.
    for m in sorted(root.glob(f"v*/{MANIFEST}")):
        if m.parent.name not in ledger and m.parent.name not in bad:
            bad.append(m.parent.name)
    return sorted(bad)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m teller.improve.registry")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    r = sub.add_parser("release")
    r.add_argument("version")
    r.add_argument("--parent", required=True)
    r.add_argument("--reason", required=True)
    r.add_argument("--analysis", default=None)
    r.add_argument("--lessons", default=None)
    r.add_argument("--before", type=float, default=None)
    r.add_argument("--after", type=float, default=None)
    a = p.parse_args(argv)
    if a.cmd == "verify":
        bad = verify_released()
        for v in bad:
            print(f"registry: {v} no longer matches its release")
        print(f"registry: {len(read_ledger())} released versions, {len(bad)} changed")
        return 1 if bad else 0
    try:
        path = release(
            a.version,
            a.parent,
            a.reason,
            a.analysis,
            lessons_snapshot=Path(a.lessons) if a.lessons else None,
            scores={"before": a.before, "after": a.after},
        )
    except ReleaseRefused as e:
        print(f"registry: refused: {e}", file=sys.stderr)
        return 2
    print(f"registry: released {a.version} ({path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

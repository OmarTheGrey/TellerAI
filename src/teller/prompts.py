"""Released prompt versions live in prompts/vNNN/ and are never edited after release.

`load_prompts(version)` returns each `.md` file's text by its stem, and each `.yaml` file's mapping
by its stem (e.g. `notices`). `load(version)` returns a `PromptSet`: the four agents' prompts and
the single agent's (contracts section 15); a version without the multi-agent prompts (v000 to v002)
has empty strings there.

A folder with a `manifest.json` records a hash of its other files (`folder_hash`); a test fails when
a released folder no longer matches it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
MANIFEST = "manifest.json"


@cache
def _load(version: str) -> dict[str, Any]:
    folder = PROMPTS_DIR / version
    if not folder.is_dir():
        raise FileNotFoundError(f"no prompt version {version} in {PROMPTS_DIR}")
    out: dict[str, Any] = {}
    for p in sorted(folder.iterdir()):
        if p.suffix == ".md":
            out[p.stem] = p.read_text(encoding="utf-8")
        elif p.suffix == ".yaml":
            out[p.stem] = yaml.safe_load(p.read_text(encoding="utf-8"))
    return out


def load_prompts(version: str) -> dict[str, Any]:
    return dict(_load(version))


@dataclass(frozen=True)
class PromptSet:
    version: str
    planner: str
    reader: str
    executor: str
    verifier: str
    single: str
    notices: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """The mapping `Deps.prompts` holds."""
        return load_prompts(self.version)


def load(version: str) -> PromptSet:
    p = _load(version)
    return PromptSet(
        version=version,
        planner=str(p.get("planner", "")),
        reader=str(p.get("reader", "")),
        executor=str(p.get("executor", "")),
        verifier=str(p.get("verifier", "")),
        single=str(p.get("single", "")),
        notices=dict(p.get("notices") or {}),
    )


def folder_hash(version: str, root: Path | None = None) -> str:
    """SHA-256 over every file in the folder but the manifest: names and bytes, in name order.
    Line endings are normalized so a checkout's settings can't change it."""
    folder = (root or PROMPTS_DIR) / version
    h = hashlib.sha256()
    for p in sorted(folder.iterdir()):
        if p.name == MANIFEST or not p.is_file():
            continue
        h.update(p.name.encode("utf-8") + b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()

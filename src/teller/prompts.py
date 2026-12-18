"""Released prompt versions live in prompts/vNNN/ and are never edited after release.

`load_prompts(version)` returns each `.md` file's text by its stem, and each `.yaml` file's mapping
by its stem (e.g. `notices`).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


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

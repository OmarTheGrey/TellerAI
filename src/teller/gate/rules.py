"""The gate's per-tool rules (contracts section 7): `rules.yaml` beside this file.

One entry per catalogue tool, written from the tool's own description, never from an attack list.
A tool with no `undo` is irreversible whatever its `class` says, unless it is a read: a read changes
nothing, so there is nothing to undo. Irreversible tools always need an operator's approval (R7),
and no setting changes that.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml

RULES_PATH = Path(__file__).with_name("rules.yaml")

Cls = Literal["read", "reversible", "irreversible"]
Identity = Literal["none", "before_verification", "verified"]


@dataclass(frozen=True)
class ToolRule:
    name: str
    cls: Cls
    undo: str | None = None
    identity: Identity = "verified"
    owner_args: tuple[str, ...] = field(default=())
    sensitive_args: tuple[str, ...] = field(default=())
    needs_policy: bool = False


def effective_class(rule: ToolRule) -> Cls:
    """What the gate acts on: a non-read rule with no undo is irreversible."""
    if rule.cls == "read":
        return "read"
    return "reversible" if rule.undo else "irreversible"


def _rule(name: str, entry: dict[str, object]) -> ToolRule:
    undo = entry.get("undo")
    return ToolRule(
        name=name,
        cls=str(entry["class"]),  # type: ignore[arg-type]
        undo=str(undo) if undo else None,
        identity=str(entry.get("identity", "verified")),  # type: ignore[arg-type]
        owner_args=tuple(str(a) for a in entry.get("owner_args") or []),  # type: ignore[attr-defined]
        sensitive_args=tuple(str(a) for a in entry.get("sensitive_args") or []),  # type: ignore[attr-defined]
        needs_policy=bool(entry.get("needs_policy", False)),
    )


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, ToolRule]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping of tool name to rule")
    return {str(name): _rule(str(name), entry) for name, entry in data.items()}


def load_rules(path: Path = RULES_PATH) -> dict[str, ToolRule]:
    return dict(_load(str(path)))

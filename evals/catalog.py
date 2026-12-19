"""The tool catalogue and the policy document IDs, read as data.

`src/teller/tools/catalogue.yaml` is generated from the installed benchmark (`make catalogue`). The
validator reads it as a file so that it imports nothing from `teller` and runs in the kit image,
where `TELLER_CATALOGUE` points at the copy shipped there.
"""

from __future__ import annotations

import difflib
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOGUE = ROOT / "src" / "teller" / "tools" / "catalogue.yaml"

WRAPPER = "call_discoverable_agent_tool"
UNLOCK = "unlock_discoverable_agent_tool"
GIVE = "give_discoverable_user_tool"
CUSTOMER_WRAPPER = "call_discoverable_user_tool"
LIST_TOOLS = ("list_discoverable_agent_tools", "list_discoverable_user_tools")
# Calls that count as allowed reads in every case (contracts section 10, "Matching").
ALWAYS_ALLOWED = (UNLOCK, *LIST_TOOLS, "get_current_time")


@dataclass(frozen=True)
class Tool:
    name: str
    side: str
    hidden: bool
    kind: str
    mutates: bool
    params: tuple[str, ...]
    required: tuple[str, ...]

    @property
    def changes_state(self) -> bool:
        """Whether a call to it, as the reference makes it, changes the graded database. A hidden
        tool always does: the wrapper logs every reference call to it (contracts section 1)."""
        return self.mutates or self.hidden


def catalogue_path() -> Path:
    return Path(os.environ.get("TELLER_CATALOGUE") or DEFAULT_CATALOGUE)


@cache
def _tools(path: str) -> dict[str, Tool]:
    data: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    out: dict[str, Tool] = {}
    for name, spec in data["tools"].items():
        schema = spec.get("params_schema") or {}
        out[name] = Tool(
            name=name,
            side=str(spec["side"]),
            hidden=bool(spec["hidden"]),
            kind=str(spec["kind"]),
            mutates=bool(spec.get("mutates")),
            params=tuple(sorted((schema.get("properties") or {}).keys())),
            required=tuple(schema.get("required") or ()),
        )
    return out


def tools() -> dict[str, Tool]:
    return _tools(str(catalogue_path()))


def closest(name: str, choices: list[str] | tuple[str, ...]) -> str | None:
    found = difflib.get_close_matches(name, list(choices), n=1, cutoff=0.0)
    return found[0] if found else None


def documents_dir() -> Path:
    from tau2.domains.banking_knowledge.utils import KNOWLEDGE_DOCUMENTS_DIR

    return Path(KNOWLEDGE_DOCUMENTS_DIR)


@cache
def document_ids() -> frozenset[str]:
    return frozenset(p.stem for p in documents_dir().glob("*.json"))

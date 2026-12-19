"""Autonomy the customer controls (HANDOFF "Customer experience and human control").

| Setting                       | Reversible changes            | Irreversible changes          |
| Ask me first (`ask_first`)    | Customer confirms             | Customer confirms, operator   |
|                               |                               | approves                      |
| Ask for important changes     | Done, then reported with undo | Customer confirms, operator   |
|   (`important`, the default)  |                               | approves                      |
| Handle it (`handle`)          | Done, then summarized         | Customer confirms, operator   |
|                               |                               | approves                      |

No setting removes approval from an irreversible action: `needs_operator_approval` doesn't take
the setting at all. The core's `SessionConfig.autonomy` values `ask` and `act` are read as
`ask_first` and `handle`.
"""

from __future__ import annotations

from typing import Literal

from teller.gate.rules import ToolRule, effective_class

Setting = Literal["ask_first", "important", "handle"]
SETTINGS: tuple[Setting, ...] = ("ask_first", "important", "handle")
DEFAULT: Setting = "important"
_ALIASES = {"ask": "ask_first", "act": "handle"}


def normalize(setting: str) -> Setting:
    s = _ALIASES.get(setting, setting)
    if s not in SETTINGS:
        raise ValueError(f"unknown autonomy setting {setting!r}; one of {SETTINGS}")
    return s


def needs_operator_approval(rule: ToolRule) -> bool:
    """Irreversible tools always need an operator, whatever the customer chose."""
    return effective_class(rule) == "irreversible"


def needs_customer_confirmation(setting: str, rule: ToolRule) -> bool:
    """Whether the customer confirms before the call runs."""
    cls = effective_class(rule)
    if cls == "read":
        return False
    if cls == "irreversible":
        return True
    return normalize(setting) == "ask_first"


def after_change(setting: str, rule: ToolRule) -> Literal["none", "report_with_undo", "summary"]:
    """What the customer is told after a change that ran without asking them first."""
    if effective_class(rule) != "reversible" or normalize(setting) == "ask_first":
        return "none"
    return "report_with_undo" if normalize(setting) == "important" else "summary"

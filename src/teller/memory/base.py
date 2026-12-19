"""What the three stores share: the expiry settings, a clock tests can replace, and the refusal."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
Clock = Callable[[], datetime]


class MemoryRefused(ValueError):
    """A write the memory rules don't allow. Nothing was written."""


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class MemoryRules:
    conversation_days: int = 30
    customer_days: int = 90
    lesson_idle_days: int = 60
    lessons_per_plan: int = 3
    exemplars_per_plan: int = 2
    copy_chars: int = 40
    match_min_words: int = 2

    @classmethod
    def from_config(cls, path: Path = LIMITS_FILE) -> MemoryRules:
        data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")).get("memory") or {}
        return cls(**{k: int(v) for k, v in data.items() if k in cls.__dataclass_fields__})


def personal_data(text: str) -> bool:
    """Whether the redactor would change the text: a pattern such as a phone, e-mail or long
    digit run, or a value from the current customer's record."""
    from teller.guards.redact import redact

    return redact(text) != text

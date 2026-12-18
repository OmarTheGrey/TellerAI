"""What the graph is given instead of importing it: the model client, the gate, the limits, the
released prompts, a clock (turn timing only; never enters a prompt), the tool schemas the model
sees, and the bank policy text."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from teller.core.limits import Limits

if TYPE_CHECKING:
    from teller.gate.policy import Gate
    from teller.llm import LLM


@dataclass
class Deps:
    llm: LLM
    gate: Gate
    limits: Limits
    prompts: dict[str, Any]
    clock: Callable[[], float] = time.monotonic
    tools: list[dict[str, Any]] = field(default_factory=list)
    policy: str = ""

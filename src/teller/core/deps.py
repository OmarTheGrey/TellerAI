"""What the graph is given instead of importing it: the model client, the gate, the limits, the
released prompts, a clock (turn timing only; never enters a prompt), the tool schemas the model
sees, the bank policy text, the gate-token signer and the context budget."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from teller.core.context import Budget, ContextBudget
from teller.core.limits import Limits
from teller.core.types import ToolCall

if TYPE_CHECKING:
    from teller.core.agents.common import MultiConfig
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
    # Mints the gate token for a call the gate allowed: (call, verified customer) -> token. The host
    # supplies it (it holds the key and the clock); the core calls it only after an allow verdict.
    signer: Callable[[ToolCall, str | None], str | None] | None = None
    budget: Budget | None = None  # the context budget; None reads limits.yaml
    # The multi-agent pattern only (plan 06): its settings (None reads limits.yaml `multi_agent`)
    # and the planner's lessons and exemplars for a request, best match first (M4/M8 supply them).
    multi: MultiConfig | None = None
    sections: ContextBudget | None = None  # the shares of each call; None reads limits.yaml
    lessons: Callable[[str], list[str]] | None = None
    # M6. The reviewed-document list the gate's context marks documents with (M4's manifest, or
    # the benchmark's documents); None uses the gate's own list when it has one.
    reviewed: Any = None
    # M6. Consumes the operator's approval for (thread, call hash) once: True when a granted,
    # unexpired, unused approval matched. Hosts with an approval store supply it.
    consume_approval: Callable[[str, str], bool] | None = None

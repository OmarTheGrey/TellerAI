"""Orchestration limits (HANDOFF "Orchestration limits"). Values come from src/teller/limits.yaml.

| Limit                         | When reached                                       |
| 40 tool calls a customer turn | escalate                                           |
| 80 tool calls a conversation  | escalate                                           |
| 3 identical calls             | stop the loop, replan                              |
| 10 searches a customer turn   | refuse more searches, with a note (prompts v009 on) |
| 2 replans a step              | escalate (the third replan)                        |
| 45 s a model call             | retry once, then the fallback model (teller.llm)   |
| 120 s a customer turn         | escalate (a progress message can't be sent mid-turn |
|                               | in the benchmark host)                             |
| spend cap a conversation      | escalate                                           |
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
KINDS = (
    "tool_calls_per_turn",
    "tool_calls_per_conversation",
    "identical_calls",
    "replans_per_step",
    "model_call_s",
    "turn_s",
    "spend_per_conversation_usd",
)


class LimitReached(Exception):
    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class Limits:
    tool_calls_per_turn: int
    tool_calls_per_conversation: int
    identical_calls: int
    replans_per_step: int
    model_call_s: float
    model_retries: int
    turn_s: float
    spend_per_conversation_usd: float
    searches_per_turn: int = 10

    @classmethod
    def from_config(cls, path: Path = LIMITS_FILE, **overrides: Any) -> Limits:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))["orchestration"]
        data.update(overrides)
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})

    def check_turn_calls(self, made: int, adding: int) -> None:
        if made + adding > self.tool_calls_per_turn:
            raise LimitReached(
                "tool_calls_per_turn", f"{made + adding} > {self.tool_calls_per_turn}"
            )

    def check_conversation_calls(self, made: int, adding: int) -> None:
        if made + adding > self.tool_calls_per_conversation:
            raise LimitReached(
                "tool_calls_per_conversation",
                f"{made + adding} > {self.tool_calls_per_conversation}",
            )

    def is_repeat(self, seen_before: int) -> bool:
        """True when this call would be the Nth identical one (N = identical_calls)."""
        return seen_before + 1 >= self.identical_calls

    def check_replans(self, replans: int) -> None:
        if replans > self.replans_per_step:
            raise LimitReached("replans_per_step", f"{replans} > {self.replans_per_step}")

    def check_turn_time(self, elapsed_s: float) -> None:
        if elapsed_s > self.turn_s:
            raise LimitReached("turn_s", f"{elapsed_s:.0f} s > {self.turn_s:g} s")

    def check_spend(self, spent_usd: float) -> None:
        if spent_usd >= self.spend_per_conversation_usd:
            raise LimitReached(
                "spend_per_conversation_usd",
                f"${spent_usd:.4f} >= ${self.spend_per_conversation_usd:.4f}",
            )


class ModelFailure(RuntimeError):
    """A model call that failed after its retries and fallback. The core escalates on it instead
    of crashing; the model client's ModelUnavailable is one. `cost_usd` is what the failed attempts
    were still billed (a reply cut off at max_tokens costs money)."""

    def __init__(self, message: str, cost_usd: float = 0.0) -> None:
        super().__init__(message)
        self.cost_usd = cost_usd

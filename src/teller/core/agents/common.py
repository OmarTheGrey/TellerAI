"""What the four agents share: their settings, one metered model call, and reading a JSON reply.

`call_model` is the only place an agent calls the model client. It passes what is left of the
conversation's spend cap, adds the reply's tokens and cost to the node's `usage` (in total and per
role), and records the largest prompt it built. A failed call still adds what it was billed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import yaml

from teller.core.context import LIMITS_FILE, estimate_tokens
from teller.core.limits import ModelFailure

if TYPE_CHECKING:
    from teller.core.deps import Deps
    from teller.llm import Reply

_OBJECT = re.compile(r"\{.*\}", re.S)


@dataclass(frozen=True)
class MultiConfig:
    """`limits.yaml` `multi_agent`."""

    prompt_version: str
    spend_per_conversation_usd: float
    tool_selection: Literal["step", "all"]
    max_fact_chars: int
    max_facts_per_read: int
    reader_passage_chars: int
    status_chars: int
    summary_chars: int
    free_text_min_words: int
    free_text_fields: tuple[str, ...]

    @classmethod
    def from_config(cls, path: Path = LIMITS_FILE, **overrides: Any) -> MultiConfig:
        data = dict(yaml.safe_load(path.read_text(encoding="utf-8"))["multi_agent"])
        data.update(overrides)
        data["free_text_fields"] = tuple(str(f).lower() for f in data["free_text_fields"])
        return cls(**{k: data[k] for k in cls.__dataclass_fields__})


def new_usage(usage: dict[str, Any]) -> dict[str, Any]:
    """A copy a node may change; `by_role` is copied one level deeper."""
    out = dict(usage)
    out["by_role"] = {k: dict(v) for k, v in (usage.get("by_role") or {}).items()}
    return out


def _charge(usage: dict[str, Any], role: str, reply: Reply | None, cost: float) -> None:
    by = usage.setdefault("by_role", {}).setdefault(
        role, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
    )
    by["calls"] += 1
    usage["cost_usd"] = round(float(usage.get("cost_usd", 0.0)) + cost, 8)
    by["cost_usd"] = round(by["cost_usd"] + cost, 8)
    if reply is not None:
        p = int(reply.usage.get("prompt_tokens", 0))
        c = int(reply.usage.get("completion_tokens", 0))
        usage["model_calls"] = int(usage.get("model_calls", 0)) + 1
        usage["prompt_tokens"] = int(usage.get("prompt_tokens", 0)) + p
        usage["completion_tokens"] = int(usage.get("completion_tokens", 0)) + c
        by["prompt_tokens"] += p
        by["completion_tokens"] += c


def call_model(
    deps: Deps,
    role: str,
    messages: list[dict[str, Any]],
    *,
    usage: dict[str, Any],
    cap_usd: float,
    tools: list[dict[str, Any]] | None = None,
    schema: type | None = None,
) -> Reply:
    """One model call for an agent. Raises `LimitReached` (spend) or `ModelFailure` like the
    client does; the caller's node turns either into an escalation."""
    estimate = estimate_tokens(messages) + (estimate_tokens(tools) if tools else 0)
    usage["max_prompt_estimate"] = max(int(usage.get("max_prompt_estimate", 0)), estimate)
    left = cap_usd - float(usage.get("cost_usd", 0.0))
    try:
        reply = deps.llm.complete(role, messages, tools=tools, schema=schema, max_cost_usd=left)
    except ModelFailure as e:
        _charge(usage, role, None, float(e.cost_usd))
        raise
    _charge(usage, role, reply, float(reply.cost_usd))
    return reply


def parse_json(reply: Reply) -> dict[str, Any] | None:
    """The JSON object in a reply: the client's parsed value, else the first {...} in its text."""
    parsed = getattr(reply, "parsed", None)
    if parsed is not None:
        if hasattr(parsed, "model_dump"):
            out = parsed.model_dump()
            return out if isinstance(out, dict) else None
        return parsed if isinstance(parsed, dict) else None
    text = reply.text or ""
    for candidate in (text.strip(), *(m.group(0) for m in _OBJECT.finditer(text))):
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def fact_dicts(facts: list[Any]) -> list[dict[str, Any]]:
    return [f.model_dump() if hasattr(f, "model_dump") else dict(f) for f in facts]

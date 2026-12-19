"""A scripted model for core tests: no network, no key, deterministic."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from teller.core.deps import Deps
from teller.core.limits import LimitReached, Limits
from teller.gate.policy import AllowAllGate, Gate
from teller.llm import Reply
from teller.prompts import load_prompts
from teller.tools.catalogue import load_catalogue, openai_schema
from teller.tools.schemas import SEARCH_POLICY_SCHEMA

Script = Reply | Callable[[list[dict[str, Any]]], Reply]


def say(text: str, cost: float = 0.001) -> Reply:
    return Reply(
        text=text,
        tool_calls=[],
        usage={"prompt_tokens": 10, "completion_tokens": 5},
        cost_usd=cost,
        model="scripted",
        latency_s=0.0,
    )


_n = [0]


def call(*calls: tuple[str, dict[str, Any]], text: str | None = None, cost: float = 0.001) -> Reply:
    out = []
    for name, args in calls:
        _n[0] += 1
        out.append({"id": f"call_{_n[0]}", "name": name, "arguments": args})
    return Reply(
        text=text,
        tool_calls=out,
        usage={"prompt_tokens": 10, "completion_tokens": 5},
        cost_usd=cost,
        model="scripted",
        latency_s=0.0,
    )


class ScriptedLLM:
    def __init__(self, *script: Script, default: Script | None = None) -> None:
        self.script = list(script)
        self.default = default
        self.seen: list[dict[str, Any]] = []

    def complete(
        self,
        role: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        schema: type | None = None,
        *,
        max_cost_usd: float | None = None,
    ) -> Reply:
        self.seen.append(
            {
                "role": role,
                "messages": json.loads(json.dumps(messages)),
                "tools": tools,
                "max_cost_usd": max_cost_usd,
            }
        )
        if self.script:
            nxt = self.script.pop(0)
        elif self.default is not None:
            nxt = self.default
        else:
            raise AssertionError("the scripted model ran out of replies")
        reply = nxt(messages) if callable(nxt) else nxt
        if max_cost_usd is not None and reply.cost_usd > max_cost_usd + 1e-12:
            # Like the real client: a call that can't fit what is left of the cap isn't made.
            raise LimitReached("spend_per_conversation_usd", "scripted reply over the cap")
        return reply

    def last_messages(self) -> list[dict[str, Any]]:
        return list(self.seen[-1]["messages"])


def tool_schemas() -> list[dict[str, Any]]:
    cat = load_catalogue()
    visible = [
        openai_schema(s)
        for s in cat.values()
        if s.side == "agent" and not s.hidden and s.name != "KB_search"
    ]
    return visible + [SEARCH_POLICY_SCHEMA]


class FakeClock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def deps(
    llm: Any, gate: Gate | None = None, limits: Limits | None = None, clock: Any = None
) -> Deps:
    return Deps(
        llm=llm,
        gate=gate or AllowAllGate(),
        limits=limits or Limits.from_config(),
        prompts=load_prompts("v001"),
        clock=clock or FakeClock(),
        tools=tool_schemas(),
        policy="Rho-Bank test policy.",
    )


def results(
    step_payload: dict[str, Any], contents: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """Results for every call in a tools step: content from `contents` by tool name, else 'ok'."""
    contents = contents or {}
    return [
        {"call_id": c["id"], "content": contents.get(c["tool"], f"ok:{c['tool']}"), "error": False}
        for c in step_payload["calls"]
    ]

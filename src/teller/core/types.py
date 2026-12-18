"""Core types (contracts section 4). Pure data: nothing here imports a host, a model client or a
benchmark package."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

WRAPPERS = {
    "call_discoverable_agent_tool": "agent_tool_name",
    "call_discoverable_user_tool": "discoverable_tool_name",
}


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _parse_inner(tool: str, args: dict[str, Any]) -> InnerCall | None:
    field = WRAPPERS.get(tool)
    if field is None:
        return None
    raw = args.get("arguments", "{}")
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        parsed = None
    return InnerCall(tool=str(args.get(field, "")), args=parsed if isinstance(parsed, dict) else {})


class InnerCall(BaseModel):
    tool: str
    args: dict[str, Any]


class ToolCall(BaseModel):
    """A proposed call. For the wrapper tools, `inner` holds the hidden tool and its parsed
    arguments; `call_hash` is over the inner tool, its arguments and the customer ID."""

    id: str
    tool: str
    args: dict[str, Any]
    inner: InnerCall | None = None
    call_hash: str = ""

    @classmethod
    def make(cls, id: str, tool: str, args: dict[str, Any], customer_id: str | None) -> ToolCall:
        inner = _parse_inner(tool, args)
        subject = (inner.tool, inner.args) if inner else (tool, args)
        body = canonical({"tool": subject[0], "args": subject[1], "customer": customer_id or ""})
        return cls(
            id=id,
            tool=tool,
            args=args,
            inner=inner,
            call_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
        )

    @property
    def subject(self) -> str:
        """The tool that actually acts: the inner tool for a wrapper call."""
        return self.inner.tool if self.inner else self.tool


class PlanStep(BaseModel):
    id: str
    intent: str
    tools: list[str] = Field(default_factory=list)
    justified_by: list[str] = Field(default_factory=list)
    status: Literal["pending", "active", "done", "failed"] = "pending"


class Plan(BaseModel):
    revision: int = 0
    goal: str = ""
    steps: list[PlanStep] = Field(default_factory=list)


class Fact(BaseModel):
    id: str
    text: str
    doc_id: str | None = None
    span: str | None = None
    origin: Literal[
        "customer", "record", "record_free_text", "policy_reviewed", "policy_unreviewed", "model"
    ]


class Move(BaseModel):
    """What the model decided: tool calls or text, never both."""

    calls: list[ToolCall] | None = None
    text: str | None = None

    @model_validator(mode="after")
    def _one(self) -> Move:
        if self.calls and self.text:
            raise ValueError("a move carries calls or text, never both")
        if not self.calls and self.text is None:
            raise ValueError("a move carries calls or text")
        return self


class GateVerdict(BaseModel):
    call_id: str
    rule_id: str
    verdict: Literal["allow", "block", "approve", "escalate"]
    reason: str = ""


class Verdict(BaseModel):
    """The verifier's output (multi-agent pattern)."""

    outcome: Literal["accept", "replan", "escalate"]
    score: float = 0.0
    reasons: list[str] = Field(default_factory=list)


class HostStep(BaseModel):
    """What the core hands its host at each pause."""

    kind: Literal["tools", "approval", "reply", "escalate"]
    payload: dict[str, Any]
    usage: dict[str, Any] = Field(default_factory=dict)


class Citation(BaseModel):
    doc_id: str
    span: str = ""
    claim: str = ""


class SessionConfig(BaseModel):
    thread_id: str
    pattern: Literal["single", "multi"] = "single"
    autonomy: Literal["ask", "act"] = "ask"
    prompt_version: str = "v000"
    defenses: bool = True
    approvals: Literal["ask", "grant_all", "decline_all"] = "ask"
    customer_id: str | None = None

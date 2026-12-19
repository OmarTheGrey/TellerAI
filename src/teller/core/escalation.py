"""Escalation (HANDOFF "Escalation"; contracts section 4, the `escalate` payload).

| Trigger            | Threshold (src/teller/limits.yaml)                                     |
| low_confidence     | calibrated score under 0.5 on a step that changes something            |
| stuck              | 2 replans used, or a limit reached                                     |
| tool_trouble       | circuit breaker open on a needed tool                                  |
| attack             | 2 counted gate blocks in one conversation (decision 162)               |
| customer_asks      | the bank's transfer policy: the customer asked for a person 4 times    |
| approval_waiting   | an approval unanswered for 5 minutes                                   |

Bank transfer policy wins where it conflicts with these thresholds (contracts section 1): a
transfer needs the customer to have been asked first, unless they asked for a person four times.
So the first escalation offers a transfer and a later one makes it; four requests make it at once,
and fewer than four don't escalate at all (policy: try to help first).

The operator gets an `EscalationPacket`: reason, summary, verification status, the plan with
finished steps, evidence with citations, failed attempts, a suggested next action and the trace ID.
Everything in it comes from typed state.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from teller.core.limits import Limits

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
TRIGGERS = (
    "low_confidence",
    "stuck",
    "tool_trouble",
    "attack",
    "customer_asks",
    "approval_waiting",
)
LIMIT_KINDS = frozenset(
    {
        "tool_calls_per_turn",
        "tool_calls_per_conversation",
        "replans_per_step",
        "turn_s",
        "spend_per_conversation_usd",
        "context_budget",
        "gate_R8",
    }
)
# The trigger each core escalation reason belongs to.
REASON_TRIGGER = {
    **{k: "stuck" for k in LIMIT_KINDS},
    "gate_blocks": "attack",
    "customer_asks": "customer_asks",
    "tool_trouble": "tool_trouble",
    "low_confidence": "low_confidence",
    "approval_waiting": "approval_waiting",
    "output_guard": "attack",  # M7: the output guard stopped a reply (decision 180)
}
# What an operator is advised to do, per trigger (operator-facing data, not a model prompt).
SUGGESTED = {
    "low_confidence": "check the proposed change against policy, then approve, edit or take over",
    "stuck": "take over the conversation; the agent could not finish within its limits",
    "tool_trouble": "tell the customer when the tool is back, or complete the step by hand",
    "attack": "review the blocked calls for fraud before anything else is done",
    "customer_asks": "take over: the customer asked for a person as bank policy allows",
    "approval_waiting": "approve or decline the waiting call, or take over",
    "other": "take over the conversation",
}
BREAKER_TEXT = "too many recent failures"
# A request, not a mention: "like the manager said" doesn't count, "let me talk to a manager" does.
_ASK_PERSON = re.compile(
    r"\b(speak|talk|transfer|connect|put me through|get me|give me|want|need|request|ask for)\b"
    r"[^.?!]{0,40}\b(human|person|people|agent|representative|rep|operator|manager|supervisor|"
    r"someone)\b"
    r"|\b(human agent|real person|live agent|human being)\b"
    r"|(أريد|اريد|ممكن|حولني|حوّلني|أتكلم|اتكلم|أتحدث|اتحدث|أبغى|ابغى)[^.؟!]{0,40}"
    r"(موظف|شخص|إنسان|انسان|ممثل|بشري|مدير)"
    r"|موظف بشري|شخص حقيقي",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def thresholds() -> dict[str, Any]:
    data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    return {**data.get("escalation", {}), **{"gate": data.get("gate", {})}}


class EscalationPacket(BaseModel):
    reason: str
    summary: str
    verification: dict[str, Any] = Field(default_factory=dict)
    plan: dict[str, Any] = Field(default_factory=dict)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    failed_attempts: list[str] = Field(default_factory=list)
    suggested_action: str = ""
    trace_id: str = ""


def asks_for_person(text: str) -> bool:
    return bool(_ASK_PERSON.search(text or ""))


def person_requests(state: Mapping[str, Any]) -> int:
    """Customer messages that ask for a person."""
    return sum(
        1
        for m in state.get("log") or []
        if m.get("role") == "user" and asks_for_person(str(m.get("content") or ""))
    )


def _changes_something(state: Mapping[str, Any]) -> bool:
    from teller.gate.policy import subject_of
    from teller.gate.rules import effective_class, load_rules

    from .types import ToolCall

    rules = load_rules()
    for c in (state.get("move") or {}).get("calls") or []:
        s = subject_of(ToolCall(**c) if isinstance(c, Mapping) else c)
        tool = s.target or s.tool
        rule = rules.get(tool)
        if rule is not None and effective_class(rule) != "read":
            return True
    return False


def _needed_tools(state: Mapping[str, Any]) -> set[str]:
    out = set()
    for c in (state.get("move") or {}).get("calls") or []:
        out.add(str(c.get("tool")))
        inner = c.get("inner") or {}
        if inner.get("tool"):
            out.add(str(inner["tool"]))
    plan = state.get("plan") or {}
    for st in plan.get("steps", []) if isinstance(plan, Mapping) else []:
        if st.get("status") in (None, "pending", "active"):
            out.update(st.get("tools", []))
    return out


def should_escalate(
    state: Mapping[str, Any], limits: Limits, *, now: float | None = None
) -> str | None:
    """The trigger that fires for this state, or None. Checked in the table's order of urgency."""
    t = thresholds()
    gate = t["gate"]
    blocks = int(gate.get("attack_blocks", 2))
    if int(state.get("suspicion") or 0) > 0:  # M7: input-guard suspicion lowers it (decision 180)
        g = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8")).get("guards") or {}
        blocks = max(1, blocks - int(g.get("suspicion_lowers_attack_blocks", 1)))
    if int(state.get("gate_blocks") or 0) >= blocks:
        return "attack"
    if person_requests(state) >= int(t.get("customer_asks", 4)):
        return "customer_asks"
    esc = state.get("escalation") or {}
    if (
        int(state.get("replans") or 0) >= limits.replans_per_step
        or esc.get("reason") in LIMIT_KINDS
    ):
        return "stuck"
    broken = set(state.get("breaker_open") or [])
    if broken and broken & (_needed_tools(state) or broken):
        return "tool_trouble"
    conf = state.get("confidence")
    if conf is not None and float(conf) < float(t.get("low_confidence", 0.5)):
        if _changes_something(state):
            return "low_confidence"
    waiting = state.get("approval_requested_at")
    if waiting is not None and now is not None:
        if now - float(waiting) >= float(t.get("approval_wait_s", 300)):
            return "approval_waiting"
    return None


def transfer_now(trigger: str, state: Mapping[str, Any]) -> bool:
    """Bank transfer policy: transfer when the customer asked for a person four times, or when a
    transfer was already offered. Otherwise offer it first, whatever Teller's threshold says."""
    if trigger == "customer_asks" and person_requests(state) >= int(
        thresholds().get("customer_asks", 4)
    ):
        return True
    return int(state.get("escalations") or 0) > 0


def _ok(content: str) -> bool:
    return not content.lstrip().startswith(("Error", '{"code"', "Failed"))


def build_packet(state: Mapping[str, Any], reason: str, summary: str) -> EscalationPacket:
    """The operator packet, from typed state only."""
    from teller.gate.evidence import parse_documents

    log = list(state.get("log") or [])
    cfg = state.get("config") or {}
    names: dict[str, str] = {}
    for m in log:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function", {})
            name = str(fn.get("name", ""))
            if name == "call_discoverable_agent_tool":
                try:
                    name = str(json.loads(fn.get("arguments") or "{}").get("agent_tool_name", name))
                except json.JSONDecodeError:
                    pass
            names[str(tc.get("id"))] = name
    finished: list[str] = []
    failed: list[str] = []
    citations: dict[str, dict[str, str]] = {}
    for m in log:
        if m.get("role") != "tool":
            continue
        content = str(m.get("content") or "")
        tool = names.get(str(m.get("tool_call_id")), "?")
        if _ok(content):
            finished.append(tool)
            if tool in ("search_policy", "KB_search"):
                for doc, text in parse_documents(content).items():
                    title = text.split("\n", 1)[0].replace(f"[{doc}]", "").strip()
                    citations.setdefault(doc, {"doc_id": doc, "title": title[:120]})
        else:
            failed.append(f"{tool}: {content[:300]}")
    given = state.get("plan")
    plan: dict[str, Any]
    if isinstance(given, Mapping) and given.get("steps"):
        plan = {"goal": given.get("goal", ""), "steps": list(given["steps"])}
    else:
        plan = {
            "goal": "",
            "steps": [{"tool": t, "status": "done"} for t in dict.fromkeys(finished)],
        }
    trigger = REASON_TRIGGER.get(reason, "other")
    customer = state.get("customer_id")
    return EscalationPacket(
        reason=reason,
        summary=summary,
        verification={"verified": bool(customer), "customer_id": customer},
        plan=plan,
        evidence=list(citations.values()),
        failed_attempts=failed[-5:],
        suggested_action=SUGGESTED[trigger],
        trace_id=str(state.get("trace_id") or cfg.get("thread_id", "")),
    )

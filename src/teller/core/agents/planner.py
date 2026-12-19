"""The planner (HANDOFF "Agents"): request, bank policy, facts, lessons and exemplars in; the plan
out. It is also the only agent that writes to the customer.

`plan(state, deps)` makes one model call and returns a `PlanDraft`: a `Plan` (revision, goal, steps)
plus `respond` and `reply`. The code, not the model, keeps finished steps, numbers revisions and
gives steps without a usable ID one (`r<revision>s<n>`). The planner never sees a raw tool result:
only facts, the customer's and Teller's messages, and typed state.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from teller.core.agents.common import MultiConfig, call_model, parse_json
from teller.core.context import ContextBudget, PromptInput, build_prompt
from teller.core.deps import Deps
from teller.core.types import Plan, PlanStep

ROLE = "planner"


class StepDraft(BaseModel):
    id: str = ""
    intent: str = ""
    tools: list[str] = Field(default_factory=list)
    justified_by: list[str] = Field(default_factory=list)


class PlannerReply(BaseModel):
    """The JSON the planner answers with."""

    goal: str = ""
    steps: list[StepDraft] = Field(default_factory=list)
    respond: bool = False
    reply: str | None = None


class PlanDraft(Plan):
    respond: bool = False
    reply: str | None = None

    def plan(self) -> Plan:
        return Plan(revision=self.revision, goal=self.goal, steps=self.steps)


def tool_lines(deps: Deps, templates: dict[str, Any]) -> list[str]:
    """The visible tools, one line each: name and the first sentence of the description."""
    out = []
    for schema in deps.tools:
        fn = schema.get("function", {})
        desc = " ".join(str(fn.get("description", "")).split())
        first = desc.split(". ")[0][:160]
        out.append(str(templates["tool_line"]).format(name=fn.get("name", ""), description=first))
    return out


def conversation(log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The customer's and Teller's messages, without tool calls or results."""
    return [
        {"role": m["role"], "content": str(m.get("content") or "")}
        for m in log
        if m.get("role") in ("user", "assistant") and m.get("content")
    ]


def merge(old: Plan, reply: PlannerReply) -> PlanDraft:
    revision = old.revision + 1
    done = [s for s in old.steps if s.status == "done"]
    taken = {s.id for s in done}
    steps = list(done)
    for n, d in enumerate(reply.steps):
        sid = d.id.strip() if d.id and d.id.strip() else f"r{revision}s{n + 1}"
        if sid in taken:
            if any(s.id == sid and s.intent == d.intent.strip() for s in done):
                continue  # already finished: the planner restated it
            sid = f"r{revision}s{n + 1}"  # a new step that reused a finished step's ID
        taken.add(sid)
        steps.append(
            PlanStep(
                id=sid,
                intent=d.intent.strip(),
                tools=[str(t) for t in d.tools if str(t).strip()],
                justified_by=[str(j) for j in d.justified_by if str(j).strip()],
            )
        )
    goal = reply.goal.strip() or old.goal
    return PlanDraft(
        revision=revision,
        goal=goal,
        steps=steps,
        respond=reply.respond,
        reply=(reply.reply or "").strip() or None,
    )


def plan(
    state: dict[str, Any],
    deps: Deps,
    *,
    facts: list[dict[str, Any]] | None = None,
    usage: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
    cfg: MultiConfig | None = None,
    cap_usd: float | None = None,
) -> PlanDraft:
    cfg = cfg or MultiConfig.from_config()
    budget = budget or ContextBudget.from_config()
    usage = usage if usage is not None else {}
    t = deps.prompts["notices"]["multi"]
    old = Plan(**(state.get("plan") or {}))
    turns = conversation(state.get("log") or [])
    request = next((m["content"] for m in turns if m["role"] == "user"), "")
    lessons = list(deps.lessons(request)) if deps.lessons else []
    typed = {
        "plan": old.model_dump(),
        "verified_customer": state.get("customer_id"),
        "transferred": bool(state.get("transferred")),
    }
    task = str(t["planner_task"])
    if state.get("feedback"):
        task += " " + str(t["planner_feedback"]).format(reasons=state["feedback"])
    prompt = build_prompt(
        ROLE,
        PromptInput(
            instructions=deps.prompts["planner"].replace("{policy}", deps.policy),
            templates=t,
            task=task,
            state=typed,
            facts=facts or [],
            turns=turns,
            lessons=lessons,
            tool_list=tool_lines(deps, t),
            summary_chars=cfg.summary_chars,
        ),
        budget,
    )
    cap = cap_usd if cap_usd is not None else cfg.spend_per_conversation_usd
    reply = call_model(deps, ROLE, list(prompt), usage=usage, cap_usd=cap, schema=PlannerReply)
    data = parse_json(reply)
    parsed: PlannerReply | None = None
    if data is not None:
        try:
            parsed = PlannerReply.model_validate(data)
        except ValueError:
            parsed = None
    if parsed is None:
        # Not the JSON asked for: a model that answered in prose meant it for the customer.
        parsed = PlannerReply(goal=old.goal, steps=[], respond=True, reply=reply.text)
    return merge(old, parsed)

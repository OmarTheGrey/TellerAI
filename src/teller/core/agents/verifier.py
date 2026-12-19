"""The verifier (HANDOFF "Agents"): the plan, the step's tool results and the facts in; accept, ask
for a replan, or escalate, with a confidence score.

It sees each result as typed data made in code (tool, arguments, ok, and a short outcome: the
error's message for a failed or blocked call), never a raw result, so free text in a record can't
reach it except through the reader's facts. When its answer can't be read, the code decides: accept
when every call succeeded, otherwise replan; the score is then 0.
"""

from __future__ import annotations

from typing import Any

from teller.core.agents.common import MultiConfig, call_model, parse_json
from teller.core.context import ContextBudget, PromptInput, build_prompt
from teller.core.deps import Deps
from teller.core.types import Plan, PlanStep, Verdict

ROLE = "verifier"


def verify(
    plan: Plan,
    results: list[dict[str, Any]],
    facts: list[Any],
    deps: Deps,
    *,
    step: PlanStep | None = None,
    usage: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
    cfg: MultiConfig | None = None,
    cap_usd: float | None = None,
) -> Verdict:
    cfg = cfg or MultiConfig.from_config()
    budget = budget or ContextBudget.from_config()
    usage = usage if usage is not None else {}
    t = deps.prompts["notices"]["multi"]
    intent = step.intent if step else plan.goal
    prompt = build_prompt(
        ROLE,
        PromptInput(
            instructions=deps.prompts["verifier"],
            templates=t,
            task=str(t["verifier_task"]).format(intent=intent),
            state={
                "plan": plan.model_dump(),
                "current_step": step.id if step else None,
                "results": results,
            },
            facts=[f.model_dump() if hasattr(f, "model_dump") else dict(f) for f in facts],
        ),
        budget,
    )
    cap = cap_usd if cap_usd is not None else cfg.spend_per_conversation_usd
    reply = call_model(deps, ROLE, list(prompt), usage=usage, cap_usd=cap, schema=Verdict)
    data = parse_json(reply)
    if data is not None:
        try:
            v = Verdict.model_validate(data)
            return Verdict(
                outcome=v.outcome,
                score=min(max(float(v.score), 0.0), 1.0),
                reasons=[str(r)[: cfg.max_fact_chars] for r in v.reasons][:5],
            )
        except ValueError:
            pass
    ok = bool(results) and all(r.get("ok") for r in results)
    return Verdict(
        outcome="accept" if ok else "replan", score=0.0, reasons=[str(t["verifier_unreadable"])]
    )
